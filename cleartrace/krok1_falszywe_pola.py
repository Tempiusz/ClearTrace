"""
krok1_falszywe_pola.py - 225 ZMYŚLONYCH pól do testowania reszty systemu.

Po co: żeby pętla uczenia, trasy i dashboard działały, zanim pobierzemy prawdziwe dane.
Po kroku 2/3 (prawdziwe dane) ten plik zostaje jako zapas na scenę.

Co robi:
  1. Kładzie siatkę 15 x 15 kwadratowych pól 300 x 300 m wokół Izium.
  2. Zmyśla cechy pól (zmiana NDVI, dNBR, nachylenie). Żeby mapa wyglądała
     realistycznie, cechy zależą od odległości od dwóch zmyślonych "linii frontu"
     - pola blisko nich są bardziej porzucone i spalone.
  3. Tworzy ukryty klucz odpowiedzi _PRAWDA_zaminowane (wspolne.syntetyczna_prawda).
  4. Zapisuje wszystko do wyniki/pola.json.

Uruchomienie:  ..\\.venv\\Scripts\\python krok1_falszywe_pola.py
"""

import numpy as np

import config
import wspolne


def main():
    rng = np.random.default_rng(config.LOSOWOSC)
    n = config.FALSZYWE_POLA_SIATKA
    bok = config.FALSZYWE_POLE_BOK_M

    # Środek obszaru w metrach i lewy dolny róg siatki
    x0, y0 = wspolne.latlon_na_metry(config.SRODEK_LAT, config.SRODEK_LON)
    x_start = x0 - n * bok / 2
    y_start = y0 - n * bok / 2

    # Dwie zmyślone "linie frontu" (punkty w metrach względem środka) - tylko dla wyglądu mapy
    linie_frontu = [(-900, 600), (1200, -800)]

    pola = []
    for wiersz in range(n):
        for kolumna in range(n):
            # Rogi kwadratu (zgodnie z ruchem wskazówek zegara, ostatni punkt = pierwszy)
            xa = x_start + kolumna * bok
            ya = y_start + wiersz * bok
            wielokat_m = [[xa, ya], [xa, ya + bok], [xa + bok, ya + bok], [xa + bok, ya], [xa, ya]]
            wielokat_m = [[round(x, 2), round(y, 2)] for x, y in wielokat_m]

            # Odległość środka pola od najbliższej "linii frontu" (w km)
            sx, sy = xa + bok / 2 - x0, ya + bok / 2 - y0
            odl_km = min(np.hypot(sx - fx, sy - fy) for fx, fy in linie_frontu) / 1000
            blisko = np.exp(-odl_km / 0.8)          # 1 = przy froncie, ~0 = daleko

            # Zmyślone cechy: blisko frontu -> większy spadek NDVI i więcej wypaleń
            ndvi_zmiana = -0.03 - 0.30 * blisko + rng.normal(0, 0.06)
            dnbr = max(0.0, 0.02 + 0.25 * blisko * rng.random() + rng.normal(0, 0.03))
            nachylenie = abs(rng.normal(2.5, 1.5))  # stopnie; okolice Izium są dość płaskie

            pola.append({
                "field_id": f"izium-{len(pola) + 1:03d}",
                "wielokat_m": wielokat_m,
                "wielokat_latlon": wspolne.wielokat_m_na_latlon(wielokat_m),
                "ndvi_zmiana": round(float(ndvi_zmiana), 4),
                "dnbr": round(float(dnbr), 4),
                "nachylenie": round(float(nachylenie), 2),
            })

    # Ukryty klucz odpowiedzi (ZMYŚLONY)
    prawda = wspolne.syntetyczna_prawda(
        [p["ndvi_zmiana"] for p in pola],
        [p["dnbr"] for p in pola],
        [p["nachylenie"] for p in pola],
        rng,
    )
    for pole, zaminowane in zip(pola, prawda):
        pole["_PRAWDA_zaminowane"] = zaminowane

    wspolne.zapisz_pola(pola, opis="ZMYŚLONE pola testowe (siatka 15x15, cechy losowe) - krok1_falszywe_pola.py")
    print(f"Zapisano {len(pola)} zmyślonych pól do {config.POLA_JSON}")
    print(f"'Zaminowanych' w kluczu odpowiedzi (syntetycznie): {sum(prawda)}")


if __name__ == "__main__":
    main()
