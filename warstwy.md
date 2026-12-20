# Warstwy w plikach wariantów

Dane pochodzą z serwisów konsultacyjnych STEŚ (`wariant-w*.s7-krakow-myslenice-stes.pl`).
Pobiera je i składa [pobierz_warianty.py](pobierz_warianty.py), do katalogu
`warianty/stes-<data>/` osobnego dla każdego wydania. Inwentarz niżej dotyczy
wydania z **3 listopada 2025** (potwierdzonego nagłówkiem `Last-Modified`);
dla innego wypisuje go `./uruchom.sh --mode debug --stes <data>`.

Nazwa warstwy w GPKG **jest** jej rolą — w przeciwieństwie do wcześniejszych
plików GML, gdzie numeracja i sufiksy różniły się między wariantami i trzeba
je było dopasowywać wzorcem.

## Warstwy własne wariantu

Plik `warianty/stes-2025.11.03/wariant-X.gpkg`.

| warstwa | A | B | C | D | E | F | rola |
|---|---|---|---|---|---|---|---|
| `dzialki` | 7871 | 7599 | 8386 | 7856 | 10353 | 12894 | **miara** — działki ewidencyjne |
| `estakady` | 43 | 34 | 29 | 32 | 18 | 34 | **składnik śladu** — estakady i mosty |
| `jezdnia` | 10 | 28 | 30 | 26 | 12 | 6 | **składnik śladu** — krawędzie pobocza |
| `kilometraz_100m` | 298 | 296 | 287 | 263 | 285 | 293 | kilometraż co 100 m |
| `kilometraz_1km` | 31 | 30 | 29 | 27 | 29 | 30 | kilometraż co 1 km |
| `krawedzie` | 20 | 54 | 60 | 30 | 21 | 12 | krawędzie jezdni |
| `mop` | 1 | 2 | 2 | 2 | 3 | 3 | proponowane MOP-y |
| `nazwy_wezlow` | 6 | 6 | 6 | 4 | 7 | 5 | nazwy węzłów |
| `os` | 6 | 14 | 15 | 2 | 1 | 4 | oś trasy S7 |
| `os_bdi` | 5 | 4 | 5 | — | — | — | oś drogi towarzyszącej |
| `os_tunel` | 5 | 6 | 6 | 2 | 1 | 2 | odcinki tunelowe S7 |
| `os_tunel_bdi` | 2 | 3 | 4 | — | — | — | odcinki tunelowe BDI |
| `skarpy` | 16129 | 14401 | 13443 | 15139 | 19444 | 16215 | **składnik śladu** — linie skarp |
| `tunele` | 7 | 7 | 8 | 3 | 2 | 3 | poligony tuneli |
| `uklad_wezlow` | 60 | 49 | 71 | 61 | 34 | 53 | **miara** — łącznice węzłów |
| `wezly` | 5 | 5 | 5 | — | — | — | symbol węzła (okrąg r = 100 m), nie obrys |
| `zakres_budowy` | 72 | 78 | 74 | 47 | 38 | 45 | schemat zakresu budowy |

### Wydanie 2026.12.11 (W9, W12, W14)

Plik `warianty/stes-2026.12.11/wariant-W*.gpkg` nie pochodzi z serwisu, tylko
z trzech materiałów GDDKiA: osi z pliku SHP, profili podłużnych i arkuszy PDF
1:10 000 ([odczytaj_arkusze.py](odczytaj_arkusze.py), opis w README, w części
„Wydanie 2026.12.11”).

| warstwa | rola |
|---|---|
| `korytarz` | **ślad gotowy** — pas 80 m (40 m od osi) na odcinkach naziemnych i 40 m na estakadach, wzdłuż osi z SHP; kolumna `rodzaj`: `naziemny` albo `estakada`; zastępuje składanie śladu z `jezdnia`, `skarpy` i `estakady` |
| `os` | oś trasy z pliku SHP GDDKiA (Warianty-do-Fazy-2.zip), cała, razem z tunelami |
| `os_tunel` | odcinki tunelowe: kawałki osi SHP od początku do końca tunelu według profilu podłużnego |
| `kilometraz_100m` | kilometraż co 100 m wzdłuż osi SHP; zgadza się z kilometrażem profili GDDKiA |
| `dzialki` | **miara** — działki ewidencyjne do 500 m od pasa, z EGiB ([pobierz_dzialki.py](pobierz_dzialki.py)), w tym samym układzie kolumn co w STEŚ; W9 11 174, W12 9 569, W14 9 364 |

Nie ma `uklad_wezlow` ani `estakady` (estakady są w `korytarz`). Węzły są
na arkuszu tylko kółkiem.
Ewidencji arkusz nie niesie, więc działki dokłada `pobierz_dzialki.py`.
Tam, gdzie zasięgi się pokrywają, nazwy obrębów, numery i powierzchnie
zgadzają się z warstwą `dzialki` z wydania 2025.11.03 (5 259 tych samych
identyfikatorów, zero różnic), więc STEŚ też brał je z EGiB.

## Warstwy wspólne

Plik `warianty/stes-2025.11.03/kontekst.gpkg`. Są **bajt w bajt identyczne** we wszystkich
wariantach — sprawdzone sumami sha256 pobranych plików — więc trzymanie ich
w sześciu kopiach kosztowałoby 255 MB nadmiaru.

| warstwa | obiektów | rola |
|---|---|---|
| `chronione` | 13 | **miara** — obszary chronione przyrodniczo |
| `gminy` | 32 | granice gmin |
| `obreby` | 686 | granice obrębów ewidencyjnych |
| `osuwiska` | 3 | obszary osuwiskowe z podziałem na aktywność; od 12.2026 miara bierze osuwiska z SOPO (`osuwiska/osuwiska.gpkg`, patrz README) |
| `pomniki_przyrody` | 7616 | pomniki przyrody |
| `powiaty` | 4 | granice powiatów |
| `powodz` | 5 | **miara** — tereny zalewowe |
| `ruchy_masowe` | 1 | zagrożenie ruchami masowymi; od 12.2026 miara bierze tereny zagrożone z SOPO |
| `s52` | 20088 | przebieg S52 |

## Węzły: łącznice są kreską, nie powierzchnią

Warstwy budujące ślad (`jezdnia` — w CAD-zie `D-Plan-Pobocze`, `skarpy`,
`krawedzie`) opisują **wyłącznie trasę główną**. W wariancie A `jezdnia` to
cztery równoległe linie ciągnące się przez całe 12 km i żadna z nich się nie
rozgałęzia. Domknięcie morfologiczne wypełnia teren *między* liniami pobocza,
więc przy węźle nie ma czego domykać — ze śladu zostają tam same poligony
estakad (`M-Plan-EstakadaHatch`), stąd wrażenie, że ślimaki gdzieś zniknęły.

Łącznice są w danych, tylko w warstwie `uklad_wezlow` (`D-Plan-SchematyWezlow`)
i **narysowane samą kreską** — bez pary linii pobocza i bez skarp. Że to
geometria w terenie, a nie rysunek poglądowy obok arkusza, widać po rozkładzie:
w wariancie A 99% z 16,9 km tych linii leży w promieniu 600 m od nazwanych
węzłów, odsuwając się od osi trasy najdalej o 490 m.

Ponieważ szerokości nie da się odczytać z rysunku, przyjmujemy ją: **8 m od
kreski w każdą stronę** (`consts.SZEROKOSC_LACZNICY`), tyle co jednopasowa
łącznica z poboczami. To jedyne założenie w całym wyliczeniu, dlatego łącznice
**nie wchodzą do śladu drogi** i liczą się w osobnych kolumnach. Skala pominięcia
w wariancie A: 15,6 ha poza dotychczasowym korytarzem (+10% jego powierzchni),
a w tym pasie 11 adresów, 17 budynków i 326 działek. Przy ±5 m byłoby to 10,3 ha,
przy ±12 m — 22,5 ha.

Osobna pułapka: warstwa `wezly` wygląda na obrys węzła, a to pięć **identycznych
okręgów o promieniu 100 m** (3,1350 ha każdy, kolistość 1,000) — symbole
lokalizujące węzeł na planie. Do żadnej miary nie wchodzą.

Część węzłów nie ma linii łącznic w ogóle (w wariancie A: Myślenice Północ
i Głogoczów) — to prawdopodobnie węzły istniejące, nieprzebudowywane.

## Kalibracja śladu

Ślad drogi składany jest z warstw `jezdnia`, `skarpy` i `estakady`.
Pierwsze dwie to linie i łączy je domknięcie morfologiczne o promieniu
**25 m**; poniżej 20 m linie skarp się nie domykają i ślad rozpada się na
kawałki, a od 20 m wynik wchodzi na płaskowyż.

Estakady są już poligonami i dochodzą wprost. Bez nich ślad miałby dziury:
tam, gdzie droga idzie po estakadzie, nie ma nasypu, więc nie ma i linii
skarp — a budynek pod projektowaną estakadą jest zajęty tak samo.

