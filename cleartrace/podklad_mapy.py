"""
podklad_mapy.py - przygotowuje podkład mapy dla dashboardu z NASZYCH zdjęć Sentinel-2.

Po co: dashboard ma działać OFFLINE na scenie, więc nie możemy brać map z internetu.
Zamiast tego kładziemy pod działki prawdziwe zdjęcie z Copernicusa (lato 2021 i 2024).

Co robi:
  1. Bierze najczystsze zdjęcie z lata 2021 i z lata 2024 (dane/obszar_.../sentinel2/).
  2. Składa obraz w naturalnych kolorach (B04, B03, B02) z rozciągnięciem jasności.
  3. Przelicza go z układu UTM do układu map internetowych (Web Mercator, EPSG:3857) -
     tylko wtedy obraz leży dokładnie pod działkami na mapie.
  4. Zapisuje static/s2_<rok>.png i static/podklad.json (granice obrazu w stopniach).

Pliki ze static/ są w repo, więc dashboard działa nawet bez folderu dane/.
Uruchomienie (raz, po krok1_prawdziwe_dane.py):  ..\\.venv\\Scripts\\python podklad_mapy.py
"""

import json

import numpy as np
import rasterio
from PIL import Image
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform_bounds

import config
from krok1_prawdziwe_dane import KAT_S2, PLIK_DAT

STATIC = config.KATALOG / "static"
MERCATOR = "EPSG:3857"


def obraz_rgb(plik):
    """Zdjęcie -> tablica RGB 0-255 (z rozciągnięciem jasności 2-98 percentyla)."""
    with rasterio.open(plik) as z:
        pasma = np.stack([z.read(i).astype("float32") / 10000 for i in (3, 2, 1)])   # B04, B03, B02
        profil = z.profile
    dol, gora = np.percentile(pasma, 2), np.percentile(pasma, 98)
    rgb = np.clip((pasma - dol) / (gora - dol), 0, 1) ** 0.8
    return (rgb * 255).astype("uint8"), profil


def do_mercatora(rgb, profil):
    """Przelicza obraz RGB z UTM do Web Mercator. Zwraca obraz RGBA i granice w stopniach."""
    transform, szer, wys = calculate_default_transform(
        profil["crs"], MERCATOR, profil["width"], profil["height"], *_granice(profil))
    wynik = np.zeros((4, wys, szer), dtype="uint8")
    for i in range(3):
        reproject(rgb[i], wynik[i], src_transform=profil["transform"], src_crs=profil["crs"],
                  dst_transform=transform, dst_crs=MERCATOR, resampling=Resampling.bilinear)
    # Kanał przezroczystości: 255 tam, gdzie jest obraz, 0 na rogach poza nim
    maska = np.full(rgb.shape[1:], 255, dtype="uint8")
    reproject(maska, wynik[3], src_transform=profil["transform"], src_crs=profil["crs"],
              dst_transform=transform, dst_crs=MERCATOR, resampling=Resampling.nearest)
    lewo, gora = transform * (0, 0)
    prawo, dol = transform * (szer, wys)
    zach, pld, wsch, pln = transform_bounds(MERCATOR, config.UKLAD_GPS, lewo, dol, prawo, gora)
    return np.moveaxis(wynik, 0, -1), [zach, pld, wsch, pln]


def _granice(profil):
    """Granice obrazu (lewo, dół, prawo, góra) w jego układzie."""
    t = profil["transform"]
    return t.c, t.f + t.e * profil["height"], t.c + t.a * profil["width"], t.f


def main():
    with open(PLIK_DAT, encoding="utf-8") as f:
        daty = json.load(f)
    STATIC.mkdir(exist_ok=True)
    opis = {}
    for rok in (config.LATA[0], config.LATA[-1]):
        najlepszy = max(daty[str(rok)]["wybrane"], key=lambda o: o["czyste"])["data"]
        rgb, profil = obraz_rgb(KAT_S2 / f"S2_{najlepszy}.tif")
        rgba, granice = do_mercatora(rgb, profil)
        plik = STATIC / f"s2_{rok}.png"
        Image.fromarray(rgba, "RGBA").save(plik, optimize=True)
        opis[str(rok)] = {"plik": plik.name, "data": najlepszy, "granice": [round(g, 7) for g in granice]}
        print(f"{plik.name}: Sentinel-2 {najlepszy}, {rgba.shape[1]} x {rgba.shape[0]} px, "
              f"{plik.stat().st_size / 1e6:.1f} MB")
    with open(STATIC / "podklad.json", "w", encoding="utf-8") as f:
        json.dump(opis, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
