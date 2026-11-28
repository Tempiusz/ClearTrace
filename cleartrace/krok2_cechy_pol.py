"""
krok2_cechy_pol.py - liczy PRAWDZIWE cechy każdej działki z danych satelitarnych.

Wejście (z krok1_prawdziwe_dane.py): wycinki Sentinel-2, DEM, działki z OSM.
Wyjście:  wyniki/pola.json  (ten sam format co zmyślone pola z krok1_falszywe_pola.py)
          wyniki/mapa_cech.png  (mapa działek pokolorowana zmianą NDVI + dNBR + nachylenie)
          dane/obszar_.../cechy/*.tif  (mapy cech piksel po pikselu, np. dla dashboardu)

Cechy działki:
  ndvi_zmiana - NDVI po wojnie (średnia z lat 2023 i 2024) minus NDVI z 2021.
                Ujemna = pole straciło zieleń (np. porzucone, niezaorane, zarośnięte suchą trawą).
  dnbr        - NBR z 2021 minus NBR po wojnie. Dodatnia = mniej wilgotnej roślinności,
                spalenizna albo goła ziemia. (Uczciwie: mediana z lata wychwytuje głównie trwałe
                zmiany; pojedynczy, krótki pożar może się w niej rozmyć.)
  nachylenie  - średnie nachylenie terenu w stopniach (z DEM).

Jak liczymy (prosto):
  1. Każde zdjęcie: NDVI i NBR dla każdego piksela; piksele z chmurami/cieniami (maska SCL) -> pomijamy.
  2. Każde lato: MEDIANA z 6 zdjęć (wartość środkowa - jeden nietypowy dzień nie psuje wyniku).
  3. Każda działka: średnia z pikseli w środku działki (10 m od brzegu odcinamy - tam są drogi,
     miedze i pasy drzew, które nie są polem).

Klucz odpowiedzi _PRAWDA_zaminowane dalej jest SYNTETYCZNY (wspolne.syntetyczna_prawda).

Uruchomienie:  ..\\.venv\\Scripts\\python krok2_cechy_pol.py
"""

import json
import warnings

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from matplotlib.collections import PolyCollection
from matplotlib.colors import TwoSlopeNorm
from rasterio.features import rasterize

import config
import wspolne
from krok1_prawdziwe_dane import KAT_S2, PLIK_DAT, PLIK_DEM, PLIK_DZIALKI, obszar_utm, siatka

KAT_CECHY = config.DANE_OBSZARU / "cechy"
BUFOR_BRZEGU_M = 10            # tyle metrów od brzegu działki pomijamy
MIN_PIKSELI = 20               # działka musi mieć co najmniej tyle czystych pikseli (20 x 100 m² = 0,2 ha)

# Kolory wykresów (jak w krok3)
TLO, TUSZ, TUSZ_2, SZARY = "#fcfcfb", "#0b0b0b", "#52514e", "#898781"


# ---------------------------------------------------------------------------
# 1-2. Wskaźniki piksel po pikselu i mediana z lata
# ---------------------------------------------------------------------------
def wskazniki(plik):
    """Z jednego zdjęcia: NDVI i NBR dla każdego piksela; NaN tam, gdzie chmury/cienie (SCL)."""
    with rasterio.open(plik) as z:
        b04, b08, b12, scl = (z.read(i).astype("float32") for i in (3, 4, 5, 6))
    czyste = np.isin(scl, config.SCL_CZYSTE) & (b08 + b04 > 0) & (b08 + b12 > 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        ndvi = np.where(czyste, (b08 - b04) / (b08 + b04), np.nan)
        nbr = np.where(czyste, (b08 - b12) / (b08 + b12), np.nan)
    return ndvi, nbr


def mediana_z_lata(daty_roku):
    """Mediana NDVI i NBR ze wszystkich wybranych zdjęć jednego lata."""
    ndvi, nbr = zip(*(wskazniki(KAT_S2 / f"S2_{o['data']}.tif") for o in daty_roku))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)   # "All-NaN slice": piksel zawsze w chmurach
        return np.nanmedian(np.stack(ndvi), axis=0), np.nanmedian(np.stack(nbr), axis=0)


def nachylenie_stopnie():
    """Nachylenie terenu z DEM: jak szybko rośnie wysokość na metr w poziomie -> kąt w stopniach."""
    with rasterio.open(PLIK_DEM) as z:
        wys = z.read(1)
    dz_dy, dz_dx = np.gradient(wys, config.ROZDZIELCZOSC_M)   # zmiana wysokości na 1 m w pionie i poziomie
    return np.degrees(np.arctan(np.hypot(dz_dx, dz_dy)))


def zapisz_raster(nazwa, dane):
    """Zapisuje mapę cechy (piksel 10 m) do dane/obszar_.../cechy/<nazwa>.tif."""
    transform, szer, wys = siatka()
    KAT_CECHY.mkdir(parents=True, exist_ok=True)
    with rasterio.open(KAT_CECHY / f"{nazwa}.tif", "w", driver="GTiff", width=szer, height=wys, count=1,
                       dtype="float32", crs=config.UKLAD_METRYCZNY, transform=transform, nodata=np.nan,
                       compress="deflate", predictor=3, tiled=True) as cel:
        cel.write(dane.astype("float32"), 1)


# ---------------------------------------------------------------------------
# 3. Średnie w działkach
# ---------------------------------------------------------------------------
def etykiety_dzialek(geometrie):
    """
    'Maluje' działki na siatce pikseli: piksel dostaje numer działki (1, 2, ...), 0 = poza działkami.
    Najpierw odcinamy pas 10 m od brzegu; jeśli z małej działki nic by nie zostało, bierzemy całą.
    """
    transform, szer, wys = siatka()
    ksztalty = []
    for i, g in enumerate(geometrie):
        srodek = g.buffer(-BUFOR_BRZEGU_M)
        if srodek.area < MIN_PIKSELI * config.ROZDZIELCZOSC_M ** 2:
            srodek = g
        ksztalty.append((srodek, i + 1))
    return rasterize(ksztalty, out_shape=(wys, szer), transform=transform, fill=0, dtype="int32")


def srednia_w_dzialkach(etykiety, wartosci, n):
    """Średnia wartości w każdej działce (pomija NaN). Zwraca (średnie, liczba pikseli)."""
    ok = (etykiety > 0) & np.isfinite(wartosci)
    suma = np.bincount(etykiety[ok], weights=wartosci[ok], minlength=n + 1)
    ile = np.bincount(etykiety[ok], minlength=n + 1)
    with np.errstate(invalid="ignore"):
        return (suma / ile)[1:], ile[1:]


# ---------------------------------------------------------------------------
# Mapa kontrolna
# ---------------------------------------------------------------------------
def rysuj_mape_cech(pola, plik):
    """Trzy mapy działek (zmiana NDVI, dNBR, nachylenie) + histogram zmiany NDVI."""
    xmin, ymin, _, _ = obszar_utm()
    ksztalty = [[((x - xmin) / 1000, (y - ymin) / 1000) for x, y in p["wielokat_m"]] for p in pola]

    def mapa(ax, klucz, cmap, norm, tytul, jednostka):
        wart = np.array([p[klucz] for p in pola])
        kolekcja = PolyCollection(ksztalty, array=wart, cmap=cmap, norm=norm, edgecolors=TLO, linewidths=0.3)
        ax.add_collection(kolekcja)
        ax.set_xlim(0, config.BOK_OBSZARU_M / 1000)
        ax.set_ylim(0, config.BOK_OBSZARU_M / 1000)
        ax.set_aspect("equal")
        ax.set_facecolor("#efeee9")                     # tło = teren poza działkami
        ax.set_title(tytul, loc="left", color=TUSZ, fontsize=12)
        ax.set_xlabel("km", color=TUSZ_2)
        ax.set_ylabel("km", color=TUSZ_2)
        ax.tick_params(colors=SZARY, labelsize=9)
        pasek = plt.colorbar(kolekcja, ax=ax, shrink=0.8)
        pasek.set_label(jednostka, color=TUSZ_2)

    ndvi = np.array([p["ndvi_zmiana"] for p in pola])
    granica = float(np.percentile(np.abs(ndvi), 98))
    fig, osie = plt.subplots(2, 2, figsize=(15, 13), facecolor=TLO)
    # Mapa rozbieżna: brąz = spadek zieleni, szary = bez zmian, zielony = wzrost
    mapa(osie[0, 0], "ndvi_zmiana", "BrBG", TwoSlopeNorm(0, -granica, granica),
         "Zmiana NDVI: lato 2023/24 minus lato 2021", "zmiana NDVI (ujemna = pole straciło zieleń)")
    dnbr = np.array([p["dnbr"] for p in pola])
    g2 = float(np.percentile(np.abs(dnbr), 98))
    mapa(osie[0, 1], "dnbr", "PuOr_r", TwoSlopeNorm(0, -g2, g2),
         "dNBR: NBR 2021 minus NBR 2023/24", "dNBR (dodatni = mniej roślinności / spalenizna)")
    mapa(osie[1, 0], "nachylenie", "Blues", None, "Średnie nachylenie terenu (Copernicus DEM)", "stopnie")

    ax = osie[1, 1]
    ax.set_facecolor(TLO)
    ax.hist(ndvi, bins=40, color="#2a78d6", edgecolor=TLO, linewidth=1)
    ax.axvline(0, color=SZARY, linestyle="--", linewidth=1)
    ax.set_title(f"Rozkład zmiany NDVI w {len(pola)} działkach", loc="left", color=TUSZ, fontsize=12)
    ax.set_xlabel("zmiana NDVI", color=TUSZ_2)
    ax.set_ylabel("liczba działek", color=TUSZ_2)
    for strona in ("top", "right"):
        ax.spines[strona].set_visible(False)
    ax.tick_params(colors=SZARY, labelsize=9)

    fig.suptitle(f"ClearTrace · prawdziwe cechy działek z Sentinel-2 i DEM · środek {config.SRODEK_LAT} N, "
                 f"{config.SRODEK_LON} E", x=0.01, ha="left", fontsize=13, color=TUSZ)
    fig.tight_layout()
    fig.savefig(plik, dpi=130, facecolor=TLO)
    plt.close(fig)


# ---------------------------------------------------------------------------
def opis(nazwa, w):
    """Krótka statystyka jednej cechy (do sprawdzenia, czy pola się różnią)."""
    p10, p50, p90 = np.percentile(w, [10, 50, 90])
    print(f"  {nazwa:12s} min {w.min():+.3f} | 10% {p10:+.3f} | mediana {p50:+.3f} | 90% {p90:+.3f} | "
          f"max {w.max():+.3f} | odch. std {w.std():.3f}")


def main():
    with open(PLIK_DAT, encoding="utf-8") as f:
        daty = json.load(f)

    print("1/4 NDVI i NBR: mediana z każdego lata")
    lata = {}
    for rok in config.LATA:
        lata[rok] = mediana_z_lata(daty[str(rok)]["wybrane"])
        print(f"  {rok}: średnie NDVI w obszarze {np.nanmean(lata[rok][0]):.3f}")
    przed = config.LATA[0]
    po = config.LATA[1:]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        ndvi_po = np.nanmean(np.stack([lata[r][0] for r in po]), axis=0)
        nbr_po = np.nanmean(np.stack([lata[r][1] for r in po]), axis=0)
    ndvi_zmiana = ndvi_po - lata[przed][0]
    dnbr = lata[przed][1] - nbr_po
    nachylenie = nachylenie_stopnie()
    for nazwa, dane in [("ndvi_2021", lata[przed][0]), ("ndvi_po", ndvi_po), ("ndvi_zmiana", ndvi_zmiana),
                        ("dnbr", dnbr), ("nachylenie", nachylenie)]:
        zapisz_raster(nazwa, dane)

    print("2/4 Średnie w działkach")
    dzialki = gpd.read_file(PLIK_DZIALKI).to_crs(config.UKLAD_METRYCZNY)
    n = len(dzialki)
    etykiety = etykiety_dzialek(dzialki.geometry)
    sr_ndvi, ile = srednia_w_dzialkach(etykiety, ndvi_zmiana, n)
    sr_dnbr, _ = srednia_w_dzialkach(etykiety, dnbr, n)
    sr_nach, _ = srednia_w_dzialkach(etykiety, nachylenie, n)

    pola = []
    pominiete = 0
    for i, wiersz in dzialki.iterrows():
        if ile[i] < MIN_PIKSELI or not np.isfinite(sr_ndvi[i]):
            pominiete += 1
            continue
        # Obrys zewnętrzny działki (ewentualne dziury pomijamy - w naszych działkach praktycznie ich nie ma)
        wielokat_m = [[round(x, 2), round(y, 2)] for x, y in wiersz.geometry.exterior.coords]
        pola.append({
            "field_id": wiersz.field_id,
            "wielokat_m": wielokat_m,
            "wielokat_latlon": wspolne.wielokat_m_na_latlon(wielokat_m),
            "ndvi_zmiana": round(float(sr_ndvi[i]), 4),
            "dnbr": round(float(sr_dnbr[i]), 4),
            "nachylenie": round(float(sr_nach[i]), 2),
            "powierzchnia_ha": round(float(wiersz.powierzchnia_ha), 2),
            "osm_id": wiersz.osm_id,
        })
    print(f"  {len(pola)} działek z cechami (pominięto {pominiete} za małych / bez czystych pikseli)")

    print("3/4 Klucz odpowiedzi (SYNTETYCZNY)")
    rng = np.random.default_rng(config.LOSOWOSC)
    prawda = wspolne.syntetyczna_prawda([p["ndvi_zmiana"] for p in pola], [p["dnbr"] for p in pola],
                                        [p["nachylenie"] for p in pola], rng)
    for pole, zaminowane in zip(pola, prawda):
        pole["_PRAWDA_zaminowane"] = zaminowane
    wspolne.zapisz_pola(pola, opis=(f"PRAWDZIWE cechy działek (Sentinel-2 L2A lata {config.LATA}, Copernicus DEM "
                                    f"GLO-30, granice OSM) - krok2_cechy_pol.py; środek {config.SRODEK_LAT} N, "
                                    f"{config.SRODEK_LON} E"))
    print(f"  zapisano {config.POLA_JSON} ('zaminowanych' syntetycznie: {sum(prawda)})")

    print("4/4 Czy działki się różnią?")
    w = {k: np.array([p[k] for p in pola]) for k in config.CECHY}
    for k in config.CECHY:
        opis(k, w[k])
    print(f"  działki ze spadkiem NDVI > 0,10: {(w['ndvi_zmiana'] < -0.10).sum()} z {len(pola)}; "
          f"ze wzrostem: {(w['ndvi_zmiana'] > 0).sum()}")
    kor = np.corrcoef([w[k] for k in config.CECHY])
    print(f"  korelacja: NDVI-dNBR {kor[0, 1]:+.2f}, NDVI-nachylenie {kor[0, 2]:+.2f}, dNBR-nachylenie {kor[1, 2]:+.2f}")
    rysuj_mape_cech(pola, config.WYNIKI / "mapa_cech.png")
    print(f"  mapa: {config.WYNIKI / 'mapa_cech.png'}")


if __name__ == "__main__":
    main()
