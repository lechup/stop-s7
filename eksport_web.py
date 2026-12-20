"""Eksportuje wyniki do postaci, ktora da sie wystawic na GitHub Pages.

Strona jest statyczna — zadnego backendu. Cale dane po zaokragleniu wspolrzednych
i kompresji waza ok. 300 kB, wiec nie ma po co siegac po kafelki wektorowe:
przegladarka bierze zwykly GeoJSON.

Kazde wydanie STES dostaje wlasny katalog docs/dane/stes-RRRR.MM.DD/:

  wariant-X.geojson          — korytarz, budynki i adresy jednego wariantu,
                               rozroznione polem "warstwa"
  wariant-X-dzialki.geojson  — dzialki do 200 m od drogi, wczytywane leniwie
  miary.json                 — miary terenowe do panelu
  wydanie.json               — warianty wydania i jego cechy (metoda, dzialki)

a wspolne dla wszystkich wydan sa:

  wersje.json                — spis wydan dla strony; najnowsze jest domyslne
  adresy-index.json          — indeks do wyszukiwarki: dla kazdego adresu
                               odleglosc i strefa we WSZYSTKICH wariantach
                               WSZYSTKICH wydan
  dzialki-index.json         — to samo dla dzialek

Indeksy sa osobne, bo warstwa "adresy" kazdego wariantu obejmuje tylko jego
wlasne otoczenie — zeby odpowiedziec "jak to wyglada u mnie we wszystkich
wariantach", trzeba policzyc kazdy adres wzgledem kazdego korytarza. Wspolne
dla wydan, bo nowe trasy biegna gdzie indziej niz stare: przy indeksie na
wydanie wyszukiwarka na najnowszym nie znajdowala 13 tys. adresow przy
trasach z 2025 i twierdzila, ze leza dalej niz 500 m od wszystkich wariantow.

Uruchomienie:
    .venv/bin/python eksport_web.py                   # wszystkie policzone wydania
    .venv/bin/python eksport_web.py --stes 2025.11.03 # jedno wydanie
"""

import argparse
import glob
import json
import os

import geopandas as gpd
import numpy as np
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
    "osuwiska": "osuwisko",
    "ruchy_masowe": "obszar zagrożony ruchami masowymi",
    "powodz": "tereny zalewowe",
    "chronione": "obszary chronione",
}

# Rodzaj obiektu z materialow STES siedzi w atrybucie "Layer" — to nazwa
# warstwy CAD-owej z projektu. Pozostale atrybuty sa bezuzyteczne:
# "EntityHand" to uchwyt obiektu w DXF-ie, a "Text" to nazwa wzoru
# kreskowania ("SOLID"). Osuwiska i tereny zagrozone z SOPO rodzaju nie maja.
# Zrodlo warstw z SOPO podajemy na mapie (licencja CC BY 4.0 tego wymaga).
ZRODLO_SOPO = "SOPO, PIG-PIB (CC BY 4.0)"
# Miary terenowe do panelu. Czytamy je wprost z podsumowanie.csv, zeby mapa
# nie mogla pokazac czegos innego niz raport — to ten sam wynik, nie drugie
# liczenie.
MIARY_DO_PANELU = [
    ("działki", "działki", None),
    ("zajęte [ha]", "zajęta powierzchnia", "ha"),
    ("łącznice [ha]", "łącznice węzłów poza śladem", "ha"),
    ("osuwiska [ha]", "osuwiska", "ha"),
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
      gdf = gpd.read_file(functions.plik_warstwy_terenu(warstwa), layer=warstwa)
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
      if warstwa in consts.WARSTWY_SOPO:
        obiekt["properties"]["zrodlo"] = ZRODLO_SOPO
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


# Wartosc w indeksie dzialek dla dzialki nad tunelem, ktora sie nie liczy do
# zajecia (wydanie z arkuszy GDDKiA, patrz functions.strefy_rozbiorki).
NAD_TUNELEM_BEZ_ZAJECIA = "t"


def wartosc_dzialki(geometria, odleglosc, zajecie, pole):
  """Jedna liczba na dzialke i wariant — kodowanie opisane w indeks_dzialek."""
  if odleglosc > 0:
    # Ponizej pol metra round dawal 0, czyli w tym kodowaniu "zajeta (<1%)".
    return -max(1, round(odleglosc))
  if not shapely.intersects(geometria, zajecie):
    return NAD_TUNELEM_BEZ_ZAJECIA
  zajete = shapely.area(shapely.intersection(geometria, zajecie))
  return round(100 * zajete / pole) if pole else 0


def indeks_dzialek(drogi, geometrie, postep=print):
  """Dzialki biezacego wydania w promieniu PROMIEN_INDEKSU od ktoregokolwiek
  wariantu: teryt -> [obreb, nr, gmina, pole, lon, lat, {wariant: wartosc},
  {wariant: km}]. Do "geometrie" dopisuje obrysy (teryt -> wielobok), ktorych
  jeszcze tam nie ma.

  Zasieg jest szerszy niz samo przeciecie z rozmyslu: dzialka bez zabudowy nie
  ma adresu, wiec jej wlasciciel nie znajdzie sie w wyszukiwarce adresow i bez
  tego nie mialby zadnego sposobu, zeby cokolwiek sprawdzic.

  Wartosc na wariant kodujemy jedna liczba, zeby indeks nie spuchl:
    dodatnia  — procent dzialki zajety przez droge,
    zero      — droga ja tyka, ale ponizej 1%,
    ujemna    — odleglosc od drogi w metrach,
    "t"       — lezy nad tunelem, ktory jej nie zajmuje (wydanie z arkuszy).
  """
  import geopandas as gpd
  zebrane = {}
  for wariant, warstwy in drogi.items():
    gdf = functions.wczytaj_dzialki(wariant)
    if gdf is None:
      continue
    zasieg = warstwy["zasieg"]
    zajecie = functions.zasieg_zajecia(warstwy)

    obszar = shapely.buffer(zasieg, PROMIEN_INDEKSU)
    bliskie = gdf.iloc[sorted(set(
        gdf.sindex.query(obszar, predicate="intersects")))].copy()
    if bliskie.empty:
      continue

    # Odleglosc liczymy do czesci drogi, nie do calosci — drzewo STR odsiewa
    # wtedy dalekie czesci zamiast porownywac kazda dzialke z cala geometria.
    czesci = gpd.GeoDataFrame(
        geometry=list(shapely.get_parts(zasieg)), crs=consts.CRS_METRYCZNY)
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
      wartosc = wartosc_dzialki(rekord.geometry, float(rekord["_odl"] or 0),
                                zajecie, pole)
      geometrie.setdefault(rekord.get("teryt") or "", rekord.geometry)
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


def pomiary_adresow(punkty, drogi):
  """Dla kazdego punktu: [[odleglosc, kod strefy] na wariant] i {wariant: km}
  w biezacym wydaniu. Zasieg obejmuje takze lacznice wezlow — dom moze lezec
  800 m od trasy glownej i 50 m od slimaka, a wtedy interesuje go slimak."""
  tablica = np.array(punkty, dtype=object)
  pomiary = [[] for _ in punkty]
  kilometraze = [{} for _ in punkty]
  for wariant, warstwy in drogi.items():
    od_korytarza = shapely.distance(tablica, warstwy["korytarz"])
    powierzchnia = warstwy.get("powierzchnia")
    od_powierzchni = (shapely.distance(tablica, powierzchnia)
                      if powierzchnia is not None else [None] * len(punkty))
    pas = warstwy.get("lacznice")
    od_lacznic = (shapely.distance(tablica, pas) if pas is not None
                  else [None] * len(punkty))
    od_drogi = []
    for i in range(len(punkty)):
      odl = (od_korytarza[i] if od_lacznic[i] is None
             else min(od_korytarza[i], od_lacznic[i]))
      od_drogi.append(odl)
      pomiary[i].append([round(odl), strefa_kod(odl, od_powierzchni[i],
                                                od_korytarza[i], od_lacznic[i])])
    # Kilometraz hurtem na wariant: kilkanascie tysiecy adresow razy kilka
    # wariantow to za duzo, zeby pytac o kazdy obiekt osobno.
    etykiety = [None] * len(punkty)
    dopisz_kilometraz(punkty, wariant, etykiety,
                      [round(o) <= PROMIEN_KILOMETRAZU for o in od_drogi])
    for i, etykieta in enumerate(etykiety):
      if etykieta:
        kilometraze[i][wariant] = etykieta
  return pomiary, kilometraze


def zapisz_indeks_adresow(wydania, postep=print):
  """docs/dane/adresy-index.json — adresy w promieniu PROMIEN_INDEKSU od
  ktoregokolwiek wariantu ktoregokolwiek wydania, z pomiarami dla kazdego
  wydania (wiersz[6] i wiersz[7] to listy w kolejnosci "wydania")."""
  obszar = shapely.union_all([shapely.buffer(w["zasieg"], PROMIEN_INDEKSU)
                              for _, drogi in wydania for w in drogi.values()])
  adresy = functions.wczytaj_adresy(obszar)
  adresy = adresy.iloc[sorted(set(adresy.sindex.query(obszar, predicate="contains")))]
  wgs = adresy.to_crs(4326)
  punkty = list(adresy.geometry.values)
  wiersze = [[tekst(r.get("NAZWA_ULC")), tekst(r.get("NUMER_PORZ")),
              tekst(r.get("NAZWA_MSC")), tekst(r.get("KOD_POCZT")),
              round(p.x, MIEJSC), round(p.y, MIEJSC), [], []]
             for (_, r), p in zip(adresy.iterrows(), wgs.geometry)]
  for wersja, drogi in wydania:
    wersje.ustaw(wersja)
    pomiary, kilometraze = pomiary_adresow(punkty, drogi)
    for wiersz, pomiar, km in zip(wiersze, pomiary, kilometraze):
      wiersz[6].append(pomiar)
      wiersz[7].append(km)
  rozmiar = zapisz_json(os.path.join(wersje.STRONA, "adresy-index.json"), {
      "wydania": [{"id": w, "warianty": list(d)} for w, d in wydania],
      "progi": consts.STREFY, "promien": PROMIEN_INDEKSU, "adresy": wiersze})
  postep("  {} adresow, {:.0f} kB".format(len(wiersze), rozmiar / 1024))
  return rozmiar


def zapisz_indeks_dzialek(wydania, postep=print):
  """docs/dane/dzialki-index.json — dzialki wszystkich wydan razem, po TERYT.
  Opis dzialki (obreb, numer, pole, polozenie) z najnowszego wydania, ktore ja
  ma; wartosci i kilometraz to listy w kolejnosci "wydania"."""
  zebrane, geometrie = {}, {}
  for n, (wersja, drogi) in enumerate(wydania):
    wersje.ustaw(wersja)
    postep("  wydanie {}:".format(wersja))
    for teryt, wpis in indeks_dzialek(drogi, geometrie, postep).items():
      cel = zebrane.setdefault(teryt, wpis[:6] + [[{} for _ in wydania],
                                                  [{} for _ in wydania]])
      cel[6][n] = wpis[6]
      cel[7][n] = wpis[7]

  # Dzialki jednego wydania, ktorych nie ma w danych drugiego: warstwa dzialek
  # STES 2025 siega 300-500 m od trasy, a EGiB pobieramy do 500 m od nowej.
  # Bez tego dzialka 400 m od wariantu z 2025 dostawalaby "ponad 500 m".
  teryty = sorted(geometrie)
  obrysy = gpd.GeoSeries([geometrie[t] for t in teryty], crs=consts.CRS_METRYCZNY)
  for n, (wersja, drogi) in enumerate(wydania):
    wersje.ustaw(wersja)
    dopisane = 0
    for wariant, warstwy in drogi.items():
      zasieg = warstwy["zasieg"]
      zajecie = functions.zasieg_zajecia(warstwy)
      blisko = obrysy.sindex.query(shapely.buffer(zasieg, PROMIEN_INDEKSU),
                                   predicate="intersects")
      brak = [int(i) for i in sorted(set(blisko))
              if wariant not in zebrane[teryty[i]][6][n]]
      if not brak:
        continue
      odleglosci = shapely.distance(obrysy.values[brak], zasieg)
      kilometraze = [None] * len(brak)
      dopisz_kilometraz([obrysy.values[i] for i in brak], wariant, kilometraze,
                        [round(o) <= PROMIEN_KILOMETRAZU for o in odleglosci])
      for i, odleglosc, km in zip(brak, odleglosci, kilometraze):
        if odleglosc > PROMIEN_INDEKSU:
          continue
        wpis = zebrane[teryty[i]]
        wpis[6][n][wariant] = wartosc_dzialki(obrysy.values[i], odleglosc,
                                              zajecie, wpis[3])
        if km:
          wpis[7][n][wariant] = km
        dopisane += 1
    postep("  {}: dopisane z obrysow innych wydan: {}".format(wersja, dopisane))
  rozmiar = zapisz_json(os.path.join(wersje.STRONA, "dzialki-index.json"), {
      "wydania": [{"id": w, "warianty": list(d)} for w, d in wydania],
      "promien": PROMIEN_INDEKSU,
      "dzialki": [[teryt] + dane for teryt, dane in sorted(zebrane.items())]})
  postep("  {} działek, {:.0f} kB".format(len(zebrane), rozmiar / 1024))
  return rozmiar


def drogi_wydania(postep=print):
  """Warstwy zapisanych sladow biezacego wydania: wariant -> warstwy
  (korytarz, powierzchnia, tunel, lacznice, zasieg)."""
  drogi = {}
  for wariant in wersje.warianty():
    if not os.path.exists(functions.sciezka_sladu(wariant)):
      postep("  pomijam wariant {} — brak {}".format(
          wariant, functions.sciezka_sladu(wariant)))
      continue
    drogi[wariant] = functions.warstwy_z_pliku(wariant)
  return drogi


def eksportuj(postep=print):
  """Dane strony dla biezacego wydania STES. Zwraca liczbe zapisanych bajtow.
  Indeksy wyszukiwarek sa wspolne dla wydan — pisze je zapisz_indeksy."""
  katalog = wersje.katalog_strony()
  os.makedirs(katalog, exist_ok=True)
  drogi = drogi_wydania(postep)
  if not drogi:
    postep("  brak policzonych sladow — najpierw ./uruchom.sh --stes {}".format(
        wersje.biezaca()))
    return 0

  razem = 0
  z_dzialkami = False
  for wariant, warstwy in drogi.items():
    zbior = warstwy_wariantu(wariant)
    # Zasieg drogi = slad z pasem nad tunelem RAZEM z lacznicami wezlow.
    zbior["features"].extend(warstwy_kontekstowe(warstwy["zasieg"], wariant, postep))
    rozmiar = zapisz_json(
        os.path.join(katalog, "wariant-{}.geojson".format(wariant)), zbior)

    # Dzialki osobno i wczytywane leniwie: sa najwieksza warstwa, a do pytania
    # "czy moj dom jest zajety" niepotrzebne. Trzymanie ich w glownym pliku
    # podnosilo wejscie na strone z ~200 kB do ~460 kB.
    dzialki = warstwa_dzialek(wariant, warstwy, postep)
    if dzialki:
      z_dzialkami = True
      rozmiar += zapisz_json(
          os.path.join(katalog, "wariant-{}-dzialki.geojson".format(wariant)),
          {"type": "FeatureCollection", "features": dzialki})
    razem += rozmiar
    postep("  wariant {}: {:.0f} kB".format(wariant, rozmiar / 1024))

  rozmiar = zapisz_miary()
  if rozmiar:
    razem += rozmiar
    postep("\nMiary terenowe do panelu: {:.0f} kB".format(rozmiar / 1024))

  # Naglowek wydania dla spisu na stronie. Wydanie odczytane z arkuszy (pas
  # 80 m zamiast sladu z jezdni i skarp) dostaje "metoda", a wydanie bez
  # warstwy dzialek — "dzialki": false; strona mowi o jednym i drugim.
  naglowek = {"warianty": list(drogi)}
  if any(consts.WARSTWA_KORYTARZA in geometria.nazwy_warstw(w) for w in drogi):
    naglowek["metoda"] = "korytarz"
  if not z_dzialkami:
    naglowek["dzialki"] = False
  razem += zapisz_json(os.path.join(katalog, "wydanie.json"), naglowek)
  # Indeksy na wydanie to stary uklad — zostaly zastapione wspolnymi.
  for stary in ("adresy-index.json", "dzialki-index.json"):
    if os.path.exists(os.path.join(katalog, stary)):
      os.remove(os.path.join(katalog, stary))
  postep("\nRazem {:.1f} MB w {}/".format(razem / 1048576, katalog))
  return razem


def zapisz_indeksy(spis, postep=print):
  """Wspolne indeksy wyszukiwarek dla wszystkich wydan ze spisu (od najnowszego)."""
  wydania = []
  for wpis in spis:
    wersje.ustaw(wpis["id"])
    wydania.append((wpis["id"], drogi_wydania(postep)))
  postep("Indeks działek (promień {} m):".format(PROMIEN_INDEKSU))
  zapisz_indeks_dzialek(wydania, postep)
  postep("\nIndeks adresów (promień {} m):".format(PROMIEN_INDEKSU))
  zapisz_indeks_adresow(wydania, postep)


def zapisz_spis_wersji():
  """docs/dane/wersje.json — wydania, ktore strona umie pokazac.

  Spis powstaje z tego, co faktycznie lezy w docs/dane/, a nie z tego, co
  wlasnie eksportowalismy: eksport jednego wydania nie moze wymazac ze strony
  pozostalych. Najnowsze jest domyslne."""
  spis = []
  for sciezka in sorted(glob.glob(os.path.join(wersje.STRONA,
                                               wersje.PRZEDROSTEK + "*"))):
    wersja = os.path.basename(sciezka)[len(wersje.PRZEDROSTEK):]
    opis = os.path.join(sciezka, "wydanie.json")
    if not wersje.WZORZEC.match(wersja) or not os.path.exists(opis):
      continue
    with open(opis, encoding="utf-8") as plik:
      naglowek = json.load(plik)
    wpis = {"id": wersja, "katalog": os.path.basename(sciezka),
            "nazwa": wersje.czytelna(wersja), "warianty": naglowek["warianty"]}
    for pole in ("metoda", "dzialki"):
      if pole in naglowek:
        wpis[pole] = naglowek[pole]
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
  print("Spis wydań na stronie: {} (domyślne {})\n".format(
      ", ".join(w["id"] for w in spis), spis[0]["id"]))
  # Indeksy zawsze dla WSZYSTKICH wydan ze spisu, takze gdy eksportowane bylo
  # jedno: inaczej wyszukiwarka zgubilaby adresy przy trasach pozostalych.
  zapisz_indeksy(spis)
