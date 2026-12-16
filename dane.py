"""Konfiguracja paczek z danymi wejściowymi.

Dane (warianty STEŚ w GPKG i shapefile'e PRG) są zbyt duże na repozytorium,
więc leżą jako assety release'a na GitHubie. Po wgraniu nowej wersji danych
podbij DATA_TAG i zaktualizuj sumy kontrolne (pobierz_dane.py --sumy).

Archiwum warianty-stes.tar.gz z release'ów do v2026.09-stes-2025.11.03 powstało
przed podziałem na wydania i rozpakowuje się płasko — pobierz_dane.py przenosi je
do warianty/stes-2025.11.03/. Od v2026.12-stes-2026.12.11 release niesie archiwum
na wydanie, z katalogiem wydania w środku.
"""

REPO = "lechup/stop-s7"

# Tag release'a, z którego pobierane są dane. Niesie OBA roczniki, bo projekt
# opiera się na dwóch źródłach o różnym wieku: dane adresowe PRG (rok.miesiąc,
# aktualizowane na bieżąco w dni robocze) i materiały konsultacyjne STEŚ
# (pełna data wydania, potwierdzona nagłówkiem Last-Modified serwisu).
DATA_TAG = "v2026.12-stes-2026.12.11"

# nazwa archiwum -> (katalog, który ma powstać po rozpakowaniu, suma sha256)
ARCHIVES = {
    "warianty-stes-2026.12.11.tar.gz": ("warianty/stes-2026.12.11", "8d8e310f12f555ef4636995dbb08e813a9c3811f801d821309c929be933ee235"),
    "warianty-stes-2025.11.03.tar.gz": ("warianty/stes-2025.11.03", "9e275848ccf83f2f8c8703f3998232392abd1b87f184327d4802cfc014ba2951"),
    "wojewodztwa-adresy.tar.gz": ("wojewodztwa-adresy", "24f0f72f181fac729b2c66750f56262754d2731ec8918c481a9c5184c05d0e1d"),
    "budynki.tar.gz": ("budynki", "a1d0a3b9d5a63f9375a5ad1e713c0c565a45ff898a95a7559ff4ab138659108a"),
}

DOWNLOAD_URL = "https://github.com/{repo}/releases/download/{tag}/{name}"
