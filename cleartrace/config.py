"""
config.py - WSZYSTKIE założenia ClearTrace w jednym miejscu.

Zasada: liczby wpisujemy TYLKO tutaj. Pozostałe skrypty je stąd importują.
Jeśli Gosia albo robotyk zmienią jakąś wartość, poprawiamy ją tylko w tym pliku.

Oznaczenia w komentarzach:
  [GOSIA]     - dane od Gosi, konstruktor (ClearTrace_roboty_dla_informatyka.docx, wersja 2, 28.11.2026)
  [ZAŁOŻENIE] - nasza robocza wartość, do potwierdzenia
  [SYNTETYCZNE] - dotyczy zmyślonego "klucza odpowiedzi" (etykiety min NIE są prawdziwe)
"""

from pathlib import Path

# ---------------------------------------------------------------------------
# Foldery
# ---------------------------------------------------------------------------
KATALOG = Path(__file__).resolve().parent          # folder cleartrace/
WYNIKI = KATALOG / "wyniki"                         # tu lądują pola.json, trasy, certyfikaty...
DANE = KATALOG.parent / "dane"                      # tu lądują pobrane dane satelitarne (krok 2)

POLA_JSON = WYNIKI / "pola.json"
POLA_IMSMA = WYNIKI / "pola_imsma.json"             # które pola leżą na SHA / CHA (pobierz_imsma.py)
IMSMA_GEOJSON = KATALOG / "dane_imsma" / "obszary_niebezpieczne.geojson"   # wielokąty SHA / CHA / zwolnione

PRZEJAZDY = KATALOG / "przejazdy"                   # pliki przejazdów (od robotyka + przykładowe)
PRZEJAZDY_PRZYKLADY = PRZEJAZDY / "przyklady"       # przejazdy z generatora (symulowane)
BAZA = KATALOG / "baza" / "cleartrace_v6.db"        # baza SQLite (odtwarzana skryptem baza.py; v6 = CHA -> Go2, SHA -> walec)

# ---------------------------------------------------------------------------
# Obszar demo: pola rolne w okolicach Izium (obwód charkowski)
# ---------------------------------------------------------------------------
# Środek przesunięty ok. 12 km na płd.-zachód od centrum Izium (kierunek Barwinkowe).
# Powód: prostokąt wokół samego miasta (49,21 N, 37,25 E) to głównie zabudowa, las i dolina Dońca
# (tylko ok. 4% pól w OSM). Tutaj pola z OSM zajmują ok. 74% obszaru.
SRODEK_LAT = 49.095
SRODEK_LON = 37.117
BOK_OBSZARU_M = 10_000            # obszar ok. 10 x 10 km

# Aplikacja (dashboard) pokazuje tylko wycinek ok. 7 x 4 km z tego obszaru: pola, których środek leży
# w tym prostokącie. Dane (pola.json, zdjęcia) dalej obejmują całe 10 x 10 km.
OBSZAR_APLIKACJI = {"lon_min": 37.07045, "lat_min": 49.08635, "lon_max": 37.16657, "lat_max": 49.12449}

# Dane każdego obszaru w osobnym podfolderze - po zmianie środka nic się nie pomiesza
DANE_OBSZARU = DANE / f"obszar_{SRODEK_LAT}N_{SRODEK_LON}E"

# Układ współrzędnych w metrach: UTM strefa 37N (Izium leży na 37,25° E, strefa 37 to 36-42° E).
# W tym układzie odległości i powierzchnie liczymy wprost w metrach.
UKLAD_METRYCZNY = "EPSG:32637"
UKLAD_GPS = "EPSG:4326"           # zwykłe stopnie szerokości/długości (lat/lon)

# ---------------------------------------------------------------------------
# Prawdziwe dane (krok1_prawdziwe_dane.py)
# ---------------------------------------------------------------------------
ROZDZIELCZOSC_M = 10              # piksel 10 x 10 m (najlepsza rozdzielczość Sentinel-2)

# Lata i okno "lata" - zdjęcia z czerwca, lipca i sierpnia
LATA = [2021, 2023, 2024]         # 2021 = przed wojną (punkt odniesienia)
LATO_OD = "06-01"
LATO_DO = "08-31"

# Wybór dat: bierzemy dni, w których nad NASZYM wycinkiem jest mało chmur
MIN_CZYSTE = 0.90                 # co najmniej 90% pikseli bez chmur / cieni
MAX_DAT_NA_ROK = 6                # najwyżej tyle zdjęć na jedno lato (z nich liczymy medianę)

# Klasy maski SCL (Scene Classification), które uznajemy za "czyste":
# 4 = roślinność, 5 = gleba/nie-roślinność, 6 = woda, 7 = niesklasyfikowane.
# Odrzucamy m.in.: 0 brak danych, 1 nasycone, 2 cienie terenu, 3 cienie chmur,
# 8/9 chmury, 10 cirrus, 11 śnieg.
SCL_CZYSTE = [4, 5, 6, 7]

# Pola z OpenStreetMap: duże bloki dzielimy na działki mniej więcej jak pole demo
DZIALKA_BOK_M = 300               # siatka podziału dużych pól
POLE_MAX_HA = 15                  # pole większe niż tyle hektarów -> dzielimy siatką
POLE_MIN_HA = 2                   # kawałki mniejsze niż tyle hektarów pomijamy (okruchy na brzegach)

# ---------------------------------------------------------------------------
# Roboty [GOSIA]
# ---------------------------------------------------------------------------
# szerokosc_pasa_m   - szerokość pasa, który robot faktycznie sprawdza (walec / cewka)
# odstep_sciezek_m   - co ile metrów stawiamy kolejne ścieżki "kosiarki" (pas minus zakładka)
# predkosc_m_s       - prędkość robocza
# antena_do_punktu_m - o ile metrów do przodu od anteny GNSS leży punkt roboczy (środek walca / cewki)
ROBOTY = {
    "walec": {
        "opis": "tani robot gąsienicowy z walcem (pola o niskim priorytecie)",
        "szerokosc_pasa_m": 1.0,      # walec 0,999 m
        "odstep_sciezek_m": 0.90,     # 10 cm zakładki na błąd pozycji
        "predkosc_m_s": 0.3,
        "antena_do_punktu_m": 1.77,
        "pas_zawracania_m": 2.0,      # miejsce na zawrót poza końcem ścieżki
    },
    "unitree": {
        "opis": "Unitree Go2 z wykrywaczem (pola o wysokim priorytecie)",
        "szerokosc_pasa_m": 0.30,     # Ø cewki
        "odstep_sciezek_m": 0.25,     # 5 cm zakładki
        "predkosc_m_s": 0.25,
        "antena_do_punktu_m": 0.93,
        "zrzut_w_bok_m": 0.19,        # chorągiewka (znacznik) 0,19 m w lewo / w prawo od osi cewki
    },
}

# Generator przykładowych przejazdów (generator_przejazdow.py) [ZAŁOŻENIE]
PRZEJAZD_START = "2026-11-29T08:00:00Z"   # pierwszy przykładowy przejazd
PRZEJAZD_KROK_M = 25                      # w symulacji zapisujemy punkt śladu co ok. 25 m trasy
                                          # (całe pole to dziesiątki km ścieżek; prawdziwy robot zapisuje częściej)
PRZEJAZD_SZUM_M = 0.10                    # błąd pozycji Galileo HAS (ok. 10-20 cm)
PAUZA_PRZY_DETEKCJI_S = 60                # Unitree: zatrzymanie, spray i chorągiewka, wycofanie
MIN_MAX_MIN_NA_POLU = (1, 4)              # na polu "zaminowanym" losujemy od 1 do 4 min

# Do symulacji w Isaac Sim dajemy robotykowi tylko fragment pola (bok w metrach),
# bo całe pole 300 x 300 m to setki godzin pracy Unitree. Generator przykładowych przejazdów
# (generator_przejazdow.py) pokrywa za to CAŁE pole.
FRAGMENT_DLA_SYMULACJI_M = 30

# ---------------------------------------------------------------------------
# Zmyślone pola (krok1_falszywe_pola.py) - tylko do testów, zanim mamy prawdziwe dane
# ---------------------------------------------------------------------------
FALSZYWE_POLA_SIATKA = 15         # 15 x 15 = 225 pól
FALSZYWE_POLE_BOK_M = 300         # każde pole ok. 300 x 300 m

# ---------------------------------------------------------------------------
# Klucz odpowiedzi [SYNTETYCZNE]
# ---------------------------------------------------------------------------
# Nie mamy prawdziwych danych o minach. Dlatego zmyślamy, które pola są "zaminowane":
# pola, które straciły zieleń i się paliły, mają większą szansę + losowy szum.
# W demo służy tylko do tego, żeby symulowane przejazdy gdzieś "znajdowały" miny. Nic nie przewidujemy.
PRAWDA_ODSETEK_ZAMINOWANYCH = 0.25    # ok. 1/4 pól oznaczamy jako zaminowane
PRAWDA_WAGI = {
    "spadek_ndvi": 1.0,   # pole przestało być zielone (porzucone)
    "dnbr": 0.8,          # pole się paliło
    "nachylenie": 0.3,    # słaby wpływ nachylenia
}
PRAWDA_SZUM = 0.7         # im większy, tym bardziej przypadkowe położenie symulowanych min

# ---------------------------------------------------------------------------
# Przydział robota (wspolne.robot_dla_pola): obszar potwierdzony (CHA, wysokie zagrożenie) z krajowej bazy IMSMA
# -> Go2 dokładnie bada; obszar podejrzany (SHA, niskie zagrożenie) i reszta -> walec potwierdza, czy miny są. Progi niżej nie są już używane do
# przydziału; zostają tylko jako opis cech pól z Sentinel-2 (zmiana 2021 -> 2024 to głównie żniwa).
# ---------------------------------------------------------------------------
PROG_SPADEK_NDVI = -0.12      # tylko do symulacji: podział przykładowych przejazdów na Go2 i walec
PROG_DNBR = 0.30              # (zmiana 2021 -> 2024 to głównie żniwa, nie sygnał min)
LOSOWOSC = 42                 # stałe ziarno losowania (generator przykładowych przejazdów)
CECHY = ["ndvi_zmiana", "dnbr", "nachylenie"]   # cechy pól z Sentinel-2 i DEM (krok2_cechy_pol.py)
