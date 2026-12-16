"""Wydania materialow STES i katalogi ich danych.

Materialy konsultacyjne STES ukazuja sie w kolejnych wydaniach, a kazde moze
przesunac trasy, dodac albo usunac warianty. Zeby dalo sie je porownac, kazde
wydanie ma WLASNE katalogi — dane wejsciowe, pobrane pliki, raporty i dane
strony nigdy sie miedzy wydaniami nie mieszaja:

  warianty/stes-2025.11.03/wariant-A.gpkg, kontekst.gpkg
  _pobrane/stes-2025.11.03/A/*.js
  raporty/stes-2025.11.03/podsumowanie.csv, wariant-A-slad.gpkg, ...
  docs/dane/stes-2025.11.03/wariant-A.geojson, adresy-index.json, ...
  docs/dane/wersje.json   — spis wydan dla strony

Wersja to data wydania w zapisie rok.miesiac.dzien, ta sama co w tagu
release'a (v2026.09-stes-2025.11.03). Zapis z kropkami sortuje sie
chronologicznie jak zwykly napis, wiec najnowsze wydanie to ostatnie
w kolejnosci — i ono jest domyslne wszedzie tam, gdzie nikt nie wskazal
innego.

Lista wariantow tez nalezy do wydania: to te, dla ktorych w katalogu wydania
lezy plik wariant-X.gpkg. Stalej listy A-F juz nie ma.

Tylko biblioteka standardowa — korzysta z tego takze pobierz_dane.py, ktory
ma dzialac przed instalacja zaleznosci.
"""

import glob
import os
import re
import shutil

PRZEDROSTEK = "stes-"
WZORZEC = re.compile(r"^\d{4}\.\d{2}\.\d{2}$")

DANE = "warianty"
POBRANE = "_pobrane"
WYNIKI = "raporty"
STRONA = os.path.join("docs", "dane")
SPIS_STRONY = os.path.join(STRONA, "wersje.json")

# Jedyne wydanie sprzed podzialu na wersje. Jego archiwa w release'ach
# i dotychczasowe raporty leza plasko (warianty/wariant-A.gpkg), wiec
# przenies_stary_uklad() wie, do ktorego wydania je przypisac.
STARY_UKLAD = "2025.11.03"

MIESIACE_PL = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
               "lipca", "sierpnia", "września", "października", "listopada",
               "grudnia"]

_biezaca = None


def sprawdz(wersja):
  """Zwraca wersje, jesli ma poprawny zapis; inaczej konczy z komunikatem."""
  if not WZORZEC.match(wersja or ""):
    raise SystemExit(
        "Wersja STES '{}' ma zly zapis — oczekuje rok.miesiac.dzien, "
        "np. 2025.11.03".format(wersja))
  return wersja


def z_daty(data):
  """datetime/date -> '2025.11.03'."""
  return data.strftime("%Y.%m.%d")


def czytelna(wersja):
  """'2025.11.03' -> '3 listopada 2025'."""
  rok, miesiac, dzien = (int(x) for x in wersja.split("."))
  return "{} {} {}".format(dzien, MIESIACE_PL[miesiac - 1], rok)


def katalog(rodzaj, wersja=None):
  """Katalog danego rodzaju (DANE, POBRANE, WYNIKI, STRONA) dla wydania."""
  return os.path.join(rodzaj, PRZEDROSTEK + (wersja or biezaca()))


def katalog_danych(wersja=None):
  return katalog(DANE, wersja)


def katalog_pobranych(wersja=None):
  return katalog(POBRANE, wersja)


def katalog_wynikow(wersja=None):
  return katalog(WYNIKI, wersja)


def katalog_strony(wersja=None):
  return katalog(STRONA, wersja)


def _wersje_w(rodzaj, wymagany_wzorzec):
  znalezione = []
  for sciezka in glob.glob(os.path.join(rodzaj, PRZEDROSTEK + "*")):
    wersja = os.path.basename(sciezka)[len(PRZEDROSTEK):]
    if WZORZEC.match(wersja) and glob.glob(os.path.join(sciezka, wymagany_wzorzec)):
      znalezione.append(wersja)
  return sorted(znalezione)


def dostepne():
  """Wydania, ktorych dane wejsciowe leza lokalnie — od najstarszego."""
  return _wersje_w(DANE, "wariant-*.gpkg")


def policzone():
  """Wydania z policzonymi raportami — od najstarszego."""
  return _wersje_w(WYNIKI, "wariant-*-slad.gpkg")


def najnowsza():
  wersje = dostepne()
  if not wersje:
    stary = os.path.exists(os.path.join(DANE, "wariant-A.gpkg"))
    raise SystemExit(
        "Brak danych wariantow w {}/{}*/.\n{}".format(
            DANE, PRZEDROSTEK,
            "Dane leza jeszcze w ukladzie sprzed wersji — przenies je:\n"
            "  .venv/bin/python wersje.py --przenies" if stary else
            "Pobierz je: python3 pobierz_dane.py"))
  return wersje[-1]


def ustaw(wersja, musi_istniec=True):
  """Wybiera wydanie, na ktorym licza wszystkie moduly. None = najnowsze.

  musi_istniec=False tylko przy pobieraniu: katalog nowego wydania dopiero
  powstanie."""
  global _biezaca
  if wersja is None:
    _biezaca = najnowsza()
    return _biezaca
  sprawdz(wersja)
  if musi_istniec and wersja not in dostepne():
    raise SystemExit(
        "Nie ma danych wydania STES {} ({}). Dostepne: {}".format(
            wersja, katalog_danych(wersja), ", ".join(dostepne()) or "zadne"))
  _biezaca = wersja
  return _biezaca


def biezaca():
  """Wydanie, na ktorym liczymy — domyslnie najnowsze z dostepnych."""
  return _biezaca or ustaw(None)


def klucz_wariantu(nazwa):
  """Porzadek wariantow: liczby w nazwie jako liczby, czyli W9 przed W12.
  Litery A-F sortuja sie tak jak dotad."""
  return [int(c) if c.isdigit() else c for c in re.split(r"(\d+)", nazwa)]


def warianty(wersja=None):
  """Warianty wydania: te, dla ktorych lezy plik wariant-X.gpkg."""
  pliki = glob.glob(os.path.join(katalog_danych(wersja), "wariant-*.gpkg"))
  return sorted((os.path.basename(p)[len("wariant-"):-len(".gpkg")] for p in pliki),
                key=klucz_wariantu)


def opis(wersja=None):
  """Jedna linijka do wydrukow: ktore wydanie i czy domyslne."""
  wersja = wersja or biezaca()
  wszystkie = dostepne()
  dopisek = " (najnowsze)" if wszystkie and wersja == wszystkie[-1] else ""
  return "wydanie STEŚ {}{}, warianty {}".format(
      wersja, dopisek, ", ".join(warianty(wersja)))


_podreczne = {}


def podreczna(nazwa):
  """Pamiec podreczna przypisana do biezacego wydania.

  Moduly trzymaja wczytane warstwy w slownikach, zeby nie czytac ich po kilka
  razy. Klucz po samym wariancie przestal wystarczac: eksport strony przechodzi
  przez kilka wydan w jednym procesie i bez tego wydanie drugie dostaloby
  dzialki albo kilometraz z pierwszego — bez zadnego bledu."""
  return _podreczne.setdefault((biezaca(), nazwa), {})


def przenies_stary_uklad(postep=print):
  """Przenosi dane sprzed podzialu na wersje do katalogow wydania STARY_UKLAD.

  Dotyczy archiwow z release'ow do v2026.09-stes-2025.11.03 i raportow
  policzonych przed zmiana. Przenosi tylko pliki lezace plasko; gdy katalog
  wydania juz istnieje, niczego nie nadpisuje."""
  przeniesione = 0
  pary = [
      (DANE, ["wariant-*.gpkg", "kontekst.gpkg"]),
      (WYNIKI, ["*"]),
      (os.path.join(POBRANE, "warianty"), ["*"]),
  ]
  for zrodlo, wzorce in pary:
    pliki = sorted({p for w in wzorce for p in glob.glob(os.path.join(zrodlo, w))
                    if not os.path.basename(p).startswith(PRZEDROSTEK)})
    if not pliki:
      continue
    rodzaj = POBRANE if zrodlo.startswith(POBRANE) else zrodlo
    cel = katalog(rodzaj, STARY_UKLAD)
    os.makedirs(cel, exist_ok=True)
    for plik in pliki:
      docelowy = os.path.join(cel, os.path.basename(plik))
      if os.path.exists(docelowy):
        raise SystemExit(
            "{} juz istnieje — nie nadpisuje. Sprawdz recznie, ktora kopia "
            "jest wlasciwa.".format(docelowy))
      shutil.move(plik, docelowy)
      przeniesione += 1
    if zrodlo.startswith(POBRANE) and not os.listdir(zrodlo):
      os.rmdir(zrodlo)
    postep("  {}/ -> {}/ ({} plikow)".format(zrodlo, cel, len(pliki)))
  return przeniesione


if __name__ == "__main__":
  import sys
  if "--przenies" in sys.argv:
    print("Przenosze dane sprzed podzialu na wersje do wydania {}:".format(
        STARY_UKLAD))
    if not przenies_stary_uklad():
      print("  nic do przeniesienia")
  else:
    for wersja in dostepne():
      print(opis(wersja))
