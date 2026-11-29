"""
generator_przejazdow.py - PRZYKŁADOWE (symulowane) pliki przejazdów, żeby nie czekać na robotyka.

Format pliku: uzgodniony z robotykiem, wersja 2 (FORMATY.md, dokument Gosi rozdz. 2):
  {"run_id", "robot", "field_id",
   "trace":  [{t, lat, lon, osnma, hdg}],          <- pozycja ANTENY GNSS + kurs (stopnie od północy)
   "events": [{type, t, lat, lon[, side]}]}         <- type: detection / marking / triggered (format v3)

Jak powstaje przejazd:
  1. Bierzemy trasę "kosiarki" po CAŁYM polu (trasa_pokrycia.py): ścieżki co 0,90 m (walec)
     albo co 0,25 m (Go2). Trasa opisuje, którędy ma iść WALEC / CEWKA (punkt roboczy).
  2. Robot jedzie po niej ze swoją prędkością i co ok. 25 m trasy zapisuje pozycję ANTENY GNSS, która jest
     za punktem roboczym (walec 1,77 m, cewka 0,93 m), oraz kurs "hdg". Błąd pozycji ok. 10 cm (Galileo HAS).
     Pas, który robot naprawdę sprawdził, przelicza z tego centrum danych (wspolne.slad_roboczy).
  3. Jeśli pole jest "zaminowane" w SYNTETYCZNYM kluczu odpowiedzi, losujemy 1-4 miny na trasie:
       Unitree: cewka nad miną -> "detection" (pozycja środka cewki) -> robot staje, znaczy miejsce
                sprayem i chorągiewką -> "marking" (pozycja miny + "side": po której stronie stoi chorągiewka),
                cofa się o ok. 1 m i jedzie dalej. Minę neutralizuje później certyfikowany saper.
       walec:   mina przeciwpiechotna naciskowa odpala pod walcem -> "triggered" -> jedzie dalej.
  4. Scenariusz z zagłuszaniem GNSS: w środku przejazdu punkty mają osnma = false
     (pozycja z odometrii, nieuwierzytelniona) - wtedy certyfikat nie będzie zielony.

Wszystko tu jest SYMULACJĄ. Miny są zmyślone (klucz odpowiedzi), przejazdy też.

Uruchomienie (z folderu cleartrace/):
  ..\\.venv\\Scripts\\python generator_przejazdow.py     -> 20 przykładowych przejazdów w przejazdy/przyklady/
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

# Scenariusze: (robot, typ obszaru w IMSMA, czy pole zaminowane w kluczu, zagłuszanie GNSS, opis).
# Dwa roboty, dwa zadania:
#   CHA (potwierdzony, wysokie zagrożenie) -> Go2 z wykrywaczem i GPR dokładnie bada pole i oznacza każdą minę,
#   SHA (podejrzany, niskie zagrożenie)    -> walec potwierdza: mina naciskowa odpala = obszar potwierdzony (do Go2),
#                                            nic nie odpaliło = dowód do zwolnienia terenu (miny przeciwpiechotne).
# 20 przejazdów w wycinku aplikacji (config.OBSZAR_APLIKACJI), każdy po całym polu.
GO2_CHA = ("unitree", "CHA", None, False, "Go2 na obszarze CHA - dokładne badanie, oznacza miny")
WALEC_SHA = ("walec", "SHA", False, False, "walec na obszarze SHA - nic nie odpaliło (dowód do zwolnienia)")
WALEC_SHA_ODPALENIE = ("walec", "SHA", True, False, "walec na obszarze SHA - mina odpala, obszar potwierdzony -> Go2")
WALEC_SHA_ZAGLUSZANIE = ("walec", "SHA", False, True, "walec na obszarze SHA - zagłuszanie GNSS w połowie przejazdu")
SCENARIUSZE = [GO2_CHA] * 4 + [WALEC_SHA] * 12 + [WALEC_SHA_ODPALENIE] * 3 + [WALEC_SHA_ZAGLUSZANIE]
MAKS_HA = {"unitree": 6.0, "walec": 4.0}    # Go2 bierze najmniejsze pola CHA: całe pokrycie to i tak >100 h jazdy


def czas_iso(start, sekundy):
    """Czas startu + sekundy -> tekst '2026-11-29T10:03:12Z'."""
    return (start + timedelta(seconds=round(sekundy))).strftime("%Y-%m-%dT%H:%M:%SZ")


def wybierz_pola(rng):
    """Dla każdego scenariusza wybiera inne pole z wycinka aplikacji o danym typie obszaru w IMSMA.
    Go2: najmniejsze pola CHA (miny zawsze, bo obszar jest potwierdzony). Walec: losowe pola SHA."""
    pola = {p["field_id"]: p for p in wspolne.wczytaj_pola() if wspolne.w_obszarze_aplikacji(p)}
    zajete = set()
    wybor = []
    for robot, typ, zaminowane, _, _ in SCENARIUSZE:
        kandydaci = [f for f, p in pola.items()
                     if (wspolne.obszar_imsma(f) or {}).get("typ") == typ and f not in zajete
                     and (zaminowane is None or p["_PRAWDA_zaminowane"] == zaminowane)
                     and p.get("powierzchnia_ha", 9) <= MAKS_HA[robot]]
        if not kandydaci:
            raise RuntimeError(f"Brak pola dla scenariusza {robot}/{typ}/zaminowane={zaminowane}")
        field_id = (min(kandydaci, key=lambda f: pola[f]["powierzchnia_ha"]) if robot == "unitree"
                    else str(rng.choice(kandydaci)))
        zajete.add(field_id)
        wybor.append(pola[field_id])
    return wybor


def symuluj_przejazd(run_id, robot, pole, zaminowane, zagluszanie, start, rng):
    """Zwraca słownik w formacie pliku przejazdu (trace = antena + hdg, events)."""
    parametry = config.ROBOTY[robot]
    v = parametry["predkosc_m_s"]
    dt = config.PRZEJAZD_KROK_M / v                 # co tyle sekund zapisujemy punkt śladu
    d_anteny = parametry["antena_do_punktu_m"]      # o tyle antena jest ZA walcem / cewką

    # Trasa kosiarki po CAŁYM polu -> jedna łamana (ścieżki + zawroty między nimi).
    # Zapamiętujemy, na jakim odcinku trasy leży każda ścieżka (do strony chorągiewki).
    _, sciezki = trasa_kosiarki(pole["wielokat_m"], robot, None)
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
                # Pauza: robot znaczy miejsce (spray + chorągiewka po stronie sprawdzonego pasa)
                # i cofa się ok. 1 m. Minę neutralizuje później saper - nie robot.
                k_m = kurs(s_m)
                for k in range(1, int(config.PAUZA_PRZY_DETEKCJI_S // dt) + 1):
                    zapisz_punkt(t_m + k * dt, s_m - 1.0, k_m, s_m)
                events.append({"type": "marking", "t": czas_iso(start, t_m + 20),
                               "lat": lat, "lon": lon, "side": strona_zrzutu(s_m)})
                t += config.PAUZA_PRZY_DETEKCJI_S
            else:
                # walec: mina naciskowa odpala pod walcem
                events.append({"type": "triggered", "t": czas_iso(start, t_m), "lat": lat, "lon": lon})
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
    for stary in config.PRZEJAZDY_PRZYKLADY.glob("run-gen-*.json"):
        stary.unlink()
    start = datetime.fromisoformat(config.PRZEJAZD_START.replace("Z", "+00:00"))

    for nr, (pole, (robot, _, zaminowane, zagluszanie, opis)) in enumerate(zip(wybierz_pola(rng), SCENARIUSZE), 1):
        zaminowane = True if zaminowane is None else zaminowane          # CHA: obszar potwierdzony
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
