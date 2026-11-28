"""
eksport_terenu.py - teren dla robotyka (Isaac Sim): ukształtowanie terenu + zdjęcie satelitarne.

Dla wybranych działek (z przejazdami w bazie i z trasami w wyniki/) zapisuje:
  teren_<pole>.obj + .mtl   siatka 3D terenu, METRY, X = wschód, Y = północ, Z = w górę
                            (te same osie co modele robotów Gosi), z teksturą
  tekstura_<pole>.png       zdjęcie Sentinel-2 (lato 2024) nałożone na teren
  wysokosci_<pole>.png      mapa wysokości 16-bit (0 = najniżej, 65535 = najwyżej w wycinku)
  teren_<pole>.json         początek układu w UTM, wysokości min/max, obrys działki, opis plików

Skąd dane: Copernicus DEM GLO-30 (piksel 30 m) i Sentinel-2 (piksel 10 m) z krok1_prawdziwe_dane.py.
Uczciwie: siatka ma oczko 2 m, ale prawdziwa szczegółowość danych to 30 m (teren) i 10 m (zdjęcie).
Bruzd, kamieni i lejów po pociskach tu nie ma - to ogólne ukształtowanie pola.

Jak połączyć z trasą: trasa_<pole>_*.json ma dla każdego punktu e_utm / n_utm. Pozycja punktu
na terenie = (e_utm - poczatek_utm[0], n_utm - poczatek_utm[1]).

Uruchomienie (z folderu cleartrace/):  ..\\.venv\\Scripts\\python eksport_terenu.py
Wynik: wyniki/teren/<pole>/
"""

import json

import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject
from shapely.geometry import Polygon

import baza
import config
from krok1_prawdziwe_dane import KAT_S2, PLIK_DAT, PLIK_DEM, obszar_utm

KROK_M = 2.0            # oczko siatki w metrach
MARGINES_M = 30.0       # tyle terenu dookoła działki (miejsce na zawracanie, pas 2 m u walca)
KATALOG_TERENU = config.WYNIKI / "teren"


def pola_do_eksportu():
    """Działki z przejazdami w bazie + działki, dla których są trasy w wyniki/."""
    b = baza.polacz()
    z_bazy = {w[0] for w in b.execute("SELECT DISTINCT field_id FROM przejazdy").fetchall()}
    b.close()
    z_tras = {p.name.split("_")[1] for p in config.WYNIKI.glob("trasa_izium-*.json")}
    return sorted(z_bazy | z_tras)


def wytnij(plik, pasma, transform, szer, wys, metoda):
    """Wycina z rastra fragment i przelicza go na naszą siatkę (oczko KROK_M)."""
    wynik = np.zeros((len(pasma), wys, szer), dtype="float32")
    with rasterio.open(plik) as z:
        for i, pasmo in enumerate(pasma):
            reproject(rasterio.band(z, pasmo), wynik[i], dst_transform=transform, dst_crs=config.UKLAD_METRYCZNY,
                      resampling=metoda)
    return wynik


def najlepsze_zdjecie_2024():
    with open(PLIK_DAT, encoding="utf-8") as f:
        daty = json.load(f)
    return KAT_S2 / f"S2_{max(daty[str(config.LATA[-1])]['wybrane'], key=lambda o: o['czyste'])['data']}.tif"


def zapisz_obj(plik_obj, nazwa_mtl, nazwa_tekstury, wysokosci):
    """Siatka trójkątów: wierzchołek co KROK_M metrów, współrzędne tekstury, 2 trójkąty na oczko."""
    wys, szer = wysokosci.shape
    with open(plik_obj.with_suffix(".mtl"), "w", encoding="utf-8") as f:
        f.write(f"newmtl teren\nKa 1 1 1\nKd 1 1 1\nmap_Kd {nazwa_tekstury}\n")
    with open(plik_obj, "w", encoding="utf-8") as f:
        f.write("# ClearTrace - teren (Copernicus DEM GLO-30 + Sentinel-2). Metry, X wschód, Y północ, Z w górę.\n")
        f.write(f"mtllib {nazwa_mtl}\nusemtl teren\n")
        for r in range(wys):                 # wiersz 0 = północny brzeg
            for c in range(szer):
                f.write(f"v {(c + 0.5) * KROK_M:.2f} {(wys - r - 0.5) * KROK_M:.2f} {wysokosci[r, c]:.3f}\n")
        for r in range(wys):
            for c in range(szer):
                f.write(f"vt {(c + 0.5) / szer:.5f} {1 - (r + 0.5) / wys:.5f}\n")
        for r in range(wys - 1):
            for c in range(szer - 1):
                a = r * szer + c + 1           # OBJ liczy od 1
                b, d, e = a + 1, a + szer, a + szer + 1
                # przeciwnie do ruchu wskazówek zegara patrząc z góry -> normalne w górę
                f.write(f"f {a}/{a} {d}/{d} {b}/{b}\nf {b}/{b} {d}/{d} {e}/{e}\n")


def eksportuj(pole, zdjecie, rozciagniecie):
    geom = Polygon(pole["wielokat_m"])
    minx, miny, maxx, maxy = geom.bounds
    minx, miny = np.floor((minx - MARGINES_M) / KROK_M) * KROK_M, np.floor((miny - MARGINES_M) / KROK_M) * KROK_M
    maxx, maxy = np.ceil((maxx + MARGINES_M) / KROK_M) * KROK_M, np.ceil((maxy + MARGINES_M) / KROK_M) * KROK_M
    # nie wychodzimy poza pobrany obszar 10 x 10 km (tam nie ma danych)
    ox0, oy0, ox1, oy1 = obszar_utm()
    minx, miny, maxx, maxy = max(minx, ox0), max(miny, oy0), min(maxx, ox1), min(maxy, oy1)
    szer, wys = int((maxx - minx) / KROK_M), int((maxy - miny) / KROK_M)
    transform = from_origin(minx, maxy, KROK_M, KROK_M)

    dem = wytnij(PLIK_DEM, [1], transform, szer, wys, Resampling.cubic)[0]
    h_min, h_max = float(dem.min()), float(dem.max())
    wzgledne = dem - h_min                                     # Z = 0 w najniższym punkcie wycinka

    rgb = wytnij(zdjecie, [3, 2, 1], transform, szer, wys, Resampling.bilinear) / 10000
    dol, gora = rozciagniecie
    rgb8 = (np.clip((rgb - dol) / (gora - dol), 0, 1) ** 0.8 * 255).astype("uint8")

    kat = KATALOG_TERENU / pole["field_id"]
    kat.mkdir(parents=True, exist_ok=True)
    fid = pole["field_id"]
    Image.fromarray(np.moveaxis(rgb8, 0, -1), "RGB").save(kat / f"tekstura_{fid}.png")
    skala = (h_max - h_min) or 1.0
    Image.fromarray((wzgledne / skala * 65535).astype("uint16")).save(kat / f"wysokosci_{fid}.png")
    zapisz_obj(kat / f"teren_{fid}.obj", f"teren_{fid}.mtl", f"tekstura_{fid}.png", wzgledne)

    opis = {
        "field_id": fid,
        "osie": "metry; X = wschód, Y = północ, Z = w górę (jak modele robotów Gosi)",
        "uklad_utm": config.UKLAD_METRYCZNY,
        "poczatek_utm": [float(minx), float(miny)],
        "rozmiar_m": [szer * KROK_M, wys * KROK_M],
        "oczko_siatki_m": KROK_M,
        "wysokosc_npm_min_m": round(h_min, 2),
        "wysokosc_npm_max_m": round(h_max, 2),
        "roznica_wysokosci_m": round(h_max - h_min, 2),
        "mapa_wysokosci_png": f"wysokosci_{fid}.png: 0 = {h_min:.2f} m n.p.m., 65535 = {h_max:.2f} m n.p.m.",
        "obrys_dzialki_lok_m": [[round(x - minx, 2), round(y - miny, 2)] for x, y in pole["wielokat_m"]],
        "zrodla": ["Copernicus DEM GLO-30 (piksel 30 m)", f"Copernicus Sentinel-2 L2A, {zdjecie.stem[3:]} (piksel 10 m)"],
        "uwaga": "Prawdziwa szczegółowość: teren 30 m, zdjęcie 10 m. Brak bruzd, kamieni i lejów.",
        "jak_polaczyc_z_trasa": "punkt trasy na terenie = (e_utm - poczatek_utm[0], n_utm - poczatek_utm[1])",
    }
    with open(kat / f"teren_{fid}.json", "w", encoding="utf-8") as f:
        json.dump(opis, f, ensure_ascii=False, indent=1)
    return opis


def main():
    pola = {p["field_id"]: p for p in json.load(open(config.POLA_JSON, encoding="utf-8"))["pola"]}
    zdjecie = najlepsze_zdjecie_2024()
    with rasterio.open(zdjecie) as z:                 # jedno rozciągnięcie jasności dla wszystkich działek
        caly = np.stack([z.read(i).astype("float32") / 10000 for i in (3, 2, 1)])
    rozciagniecie = (float(np.percentile(caly, 2)), float(np.percentile(caly, 98)))

    for fid in pola_do_eksportu():
        o = eksportuj(pola[fid], zdjecie, rozciagniecie)
        print(f"{fid}: {o['rozmiar_m'][0]:.0f} x {o['rozmiar_m'][1]:.0f} m, wysokość {o['wysokosc_npm_min_m']:.0f}-"
              f"{o['wysokosc_npm_max_m']:.0f} m n.p.m. (różnica {o['roznica_wysokosci_m']:.1f} m)")
    print(f"Zapisano w {KATALOG_TERENU}")


if __name__ == "__main__":
    main()
