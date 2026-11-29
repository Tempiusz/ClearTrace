"""
certyfikat_pdf.py - certyfikat działki jako PDF (jedna strona A4), z danych w bazie.

Treść jak w dashboardzie: status Galileo OSNMA, zakres sprawdzenia (walec: NIGDY "pole czyste"),
mapa pasa walca / cewki (przeliczonego z pozycji anteny), wykrycia i oznaczenia min, skrót SHA-256.

Uruchomienie (z folderu cleartrace/):
  ..\\.venv\\Scripts\\python certyfikat_pdf.py            -> PDF dla każdego przejazdu w bazie
  ..\\.venv\\Scripts\\python certyfikat_pdf.py run-gen-001
Wynik: wyniki/certyfikaty/certyfikat_<pole>_<run_id>.pdf
Dashboard używa funkcji certyfikat_pdf(run_id, jezyk) do przycisku "Pobierz certyfikat (PDF)";
jezyk = "pl" albo "en" (jak przełącznik języka w aplikacji).
"""

import io
import textwrap
import json
import sys
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

import baza
import config
import wspolne

ZIELONY, POMARANCZ, CZERWONY, TUSZ, SZARY = "#0ca30c", "#e08a00", "#d03b3b", "#0b0b0b", "#52514e"
KATALOG = config.WYNIKI / "certyfikaty"


def _dane(run_id):
    b = baza.polacz()
    r = dict(b.execute("SELECT * FROM przejazdy WHERE run_id = ?", (run_id,)).fetchone())
    pole = dict(b.execute("SELECT * FROM pola WHERE field_id = ?", (r["field_id"],)).fetchone())
    zdarzenia = [dict(w) for w in b.execute(
        "SELECT typ, t, lat, lon, dodatkowe FROM zdarzenia WHERE run_id = ? ORDER BY t", (run_id,)).fetchall()]
    b.close()
    return r, pole, json.loads(r["slad"]), zdarzenia


def certyfikat_pdf(run_id, jezyk="pl"):
    """Zwraca bajty pliku PDF z certyfikatem dla danego przejazdu (jezyk: "pl" albo "en")."""
    def t(pl, en):
        return en if jezyk == "en" else pl

    def przec(s):
        """Przecinek dziesiętny tylko po polsku."""
        return s.replace(".", ",") if jezyk != "en" else s

    r, pole, slad, zdarzenia = _dane(run_id)
    walec = r["robot"] == "walec"
    pas = wspolne.slad_roboczy(slad, r["robot"])
    d = config.ROBOTY[r["robot"]]["antena_do_punktu_m"]

    fig = plt.figure(figsize=(8.27, 11.69))          # A4
    fig.text(0.07, 0.955, t(f"Certyfikat działki {r['field_id']}", f"Field certificate {r['field_id']}"), fontsize=20, weight="bold", color=TUSZ)
    fig.text(0.07, 0.935, t("ClearTrace · centrum danych · pola rolne w okolicach Izium (obwód charkowski)",
               "ClearTrace · data centre · farmland near Izium (Kharkiv oblast)"),
             fontsize=9, color=SZARY)

    # --- status Galileo OSNMA ---
    ok = bool(r["osnma_ok"])
    kolor = ZIELONY if ok else POMARANCZ
    n, brak = r['liczba_punktow'], r['liczba_punktow'] - r['punkty_osnma']
    tekst = (t(f"Pozycja uwierzytelniona przez Galileo OSNMA: {r['punkty_osnma']} z {n} punktów",
               f"Position authenticated by Galileo OSNMA: {r['punkty_osnma']} of {n} points")
             if ok else t(f"Ślad niepełnie uwierzytelniony: {brak} z {n} punktów bez podpisu Galileo OSNMA",
                          f"Trace partly authenticated: {brak} of {n} points without a Galileo OSNMA signature"))
    fig.patches.append(FancyBboxPatch((0.07, 0.885), 0.86, 0.035, boxstyle="round,pad=0.004", transform=fig.transFigure,
                                      facecolor=kolor, alpha=0.15, edgecolor=kolor))
    fig.text(0.085, 0.9025, tekst, fontsize=10, weight="bold", color=TUSZ, va="center")

    # --- zakres sprawdzenia i wynik ---
    if walec:
        zakres = t("Zakres sprawdzenia: walec - miny przeciwpiechotne naciskowe (PMN-2, PFM-1). Walec nie odpala "
                   "i nie wykrywa min przeciwpancernych (np. TM-62).",
                   "Scope: roller - pressure-activated anti-personnel mines (PMN-2, PFM-1). The roller does not "
                   "set off or detect anti-tank mines (e.g. TM-62).")
        wynik = (t(f"Wynik: pod walcem odpaliło {len(zdarzenia)} min(y) naciskowych.",
                   f"Result: {len(zdarzenia)} pressure mine(s) went off under the roller.") if zdarzenia else
                 t("Wynik: sprawdzone na miny przeciwpiechotne naciskowe; walec nie odpalił żadnej miny. "
                   "To nie wyklucza min przeciwpancernych.",
                   "Result: checked for pressure-activated anti-personnel mines; no mine went off under the roller. "
                   "This does not rule out anti-tank mines."))
    else:
        zakres = t("Zakres sprawdzenia: robot z wykrywaczem metalu (cewka Ø 0,30 m) i georadarem (GPR). "
                   "Robot tylko wykrywa i oznacza miny; neutralizację przeprowadza certyfikowany saper.",
                   "Scope: detector robot with a metal detector (coil Ø 0.30 m) and ground-penetrating radar (GPR). "
                   "The robot only detects and marks mines; a certified deminer carries out neutralisation.")
        det = sum(z["typ"] == "detection" for z in zdarzenia)
        wynik = (t(f"Wynik: {det} alarm(y) - miejsca oznaczone (spray + chorągiewka) i przekazane saperom.",
                   f"Result: {det} alarm(s) - spots marked (spray + flag) and handed to deminers.")
                 if zdarzenia else t("Wynik: wykrywacz nie wskazał min na sprawdzonym fragmencie.",
                                     "Result: the detector found no mines on the checked strip."))
    if not ok:
        zakres = t("Fragment bez podpisu (np. zagłuszanie GNSS, jazda na odometrii) wymaga weryfikacji. ",
                   "The unsigned part (e.g. GNSS jamming, driving on odometry) needs verification. ") + zakres
    # ręczne łamanie linii (matplotlib sam tego dobrze nie robi) i schodzenie w dół
    y = 0.868
    for linia in textwrap.wrap(zakres, 115):
        fig.text(0.07, y, linia, fontsize=8.5, color=SZARY)
        y -= 0.014
    y -= 0.006
    for linia in textwrap.wrap(wynik, 95):
        fig.text(0.07, y, linia, fontsize=10, weight="bold", color=TUSZ)
        y -= 0.017

    # --- dane przejazdu ---
    start, koniec = datetime.fromisoformat(r["start"][:-1]), datetime.fromisoformat(r["koniec"][:-1])
    minuty = int((koniec - start).total_seconds() // 60)
    linie = [
        (t("Przejazd", "Run"), f"{r['run_id']} · robot: "
                               + (t("walec", "roller") if walec else t("robot z wykrywaczem", "detector robot"))),
        (t("Czas (UTC)", "Time (UTC)"),
         f"{r['start'].replace('T', ' ')[:-1]} – {r['koniec'][11:19]} ({minuty // 60} h {minuty % 60:02d} min)"),
        (t("Ślad", "Trace"), t(f"{r['liczba_punktow']} punktów, {r['dlugosc_m']:.0f} m (pozycja anteny GNSS)",
                               f"{r['liczba_punktow']} points, {r['dlugosc_m']:.0f} m (GNSS antenna position)")),
        (t("Pole", "Field"), przec(f"{pole['powierzchnia_ha']:.1f} ha · ") + t("nachylenie", "slope")
         + przec(f" {pole['nachylenie']:.1f}°") + t(" (Copernicus DEM) · mapa: Sentinel-2, granice OSM",
                                                   " (Copernicus DEM) · map: Sentinel-2, OSM boundaries")),
    ]
    y -= 0.012
    for k, v in linie:
        fig.text(0.07, y, k, fontsize=9, weight="bold", color=TUSZ)
        fig.text(0.24, y, v, fontsize=9, color=TUSZ)
        y -= 0.018

    # --- mapa pasa (metry względem pierwszego punktu) ---
    ax = fig.add_axes([0.09, 0.36, 0.53, y - 0.36 - 0.03])
    x0, y0 = wspolne.latlon_na_metry(pas[0]["lat"], pas[0]["lon"])
    xy = [wspolne.latlon_na_metry(p["lat"], p["lon"]) for p in pas]
    for i in range(1, len(pas)):
        ax.plot([xy[i - 1][0] - x0, xy[i][0] - x0], [xy[i - 1][1] - y0, xy[i][1] - y0],
                color=ZIELONY if pas[i]["osnma"] else POMARANCZ, lw=0.7 if not walec else 1.0)
    for z in zdarzenia:
        zx, zy = wspolne.latlon_na_metry(z["lat"], z["lon"])
        if z["typ"] == "detection":
            ax.plot(zx - x0, zy - y0, "o", color=CZERWONY, ms=7, zorder=5)
        else:
            ax.plot(zx - x0, zy - y0, "o", mfc="none", mec=TUSZ, mew=1.8, ms=13, zorder=5)
    ax.set_aspect("equal")
    ax.set_xlabel(t("m (wschód)", "m (east)"), fontsize=8)
    ax.set_ylabel(t("m (północ)", "m (north)"), fontsize=8)
    ax.tick_params(labelsize=7)
    ax.set_title(t(f"Pas sprawdzony przez {'walec' if walec else 'cewkę'} (antena + {przec(f'{d:.2f}')} m wzdłuż kursu)",
                   f"Strip checked by the {'roller' if walec else 'coil'} (antenna + {d:.2f} m along heading)"),
                 fontsize=9, loc="left")
    fig.text(0.65, 0.70, t("Legenda", "Legend"), fontsize=9, weight="bold")
    for i, (opis, styl) in enumerate([(t("pas z podpisem Galileo OSNMA", "strip with Galileo OSNMA signature"), dict(color=ZIELONY, lw=3)),
                                      (t("pas bez podpisu", "strip without signature"), dict(color=POMARANCZ, lw=3))]):
        fig.lines.append(plt.Line2D([0.65, 0.68], [0.68 - i * 0.02] * 2, transform=fig.transFigure, **styl))
        fig.text(0.69, 0.676 - i * 0.02, opis, fontsize=8.5)
    fig.text(0.65, 0.636, "●", color=CZERWONY, fontsize=11)
    fig.text(0.69, 0.636, t("detekcja miny", "mine detection"), fontsize=8.5)
    fig.text(0.65, 0.616, "○", color=TUSZ, fontsize=13)
    fig.text(0.69, 0.616, t("oznaczenie / odpalenie pod walcem", "marking / went off under roller"), fontsize=8.5)

    # --- tabela zdarzeń ---
    fig.text(0.07, 0.33, t("Zdarzenia", "Events"), fontsize=11, weight="bold")
    if zdarzenia:
        wiersze = []
        for z in zdarzenia[:12]:
            strona = json.loads(z["dodatkowe"] or "{}").get("side")
            nazwa = (t("Wykrycie (alarm)", "Detection (alarm)") if z["typ"] == "detection" else
                     t("Odpalona pod walcem", "Went off under roller") if z["typ"] == "triggered" else
                     t("Oznaczona, przekazana saperom", "Marked, handed to deminers"))
            wiersze.append([nazwa, z["t"][11:19], f"{z['lat']:.7f}", f"{z['lon']:.7f}",
                            {"left": t("w lewo", "left"), "right": t("w prawo", "right")}.get(strona, "")])
        axt = fig.add_axes([0.07, 0.33 - 0.022 * (len(wiersze) + 1) - 0.01, 0.86, 0.022 * (len(wiersze) + 1)])
        axt.axis("off")
        tab = axt.table(cellText=wiersze, colLabels=[t("Zdarzenie", "Event"), t("Czas (UTC)", "Time (UTC)"), t("Szerokość", "Latitude"),
                                   t("Długość", "Longitude"), t("Chorągiewka", "Flag")],
                        loc="upper left", cellLoc="left", colWidths=[0.32, 0.15, 0.18, 0.18, 0.12])
        tab.auto_set_font_size(False)
        tab.set_fontsize(8.5)
    else:
        fig.text(0.07, 0.31, t("brak", "none"), fontsize=9, color=SZARY)

    # --- skrót i przypis ---
    fig.text(0.07, 0.115, t("Skrót SHA-256 pliku przejazdu (odcisk palca danych)", "SHA-256 hash of the run file (data fingerprint)"), fontsize=9, weight="bold")
    fig.text(0.07, 0.097, r["sha256"], fontsize=8.5, family="monospace")
    fig.text(0.07, 0.082, t(f"Plik: {r['plik']} · wczytany do centrum danych: {r['wczytano']}",
               f"File: {r['plik']} · loaded into the data centre: {r['wczytano']}"), fontsize=7.5, color=SZARY)
    fig.text(0.07, 0.035,
             t("Demo hackathonowe: przejazd symulowany, miny syntetyczne, status OSNMA z danych symulacji. Certyfikat jest\n"
               "materiałem dowodowym dla operatora rozminowania; o zwolnieniu terenu decyduje operator według IMAS.\n"
               "Dane: Copernicus Sentinel-2 (zmodyfikowane), Copernicus DEM GLO-30, © współtwórcy OpenStreetMap.",
               "Hackathon demo: simulated run, synthetic mines, OSNMA status from simulation data. The certificate is\n"
               "evidence for the demining operator; the operator decides on land release according to IMAS.\n"
               "Data: Copernicus Sentinel-2 (modified), Copernicus DEM GLO-30, © OpenStreetMap contributors."),
             fontsize=7, color=SZARY)

    bufor = io.BytesIO()
    fig.savefig(bufor, format="pdf")
    plt.close(fig)
    return bufor.getvalue()


def main():
    b = baza.polacz()
    wszystkie = [(w[0], w[1]) for w in b.execute("SELECT run_id, field_id FROM przejazdy ORDER BY run_id").fetchall()]
    b.close()
    wybrane = [w for w in wszystkie if not sys.argv[1:] or w[0] in sys.argv[1:]]
    KATALOG.mkdir(parents=True, exist_ok=True)
    for run_id, field_id in wybrane:
        plik = KATALOG / f"certyfikat_{field_id}_{run_id}.pdf"
        plik.write_bytes(certyfikat_pdf(run_id))
        print(f"{plik.name}")


if __name__ == "__main__":
    main()
