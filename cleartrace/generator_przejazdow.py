"""
generator_przejazdow.py - PRZYKŁADOWE (symulowane) pliki przejazdów, żeby nie czekać na robotyka.

Format pliku: uzgodniony z robotykiem, wersja 2 (FORMATY.md, dokument Gosi rozdz. 2):
  {"run_id", "robot", "field_id",
   "trace":  [{t, lat, lon, osnma, hdg}],          <- pozycja ANTENY GNSS + kurs (stopnie od północy)
   "events": [{type, t, lat, lon[, side]}]}         <- side tylko przy neutralizacji Unitree

Jak powstaje przejazd:
  1. Bierzemy trasę "kosiarki" po fragmencie 30 x 30 m pola (trasa_pokrycia.py). Trasa opisuje,
     którędy ma iść WALEC / CEWKA (punkt roboczy).
  2. Robot jedzie po niej ze swoją prędkością i co 5 s zapisuje pozycję ANTENY GNSS, która jest
     za punktem roboczym (walec 1,77 m, cewka 0,93 m), oraz kurs "hdg". Błąd pozycji ok. 10 cm (Galileo HAS).
     Pas, który robot naprawdę sprawdził, przelicza z tego centrum danych (wspolne.slad_roboczy).
  3. Jeśli pole jest "zaminowane" w SYNTETYCZNYM kluczu odpowiedzi, losujemy 1-4 miny na trasie:
       Unitree: cewka nad miną -> "detection" (pozycja środka cewki) -> robot staje, zostawia znacznik
                i ładunek obok miny, cofa się o ok. 1 m, saper zdalnie niszczy minę na miejscu ->
                "neutralization" (pozycja miny + "side": po której stronie leży ładunek) -> jedzie dalej.
       walec:   mina przeciwpiechotna naciskowa wybucha pod walcem -> "neutralization"
                (niszczenie na miejscu, bez ładunku, więc bez "side") -> jedzie dalej.
  4. Scenariusz z zagłuszaniem GNSS: w środku przejazdu punkty mają osnma = false
     (pozycja z odometrii, nieuwierzytelniona) - wtedy certyfikat nie będzie zielony.

Wszystko tu jest SYMULACJĄ. Miny są zmyślone (klucz odpowiedzi), przejazdy też.

Uruchomienie (z folderu cleartrace/):
  ..\\.venv\\Scripts\\python generator_przejazdow.py     -> 7 przykładowych przejazdów w przejazdy/przyklady/
  ..\\.venv\\Scripts\\python baza.py --od-nowa            -> wczytanie ich do bazy
"""

import json
import math
from datetime import datetime, timedelta

import numpy as np
from shapely.geometry import LineString

import config
import wspolne
from trasa_pokrycia import trasa_kosiarki

# Scenariusze: (robot, priorytet pola wg modelu, czy pole zaminowane w kluczu, zagłuszanie GNSS, opis)
SCENARIUSZE = [
    ("unitree", "wysoki", True, False, "Unitree na polu podejrzanym - znajduje miny"),
    ("unitree", "wysoki", True, False, "Unitree na polu podejrzanym - znajduje miny"),
    ("unitree", "wysoki", False, False, "Unitree na polu podejrzanym - wykrywacz nic nie wskazał"),
    ("walec", "niski", False, False, "walec na polu 'zielonym' - brak odpaleń min przeciwpiechotnych"),
    ("walec", "niski", False, False, "walec na polu 'zielonym' - brak odpaleń min przeciwpiechotnych"),
    ("walec", "niski", True, False, "walec na polu 'zielonym' - model się pomylił, walec odpala miny"),
    ("walec", "niski", False, True, "walec na polu 'zielonym' - zagłuszanie GNSS w połowie przejazdu"),
]


def czas_iso(start, sekundy):
    """Czas startu + sekundy -> tekst '2026-11-29T10:03:12Z'."""
    return (start + timedelta(seconds=round(sekundy))).strftime("%Y-%m-%dT%H:%M:%SZ")


def wybierz_pola(rng):
    """Dla każdego scenariusza wybiera inne pole pasujące do (priorytet, zaminowane). Pola >= 2 ha."""
    pola = {p["field_id"]: p for p in wspolne.wczytaj_pola()}
    with open(config.PRIORYTETY_JSON, encoding="utf-8") as f:
        priorytety = json.load(f)["pola"]
    zajete = set()
    wybor = []
    for robot, priorytet, zaminowane, _, _ in SCENARIUSZE:
        kandydaci = [p["field_id"] for p in priorytety
                     if p["priorytet_po"] == priorytet and p["field_id"] not in zajete
                     and pola[p["field_id"]]["_PRAWDA_zaminowane"] == zaminowane
                     and pola[p["field_id"]].get("powierzchnia_ha", 9) >= 2]
        if not kandydaci:
            raise RuntimeError(f"Brak pola dla scenariusza {robot}/{priorytet}/zaminowane={zaminowane}")
        field_id = str(rng.choice(kandydaci))
        zajete.add(field_id)
        wybor.append(pola[field_id])
    return wybor


def symuluj_przejazd(run_id, robot, pole, zaminowane, zagluszanie, start, rng):
    """Zwraca słownik w formacie pliku przejazdu (trace = antena + hdg, events)."""
    parametry = config.ROBOTY[robot]
    v = parametry["predkosc_m_s"]
    dt = config.PRZEJAZD_KROK_S
    d_anteny = parametry["antena_do_punktu_m"]      # o tyle antena jest ZA walcem / cewką

    # Trasa kosiarki po fragmencie pola -> jedna łamana (ścieżki + zawroty między nimi).
    # Zapamiętujemy, na jakim odcinku trasy leży każda ścieżka (do strony zrzutu ładunku).
    _, sciezki = trasa_kosiarki(pole["wielokat_m"], robot, config.FRAGMENT_DLA_SYMULACJI_M)
    punkty, zakresy, s_akt = [], [], 0.0
    for i, sc in enumerate(sciezki):
        if i > 0:
            s_akt += math.dist(sciezki[i - 1]["koniec"], sc["start"])           # zawrót
        dl = math.dist(sc["start"], sc["koniec"])
        zakresy.append((s_akt, s_akt + dl, sc["strona_zrzutu"]))
        s_akt += dl
        punkty += [sc["start"], sc["koniec"]]
    linia = LineString(punkty)
    dlugosc = linia.length

    def strona_zrzutu(s_m):
        """Po której stronie ścieżki zrzucamy ładunek (tam, gdzie jest już sprawdzony pas)."""
        for a, b, strona in zakresy:
            if a <= s_m <= b:
                return strona
        return min(zakresy, key=lambda z: abs(z[0] - s_m))[2]

    def kurs(s_m):
        """Kierunek jazdy w danym miejscu trasy (stopnie od północy)."""
        a = linia.interpolate(max(0.0, s_m - 0.05))
        b = linia.interpolate(min(dlugosc, s_m + 0.05))
        return math.degrees(math.atan2(b.x - a.x, b.y - a.y)) % 360

    # Miny (tylko na polach zaminowanych w SYNTETYCZNYM kluczu): odległości wzdłuż trasy
    miny = []
    if zaminowane:
        ile = rng.integers(config.MIN_MAX_MIN_NA_POLU[0], config.MIN_MAX_MIN_NA_POLU[1] + 1)
        miny = sorted(rng.uniform(0.05, 0.95, size=ile) * dlugosc)
    # Zagłuszanie GNSS: między 35% a 55% trasy pozycja nie jest uwierzytelniona
    okno_zaklocen = (0.35 * dlugosc, 0.55 * dlugosc) if zagluszanie else None

    # Błąd pozycji anteny zmienia się powoli (jak w prawdziwym GNSS), a nie skacze co punkt:
    # nowy błąd = 95% poprzedniego + trochę nowego losowego (tzw. proces AR(1)).
    blad = np.zeros(2)

    def punkt_anteny(s_robocze, kurs_st, szum):
        """Gdzie jest ANTENA, gdy walec / cewka jest po s_robocze metrach trasy -> (lat, lon)."""
        nonlocal blad
        blad = 0.95 * blad + np.sqrt(1 - 0.95 ** 2) * rng.normal(0, szum, size=2)
        p = linia.interpolate(max(0.0, min(s_robocze, dlugosc)))
        psi = math.radians(kurs_st)
        x = p.x - d_anteny * math.sin(psi) + blad[0]        # antena jest d metrów do tyłu
        y = p.y - d_anteny * math.cos(psi) + blad[1]
        lat, lon = wspolne.metry_na_latlon(x, y)
        return round(lat, 7), round(lon, 7)

    def punkt_roboczy(s_m):
        """Środek walca / cewki na trasie (+ ok. 5 cm błędu) -> (lat, lon). Tu leży mina."""
        p = linia.interpolate(max(0.0, min(s_m, dlugosc)))
        lat, lon = wspolne.metry_na_latlon(p.x + rng.normal(0, 0.05), p.y + rng.normal(0, 0.05))
        return round(lat, 7), round(lon, 7)

    def osnma(s_m):
        return not (okno_zaklocen and okno_zaklocen[0] <= s_m <= okno_zaklocen[1])

    def zapisz_punkt(t_s, s_robocze, kurs_st, s_osnma):
        jest = osnma(s_osnma)
        lat, lon = punkt_anteny(s_robocze, kurs_st, config.PRZEJAZD_SZUM_M if jest else 0.4)  # bez Galileo: odometria
        trace.append({"t": czas_iso(start, t_s), "lat": lat, "lon": lon, "osnma": jest, "hdg": round(kurs_st, 1)})

    trace, events = [], []
    t, s, i_miny = 0.0, 0.0, 0
    while True:
        # Czy robot właśnie minął minę? (mina leży między poprzednim a obecnym punktem)
        while i_miny < len(miny) and miny[i_miny] <= s:
            s_m = miny[i_miny]
            t_m = t - (s - s_m) / v                          # dokładny czas dojścia do miny
            lat, lon = punkt_roboczy(s_m)
            if robot == "unitree":
                events.append({"type": "detection", "t": czas_iso(start, t_m), "lat": lat, "lon": lon})
                # Pauza: robot cofa się ok. 1 m (dalej przodem do miny) i czeka, aż saper zdalnie
                # zniszczy minę na miejscu
                k_m = kurs(s_m)
                for k in range(1, config.PAUZA_PRZY_DETEKCJI_S // dt + 1):
                    zapisz_punkt(t_m + k * dt, s_m - 1.0, k_m, s_m)
                events.append({"type": "neutralization", "t": czas_iso(start, t_m + config.PAUZA_PRZY_DETEKCJI_S - 30),
                               "lat": lat, "lon": lon, "side": strona_zrzutu(s_m)})
                t += config.PAUZA_PRZY_DETEKCJI_S
            else:
                # walec: mina naciskowa wybucha pod walcem = niszczenie na miejscu (bez ładunku)
                events.append({"type": "neutralization", "t": czas_iso(start, t_m), "lat": lat, "lon": lon})
            i_miny += 1

        zapisz_punkt(t, s, kurs(s), s)
        if s >= dlugosc:
            break
        s = min(s + v * dt, dlugosc)
        t += dt

    return {"run_id": run_id, "robot": robot, "field_id": pole["field_id"], "trace": trace, "events": events}


def zapisz(przejazd, plik):
    """Zapis czytelny dla człowieka: jeden punkt śladu w jednej linii."""
    linie = ["{",
             f' "run_id": {json.dumps(przejazd["run_id"])},',
             f' "robot": {json.dumps(przejazd["robot"])},',
             f' "field_id": {json.dumps(przejazd["field_id"])},',
             ' "trace": [']
    linie.append(",\n".join("  " + json.dumps(p) for p in przejazd["trace"]))
    linie.append(" ],")
    linie.append(' "events": [')
    linie.append(",\n".join("  " + json.dumps(z) for z in przejazd["events"]))
    linie.append(" ]")
    linie.append("}")
    plik.write_text("\n".join(linie) + "\n", encoding="utf-8")


def main():
    rng = np.random.default_rng(config.LOSOWOSC)
    config.PRZEJAZDY_PRZYKLADY.mkdir(parents=True, exist_ok=True)
    start = datetime.fromisoformat(config.PRZEJAZD_START.replace("Z", "+00:00"))

    for nr, (pole, (robot, _, zaminowane, zagluszanie, opis)) in enumerate(zip(wybierz_pola(rng), SCENARIUSZE), 1):
        run_id = f"run-gen-{nr:03d}"
        przejazd = symuluj_przejazd(run_id, robot, pole, zaminowane, zagluszanie,
                                    start + timedelta(hours=nr - 1), rng)
        plik = config.PRZEJAZDY_PRZYKLADY / f"{run_id}.json"
        zapisz(przejazd, plik)
        print(f"{run_id}  {robot:8s} {pole['field_id']}  {len(przejazd['trace']):5d} punktów  "
              f"{len(przejazd['events'])} zdarzeń  - {opis}")
    print(f"Zapisano w {config.PRZEJAZDY_PRZYKLADY}")


if __name__ == "__main__":
    main()
