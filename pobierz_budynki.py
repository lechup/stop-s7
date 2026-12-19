"""Pobiera obrysy budynkow z EGIB (WFS GUGiK) dla korytarza wszystkich wariantow.

Punkt adresowy PRG to wspolrzedna, a nie obrys budynku — dom moze stac kilka
metrow od punktu. Obrysy z ewidencji gruntow i budynkow pozwalaja liczyc
trafienia po rzeczywistym ksztalcie budynku.

Zakres: wspolny korytarz wszystkich wariantow WSZYSTKICH policzonych wydan STES,
razem z lacznicami wezlow, poszerzony o najdalsza strefe (200 m) — czyli
dokladnie tyle, ile potrzeba do wypelnienia calej tabeli wynikow kazdego
wydania. Jeden plik budynkow na wszystkie wydania, zeby roznice miedzy nimi
wynikaly ze zmiany trasy, a nie ze zmiany ewidencji.

Lacznice sa w zasiegu, bo odleglosci licza sie takze od nich. Pierwsze
pobranie (wrzesien 2026) bralo sam korytarz i w pasie 200 m od lacznic,
a poza nim, brakowalo budynkow: w wariancie A 241 adresow PRG i 13 budynkow.
Odpytujemy prostokatami (filtr WFS ma byc krotki i prosty): prostokat
opisany na tym obszarze dzielimy na kafle, z ktorych kazdy miesci sie w jednym
zadaniu (patrz pobierz_kafle — stronicowanie tej uslugi gubi obiekty), a do
wlasciwego ksztaltu przycinamy juz lokalnie.

UWAGA na kolejnosc osi: przy srsName "urn:ogc:def:crs:EPSG::2180" wspolrzedne
ida jako "northing easting" — odwrotnie niz podaje GeoPandas. Zamiana miejscami
NIE konczy sie bledem: serwer zwraca komplet budynkow, tylko z innego miejsca
w Polsce. Dlatego po pobraniu sprawdzamy, czy geometria wpada w korytarz.

Obok budynkow plik ma warstwe "zasieg": obszar, ktory pobranie objelo. Po
zmianie trasy (nowy odczyt wariantow) --uzupelnij pobiera tylko to, co
z nowego korytarza wychodzi poza zasieg, i dopisuje budynki do pliku. Reszta
zostaje z poprzedniego pobrania, wiec liczby innych wydan sie nie ruszaja.

Uruchomienie:
    .venv/bin/python pobierz_budynki.py             # pobierz i zloz
    .venv/bin/python pobierz_budynki.py --od-nowa   # ignoruj cache stron
    .venv/bin/python pobierz_budynki.py --uzupelnij # tylko brakujacy skrawek
"""

import argparse
import glob
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import geopandas as gpd
import pandas as pd
import shapely

import consts
import wersje

SERWIS = "https://mapy.geoportal.gov.pl/wss/service/PZGIK/EGIB/WFS/UslugaZbiorcza"
WARSTWA = "ms:budynki"
CRS_URN = "urn:ogc:def:crs:EPSG::2180"

# Serwer zwraca maksymalnie 1000 obiektow na zadanie niezaleznie od "count".
NA_STRONE = 1000
PRZERWA = 1.0          # [s] miedzy zadaniami — nie dobijamy sie do uslugi
PROBY = 6
LIMIT_CZASU = 300      # [s]; pierwsze zadanie potrafi isc ponad 100 s

KATALOG = "budynki"
KATALOG_STRON = os.path.join(KATALOG, "strony")
WYNIK = os.path.join(KATALOG, "budynki.gpkg")
WARSTWA_ZASIEGU = "zasieg"
# Skrawki brakujacego zasiegu mniejsze od tego [m2] to szum na krawedziach
# buforow, a nie teren do pobrania.
MIN_SKRAWEK = 1.0

# Pobranie z wrzesnia 2026 — ostatnie, w ktorym usluga podawala liczbe
# kondygnacji dla powiatu myslenickiego (4 117 budynkow). W grudniu 2026
# pola KONDYGNACJE_* przychodza tam puste; powiat krakowski i Krakow nie
# podawaly ich nigdy. Uzupelniamy z tego pliku budynki o tym samym
# identyfikatorze i obrysie (patrz uzupelnij_kondygnacje).
POPRZEDNIE_KONDYGNACJE = "_pobrane/budynki-2026.09/budynki.gpkg"
POLA_KONDYGNACJI = ["KONDYGNACJE_NADZIEMNE", "KONDYGNACJE_PODZIEMNE"]
# Czesc wspolna / suma obrysow — ponizej tego to juz inny budynek pod tym
# samym numerem (przebudowa, nowy pomiar), wiec stara liczba nie pasuje.
ZGODNOSC_OBRYSU = 0.9


def korytarz():
  """Korytarz i lacznice wszystkich wydan i wariantow + najdalsza strefa."""
  slady = []
  for wersja in wersje.policzone():
    katalog = wersje.katalog_wynikow(wersja)
    for sciezka in sorted(glob.glob(os.path.join(katalog, "wariant-*-slad.gpkg"))):
      for warstwa in ("korytarz", "lacznice"):
        try:
          warstwy = gpd.read_file(sciezka, layer=warstwa)
        except Exception:
          continue      # wariant bez lacznic
        slady.append(shapely.union_all(warstwy.geometry.values))
    print("  slady wydania {}".format(wersja))
  if not slady:
    raise SystemExit(
        "Brak plikow {}/{}*/wariant-*-slad.gpkg — policz najpierw slady:\n"
        "  ./uruchom.sh".format(wersje.WYNIKI, wersje.PRZEDROSTEK))
  return shapely.buffer(shapely.union_all(slady), max(consts.STREFY))


def filtr_prostokata(granice):
  """Filtr WFS dla prostokata. Pary wspolrzednych ida jako 'northing easting'."""
  minx, miny, maxx, maxy = granice
  rogi = [(minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy), (minx, miny)]
  pozycje = " ".join("{:.2f} {:.2f}".format(y, x) for x, y in rogi)
  return (
      "<fes:Filter><fes:Intersects>"
      "<fes:ValueReference>ms:msGeometry</fes:ValueReference>"
      '<gml:Polygon srsName="{}" gml:id="P1">'
      "<gml:exterior><gml:LinearRing><gml:posList>{}</gml:posList>"
      "</gml:LinearRing></gml:exterior>"
      "</gml:Polygon></fes:Intersects></fes:Filter>".format(CRS_URN, pozycje))


def adres(filtr, warstwa=WARSTWA, **dodatkowe):
  parametry = {
      "service": "wfs",
      "request": "GetFeature",
      "version": "2.0.0",
      "srsname": CRS_URN,
      "typenames": warstwa,
      "filter": filtr,
  }
  parametry.update(dodatkowe)
  return SERWIS + "?" + urllib.parse.urlencode(parametry)


def pobierz(url, opis):
  """Pobiera adres, ponawiajac przy bledzie sieci z rosnaca przerwa."""
  for proba in range(1, PROBY + 1):
    try:
      with urllib.request.urlopen(url, timeout=LIMIT_CZASU) as odpowiedz:
        return odpowiedz.read()
    except (urllib.error.URLError, OSError) as blad:
      if proba == PROBY:
        raise SystemExit("\n{}: nie udalo sie po {} probach ({})".format(
            opis, PROBY, blad))
      # Usluga potrafi zrywac polaczenia seriami — krotkie ponowienia nie wystarczaja.
      czekaj = 15 * proba
      print("\n  {} — {}; ponawiam za {} s (proba {}/{})".format(
          opis, str(blad)[:60], czekaj, proba + 1, PROBY))
      time.sleep(czekaj)


def ile_obiektow(filtr, warstwa=WARSTWA):
  tresc = pobierz(adres(filtr, warstwa, resulttype="hits"), "zliczanie obiektow")
  dopasowanie = re.search(rb'numberMatched="(\d+)"', tresc)
  return int(dopasowanie.group(1)) if dopasowanie else None


def pobierz_strony(filtr, razem, od_nowa=False, przedrostek="strona",
                   warstwa=WARSTWA, katalog=KATALOG_STRON):
  """Pobiera kolejne strony wynikow. Gotowe strony pomija, wiec da sie wznowic.

  Tylko awaryjnie — patrz pobierz_kafle, dlaczego stronicowanie gubi obiekty."""
  os.makedirs(katalog, exist_ok=True)
  pliki = []
  indeks = 0
  numer = 0
  while True:
    numer += 1
    plik = os.path.join(katalog, "{}-{:06d}.gml".format(przedrostek, indeks))
    pliki.append(plik)

    if os.path.exists(plik) and os.path.getsize(plik) > 0 and not od_nowa:
      zwrocone = NA_STRONE
      print("  strona {:>3} (od {:>6}) — juz pobrana".format(numer, indeks))
    else:
      url = adres(filtr, warstwa, count=str(NA_STRONE), startindex=str(indeks))
      start = time.time()
      tresc = pobierz(url, "strona od {}".format(indeks))
      dopasowanie = re.search(rb'numberReturned="(\d+)"', tresc)
      zwrocone = int(dopasowanie.group(1)) if dopasowanie else 0
      if zwrocone:
        with open(plik, "wb") as f:
          f.write(tresc)
      else:
        pliki.pop()
      print("  strona {:>3} (od {:>6}) — {:>4} obiektow, {:.1f} MB, {:.1f}s".format(
          numer, indeks, zwrocone, len(tresc) / 1048576, time.time() - start))
      time.sleep(PRZERWA)

    indeks += NA_STRONE
    if zwrocone < NA_STRONE:
      break
    if razem and indeks >= razem:
      break
  return pliki


def pobierz_kafle(granice, obszar, od_nowa=False, glebokosc=0, licznik=None,
                  warstwa=WARSTWA, katalog=KATALOG_STRON):
  """Pobiera prostokat kaflami, z ktorych kazdy miesci sie w jednym zadaniu.

  Stronicowanie (startindex) tej uslugi gubi obiekty: usluga zbiorcza sklada
  odpowiedz z serwisow powiatowych i nie trzyma stalej kolejnosci miedzy
  zadaniami, wiec kolejne strony czesciowo sie powtarzaja, a czesci obiektow
  nie ma na zadnej. W grudniu 2026 na 60 216 pobranych obiektow 2 577 bylo
  powtorzeniami, a w samych Myslenicach brakowalo 366 budynkow, ktore
  w ewidencji sa. Dzielimy wiec prostokat na cwiartki tak dlugo, az kafel ma
  mniej niz NA_STRONE obiektow, i kazdy pobieramy jednym zadaniem. Kafle,
  ktore nie dotykaja korytarza, pomijamy w ogole. Tak samo dla dzialek
  (warstwa ms:dzialki, patrz pobierz_dzialki.py)."""
  if licznik is None:
    licznik = {"kafli": 0, "obiektow": 0}
  if not shapely.intersects(shapely.box(*granice), obszar):
    return []
  minx, miny, maxx, maxy = granice
  plik = os.path.join(katalog, "kafel-{:.0f}-{:.0f}-{:.0f}-{:.0f}.gml".format(
      minx, miny, maxx, maxy))
  if os.path.exists(plik) and os.path.getsize(plik) > 0 and not od_nowa:
    return [plik]

  filtr = filtr_prostokata(granice)
  razem = ile_obiektow(filtr, warstwa)
  time.sleep(PRZERWA)
  if razem is None or razem >= NA_STRONE:
    if glebokosc >= 14 or razem is None:
      # Nie da sie (albo nie wiadomo, czy trzeba) dzielic dalej — zostaje
      # stronicowanie, z jego wada, ale tylko dla tego kafla.
      print("  kafel {:.0f} {:.0f}: {} obiektow, stronicuje".format(minx, miny, razem))
      return pobierz_strony(filtr, razem, od_nowa=od_nowa,
                            przedrostek=os.path.basename(plik)[:-4],
                            warstwa=warstwa, katalog=katalog)
    sx, sy = (minx + maxx) / 2, (miny + maxy) / 2
    pliki = []
    for cwiartka in ((minx, miny, sx, sy), (sx, miny, maxx, sy),
                     (minx, sy, sx, maxy), (sx, sy, maxx, maxy)):
      pliki += pobierz_kafle(cwiartka, obszar, od_nowa, glebokosc + 1, licznik,
                             warstwa, katalog)
    return pliki
  if not razem:
    return []

  os.makedirs(katalog, exist_ok=True)
  start = time.time()
  tresc = pobierz(adres(filtr, warstwa, count=str(NA_STRONE)),
                  "kafel {:.0f} {:.0f}".format(minx, miny))
  dopasowanie = re.search(rb'numberReturned="(\d+)"', tresc)
  zwrocone = int(dopasowanie.group(1)) if dopasowanie else 0
  if zwrocone != razem:
    raise SystemExit("kafel {}: serwer zapowiedzial {} obiektow, a zwrocil {}".format(
        [round(v) for v in granice], razem, zwrocone))
  with open(plik, "wb") as f:
    f.write(tresc)
  licznik["kafli"] += 1
  licznik["obiektow"] += zwrocone
  print("  kafel {:>3}: {:>4} obiektow, {:.1f} MB, {:.1f}s (razem {})".format(
      licznik["kafli"], zwrocone, len(tresc) / 1048576, time.time() - start,
      licznik["obiektow"]))
  time.sleep(PRZERWA)
  return [plik]


def zloz(pliki, obszar):
  """Laczy strony, odsiewa powtorzenia i przycina do wlasciwego ksztaltu."""
  kawalki = []
  for plik in pliki:
    if not os.path.exists(plik):
      continue
    try:
      gdf = gpd.read_file(plik)
    except Exception as blad:
      print("  pomijam {} — {}".format(os.path.basename(plik), str(blad)[:60]))
      continue
    if not gdf.empty:
      kawalki.append(gdf)
  if not kawalki:
    raise SystemExit("Nie udalo sie odczytac zadnej strony.")

  budynki = gpd.GeoDataFrame(
      pd.concat(kawalki, ignore_index=True), crs=kawalki[0].crs)
  przed = len(budynki)

  # Usluga zapisuje braki jako literal "None" — zamieniamy na prawdziwy brak,
  # inaczej napis wedruje dalej do raportow i podpisow na mapie.
  # Bez sprawdzania dtype: pyogrio zwraca kolumny tekstowe jako "str",
  # a nie "object", wiec warunek na object cicho by je pominal.
  for kolumna in budynki.columns:
    if kolumna == "geometry":
      continue
    kol = budynki[kolumna]
    budynki[kolumna] = kol.where(kol.astype(str) != "None", None)

  # ID_BUDYNKU i gml_id bywaja doslownie "None", wiec kluczem jest geometria.
  budynki = budynki[budynki.geometry.notna() & ~budynki.geometry.is_empty]
  budynki = budynki.loc[~budynki.geometry.apply(lambda g: g.wkb).duplicated()]
  po_odsianiu = len(budynki)

  budynki = budynki.to_crs(consts.CRS_METRYCZNY)
  trafienia = budynki.sindex.query(obszar, predicate="intersects")
  budynki = budynki.iloc[sorted(trafienia)].reset_index(drop=True)

  print("\n  wczytano {} obiektow, po odsianiu powtorzen {}, w korytarzu {}".format(
      przed, po_odsianiu, len(budynki)))
  return budynki


def uzupelnij_kondygnacje(budynki, sciezka=POPRZEDNIE_KONDYGNACJE):
  """Liczba kondygnacji z poprzedniego pobrania tam, gdzie teraz jej brak.

  Bierze tylko budynek o tym samym ID_BUDYNKU, ktorego obrys pokrywa sie
  z obecnym co najmniej w ZGODNOSC_OBRYSU, i tylko prawdziwa liczbe — nie
  "brak_uprawnień". Bez pliku z wrzesnia zostawia dane bez zmian."""
  if not os.path.exists(sciezka):
    print("  brak {} — kondygnacje tylko z biezacego pobrania".format(sciezka))
    return budynki
  stare = gpd.read_file(sciezka).to_crs(budynki.crs)
  znane = stare[POLA_KONDYGNACJI[0]].notna() & (
      stare[POLA_KONDYGNACJI[0]] != "brak_uprawnień")
  stare = stare[znane & stare["ID_BUDYNKU"].notna()].drop_duplicates("ID_BUDYNKU")
  stare = stare.set_index("ID_BUDYNKU")

  puste = budynki[POLA_KONDYGNACJI[0]].isna() & budynki["ID_BUDYNKU"].isin(stare.index)
  kandydaci = budynki[puste]
  poprzednie = stare.loc[kandydaci["ID_BUDYNKU"]]
  obecne = kandydaci.geometry.values
  dawne = poprzednie.geometry.values
  zgodnosc = (shapely.area(shapely.intersection(obecne, dawne))
              / shapely.area(shapely.union(obecne, dawne)))
  wybrane = kandydaci.index[zgodnosc >= ZGODNOSC_OBRYSU]
  for pole in POLA_KONDYGNACJI:
    budynki.loc[wybrane, pole] = stare.loc[
        budynki.loc[wybrane, "ID_BUDYNKU"], pole].values
  print("  kondygnacje z {}: {} budynkow (odrzucone przez obrys: {})".format(
      sciezka, len(wybrane), len(kandydaci) - len(wybrane)))
  return budynki


def braki_zasiegu(obszar, zasieg):
  """Czesc obszaru poza zasiegiem, bez okruchow mniejszych niz MIN_SKRAWEK."""
  braki = shapely.difference(obszar, zasieg)
  czesci = [c for c in shapely.get_parts(braki) if shapely.area(c) >= MIN_SKRAWEK]
  return shapely.union_all(czesci) if czesci else None


def zapisz_zasieg(sciezka, zasieg, warstwa=WARSTWA_ZASIEGU):
  gpd.GeoDataFrame(geometry=[zasieg], crs=consts.CRS_METRYCZNY).to_file(
      sciezka, driver="GPKG", layer=warstwa, mode="w")


def wczytaj_zasieg(sciezka, warstwa=WARSTWA_ZASIEGU):
  """Zasieg zapisany przy poprzednim pobraniu (None, gdy go nie ma)."""
  if not os.path.exists(sciezka) or warstwa not in gpd.list_layers(sciezka)["name"].values:
    return None
  return shapely.union_all(gpd.read_file(sciezka, layer=warstwa).geometry.values)


def sprawdz_polozenie(budynki, obszar):
  """Kontrola kolejnosci osi — zla zamiana daje budynki gdzie indziej w Polsce."""
  if budynki.empty:
    raise SystemExit(
        "Zaden budynek nie trafil w korytarz. Najczestsza przyczyna to odwrocona\n"
        "kolejnosc osi w filtrze (ma byc 'northing easting').")
  wlasne = shapely.bounds(obszar)
  ich = budynki.total_bounds
  print("  korytarz : {:.0f} {:.0f} .. {:.0f} {:.0f}".format(*wlasne))
  print("  budynki  : {:.0f} {:.0f} .. {:.0f} {:.0f}".format(*ich))


parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--od-nowa", action="store_true",
                    help="Pobierz wszystkie strony na nowo, ignorujac cache")
parser.add_argument("--zostaw-strony", action="store_true",
                    help="Nie kasuj pobranych stron GML po zlozeniu wyniku")
parser.add_argument("--uzupelnij", action="store_true",
                    help="Pobierz tylko obszar poza warstwa zasiegu w {}".format(WYNIK))

if __name__ == "__main__":
  args = parser.parse_args()

  obszar = korytarz()
  granice = shapely.bounds(obszar)
  print("Korytarz wszystkich wydan i wariantow + {} m:".format(max(consts.STREFY)))
  print("  powierzchnia {:.1f} km2, prostokat odpytania {:.1f} km2".format(
      shapely.area(obszar) / 1e6,
      (granice[2] - granice[0]) * (granice[3] - granice[1]) / 1e6))

  # Prostokat opisany na korytarzu bywa kilka razy wiekszy od niego (trasa
  # idzie skosem), ale nie sto razy. W grudniu 2026 jedna obca linia
  # w lacznicach wariantu D (wspolrzedne z innego ukladu) rozciagnela go na pol
  # Polski: serwer zglosil 7,5 mln budynkow i po 1,1 mln zerwal polaczenie.
  stosunek = (granice[2] - granice[0]) * (granice[3] - granice[1]) / shapely.area(obszar)
  if stosunek > 20:
    raise SystemExit(
        "Prostokat odpytania jest {:.0f} razy wiekszy od korytarza — pewnie "
        "geometria spoza trasy w ktoryms sladzie. Granice: {}".format(
            stosunek, [round(v) for v in granice]))
  if args.uzupelnij:
    zasieg = wczytaj_zasieg(WYNIK)
    if zasieg is None:
      raise SystemExit("{} nie ma warstwy {} — pobierz calosc bez --uzupelnij".format(
          WYNIK, WARSTWA_ZASIEGU))
    braki = braki_zasiegu(obszar, zasieg)
    if braki is None:
      print("  korytarz miesci sie w zasiegu {} — nic do pobrania".format(WYNIK))
      sys.exit(0)
    print("  poza zasiegiem: {:.2f} ha w {} kawalkach".format(
        shapely.area(braki) / 1e4, len(shapely.get_parts(braki))))
    obecne = gpd.read_file(WYNIK, layer="budynki")
    pliki = pobierz_kafle(shapely.bounds(braki), braki, od_nowa=args.od_nowa)
    nowe = (uzupelnij_kondygnacje(zloz(pliki, braki)) if pliki
            else obecne.iloc[:0])
    nowe = nowe.to_crs(obecne.crs)
    # Budynek na granicy skrawka przychodzi drugi raz; zostaje stara wersja
    # (ma juz kondygnacje), tak samo gdy ewidencja zmienila mu od tej pory obrys.
    nowe = nowe[~nowe["ID_BUDYNKU"].isin(obecne["ID_BUDYNKU"].dropna())]
    budynki = gpd.GeoDataFrame(pd.concat([obecne, nowe], ignore_index=True),
                               crs=obecne.crs)
    budynki = budynki.loc[~budynki.geometry.apply(lambda g: g.wkb).duplicated()]
    print("  dopisane budynki: {}".format(len(budynki) - len(obecne)))
    zasieg = shapely.union_all([zasieg, obszar])
  else:
    razem = ile_obiektow(filtr_prostokata(granice))
    print("  obiektow w prostokacie: {}\n".format(razem if razem else "nieznana liczba"))
    pliki = pobierz_kafle(granice, obszar, od_nowa=args.od_nowa)
    budynki = zloz(pliki, obszar)
    sprawdz_polozenie(budynki, obszar)
    budynki = uzupelnij_kondygnacje(budynki)
    zasieg = obszar

  os.makedirs(KATALOG, exist_ok=True)
  budynki.to_file(WYNIK, driver="GPKG", layer="budynki", mode="w")
  zapisz_zasieg(WYNIK, zasieg)
  print("\nZapisano {} ({} budynkow, {:.1f} MB)".format(
      WYNIK, len(budynki), os.path.getsize(WYNIK) / 1048576))

  if not args.zostaw_strony:
    for plik in pliki:
      # .gfs to opis schematu, ktory GDAL zapisuje obok czytanego GML.
      for sciezka in (plik, os.path.splitext(plik)[0] + ".gfs"):
        if os.path.exists(sciezka):
          os.remove(sciezka)
    if os.path.isdir(KATALOG_STRON) and not os.listdir(KATALOG_STRON):
      os.rmdir(KATALOG_STRON)
