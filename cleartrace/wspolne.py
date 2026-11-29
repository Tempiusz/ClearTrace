"""
wspolne.py - małe funkcje używane przez kilka skryptów.

  * przeliczanie współrzędnych: metry (UTM 37N) <-> stopnie (lat/lon),
  * przeliczanie śladu ANTENY GNSS na ślad walca / cewki (wzory Gosi),
  * syntetyczny "klucz odpowiedzi" (które pola są zaminowane - ZMYŚLONE),
  * zapis/odczyt pliku pola.json.

Klucz odpowiedzi jest tutaj, a nie w krok1, bo ten sam przepis stosujemy
i do pól zmyślonych, i do prawdziwych pól z OpenStreetMap.
"""

import json
import math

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


# ---------------------------------------------------------------------------
# Ślad anteny -> ślad walca / cewki
# ---------------------------------------------------------------------------
# Ustalenie zespołu (dokument Gosi, wersja 2): w pliku przejazdu "trace" to pozycja ANTENY GNSS,
# bo tę pozycję uwierzytelnia Galileo OSNMA i z tych surowych danych liczymy skrót SHA-256.
# Walec / cewka są przed anteną (walec 1,77 m, cewka 0,93 m), więc pas, który robot naprawdę
# sprawdził, liczymy tutaj, w centrum danych. Surowy plik zostaje nietknięty.

def przesun(lat, lon, kurs_stopnie, d_m, b_m=0.0):
    """
    Punkt d metrów do przodu i b metrów w lewo od anteny (wzory z dokumentu Gosi, rozdz. 2):
      N = N_anteny + d·cos ψ + b·sin ψ
      E = E_anteny + d·sin ψ − b·cos ψ
    ψ = kurs od północy, zgodnie z ruchem wskazówek zegara. Metry -> stopnie: 1° szer. ≈ 111 320 m.
    """
    psi = math.radians(kurs_stopnie)
    d_n = d_m * math.cos(psi) + b_m * math.sin(psi)
    d_e = d_m * math.sin(psi) - b_m * math.cos(psi)
    return lat + d_n / 111_320, lon + d_e / (111_320 * math.cos(math.radians(lat)))


def kurs_miedzy(lat1, lon1, lat2, lon2):
    """Kurs (stopnie od północy) z punktu 1 do punktu 2."""
    d_n = (lat2 - lat1) * 111_320
    d_e = (lon2 - lon1) * 111_320 * math.cos(math.radians(lat1))
    return math.degrees(math.atan2(d_e, d_n)) % 360


def slad_roboczy(slad, robot):
    """
    Ślad anteny -> ślad punktu roboczego (środek walca albo cewki).
    Kurs bierzemy z pola "hdg" (jeśli robot go podał). Jeśli go nie ma, liczymy kurs
    z kierunku ruchu między sąsiednimi punktami (gdy robot stoi - zostaje poprzedni kurs).
    Zwraca nową listę punktów (t, lat, lon, osnma); oryginał się nie zmienia.
    """
    d = config.ROBOTY[robot]["antena_do_punktu_m"]
    wynik, ostatni_kurs = [], None
    for i, p in enumerate(slad):
        kurs = p.get("hdg")
        if kurs is None:
            a, b = slad[max(i - 1, 0)], slad[min(i + 1, len(slad) - 1)]
            ruch_m = math.hypot((b["lat"] - a["lat"]) * 111_320,
                                (b["lon"] - a["lon"]) * 111_320 * math.cos(math.radians(a["lat"])))
            kurs = kurs_miedzy(a["lat"], a["lon"], b["lat"], b["lon"]) if ruch_m > 0.05 else ostatni_kurs
        if kurs is None:                       # robot stoi od samego początku - nie wiemy, w którą stronę patrzy
            kurs = 0.0
        ostatni_kurs = kurs
        lat, lon = przesun(p["lat"], p["lon"], kurs, d)
        wynik.append({"t": p["t"], "lat": lat, "lon": lon, "osnma": p["osnma"]})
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

    To NIE jest wiedza o minach. To reguła, którą sami wymyśliliśmy, żeby symulowane
    przejazdy robotów gdzieś "znajdowały" miny. Aplikacja nigdy tego nie pokazuje.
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


_POLA_IMSMA = None


def obszar_imsma(field_id):
    """Czy pole leży na obszarze z krajowej bazy IMSMA: {"typ": "SHA"|"CHA", "imsma_id": [...]} albo None.
    Dane: wyniki/pola_imsma.json (pobierz_imsma.py). Brak wpisu NIE znaczy, że pole jest czyste."""
    global _POLA_IMSMA
    if _POLA_IMSMA is None:
        try:
            with open(config.POLA_IMSMA, encoding="utf-8") as f:
                _POLA_IMSMA = json.load(f)["pola"]
        except FileNotFoundError:
            _POLA_IMSMA = {}
    return _POLA_IMSMA.get(field_id)


def robot_dla_pola(pole):
    """Dwa roboty, dwa zadania (wg obszarów z IMSMA):
      CHA, potwierdzony obszar (wysokie zagrożenie) -> Go2 z wykrywaczem metali i GPR: dokładne badanie,
          oznacza każdą minę dla saperów;
      SHA i pozostałe (niskie zagrożenie) -> walec: potwierdza, czy miny w ogóle są (mina naciskowa odpala ->
          obszar potwierdzony, idzie Go2); nic nie odpaliło -> dowód do zwolnienia terenu (miny przeciwpiechotne).
    W terenie ostatecznie wybiera operator rozminowania."""
    return "unitree" if (obszar_imsma(pole["field_id"]) or {}).get("typ") == "CHA" else "walec"


def zapisz_pola(pola, opis):
    """Zapisuje listę pól do wyniki/pola.json (z krótkim opisem, skąd są dane)."""
    config.WYNIKI.mkdir(parents=True, exist_ok=True)
    dane = {
        "opis": opis,
        "uwaga": "_PRAWDA_zaminowane to ETYKIETY SYNTETYCZNE (zmyślone) - mówią tylko, gdzie symulowane przejazdy znajdują miny.",
        "uklad_wielokat_m": config.UKLAD_METRYCZNY,
        "kolejnosc_wielokat_latlon": "[lat, lon]",
        "pola": pola,
    }
    with open(config.POLA_JSON, "w", encoding="utf-8") as f:
        json.dump(dane, f, ensure_ascii=False, indent=1)


def w_obszarze_aplikacji(pole):
    """Czy środek pola leży w wycinku pokazywanym w aplikacji (config.OBSZAR_APLIKACJI)."""
    wielokat = pole["wielokat_latlon"]
    if isinstance(wielokat, str):
        wielokat = json.loads(wielokat)
    lat = sum(p[0] for p in wielokat) / len(wielokat)
    lon = sum(p[1] for p in wielokat) / len(wielokat)
    o = config.OBSZAR_APLIKACJI
    return o["lat_min"] <= lat <= o["lat_max"] and o["lon_min"] <= lon <= o["lon_max"]


def wczytaj_pola():
    """Wczytuje wyniki/pola.json i zwraca listę pól."""
    with open(config.POLA_JSON, encoding="utf-8") as f:
        return json.load(f)["pola"]
