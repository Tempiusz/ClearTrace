"""
podklad_obszar.py - przycina podkład mapy (zdjęcia Sentinel-2 z podklad_mapy.py) do wycinka,
który pokazuje aplikacja (config.OBSZAR_APLIKACJI), z małym marginesem wokół pól.

Wejście:  static/podklad.json + static/s2_2021.png, static/s2_2024.png (cały obszar 10 x 10 km)
Wynik:    static/podklad_obszar.json + static/s2_2021_obszar.png, static/s2_2024_obszar.png

Zdjęcia są w odwzorowaniu Web Mercator (jak mapa), więc wiersze obrazu liczymy w Mercatorze.

Uruchomienie (z folderu cleartrace/):
  ..\\.venv\\Scripts\\python podklad_obszar.py
"""

import json
import math

from PIL import Image

import config
import wspolne

STATIC = config.KATALOG / "static"
MARGINES_M = 60          # tyle metrów zdjęcia zostawiamy wokół skrajnych pól


def merkator(lat):
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def main():
    pola = [p for p in wspolne.wczytaj_pola() if wspolne.w_obszarze_aplikacji(p)]
    lats = [a for p in pola for a, _ in p["wielokat_latlon"]]
    lons = [b for p in pola for _, b in p["wielokat_latlon"]]
    d_lat = MARGINES_M / 111_320
    d_lon = MARGINES_M / (111_320 * math.cos(math.radians(config.SRODEK_LAT)))
    lon_a, lon_b = min(lons) - d_lon, max(lons) + d_lon
    lat_a, lat_b = min(lats) - d_lat, max(lats) + d_lat

    wejscie = json.loads((STATIC / "podklad.json").read_text(encoding="utf-8"))
    wynik = {}
    for rok, p in wejscie.items():
        obraz = Image.open(STATIC / p["plik"])
        W, H = obraz.size
        lon0, lat0, lon1, lat1 = p["granice"]
        m_gora, m_dol = merkator(lat1), merkator(lat0)
        x0 = max(0, math.floor((lon_a - lon0) / (lon1 - lon0) * W))
        x1 = min(W, math.ceil((lon_b - lon0) / (lon1 - lon0) * W))
        y0 = max(0, math.floor((m_gora - merkator(lat_b)) / (m_gora - m_dol) * H))
        y1 = min(H, math.ceil((m_gora - merkator(lat_a)) / (m_gora - m_dol) * H))
        # Granice wycinka liczymy z pełnych pikseli, żeby obraz leżał dokładnie tam, gdzie trzeba
        g_lon0 = lon0 + (lon1 - lon0) * x0 / W
        g_lon1 = lon0 + (lon1 - lon0) * x1 / W
        g_lat1 = math.degrees(2 * math.atan(math.exp(m_gora - (m_gora - m_dol) * y0 / H)) - math.pi / 2)
        g_lat0 = math.degrees(2 * math.atan(math.exp(m_gora - (m_gora - m_dol) * y1 / H)) - math.pi / 2)
        plik = p["plik"].replace(".png", "_obszar.png")
        obraz.crop((x0, y0, x1, y1)).save(STATIC / plik, optimize=True)
        wynik[rok] = {"plik": plik, "data": p["data"],
                      "granice": [round(g_lon0, 7), round(g_lat0, 7), round(g_lon1, 7), round(g_lat1, 7)]}
        print(f"{rok}: {plik} {x1 - x0} x {y1 - y0} px")
    (STATIC / "podklad_obszar.json").write_text(json.dumps(wynik, indent=1), encoding="utf-8")
    print(f"{len(pola)} pól w wycinku, zapisano static/podklad_obszar.json")


if __name__ == "__main__":
    main()
