"""
krok4_nauka_z_przejazdow.py - DOMKNIĘCIE PĘTLI: model uczy się na plikach przejazdów z bazy.

W krok3 "przejazdy" były symulowane: robot zaglądał do (syntetycznego) klucza odpowiedzi.
Tutaj wyniki przychodzą z PLIKÓW PRZEJAZDÓW w bazie (od robotyka albo z generatora):
  - przejazd z detekcją lub neutralizacją  -> etykieta 1 ("były miny"),
  - przejazd bez zdarzeń                   -> etykieta 0 ("nie znaleziono").
Wynik z pliku przejazdu ma pierwszeństwo przed wcześniejszą wiedzą o tym polu.

Uczciwie: 0 z walca znaczy tylko "brak min przeciwpiechotnych naciskowych", a nie "pole czyste".
W demo to wystarcza do pokazania mechanizmu; w pilotażu etykieta powinna mówić, czym pole sprawdzono.

Wynik: w wyniki/priorytety.json dla każdego pola dochodzą "ryzyko_przejazdy" i "priorytet_przejazdy"
(trzeci widok mapy w dashboardzie: "Po przejazdach").

Uruchomienie (z folderu cleartrace/):  ..\\.venv\\Scripts\\python krok4_nauka_z_przejazdow.py
Dashboard robi to samo po kliknięciu "Wczytaj nowe pliki".
"""

import json
from datetime import datetime, timezone

import numpy as np

import baza
import config
import wspolne
from krok3_petla_uczenia import naucz, ryzyko


def naucz_z_przejazdow():
    """Uczy model na: polach sprawdzonych w pętli (krok3) + wynikach przejazdów z bazy. Zwraca opis zmian."""
    pola = wspolne.wczytaj_pola()
    with open(config.PRIORYTETY_JSON, encoding="utf-8") as f:
        priorytety = json.load(f)
    po_id = {p["field_id"]: p for p in priorytety["pola"]}

    X = np.array([[p[c] for c in config.CECHY] for p in pola], dtype=float)
    indeks = {p["field_id"]: i for i, p in enumerate(pola)}

    # 1) Wiedza z pętli uczenia (krok3): pola, które "sprawdziły roboty" w symulacji
    etykiety = {p["field_id"]: int(p["_PRAWDA_zaminowane"]) for p in pola
                if po_id[p["field_id"]]["sprawdzone_w_rundzie"] is not None}
    # 2) Wyniki z plików przejazdów w bazie (mają pierwszeństwo)
    b = baza.polacz()
    z_przejazdow = baza.etykiety_z_przejazdow(b)
    b.close()
    etykiety.update(z_przejazdow)

    znane = [indeks[f] for f in etykiety]
    y = np.zeros(len(pola), dtype=int)
    for f, e in etykiety.items():
        y[indeks[f]] = e
    model = naucz(X, y, znane, config.LOSOWOSC)
    nowe = ryzyko(model, X)

    prog = config.PROG_WYSOKIEGO_PRIORYTETU
    zmienione = 0
    for p in pola:
        wpis = po_id[p["field_id"]]
        r = float(nowe[indeks[p["field_id"]]])
        wpis["ryzyko_przejazdy"] = round(r, 3)
        wpis["priorytet_przejazdy"] = "wysoki" if r >= prog else "niski"
        zmienione += wpis["priorytet_przejazdy"] != wpis["priorytet_po"]
    opis = {
        "kiedy": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pol_z_przejazdow": len(z_przejazdow),
        "w_tym_z_minami": int(sum(z_przejazdow.values())),
        "pol_znanych_razem": len(etykiety),
        "zmienionych_priorytetow": int(zmienione),
        "wysoki_priorytet": int(sum(p["priorytet_przejazdy"] == "wysoki" for p in priorytety["pola"])),
    }
    priorytety["nauka_z_przejazdow"] = opis
    with open(config.PRIORYTETY_JSON, "w", encoding="utf-8") as f:
        json.dump(priorytety, f, ensure_ascii=False, indent=1)
    return opis


def main():
    o = naucz_z_przejazdow()
    print(f"Pola z plików przejazdów: {o['pol_z_przejazdow']} (z minami: {o['w_tym_z_minami']}); "
          f"model zna razem {o['pol_znanych_razem']} pól")
    print(f"Zmienione priorytety względem mapy 'Po nauce': {o['zmienionych_priorytetow']}; "
          f"wysoki priorytet teraz: {o['wysoki_priorytet']} działek")


if __name__ == "__main__":
    main()
