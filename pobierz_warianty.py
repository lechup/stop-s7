"""Pobiera warstwy wariantow S7 z serwisow konsultacyjnych STES.

Materialy konsultacyjne wystawione sa jako eksporty qgis2web — kazda warstwa to
plik JS z GeoJSON-em w srodku. Zrodlo jest wyrazie lepsze od plikow GML, ktorych
uzywalismy wczesniej:

  - ma warstwe skarp dla WSZYSTKICH wariantow, takze dla B, ktory w GML-u jej nie
    mial i przez to wymagal szacowania,
  - skarpy sa jedna spojna warstwa zamiast pokawalkowanych part_aa..part_ad,
  - dochodza warstwy, ktorych nie bylo wcale: krawedzie jezdni, dzialki
    ewidencyjne, osuwiska, tereny zalewowe, obszary chronione, kilometraz,
  - GeoJSON zamiast GML, wiec odpada konwersja i pliki .gfs.

Os trasy jest identyczna co do wspolrzednej z dotychczasowa (odleglosc
Hausdorffa 0,00 m), wiec to ten sam zestaw danych w lepszej formie, a nie
zmieniony przebieg.

UWAGA: numeracja warstw rozni sie miedzy wariantami (skarpy_24 w A-C, skarpy_21
w D i F, skarpy_22 w E), wiec nazwy odkrywamy z HTML-a strony, a nie zgadujemy.

Wydania. Serwisy bywaja podmieniane w miejscu, pod tymi samymi adresami, wiec
wersje ustalamy z naglowka Last-Modified stron wariantow (najpozniejsza data,
czas polski) i wszystko — cache pobranych plikow i zlozone GPKG — trafia do
katalogow tego wydania (wersje.py). Dzieki temu nowe wydanie nie dostanie po
cichu plikow starego z cache'u, a stare zostaje do porownania.

Jakie warianty ma wydanie, tez odkrywamy: sprawdzamy adresy wariant-wa ...
wariant-wz i bierzemy te, ktore odpowiadaja.

Uruchomienie:
    .venv/bin/python pobierz_warianty.py              # biezace wydanie, wszystkie warianty
    .venv/bin/python pobierz_warianty.py --wariant A --wariant B
    .venv/bin/python pobierz_warianty.py --sprawdz    # tylko: ktore wydanie i warianty
    .venv/bin/python pobierz_warianty.py --adres "https://nowy-{}.example.pl/" --stes 2026.12.11
"""

import argparse
import email.utils
import json
import os
import re
import string
import time
import urllib.error
import urllib.request
import zoneinfo

import geopandas as gpd

import consts
import wersje

# {} to litera wariantu malymi literami.
ADRES = "https://wariant-w{}.s7-krakow-myslenice-stes.pl/"
PRZERWA = 0.5          # [s] miedzy pobraniami — nie dobijamy sie do serwisu
LIMIT_CZASU = 300
PROBY = 3

# Nazwa warstwy w serwisie (bez koncowego _NN) -> nazwa warstwy w naszym GPKG.
# Rola decyduje o tym, jak warstwa jest uzywana; nazwy trzymamy po polsku,
# bo tak samo nazywaja sie w raportach i na mapie.
ROLE = {
    "otrasyS7": "os",
    "otrasyBDI": "os_bdi",
    "otrasyS7wtunelu": "os_tunel",
    "otrasyBDIwtunelu": "os_tunel_bdi",
    "pobocze": "jezdnia",
    "krawdziejezdni": "krawedzie",
    "skarpy": "skarpy",
    "projektowanetunele": "tunele",
    "projektowaneestakadyimosty": "estakady",
    "proponowanalokalizacjaMOP": "mop",
    "proponowanyukaddrogowywzwdrogowych": "uklad_wezlow",
    "proponowanalokalizacjawzwdrogowych": "wezly",
    "nazwywzwdrogowych": "nazwy_wezlow",
    "schematizakresbudowylubprzebudowy": "zakres_budowy",
    "kilometraco1km": "kilometraz_1km",
    "kilometraco100m": "kilometraz_100m",
    "granicedziaekewidencyjnych": "dzialki",
    "graniceobrbwewidencyjnych": "obreby",
    "granicegmin": "gminy",
    "granicepowiatw": "powiaty",
    "obszaryosuwisk": "osuwiska",
    "obszaryzagrooneruchamimasowymi": "ruchy_masowe",
    "terenychronioneprzyrodniczo": "chronione",
    "pomnikiprzyrody": "pomniki_przyrody",
    "S52BielskoBiaaGogoczw": "s52",
}
# Warstwy powodziowe maja bardzo dluga, niestabilna nazwe — dopasowujemy wzorcem.
WZORZEC_POWODZI = re.compile(r"^zakresterenwzagroonychpowodzi")

# Warstwy kontekstowe sa BAJT W BAJT identyczne we wszystkich wariantach
# (sprawdzone sumami sha256 pobranych plikow). Trzymanie ich w szesciu kopiach
# kosztowaloby 255 MB nadmiaru, wiec ida do osobnego pliku kontekst.gpkg.
WSPOLNE = {
    "s52", "gminy", "obreby", "powiaty", "osuwiska", "ruchy_masowe",
    "pomniki_przyrody", "chronione", "powodz",
}
PLIK_KONTEKSTU = "kontekst.gpkg"

# Bez tych rol slad drogi nie powstanie albo powstanie bez czesci — a raport
# policzylby sie mimo to, tyle ze na niepelnej geometrii.
WYMAGANE_ROLE = ["os", "jezdnia", "skarpy"]


def rola_warstwy(nazwa_pliku):
  """Zamienia 'skarpy_24.js' na nazwe warstwy w GPKG albo None, gdy pomijamy."""
  podstawa = re.sub(r"_\d+$", "", nazwa_pliku.removesuffix(".js"))
  if WZORZEC_POWODZI.match(podstawa):
    return "powodz"
  return ROLE.get(podstawa)


def naglowki(adres):
  """Status i Last-Modified strony (None, gdy nie odpowiada)."""
  zadanie = urllib.request.Request(adres, method="HEAD")
  try:
    with urllib.request.urlopen(zadanie, timeout=60) as odpowiedz:
      return odpowiedz.status, odpowiedz.headers.get("Last-Modified")
  except (urllib.error.URLError, OSError):
    return None, None


def odkryj_warianty(adres):
  """Warianty, ktorych strony odpowiadaja: {litera: data Last-Modified}."""
  znalezione = {}
  for litera in string.ascii_uppercase:
    status, zmiana = naglowki(adres.format(litera.lower()))
    if status == 200:
      znalezione[litera] = zmiana
    time.sleep(PRZERWA / 5)
  return znalezione


def wersja_wydania(daty):
  """Wersja z naglowkow Last-Modified: najpozniejsza data, czas polski.

  Strony wariantow roznia sie o dni (w wydaniu 2025.11.03: A-D 3 listopada,
  E i F 30 pazdziernika) — wydanie jest gotowe dopiero z ostatnia z nich."""
  strefa = zoneinfo.ZoneInfo("Europe/Warsaw")
  przeliczone = [email.utils.parsedate_to_datetime(d).astimezone(strefa)
                 for d in daty if d]
  if not przeliczone:
    return None
  return wersje.z_daty(max(przeliczone))


def pobierz(adres, opis):
  for proba in range(1, PROBY + 1):
    try:
      with urllib.request.urlopen(adres, timeout=LIMIT_CZASU) as odpowiedz:
        return odpowiedz.read()
    except (urllib.error.URLError, OSError) as blad:
      if proba == PROBY:
        raise SystemExit("\n{}: nie udalo sie po {} probach ({})".format(
            opis, PROBY, blad))
      print("\n  {} — {}; ponawiam".format(opis, str(blad)[:60]))
      time.sleep(3 * proba)


def nazwy_warstw(adres, wariant):
  """Odkrywa warstwy ze strony wariantu — numeracja rozni sie miedzy nimi."""
  html = pobierz(adres.format(wariant.lower()),
                 "strona wariantu {}".format(wariant)).decode("utf-8", "replace")
  return sorted(set(re.findall(r'src="layers/([^"]+\.js)"', html)))


def wczytaj_warstwe(tresc):
  """Wyluskuje GeoJSON z 'var json_nazwa = {...};'."""
  tekst = tresc.decode("utf-8", "replace")
  dopasowanie = re.search(r"=\s*(\{.*\})\s*;?\s*$", tekst, re.S)
  if not dopasowanie:
    return None
  return json.loads(dopasowanie.group(1))


def sciezka_cache(wariant, plik):
  return os.path.join(wersje.katalog_pobranych(), wariant, plik)


def pobierz_wariant(adres, wariant, postep=print):
  """Pobiera rozpoznane warstwy wariantu do cache'u wydania.

  Zwraca ({rola: [sciezki]}, [pominiete pliki]). Pominiete wypisujemy, bo
  zmiana nazwy warstwy w nowym wydaniu (np. skarp) bez tego przeszlaby
  niezauwazona — slad policzylby sie po prostu bez niej."""
  os.makedirs(os.path.join(wersje.katalog_pobranych(), wariant), exist_ok=True)
  zebrane = {}
  pominiete = []
  for plik in nazwy_warstw(adres, wariant):
    rola = rola_warstwy(plik)
    if not rola:
      pominiete.append(plik)
      continue
    cel = sciezka_cache(wariant, plik)
    if os.path.exists(cel) and os.path.getsize(cel) > 0:
      postep("    {:<22} z cache".format(rola))
    else:
      tresc = pobierz(adres.format(wariant.lower()) + "layers/" + plik,
                      "{} / {}".format(wariant, plik))
      with open(cel, "wb") as f:
        f.write(tresc)
      postep("    {:<22} {:>8.1f} kB".format(rola, len(tresc) / 1024))
      time.sleep(PRZERWA)
    # Kilka plikow moze mapowac sie na te sama role (np. dwie osie tunelowe).
    zebrane.setdefault(rola, []).append(cel)
  return zebrane, pominiete


def wczytaj_role(pliki):
  """Laczy pliki jednej roli w GeoDataFrame w ukladzie metrycznym."""
  kawalki = []
  for sciezka in pliki:
    with open(sciezka, "rb") as f:
      dane = wczytaj_warstwe(f.read())
    if not dane or not dane.get("features"):
      continue
    kawalki.append(gpd.GeoDataFrame.from_features(dane["features"], crs=4326))
  if not kawalki:
    return None
  import pandas as pd
  gdf = kawalki[0] if len(kawalki) == 1 else gpd.GeoDataFrame(
      pd.concat(kawalki, ignore_index=True), crs=4326)
  gdf = gdf.to_crs(consts.CRS_METRYCZNY)
  # qgis2web niesie atrybuty z DXF-a; zostawiamy tylko te, ktore cos znacza.
  zbedne = [k for k in ("PaperSpace", "SubClasses", "EntityHandle", "Linetype")
            if k in gdf.columns]
  return gdf.drop(columns=zbedne)


def zloz_kontekst(zebrane, postep=print):
  """Sklada warstwy wspolne dla wszystkich wariantow w jeden plik."""
  os.makedirs(wersje.katalog_danych(), exist_ok=True)
  cel = os.path.join(wersje.katalog_danych(), PLIK_KONTEKSTU)
  if os.path.exists(cel):
    return cel, 0
  zapisane = 0
  for rola in sorted(WSPOLNE):
    if rola not in zebrane:
      continue
    gdf = wczytaj_role(zebrane[rola])
    if gdf is None:
      continue
    gdf.to_file(cel, driver="GPKG", layer=rola, mode="a" if zapisane else "w")
    zapisane += 1
    postep("    {:<22} {:>7} obiektow".format(rola, len(gdf)))
  return cel, zapisane


def zloz_gpkg(wariant, zebrane, postep=print):
  """Sklada warstwy WLASNE wariantu w jeden GPKG w ukladzie metrycznym."""
  os.makedirs(wersje.katalog_danych(), exist_ok=True)
  cel = os.path.join(wersje.katalog_danych(), "wariant-{}.gpkg".format(wariant))
  if os.path.exists(cel):
    os.remove(cel)

  zapisane = 0
  for rola, pliki in sorted(zebrane.items()):
    if rola in WSPOLNE:
      continue
    gdf = wczytaj_role(pliki)
    if gdf is None:
      continue
    gdf.to_file(cel, driver="GPKG", layer=rola, mode="a" if zapisane else "w")
    zapisane += 1
    postep("    {:<22} {:>7} obiektow".format(rola, len(gdf)))
  return cel, zapisane


parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--wariant", action="append", type=str.upper,
                    help="Ogranicz do wybranych wariantow; domyslnie wszystkie, "
                         "ktorych strony odpowiadaja")
parser.add_argument("--adres", default=ADRES,
                    help="Wzor adresu strony wariantu, {} = litera malymi "
                         "literami (domyslnie: %(default)s)")
parser.add_argument("--stes", metavar="WERSJA",
                    help="Wersja wydania, gdy nie da sie jej ustalic "
                         "z Last-Modified albo trzeba ja nadpisac")
parser.add_argument("--sprawdz", action="store_true",
                    help="Tylko pokaz wydanie i warianty, niczego nie pobieraj")

if __name__ == "__main__":
  args = parser.parse_args()

  print("Sprawdzam warianty pod {}".format(args.adres.format("?")))
  if args.wariant:
    znalezione = {w: naglowki(args.adres.format(w.lower())) for w in args.wariant}
    brak = [w for w, (status, _) in znalezione.items() if status != 200]
    if brak:
      raise SystemExit("Nie odpowiadaja strony wariantow: {}".format(", ".join(brak)))
    daty = {w: zmiana for w, (_, zmiana) in znalezione.items()}
  else:
    daty = odkryj_warianty(args.adres)
  if not daty:
    raise SystemExit("Zadna strona wariantu nie odpowiada.")
  for wariant, zmiana in daty.items():
    print("  {}: Last-Modified {}".format(wariant, zmiana or "brak"))

  wykryta = wersja_wydania(daty.values())
  wersja = wersje.sprawdz(args.stes) if args.stes else wykryta
  if not wersja:
    raise SystemExit("Serwis nie podaje Last-Modified — wskaz wydanie: --stes RRRR.MM.DD")
  if args.stes and wykryta and args.stes != wykryta:
    print("  UWAGA: naglowki wskazuja wydanie {}, zapisuje jako {}".format(
        wykryta, args.stes))
  znane = wersje.dostepne()
  print("\nWydanie {}{}".format(
      wersja, " — juz pobrane, uzupelniam" if wersja in znane else " — NOWE"))
  if znane:
    print("Lokalnie: {}".format(", ".join(znane)))
  if args.sprawdz:
    raise SystemExit(0)

  # Od tej chwili wszystkie sciezki (cache, GPKG) ida do katalogow wydania.
  wersje.ustaw(wersja, musi_istniec=False)
  kontekst_zlozony = False
  niekompletne = {}
  for wariant in daty:
    print("\nWariant {}:".format(wariant))
    zebrane, pominiete = pobierz_wariant(args.adres, wariant)
    if pominiete:
      print("  nierozpoznane warstwy (pominiete): {}".format(", ".join(pominiete)))
    braki = [r for r in WYMAGANE_ROLE if r not in zebrane]
    if braki:
      niekompletne[wariant] = braki
      print("  BRAK warstw: {} — GPKG nie powstanie".format(", ".join(braki)))
      continue
    print("  skladam GPKG:")
    cel, ile = zloz_gpkg(wariant, zebrane)
    print("  -> {} ({} warstw, {:.1f} MB)".format(
        cel, ile, os.path.getsize(cel) / 1048576))

    if not kontekst_zlozony:
      sciezka = os.path.join(wersje.katalog_danych(), PLIK_KONTEKSTU)
      if not os.path.exists(sciezka):
        print("  skladam warstwy wspolne (raz dla wszystkich wariantow):")
        sciezka, ile_k = zloz_kontekst(zebrane)
        print("  -> {} ({} warstw, {:.1f} MB)".format(
            sciezka, ile_k, os.path.getsize(sciezka) / 1048576))
      kontekst_zlozony = True

  if niekompletne:
    # Najpewniej nowe wydanie zmienilo nazwy warstw — wtedy trzeba dopisac je
    # do ROLE, a nie liczyc dalej na tym, co sie rozpoznalo.
    raise SystemExit(
        "\nWarianty bez wymaganych warstw: {}.\nSprawdz nierozpoznane warstwy "
        "wyzej i dopisz ich nazwy do ROLE.".format(
            "; ".join("{} ({})".format(w, ", ".join(b))
                      for w, b in niekompletne.items())))
  print("\nGotowe: {}".format(wersje.opis(wersja)))
