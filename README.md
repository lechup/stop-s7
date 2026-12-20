# stop-s7

Ile punktów adresowych leży w śladzie projektowanej drogi S7, a ile w strefach
20, 30, 50 i 200 m od niego — dla każdego z wariantów przebiegu i każdego
wydania materiałów STEŚ.

## Uruchomienie

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
python3 pobierz_dane.py      # dane wejściowe (109 MB, po rozpakowaniu ok. 840 MB)
./uruchom.sh                 # policz wszystkie warianty
```

Przykłady:

```bash
./uruchom.sh --wariant A --wariant C   # wybrane warianty
./uruchom.sh --stes 2025.11.03         # starsze wydanie STEŚ (domyślnie najnowsze)
./uruchom.sh --tylko-miary             # same miary z zapisanych śladów (~minuta)
./uruchom.sh --bez-sladu               # bez zapisu GPKG
./uruchom.sh --mode debug              # wykaz warstw w plikach wariantów
./uruchom.sh --mode dane               # na jakich danych skrypt liczy
./uruchom.sh --adres "Osterwy 41P"     # sprawdź pojedynczy adres
LIMIT=8G ./uruchom.sh                  # podnieś limit pamięci
```

### Wydania STEŚ

Materiały konsultacyjne ukazują się w kolejnych wydaniach, a każde może
przesunąć trasy, dodać albo usunąć warianty. Żeby dało się je porównać, każde
wydanie ma **własne katalogi** i nic się między nimi nie miesza:

| katalog | zawartość |
|---|---|
| `warianty/stes-2025.11.03/` | `wariant-X.gpkg` i `kontekst.gpkg` — dane wejściowe |
| `_pobrane/stes-2025.11.03/` | pliki JS pobrane z serwisu, cache `pobierz_warianty.py` |
| `raporty/stes-2025.11.03/` | wyniki, jak niżej w [Wynikach](#wyniki) |
| `docs/dane/stes-2025.11.03/` | dane mapy |

Wersja to data wydania w zapisie `rok.miesiąc.dzień`, ta sama co w tagu
release'a. **Domyślne jest wszędzie najnowsze wydanie**: skrypty liczą na nim,
gdy nie podano `--stes`, a mapa otwiera się na nim, gdy link nie wskazuje
innego. Lista wariantów należy do wydania — to te, dla których w katalogu
leży `wariant-X.gpkg` — więc stałej listy A–F w kodzie już nie ma. Wszystko to
trzyma [wersje.py](wersje.py).

Nowe wydanie pobiera się tak samo jak dotąd:

```bash
.venv/bin/python pobierz_warianty.py --sprawdz   # które wydanie wystawia serwis, jakie warianty
.venv/bin/python pobierz_warianty.py             # pobierz do warianty/stes-<data>/
./uruchom.sh                                     # policz najnowsze
```

Wersję skrypt ustala z nagłówka `Last-Modified` stron wariantów (najpóźniejsza
data, czas polski), bo serwisy bywają podmieniane w miejscu, pod tymi samymi
adresami. Warianty też odkrywa sam — sprawdza adresy `wariant-wa` …
`wariant-wz`. Gdy wydanie przyjdzie pod innym adresem, wzór podaje się
w `--adres`, a gdy serwis nie poda daty — wersję w `--stes`.

Dwie rzeczy, które wcześniej przeszłyby po cichu, teraz zatrzymują pobieranie:

- **cache przypisany do wydania** — pliki leżały w `_pobrane/warianty/X/`
  i skrypt brał je „z cache", jeśli plik o tej nazwie już był. Nowe wydanie
  o niezmienionych nazwach warstw dostałoby stare trasy,
- **nierozpoznane warstwy są wypisywane**, a brak osi, pobocza albo skarp
  przerywa pracę — gdyby nowe wydanie przemianowało warstwę skarp, ślad
  policzyłby się bez niej.

Dane sprzed podziału na wydania (archiwa release'ów do
`v2026.09-stes-2025.11.03`) leżą płasko. `pobierz_dane.py` przenosi je po
rozpakowaniu do `stes-2025.11.03`; ręcznie robi to
`.venv/bin/python wersje.py --przenies`.

#### Wydanie 2026.12.11 — oś z SHP, tunele z profili, estakady z arkuszy

11 grudnia 2026 GDDKiA przedstawiła trzy nowe warianty: **W9, W12 i W14**.
Tym razem nie ma serwisu z warstwami, jak przy wydaniu 2025.11.03. Są trzy
rodzaje materiałów i każdy niesie inną część wariantu
(<https://s7-krakow-myslenice-stes.gddkia.gov.pl/aktualizacja-do-11-12-2026/>):

| materiał | co z niego bierzemy |
|---|---|
| **pliki SHP** (zakładka „PLIKI SHP”, `Warianty-do-Fazy-2.zip`, 15.12.2026) | oś każdego wariantu: polilinia z Civil 3D w układzie PL-2000 strefa 7, bez tuneli, estakad i węzłów |
| **profile podłużne** `Profil-W*_1/2.pdf` (wektorowe) | początek i koniec każdego tunelu w kilometrażu |
| **arkusze 1:10 000** „Warianty wyjściowe na mapie uwarunkowań społecznych” | estakady (węższy pas) i sprawdzian osi |

Kilometraż wzdłuż linii z SHP to kilometraż profili. Proste L=480,97 m,
196,97 m i 267,97 m z profilu W9 leżą na SHP co do metra. Profil sięga tylko
około 140 m dalej, za koniec SHP pod Myślenicami.

[odczytaj_arkusze.py](odczytaj_arkusze.py) składa z tego plik wariantu:

1. **Nakłada arkusz na układ PL-1992.** Arkusz to jeden obraz rastrowy
   150 dpi (1 piksel = 1,693 m) bez georeferencji. Obrót, skalę i przesunięcie
   skrypt dobiera tak, żeby granice gmin z PRG (`kontekst.gpkg`) pokryły się
   z granicami narysowanymi na arkuszu. Najpierw zgrubnie, korelacją po kątach
   (około 5 min na wariant), potem dokładnie. Wynik sprawdza niezależnie na
   projektowanej S52, która też jest na arkuszu.
2. **Odczytuje z kolorów pas i tunele.** Odcinki naziemne GDDKiA rysuje
   półprzezroczystym pasem szerokości **80 m (40 m od osi)**, a estakady
   węższym pasem w tym samym kolorze. Tunele są osią przerywaną, którą skrypt
   składa z kresek. Z tego powstaje oś odczytana z arkusza, do porównania
   z SHP.
3. **Bierze oś z SHP i tunele z profilu.** Tunel jest w profilu zakreskowanym
   pasem nad niweletą (ukośne kreski). Ich zasięg w poziomie, przeliczony
   przez skalę niwelety, daje początek i koniec tunelu w kilometrażu.
4. **Szuka estakad.** Co 10 m mierzy szerokość odczytanego pasa w poprzek osi
   SHP. Pas naziemny wychodzi na 84 m (80 m i około 2 m rozmycia krawędzi
   z każdej strony), a estakady na 44–46 m. Odcinek węższy niż 62 m na
   długości co najmniej 50 m to estakada. Szerokość estakady to zmierzona
   szerokość minus to samo rozmycie: wychodzi **40 m (20 m od osi)**.
5. **Buduje pas i zapisuje plik wariantu**
   `warianty/stes-2026.12.11/wariant-W*.gpkg` z warstwami `korytarz` (pas
   80 m na odcinkach naziemnych i 40 m na estakadach, wzdłuż osi SHP), `os`,
   `os_tunel` i `kilometraz_100m`. Warstwę `dzialki` dopisuje
   `pobierz_dzialki.py`. Jakość nałożenia i odczytu trafia do
   `odczyt-arkuszy.json` w tym samym katalogu.

```bash
.venv/bin/python odczytaj_arkusze.py             # W9, W12, W14
.venv/bin/python odczytaj_arkusze.py --wariant W12
./uruchom.sh --stes 2026.12.11
.venv/bin/python pobierz_budynki.py --uzupelnij  # budynki EGiB tylko z nowego skrawka
.venv/bin/python pobierz_dzialki.py --stes 2026.12.11 --uzupelnij   # działki EGiB do 500 m
./uruchom.sh --stes 2026.12.11
```

Arkusze i profile skrypt czyta z `_pobrane/gddkia-2026.12.15/`, a plik SHP
z `_pobrane/gddkia-2026.12.19/`.

Tabliczki z nazwą wariantu („W12”) mają ramkę w kolorze osi tunelu i bywają
narysowane wprost na niej. Ramka ma 2–3 px grubości, a kreski tunelu 7–8 px,
więc przed składaniem kresek maska linii przechodzi przez otwarcie kwadratem
5 px. Bez tego oś W12 przy ul. Petrażyckiego szła po obrysie tabliczki
i robiła schodek do 22 m w bok na około 200 m. W SHP osie W9 i W12 są do
km 9,4 jedną linią.

Kontrola wobec tabeli analizy wielokryterialnej GDDKiA (opis z 15.12.2026,
kryteria FT-8, FT-10 i FT-11, suma odcinków A4–S52 i S52–Myślenice):

| wariant | oś SHP | długość S7 wg GDDKiA | tunele z profilu | wg GDDKiA | estakady z arkusza | wg GDDKiA |
|---|---|---|---|---|---|---|
| W9 | 23,77 km | 23,93 km | 0,80–8,56 i 21,40–23,65 km: 10,02 km | 10,02 km | 7 odcinków, 2,26 km | 2,35 km |
| W12 | 22,85 km | 23,00 km | 0,80–8,56 i 12,95–22,73 km: 17,54 km | 17,54 km | brak | 0 |
| W14 | 22,99 km | 23,13 km | 5 tuneli: 14,26 km | 14,26 km | 4 odcinki, 1,72 km | 1,83 km |

Estakady wychodzą o 0,1 km krótsze, bo próg szerokości ucina ich końce
o kilkanaście metrów. Oś odczytana z arkusza (pierwsza wersja tego wydania,
do 19.12.2026) odchylała się od osi SHP o 3,3 / 3,4 / 1,6 m (mediana), 8 / 11 /
7 m (95% punktów) i najwyżej 23 m. Jej tunele były krótsze o 0,1–0,5 km.
Arkusz pokrywa granice gmin z PRG w 94–96% punktów z dokładnością 2 px
(3,4 m), więc nałożenie ma dokładność **około 5 m**.

Drugi sprawdzian to budynki. Tabela GDDKiA podaje kolizje z budynkami
mieszkalnymi (SP-1, do 40 m od osi), z innymi budynkami (SP-2) oraz budynki
mieszkalne 40–100 m (SP-6) i 100–200 m od osi (SP-7). GDDKiA liczy je tylko od
odcinków naziemnych. Te same miary policzone od osi SHP bez tuneli
i budynków EGiB z 16.12.2026 (uzupełnionych 19.12.2026) dają (nasze / GDDKiA):

| wariant | SP-1 | SP-2 | SP-6 | SP-7 | mieszkalne w pasie |
|---|---|---|---|---|---|
| W9 | 62 / 60 | 52 / 51 | 127 / 126 | 345 / 342 | 55 |
| W12 | 12 / 11 | 14 / 13 | 52 / 50 | 159 / 156 | 11 |
| W14 | 47 / 47 | 34 / 34 | 71 / 71 | 197 / 196 | 43 |

Nadwyżka o 1–3 budynki to najpewniej ewidencja z innego dnia. Z osią
odczytaną z arkusza SP-6 wychodziło 136 i 80 zamiast 126 i 71 (W9, W14).

**Liczby tego wydania nie są porównywalne z wydaniem 2025.11.03.** Tam
korytarz to ślad złożony z linii jezdni i skarp, średnio 46–49 m szerokości.
Tu jest to pas 80 m narysowany przez GDDKiA, ten sam, od którego GDDKiA liczy
budynki „do 40 m od osi”. Do tego:

- **„nad tunelem” nie wlicza się do „do rozbiórki”.** Tunele mają 2–10 km
  i będą najpewniej drążone (patrz [Tunele](#tunele)),
- **nie ma łącznic.** Węzły są na arkuszu tylko kółkiem, więc kategoria
  „w łącznicach” jest pusta,
- **działki są z EGiB, a nie z materiałów.** Arkusze nie niosą ewidencji,
  więc `pobierz_dzialki.py` pobiera działki z usługi WFS GUGiK (warstwa
  `ms:dzialki`) do 500 m od pasa. Zajęta jest działka, którą tnie pas 80 m
  odcinków naziemnych; nad tunelem działka zajęta nie jest. Pas jest szerszy
  od faktycznego zajęcia, więc liczby działek i udziały to górne oszacowanie,
- **osuwiska są z SOPO (PIG-PIB)**, wspólne dla obu wydań (sekcja
  [Osuwiska (SOPO)](#osuwiska-sopo)). Oś z SHP przechodzi przez nie na
  długości 3,34 / 3,37 / 2,71 km (W9 / W12 / W14), a GDDKiA podaje w tabeli
  (kryterium FT-12) 3,34 / 3,37 / 2,72 km.

Wyniki (paczka PRG z 15.12.2026, EGiB z 16.12.2026 uzupełniona 19.12.2026;
w nawiasach pierwsza wersja wydania, z osią odczytaną z arkusza):

| wariant | adresy do rozbiórki | nad tunelem, poza rozbiórką | adresy ≤200 m | budynki mieszkalne w pasie |
|---|---|---|---|---|
| W9 | 57 (53) | 54 (54) | 1 083 (1 094) | 55 (55) |
| W12 | 11 (6) | 93 (92) | 949 (956) | 11 (9) |
| W14 | 43 (44) | 58 (52) | 887 (893) | 43 (43) |

Adresy do rozbiórki zmieniły się na krawędzi pasa: w Głogoczowie (W9, W12)
oś odczytana z arkusza odchodziła od osi SHP o kilkanaście do 23 m, więc
kilka domów, które były 1–7 m za pasem, jest w nim. Przy ul. 3 Maja
w Myślenicach (W14) tunel z profilu zaczyna się wcześniej niż odczytany, więc
trzy adresy przeszły z pasa do „nad tunelem”.

Działki (EGiB z 16.12.2026 uzupełniona 19.12.2026; górne oszacowanie, bo pas
jest szerszy od faktycznego zajęcia):

| wariant | zajęte w pasie | w tym zabudowane | zajęte >50% | zajęte >90% | zajęte [ha] | nad tunelem, bez zajęcia |
|---|---|---|---|---|---|---|
| W9 | 702 | 139 | 270 | 131 | 100,4 | 433 |
| W12 | 225 | 51 | 81 | 36 | 41,8 | 709 |
| W14 | 438 | 87 | 206 | 115 | 61,5 | 569 |

Zajęte hektary prawie równają się polu pasa (100,9, 42,4 i 62,9 ha). Drogi,
rowy i potoki też są działkami, więc pas jest pokryty działkami niemal
w całości.

Strona pokazuje przy tym wydaniu notę o metodzie (`"metoda": "korytarz"`
w `wersje.json`).

Serwer GDDKiA nie wysyła certyfikatu pośredniego, więc `curl` odrzuca
połączenie. Brakujący certyfikat (Certum OV TLS G2 R39 CA) jest pod adresem
z rozszerzenia AIA certyfikatu serwera. Po sprawdzeniu `openssl verify`
dokłada się go do zaufanych przez `curl --cacert`, a nie wyłącza
weryfikacji przez `-k`.

### Testy

```bash
.venv/bin/python testy.py                 # statyczne i spójność danych, ~2 s
.venv/bin/python testy.py --przegladarka  # dodatkowo klika stronę, ~40 s
```

Testy w przeglądarce szukają Chrome'a w `PATH`; inną przeglądarkę wskazuje
zmienna `CHROME`, np. Chromium z Playwright (`uvx playwright install chromium`):

```bash
CHROME=$(ls -d ~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome) \
  .venv/bin/python testy.py --przegladarka
```

Trzy grupy, każda odpowiada na inne pytanie:

| grupa | co sprawdza | czego wymaga |
|---|---|---|
| statyczne | składnia JS, kolizje nazw funkcji, domknięcie znaczników, czy skrypt sięga po istniejące elementy, czy każda warstwa ma przełącznik | niczego (poza `node` do składni) |
| dane | czy mapa pokazuje te same liczby co raport: progi zajęcia działek, liczba i zabudowa działek, strefy w `miary.json`, kody stref w indeksie adresów, brak `NaN` w JSON-ach, zgodność spisu wydań i list wariantów; **osobno dla każdego wydania** | `docs/dane/` i `raporty/` |
| przeglądarka | czy filtry faktycznie filtrują: rodzaje budynków, udział zajęcia działek, sumy w tabeli stref | Chrome |

Testy powstały z konkretnych wpadek i każdą z nich łapią — sprawdziłem to,
psując kod z powrotem:

- funkcja `zbudujListe()` dla działek przykryła starszą o tej samej nazwie
  i **filtr budynków przestał działać bez jednego błędu w konsoli** → test
  kolizji nazw,
- mapa zaokrąglała udział zajęcia do liczby całkowitej, więc działka zajęta
  w 90,4% wypadała z kategorii „ponad 90%", choć w CSV w niej była → test
  zgodności progów z raportem,
- `json.dump` zapisywał `NaN`, którego `JSON.parse` nie przyjmuje, i cała mapa
  się nie wczytywała → test na `NaN`.

Testy w przeglądarce serwują `docs/` na losowym porcie i sterują stroną z ramki
w tym samym origin — bez tego przeglądarka nie pozwoliłaby jej dotknąć. Chrome
działa w trybie headless, więc nic nie miga po ekranie.

### Szybkie przeliczenie miar

Pełne przeliczenie zajmuje **35–40 minut**, z czego zdecydowaną większość
domknięcie morfologiczne budujące ślad drogi. Definicja miary zmienia się
jednak dużo częściej niż sam ślad — wtedy patrzymy na tę samą geometrię
inaczej, a nie liczymy jej od nowa. `--tylko-miary` czyta gotowe
`raporty/stes-<data>/wariant-X-slad.gpkg` i podmienia w podsumowaniu wyłącznie kolumny miar
(działki, osuwiska, tereny zalewowe, obszary chronione) oraz listy działek:
**40 sekund zamiast 40 minut**.

Strefy adresów i budynków zostają wtedy z ostatniego pełnego przebiegu — do nich
trzeba wczytać 856 tys. punktów adresowych. Po zmianie sposobu liczenia **śladu**
(warstwy źródłowe, promień domknięcia, pas nad tunelem, szerokość łącznic) trzeba
puścić pełny raport: skrót policzyłby nowe miary na starej geometrii i nikt by
tego nie zauważył.

Zgodność obu ścieżek da się sprawdzić wprost — po pełnym przebiegu `--tylko-miary`
musi zostawić `podsumowanie.csv` i `dzialki.md` bajt w bajt takie same.

**Licz przez `uruchom.sh`, nie przez `python raport.py`.** Wrapper uruchamia
skrypt w cgroupie z twardym `MemoryMax`. Budowanie śladu to operacje na
geometrii o setkach tysięcy wierzchołków; bez limitu potrafią zająć kilkanaście
GB, a wtedy `systemd-oomd` ubija całą sesję użytkownika — pulpit, przeglądarkę
i edytor — zamiast samego skryptu.

## Co liczy

**Ślad drogi** to obszar między zewnętrznymi liniami skarp — teren faktycznie
zajęty pod budowę, średnio 46–49 m szerokości. Warstwy opisujące drogę to linie
(krawędzie jezdni, skarpy), nie poligony, więc ślad składany jest z nich przez
domknięcie morfologiczne. Szczegóły i kalibracja: [warstwy.md](warstwy.md).

### Węzły i łącznice

Ślad drogi budują warstwy opisujące **trasę główną** — pobocze, skarpy,
estakady. Łącznice węzłów (ślimaki, pętle) narysowano w materiałach osobno
i **samą kreską**, bez poboczy i skarp, więc domknięcie morfologiczne nie ma
tam czego domknąć: przy węźle ze śladu zostają tylko poligony estakad.

Nie da się z rysunku odczytać, jak szerokie są łącznice, więc szerokość
**przyjmujemy**: 8 m od kreski w każdą stronę, tyle co jednopasowa łącznica
z poboczami. To jedyne założenie w całym wyliczeniu i dlatego łącznice **nie
wchodzą do kolumny `w śladzie`** — mają własną strefę `w łącznicach`, a obok
niej kolumny powierzchniowe:

| kolumna | co znaczy |
|---|---|
| `w łącznicach` | punkty adresowe PRG w pasie łącznic — wliczone do `do rozbiórki` |
| `budynki w łącznicach` | obrysy EGiB tamże — i tak samo dla rodzajów budynków |
| `łącznice [ha]` | teren łącznic leżący **poza** śladem drogi |
| `działki w łącznicach` | działki, które tyka tylko węzeł — wliczone do `działki` i do `zajęte [ha]` |

Odległości 20/30/50/200 m liczą się także od łącznic — patrz sekcja o strefach
wyżej.

Rząd wielkości — kolumna `łącznice [ha]` to teren węzłów leżący **poza** śladem
drogi, reszta to obiekty, które tyka wyłącznie węzeł:

| wariant | zajęte [ha] | łącznice [ha] | adresy | budynki | działki |
|---|---|---|---|---|---|
| A | 163,5 | 15,6 | 11 | 17 | 214 |
| B | 164,7 | 9,9 | 16 | 34 | 113 |
| C | 157,6 | 9,2 | 7 | 16 | 144 |
| D | 159,0 | **22,2** | 11 | 34 | **367** |
| E | 145,8 | 12,8 | 5 | 16 | 113 |
| F | 201,2 | 19,3 | 24 | 55 | 215 |

Najciekawszy jest wariant D: ma **najmniejszy ślad drogi** ze wszystkich, ale
**najbardziej rozbudowane węzły**. Dopóki liczyło się sam ślad, wyprzedzał
wariant C o 240 działek; po doliczeniu łącznic przewaga topnieje do **17**.
To samo w drugą stronę dotyczy F, który wypadał najgorzej i po doliczeniu
węzłów wypada jeszcze gorzej — 55 budynków stoi tam w samych łącznicach.

Łącznice wchodzą do **wszystkich** miar na równi ze śladem: do `do rozbiórki`,
do liczby i powierzchni zajętych działek, a także do hektarów osuwisk, terenów
zalewowych i obszarów chronionych — łącznica nad osuwiskiem to ten sam problem
inżynieryjny, co jezdnia nad osuwiskiem.

Wynik jest wrażliwy na przyjętą szerokość — dla wariantu A przy ±5 m wyszłoby
10,3 ha, przy ±8 m 15,6 ha, przy ±12 m 22,5 ha — więc trzeba go czytać jako
oszacowanie, a nie pomiar. Kolumna `łącznice [ha]` istnieje właśnie po to, żeby
dało się oszacować, ile wyniku na tym założeniu stoi, i w razie potrzeby je
odjąć. Na mapie łącznice mają własny
przełącznik i **przerywany obrys**, żeby odróżniały się od śladu wyliczonego
wprost z narysowanych linii. Szczegóły i dowód, że to geometria w terenie,
a nie rysunek poglądowy: [warstwy.md](warstwy.md).

### Tunele

Odcinki tunelowe leżą w osobnej warstwie (`otrasyS7wtunelu_*`, `otrasyBDIwtunelu_*`)
i stanowią istotną część długości trasy w każdym z wariantów.

> Do wydania z listopada 2025 raport twierdził, że wariant E tuneli nie ma.
> Wynikało to z braku warstwy w plikach GML, których używaliśmy wcześniej —
> materiały źródłowe pokazują dla E 5,24 km odcinków tunelowych.

Nad tunelem drążonym budynki zostają, ale nad tunelem budowanym metodą odkrywkową
teren jest rozkopany na całej szerokości i budynki znikają tak samo jak na
powierzchni. Raport nie rozstrzyga, która technologia gdzie zostanie użyta —
podaje te adresy w **osobnej kolumnie `nad tunelem`**, żeby dało się je doliczyć
lub odliczyć świadomie:

```
do rozbiórki  =  w śladzie  +  nad tunelem
```

Pas wykopu przyjęto jako ±30 m od osi tunelu — tyle, ile wynosi połowa
zmierzonej szerokości śladu na powierzchni (47,7–57,9 m). Steruje tym
`SZEROKOSC_ODKRYWKI` w [consts.py](consts.py).

W wydaniu 2026.12.11 jest inaczej. Tunele mają tam 2–10 km i będą najpewniej
drążone, więc `nad tunelem` zostaje osobną kolumną, ale **nie wlicza się do
`do rozbiórki`** ani do sumy budynków w korytarzu. Tak samo liczy GDDKiA:
budynki do 40 m od osi tylko na odcinkach naziemnych. Kolumny narastające
`≤20 m` … `≤200 m` obejmują te adresy dalej, bo mówią o odległości, a nie
o rozbiórce. Które kategorie wchodzą do rozbiórki, rozstrzyga
`strefy_rozbiorki()` w [functions.py](functions.py).

**Strefy** są rozłączne (`w śladzie`, `nad tunelem`, `w łącznicach`, `0-20 m`,
`20-30 m`, `30-50 m`, `50-200 m`), a obok nich raport podaje kolumny narastające
(`≤20 m` … `≤200 m`). Odległość liczona jest **do drogi**, czyli do bliższego
z dwojga: korytarza (ślad powierzchniowy razem z pasem nad tunelem) albo
łącznicy węzła. Dom 40 m od ślimaka trafia więc do `30-50 m`, choć od trasy
głównej dzieli go 300 m.

`w łącznicach` jest trzecią kategorią przylegającą do drogi, obok `w śladzie`
i `nad tunelem`: budynek stojący w pasie łącznicy znika tak samo jak ten pod
jezdnią, więc liczy się do rozbiórki.

```
do rozbiórki  =  w śladzie  +  nad tunelem  +  w łącznicach
≤20 m         =  do rozbiórki  +  0-20 m
```

Zostaje jednak osobną kolumną, bo niesie założenie, którego dwie pozostałe nie
mają — szerokość łącznicy jest **przyjęta** (8 m od osi), a nie odczytana
z rysunku. Kto chce liczby wolnej od tego założenia, odejmuje `w łącznicach`
od `do rozbiórki`.

## Wyniki

W katalogu `raporty/stes-<data>/`, osobno dla każdego wydania STEŚ:

| plik | zawartość |
|---|---|
| `podsumowanie.csv` | wiersz na wariant: strefy, budynki, działki i tereny wrażliwe |
| `rozbiorka.md` | listy adresów do rozbiórki, pogrupowane po miejscowościach |
| `dzialki.md` | działki przecinane przez korytarz z udziałem zajęcia, pogrupowane po obrębach |
| `wariant-X-rozbiorka.csv` | te same adresy w formie tabelarycznej |
| `wariant-X-adresy.csv` | wszystkie adresy do 200 m: odległość i strefa |
| `wariant-X-dzialki.csv` | działki przecinane przez korytarz: TERYT, udział zajęcia, zabudowa |
| `wariant-X-slad.gpkg` | do QGIS: warstwy `korytarz`, `lacznice`, `budynki` i `adresy` |

### Adresy a budynki — dwie różne miary

Podsumowanie podaje obok siebie liczby liczone **z punktów adresowych PRG**
i **z obrysów budynków EGiB**. To nie jest ta sama wielkość policzona dwa razy,
tylko dwie niezależne miary, i nie należy ich mylić:

- punkt adresowy to jedna współrzędna — jeden budynek może mieć kilka adresów
  albo nie mieć żadnego (garaże, stodoły, budynki gospodarcze),
- obrys budynku to rzeczywisty kształt — budynek stojący w śladzie połową
  liczy się jako trafiony, bo pas zajęcia terenu i tak go obejmuje,
- EGiB liczy wszystko, co stoi, dlatego obok kolumny `budynki` jest
  `budynki mieszkalne` (`RODZAJ = 'm'`), i to ona jest porównywalna
  z liczbą adresów.

Budynki liczone są w **tej samej siatce stref co adresy** — `w śladzie`,
`nad tunelem`, `0-20 m`, `20-30 m`, `30-50 m`, `50-200 m` plus kolumny
narastające `≤20 m` … `≤200 m`. Strefę rozstrzyga odległość do najbliższej
części korytarza, dokładnie jak przy adresach.

Siatka powtórzona jest **dwa razy**: z przedrostkiem `budynki` dla wszystkich
obiektów z EGiB i `budynki mieszkalne` dla `RODZAJ = 'm'`. Bez tego rozróżnienia
liczby w dalszych strefach są mylące — w pasie 50–200 m sporą część stanowią
stodoły, garaże i budynki gospodarcze, a pytanie brzmi zwykle „ilu ludzi to
dotyczy”, nie „ile obiektów stoi”.

Skala rozbieżności dla całej drogi (ślad, pas nad tunelem i łącznice),
wydanie 2025.11.03:

| wariant | adresy „do rozbiórki" | budynki | budynki mieszkalne |
|---|---|---|---|
| A | 136 | 250 | 151 |
| B | 133 | 257 | 156 |
| C | 163 | 292 | 177 |
| D | 80 | 179 | 96 |
| E | 70 | 143 | 86 |
| F | 148 | 281 | 167 |

Blisko dwukrotna różnica w kolumnie `budynki` to w większości zabudowa
gospodarcza. Po zawężeniu do mieszkalnych zostaje od 9 do 23 procent w górę
względem liczby adresów.

Pokrycie obu zbiorów nie jest pełne: w korytarzu wariantu A **76%** punktów
adresowych leży wewnątrz jakiegoś obrysu z EGiB (w samym śladzie 70%).
Pozostałe to punkty postawione obok budynku, działki z adresem bez zabudowy
albo braki w ewidencji — raport tego nie rozstrzyga.

Budynki są **opcjonalne**: jeśli `budynki/budynki.gpkg` nie ma, raport liczy się
jak dotąd, tylko bez kolumn budynkowych.

### Szkoły, przychodnie i inne budynki użyteczności publicznej

EGiB klasyfikuje każdy budynek polem `RODZAJ` (atrybut `EGB_RodzajWgKST`).
Bez tego podziału szkoła i stodoła liczą się tak samo, dlatego obok
`budynki mieszkalne` raport wydziela dwie kategorie:

| kod | znaczenie | kolumna w raporcie |
|---|---|---|
| `m` | mieszkalny | `budynki mieszkalne` |
| `k` | oświaty, nauki i kultury oraz sportu | `budynki oświaty i sportu` |
| `z` | szpitala i inne budynki opieki zdrowotnej | `budynki opieki zdrowotnej` |
| `g` | produkcyjny, usługowy i gospodarczy | — |
| `t` | transportu i łączności | — |
| `b` | biurowy | — |
| `h` | handlowo-usługowy | — |
| `p` | przemysłowy | — |
| `s` | zbiornik, silos i budynek magazynowy | — |
| `i` | budynek niemieszkalny (reszta) | — |

Pełne oznaczenia:
[infografika GUGiK](https://www.gov.pl/web/zagospodarowanieprzestrzenne/infografika-oznaczenia-budynkow-egib-opis).
Mapa rozwija te skróty w dymkach — sama litera nic nie mówi. Kody spoza
klasyfikacji (w danych zdarza się `x`) pokazywane są wprost, bez zgadywania.

Uwaga dla pracujących na surowych danych: usługa WFS zapisuje braki jako
**literał `"None"`**, a nie pustą wartość. Dotyczy to zwłaszcza liczby
kondygnacji (ok. 3,3 tys. rekordów). `pobierz_budynki.py` zamienia je na
prawdziwe braki przy wczytaniu.

Obie kategorie liczone są w tej samej siatce stref co reszta. Rozkład:

| wariant | oświata: korytarz / ≤200 m | zdrowie: korytarz / ≤200 m |
|---|---|---|
| A | **1** / 2 | 0 / 1 |
| B | 0 / 1 | 0 / 0 |
| C | 0 / 6 | 0 / 0 |
| D | 0 / 10 | 0 / 1 |
| E | 0 / 13 | 0 / **8** |
| F | 0 / 4 | 0 / 0 |

Ten jeden budynek oświatowy w śladzie wariantu A to **Szkoła Podstawowa nr 1
im. Adama Mickiewicza w Świątnikach Górnych** (1331 m²). Leży w strefie
`nad tunelem`, więc jej los zależy od technologii drążenia — przy metodzie
odkrywkowej znika razem z resztą pasa.

Warto zestawić to z liczbą rozbiórek: wariant E wypada najlepiej pod względem
budynków w korytarzu (143), ale ma najwięcej obiektów oświatowych i zdrowotnych
w pasie 200 m.

**Czego EGiB nie powie.** Remizy OSP nie mają własnej klasy — trafiają do `i`
razem z szopami i wiatami, podobnie kościoły, poczty czy świetlice. Żeby je
wyodrębnić, trzeba drugiego źródła (OpenStreetMap albo BDOT10k, który ma funkcje
budynków i nazwy własne). Raport ich nie wskazuje i nie udaje, że potrafi.

### Mieszkania, a nie budynki — czego nie wiemy

Raport liczy **punkty adresowe i budynki**, nie gospodarstwa domowe. Blok
z pięćdziesięcioma mieszkaniami byłby tu jednym budynkiem i jednym adresem.
Sprawdziliśmy trzy możliwe źródła liczby mieszkań i żadne nie nadaje się do
użycia:

| źródło | dlaczego odpada |
|---|---|
| **NOBC** (rejestr TERYT, GUS) | formalnie obejmuje budynki *i mieszkania*, ale nie jest publiczny — bezpłatnie GUS udostępnia tylko TERC, SIMC i ULIC; NOBC wymaga wniosku, a dla podmiotów spoza wyłączeń ustawowych może być odpłatny |
| **bazy adresowe firm kurierskich** | własnościowe i niepublikowane, a przy tym pochodne od PRG/EMUiA — nie są niezależnym źródłem, a pobieranie ich łamałoby regulaminy i nie byłoby odtwarzalne |
| **OpenStreetMap** | ma właściwy tag `building:flats`, ale pokrycie jest znikome: **3 300 obiektów w całej Polsce**, a w korytarzu wariantu A dokładnie **2** (przy 1 164 adresach w OSM na tym obszarze) |

**W tych korytarzach to jednak nie ma znaczenia.** Wśród budynków mieszkalnych
w śladzie i nad tunelem nie ma ani jednego czterokondygnacyjnego w żadnym
wariancie; mediana powierzchni zabudowy to 109–121 m², a największy budynek
mieszkalny ma 399 m². To zabudowa jednorodzinna, więc przybliżenie „jeden
budynek ≈ jedno gospodarstwo domowe" się broni.

Gdyby trasa kiedyś dotknęła zabudowy wielorodzinnej, jedyne realne drogi to
pełny EGiB ze starostwa (ewidencja prowadzi lokale jako osobne obiekty; bezpłatna
jest tylko geometria z podstawowymi atrybutami) albo wniosek do GUS o NOBC.

### Działki i tereny wrażliwe

Poza adresami i budynkami raport podaje miary dotyczące **samej drogi**, a nie
tego, co przy niej stoi. Liczone są od całej drogi: śladu, pasa nad tunelem
i łącznic węzłów — łącznica nad osuwiskiem to ten sam problem inżynieryjny, co
jezdnia nad osuwiskiem. Ceną jest to, że przyjęta szerokość łącznicy wchodzi tu
wprost do hektarów; ile jej przypada, mówi osobna kolumna `łącznice [ha]`:

| kolumna | co znaczy |
|---|---|
| `działki` | ile działek ewidencyjnych przecina droga — ślad, pas nad tunelem i łącznice węzłów |
| `zajęte [ha]` | powierzchnia tych działek przypadająca na drogę |
| `działki zabudowane` | z tego takie, na których stoi budynek z EGiB |
| `działki niezabudowane` | pozostałe — pola, łąki, nieużytki |
| `działki zajęte >50%` | działki, z których droga zabiera ponad połowę |
| `działki zajęte >90%` | działki zajęte niemal w całości |
| `działki w śladzie`, `działki nad tunelem`, `działki w łącznicach` | ta sama trójka kategorii, co przy adresach i budynkach; ich suma to `działki` |
| `działki 0-20 m` … `działki 50-200 m`, `działki ≤20 m` … | działki, które droga omija, ale przechodzi obok — licząc od najbliższego punktu działki |
| `osuwiska [ha]` | ile korytarza przechodzi przez osuwiska z SOPO |
| `ruchy masowe [ha]` | tereny zagrożone ruchami masowymi ziemi z SOPO |
| `tereny zalewowe [ha]` | tereny zagrożone powodzią |
| `obszary chronione [ha]` | obszary chronione przyrodniczo, łącznie |
| `park narodowy [ha]` i dalsze | rozbicie na dziesięć kategorii ochrony |

Osuwisk nie dzielimy na czynne i nieczynne, choć dla kosztu i ryzyka budowy
różnica jest kluczowa. SOPO podaje aktywność tylko w kartach osuwisk, a nie
w usłudze, z której je pobieramy. Do grudnia 2026 osuwiska były z rysunków
STEŚ z podziałem na aktywność, ale tamte sięgały tylko do szerokości 49,958°
i pod trasami z grudnia 2026 prawie ich nie było. Obszary chronione rozbite
są na dziesięć kategorii ochrony. Zera też zapisujemy: informacja, że **żaden wariant
nie tyka parku narodowego, rezerwatu ani obszaru Natura 2000**, jest sama
w sobie wynikiem i lepiej, żeby wynikała z tabeli niż z niczyjego zapewnienia.

Działki dostały **taką samą siatkę stref jak adresy i budynki**, bo pytanie
„jak blisko" dotyczy właściciela gruntu tak samo jak mieszkańca domu — z tą
różnicą, że działka nie ma jednej odległości, tylko kształt, więc liczymy od jej
najbliższego punktu. Na mapie te liczby stoją w trzeciej kolumnie tabeli stref;
biorą się wprost z raportu, bo mapa ściąga tylko działki przecinane przez drogę
— tych w promieniu 200 m są dziesiątki tysięcy.

Sama liczba działek nie mówi jednak, jak dotkliwe jest zajęcie, więc podajemy
też **udział zajęcia**: działki tracące ponad 50% i ponad 90% powierzchni.
Skraj działki to co innego niż działka zabrana w całości, a między nimi leży
przypadek najbardziej kłopotliwy dla właściciela: resztówka, czyli kawałek zbyt
mały albo źle ukształtowany, żeby dało się go dalej używać. Pełną listę działek
z procentem zajęcia i identyfikatorem TERYT zapisujemy w `dzialki.md`.

Liczba działek jest istotna niezależnie od zabudowy: wywłaszczenie części
działki dotyka właściciela także wtedy, gdy nie stoi na niej dom. Osuwiska
i tereny zalewowe to z kolei argument inżynieryjny i kosztowy, a nie
mieszkaniowy — mówią, przez co droga ma przejść, a nie co zburzy.

Warstwy pochodzą z materiałów STEŚ, poza osuwiskami i terenami zagrożonymi
ruchami masowymi, które są z SOPO (`osuwiska/osuwiska.gpkg`, jeden plik dla
wszystkich wydań). Działki są własne dla każdego wariantu
(przycięte do jego obszaru), pozostałe są wspólne i leżą w `kontekst.gpkg` wydania
— są bajt w bajt identyczne we wszystkich wariantach, więc sześć kopii
kosztowałoby 255 MB nadmiaru.

## Sprawdzanie pojedynczego adresu

```bash
./uruchom.sh --adres "Osterwy 41P"     # ulica i numer
./uruchom.sh --adres "Golkowice 116"   # adres wiejski, bez ulicy
./uruchom.sh --adres "Osterwy"         # sama ulica — skrót do najbliższego wariantu
```

Dla podanego adresu wypisuje odległość i strefę w każdym z wariantów:

```
Juliusza Osterwy 41P, 30-699 Kraków
  wariant     od korytarza   od powierzchni   strefa
  A                3215.9m          3215.9m   poza 200 m
  B                 100.9m           152.0m   50-200 m
  C                 691.4m           691.4m   poza 200 m
```

Kolumna `od powierzchni` liczona jest z pominięciem pasa nad tunelem, więc różnica
między nią a `od korytarza` pokazuje, że najbliżej przebiega odcinek tunelowy.

Tryb korzysta z zapisanych plików `wariant-X-slad.gpkg`, więc odpowiada od razu —
ale wymaga wcześniejszego przeliczenia (`./uruchom.sh`).

## Wiarygodność

Kontrola dotyczy kompletności danych adresowych: czy PRG nie gubi adresów,
których istnienie potwierdza niezależne źródło. Zestawienie z OpenStreetMap
dla korytarza wariantu A + 200 m:

| | liczba |
|---|---|
| adresy PRG | 1289 |
| adresy OSM | 1164 |
| OSM bez odpowiednika w PRG (15 m) | 32 (3%) |
| PRG bez odpowiednika w OSM (15 m) | 183 (14%) |

**PRG jest zbiorem szerszym, nie węższym** — zna 183 adresy nieobecne w OSM,
a brakuje mu 32 znanych OSM-owi. Gdyby systematycznie gubił adresy, proporcja
byłaby odwrotna. Te 32 to prawdopodobnie nowa zabudowa jeszcze nieujęta
w rejestrze albo błędy w OSM; przy 1289 adresach mówimy o wpływie rzędu 2%.

## Mapa online

Statyczna strona z mapą wariantów i wyszukiwarką adresu, wystawiana przez
GitHub Pages z katalogu [docs/](docs/):

<https://lechup.github.io/stop-s7/>

**Wydanie materiałów STEŚ** wybiera się nad przyciskami wariantów; domyślne
jest najnowsze. Przy jednym wydaniu zamiast listy stoi sama data. Na starszym
wydaniu strona mówi wprost, że jest nowsze, i podaje do niego skrót — ktoś,
kto wszedł z cudzego linku, nie może wziąć nieaktualnego przebiegu za obecny.
Po zmianie wydania wyszukiwarki odpowiadają od nowa, bo ten sam dom może
w nowym leżeć zupełnie gdzie indziej względem trasy.

Wpisanie adresu pokazuje odległość i strefę we wszystkich wariantach naraz —
to odpowiednik trybu `--adres`, tyle że w przeglądarce. Budynki i adresy widać
we wszystkich strefach do 200 m, a każdą strefę da się osobno odkliknąć
(skróty `tylko ślad` i `wszystkie`), żeby odsiać tło i zobaczyć sam pas zajęcia
terenu.

Poza korytarzem, budynkami i adresami mapa pokazuje dwie warstwy terenowe:
**działki zajęte** (te przecinające korytarz, czyli dokładnie te, które raport
liczy) oraz cztery warstwy terenowe przycięte do 500 m od korytarza: **osuwiska**,
**obszary zagrożone ruchami mas**, **tereny zalewowe** i **obszary chronione**,
każda z osobnym przełącznikiem.

Obszary chronione są podpisane rodzajem, bo rozróżnienie ma znaczenie
merytoryczne: dzielą się na parki narodowe, rezerwaty, dwa typy Natury 2000
i kilka dalszych kategorii. Rodzaj siedzi w atrybucie `Layer` materiałów
źródłowych — i to **jedyna** informacja, jaką one niosą: pozostałe atrybuty to
`EntityHand` (uchwyt obiektu w DXF-ie) i `Text` („SOLID", czyli wzór
kreskowania), a tereny zalewowe nie mają nawet tego. Osuwiska i tereny
zagrożone z SOPO mają tylko numer w usłudze, bez nazw i bez aktywności.

Dlatego podpis uzupełniamy tym, co da się wyliczyć: **powierzchnią** fragmentu
w promieniu 500 m, **gminą** (z granic administracyjnych w `kontekst.gpkg`)
i **kilometrażem** najbliższego słupka trasy. Kilometraż jest tu najcenniejszy —
to nim posługuje się dokumentacja, więc „osuwisko, km 22+900" da się
wskazać w uwagach do konsultacji. Podpis pokazuje dymek po kliknięciu
w obszar. Wcześniej obszary od 2 ha miały podpis stały, ale przy kilkudziesięciu
plamach na wariant zasłaniał on mapę, zwłaszcza na telefonie.

Budynki da się zawęzić w **dwóch wymiarach naraz** — po rodzaju z EGiB
i po liczbie kondygnacji nadziemnych. Dwie zwijane listy pod przełącznikiem
warstwy, z liczbą obiektów przy każdej pozycji i skrótami `wszystkie` / `żadne`.
Liczniki są fasetowe: lista rodzajów pokazuje liczby z uwzględnieniem stref
i filtra kondygnacji, ale nie samej siebie — inaczej odznaczenie pozycji
zerowałoby jej własną liczbę.

Filtr kondygnacji ma kubełki `1`, `2`, `3`, `4+` oraz dwa osobne na braki:
**`brak uprawnień`** i **`nieznana`**. To rozróżnienie jest istotne, bo znaczą
co innego — przy 20% budynków usługa WFS zwraca dosłowne `brak_uprawnień`
(atrybut istnieje, ale darmowy dostęp go nie obejmuje), a przy 45% wartości
po prostu nie ma. Razem daje to prawie dwie trzecie budynków bez użytecznej
liczby kondygnacji i strona mówi o tym wprost. Część znanych liczb pochodzi
z pobrania z września 2026 — patrz [Obrysy budynków (EGiB)](#obrysy-budynków-egib).
Zaznaczyć można dowolną kombinację, a wybór działa
jednocześnie na mapę i na statystyki: można obejrzeć same domy mieszkalne,
albo mieszkalne razem z oświatą i opieką zdrowotną. Wybór przeżywa zmianę
wariantu.

Warstwa działek na mapie sięga **200 m od drogi** i dzieli się na te same
strefy co adresy i budynki, więc przełączniki stref działają na nią tak samo —
wcześniej miała wyłącznie działki przecięte przez drogę i odklikanie „0-20 m"
nie zmieniało nic. Barwa mówi, czy działkę droga zabiera, czy tylko przechodzi
obok; kliknięcie podaje identyfikator TERYT, obręb, gminę, powierzchnię oraz
udział zajęcia albo odległość od drogi.

Granice są upraszczane o 1 m przed zapisem — przy skali mapy to niewidoczne,
a bez tego warstwa ze strefami ważyłaby dwa razy tyle (541 kB po gzipie zamiast
ponad megabajta).

Poza tym warstwa ma **dwa filtry naraz**, jak budynki. Pierwszy dzieli
je na **zabudowane i niezabudowane**, drugi na **udział zajęcia**: ponad 90%
(praktycznie cała), 50–90% (resztówka) i do 50%. Progi są te same, co
w podsumowaniu, więc liczby na mapie i w CSV zestawia się wprost — sprawdzane
jest to automatycznie po każdym eksporcie. Liczby przy filtrach uwzględniają
drugi wymiar, więc po zawężeniu do działek zabudowanych widać, ile z nich traci
ponad 90% powierzchni (w wariancie A: 42 z 326). Rozróżnienie jest istotne, a proporcja
zaskakuje: spośród działek przecinanych przez korytarz zabudowanych jest tylko
około **20%** (np. w wariancie A 300 z 1534). Reszta to pola, łąki i nieużytki,
których właściciele nie pojawią się w żadnej statystyce budynków ani adresów.

Obok wyszukiwarki adresów działa **wyszukiwarka działek** — po identyfikatorze
TERYT (`120903_4.0002.107`), po obrębie z numerem albo po samym numerze.
Kolejność członów nie ma znaczenia: `32/2 P-96` i `P-96 32/2` znaczą to samo.
W Krakowie obręb sam jest numerem (`P-96`), więc wymaganie jednej kolejności
gubiłoby połowę zapytań — a użytkownik nie ma skąd wiedzieć, której oczekujemy. Wynik pokazuje dla **każdego** wariantu albo procent zajęcia
działki, albo odległość od korytarza — a gdy działka leży dalej niż promień
indeksu, mówi to wprost.

Obie wyszukiwarki podają obok wyniku **kilometraż** — pikietaż z materiałów
STEŚ (warstwa `kilometraz_100m`), czyli tę samą liczbę, którą posługują się
projektanci. Dzięki temu adres albo działkę da się od razu powiązać z opisem
w dokumentacji i z konkretnym odcinkiem na przekrojach. Podajemy go tylko dla
wariantów przechodzących bliżej niż 200 m, bo dalej przestaje cokolwiek
znaczyć.

To odpowiedź na inne pytanie niż wyszukiwarka adresów: wywłaszczenie części
działki dotyka właściciela także wtedy, gdy nic na niej nie stoi. Indeks obejmuje **31 565 działek** w promieniu 500 m od któregokolwiek
wariantu — tak samo jak indeks adresów. Zasięg szerszy niż samo przecięcie jest
tu z rozmysłu: działka bez zabudowy nie ma adresu, więc jej właściciel nie
znajdzie się w wyszukiwarce adresów i bez tego nie miałby żadnego sposobu, żeby
cokolwiek sprawdzić.

Spośród 5680 działek faktycznie przecinanych przez korytarz **4209 dotyka tylko
jeden wariant**, a zaledwie 11 wszystkie sześć. Wybór przebiegu nie przesuwa
więc tego samego ciężaru z miejsca na miejsce — przesądza o losie konkretnych,
w większości różnych ludzi.

Strona ma motyw jasny i ciemny. Domyślnie idzie **za ustawieniem systemu**
i reaguje na jego zmianę w locie; przycisk w nagłówku pozwala wybrać jawnie,
a wybór zapamiętuje `localStorage`. Kafelki OpenStreetMap są jasne, więc
w motywie ciemnym odwracamy je filtrem CSS — zamiast dokładać drugiego dostawcę
kafelków i kolejną politykę użytkowania.

Sekcja **„Korytarz przechodzi przez"** podaje miary terenowe dla całego
korytarza: liczbę działek, zajętą powierzchnię, osuwiska i tereny zagrożone
ruchami masowymi, tereny zalewowe i obszary chronione. Te same liczby stoją przy
przełącznikach odpowiednich warstw. Pochodzą **wprost z `podsumowanie.csv`**,
więc mapa nie może pokazać czegoś innego niż raport — to ten sam wynik, a nie
drugie liczenie.

Miary terenowe są osobno od tabelki stref, bo mierzą co innego: strefy liczą
obiekty w sztukach i dotyczą otoczenia drogi, a te — hektary samego korytarza.

Przy każdej strefie stoi liczba adresów i budynków, a pod spodem suma tego, co
aktualnie widać na mapie — reagująca na odklikanie strefy, wybór rodzaju
budynku i wyłączenie całej warstwy. Liczby zgadzają się z `podsumowanie.csv`, więc tabelka w panelu jest
jednocześnie legendą i kontrolą. Widok zapisuje się
w adresie URL (`#C/17/49.9454/19.9742`), a po sprawdzeniu adresu dochodzi
piąty segment z samym adresem:

```
#A/17/49.9914/19.9833/Juliusza%20Osterwy%7C41P%7CKrak%C3%B3w
```

Wybrane starsze wydanie dochodzi przed wariantem
(`#2025.11.03/A/17/49.9914/19.9833`). Najnowszego link nie zapisuje celowo:
taki link idzie za materiałami aktualnymi w chwili otwarcia, a nie w chwili
wysłania. Starsze linki, sprzed wyboru wydań, otwierają się więc na najnowszym.

Otwarcie takiego linku odtwarza komplet: wypełnia pole wyszukiwania, stawia
znacznik i rozwija tabelkę z odległościami we wszystkich wariantach. Dzięki temu
udostępnia się nie „mapę gdzieś w okolicy", tylko konkretną odpowiedź na pytanie
„co z tym domem". Starsze linki bez tego segmentu działają jak dotąd, a gdy
adresu nie ma już w danych, strona mówi to wprost zamiast pokazać gołą mapę.

Do mapy dołączona jest strona [metoda.html](docs/metoda.html) —
„Jak to policzono i czego nie wiemy". Opisuje sposób odtworzenia śladu, obie
miary, granice danych i kontrole, z kotwicami przy sekcjach (`#kontrole`,
`#mieszkania`), żeby dało się podlinkować konkretny akapit w sporze o liczby.
Jest osobnym adresem, więc można ją podesłać bez mapy. Trzecia podstrona,
[osadz.html](docs/osadz.html), to generator kodu do wstawienia mapy na cudzą
stronę — opisany [niżej](#osadzanie-mapy-na-innych-stronach).

Dane generuje [eksport_web.py](eksport_web.py):

```bash
.venv/bin/python eksport_web.py                     # wszystkie policzone wydania
.venv/bin/python eksport_web.py --stes 2025.11.03   # jedno
```

Każde wydanie dostaje katalog `docs/dane/stes-<data>/`:

| plik | zawartość | po gzipie |
|---|---|---|
| `wariant-X.geojson` | korytarz, budynki, adresy i warstwy terenowe jednego wariantu | 171–299 kB |
| `wariant-X-dzialki.geojson` | działki do 200 m od drogi ze strefą, wczytywane leniwie | 280–560 kB |
| `miary.json` | miary terenowe do panelu, czytane z `podsumowanie.csv` | 2 kB |
| `wydanie.json` | warianty wydania, metoda (`"korytarz"` przy arkuszach), brak działek | <1 kB |

Wspólne dla wszystkich wydań są:

| plik | zawartość | po gzipie |
|---|---|---|
| `wersje.json` | spis wydań z wariantami każdego i wskazaniem domyślnego (najnowszego) | <1 kB |
| `adresy-index.json` | 17 340 adresów z odległością i strefą dla każdego wariantu każdego wydania, z kilometrażem | 650 kB |
| `dzialki-index.json` | 42 849 działek: procent zajęcia albo odległość dla każdego wariantu każdego wydania, z kilometrażem | 1 000 kB |

Indeksy są wspólne, bo nowe trasy biegną gdzie indziej niż stare. Przy
indeksie na wydanie adres przy trasie z 2025 nie znajdował się na stronie
z wydaniem z 2026. Działkę, której nie ma w danych jednego wydania (warstwa
STEŚ 2025 sięga 300–500 m od trasy), mierzymy obrysem z drugiego.
`wersje.json` powstaje z tego, co faktycznie leży w `docs/dane/`, a indeksy
liczą się zawsze dla wszystkich wydań ze spisu, więc eksport jednego wydania
nie wymazuje pozostałych.

Jedno wydanie waży 3,6 MB po kompresji, ale nikt nie pobiera całości: przeglądarka
bierze jeden wariant naraz, a działki i indeksy wyszukiwarek dopiero wtedy, gdy
ktoś ich użyje. Wejście na stronę kosztuje więc jeden plik wariantu, około
220 kB. Przy takich rozmiarach nie ma po co sięgać po kafelki wektorowe —
wystarczy zwykły GeoJSON, a Pages sam serwuje gzip.

Indeks obejmuje adresy do **500 m** od któregokolwiek wariantu, czyli dalej niż
raportowe 200 m — ktoś mieszkający tuż za granicą strefy dostaje konkretną liczbę
zamiast „nie znaleziono".

Dwie rzeczy warte uwagi przy zmianach:

- **`allow_nan=False` przy zapisie JSON-a.** Braki w danych to `NaN`, a `NaN`
  jest w Pythonie logicznie prawdziwy, więc `wartość or ""` go przepuszcza.
  `json.dump` zapisuje wtedy literał `NaN`, którego `JSON.parse` w przeglądarce
  **nie przyjmuje** — a Python taki plik czyta bez mrugnięcia, więc błąd
  przechodzi testy i wysypuje się dopiero u użytkownika.
- **Kafelki podkładu pochodzą z serwerów OpenStreetMap.** Przy większym ruchu
  wypada przejść na własny lub płatny serwis kafelków — polityka OSM dopuszcza
  lekkie użycie, nie ruch z kampanii.

### Statystyki odwiedzin

Strona liczy odwiedziny przez [GoatCounter](https://www.goatcounter.com/):

<https://stop-s7.goatcounter.com>

Wybrany świadomie zamiast Google Analytics: nie używa ciasteczek, nie zbiera
danych identyfikujących i według dokumentacji nie wymaga banera zgody — a przy
stronie, na którą ludzie wchodzą sprawdzić, czy stracą dom, wysyłanie ich ruchu
do Google byłoby kiepskim pomysłem.

Poza odsłonami liczone są zdarzenia:

| zdarzenie | kiedy |
|---|---|
| `wyszukiwanie` | zapytanie zwróciło trafienia |
| `wyszukiwanie-bez-wyniku` | zapytanie nic nie znalazło — dużo takich znaczy, że promień indeksu (500 m) jest za mały albo ludzie pytają spoza obszaru |
| `sprawdzenie-adresu` | ktoś kliknął wynik, czyli faktycznie sprawdził swój adres |
| `wyszukiwanie-dzialki`, `wyszukiwanie-dzialki-bez-wyniku`, `sprawdzenie-dzialki` | to samo dla wyszukiwarki działek |
| `wariant-X` | świadome przełączenie wariantu (wczytanie strony się nie liczy) |
| `adres-z-linku`, `dzialka-z-linku` | ktoś wszedł z linku niosącego adres albo działkę — miara tego, czy udostępnianie działa |
| `kopiowanie-osadzenia` | ktoś skopiował kod iframe z generatora |
| `filtr-strefy` | zawężenie strefami |
| `filtr-rodzaje` | zawężenie rodzajem budynku |
| `filtr-warstwy` | przełączenie warstwy |

Zdarzenia zawężania i wyszukiwania są **zbiorcze**: ktoś odklikujący siedem
rodzajów budynków wykonuje jedną czynność, a nie siedem, i tak też się liczy.
Wpisanie „Osterwy" znak po znaku daje jedno zdarzenie, nie siedem — inaczej
statystyki mówiłyby więcej o zwinności palca niż o zachowaniu.

**Wysyłana jest wyłącznie nazwa zdarzenia.** Szukana fraza nigdy nie opuszcza
przeglądarki — to, czego ktoś szuka, jest informacją o tym, gdzie mieszka.

Domyślna ścieżka GoatCountera to `pathname + search`, więc hash ze stanem widoku
(`#A/17/49.9350/19.9607`) nie rozbija statystyk na tysiące osobnych „stron".
Wyszukanie działki czy adresu **nie tworzy** osobnej strony w statystykach —
zmienia tylko hash, a liczy się jako zdarzenie.

Parametry w adresie już by ją rozbijały (`?embed=1&theme=dark` to inny `search`
niż `?embed=1`), więc osadzenia sprowadzamy do jednej ścieżki `/osadzona-mapa`
przez `window.goatcounter.path`. Z której strony przyszło osadzenie, widać i tak
po odsyłaczu.

### Osadzanie mapy na innych stronach

Mapę można wstawić w cudzą stronę `<iframe>`-em, a generator kodu stoi pod
[`docs/osadz.html`](docs/osadz.html) (na stronie: „umieść mapę u siebie").
Generator trzyma podgląd w ramce z tej samej domeny i czyta jego hash, więc
„przesuń mapę tam, gdzie chcesz" działa naprawdę, zamiast kazać komuś
przepisywać współrzędne.

Parametry adresu, które obsługuje strona:

| parametr | wartości | działanie |
|---|---|---|
| `?theme=` | `auto` (domyślnie), `light`, `dark` | motyw; podany jawnie wygrywa z wyborem zapamiętanym w `localStorage`, bo osadzenie ma iść za motywem strony gospodarza, a nie za tym, co ktoś kiedyś wybrał u nas |
| `?embed=1` | — | widok kompaktowy: bez panelu bocznego, z paskiem wyboru wariantu i linkiem do pełnej wersji |
| `?wariant=` | nazwa wariantu (`A`…`F`, `W9`, `W12`, `W14`) | wariant startowy bez przypinania wycinka mapy (mapa sama dopasowuje widok do korytarza) |
| `?stes=` | `2025.11.03` | przypina wydanie STEŚ; bez tego osadzenie idzie za najnowszym, także takim, które ukaże się po wklejeniu kodu. Jak `?wariant=` działa tylko bez hasha ze stanem — hash bez wydania znaczy „najnowsze”, więc generator przy zapamiętanym wycinku dopisuje wydanie także tam |
| `#2025.11.03/A/…` | wydanie/wariant/… | starsze wydanie w linku; najnowszego strona nie dopisuje |
| `#A/14/49.95/19.93` | wariant/zoom/szerokość/długość | konkretny wycinek; ten sam zapis pojawia się w pasku adresu przy przesuwaniu mapy |
| `#…/Osterwy\|41P\|Kraków` | ulica\|numer\|miejscowość | link otwierający się na adresie |
| `#…/d:120609_2.0004.206/1` | `d:` + TERYT | link otwierający się na działce |

Działka w linku to nowość — wcześniej dawał się udostępnić tylko adres, więc
ktoś, kto znalazł swoją działkę, nie miał czego wysłać sąsiadowi. Przedrostek
`d:` rozróżnia oba przypadki, bo sam identyfikator TERYT wygląda jak numer.

## Dane wejściowe

Katalogi `warianty/`, `wojewodztwa-adresy/`, `budynki/` i `osuwiska/` nie są trzymane
w repozytorium — po rozpakowaniu zajmują ok. 840 MB. Leżą jako assety release'a
na GitHubie i pobiera je `pobierz_dane.py`:

| katalog | zawartość | archiwum |
|---|---|---|
| `warianty/stes-2026.12.11/` | warianty W9, W12, W14 (oś z SHP GDDKiA, tunele z profili, estakady z arkuszy) z działkami EGiB | `warianty-stes-2026.12.11.tar.gz` (20 MB) |
| `warianty/stes-2025.11.03/` | warianty A–F z materiałów STEŚ | `warianty-stes-2025.11.03.tar.gz` (37 MB) |
| `wojewodztwa-adresy/` | punkty adresowe PRG dla małopolski | `wojewodztwa-adresy.tar.gz` (44 MB) |
| `budynki/` | obrysy budynków EGiB przy korytarzu | `budynki.tar.gz` (1,8 MB) |
| `osuwiska/` | osuwiska i tereny zagrożone ruchami masowymi z SOPO | `osuwiska.tar.gz` (0,9 MB) |

Przydatne opcje:

```bash
python3 pobierz_dane.py --force   # pobierz i rozpakuj od nowa
python3 pobierz_dane.py --keep    # zostaw archiwa w dane-archiwa/
```

Skrypt korzysta tylko z biblioteki standardowej, więc można go uruchomić
przed instalacją zależności. Sprawdza sumy sha256, a przy niezgodności
przerywa i kasuje pobrany plik.

### Obrysy budynków (EGiB)

Punkt adresowy PRG to współrzędna, a nie obrys budynku — dom może stać kilka
metrów od punktu. Obrysy z **Ewidencji Gruntów i Budynków** pozwalają liczyć
trafienia po rzeczywistym kształcie budynku.

Pobiera je [pobierz_budynki.py](pobierz_budynki.py) ze zbiorczej usługi WFS
prowadzonej przez GUGiK:

<https://mapy.geoportal.gov.pl/wss/service/PZGIK/EGIB/WFS/UslugaZbiorcza>

Usługa agreguje dane z 385 powiatowych usług WFS — EGiB prowadzą starostwa —
i odświeżana jest w cyklu codziennym. Dane EGiB co do zasady są płatne, ale
geometria działek i budynków wraz z podstawowymi atrybutami jest **bezpłatna
i do dowolnego wykorzystania**; tylko z tego korzystamy (obrys, `RODZAJ`, liczba
kondygnacji). Specyfikację usługi określa rozporządzenie Ministra Rozwoju, Pracy
i Technologii z 27 lipca 2021 r. w sprawie ewidencji gruntów i budynków.

```bash
.venv/bin/python pobierz_budynki.py
```

Zwykle nie trzeba tego uruchamiać — `pobierz_dane.py` ściąga gotową migawkę
z release'a. `pobierz_budynki.py` przydaje się, gdy chcesz świeże dane
(EGiB zmienia się codziennie) albo inny zasięg po zmianie wariantów.

Zakres pobierania to wspólny korytarz wszystkich wariantów **wszystkich
policzonych wydań STEŚ**, razem z łącznicami węzłów, poszerzony o 200 m —
dokładnie tyle, ile potrzeba do wypełnienia całej tabeli wyników każdego
wydania. Jeden plik budynków na wszystkie wydania, żeby różnice między nimi
wynikały ze zmiany trasy, a nie ze zmiany ewidencji.

Plik ma obok warstwy `budynki` warstwę `zasieg`, czyli obszar, który
pobranie objęło. Po zmianie trasy `pobierz_budynki.py --uzupelnij` pobiera
tylko to, co z nowego korytarza wychodzi poza zasięg, i dopisuje budynki.
Reszta zostaje z poprzedniego pobrania, więc liczby innych wydań się nie
ruszają. Tak samo działa `pobierz_dzialki.py --uzupelnij` z zasięgiem
w `warianty/stes-<data>/dzialki-zasieg.gpkg`. Przejście wydania 2026.12.11
na oś z SHP (19.12.2026) dołożyło w ten sposób 9 budynków i 20 działek ze
skrawków o łącznej powierzchni 5,4 i 6,7 ha.

Łącznice doszły do zasięgu w grudniu 2026. Migawka z września brała sam
korytarz, a odległości liczą się także od łącznic, więc w pasie 200 m od
ślimaków, a poza korytarzem, budynków brakowało — w wariancie A leży tam
241 adresów PRG i tylko 13 pobranych budynków, w D 236 adresów i 29
budynków. Liczby budynków w strefach przy węzłach z wydania
`v2026.09-stes-2025.11.03` są przez to zaniżone.
Filtr WFS ma być krótki i prosty, więc odpytujemy prostokątami, a do
właściwego kształtu przycinamy już lokalnie. Prostokąt opisany na obszarze
skrypt dzieli na **kafle**, aż każdy ma mniej niż 1000 obiektów i mieści się
w jednym żądaniu. Kafle, które nie dotykają korytarza, pomija. Wynik to
`budynki/budynki.gpkg`: 11 617 budynków, 3,8 MB, stan z 16.12.2026.

**Kondygnacje są częściowo z września 2026.** W grudniu usługa przestała
podawać liczbę kondygnacji w powiecie myślenickim: pola przychodzą puste,
a we wrześniu miało je 4 117 budynków. Powiat krakowski i Kraków nie podawały
jej nigdy. `pobierz_budynki.py` bierze więc liczbę kondygnacji z pobrania
wrześniowego (`_pobrane/budynki-2026.09/budynki.gpkg`), ale tylko dla
budynku o tym samym `ID_BUDYNKU` i obrysie pokrywającym się w co najmniej
90%. Tak uzupełnionych jest 4 053 budynków; 5 odpadło przez inny obrys.
Budynki, które doszły w grudniu, liczby kondygnacji nie mają. Bez pliku
wrześniowego skrypt zostawia dane takie, jakie podała usługa.

Prostokąt jest też zabezpieczony. W grudniu 2026 jedna linia w łącznicach
wariantu D, zapisana we współrzędnych innego układu, rozciągnęła go na pół
Polski. Serwer zgłosił 7,5 mln budynków i po 1,1 mln zerwał połączenie.
`geometria.lacznice` odrzuca teraz kreski dalsze niż 5 km od osi trasy, a
skrypt przerywa pracę, gdy prostokąt jest ponad 20 razy większy od korytarza.
Ta linia zawyżała też „łącznice [ha]” wariantu D: było 23,7 ha zamiast
22,2 ha.

Dwie rzeczy, o które przy tej usłudze łatwo się potknąć:

- **Kolejność osi.** Przy `srsName="urn:ogc:def:crs:EPSG::2180"` współrzędne idą
  jako `northing easting`, odwrotnie niż podaje GeoPandas. Zamiana miejscami nie
  kończy się błędem ani pustką — serwer zwraca komplet budynków, tylko z innego
  miejsca w Polsce. Skrypt po pobraniu sprawdza, czy geometria wpada w korytarz.
- **Limit 1000 obiektów na żądanie** jest twardy: przy `count=5000` serwer i tak
  zwraca 1000. Kolejne strony daje `startindex`, ale **stronicowanie gubi
  obiekty**. Usługa zbiorcza składa odpowiedź z serwisów powiatowych i nie
  trzyma stałej kolejności między żądaniami, więc strony częściowo się
  powtarzają, a części obiektów nie ma na żadnej. W grudniu 2026 na 60 216
  pobranych obiektów 2 577 było powtórzeniami, a w samych Myślenicach brakowało
  366 budynków, które są w ewidencji. Migawka z września była pobrana
  stronami i ma ten sam ubytek. Stąd kafle: każdy idzie jednym żądaniem,
  a liczbę zwróconych obiektów skrypt porównuje z zapowiedzianą
  (`resulttype=hits`).
- **Usługa potrafi zrywać połączenia seriami.** Skrypt ponawia żądanie do
  6 razy, z coraz dłuższą przerwą. Pobrane kafle zostają w `budynki/strony/`,
  więc przerwane pobieranie wznawia się bez `--od-nowa`.

Jedna gmina (TERYT `120907`) zwraca każdy budynek ok. 120 razy: 13 673 wiersze
na 114 rzeczywistych budynków. To usterka jej powiatowej usługi, którą usługa
zbiorcza przepuszcza dalej. Skrypt odsiewa powtórzenia po geometrii, bo
`ID_BUDYNKU` i `gml_id` bywają dosłownie `None` i na klucz się nie nadają.
Żaden budynek tej gminy nie leży w korytarzu, więc wyników to nie dotyka.

### Osuwiska (SOPO)

Osuwiska i tereny zagrożone ruchami masowymi pochodzą z **Systemu Osłony
Przeciwosuwiskowej (SOPO)** Państwowego Instytutu Geologicznego – PIB,
z usługi INSPIRE „Zagrożenia geologiczne” (licencja
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)):

<https://inspire.pgi.gov.pl/ows/services/org.2.2cdb57ed-6490-4a04-af42-a030bb52cc2c_wfs>

Pobiera je [pobierz_osuwiska.py](pobierz_osuwiska.py) dla korytarzy
wszystkich wariantów obu wydań poszerzonych o 500 m (tyle mapa pokazuje wokół
drogi). Warstwa `nz-core:ObservedEvent` to osuwiska. `nz-core:HazardArea`
powtarza je z tą samą geometrią (numery `o…`) i dokłada tereny zagrożone
ruchami masowymi (numery `t…`). Serwer oddaje najwyżej 1000 obiektów na
zapytanie, więc skrypt dzieli prostokąt na cztery, dopóki tyle przychodzi.
Wynik to `osuwiska/osuwiska.gpkg`: 996 osuwisk (1 747 ha) i 51 terenów
zagrożonych (595 ha), stan z 20.12.2026.

GDDKiA liczy długość trasy w osuwiskach (kryterium FT-12 analizy
wielokryterialnej z grudnia 2026) z tych samych osuwisk: oś z pliku SHP daje
3,34 / 3,37 / 2,71 km dla W9 / W12 / W14 wobec 3,34 / 3,37 / 2,72 km
w tabeli. Usługa nie podaje stopnia aktywności osuwisk, więc raport go nie ma.

Tereny zagrożone z SOPO pokrywają się z warstwą `ruchy_masowe` z rysunków
STEŚ 2025 pod trasami z 2026 i w wariantach B, C, D co do 0,1 ha, więc STEŚ
najpewniej wziął je z SOPO. W A, E i F różnice to 1,2–1,7 ha w obie strony
(A 5,3 → 4,1, E 2,9 → 4,5, F 7,4 → 5,7 ha); rysunki nie mówią, z której
wersji SOPO pochodzą.
Osuwiska z rysunków STEŚ to inny zbiór: miał podział na aktywność, ale sięgał
tylko do szerokości 49,958°. Zmiana źródła podniosła hektary osuwisk
w wydaniu 2025.11.03 (A 12,5 → 18,5, B 7,6 → 11,5, C 10,4 → 13,3, D 11,3 →
16,6, E 15,5 → 22,9, F 18,9 → 22,7 ha) i w 2026.12.11 (W9 i W12 15,0 → 20,2,
W14 9,8 → 16,1 ha).

```bash
.venv/bin/python pobierz_osuwiska.py
./uruchom.sh --stes 2025.11.03 --tylko-miary
./uruchom.sh --stes 2026.12.11 --tylko-miary
```

### Rozpoznawanie pliku adresowego

Skrypt nie polega na nazwie pliku, tylko szuka pod `wojewodztwa-adresy/`
czegokolwiek pasującego do `*PunktyAdresowe*.shp` i wybiera plik, który **ma
wymagane kolumny**. Powód: GUGiK od 1 lipca 2026 publikuje dane adresowe tylko
w nowej strukturze i usunął przy tym prefiks `NOWE_`. Plik nazywa się teraz
`PRG_PunktyAdresowe_*` — ale dokładnie taką nazwę nosiła wcześniej **stara**
struktura, o zupełnie innych polach:

| struktura | pola |
|---|---|
| stara (wycofana) | `TERYT, PNA, SIMC_id, SIMC_nazwa, ULIC_id, ULIC_nazwa, Numer` |
| nowa (używana) | `ID_IIP, NUMER_PORZ, KOD_POCZT, DATA_NAD, NAZWA_ULC, NAZWA_GMI, NAZWA_MSC, ...` |

Sama nazwa nie mówi więc nic. Jeśli żaden znaleziony plik nie ma wymaganych
kolumn, skrypt przerywa i mówi wprost, że to prawdopodobnie stara struktura.

Gdy pasujących plików jest **kilka** — co zdarza się po odświeżeniu danych, bo
stary komplet zostaje obok nowego — decyduje wiek danych, a nie kolejność
alfabetyczna. Bez tego wygrywałby `NOWE_PRG_PunktyAdresowe_12.shp` (litera `N`
przed `P`), czyli plik **starszy** od `PRG_PunktyAdresowe_12.shp`, i raport po
cichu liczyłby na nieaktualnych adresach. Skrypt wypisuje wtedy, które pliki
znalazł i który wybrał.

`./uruchom.sh --mode dane` pokazuje, który plik został wybrany, ile ma rekordów
i do kiedy sięgają dane (najnowsza sensowna data nadania adresu).

### Odświeżanie danych adresowych

Robi to [pobierz_prg.py](pobierz_prg.py):

```bash
.venv/bin/python pobierz_prg.py          # małopolskie
.venv/bin/python pobierz_prg.py --kod 14 # inne województwo
```

Nie da się tego zrobić prościej, bo GUGiK nie publikuje już paczek
wojewódzkich w SHP pod stałym adresem. Nazwy plików wewnątrz paczki zbiorczej
zawierają znacznik czasu generowania (`12_malopolskie_11.09.2026_11.35.23.gml`),
więc nie można ich adresować bezpośrednio — trzeba pobrać całą paczkę
ogólnopolską i wyciąć z niej województwo:

<https://opendata.geoportal.gov.pl/prg/adresy/PRG-punkty_adresowe.zip>

To ok. 755 MB. Serwer nie obsługuje
żądań zakresowych, więc skrótu tu nie ma.

Paczka jest w **GML**, a nie SHP, i różni się układem: w SHP nazwa miejscowości
i ulicy stoi wprost przy punkcie adresowym, a w GML jest podlinkowana przez
`xlink:href` do osobnych obiektów `AD_Miejscowosc` i `AD_UlicaPlac`. Skrypt
czyta więc plik dwa razy — najpierw buduje słowniki, potem rozwiązuje odnośniki
przy punktach — i zapisuje wynik jako SHP o strukturze zgodnej z dotychczasową,
żeby reszta kodu nie wymagała zmian.

**Kolejność osi zależy od zapisu układu.** Do września 2026 punkty miały
`srsName="EPSG:2180"` i współrzędne szły „wschód północ”. Paczka
z 15.12.2026 ma `srsName="urn:ogc:def:crs:EPSG::2180"`, a w zapisie `urn`
obowiązuje kolejność z definicji układu, czyli „północ wschód”. Zamiana nie
kończy się błędem: punkty lądują w innym miejscu Polski i żaden adres nie
trafia w korytarz. Skrypt czyta więc kolejność z `srsName`, a przed
nadpisaniem pliku sprawdza, czy środek zasięgu nowych punktów nie odjechał od
poprzedniego o więcej niż 20 km.

Jednej rzeczy w GML nie ma w ogóle: **nazwy gminy**, jest tylko kod TERYT.
Nazwy brane są z poprzedniej wersji pliku (kody w GML mają 7 cyfr, w SHP 6 —
ostatnia to rodzaj gminy), więc pierwsze uruchomienie wymaga, żeby stary plik
jeszcze leżał w `wojewodztwa-adresy/`.

### Źródło danych

Punkty adresowe pochodzą z **Państwowego Rejestru Granic (PRG)**, prowadzonego
przez Główny Urząd Geodezji i Kartografii (GUGiK):

<https://www.geoportal.gov.pl/pl/dane/panstwowy-rejestr-granic-prg/>

Zgodnie z informacją na Geoportalu dane PRG są udostępniane bezpłatnie
i do dowolnego wykorzystania. Wykorzystany zestaw to punkty adresowe
dla województwa małopolskiego (kod 12) — 866 938 rekordów, EPSG:2180.

Obrysy budynków pochodzą z **Ewidencji Gruntów i Budynków (EGiB)**, pobierane
zbiorczą usługą WFS GUGiK — szczegóły, warunki wykorzystania i podstawa prawna
w sekcji [Obrysy budynków (EGiB)](#obrysy-budynków-egib) wyżej:

<https://mapy.geoportal.gov.pl/wss/service/PZGIK/EGIB/WFS/UslugaZbiorcza>

Osuwiska i tereny zagrożone ruchami masowymi pochodzą z **SOPO, PIG-PIB**
(CC BY 4.0), szczegóły w sekcji [Osuwiska (SOPO)](#osuwiska-sopo).

Przebiegi wariantów pochodzą z **materiałów konsultacyjnych STEŚ** (studium
techniczno-ekonomiczno-środowiskowe), wystawionych jako mapy przeglądowe —
po jednym serwisie na wariant:

| wariant | adres |
|---|---|
| A (W21/W18/W36) | <https://wariant-wa.s7-krakow-myslenice-stes.pl/> |
| B (W26/W21/W36) | <https://wariant-wb.s7-krakow-myslenice-stes.pl/> |
| C (W35/W16/W10) | <https://wariant-wc.s7-krakow-myslenice-stes.pl/> |
| D | <https://wariant-wd.s7-krakow-myslenice-stes.pl/> |
| E | <https://wariant-we.s7-krakow-myslenice-stes.pl/> |
| F | <https://wariant-wf.s7-krakow-myslenice-stes.pl/> |

Wydanie z **3 listopada 2025**, potwierdzone nagłówkiem `Last-Modified` serwisu.
Strony to eksporty qgis2web, w których każda warstwa jest plikiem JS z GeoJSON-em;
pobiera je [pobierz_warianty.py](pobierz_warianty.py). Stamtąd pochodzą nie tylko
osie i skarpy, ale też działki ewidencyjne, tereny zalewowe i obszary
chronione. Pełny inwentarz: [warstwy.md](warstwy.md).

**OpenStreetMap** służy do dwóch rzeczy: jest podkładem mapowym strony
([licencja ODbL](https://www.openstreetmap.org/copyright)) i niezależnym zbiorem odniesienia przy kontroli kompletności adresów, którą
odpytujemy przez [Overpass API](https://overpass-api.de/).

Mapa korzysta z biblioteki [Leaflet](https://leafletjs.com/) (BSD-2-Clause),
wczytywanej z CDN — nie jest kopiowana do repozytorium.

### Wgranie nowej wersji danych

1. Spakuj katalogi — każde wydanie STEŚ osobno, z katalogiem wydania
   w środku archiwum:
   ```bash
   mkdir -p dane-archiwa
   tar -czf dane-archiwa/warianty-stes-2025.11.03.tar.gz warianty/stes-2025.11.03
   tar -czf dane-archiwa/wojewodztwa-adresy.tar.gz wojewodztwa-adresy
   tar -czf dane-archiwa/budynki.tar.gz budynki
   ```
2. Utwórz release z tagiem nazwanym rocznikami danych
   (`v2026.09-stes-2025.11.03`: PRG z września 2026, najnowsze wydanie STEŚ
   z 3 listopada 2025) i dołącz archiwa oraz raporty jako assety.
3. Podbij `DATA_TAG` w [dane.py](dane.py), wpisz archiwa do `ARCHIVES`
   (wydanie STEŚ jako `"warianty-stes-<data>.tar.gz": ("warianty/stes-<data>", …)`)
   i zaktualizuj sumy kontrolne:
   ```bash
   python3 pobierz_dane.py --sumy
   ```

Repozytorium musi być publiczne — dla prywatnego pobieranie assetów
wymagałoby tokena.

Tagi wersjonowane są **rocznikiem danych** (`rok.miesiąc`), a nie numerem
kolejnym — wiek danych adresowych jest ich najważniejszą właściwością, bo PRG
aktualizowany jest na bieżąco w dni robocze. Jeden release zawiera komplet
z danego rocznika: archiwa wejściowe i wyliczone z nich raporty, żeby nie dało
się pomylić, które wyniki pochodzą z których danych.

## Licencja

Kod: **[AGPLv3](LICENSE)** (GNU Affero General Public License v3).

Wybór padł na AGPL, a nie zwykłą GPL, z konkretnego powodu. Copyleft w GPL
uruchamia się przy *dystrybucji*, a ktoś, kto weźmie ten kod, po cichu zmieni
metodę — zawęzi ślad drogi, wytnie strefę nad tunelem — i postawi to pod swoim
adresem, niczego nie dystrybuuje. Świadczy usługę i pod GPL nie jest nikomu
winien ani linijki źródła. AGPL zamyka to w §13: kto udostępnia zmodyfikowaną
wersję przez sieć, musi udostępnić jej źródła użytkownikom tej strony.

Przy projekcie, którego cała wiarygodność stoi na odtwarzalności metody, to nie
jest niuans prawniczy. Inne inicjatywy walczące o swój odcinek drogi nadal mogą
wszystko wziąć i przerobić — pod warunkiem, że ich wersja też będzie jawna.

**Licencja obejmuje kod, nie dane.** Dane wejściowe mają własne warunki:

| co | źródło | warunki |
|---|---|---|
| punkty adresowe | PRG (GUGiK) | bezpłatnie, do dowolnego wykorzystania |
| obrysy budynków | EGiB (GUGiK) | geometria z podstawowymi atrybutami bezpłatnie, do dowolnego wykorzystania |
| działki ewidencyjne (wydanie 2026.12.11) | EGiB (GUGiK) | jak wyżej |
| warianty przebiegu | materiały konsultacji społecznych | — |

Wyliczone raporty (`podsumowanie.csv`, `rozbiorka.md`, `dzialki.md`) powstały z danych
publicznych i można je cytować; przy powoływaniu się warto podać źródło
i rocznik danych, bo PRG aktualizowany jest na bieżąco.

## Pliki

- [raport.py](raport.py) — punkt wejścia, obsługa argumentów
- [wersje.py](wersje.py) — wydania STEŚ: katalogi, lista wariantów, wydanie domyślne
- [uruchom.sh](uruchom.sh) — uruchamia raport z limitem pamięci
- [functions.py](functions.py) — zliczanie stref, kontrola krzyżowa, tryb debug
- [geometria.py](geometria.py) — budowanie śladu drogi z warstw GML
- [consts.py](consts.py) — wzorce nazw warstw, progi stref, parametry domknięcia
- [warstwy.md](warstwy.md) — inwentarz warstw w plikach GML i kalibracja
- [dane.py](dane.py) — konfiguracja paczek z danymi (tag release'a, sumy kontrolne)
- [pobierz_dane.py](pobierz_dane.py) — pobieranie danych wejściowych
- [pobierz_budynki.py](pobierz_budynki.py) — pobieranie obrysów budynków z EGiB
- [pobierz_dzialki.py](pobierz_dzialki.py) — działki z EGiB dla wydania bez działek w materiałach (2026.12.11)
- [pobierz_osuwiska.py](pobierz_osuwiska.py) — osuwiska i tereny zagrożone ruchami masowymi z SOPO (PIG-PIB)
- [pobierz_prg.py](pobierz_prg.py) — odświeżanie punktów adresowych PRG
- [odczytaj_arkusze.py](odczytaj_arkusze.py) — warianty wydania 2026.12.11 z arkuszy PDF GDDKiA 1:10 000
- [eksport_web.py](eksport_web.py) — dane dla mapy online
- [testy.py](testy.py) — testy strony, danych i ich zgodności z raportem
- [docs/](docs/) — strona na GitHub Pages: mapa (`index.html`), metoda
  (`metoda.html`) i generator osadzeń (`osadz.html`)
