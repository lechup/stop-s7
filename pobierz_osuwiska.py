"""Pobiera osuwiska i tereny zagrozone ruchami masowymi z SOPO (PIG-PIB).

SOPO, System Oslony Przeciwosuwiskowej Panstwowego Instytutu Geologicznego,
udostepnia swoja mape osuwisk przez usluge INSPIRE (WFS, licencja CC BY 4.0):
  - nz-core:ObservedEvent — osuwiska (zasieg kazdego zarejestrowanego),
  - nz-core:HazardArea — te same osuwiska jeszcze raz (identyfikator "o<nr>",
    ze zrodlem w ObservedEvent i ta sama geometria) oraz tereny zagrozone
    ruchami masowymi (identyfikator "t<nr>", bez zrodla).
Usluga nie podaje stopnia aktywnosci osuwiska — ten jest tylko w kartach
SOPO. GDDKiA liczy dlugosc trasy w osuwiskach (kryterium FT-12 analizy
wielokryterialnej, 12.2026) wlasnie z tych osuwisk: przeciecie osi z SHP
z ObservedEvent daje jej liczby co do 10 m.

Jeden plik dla wszystkich wydan STES, jak budynki: roznice miedzy wydaniami
maja wynikac ze zmiany trasy, a nie z innego zrodla. Wczesniej kazde wydanie
bralo osuwiska z kontekst.gpkg (rysunki STES 2025 z podzialem na aktywnosc),
ale tamte siegaly tylko do 49,958° szerokosci i pod nowymi trasami nie bylo
ich prawie wcale.

Zakres: korytarz i lacznice wszystkich wariantow wszystkich policzonych wydan
plus PROMIEN (tyle, ile mapa pokazuje wokol drogi). Pobieramy cale obiekty,
ktore ten obszar tna; przycina dopiero raport i eksport mapy.

Uruchomienie:
    .venv/bin/python pobierz_osuwiska.py
"""

import datetime
import json
import os
import time
import urllib.parse

import geopandas as gpd
import pandas as pd
import shapely

import consts
import pobierz_budynki

SERWIS = ("https://inspire.pgi.gov.pl/ows/services/"
          "org.2.2cdb57ed-6490-4a04-af42-a030bb52cc2c_wfs")
# Serwer oddaje najwyzej 1000 obiektow na zadanie, niezaleznie od COUNT.
# Prostokat, z ktorego przyszlo tyle, dzielimy na cztery i pytamy o kazda
# czesc (kafle tna sie na krawedziach, wiec obiekty laczymy po identyfikatorze).
# Stronicowania (STARTINDEX) nie uzywamy: bez SORTBY kolejnosc nie jest
# gwarantowana, a w uslugach GUGiK gubilo obiekty.
LIMIT = 1000
MIN_BOK = 200          # [m] mniejszego kafla juz nie dzielimy
# Musi byc co najmniej eksport_web.PROMIEN_KONTEKSTU (pilnuje tego testy.py).
PROMIEN = 500

WYNIK = consts.PLIK_OSUWISK
WARSTWA_OSUWISK = "osuwiska"
WARSTWA_ZAGROZONYCH = "ruchy_masowe"
WARSTWA_ZASIEGU = "zasieg"


def adres(typ, granice):
  # BBOX w kolejnosci easting/northing, tak jak trzyma je GeoPandas. Usluga
  # przyjmuje ja przy krotkim zapisie "EPSG:2180"; to, czy obiekty wpadly
  # tam, gdzie trzeba, i tak sprawdza pobierz_warstwe.
  parametry = {
      "SERVICE": "WFS",
      "VERSION": "2.0.0",
      "REQUEST": "GetFeature",
      "TYPENAMES": "nz-core:" + typ,
      "OUTPUTFORMAT": "application/geo+json",
      "BBOX": ",".join("{:.0f}".format(v) for v in granice) + ",EPSG:2180",
      "COUNT": LIMIT,
  }
  return SERWIS + "?" + urllib.parse.urlencode(parametry)


def data_wpisu(wartosc):
  """Data wersji obiektu z beginLifeSpanVersion; pusta, gdy usluga jej nie ma."""
  return wartosc[:10] if isinstance(wartosc, str) and wartosc[:4].isdigit() else ""


def pobierz_kafle(typ, granice, obszar, obiekty, licznik):
  """Obiekty z prostokata; gdy przyszedl limit, dzieli prostokat na cztery."""
  if not shapely.box(*granice).intersects(obszar):
    return
  licznik[0] += 1
  dane = json.loads(pobierz_budynki.pobierz(adres(typ, granice), typ))
  cechy = dane.get("features", [])
  if len(cechy) >= LIMIT:
    minx, miny, maxx, maxy = granice
    if maxx - minx < MIN_BOK:
      raise SystemExit("\n{}: {} obiektow w kaflu {} m — nie da sie dalej "
                       "dzielic".format(typ, len(cechy), round(maxx - minx)))
    sx, sy = (minx + maxx) / 2, (miny + maxy) / 2
    for czesc in ((minx, miny, sx, sy), (sx, miny, maxx, sy),
                  (minx, sy, sx, maxy), (sx, sy, maxx, maxy)):
      pobierz_kafle(typ, czesc, obszar, obiekty, licznik)
    return
  for cecha in cechy:
    # Identyfikator obiektu siedzi poza "properties", jako "id" obiektu GeoJSON.
    obiekty[cecha.get("id") or cecha["properties"].get("id")] = cecha
  time.sleep(pobierz_budynki.PRZERWA)


def pobierz_warstwe(typ, obszar):
  print("  {} ...".format(typ), end="", flush=True)
  obiekty, licznik = {}, [0]
  pobierz_kafle(typ, shapely.bounds(obszar), obszar, obiekty, licznik)
  cechy = list(obiekty.values())
  gdf = gpd.GeoDataFrame.from_features(cechy, crs=4326)
  gdf["id_sopo"] = list(obiekty.keys())
  print(" {} zadan,".format(licznik[0]), end="")
  gdf = gdf.to_crs(consts.CRS_METRYCZNY)
  gdf["geometry"] = shapely.make_valid(gdf.geometry.values)
  w_obszarze = gdf[gdf.intersects(obszar)]
  print(" {} obiektow, w zasiegu {}".format(len(gdf), len(w_obszarze)))
  if len(gdf) and w_obszarze.empty:
    raise SystemExit("{}: zaden obiekt nie wpada w korytarz — zla kolejnosc osi "
                     "w BBOX?".format(typ))
  return w_obszarze


def main():
  print("Korytarz wszystkich wydan i wariantow + {} m:".format(PROMIEN))
  obszar = shapely.buffer(pobierz_budynki.korytarz(), PROMIEN - max(consts.STREFY))
  print("  powierzchnia {:.1f} km2".format(obszar.area / 1e6))

  pobrano = datetime.date.today().isoformat()
  osuwiska = pobierz_warstwe("ObservedEvent", obszar)
  zagrozone = pobierz_warstwe("HazardArea", obszar)
  # HazardArea powtarza osuwiska ("o<nr>"); tereny zagrozone to "t<nr>".
  zagrozone = zagrozone[zagrozone["id_sopo"].str.contains(r"\.t\d+$", regex=True)]

  warstwy = {}
  for nazwa, gdf in ((WARSTWA_OSUWISK, osuwiska), (WARSTWA_ZAGROZONYCH, zagrozone)):
    warstwy[nazwa] = gpd.GeoDataFrame({
        "id_sopo": gdf["id_sopo"].str.split(".").str[-1].values,
        "data_wpisu": [data_wpisu(v) for v in gdf.get(
            "beginLifeSpanVersion", pd.Series([None] * len(gdf)))],
        "pobrano": pobrano,
    }, geometry=gdf.geometry.values, crs=consts.CRS_METRYCZNY)
    print("  {}: {} obiektow, {:.1f} ha".format(
        nazwa, len(gdf), gdf.geometry.area.sum() / 1e4))

  os.makedirs(os.path.dirname(WYNIK), exist_ok=True)
  if os.path.exists(WYNIK):
    os.remove(WYNIK)
  for nazwa, gdf in warstwy.items():
    gdf.to_file(WYNIK, driver="GPKG", layer=nazwa)
  pobierz_budynki.zapisz_zasieg(WYNIK, obszar, WARSTWA_ZASIEGU)
  print("\nZapisano {} ({:.1f} MB)".format(WYNIK, os.path.getsize(WYNIK) / 1048576))


if __name__ == "__main__":
  main()
