"""Odczyt wariantow z arkuszy GDDKiA 1:10 000 (wydanie STES 2026.12.11).

Warianty W9, W12 i W14 z 11.12.2026 GDDKiA opublikowala bez mapy z warstwami
(jak przy wydaniu 2025.11.03), tylko jako arkusze PDF z Civil 3D:
"Warianty wyjsciowe na mapie uwarunkowan spolecznych", skala 1:10 000, jeden
obraz rastrowy 150 dpi na arkusz (1 piksel = 1,693 m), bez georeferencji.
Zrodlo: https://s7-krakow-myslenice-stes.gddkia.gov.pl/o-inwestycji/wariant-9/
(i -12, -14), pliki 2403-STES-VP-DRO-WAP-spoleczna_-W*.pdf.

Na arkuszu:
  - odcinki naziemne to polprzezroczysty fioletowoniebieski pas 80 m
    (40 m od osi w kazda strone), estakady — wezszy pas w tym samym kolorze,
  - tunele to ciemniejsza niebieska os przerywana,
  - granice gmin sa narysowane ta sama trescia co w PRG.

Skrypt:
  1. naklada arkusz na uklad PL-1992 (EPSG:2180): obrot, skala i przesuniecie
     dobrane tak, zeby granice gmin z PRG (kontekst.gpkg) pokryly sie
     z granicami narysowanymi na arkuszu — najpierw zgrubnie (FFT po katach),
     potem dokladnie (Nelder-Mead na odleglosci od narysowanych granic),
  2. odczytuje pas (korytarz) i os tuneli z kolorow,
  3. sklada os calej trasy (odcinki naziemne: linia srodkowa pasa; tunele:
     kreski polaczone w lancuch) i zapisuje GPKG wariantu.

Dokladnosc nalozenia wypisujemy i zapisujemy do odczyt-arkuszy.json: jaki
odsetek punktow granic gmin z PRG wypada na narysowanej granicy (lub do 2 px od
niej) i o ile przesuniecie poprawialoby zgodnosc z niezaleznym rysunkiem
projektowanej S52. Dlugosc odczytanej osi porownujemy z kilometrazem
z profili podluznych GDDKiA.

Bez dodatkowych bibliotek: tylko numpy, shapely, geopandas i pdftoppm
z popplera (obraz wczytujemy jako PPM).

Uzycie:
  python odczytaj_arkusze.py                 # W9, W12, W14 z _pobrane/
  python odczytaj_arkusze.py --wariant W12
"""

import argparse
import json
import os
import subprocess
import sys
import time

import geopandas as gpd
import numpy as np
import shapely
from shapely import affinity

import consts
import wersje

WYDANIE = "2026.12.11"
KATALOG_ARKUSZY = os.path.join("_pobrane", "gddkia-2026.12.15")
WZOR_ARKUSZA = "2403-STES-VP-DRO-WAP-spoleczna_-{}.pdf"
WARIANTY = ["W9", "W12", "W14"]
# Kilometraz konca trasy z profili podluznych GDDKiA (Profil-W*_2.pdf).
# Slupki co 100 m rozkladamy wzdluz odczytanej osi proporcjonalnie, zeby
# etykiety zgadzaly sie z kilometrazem projektu, a nie z dlugoscia odczytu.
KONIEC_KILOMETRAZU = {"W9": 23914.23, "W12": 22996.59, "W14": 23127.83}
# Kontekst (granice gmin z PRG) bierzemy z poprzedniego wydania — granice
# administracyjne sa wspolne dla wszystkich wydan.
KONTEKST = os.path.join("warianty", "stes-2025.11.03", "kontekst.gpkg")

DPI = 150
SKALA = 10000
M_NA_PIKSEL = 0.0254 / DPI * SKALA      # 1,6933 m
# Od tej kolumny zaczyna sie panel z legenda, tabliczka i mapka poglodowa
# gmin — tej mapki nie wolno dopasowywac do PRG.
KONIEC_MAPY = 13150


# --- obraz -----------------------------------------------------------------

def wczytaj_obraz(pdf):
  """Jedyna strona PDF jako tablica RGB (wys, szer, 3) uint8."""
  dane = subprocess.run(["pdftoppm", "-r", str(DPI), "-f", "1", "-l", "1", pdf],
                        check=True, capture_output=True).stdout
  czesci = dane.split(b"\n", 3)          # P6 \n szer wys \n 255 \n dane
  if czesci[0] != b"P6":
    raise SystemExit("pdftoppm nie zwrocil PPM dla {}".format(pdf))
  szer, wys = map(int, czesci[1].split())
  return np.frombuffer(czesci[3], np.uint8)[: szer * wys * 3].reshape(wys, szer, 3)


def rozszerz(maska, r):
  """Dylatacja kwadratem (2r+1) — separowalny max, bez scipy."""
  wynik = maska.copy()
  for os_ in (0, 1):
    tmp = wynik.copy()
    for d in range(1, r + 1):
      if os_ == 0:
        tmp[d:] |= wynik[:-d]
        tmp[:-d] |= wynik[d:]
      else:
        tmp[:, d:] |= wynik[:, :-d]
        tmp[:, :-d] |= wynik[:, d:]
    wynik = tmp
  return wynik


def pomniejsz_max(maska, k):
  """Pomniejszenie k-krotne z zachowaniem cienkich linii (max z okna)."""
  w, s = maska.shape[0] // k, maska.shape[1] // k
  return maska[: w * k, : s * k].reshape(w, k, s, k).max(axis=(1, 3))


def odleglosc_szachowa(maska, limit):
  """Odleglosc szachowa do maski obcieta na limicie (kolejne dylatacje)."""
  odl = np.full(maska.shape, limit, np.uint8)
  biezaca = maska.copy()
  odl[biezaca] = 0
  for d in range(1, limit):
    nowa = rozszerz(biezaca, 1)
    odl[nowa & ~biezaca] = d
    biezaca = nowa
  return odl


def kanaly(a):
  return (a[..., i].astype(np.int16) for i in range(3))


def maska_granic_gmin(a):
  """Granice gmin: przygaszona czerwien (~165, 92, 98). Obrzeza czerwonej
  drogi krajowej maja podobny odcien, wiec piksele tuz przy niej odrzucamy."""
  R, G, B = kanaly(a)
  gmina = ((R >= 135) & (R <= 200) & (G >= 65) & (G <= 125) & (B >= 70) &
           (B <= 130) & (R - G >= 45) & (np.abs(G - B) <= 25))
  gmina &= ~rozszerz((R >= 190) & (G <= 70) & (B <= 70), 6)
  gmina[:, KONIEC_MAPY:] = False
  return gmina


def maski_trasy(a):
  """Pas (polprzezroczyste wypelnienie) i ciemne linie (tunele, kolo wezla,
  obwodki). Fiolet: niebieski z R ~ G — woda jest blekitna (G > R) i odpada."""
  R, G, B = kanaly(a)
  fiolet = (B - R >= 60) & (B - G >= 55) & (np.abs(R - G) <= 30)
  pas = fiolet & (R >= 70) & (G >= 70)
  linia = fiolet & (R < 75) & (G < 75) & (B >= 120)
  pas[:, KONIEC_MAPY:] = False
  linia[:, KONIEC_MAPY:] = False
  bialy = (R > 225) & (G > 225) & (B > 225)
  return pas, linia, bialy


# --- wektoryzacja w pikselach -----------------------------------------------

def wieloboki_z_maski(maska):
  """Odcinki wierszy -> prostokaty -> suma (wektoryzacja bez GDAL)."""
  prostokaty = []
  for y in np.flatnonzero(maska.any(axis=1)):
    d = np.diff(np.concatenate([[0], maska[y].view(np.int8), [0]]))
    for x0, x1 in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
      prostokaty.append(shapely.box(x0, y, x1, y + 1))
  return shapely.union_all(prostokaty) if prostokaty else shapely.Polygon()


def udzial(maska, wielobok):
  x0, y0, x1, y1 = [int(v) for v in wielobok.bounds]
  yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
  w = shapely.contains_xy(wielobok, xx.ravel() + 0.5,
                          yy.ravel() + 0.5).reshape(xx.shape)
  return float(maska[y0:y1 + 1, x0:x1 + 1][w].mean()) if w.any() else 0.0


def odczytaj_pas(pas, bialy):
  """Wieloboki korytarza: domkniecie skleja przerwy po obiektach narysowanych
  na pasie (budynki, linie wezla, tabliczki), otwarcie usuwa cienkie linie,
  dziury sie wypelnia. Tabliczki "S7" lezace na osi tunelu maja bialy napis
  (38-50% bieli), pas jest zamalowany jednolicie (do 1%) — rozmiar ich nie
  odroznia, bo krotki odcinek naziemny na koncu trasy bywa nie wiekszy."""
  p = wieloboki_z_maski(pas)
  p = p.buffer(12, quad_segs=2).buffer(-12, quad_segs=2)
  p = p.buffer(-5, quad_segs=2).buffer(5, quad_segs=2)
  wynik = []
  for g in shapely.get_parts(p):
    g = shapely.Polygon(g.exterior)
    if g.area >= 1500 and udzial(bialy, g) <= 0.15:
      wynik.append(g)
  return wynik


def odczytaj_kreski(linia, pasy):
  """Skladowe ciemnej linii poza pasem — kreski osi tunelu (i resztki kola
  wezla, ktore przy skladaniu osi zostaja niewykorzystane).

  Najpierw otwarcie kwadratem 5 px: kreski tunelu maja 7-8 px grubosci,
  a ramki tabliczek z nazwa wariantu tego samego koloru 2-3 px. Na arkuszu
  W12 tabliczka "W12" lezy wprost na osi tunelu przy ul. Petrazyckiego
  i bez tego jej obrys wchodzil do lancucha kresek: os robila tam schodek
  do 22 m w bok na ok. 200 m."""
  linia = rozszerz(~rozszerz(~linia, 2), 2)
  poza = wieloboki_z_maski(linia)
  if pasy:
    poza = poza.difference(shapely.union_all(pasy).buffer(6))
  return [g for g in shapely.get_parts(poza) if g.area >= 30]


def lancuchy(kreski, przerwa=160, min_dl=400):
  """Kreski -> linie. Sasiedztwo po odstepie miedzy kreskami (przerwa linii
  przerywanej ~100 px), kolejnosc zachlannie po srodkach od konca lancucha."""
  if not kreski:
    return []
  sr = np.array([[g.centroid.x, g.centroid.y] for g in kreski])
  n = len(sr)
  d = np.hypot(sr[:, None, 0] - sr[None, :, 0], sr[:, None, 1] - sr[None, :, 1])
  drzewo = shapely.STRtree(kreski)
  sasiedzi = [set(int(j) for j in drzewo.query(g, predicate="dwithin",
                                                distance=przerwa) if j != i)
              for i, g in enumerate(kreski)]
  widziane, linie = set(), []
  for i in range(n):
    if i in widziane:
      continue
    grupa, stos = [], [i]
    while stos:
      j = stos.pop()
      if j in widziane:
        continue
      widziane.add(j)
      grupa.append(j)
      stos.extend(sasiedzi[j] - widziane)
    if len(grupa) < 3:
      continue
    g = np.array(grupa)
    start = g[np.argmax(d[g[0], g])]
    start = g[np.argmax(d[start, g])]
    kolejnosc, pozostale = [start], set(g.tolist()) - {start}
    while pozostale:
      ost = kolejnosc[-1]
      nast = min(pozostale, key=lambda k: d[ost, k])
      if d[ost, nast] > przerwa + 250:
        break
      kolejnosc.append(nast)
      pozostale.discard(nast)
    linia = shapely.LineString(sr[kolejnosc])
    if linia.length >= min_dl:
      linie.append(linia.simplify(2))
  return linie


def os_srodkowa(wielobok, krok=4):
  """Linia srodkowa pasa: krawedzie Woronoja z dala od brzegu, a z nich
  sciezka miedzy dwoma wezlami szkieletu najdalszymi od siebie w linii
  prostej — czyli miedzy koncami pasa.

  Prog odleglosci od brzegu musi byc maly: estakady sa narysowane wezszym
  paskiem i przy 6 px szkielet pasa W14 pod Myslenicami rozpadal sie na dwie
  czesci, a os urywala. Przy malym progu szkielet ma za to odnogi (np.
  w poszerzeniu pasa przy wezle) i najdluzsza sciezka po grafie potrafila
  w nie skrecic zamiast dojsc do konca pasa — stad konce wybierane po
  odleglosci w linii prostej."""
  brzeg = shapely.segmentize(wielobok.exterior, krok)
  krawedzie = shapely.voronoi_polygons(
      shapely.MultiPoint(shapely.get_coordinates(brzeg)), only_edges=True)
  krawedzie = [e for e in shapely.get_parts(krawedzie)
               if wielobok.contains(e) and e.distance(wielobok.exterior) >= 3]
  sas = {}
  for e in krawedzie:
    (x0, y0), (x1, y1) = e.coords[0], e.coords[-1]
    a, b = (round(x0, 1), round(y0, 1)), (round(x1, 1), round(y1, 1))
    sas.setdefault(a, []).append(b)
    sas.setdefault(b, []).append(a)
  if not sas:
    return None

  def skladowa(zrodlo):
    poprz, stos = {zrodlo: None}, [zrodlo]
    while stos:
      u = stos.pop()
      for v in sas[u]:
        if v not in poprz:
          poprz[v] = u
          stos.append(v)
    return poprz

  # Najwieksza spojna czesc szkieletu.
  zostaly, najw = set(sas), None
  while zostaly:
    czesc = skladowa(next(iter(zostaly)))
    zostaly -= set(czesc)
    if najw is None or len(czesc) > len(najw):
      najw = czesc
  wezly = np.array(list(najw))

  def najdalszy(punkt):
    return tuple(wezly[np.argmax(np.hypot(*(wezly - punkt).T))])

  a = najdalszy(najdalszy(wezly[0]))
  b = najdalszy(np.array(a))
  poprz = skladowa(a)
  sciezka = [b]
  while poprz[sciezka[-1]] is not None:
    sciezka.append(poprz[sciezka[-1]])
  return shapely.LineString(sciezka).simplify(1.5)


def tunele_z_przerwami(ulozone):
  """Tunele wzdluz zlozonej osi, razem z przerwami, ktore do nich przylegaja.

  Pas naziemny konczy sie na portalu, a pierwsza kreska osi tunelu zaczyna
  sie dopiero po swojej przerwie (do ok. 100 px, czyli 170 m) — przerwa przy
  tunelu to wiec jeszcze tunel. Bez tego odczytane tunele wychodzily o 0,3 km
  (W9, W12) do 1,5 km (W14) krotsze niz podaje GDDKiA, a teren przy portalu
  nie nalezal ani do korytarza, ani do pasu nad tunelem. Dwa lancuchy kresek
  rozdzielone sama przerwa (bez pasu miedzy nimi) to jeden tunel."""
  wynik, biezacy = [], None
  for i, (rodzaj, linia) in enumerate(ulozone):
    if rodzaj == "tunel":
      wsp = list(linia.coords)
      if biezacy is None:
        # Przerwa przed tunelem: od konca poprzedniego kawalka.
        biezacy = ([ulozone[i - 1][1].coords[-1]] if i else []) + wsp
      else:
        biezacy += wsp
    elif biezacy is not None:
      # Przerwa za tunelem: do poczatku nastepnego kawalka naziemnego.
      wynik.append(shapely.LineString(biezacy + [linia.coords[0]]))
      biezacy = None
  if biezacy is not None:
    wynik.append(shapely.LineString(biezacy))
  return wynik


def zloz_os(kawalki, max_przerwa=450):
  """Kawalki osi (rodzaj, linia) -> jedna linia od strony Krakowa (lewa
  krawedz arkusza). Zwraca (os, ulozone kawalki, przerwy, niewykorzystane)."""
  zostaly = list(kawalki)

  def konce(linia):
    return np.array(linia.coords[0]), np.array(linia.coords[-1])

  i0 = min(range(len(zostaly)),
           key=lambda i: min(c[0] for c in konce(zostaly[i][1])))
  rodzaj, linia = zostaly.pop(i0)
  a, b = konce(linia)
  if b[0] < a[0]:
    linia = shapely.LineString(linia.coords[::-1])
  ulozone, przerwy = [(rodzaj, linia)], []
  while zostaly:
    koniec = np.array(ulozone[-1][1].coords[-1])
    najl = None
    for i, (_r, k) in enumerate(zostaly):
      for odwr, p in zip((False, True), konce(k)):
        odl = float(np.hypot(*(p - koniec)))
        if najl is None or odl < najl[0]:
          najl = (odl, i, odwr)
    odl, i, odwr = najl
    if odl > max_przerwa:
      break
    r, k = zostaly.pop(i)
    if odwr:
      k = shapely.LineString(k.coords[::-1])
    przerwy.append(round(odl, 1))
    ulozone.append((r, k))
  wsp = [xy for _r, k in ulozone for xy in k.coords]
  return shapely.LineString(wsp), ulozone, przerwy, zostaly


# --- nalozenie na uklad 2180 -------------------------------------------------
#
# Piksel (kol, wiersz) <-> swiat (X, Y): obrot o kat, skala s [m/px],
# przesuniecie (c0, r0) w pikselach. Wiersze rosna w dol, wiec macierz ma
# odbicie: [[cos, sin], [sin, -cos]] — jest sama sobie odwrotna.

def na_piksele(xy, p):
  kat, c0, r0, s = p
  t = np.radians(kat)
  c = (np.cos(t) * xy[:, 0] + np.sin(t) * xy[:, 1]) / s - c0
  r = (np.sin(t) * xy[:, 0] - np.cos(t) * xy[:, 1]) / s - r0
  return c, r


def macierz(p):
  """Parametry shapely.affinity.affine_transform: piksel -> swiat."""
  kat, c0, r0, s = p
  t = np.radians(kat)
  return [np.cos(t) * s, np.sin(t) * s, np.sin(t) * s, -np.cos(t) * s,
          (np.cos(t) * c0 + np.sin(t) * r0) * s,
          (np.sin(t) * c0 - np.cos(t) * r0) * s]


def punkty_granic(promien=25000, krok=3):
  """Punkty na granicach gmin PRG w promieniu od Mogilan (srodek trasy)."""
  gminy = gpd.read_file(KONTEKST, layer="gminy").to_crs(consts.CRS_METRYCZNY)
  srodek = gminy[gminy["JPT_NAZWA"].astype(str).str.contains("Mogilany")]
  granice = shapely.union_all(gminy.boundary.values)
  granice = shapely.intersection(
      granice, srodek.geometry.iloc[0].centroid.buffer(promien))
  return shapely.get_coordinates(shapely.segmentize(granice, krok))


def dopasuj_zgrubnie(maska, xy, katy, k=15):
  """Obrot przy znanej skali: dla kazdego kata korelacja (FFT) pomniejszonej
  maski granic z granicami PRG; najlepszy kat i przesuniecie."""
  mz = rozszerz(pomniejsz_max(maska, k), 1).astype(np.float32)
  H, W = mz.shape
  sz = M_NA_PIKSEL * k
  najlepsze = None
  for kat in katy:
    t = np.radians(kat)
    c = (np.cos(t) * xy[:, 0] + np.sin(t) * xy[:, 1]) / sz
    r = (np.sin(t) * xy[:, 0] - np.cos(t) * xy[:, 1]) / sz
    c0, r0 = c.min(), r.min()
    h = np.zeros((int(r.max() - r0) + 1, int(c.max() - c0) + 1), np.float32)
    h[(r - r0).astype(int), (c - c0).astype(int)] = 1
    rozm = (h.shape[0] + H, h.shape[1] + W)
    kor = np.fft.irfft2(np.fft.rfft2(h, s=rozm) * np.conj(np.fft.rfft2(mz, s=rozm)),
                        s=rozm)
    i, j = np.unravel_index(np.argmax(kor), kor.shape)
    if najlepsze is None or kor[i, j] > najlepsze[0]:
      najlepsze = (kor[i, j], kat, (c0 + j) * k, (r0 + i) * k)
  _, kat, c0, r0 = najlepsze
  return np.array([kat, c0, r0, M_NA_PIKSEL])


def nelder_mead(f, x0, kroki, iteracje=600, tol=1e-6):
  pkt = [np.array(x0, float)]
  for i in range(len(x0)):
    x = np.array(x0, float)
    x[i] += kroki[i]
    pkt.append(x)
  wart = [f(x) for x in pkt]
  for _ in range(iteracje):
    kol = np.argsort(wart)
    pkt, wart = [pkt[i] for i in kol], [wart[i] for i in kol]
    if abs(wart[-1] - wart[0]) < tol:
      break
    srodek = np.mean(pkt[:-1], axis=0)
    xr = 2 * srodek - pkt[-1]
    fr = f(xr)
    if fr < wart[0]:
      xe = 3 * srodek - 2 * pkt[-1]
      fe = f(xe)
      pkt[-1], wart[-1] = (xe, fe) if fe < fr else (xr, fr)
    elif fr < wart[-2]:
      pkt[-1], wart[-1] = xr, fr
    else:
      xc = (srodek + pkt[-1]) / 2
      fc = f(xc)
      if fc < wart[-1]:
        pkt[-1], wart[-1] = xc, fc
      else:
        pkt = [pkt[0] + (x - pkt[0]) / 2 for x in pkt]
        wart = [f(x) for x in pkt]
  i = int(np.argmin(wart))
  return pkt[i], wart[i]


def dopasuj_dokladnie(maska, xy, p0, limit=30):
  """Minimalizuje odleglosc punktow PRG od narysowanych granic. Linia na
  arkuszu ma kilka pikseli grubosci — wewnatrz niej koszt jest ujemny i tym
  mniejszy, im blizej srodka, zeby optimum nie bylo plaskie."""
  odl = (odleglosc_szachowa(maska, limit).astype(np.int16) -
         np.where(maska, odleglosc_szachowa(~maska, 8), 0).astype(np.int16))
  H = maska.shape[0]

  def koszt(p, frakcja=0.9):
    c, r = na_piksele(xy, p)
    w = (c >= 0) & (c < KONIEC_MAPY) & (r >= 0) & (r < H)
    if w.sum() < 1000:
      return 1e9
    d = np.sort(odl[r[w].astype(int), c[w].astype(int)].astype(float))
    return d[: int(len(d) * frakcja)].mean()

  p = np.array(p0, float)
  for krok in (4, 1, 0.25):
    p, _ = nelder_mead(koszt, p, [0.3 * krok, 20 * krok, 20 * krok, 0.003 * krok])
  c, r = na_piksele(xy, p)
  w = (c >= 0) & (c < KONIEC_MAPY) & (r >= 0) & (r < H)
  d = odl[r[w].astype(int), c[w].astype(int)]
  return p, {"punkty_granic": int(w.sum()),
             "trafione_proc": round(100 * float(np.mean(d < limit)), 1),
             "w_linii_lub_do_2px_proc": round(100 * float(np.mean(d <= 2)), 1)}


def kontrola_s52(a, p):
  """Niezalezna kontrola: linie projektu S52 (kontekst, warstwa s52) narysowane
  na arkuszu na szaro. Udzial punktow S52 trafiajacych w szary piksel dla
  nalozenia i dla przesuniec o +-2..6 px; maksimum powinno byc przy zerze."""
  R, G, B = kanaly(a)
  szary = (np.abs(R - G) <= 12) & (np.abs(G - B) <= 12) & (R <= 140) & (R >= 40)
  szary[:, KONIEC_MAPY:] = False
  s52 = gpd.read_file(KONTEKST, layer="s52").to_crs(consts.CRS_METRYCZNY)
  s52 = s52[s52.geom_type.str.contains("Line")]
  xy = shapely.get_coordinates(
      shapely.segmentize(shapely.union_all(s52.geometry.values), 2))
  H = szary.shape[0]
  najl = None
  for dc in range(-6, 7, 2):
    for dr in range(-6, 7, 2):
      q = np.array(p, float)
      q[1] += dc
      q[2] += dr
      c, r = na_piksele(xy, q)
      w = (c >= 0) & (c < KONIEC_MAPY) & (r >= 0) & (r < H)
      if w.sum() < 1000:
        return None
      u = float(szary[r[w].astype(int), c[w].astype(int)].mean())
      if najl is None or u > najl[0]:
        najl = (u, dc, dr)
  return {"przesuniecie_maksimum_m": round(float(np.hypot(najl[1], najl[2])) *
                                           M_NA_PIKSEL, 1)}


# --- calosc ------------------------------------------------------------------

def odczytaj(wariant, poprzednie=None, postep=print):
  """poprzednie: parametry nalozenia z wczesniejszego odczytu — wtedy
  pomijamy zgrubne szukanie (kilka minut) i od razu dociagamy dokladnie."""
  pdf = os.path.join(KATALOG_ARKUSZY, WZOR_ARKUSZA.format(wariant))
  t = time.time()
  a = wczytaj_obraz(pdf)
  postep("  arkusz {} x {} px".format(a.shape[1], a.shape[0]))

  xy = punkty_granic()
  granice = maska_granic_gmin(a)
  if poprzednie is not None:
    p = np.array(poprzednie, float)
    postep("  zgrubnie: z poprzedniego odczytu")
  else:
    p = dopasuj_zgrubnie(granice, xy, np.arange(-150, -30, 0.5))
    postep("  zgrubnie: obrot {:.1f} st. ({:.0f} s)".format(p[0], time.time() - t))
  p, jakosc = dopasuj_dokladnie(granice, xy, p)
  del granice
  jakosc["skala_m_na_px"] = round(float(p[3]), 4)
  jakosc["obrot_st"] = round(float(p[0]), 4)
  jakosc["parametry"] = [float(v) for v in p]
  s52 = kontrola_s52(a, p)
  if s52:
    jakosc.update(s52)
  postep("  nalozenie: {}".format(jakosc))

  pas, linia, bialy = maski_trasy(a)
  del a
  pasy = odczytaj_pas(pas, bialy)
  kreski = odczytaj_kreski(linia, pasy)
  tunele = lancuchy(kreski)
  osie = [o for o in (os_srodkowa(g) for g in pasy) if o is not None]
  kawalki = ([("naziemny", o) for o in osie] + [("tunel", t_) for t_ in tunele])
  os_trasy, ulozone, przerwy, reszta = zloz_os(kawalki)
  tunele = tunele_z_przerwami(ulozone)

  m = macierz(p)
  na_swiat = lambda g: affinity.affine_transform(g, m)
  wynik = {
      "korytarz": [na_swiat(g) for g in pasy],
      "os": na_swiat(os_trasy),
      "tunele": [na_swiat(k) for k in tunele],
      "jakosc": jakosc,
  }
  jakosc["dlugosc_osi_m"] = round(wynik["os"].length)
  jakosc["tunele_m"] = [round(t_.length) for t_ in wynik["tunele"]]
  jakosc["przerwy_w_osi_m"] = [round(d * p[3]) for d in przerwy]
  jakosc["niewykorzystane_kawalki_m"] = [round(k.length * p[3]) for _r, k in reszta]
  pole = sum(g.area for g in wynik["korytarz"])
  dl_naziemna = sum(na_swiat(k).length for r, k in ulozone if r == "naziemny")
  jakosc["korytarz_ha"] = round(pole / 1e4, 1)
  jakosc["srednia_szerokosc_m"] = round(pole / dl_naziemna, 1) if dl_naziemna else None
  postep("  trasa: os {} m, tunele {} m, korytarz {} ha (srednio {} m szer.), "
         "przerwy {} m, pominiete {} m ({:.0f} s)".format(
             jakosc["dlugosc_osi_m"], jakosc["tunele_m"], jakosc["korytarz_ha"],
             jakosc["srednia_szerokosc_m"], jakosc["przerwy_w_osi_m"],
             jakosc["niewykorzystane_kawalki_m"], time.time() - t))
  return wynik


def zapisz(wariant, wynik):
  sciezka = os.path.join(wersje.katalog_danych(), "wariant-{}.gpkg".format(wariant))
  if os.path.exists(sciezka):
    os.remove(sciezka)
  crs = consts.CRS_METRYCZNY
  gpd.GeoDataFrame({"zrodlo": ["arkusz 1:10 000"] * len(wynik["korytarz"])},
                   geometry=wynik["korytarz"], crs=crs).to_file(
      sciezka, layer=consts.WARSTWA_KORYTARZA, driver="GPKG")
  gpd.GeoDataFrame({"wariant": [wariant]}, geometry=[wynik["os"]], crs=crs).to_file(
      sciezka, layer="os", driver="GPKG", mode="a")
  if wynik["tunele"]:
    gpd.GeoDataFrame({"wariant": [wariant] * len(wynik["tunele"])},
                     geometry=wynik["tunele"], crs=crs).to_file(
        sciezka, layer="os_tunel", driver="GPKG", mode="a")
  slupki = kilometraz(wynik["os"], KONIEC_KILOMETRAZU[wariant])
  gpd.GeoDataFrame({"Text": [t for t, _ in slupki]},
                   geometry=[g for _, g in slupki], crs=crs).to_file(
      sciezka, layer="kilometraz_100m", driver="GPKG", mode="a")
  return sciezka


def kilometraz(os_trasy, koniec, krok=100):
  """Slupki co krok metrow kilometrazu projektu (etykiety jak "7+300")."""
  wynik = []
  km = np.append(np.arange(0, koniec, krok), koniec)
  for k in km:
    punkt = os_trasy.interpolate(k / koniec, normalized=True)
    wynik.append(("{}+{:03d}".format(int(k // 1000), int(round(k % 1000))), punkt))
  return wynik


def main():
  parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
  parser.add_argument("--wariant", action="append", type=str.upper,
                      choices=WARIANTY, help="domyslnie wszystkie")
  parser.add_argument("--od-nowa", action="store_true",
                      help="szukaj nalozenia od zera, bez wyniku poprzedniego odczytu")
  args = parser.parse_args()
  wersje.ustaw(WYDANIE, musi_istniec=False)
  os.makedirs(wersje.katalog_danych(), exist_ok=True)
  raport_sciezka = os.path.join(wersje.katalog_danych(), "odczyt-arkuszy.json")
  raport = json.load(open(raport_sciezka)) if os.path.exists(raport_sciezka) else {}
  for wariant in args.wariant or WARIANTY:
    print("Wariant {}:".format(wariant))
    poprzednie = None if args.od_nowa else raport.get(wariant, {}).get("parametry")
    wynik = odczytaj(wariant, poprzednie)
    print("  zapisano", zapisz(wariant, wynik))
    raport[wariant] = wynik["jakosc"]
  json.dump(raport, open(raport_sciezka, "w"), indent=1, ensure_ascii=False)
  print("Jakosc odczytu:", raport_sciezka)


if __name__ == "__main__":
  sys.exit(main())
