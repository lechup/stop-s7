"""Konfiguracja paczek z danymi wejściowymi.

Dane (warianty STEŚ w GPKG i shapefile'e PRG) są zbyt duże na repozytorium,
więc leżą jako assety release'a na GitHubie. Po wgraniu nowej wersji danych
podbij DATA_TAG i zaktualizuj sumy kontrolne (pobierz_dane.py --sumy).

Archiwum warianty-stes.tar.gz z release'ów do v2026.09-stes-2025.11.03 powstało
przed podziałem na wydania i rozpakowuje się płasko — pobierz_dane.py przenosi je
do warianty/stes-2025.11.03/. Od v2026.12-stes-2026.12.11 release niesie archiwum
na wydanie, z katalogiem wydania w środku. Release v2026.12-stes-2026.12.11-dzialki
ma te same roczniki danych, a w archiwum wydania 2026.12.11 dokłada działki
z EGiB i poprawioną oś W12. Release v2026.12-stes-2026.12.11-shp liczy wydanie
2026.12.11 od osi z pliku SHP GDDKiA, a archiwa budynków i wariantów 2026.12.11
niosą zasięg pobrania EGiB (dla pobierz_*.py --uzupelnij). Release
v2026.12-stes-2026.12.11-osuwiska dokłada archiwum osuwiska.tar.gz: osuwiska
i tereny zagrożone z SOPO (PIG-PIB), wspólne dla obu wydań. pobierz_dane.py
pomija katalog, który już istnieje: kto ma warianty/stes-2026.12.11 albo
budynki ze starszego release'a, usuwa je przed pobraniem.
"""

REPO = "lechup/stop-s7"

# Tag release'a, z którego pobierane są dane. Niesie OBA roczniki, bo projekt
# opiera się na dwóch źródłach o różnym wieku: dane adresowe PRG (rok.miesiąc,
# aktualizowane na bieżąco w dni robocze) i materiały konsultacyjne STEŚ
# (pełna data wydania, potwierdzona nagłówkiem Last-Modified serwisu).
DATA_TAG = "v2026.12-stes-2026.12.11-osuwiska"

# nazwa archiwum -> (katalog, który ma powstać po rozpakowaniu, suma sha256)
ARCHIVES = {
    "warianty-stes-2026.12.11.tar.gz": ("warianty/stes-2026.12.11", "c1560875647c10c77bbb8509f2aba10cf1997c7f40f341db4f90e05c03b18dbd"),
    "warianty-stes-2025.11.03.tar.gz": ("warianty/stes-2025.11.03", "9e275848ccf83f2f8c8703f3998232392abd1b87f184327d4802cfc014ba2951"),
    "wojewodztwa-adresy.tar.gz": ("wojewodztwa-adresy", "24f0f72f181fac729b2c66750f56262754d2731ec8918c481a9c5184c05d0e1d"),
    "budynki.tar.gz": ("budynki", "13284c6fa2015703b7d486b02ee1fb8f679e7c09ac5f317b2b0f2a1743627f02"),
    "osuwiska.tar.gz": ("osuwiska", "ca4669a04b73661d8d4e3eed42ca50aea3343c58cf49449a829bb03c35b6b46e"),
}

DOWNLOAD_URL = "https://github.com/{repo}/releases/download/{tag}/{name}"
