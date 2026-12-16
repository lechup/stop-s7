"""Eksportuje wyniki do postaci, ktora da sie wystawic na GitHub Pages.

Strona jest statyczna — zadnego backendu. Cale dane po zaokragleniu wspolrzednych
i kompresji waza ok. 300 kB, wiec nie ma po co siegac po kafelki wektorowe:
przegladarka bierze zwykly GeoJSON.

Kazde wydanie STES dostaje wlasny katalog docs/dane/stes-RRRR.MM.DD/:

  wariant-X.geojson          — korytarz, budynki i adresy jednego wariantu,
                               rozroznione polem "warstwa"
  wariant-X-dzialki.geojson  — dzialki do 200 m od drogi, wczytywane leniwie
  adresy-index.json          — indeks do wyszukiwarki: dla kazdego adresu
                               odleglosc i strefa we WSZYSTKICH wariantach
  dzialki-index.json         — to samo dla dzialek
  miary.json                 — miary terenowe do panelu

a docs/dane/wersje.json spisuje wydania dla strony; najnowsze jest domyslne.

Indeks jest osobny, bo warstwa "adresy" kazdego wariantu obejmuje tylko jego
wlasne otoczenie — zeby odpowiedziec "jak to wyglada u mnie we wszystkich
wariantach", trzeba policzyc kazdy adres wzgledem kazdego korytarza.

Uruchomienie:
    .venv/bin/python eksport_web.py                   # wszystkie policzone wydania
    .venv/bin/python eksport_web.py --stes 2025.11.03 # jedno wydanie
"""

import argparse
import glob
import json
import os

import geopandas as gpd
import shapely

import consts
from consts import nazwa_rodzaju
import functions
import geometria
import wersje
# Promien indeksu wyszukiwarki. Wiekszy niz raportowe 200 m, zeby ktos mieszkajacy
# tuz za granica strefy dostal konkretna liczbe zamiast "nie znaleziono" —
# komunikatu nieodroznialnego od literowki.
PROMIEN_INDEKSU = 500
# Zaokraglenie wspolrzednych: 6 miejsc po przecinku to ok. 0,1 m — ponizej
# dokladnosci samych danych, a tnie rozmiar plikow o jedna trzecia.
MIEJSC = 6

# Kody stref w indeksie — krotkie, bo powtarzaja sie dziesiatki tysiecy razy.
POZA = 0
KODY_STREF = {
    functions.W_SLADZIE: 1,
    functions.NAD_TUNELEM: 2,
    functions.W_LACZNICACH: 3,
}
# Strefy odlegloscowe zaczynaja sie za kategoriami przylegajacymi do drogi.
PIERWSZA_STREFA = 1 + len(KODY_STREF)


def zaokraglij(wartosc):
  if isinstance(wartosc, float):
    return round(wartosc, MIEJSC)
  if isinstance(wartosc, list):
    return [zaokraglij(v) for v in wartosc]
  return wartosc


def zapisz_json(sciezka, dane):
  # allow_nan=False, bo NaN i Infinity to literaly, ktorych JSON.parse
  # w przegladarce NIE przyjmuje — Python czyta je bez mrugniecia, wiec bez
  # tego bledny plik przeszedlby testy i wysypal sie dopiero u uzytkownika.
  with open(sciezka, "w", encoding="utf-8") as plik:
    json.dump(dane, plik, separators=(",", ":"), ensure_ascii=False,
              allow_nan=False)
  return os.path.getsize(sciezka)


def tekst(wartosc):
  """Pusta wartosc na pusty napis.

  Uwaga: brak w danych to NaN, a NaN jest logicznie PRAWDZIWY — zwykle
  `wartosc or ""` przepuscilby go dalej do pliku."""
  if wartosc is None or (isinstance(wartosc, float) and wartosc != wartosc):
    return ""
  return str(wartosc)


# Warstwy kontekstowe na mapie. Dzialki pokazujemy tylko te, ktore przecinaja
# korytarz — czyli dokladnie te, ktore raport liczy jako zajete; dzialki, ktorej
# na mapie nie ma, droga nie tyka. Reszta to warstwy pogladowe, przycinane do
# PROMIEN_KONTEKSTU, zeby nie ciagnac na strone calego wojewodztwa.
PROMIEN_KONTEKSTU = 500
KONTEKST = {
    "osuwiska": "osuwiska",
    "ruchy_masowe": "ruchy masowe",
    "powodz": "tereny zalewowe",
    "chronione": "obszary chronione",
}

# Rodzaj obiektu siedzi w atrybucie "Layer" — to nazwa warstwy CAD-owej
# z projektu. Pozostale atrybuty sa bezuzyteczne: "EntityHand" to uchwyt
# obiektu w DXF-ie, a "Text" to nazwa wzoru kreskowania ("SOLID").
# Rozroznienie ma znaczenie merytoryczne: osuwisko czynne pod planowana droga
# to co innego niz nieczynne.
# Miary terenowe do panelu. Czytamy je wprost z podsumowanie.csv, zeby mapa
# nie mogla pokazac czegos innego niz raport — to ten sam wynik, nie drugie
# liczenie.
MIARY_DO_PANELU = [
    ("działki", "działki", None),
    ("zajęte [ha]", "zajęta powierzchnia", "ha"),
    ("łącznice [ha]", "łącznice węzłów poza śladem", "ha"),
    ("osuwiska [ha]", "osuwiska", "ha"),
    ("osuwisko aktywne ciągle [ha]", "— aktywne ciągle", "ha"),
    ("osuwisko aktywne okresowo [ha]", "— aktywne okresowo", "ha"),
    ("osuwisko nieaktywne [ha]", "— nieaktywne", "ha"),
    ("ruchy masowe [ha]", "obszary zagrożone ruchami mas", "ha"),
    ("tereny zalewowe [ha]", "tereny zalewowe", "ha"),
    ("obszary chronione [ha]", "obszary chronione", "ha"),
]
# Warstwa na mapie -> kolumna, ktora pokazujemy przy jej przelaczniku.
MIARA_WARSTWY = {
    "osuwiska": "osuwiska [ha]",
    "ruchy_masowe": "ruchy masowe [ha]",
    "powodz": "tereny zalewowe [ha]",
    "chronione": "obszary chronione [ha]",
    "dzialki": "działki",
    "lacznice": "łącznice [ha]",
}


def zapisz_miary():
  """Miary terenowe wszystkich wariantow w jednym malym pliku."""
  import pandas as pd
  sciezka = functions.sciezka_podsumowania()
  if not os.path.exists(sciezka):
    return 0
  tabela = pd.read_csv(sciezka)
  wynik = {"kolejnosc": [[k, o, j] for k, o, j in MIARY_DO_PANELU],
           "przy_warstwie": MIARA_WARSTWY, "warianty": {}, "dzialki_w_strefach": {}}
  for _, wiersz in tabela.iterrows():
    dane = {}
    for kolumna, _opis, _jedn in MIARY_DO_PANELU:
      if kolumna in wiersz and pd.notna(wiersz[kolumna]):
        dane[kolumna] = float(wiersz[kolumna])
    wynik["warianty"][wiersz["wariant"]] = dane

    # Dzialki w strefach ida osobno: mapa liczy adresy i budynki z wczytanych
    # warstw, ale dzialek dalszych niz sam korytarz nie sciaga (byloby ich
    # dziesiatki tysiecy), wiec te liczby biora sie wprost z raportu.
    strefy = {}
    for strefa in functions.nazwy_stref():
      kolumna = "działki {}".format(strefa)
      if kolumna in wiersz and pd.notna(wiersz[kolumna]):
        strefy[strefa] = int(wiersz[kolumna])
    wynik["dzialki_w_strefach"][wiersz["wariant"]] = strefy
  return zapisz_json(os.path.join(wersje.katalog_strony(), "miary.json"), wynik)


def gminy():
  """Granice gmin — do podpisania obszarow terenowych nazwa gminy.

  Material zrodlowy nie ma dla nich ani nazw, ani identyfikatorow (atrybuty to
  nazwa warstwy CAD, uchwyt obiektu w DXF i slowo "SOLID"), a przy terenach
  zalewowych nie ma nawet tego. Gmina i kilometraz to jedyne konkrety, jakimi
  da sie taka plame opisac — i akurat te, ktorych ktos szuka, czytajac mape."""
  import geopandas as gpd
  pamiec = wersje.podreczna("gminy")
  if "gminy" not in pamiec:
    try:
      gdf = gpd.read_file(functions.plik_kontekstu(), layer="gminy")
      gdf = gdf.to_crs(consts.CRS_METRYCZNY)
      gdf["geometry"] = shapely.make_valid(gdf.geometry.values)
      pamiec["gminy"] = gdf[["JPT_NAZWA", "geometry"]].rename(
          columns={"JPT_NAZWA": "gmina"})
    except Exception:
      pamiec["gminy"] = None
  return pamiec["gminy"]


def dopisz_gminy(geometrie):
  """Nazwa gminy, w ktorej lezy wiekszosc obszaru (None, gdy nie wiadomo)."""
  import geopandas as gpd
  granice = gminy()
  if granice is None or not geometrie:
    return [None] * len(geometrie)
  srodki = gpd.GeoDataFrame(
      geometry=[shapely.point_on_surface(g) for g in geometrie],
      crs=consts.CRS_METRYCZNY)
  pary = gpd.sjoin(srodki, granice, how="left", predicate="within")
  pary = pary[~pary.index.duplicated()]
  return [None if pd_brak(x) else x for x in pary["gmina"].reindex(srodki.index)]


def pd_brak(wartosc):
  return wartosc is None or wartosc != wartosc


def warstwy_kontekstowe(korytarz, wariant=None, postep=print):
  """Warstwy terenowe przyciete do otoczenia korytarza."""
  import geopandas as gpd
  obszar = shapely.buffer(korytarz, PROMIEN_KONTEKSTU)
  obiekty = []
  for warstwa, opis in KONTEKST.items():
    try:
      gdf = gpd.read_file(functions.plik_kontekstu(), layer=warstwa)
    except Exception:
      continue
    gdf = gdf.to_crs(consts.CRS_METRYCZNY)
    gdf["geometry"] = shapely.make_valid(gdf.geometry.values)
    trafione = gdf.iloc[sorted(set(gdf.sindex.query(obszar, predicate="intersects")))]
    if trafione.empty:
      continue
    # Przycinamy geometrie, a nie tylko filtrujemy — inaczej pojedynczy wielki
    # obszar chroniony przyciagnalby na strone pol wojewodztwa.
    przyciete = trafione.copy()
    przyciete["geometry"] = shapely.intersection(trafione.geometry.values, obszar)
    przyciete = przyciete[~przyciete.geometry.is_empty]
    if przyciete.empty:
      continue
    # Rozbicie na pojedyncze czesci: kazdy rodzaj przychodzi jako jeden
    # MultiPolygon, a Leaflet umieszcza podpis w srodku calej geometrii —
    # etykieta ladowala wiec w pustym miejscu miedzy odleglymi plamami.
    przyciete = przyciete.explode(index_parts=False, ignore_index=True)
    przyciete = przyciete[przyciete.geometry.area > 100]
    if przyciete.empty:
      continue
    geometrie = list(przyciete.geometry.values)
    nazwy_gmin = dopisz_gminy(geometrie)
    kilometraze = [None] * len(geometrie)
    if wariant:
      dopisz_kilometraz(geometrie, wariant, kilometraze, [True] * len(geometrie))

    dane = json.loads(przyciete.to_crs(4326).to_json(drop_id=True))
    for pozycja, (obiekt, (_, rekord)) in enumerate(
        zip(dane["features"], przyciete.iterrows())):
      obiekt["geometry"]["coordinates"] = zaokraglij(obiekt["geometry"]["coordinates"])
      obiekt["properties"] = {
          "warstwa": warstwa,
          "opis": nazwa_rodzaju(rekord.get("Layer"), opis),
          # Pole w hektarach: na jego podstawie strona decyduje, ktore obiekty
          # dostana staly podpis. Wszystkich jest ponad tysiac, wiec podpisanie
          # kazdego zamienialoby mape w platanine.
          # Dwa miejsca po przecinku, bo najmniejsze plamy po przycieciu maja
          # 100-500 m2 i przy jednym miejscu podpis brzmialby "0 ha".
          "ha": round(rekord.geometry.area / 10000, 2),
          "gmina": nazwy_gmin[pozycja] or "",
          "km": kilometraze[pozycja] or "",
      }
    obiekty.extend(dane["features"])
    postep("    {:<18} {:>5} obiektow".format(warstwa, len(dane["features"])))
  return obiekty


# Dzialki dalej niz slad upraszczamy: granica ewidencyjna ma czasem kilkaset
# wierzcholkow, a przy skali mapy metr roznicy jest niewidoczny. Bez tego
# warstwa ze strefami wazylaby dwa razy tyle.
UPROSZCZENIE_DZIALEK = 1.0


def warstwa_dzialek(wariant, warstwy, postep=print):
  """Dzialki w zasiegu 200 m od drogi, ze strefa, udzialem zajecia i odlegloscia.

  Zasieg jest szerszy niz samo przeciecie, zeby przelaczniki stref dzialaly
  na dzialki tak samo jak na adresy i budynki — wczesniej warstwa miala
  wylacznie dzialki przeciete przez droge i odklikanie strefy "0-20 m" nie
  zmienialo na mapie nic."""
  import geopandas as gpd
  wybrane = functions.dzialki_ze_strefami(wariant, warstwy)
  if wybrane is None or wybrane.empty:
    return []

  # Zabudowana czy nie — z obrysow EGiB. Rozroznienie jest istotne: wywlaszczenie
  # dzialki z domem to co innego niz pola, choc jedno i drugie boli wlasciciela.
  budynki = functions.wczytaj_budynki()
  z_budynkiem = set()
  if budynki is not None and len(budynki):
    trafienia = budynki.sindex.query(wybrane.geometry.values, predicate="intersects")
    z_budynkiem = set(trafienia[0].tolist())

  uproszczone = wybrane.copy()
  uproszczone["geometry"] = shapely.simplify(
      wybrane.geometry.values, UPROSZCZENIE_DZIALEK)
  # Upraszczanie potrafi zepsuc wielobok — wtedy zostawiamy oryginal.
  uproszczone["geometry"] = [
      u if shapely.is_valid(u) and not shapely.is_empty(u) else o
      for u, o in zip(uproszczone.geometry.values, wybrane.geometry.values)]

  dane = json.loads(uproszczone.to_crs(4326).to_json(drop_id=True))
  for i, (obiekt, (_, rekord)) in enumerate(zip(dane["features"],
                                                wybrane.iterrows())):
    obiekt["geometry"]["coordinates"] = zaokraglij(obiekt["geometry"]["coordinates"])
    obiekt["properties"] = {
        "warstwa": "dzialki",
        "teryt": rekord.get("teryt") or "",
        "obreb": rekord.get("obreb") or "",
        "nr": rekord.get("nr_dzialki") or "",
        "gmina": rekord.get("gmina") or "",
        "pow": round(float(rekord.get("pow_m2") or 0)),
        "zab": 1 if i in z_budynkiem else 0,
        "strefa": rekord["strefa"],
        "odl": float(rekord["odleglosc_m"]),
        # Jedno miejsce po przecinku, bo progi raportu (>50%, >90%) liczone sa
        # tak samo — przy zaokragleniu do calosci dzialka zajeta w 90,4%
        # wypadalaby na mapie z kategorii "ponad 90%", a w CSV by w niej byla.
        "ud": float(rekord["udzial_proc"]),
    }
  postep("    {:<18} {:>5} obiektow".format("dzialki", len(dane["features"])))
  return dane["features"]


# Kilometraz podajemy tylko dla wariantow, ktore obiekt faktycznie dotycza —
# dalej jest bez znaczenia, a indeks by spuchl.
PROMIEN_KILOMETRAZU = 200

def punkty_kilometrazu(wariant):
  """Punkty kilometrazu co 100 m wraz z etykieta (np. '7+300')."""
  import geopandas as gpd
  _kilometraz = wersje.podreczna("kilometraz")
  if wariant not in _kilometraz:
    try:
      gdf = gpd.read_file(geometria.sciezka(wariant),
                          layer="kilometraz_100m").to_crs(consts.CRS_METRYCZNY)
      gdf = gdf[gdf["Text"].notna()]
      _kilometraz[wariant] = gdf.reset_index(drop=True)
    except Exception:
      _kilometraz[wariant] = None
  return _kilometraz[wariant]


def dopisz_kilometraz(geometrie, wariant, wartosci, w_zasiegu):
  """Dla obiektow w zasiegu dopisuje etykiete najblizszego slupka kilometrazu."""
  import geopandas as gpd
  slupki = punkty_kilometrazu(wariant)
  if slupki is None or slupki.empty:
    return
  indeksy = [i for i, blisko in enumerate(w_zasiegu) if blisko]
  if not indeksy:
    return
  wybrane = gpd.GeoDataFrame(geometry=[geometrie[i] for i in indeksy],
                             crs=consts.CRS_METRYCZNY)
  pary = gpd.sjoin_nearest(wybrane, slupki[["Text", "geometry"]], how="inner")
  pary = pary[~pary.index.duplicated()]
  for pozycja, etykieta in zip(pary.index, pary["Text"]):
    wartosci[indeksy[pozycja]] = str(etykieta)


def indeks_dzialek(korytarze, postep=print):
  """Dzialki w promieniu PROMIEN_INDEKSU od ktoregokolwiek korytarza.

  Zasieg jest szerszy niz samo przeciecie z rozmyslu: dzialka bez zabudowy nie
  ma adresu, wiec jej wlasciciel nie znajdzie sie w wyszukiwarce adresow i bez
  tego nie mialby zadnego sposobu, zeby cokolwiek sprawdzic.

  Wartosc na wariant kodujemy jedna liczba, zeby indeks nie spuchl:
    dodatnia  — procent dzialki zajety przez korytarz,
    zero      — korytarz ja tyka, ale ponizej 1%,
    ujemna    — odleglosc od korytarza w metrach.
  """
  import geopandas as gpd
  zebrane = {}
  for wariant, korytarz in korytarze.items():
    # Wydania odczytane z arkuszy GDDKiA (2026.12.11) dzialek nie maja.
    gdf = functions.wczytaj_dzialki(wariant)
    if gdf is None:
      continue

    obszar = shapely.buffer(korytarz, PROMIEN_INDEKSU)
    bliskie = gdf.iloc[sorted(set(
        gdf.sindex.query(obszar, predicate="intersects")))].copy()
    if bliskie.empty:
      continue

    # Odleglosc liczymy do czesci korytarza, nie do calosci — drzewo STR odsiewa
    # wtedy dalekie czesci zamiast porownywac kazda dzialke z cala geometria.
    czesci = gpd.GeoDataFrame(
        geometry=list(shapely.get_parts(korytarz)), crs=consts.CRS_METRYCZNY)
    pary = gpd.sjoin_nearest(bliskie, czesci, distance_col="_odl", how="inner")
    pary = pary.sort_values("_odl").groupby(level=0).first()
    bliskie["_odl"] = pary["_odl"].reindex(bliskie.index)

    kilometraze = [None] * len(bliskie)
    dopisz_kilometraz(list(bliskie.geometry.values), wariant, kilometraze,
                      [o <= PROMIEN_KILOMETRAZU for o in bliskie["_odl"]])

    srodki = gpd.GeoSeries(bliskie.geometry.representative_point(),
                           crs=consts.CRS_METRYCZNY).to_crs(4326)
    for pozycja, ((_, rekord), punkt) in enumerate(zip(bliskie.iterrows(), srodki)):
      pole = float(rekord.get("pow_m2") or 0)
      odleglosc = float(rekord["_odl"] or 0)
      if odleglosc > 0:
        wartosc = -round(odleglosc)
      else:
        zajete = shapely.area(shapely.intersection(rekord.geometry, korytarz))
        wartosc = round(100 * zajete / pole) if pole else 0
      wpis = zebrane.setdefault(rekord.get("teryt") or "", [
          tekst(rekord.get("obreb")),
          tekst(rekord.get("nr_dzialki")),
          tekst(rekord.get("gmina")),
          round(pole),
          round(punkt.x, MIEJSC), round(punkt.y, MIEJSC),
          {}, {},
      ])
      wpis[6][wariant] = wartosc
      if kilometraze[pozycja]:
        wpis[7][wariant] = kilometraze[pozycja]
    postep("    {}: {} działek".format(wariant, len(bliskie)))
  return zebrane


def warstwy_wariantu(wariant):
  """Warstwy jednego wariantu w jednym GeoJSON-ie, z polem 'warstwa'."""
  sciezka = functions.sciezka_sladu(wariant)
  obiekty = []
  for warstwa in ("korytarz", "lacznice", "budynki", "adresy"):
    try:
      gdf = gpd.read_file(sciezka, layer=warstwa)
    except Exception:
      continue
    if gdf.empty:
      continue
    dane = json.loads(gdf.to_crs(4326).to_json(drop_id=True))
    for obiekt in dane["features"]:
      obiekt["geometry"]["coordinates"] = zaokraglij(
          obiekt["geometry"]["coordinates"])
      # Usluga WFS EGiB zapisuje braki jako LITERAL "None", nie jako pusta
      # wartosc — bez tego w popupie wychodzi "kondygnacje: None nadziemne".
      wlasciwosci = {k: v for k, v in obiekt["properties"].items()
                     if v is not None and v != "" and v != "None"}
      wlasciwosci["warstwa"] = warstwa
      obiekt["properties"] = wlasciwosci
    obiekty.extend(dane["features"])
  return {"type": "FeatureCollection", "features": obiekty}


def strefa_kod(od_drogi, od_powierzchni, od_korytarza, od_lacznic):
  """Ta sama logika, co w functions.policz, sprowadzona do liczby.

  od_drogi to odleglosc do trasy razem z lacznicami wezlow — bo dom 40 m od
  slimaka jest w strefie 30-50 m tak samo, jak 40 m od trasy glownej."""
  if od_drogi > max(consts.STREFY):
    return POZA
  if od_powierzchni is not None and od_powierzchni == 0:
    return KODY_STREF[functions.W_SLADZIE]
  if od_korytarza == 0:
    return KODY_STREF[functions.NAD_TUNELEM]
  if od_lacznic is not None and od_lacznic == 0:
    return KODY_STREF[functions.W_LACZNICACH]
  nazwa = functions._strefa(od_drogi) or functions._pierwsza_strefa()
  return PIERWSZA_STREFA + consts.STREFY.index(
      int(nazwa.split("-")[1].split()[0]))


def indeks_adresow(korytarze, powierzchnie, lacznice):
  """Adresy w promieniu PROMIEN_INDEKSU od ktoregokolwiek wariantu.

  Zasieg obejmuje takze lacznice wezlow — dom moze lezec 800 m od trasy
  glownej i 50 m od slimaka, a wtedy interesuje go wlasnie slimak."""
  drogi = list(korytarze.values()) + [g for g in lacznice.values()
                                      if g is not None]
  unia = shapely.union_all(drogi)
  obszar = shapely.buffer(unia, PROMIEN_INDEKSU)
  adresy = functions.wczytaj_adresy(obszar)
  trafienia = sorted(set(adresy.sindex.query(obszar, predicate="contains")))
  adresy = adresy.iloc[trafienia]
  wgs = adresy.to_crs(4326)

  wiersze = []
  punkty = []
  for (_, rekord), punkt_wgs in zip(adresy.iterrows(), wgs.geometry):
    punkt = rekord.geometry
    punkty.append(punkt)
    pomiary = []
    for wariant in korytarze:
      od_korytarza = shapely.distance(punkt, korytarze[wariant])
      powierzchnia = powierzchnie.get(wariant)
      od_powierzchni = (shapely.distance(punkt, powierzchnia)
                        if powierzchnia is not None else None)
      pas = lacznice.get(wariant)
      od_lacznic = shapely.distance(punkt, pas) if pas is not None else None
      od_drogi = (od_korytarza if od_lacznic is None
                  else min(od_korytarza, od_lacznic))
      pomiary.append([round(od_drogi),
                      strefa_kod(od_drogi, od_powierzchni, od_korytarza,
                                 od_lacznic)])
    wiersze.append([
        tekst(rekord.get("NAZWA_ULC")),
        tekst(rekord.get("NUMER_PORZ")),
        tekst(rekord.get("NAZWA_MSC")),
        tekst(rekord.get("KOD_POCZT")),
        round(punkt_wgs.x, MIEJSC),
        round(punkt_wgs.y, MIEJSC),
        pomiary,
        {},
    ])

  # Kilometraz liczymy hurtem na wariant: 14 tys. adresow razy szesc wariantow
  # to za duzo, zeby pytac o kazdy obiekt osobno.
  for numer, wariant in enumerate(korytarze):
    w_zasiegu = [wiersz[6][numer][0] <= PROMIEN_KILOMETRAZU
                 for wiersz in wiersze]
    etykiety = [None] * len(wiersze)
    dopisz_kilometraz(punkty, wariant, etykiety, w_zasiegu)
    for wiersz, etykieta in zip(wiersze, etykiety):
      if etykieta:
        wiersz[7][wariant] = etykieta
  return wiersze


def eksportuj(postep=print):
  """Dane strony dla biezacego wydania STES. Zwraca liczbe zapisanych bajtow."""
  katalog = wersje.katalog_strony()
  os.makedirs(katalog, exist_ok=True)

  korytarze, powierzchnie, lacznice, zasiegi = {}, {}, {}, {}

  razem = 0
  for wariant in wersje.warianty():
    sciezka = functions.sciezka_sladu(wariant)
    if not os.path.exists(sciezka):
      postep("  pomijam wariant {} — brak {}".format(wariant, sciezka))
      continue
    warstwy = gpd.read_file(sciezka, layer="korytarz")
    korytarze[wariant] = shapely.union_all(warstwy.geometry.values)
    powierzchnia = warstwy[warstwy["rodzaj"] == "powierzchnia"]
    powierzchnie[wariant] = (shapely.union_all(powierzchnia.geometry.values)
                             if not powierzchnia.empty else None)
    try:
      pas = gpd.read_file(sciezka, layer="lacznice")
      lacznice[wariant] = shapely.union_all(pas.geometry.values)
    except Exception:
      lacznice[wariant] = None
    # Zasieg drogi = slad z pasem nad tunelem RAZEM z lacznicami wezlow.
    # Dzialki, warstwy terenowe i indeks licza sie od niego, bo dzialka pod
    # slimakiem jest zajeta tak samo jak ta pod jezdnia.
    zasiegi[wariant] = (korytarze[wariant] if lacznice[wariant] is None
                        else shapely.union_all([korytarze[wariant],
                                                lacznice[wariant]]))

    zbior = warstwy_wariantu(wariant)
    korytarz = zasiegi[wariant]
    zbior["features"].extend(warstwy_kontekstowe(korytarz, wariant, postep))
    rozmiar = zapisz_json(
        os.path.join(katalog, "wariant-{}.geojson".format(wariant)), zbior)

    # Dzialki osobno i wczytywane leniwie: sa najwieksza warstwa, a do pytania
    # "czy moj dom jest zajety" niepotrzebne. Trzymanie ich w glownym pliku
    # podnosilo wejscie na strone z ~200 kB do ~460 kB.
    dzialki = warstwa_dzialek(wariant, functions.warstwy_z_pliku(wariant), postep)
    if dzialki:
      rozmiar += zapisz_json(
          os.path.join(katalog, "wariant-{}-dzialki.geojson".format(wariant)),
          {"type": "FeatureCollection", "features": dzialki})
    razem += rozmiar
    postep("  wariant {}: {:.0f} kB".format(wariant, rozmiar / 1024))

  if not korytarze:
    postep("  brak policzonych sladow — najpierw ./uruchom.sh --stes {}".format(
        wersje.biezaca()))
    return 0

  postep("\nIndeks działek:")
  wpisy = indeks_dzialek(zasiegi, postep)
  rozmiar = zapisz_json(os.path.join(katalog, "dzialki-index.json"), {
      "warianty": list(korytarze),
      "promien": PROMIEN_INDEKSU,
      "dzialki": [[teryt] + dane for teryt, dane in sorted(wpisy.items())],
  })
  razem += rozmiar
  postep("  {} działek, {:.0f} kB".format(len(wpisy), rozmiar / 1024))

  rozmiar = zapisz_miary()
  if rozmiar:
    razem += rozmiar
    postep("\nMiary terenowe do panelu: {:.0f} kB".format(rozmiar / 1024))

  postep("\nIndeks wyszukiwarki (promien {} m):".format(PROMIEN_INDEKSU))
  wiersze = indeks_adresow(korytarze, powierzchnie, lacznice)
  naglowek = {"warianty": list(korytarze)}
  # Wydanie odczytane z arkuszy (pas 80 m zamiast sladu z jezdni i skarp) —
  # strona mowi o tym przy wyborze wydania. Starsze wydania pola nie maja,
  # wiec ich dane zostaja bajt w bajt takie same.
  if any(consts.WARSTWA_KORYTARZA in geometria.nazwy_warstw(w) for w in korytarze):
    naglowek["metoda"] = "korytarz"
  rozmiar = zapisz_json(os.path.join(katalog, "adresy-index.json"), dict(
      naglowek, progi=consts.STREFY, promien=PROMIEN_INDEKSU, adresy=wiersze))
  razem += rozmiar
  postep("  {} adresow, {:.0f} kB".format(len(wiersze), rozmiar / 1024))
  postep("\nRazem {:.1f} MB w {}/".format(razem / 1048576, katalog))
  return razem


def zapisz_spis_wersji():
  """docs/dane/wersje.json — wydania, ktore strona umie pokazac.

  Spis powstaje z tego, co faktycznie lezy w docs/dane/, a nie z tego, co
  wlasnie eksportowalismy: eksport jednego wydania nie moze wymazac ze strony
  pozostalych. Najnowsze jest domyslne."""
  spis = []
  for sciezka in sorted(glob.glob(os.path.join(wersje.STRONA,
                                               wersje.PRZEDROSTEK + "*"))):
    wersja = os.path.basename(sciezka)[len(wersje.PRZEDROSTEK):]
    indeks = os.path.join(sciezka, "adresy-index.json")
    if not wersje.WZORZEC.match(wersja) or not os.path.exists(indeks):
      continue
    with open(indeks, encoding="utf-8") as plik:
      naglowek = json.load(plik)
    wpis = {"id": wersja, "katalog": os.path.basename(sciezka),
            "nazwa": wersje.czytelna(wersja), "warianty": naglowek["warianty"]}
    if naglowek.get("metoda"):
      wpis["metoda"] = naglowek["metoda"]
    spis.append(wpis)
  if not spis:
    return None
  # Od najnowszego — w tej kolejnosci strona je wyswietla.
  spis.sort(key=lambda w: w["id"], reverse=True)
  zapisz_json(wersje.SPIS_STRONY, {"domyslna": spis[0]["id"], "wersje": spis})
  return spis


parser = argparse.ArgumentParser(description="Dane mapy dla GitHub Pages.")
parser.add_argument("--stes", metavar="WERSJA", action="append",
                    help="Wydanie STES do eksportu (mozna podac kilka razy); "
                         "domyslnie wszystkie policzone")

if __name__ == "__main__":
  args = parser.parse_args()
  wybrane = args.stes or wersje.policzone()
  if not wybrane:
    raise SystemExit("Brak policzonych wydan w {}/ — najpierw ./uruchom.sh".format(
        wersje.WYNIKI))
  for wersja in wybrane:
    wersje.ustaw(wersja)
    print("Wydanie STEŚ {}:".format(wersja))
    eksportuj()
    print()
  spis = zapisz_spis_wersji()
  print("Spis wydań na stronie: {} (domyślne {})".format(
      ", ".join(w["id"] for w in spis), spis[0]["id"]))
