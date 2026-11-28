"""
trasa_pokrycia.py - trasa "kosiarki" (boustrophedon) po polu, dla robotyka (Isaac Sim).

To jest PLAN przejazdu (którędy robot ma jechać), a nie zapis przejazdu.
Kolejność w zespole: trasa (ja) -> przejazd w symulacji (robotyk) -> plik przejazdu -> baza (ja).

Jak powstaje trasa:
  1. Bierzemy wielokąt pola (w metrach). Opcjonalnie tylko kwadratowy fragment, np. 30 x 30 m
     ze środka pola - całe pole 300 x 300 m to setki godzin pracy Unitree.
  2. Obracamy pole tak, żeby jego dłuższy bok był poziomy - wtedy ścieżki są długie, a zawrotów mało.
  3. Kładziemy poziome ścieżki co "odstęp ścieżek" (szerokość pasa minus zakładka, dane od Gosi).
     Pierwsza ścieżka leży pół pasa od brzegu, żeby pas zaczynał się równo z brzegiem pola.
  4. Ścieżki jedziemy na zmianę w prawo i w lewo (jak kosiarka), potem obracamy wszystko z powrotem.
  5. Unitree: dla każdej ścieżki podajemy stronę zrzutu ładunku ("left"/"right") - zawsze tę,
     po której leży już sprawdzony pas (poprzednia ścieżka albo teren poza polem).

Punkty trasy to PUNKT ROBOCZY (środek walca / środek cewki), nie antena GNSS.
Antena jest za punktem roboczym o 'antena_do_punktu_m' metrów (config.py) - przelicza robotyk.

Uruchomienie:
  ..\\.venv\\Scripts\\python trasa_pokrycia.py
      -> dwie trasy demo z priorytety.json (fragmenty 30 x 30 m):
         najbardziej ryzykowne pole dla Unitree i najbezpieczniejsze dla walca
  ..\\.venv\\Scripts\\python trasa_pokrycia.py --pole izium-017 --robot unitree
  ..\\.venv\\Scripts\\python trasa_pokrycia.py --pole izium-017 --robot walec --cale-pole
"""

import argparse
import json
import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, Polygon, box

import config
import wspolne


# ---------------------------------------------------------------------------
# Geometria
# ---------------------------------------------------------------------------
def kat_dluzszego_boku(obszar):
    """Kąt (w stopniach) dłuższego boku najmniejszego prostokąta, w który mieści się pole."""
    prostokat = obszar.minimum_rotated_rectangle
    rogi = list(prostokat.exterior.coords)
    boki = [(rogi[i], rogi[i + 1]) for i in range(4)]
    (x1, y1), (x2, y2) = max(boki, key=lambda b: math.dist(b[0], b[1]))
    return math.degrees(math.atan2(y2 - y1, x2 - x1))


def kurs_od_polnocy(x1, y1, x2, y2):
    """Kurs ψ w stopniach: 0 = północ, 90 = wschód (zgodnie z ruchem wskazówek zegara), jak u Gosi."""
    return round(math.degrees(math.atan2(x2 - x1, y2 - y1)) % 360, 1)


def odcinki(geometria):
    """Zamienia wynik przecięcia (linia albo kilka linii) na listę odcinków [(x1,y1),(x2,y2)]."""
    if geometria.is_empty:
        return []
    if isinstance(geometria, LineString):
        geometria = [geometria]
    elif isinstance(geometria, MultiLineString):
        geometria = list(geometria.geoms)
    else:  # np. GeometryCollection z pojedynczymi punktami - bierzemy tylko linie
        geometria = [g for g in getattr(geometria, "geoms", []) if isinstance(g, LineString)]
    wynik = []
    for linia in geometria:
        (xa, ya), (xb, yb) = linia.coords[0], linia.coords[-1]
        if math.dist((xa, ya), (xb, yb)) > 0.05:          # pomijamy okruchy krótsze niż 5 cm
            wynik.append(sorted([(xa, ya), (xb, yb)]))   # posortowane: od lewej do prawej
    return sorted(wynik)


def trasa_kosiarki(wielokat_m, robot, fragment_m=None):
    """
    Liczy trasę pokrycia. Zwraca: (obszar, lista ścieżek).
    Każda ścieżka: start, koniec (x, y w metrach UTM) i strona zrzutu ładunku.
    """
    parametry = config.ROBOTY[robot]
    pas = parametry["szerokosc_pasa_m"]
    odstep = parametry["odstep_sciezek_m"]

    obszar = Polygon(wielokat_m)
    if fragment_m:
        # Kwadrat fragment_m x fragment_m wokół środka pola, przycięty do granic pola
        c = obszar.representative_point()   # punkt na pewno wewnątrz pola
        kwadrat = box(c.x - fragment_m / 2, c.y - fragment_m / 2, c.x + fragment_m / 2, c.y + fragment_m / 2)
        obszar = obszar.intersection(kwadrat)

    # Obracamy pole: dłuższy bok poziomo
    kat = kat_dluzszego_boku(obszar)
    srodek = obszar.centroid
    obrocony = affinity.rotate(obszar, -kat, origin=srodek)
    minx, miny, maxx, maxy = obrocony.bounds

    # Wysokości (y) kolejnych ścieżek: pół pasa od dolnego brzegu, potem co 'odstep',
    # ostatnia dosunięta tak, żeby pas kończył się równo z górnym brzegiem.
    wysokosci = []
    y = miny + pas / 2
    while y < maxy - pas / 2:
        wysokosci.append(y)
        y += odstep
    wysokosci.append(max(miny + pas / 2, maxy - pas / 2))

    sciezki = []
    for nr, y in enumerate(wysokosci):
        linia = LineString([(minx - 1, y), (maxx + 1, y)])
        kawalki = odcinki(obrocony.intersection(linia))
        w_prawo = nr % 2 == 0                      # parzyste: w prawo (+x), nieparzyste: w lewo
        if not w_prawo:
            kawalki = [list(reversed(k)) for k in reversed(kawalki)]
        for start, koniec in kawalki:
            # Poprzedni (sprawdzony) pas leży "niżej" (-y). Jadąc w prawo, -y jest po prawej stronie robota.
            strona = "right" if w_prawo else "left"
            # Obrót z powrotem do prawdziwych współrzędnych
            s = affinity.rotate(LineString([start, koniec]), kat, origin=srodek).coords
            sciezki.append({"start": s[0], "koniec": s[1], "strona_zrzutu": strona})
    return obszar, sciezki


# ---------------------------------------------------------------------------
# Zapis dla robotyka
# ---------------------------------------------------------------------------
def opis_trasy(pole, robot, obszar, sciezki, fragment_m):
    """Buduje słownik JSON z trasą: punkty w metrach lokalnych, UTM i lat/lon + statystyki."""
    parametry = config.ROBOTY[robot]
    x0, y0 = obszar.bounds[0], obszar.bounds[1]    # lewy dolny róg obszaru = początek układu lokalnego

    def punkt(x, y):
        lat, lon = wspolne.metry_na_latlon(x, y)
        return {
            "x_lok_m": round(x - x0, 3), "y_lok_m": round(y - y0, 3),     # dla Isaac Sim (x = wschód, y = północ)
            "e_utm": round(x, 3), "n_utm": round(y, 3),
            "lat": round(lat, 7), "lon": round(lon, 7),
        }

    lista = []
    dlugosc_robocza = 0.0
    dlugosc_dojazdow = 0.0
    for i, s in enumerate(sciezki):
        (xa, ya), (xb, yb) = s["start"], s["koniec"]
        dlugosc_robocza += math.dist((xa, ya), (xb, yb))
        if i > 0:
            dlugosc_dojazdow += math.dist(sciezki[i - 1]["koniec"], (xa, ya))
        wpis = {
            "nr": i + 1,
            "start": punkt(xa, ya),
            "koniec": punkt(xb, yb),
            "kurs_stopnie": kurs_od_polnocy(xa, ya, xb, yb),
        }
        if robot == "unitree":
            wpis["strona_zrzutu"] = s["strona_zrzutu"]
        lista.append(wpis)

    predkosc = parametry["predkosc_m_s"]
    czas_h = (dlugosc_robocza + dlugosc_dojazdow) / predkosc / 3600
    calosc_m2 = Polygon(pole["wielokat_m"]).area
    wydajnosc_m2_h = parametry["odstep_sciezek_m"] * predkosc * 3600

    uwagi = [
        "Punkty to PUNKT ROBOCZY (środek walca / cewki). Antena GNSS jest "
        f"{parametry['antena_do_punktu_m']} m za nim, wzdłuż kursu.",
        "Kurs liczony od północy, zgodnie z ruchem wskazówek zegara.",
        "Ścieżki jedziemy po kolei; między końcem jednej a startem następnej robot zawraca.",
    ]
    if robot == "walec":
        uwagi.append(f"Walec: zawracanie w pasie ok. {parametry['pas_zawracania_m']} m poza końcem ścieżki "
                     "(poza polem albo na już przejechanym terenie); wjazd zawsze walcem do przodu.")
    else:
        uwagi.append(f"Unitree: ładunek zrzucany {parametry['zrzut_w_bok_m']} m w bok od osi cewki, "
                     "po stronie 'strona_zrzutu' (tam leży już sprawdzony pas).")

    return {
        "field_id": pole["field_id"],
        "robot": robot,
        "fragment_m": fragment_m,                    # None = całe pole
        "uklad_utm": config.UKLAD_METRYCZNY,
        "poczatek_lokalny_utm": [round(x0, 3), round(y0, 3)],
        "szerokosc_pasa_m": parametry["szerokosc_pasa_m"],
        "odstep_sciezek_m": parametry["odstep_sciezek_m"],
        "predkosc_m_s": predkosc,
        "liczba_sciezek": len(lista),
        "powierzchnia_m2": round(obszar.area, 1),
        "dlugosc_m": round(dlugosc_robocza + dlugosc_dojazdow, 1),
        "czas_h": round(czas_h, 2),
        "czas_calego_pola_h_szacunek": round(calosc_m2 / wydajnosc_m2_h, 1),
        "uwagi": uwagi,
        "obszar_latlon": wspolne.wielokat_m_na_latlon(list(obszar.exterior.coords)),
        "sciezki": lista,
    }


def rysuj_podglad(pole, obszar, sciezki, robot, plik):
    """Mały obrazek kontrolny: granica obszaru i ścieżki."""
    fig, ax = plt.subplots(figsize=(6, 6), facecolor="#fcfcfb")
    x, y = obszar.exterior.xy
    x0, y0 = obszar.bounds[0], obszar.bounds[1]
    ax.fill([v - x0 for v in x], [v - y0 for v in y], color="#e1e0d9")
    xs, ys = [], []
    for s in sciezki:
        xs += [s["start"][0] - x0, s["koniec"][0] - x0]
        ys += [s["start"][1] - y0, s["koniec"][1] - y0]
    ax.plot(xs, ys, color="#2a78d6", linewidth=1)
    ax.plot(xs[0], ys[0], "o", color="#0ca30c", label="start")
    ax.plot(xs[-1], ys[-1], "s", color="#d03b3b", label="koniec")
    ax.set_aspect("equal")
    ax.set_xlabel("m (wschód)")
    ax.set_ylabel("m (północ)")
    ax.set_title(f"{pole['field_id']} - {robot}, {len(sciezki)} ścieżek", loc="left")
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(1.0, 1.0))   # legenda obok, nie na trasie
    fig.tight_layout()
    fig.savefig(plik, dpi=120, facecolor="#fcfcfb")
    plt.close(fig)


def zrob_trase(pole, robot, fragment_m):
    """Liczy trasę dla jednego pola i zapisuje wyniki/trasa_<pole>_<robot>[_fragment30m].json + .png."""
    obszar, sciezki = trasa_kosiarki(pole["wielokat_m"], robot, fragment_m)
    dane = opis_trasy(pole, robot, obszar, sciezki, fragment_m)
    przyrostek = f"_fragment{fragment_m}m" if fragment_m else ""
    nazwa = f"trasa_{pole['field_id']}_{robot}{przyrostek}"
    config.WYNIKI.mkdir(parents=True, exist_ok=True)
    with open(config.WYNIKI / f"{nazwa}.json", "w", encoding="utf-8") as f:
        json.dump(dane, f, ensure_ascii=False, indent=1)
    rysuj_podglad(pole, obszar, sciezki, robot, config.WYNIKI / f"{nazwa}.png")
    print(f"{nazwa}.json: {dane['liczba_sciezek']} ścieżek, {dane['dlugosc_m']} m, ok. {dane['czas_h']} h "
          f"(całe pole: ok. {dane['czas_calego_pola_h_szacunek']} h)")
    return dane


def main():
    parser = argparse.ArgumentParser(description="Trasa pokrycia (kosiarka) dla robotyka")
    parser.add_argument("--pole", help="field_id, np. izium-017 (bez tego: dwa pola demo z priorytety.json)")
    parser.add_argument("--robot", choices=["walec", "unitree"], help="bez tego: robot z priorytety.json")
    parser.add_argument("--fragment", type=float, default=config.FRAGMENT_DLA_SYMULACJI_M,
                        help="bok kwadratowego fragmentu w metrach (domyślnie z config.py)")
    parser.add_argument("--cale-pole", action="store_true", help="trasa po całym polu zamiast fragmentu")
    args = parser.parse_args()

    fragment = None if args.cale_pole else args.fragment
    if fragment is not None and float(fragment).is_integer():
        fragment = int(fragment)
    pola = {p["field_id"]: p for p in wspolne.wczytaj_pola()}
    with open(config.PRIORYTETY_JSON, encoding="utf-8") as f:
        priorytety = {p["field_id"]: p for p in json.load(f)["pola"]}

    if args.pole:
        robot = args.robot or priorytety[args.pole]["robot"]
        zrob_trase(pola[args.pole], robot, fragment)
    else:
        # Demo: najbardziej ryzykowne pole -> Unitree, najbezpieczniejsze -> walec (wg mapy PO)
        wg_ryzyka = sorted(priorytety.values(), key=lambda p: p["ryzyko_po"])
        zrob_trase(pola[wg_ryzyka[-1]["field_id"]], "unitree", fragment)
        zrob_trase(pola[wg_ryzyka[0]["field_id"]], "walec", fragment)


if __name__ == "__main__":
    main()
