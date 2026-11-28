"""
wspolne.py - małe funkcje używane przez kilka skryptów.

  * przeliczanie współrzędnych: metry (UTM 37N) <-> stopnie (lat/lon),
  * syntetyczny "klucz odpowiedzi" (które pola są zaminowane - ZMYŚLONE),
  * zapis/odczyt pliku pola.json.

Klucz odpowiedzi jest tutaj, a nie w krok1, bo ten sam przepis stosujemy
i do pól zmyślonych, i do prawdziwych pól z OpenStreetMap.
"""

import json

import numpy as np
from pyproj import Transformer

import config

# Dwa "tłumacze" współrzędnych. always_xy=True -> kolejność zawsze (x, y) = (lon, lat) / (E, N)
_DO_METROW = Transformer.from_crs(config.UKLAD_GPS, config.UKLAD_METRYCZNY, always_xy=True)
_DO_STOPNI = Transformer.from_crs(config.UKLAD_METRYCZNY, config.UKLAD_GPS, always_xy=True)


def latlon_na_metry(lat, lon):
    """(lat, lon) w stopniach -> (x, y) w metrach UTM 37N (x = na wschód, y = na północ)."""
    x, y = _DO_METROW.transform(lon, lat)
    return x, y


def metry_na_latlon(x, y):
    """(x, y) w metrach UTM 37N -> (lat, lon) w stopniach."""
    lon, lat = _DO_STOPNI.transform(x, y)
    return lat, lon


def wielokat_m_na_latlon(wielokat_m):
    """Lista punktów [x, y] w metrach -> lista punktów [lat, lon] (6 miejsc po przecinku ~ 10 cm)."""
    wynik = []
    for x, y in wielokat_m:
        lat, lon = metry_na_latlon(x, y)
        wynik.append([round(lat, 6), round(lon, 6)])
    return wynik


def _standaryzuj(wartosci):
    """Zamienia liczby na 'ile odchyleń od średniej' (z-score), żeby cechy o różnych skalach dało się dodać."""
    wartosci = np.asarray(wartosci, dtype=float)
    odchylenie = wartosci.std()
    if odchylenie == 0:
        return np.zeros_like(wartosci)
    return (wartosci - wartosci.mean()) / odchylenie


def syntetyczna_prawda(ndvi_zmiana, dnbr, nachylenie, rng):
    """
    ZMYŚLONY klucz odpowiedzi: które pola są "zaminowane".

    Przepis (prosty, żeby dało się go wytłumaczyć):
      wynik = 1,0 * spadek NDVI + 0,8 * dNBR + 0,3 * nachylenie + szum
    (każda cecha najpierw przeliczona na skalę "odchyleń od średniej").
    Najwyższe 25% wyników oznaczamy jako zaminowane.

    To NIE jest wiedza o minach. To reguła, którą sami wymyśliliśmy,
    żeby sprawdzić, czy pętla uczenia potrafi ją odkryć z przejazdów robotów.
    """
    w = config.PRAWDA_WAGI
    wynik = (
        w["spadek_ndvi"] * _standaryzuj(-np.asarray(ndvi_zmiana))   # minus: spadek zieleni = większe ryzyko
        + w["dnbr"] * _standaryzuj(dnbr)
        + w["nachylenie"] * _standaryzuj(nachylenie)
        + config.PRAWDA_SZUM * rng.standard_normal(len(ndvi_zmiana))
    )
    prog = np.quantile(wynik, 1 - config.PRAWDA_ODSETEK_ZAMINOWANYCH)
    return [bool(v) for v in wynik >= prog]


def zapisz_pola(pola, opis):
    """Zapisuje listę pól do wyniki/pola.json (z krótkim opisem, skąd są dane)."""
    config.WYNIKI.mkdir(parents=True, exist_ok=True)
    dane = {
        "opis": opis,
        "uwaga": "_PRAWDA_zaminowane to ETYKIETY SYNTETYCZNE (zmyślone) - służą tylko do pokazania mechanizmu uczenia.",
        "uklad_wielokat_m": config.UKLAD_METRYCZNY,
        "kolejnosc_wielokat_latlon": "[lat, lon]",
        "pola": pola,
    }
    with open(config.POLA_JSON, "w", encoding="utf-8") as f:
        json.dump(dane, f, ensure_ascii=False, indent=1)


def wczytaj_pola():
    """Wczytuje wyniki/pola.json i zwraca listę pól."""
    with open(config.POLA_JSON, encoding="utf-8") as f:
        return json.load(f)["pola"]
