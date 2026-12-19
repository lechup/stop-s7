"""Pobiera dzialki ewidencyjne z EGiB (WFS GUGiK) dla wydania STES bez dzialek.

Wydanie 2025.11.03 ma dzialki w materialach STES (warstwa "dzialki" w pliku
wariantu). Wydanie 2026.12.11 GDDKiA pokazala tylko na arkuszach 1:10 000,
ktore ewidencji nie niosa — ale te same dzialki wystawia usluga zbiorcza
EGiB, z ktorej bierzemy budynki. Skrypt pobiera je w promieniu ZASIEG od
korytarzy wszystkich wariantow wydania i zapisuje warstwe "dzialki" do
kazdego warianty/stes-<data>/wariant-X.gpkg, w ukladzie kolumn z materialow
STES. Dalej licza sie tak samo jak tamte: zajecie, strefy, mapa, wyszukiwarka.

Zasieg to 500 m, tyle co promien wyszukiwarki: dzialki STES siegaly 300-500 m
od trasy (95% do ok. 330 m), a dzialka bez zabudowy nie ma adresu, wiec
wlasciciel moze ja sprawdzic tylko w wyszukiwarce dzialek.

Kafle i ich pamiec podreczna jak w pobierz_budynki.py (stronicowanie uslugi
gubi obiekty). Kafle leza w _pobrane/stes-<data>/dzialki-kafle/ i zostaja po
pobraniu, wiec przerwane pobieranie da sie wznowic.

Obszar, ktory pobranie objelo, zostaje w warianty/stes-<data>/dzialki-zasieg.gpkg.
Po zmianie trasy --uzupelnij pobiera tylko dzialki z czesci nowego obszaru poza
nim, a warstwy wariantow sklada na nowo z juz pobranych i dociagnietych.

Uruchomienie (najpierw ./uruchom.sh dla tego wydania — zasieg bierze sie
z policzonych sladow):
    .venv/bin/python pobierz_dzialki.py               # najnowsze wydanie
    .venv/bin/python pobierz_dzialki.py --stes 2026.12.11
    .venv/bin/python pobierz_dzialki.py --stes 2026.12.11 --uzupelnij
"""

import argparse
import glob
import os
import re

import geopandas as gpd
import pandas as pd
import shapely

import consts
import pobierz_budynki as egib
import wersje

WARSTWA = "ms:dzialki"
ZASIEG = 500  # [m] od korytarza

# Nazwy jednostek tak, jak podaja je materialy STES, zeby dzialki z obu wydan
# podpisywaly sie na mapie tak samo. Klucz to poczatek identyfikatora dzialki
# (TERYT jednostki ewidencyjnej). Jednostki spoza tej listy dostaja nazwe
# gminy z EGiB bez dopisku rodzaju ("Myślenice - G" -> "Myślenice").
GMINY = {
    "120609_2": "Mogilany",
    "120614_4": "Świątniki Górne",
    "120614_5": "Świątniki Górne",
    "120903_4": "Myślenice",
    "120903_5": "Myślenice",
    "120904_2": "Pcim",
    "120906_2": "Siepraw",
    "121905_4": "Wieliczka",
    "121905_5": "Wieliczka",
    "126104_9": "Kraków (miasto)",
}
POWIATY = {
    "1206": "powiat krakowski",
    "1209": "powiat myślenicki",
    "1219": "powiat wielicki",
    "1261": "powiat Kraków",
}
KOLUMNY = ["wojewodztw", "powiat", "gmina", "obreb", "arkusz", "nr_dzialki",
           "teryt", "pow_m2"]


def korytarze(wersja):
  """Zasieg drogi kazdego wariantu wydania (korytarz razem z lacznicami)."""
  wynik = {}
  katalog = wersje.katalog_wynikow(wersja)
  for sciezka in sorted(glob.glob(os.path.join(katalog, "wariant-*-slad.gpkg"))):
    wariant = os.path.basename(sciezka)[len("wariant-"):-len("-slad.gpkg")]
    czesci = []
    for warstwa in ("korytarz", "lacznice"):
      try:
        czesci.extend(gpd.read_file(sciezka, layer=warstwa).geometry.values)
      except Exception:
        pass
    if czesci:
      wynik[wariant] = shapely.union_all(czesci)
  return wynik


def wielobok(g):
  """Po make_valid zostaja tylko czesci powierzchniowe — samoprzeciecie obrysu
  potrafi dorzucic do dzialki odcinek albo punkt."""
  if g.geom_type in ("Polygon", "MultiPolygon"):
    return g
  czesci = [c for c in shapely.get_parts(g) if c.geom_type in ("Polygon", "MultiPolygon")]
  return shapely.union_all(czesci) if czesci else shapely.Polygon()


def zloz(pliki, obszar):
  """Laczy kafle, odsiewa powtorzenia i przycina do obszaru."""
  kawalki = []
  for plik in pliki:
    if os.path.exists(plik):
      gdf = gpd.read_file(plik)
      if not gdf.empty:
        kawalki.append(gdf)
  if not kawalki:
    raise SystemExit("Nie udalo sie odczytac zadnego kafla.")
  dzialki = gpd.GeoDataFrame(pd.concat(kawalki, ignore_index=True),
                             crs=kawalki[0].crs)
  przed = len(dzialki)
  # Wszystko jako tekst: numer obrebu "0008" nie moze stracic zer.
  # Usluga zapisuje braki jako literal "None", jak przy budynkach.
  for kolumna in dzialki.columns:
    if kolumna != "geometry":
      dzialki[kolumna] = [None if pd.isna(v) or str(v) == "None" else str(v)
                          for v in dzialki[kolumna]]
  dzialki = dzialki[dzialki.geometry.notna() & ~dzialki.geometry.is_empty]
  # Dzialka na styku kafli przychodzi z kazdego z nich.
  dzialki = dzialki.drop_duplicates("ID_DZIALKI")
  dzialki = dzialki.to_crs(consts.CRS_METRYCZNY)
  dzialki["geometry"] = [wielobok(g) for g in shapely.make_valid(dzialki.geometry.values)]
  dzialki = dzialki[~dzialki.geometry.is_empty]
  trafione = dzialki.sindex.query(obszar, predicate="intersects")
  dzialki = dzialki.iloc[sorted(set(trafione))].reset_index(drop=True)
  print("\n  wczytano {} obiektow, bez powtorzen i w zasiegu {}".format(
      przed, len(dzialki)))
  return dzialki


def arkusz(teryt):
  """Numer arkusza mapy z identyfikatora ("...0093.AR_2.305" -> "2"), jesli jest."""
  dopasowanie = re.search(r"\.AR_(\d+)\.", teryt)
  return dopasowanie.group(1) if dopasowanie else None


def uklad_stes(dzialki):
  """Kolumny jak w warstwie dzialek z materialow STES."""
  teryt = dzialki["ID_DZIALKI"].astype(str)
  jednostka = teryt.str[:8]
  gmina_egib = dzialki["NAZWA_GMINY"].fillna("").str.replace(
      r"\s*-\s*[A-Z]$", "", regex=True)
  wynik = gpd.GeoDataFrame({
      "wojewodztw": "małopolskie",
      "powiat": teryt.str[:4].map(POWIATY),
      "gmina": jednostka.map(GMINY).fillna(gmina_egib),
      "obreb": dzialki["NAZWA_OBREBU"].fillna(dzialki["NUMER_OBREBU"]),
      "arkusz": teryt.map(arkusz),
      "nr_dzialki": dzialki["NUMER_DZIALKI"],
      "teryt": teryt,
      "pow_m2": dzialki.geometry.area,
  }, geometry=dzialki.geometry.values, crs=dzialki.crs)
  return wynik[KOLUMNY + ["geometry"]]


parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--stes", metavar="WERSJA",
                    help="Wydanie STES; domyslnie najnowsze")
parser.add_argument("--od-nowa", action="store_true",
                    help="Pobierz kafle na nowo, ignorujac pamiec podreczna")
parser.add_argument("--uzupelnij", action="store_true",
                    help="Pobierz tylko obszar poza zasiegiem poprzedniego pobrania")


def plik_wariantu(wersja, wariant):
  return os.path.join(wersje.katalog_danych(wersja), "wariant-{}.gpkg".format(wariant))


def pobrane_wczesniej(wersja, warianty):
  """Dzialki z warstw wariantow zapisanych poprzednim pobraniem, bez powtorzen."""
  czesci = []
  for wariant in warianty:
    plik = plik_wariantu(wersja, wariant)
    if os.path.exists(plik) and "dzialki" in gpd.list_layers(plik)["name"].values:
      czesci.append(gpd.read_file(plik, layer="dzialki"))
  if not czesci:
    raise SystemExit("Brak warstw dzialek wydania {} — pobierz calosc bez "
                     "--uzupelnij".format(wersja))
  return gpd.GeoDataFrame(pd.concat(czesci, ignore_index=True),
                          crs=czesci[0].crs).drop_duplicates("teryt")

if __name__ == "__main__":
  args = parser.parse_args()
  wersja = wersje.ustaw(args.stes)
  drogi = korytarze(wersja)
  if not drogi:
    raise SystemExit("Brak policzonych sladow wydania {} — najpierw "
                     "./uruchom.sh --stes {}".format(wersja, wersja))
  obszar = shapely.buffer(shapely.union_all(list(drogi.values())), ZASIEG)
  granice = shapely.bounds(obszar)
  prostokat = (granice[2] - granice[0]) * (granice[3] - granice[1])
  print("Wydanie {}, warianty {}: obszar {:.1f} km2, prostokat {:.1f} km2".format(
      wersja, ", ".join(drogi), shapely.area(obszar) / 1e6, prostokat / 1e6))
  # Ta sama ochrona co przy budynkach: geometria spoza trasy rozdmuchalaby
  # zapytanie na pol Polski.
  if prostokat / shapely.area(obszar) > 20:
    raise SystemExit("Prostokat odpytania jest ponad 20 razy wiekszy od obszaru: "
                     "{}".format([round(v) for v in granice]))

  katalog = os.path.join(wersje.katalog_pobranych(wersja), "dzialki-kafle")
  plik_zasiegu = os.path.join(wersje.katalog_danych(wersja), "dzialki-zasieg.gpkg")
  if args.uzupelnij:
    zasieg = egib.wczytaj_zasieg(plik_zasiegu)
    if zasieg is None:
      raise SystemExit("Brak {} — pobierz calosc bez --uzupelnij".format(plik_zasiegu))
    dzialki = pobrane_wczesniej(wersja, drogi)
    braki = egib.braki_zasiegu(obszar, zasieg)
    if braki is not None:
      print("  poza zasiegiem: {:.2f} ha w {} kawalkach".format(
          shapely.area(braki) / 1e4, len(shapely.get_parts(braki))))
      pliki = egib.pobierz_kafle(shapely.bounds(braki), braki, od_nowa=args.od_nowa,
                                 warstwa=WARSTWA, katalog=katalog)
      if pliki:
        nowe = uklad_stes(zloz(pliki, braki)).to_crs(dzialki.crs)
        nowe = nowe[~nowe["teryt"].isin(dzialki["teryt"])]
        print("  dociagniete dzialki: {}".format(len(nowe)))
        dzialki = gpd.GeoDataFrame(pd.concat([dzialki, nowe], ignore_index=True),
                                   crs=dzialki.crs)
    zasieg = shapely.union_all([zasieg, obszar])
  else:
    pliki = egib.pobierz_kafle(granice, obszar, od_nowa=args.od_nowa,
                               warstwa=WARSTWA, katalog=katalog)
    dzialki = uklad_stes(zloz(pliki, obszar))
    zasieg = obszar
  dzialki = dzialki.reset_index(drop=True)
  bez_gminy = dzialki["gmina"].eq("").sum() + dzialki["powiat"].isna().sum()
  if bez_gminy:
    print("  uwaga: {} dzialek bez nazwy gminy albo powiatu".format(bez_gminy))

  for wariant, droga in drogi.items():
    w_zasiegu = shapely.buffer(droga, ZASIEG)
    wlasne = dzialki.iloc[sorted(set(dzialki.sindex.query(w_zasiegu, predicate="intersects")))]
    plik = plik_wariantu(wersja, wariant)
    wlasne.to_file(plik, driver="GPKG", layer="dzialki", mode="w")
    print("  {}: {} dzialek -> {}".format(wariant, len(wlasne), plik))
  egib.zapisz_zasieg(plik_zasiegu, zasieg)
