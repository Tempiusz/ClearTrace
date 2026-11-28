"""
baza.py - baza danych centrum ClearTrace (SQLite = cała baza w jednym pliku, bez serwera).

Tabele:
  pola       - działki: kształt, cechy z satelity, priorytet przed/po nauce, przydzielony robot
  przejazdy  - jeden wiersz na plik przejazdu: robot, pole, czas, ślad, skrót SHA-256, status OSNMA
  zdarzenia  - detekcje i neutralizacje z przejazdów (typ, czas, pozycja)

Najważniejsza funkcja: wczytaj_przejazd(plik) - czyta plik przejazdu od robotyka
(format uzgodniony, patrz FORMATY.md), sprawdza go i zapisuje do bazy.

Skrót SHA-256 to "odcisk palca" pliku: liczymy go z DOKŁADNIE tych bajtów, które przyszły.
Zmiana choćby jednego znaku daje zupełnie inny skrót, więc w certyfikacie widać,
czy ktoś nie poprawiał danych po przejeździe.

Uruchomienie (z folderu cleartrace/):
  ..\\.venv\\Scripts\\python baza.py                 -> tworzy bazę, wczytuje pola i WSZYSTKIE pliki z przejazdy/
  ..\\.venv\\Scripts\\python baza.py plik.json       -> wczytuje jeden plik przejazdu
  ..\\.venv\\Scripts\\python baza.py --od-nowa       -> kasuje bazę i buduje ją od zera
"""

import argparse
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone

import config

ROBOTY = {"walec", "unitree"}
TYPY_ZDARZEN = {"detection", "neutralization"}

SCHEMAT = """
CREATE TABLE IF NOT EXISTS pola (
    field_id         TEXT PRIMARY KEY,
    wielokat_latlon  TEXT NOT NULL,      -- JSON: [[lat, lon], ...]
    powierzchnia_ha  REAL,
    ndvi_zmiana      REAL,
    dnbr             REAL,
    nachylenie       REAL,
    ryzyko_przed     REAL,               -- prawdopodobieństwo wg modelu przed nauką (0-1)
    ryzyko_po        REAL,               -- ... i po nauce
    priorytet_przed  TEXT,               -- 'wysoki' / 'niski'
    priorytet_po     TEXT,
    robot            TEXT                -- przydział wg mapy PO: 'unitree' / 'walec'
);

CREATE TABLE IF NOT EXISTS przejazdy (
    run_id           TEXT PRIMARY KEY,
    field_id         TEXT NOT NULL REFERENCES pola(field_id),
    robot            TEXT NOT NULL CHECK (robot IN ('walec', 'unitree')),
    start            TEXT,               -- czas pierwszego punktu śladu (UTC)
    koniec           TEXT,               -- czas ostatniego punktu
    liczba_punktow   INTEGER,
    punkty_osnma     INTEGER,            -- ile punktów ma osnma = true
    osnma_ok         INTEGER,            -- 1 = WSZYSTKIE punkty uwierzytelnione przez Galileo
    dlugosc_m        REAL,
    sha256           TEXT NOT NULL,      -- skrót pliku przejazdu
    plik             TEXT,               -- skąd wczytano
    slad             TEXT NOT NULL,      -- JSON: lista punktów trace (jak w pliku)
    wczytano         TEXT                -- kiedy plik trafił do centrum danych
);

CREATE TABLE IF NOT EXISTS zdarzenia (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id           TEXT NOT NULL REFERENCES przejazdy(run_id) ON DELETE CASCADE,
    typ              TEXT NOT NULL CHECK (typ IN ('detection', 'neutralization')),
    t                TEXT NOT NULL,
    lat              REAL NOT NULL,
    lon              REAL NOT NULL,
    dodatkowe        TEXT                -- JSON z ewentualnymi dodatkowymi polami zdarzenia
);

CREATE INDEX IF NOT EXISTS idx_przejazdy_pole ON przejazdy(field_id);
CREATE INDEX IF NOT EXISTS idx_zdarzenia_run ON zdarzenia(run_id);
"""


# ---------------------------------------------------------------------------
# Połączenie i pola
# ---------------------------------------------------------------------------
def polacz(od_nowa=False):
    """Otwiera bazę (tworzy plik i tabele, jeśli ich nie ma)."""
    config.BAZA.parent.mkdir(parents=True, exist_ok=True)
    if od_nowa and config.BAZA.exists():
        config.BAZA.unlink()
    baza = sqlite3.connect(config.BAZA)
    baza.row_factory = sqlite3.Row            # wiersze jak słowniki: wiersz["field_id"]
    baza.execute("PRAGMA foreign_keys = ON")  # pilnuje, żeby przejazd dotyczył istniejącego pola
    baza.executescript(SCHEMAT)
    return baza


def zaladuj_pola(baza):
    """Wpisuje (albo odświeża) działki z wyniki/pola.json i wyniki/priorytety.json. Bez klucza odpowiedzi!"""
    with open(config.POLA_JSON, encoding="utf-8") as f:
        pola = json.load(f)["pola"]
    priorytety = {}
    if config.PRIORYTETY_JSON.exists():
        with open(config.PRIORYTETY_JSON, encoding="utf-8") as f:
            priorytety = {p["field_id"]: p for p in json.load(f)["pola"]}
    with baza:   # transakcja: albo wszystko, albo nic
        for p in pola:
            pr = priorytety.get(p["field_id"], {})
            baza.execute(
                """INSERT INTO pola VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(field_id) DO UPDATE SET
                     wielokat_latlon=excluded.wielokat_latlon, powierzchnia_ha=excluded.powierzchnia_ha,
                     ndvi_zmiana=excluded.ndvi_zmiana, dnbr=excluded.dnbr, nachylenie=excluded.nachylenie,
                     ryzyko_przed=excluded.ryzyko_przed, ryzyko_po=excluded.ryzyko_po,
                     priorytet_przed=excluded.priorytet_przed, priorytet_po=excluded.priorytet_po,
                     robot=excluded.robot""",
                (p["field_id"], json.dumps(p["wielokat_latlon"]), p.get("powierzchnia_ha"),
                 p["ndvi_zmiana"], p["dnbr"], p["nachylenie"],
                 pr.get("ryzyko_przed"), pr.get("ryzyko_po"), pr.get("priorytet_przed"),
                 pr.get("priorytet_po"), pr.get("robot")),
            )
    return len(pola)


# ---------------------------------------------------------------------------
# Sprawdzanie pliku przejazdu
# ---------------------------------------------------------------------------
def _czas(tekst):
    """Zamienia '2026-11-29T10:00:00Z' na datę; rzuca błąd, jeśli format jest zły."""
    return datetime.fromisoformat(tekst.replace("Z", "+00:00"))


def sprawdz_przejazd(dane):
    """Sprawdza, czy plik ma uzgodniony format. Zwraca listę problemów (pusta = OK)."""
    bledy = []
    for klucz in ("run_id", "robot", "field_id", "trace", "events"):
        if klucz not in dane:
            bledy.append(f"brak pola '{klucz}'")
    if bledy:
        return bledy
    if dane["robot"] not in ROBOTY:
        bledy.append(f"robot = '{dane['robot']}', a powinno być 'walec' albo 'unitree'")
    if not isinstance(dane["trace"], list) or not dane["trace"]:
        bledy.append("trace musi być niepustą listą punktów")
    else:
        for i, p in enumerate(dane["trace"]):
            try:
                _czas(p["t"])
                float(p["lat"]), float(p["lon"])
                if not isinstance(p["osnma"], bool):
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                bledy.append(f"trace[{i}]: potrzebne t (czas ISO), lat, lon, osnma (true/false)")
                break
            # "hdg" (kurs w stopniach) jest opcjonalne, ale jeśli jest, musi być liczbą 0-360
            if "hdg" in p and not (isinstance(p["hdg"], (int, float)) and 0 <= p["hdg"] <= 360):
                bledy.append(f"trace[{i}]: hdg musi być liczbą od 0 do 360 (kurs od północy)")
                break
    for i, z in enumerate(dane["events"]):
        try:
            if z["type"] not in TYPY_ZDARZEN:
                bledy.append(f"events[{i}]: type = '{z['type']}', a powinno być 'detection' albo 'neutralization'")
            _czas(z["t"])
            float(z["lat"]), float(z["lon"])
        except (KeyError, TypeError, ValueError):
            bledy.append(f"events[{i}]: potrzebne type, t (czas ISO), lat, lon")
            continue
        # "side" (strona, po której leży ładunek) jest opcjonalne; jeśli jest: "left" albo "right"
        if "side" in z and z["side"] not in ("left", "right"):
            bledy.append(f"events[{i}]: side = '{z['side']}', a powinno być 'left' albo 'right'")
    return bledy


def dlugosc_sladu_m(slad):
    """Długość śladu w metrach (suma odcinków między kolejnymi punktami; przybliżenie płaskie)."""
    suma = 0.0
    for a, b in zip(slad, slad[1:]):
        dy = (b["lat"] - a["lat"]) * 111_320
        dx = (b["lon"] - a["lon"]) * 111_320 * math.cos(math.radians(a["lat"]))
        suma += math.hypot(dx, dy)
    return suma


# ---------------------------------------------------------------------------
# Wczytanie przejazdu do bazy
# ---------------------------------------------------------------------------
def wczytaj_przejazd(baza, plik, nadpisz=False):
    """
    Wczytuje JEDEN plik przejazdu do bazy. Zwraca opis tego, co się stało.
      - ten sam run_id i ten sam skrót -> pomijamy (plik już jest w bazie),
      - ten sam run_id, ale INNY skrót -> błąd (ktoś zmienił plik?), chyba że nadpisz=True.
    """
    bajty = plik.read_bytes()
    skrot = hashlib.sha256(bajty).hexdigest()          # odcisk palca pliku
    dane = json.loads(bajty.decode("utf-8"))

    bledy = sprawdz_przejazd(dane)
    if bledy:
        raise ValueError(f"{plik.name}: zły format pliku przejazdu: " + "; ".join(bledy))

    run_id = dane["run_id"]
    if baza.execute("SELECT 1 FROM pola WHERE field_id = ?", (dane["field_id"],)).fetchone() is None:
        raise ValueError(f"{plik.name}: nieznane pole '{dane['field_id']}' (najpierw wczytaj pola)")
    stary = baza.execute("SELECT sha256 FROM przejazdy WHERE run_id = ?", (run_id,)).fetchone()
    if stary is not None:
        if stary["sha256"] == skrot:
            return f"{run_id}: już w bazie (ten sam skrót)"
        if not nadpisz:
            raise ValueError(f"{run_id}: w bazie jest już przejazd o tym run_id z INNYM skrótem SHA-256 - "
                             "plik został zmieniony? Użyj --nadpisz, jeśli to zamierzone.")

    slad = dane["trace"]
    punkty_osnma = sum(1 for p in slad if p["osnma"])
    with baza:   # transakcja
        baza.execute("DELETE FROM przejazdy WHERE run_id = ?", (run_id,))   # przy nadpisaniu (zdarzenia kaskadowo)
        baza.execute(
            "INSERT INTO przejazdy VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, dane["field_id"], dane["robot"], slad[0]["t"], slad[-1]["t"], len(slad),
             punkty_osnma, int(punkty_osnma == len(slad)), round(dlugosc_sladu_m(slad), 1), skrot,
             str(plik.relative_to(config.KATALOG) if plik.is_relative_to(config.KATALOG) else plik),
             json.dumps(slad), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
        )
        for z in dane["events"]:
            dodatkowe = {k: v for k, v in z.items() if k not in ("type", "t", "lat", "lon")}
            baza.execute(
                "INSERT INTO zdarzenia (run_id, typ, t, lat, lon, dodatkowe) VALUES (?,?,?,?,?,?)",
                (run_id, z["type"], z["t"], z["lat"], z["lon"], json.dumps(dodatkowe) if dodatkowe else None),
            )
    osnma = "OSNMA OK" if punkty_osnma == len(slad) else f"OSNMA {punkty_osnma}/{len(slad)} punktów"
    return (f"{run_id}: wczytano ({dane['robot']}, {dane['field_id']}, {len(slad)} punktów, "
            f"{len(dane['events'])} zdarzeń, {osnma}, sha256 {skrot[:12]}...)")


def wczytaj_wszystkie(baza, nadpisz=False):
    """Wczytuje wszystkie pliki *.json z folderu przejazdy/ (razem z podfolderami)."""
    wyniki = []
    for plik in sorted(config.PRZEJAZDY.rglob("*.json")):
        try:
            wyniki.append(wczytaj_przejazd(baza, plik, nadpisz))
        except ValueError as blad:
            wyniki.append(f"BŁĄD {blad}")
    return wyniki


# ---------------------------------------------------------------------------
# Odczyt (dla dashboardu i pętli uczenia)
# ---------------------------------------------------------------------------
def etykiety_z_przejazdow(baza):
    """
    Etykiety, które przejazdy zwracają do modelu: pole -> 1 (były miny: detekcja albo neutralizacja)
    albo 0 (przejazd bez zdarzeń). To jest "wynik wraca do centrum danych".

    UWAGA: 0 NIE znaczy "pole czyste". Walec sprawdza tylko miny przeciwpiechotne naciskowe
    (min przeciwpancernych nie odpala ani nie wykrywa), a wykrywacz słabo widzi miny plastikowe.
    """
    wiersze = baza.execute(
        """SELECT p.field_id, COUNT(z.id) AS zdarzen
           FROM przejazdy p LEFT JOIN zdarzenia z ON z.run_id = p.run_id
           GROUP BY p.field_id"""
    ).fetchall()
    return {w["field_id"]: int(w["zdarzen"] > 0) for w in wiersze}


def podsumowanie(baza):
    """Krótka tabela przejazdów do wypisania na ekran."""
    return baza.execute(
        """SELECT p.run_id, p.robot, p.field_id, p.start, p.liczba_punktow, p.osnma_ok, p.dlugosc_m,
                  substr(p.sha256, 1, 12) AS sha,
                  SUM(z.typ = 'detection') AS detekcje, SUM(z.typ = 'neutralization') AS neutralizacje
           FROM przejazdy p LEFT JOIN zdarzenia z ON z.run_id = p.run_id
           GROUP BY p.run_id ORDER BY p.run_id"""
    ).fetchall()


def main():
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Baza danych ClearTrace")
    parser.add_argument("pliki", nargs="*", help="pliki przejazdów (bez tego: wszystkie z przejazdy/)")
    parser.add_argument("--od-nowa", action="store_true", help="skasuj bazę i zbuduj od zera")
    parser.add_argument("--nadpisz", action="store_true", help="pozwól podmienić przejazd o tym samym run_id")
    args = parser.parse_args()

    baza = polacz(od_nowa=args.od_nowa)
    print(f"Baza: {config.BAZA}")
    print(f"Pola: {zaladuj_pola(baza)} działek")
    if args.pliki:
        for p in args.pliki:
            try:
                print(" ", wczytaj_przejazd(baza, Path(p).resolve(), args.nadpisz))
            except ValueError as blad:
                print("  BŁĄD", blad)
    else:
        for linia in wczytaj_wszystkie(baza, args.nadpisz):
            print(" ", linia)

    print("\nrun_id        robot    pole        start                 punktów  OSNMA  długość  det. neutr.  sha256")
    for w in podsumowanie(baza):
        print(f"{w['run_id']:13s} {w['robot']:8s} {w['field_id']:11s} {w['start']}  {w['liczba_punktow']:6d}   "
              f"{'TAK' if w['osnma_ok'] else 'NIE':4s}  {w['dlugosc_m']:6.0f} m  {w['detekcje'] or 0:3d}  "
              f"{w['neutralizacje'] or 0:4d}     {w['sha']}...")
    baza.close()


if __name__ == "__main__":
    main()
