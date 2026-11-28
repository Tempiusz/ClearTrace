"""
krok3_petla_uczenia.py - pętla uczenia ClearTrace ("model uczy się z każdym przejazdem").

UCZCIWIE: etykiety "zaminowane / czyste" są SYNTETYCZNE (zmyślony klucz odpowiedzi).
Pokazujemy MECHANIZM: jak model poprawia się, gdy roboty dostarczają nowe wyniki.
Nie twierdzimy, że model wie, gdzie naprawdę są miny.

Jak to działa (krok po kroku):
  1. Wczytujemy pola z wyniki/pola.json (cechy: zmiana NDVI, dNBR, nachylenie).
  2. 30% pól odkładamy jako "testowe" - model nigdy ich nie zobaczy. Na nich mierzymy trafność.
  3. Runda 0: model (las losowy) zna wynik tylko dla 10 pól. Zgaduje resztę -> mapa "PRZED".
  4. Każda kolejna runda: "roboty" jadą na 10 pól, przy których model jest NAJMNIEJ PEWNY
     (prawdopodobieństwo najbliżej progu). Przejazd "odkrywa" prawdę z klucza odpowiedzi.
     To się nazywa uczenie aktywne (active learning): pytamy tam, gdzie najwięcej się dowiemy.
  5. Model uczy się od nowa na wszystkich znanych wynikach i znowu mierzymy trafność.
  6. Po ostatniej rundzie: mapa "PO", wykres trafności, plik priorytety.json z przydziałem robotów.
  7. Całą pętlę powtarzamy 20 razy z innym losowaniem i na wykresie pokazujemy średnią,
     żeby wynik nie zależał od jednego szczęśliwego albo pechowego losowania.

Trafność zrównoważona = średnia z dwóch liczb:
  % zaminowanych pól oznaczonych na czerwono  i  % czystych pól oznaczonych na zielono.
  50% = rzut monetą. (Zwykła trafność oszukuje: "wszystko czyste" dałoby 75% za darmo.)

Uruchomienie:  ..\\.venv\\Scripts\\python krok3_petla_uczenia.py
Wyniki:        wyniki/mapa_przed_po.png, wyniki/trafnosc.png, wyniki/priorytety.json
"""

import json

import matplotlib

matplotlib.use("Agg")  # rysujemy do pliku, bez okienka
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import PolyCollection
from matplotlib.patches import Patch
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import train_test_split

import config
import wspolne

# Kolory (status: czerwony = wysoki priorytet, zielony = niski; zawsze z podpisem w legendzie)
KOLOR_WYSOKI = "#d03b3b"
KOLOR_NISKI = "#0ca30c"
KOLOR_LINII = "#2a78d6"
TLO = "#fcfcfb"
TUSZ = "#0b0b0b"
TUSZ_2 = "#52514e"
SZARY = "#898781"
SIATKA = "#e1e0d9"


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------
def nowy_model(ziarno):
    """Las losowy: wiele prostych drzew decyzyjnych głosuje, czy pole jest ryzykowne."""
    return RandomForestClassifier(
        n_estimators=config.LICZBA_DRZEW,
        class_weight="balanced",   # zaminowanych jest mniej, więc liczą się "mocniej"
        random_state=ziarno,
    )


def naucz(X, y, znane, ziarno):
    """Uczy nowy model na polach, których wynik już znamy (indeksy 'znane')."""
    model = nowy_model(ziarno)
    model.fit(X[znane], y[znane])
    return model


def ryzyko(model, X):
    """Prawdopodobieństwo (0-1), że pole jest 'zaminowane' wg modelu."""
    return model.predict_proba(X)[:, 1]


def trafnosc(model, X_test, y_test):
    """Trafność zrównoważona na polach testowych (próg jak na mapie)."""
    przewidziane = ryzyko(model, X_test) >= config.PROG_WYSOKIEGO_PRIORYTETU
    return balanced_accuracy_score(y_test, przewidziane)


# ---------------------------------------------------------------------------
# Pętla uczenia
# ---------------------------------------------------------------------------
def petla_uczenia(X, y, ziarno):
    """
    Jeden przebieg pętli uczenia. 'ziarno' ustala losowanie (pola testowe, pola startowe).
    Zwraca: model_przed, model_po, historię rund, numer rundy sprawdzenia dla każdego pola,
    indeksy pól testowych.
    """
    rng = np.random.default_rng(ziarno)
    wszystkie = np.arange(len(y))

    # 1) Pola testowe odkładamy na bok (stratify = w teście te same proporcje zaminowanych/czystych)
    pula, test = train_test_split(
        wszystkie, test_size=config.ODSETEK_TESTOWYCH, stratify=y, random_state=ziarno
    )

    # 2) Runda 0: kilka losowych pól z puli o znanym wyniku (muszą być oba rodzaje, inaczej model nic nie umie)
    while True:
        znane = list(rng.choice(pula, size=config.POL_NA_STARCIE, replace=False))
        if 0 < y[znane].sum() < len(znane):
            break

    runda_sprawdzenia = {int(i): 0 for i in znane}   # pole -> w której rundzie poznaliśmy wynik
    model = naucz(X, y, znane, ziarno)
    model_przed = model
    historia = [{
        "runda": 0,
        "sprawdzonych_pol": len(znane),
        "trafnosc_zrownowazona": round(trafnosc(model, X[test], y[test]), 4),
        "nowe_pola": [],
    }]

    # 3) Kolejne rundy: roboty jadą tam, gdzie model jest najmniej pewny
    for runda in range(1, config.LICZBA_RUND + 1):
        nieznane = np.array([i for i in pula if i not in runda_sprawdzenia])
        if len(nieznane) == 0:
            break
        p = ryzyko(model, X[nieznane])
        niepewnosc = np.abs(p - config.PROG_WYSOKIEGO_PRIORYTETU)   # 0 = model zupełnie nie wie
        wybrane = nieznane[np.argsort(niepewnosc)[: config.POL_NA_RUNDE]]

        # "Przejazd robota": odkrywamy prawdę z (syntetycznego) klucza odpowiedzi
        for i in wybrane:
            znane.append(int(i))
            runda_sprawdzenia[int(i)] = runda

        model = naucz(X, y, znane, ziarno)
        historia.append({
            "runda": runda,
            "sprawdzonych_pol": len(znane),
            "trafnosc_zrownowazona": round(trafnosc(model, X[test], y[test]), 4),
            "nowe_pola": [int(i) for i in wybrane],
        })

    return model_przed, model, historia, runda_sprawdzenia, set(int(i) for i in test)


# ---------------------------------------------------------------------------
# Wykresy
# ---------------------------------------------------------------------------
def _styl_osi(ax):
    ax.set_facecolor(TLO)
    for strona in ("top", "right"):
        ax.spines[strona].set_visible(False)
    for strona in ("left", "bottom"):
        ax.spines[strona].set_color("#c3c2b7")
    ax.tick_params(colors=SZARY, labelsize=9)


def rysuj_mapy(pola, p_przed, p_po, prawda, runda_sprawdzenia, historia, plik):
    """Trzy mapy obok siebie: PRZED nauką, PO nauce, oraz zmyślony klucz odpowiedzi."""
    # Wielokąty w km względem środka obszaru (czytelniejsze osie niż metry UTM)
    x0, y0 = wspolne.latlon_na_metry(config.SRODEK_LAT, config.SRODEK_LON)
    ksztalty = [[((x - x0) / 1000, (y - y0) / 1000) for x, y in p["wielokat_m"]] for p in pola]

    prog = config.PROG_WYSOKIEGO_PRIORYTETU
    panele = [
        (f"PRZED nauką (runda 0, {historia[0]['sprawdzonych_pol']} pól sprawdzonych)\n"
         f"trafność w tym przebiegu {historia[0]['trafnosc_zrownowazona']:.0%}", p_przed >= prog),
        (f"PO nauce (runda {historia[-1]['runda']}, {historia[-1]['sprawdzonych_pol']} pól sprawdzonych)\n"
         f"trafność w tym przebiegu {historia[-1]['trafnosc_zrownowazona']:.0%}", p_po >= prog),
        ("Klucz odpowiedzi\n(SYNTETYCZNY, zmyślony)", np.array(prawda)),
    ]

    fig, osie = plt.subplots(1, 3, figsize=(16, 6), facecolor=TLO)
    for ax, (tytul, czerwone) in zip(osie, panele):
        kolory = [KOLOR_WYSOKI if c else KOLOR_NISKI for c in czerwone]
        ax.add_collection(PolyCollection(ksztalty, facecolors=kolory, edgecolors=TLO, linewidths=0.4))
        ax.autoscale_view()
        ax.set_aspect("equal")
        ax.set_title(tytul, color=TUSZ, fontsize=12, loc="left")
        ax.set_xlabel("km na wschód od środka", color=TUSZ_2, fontsize=9)
        _styl_osi(ax)
    osie[0].set_ylabel("km na północ od środka", color=TUSZ_2, fontsize=9)

    # Na mapie "PO" zaznaczamy pola, które sprawdziły roboty (kropka)
    sprawdzone = [i for i, r in runda_sprawdzenia.items()]
    srodki = np.array([np.mean(k[:-1], axis=0) for k in ksztalty])
    osie[1].scatter(srodki[sprawdzone, 0], srodki[sprawdzone, 1], s=10, c=TUSZ, zorder=3)

    legenda = [
        Patch(facecolor=KOLOR_WYSOKI, label="wysoki priorytet -> Unitree z wykrywaczem"),
        Patch(facecolor=KOLOR_NISKI, label="niski priorytet -> robot z walcem"),
        plt.Line2D([], [], marker="o", color="none", markerfacecolor=TUSZ, markersize=5,
                   label="pole sprawdzone przez robota (symulacja)"),
    ]
    fig.suptitle("ClearTrace - mapa priorytetów pól (etykiety min syntetyczne: ilustracja mechanizmu uczenia)",
                 color=TUSZ, fontsize=13, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0.07, 1, 0.95))   # zostawiamy pasek na dole na legendę
    fig.subplots_adjust(bottom=0.16)
    fig.legend(handles=legenda, loc="lower center", ncol=3, frameon=False, fontsize=10, labelcolor=TUSZ_2,
               bbox_to_anchor=(0.5, 0.0))
    fig.savefig(plik, dpi=150, facecolor=TLO)
    plt.close(fig)


def rysuj_trafnosc(srednia, plik):
    """
    Wykres: trafność zrównoważona w zależności od liczby pól sprawdzonych przez roboty.
    Linia = średnia z wielu powtórzeń pętli, pasmo = środkowa połowa powtórzeń (25.-75. percentyl).
    """
    x = [r["sprawdzonych_pol"] for r in srednia]
    y = [r["trafnosc_srednia"] * 100 for r in srednia]
    dol = [r["trafnosc_p25"] * 100 for r in srednia]
    gora = [r["trafnosc_p75"] * 100 for r in srednia]

    fig, ax = plt.subplots(figsize=(8, 4.5), facecolor=TLO)
    _styl_osi(ax)
    ax.grid(axis="y", color=SIATKA, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.axhline(50, color=SZARY, linestyle="--", linewidth=1)
    ax.text(x[-1], 51, "rzut monetą (50%)", color=SZARY, fontsize=9, ha="right", va="bottom")
    ax.fill_between(x, dol, gora, color=KOLOR_LINII, alpha=0.15, linewidth=0,
                    label=f"połowa z {config.POWTORZENIA} powtórzeń mieści się w paśmie")
    ax.plot(x, y, color=KOLOR_LINII, linewidth=2, marker="o", markersize=8,
            markeredgecolor=TLO, markeredgewidth=2, label="średnia")
    ax.legend(loc="lower right", frameon=False, fontsize=9, labelcolor=TUSZ_2)
    # Podpisy tylko na początku i końcu (nie przy każdym punkcie)
    ax.annotate(f"{y[0]:.0f}%", (x[0], y[0]), textcoords="offset points", xytext=(0, -18),
                ha="center", color=TUSZ, fontsize=10)
    ax.annotate(f"{y[-1]:.0f}%", (x[-1], y[-1]), textcoords="offset points", xytext=(0, 10),
                ha="center", color=TUSZ, fontsize=10, fontweight="bold")
    ax.set_ylim(40, 100)
    ax.set_xticks(x)
    ax.set_xlabel("liczba pól sprawdzonych przez roboty", color=TUSZ_2)
    ax.set_ylabel("trafność zrównoważona [%]", color=TUSZ_2)
    ax.set_title("Model uczy się z każdym przejazdem (etykiety syntetyczne)", color=TUSZ, loc="left")
    fig.tight_layout()
    fig.savefig(plik, dpi=150, facecolor=TLO)
    plt.close(fig)


# ---------------------------------------------------------------------------
# Zapis priorytetów
# ---------------------------------------------------------------------------
def zapisz_priorytety(pola, p_przed, p_po, runda_sprawdzenia, testowe, historia, srednia):
    """wyniki/priorytety.json: priorytet i robot dla każdego pola + historia rund (bez klucza odpowiedzi)."""
    prog = config.PROG_WYSOKIEGO_PRIORYTETU

    def priorytet(p):
        return "wysoki" if p >= prog else "niski"

    wpisy = []
    for i, pole in enumerate(pola):
        wpisy.append({
            "field_id": pole["field_id"],
            "ryzyko_przed": round(float(p_przed[i]), 3),
            "ryzyko_po": round(float(p_po[i]), 3),
            "priorytet_przed": priorytet(p_przed[i]),
            "priorytet_po": priorytet(p_po[i]),
            "robot": "unitree" if p_po[i] >= prog else "walec",   # przydział robota wg mapy PO
            "sprawdzone_w_rundzie": runda_sprawdzenia.get(i),     # None = jeszcze nie sprawdzone
            "pole_testowe": i in testowe,
        })

    # W historii zamieniamy numery pól na ich identyfikatory
    rundy = [{**h, "nowe_pola": [pola[i]["field_id"] for i in h["nowe_pola"]]} for h in historia]

    dane = {
        "opis": "Priorytety pól ClearTrace z pętli uczenia (krok3_petla_uczenia.py)",
        "uwaga": "Model uczony na ETYKIETACH SYNTETYCZNYCH - ilustracja mechanizmu, nie prawdziwa wiedza o minach.",
        "prog_wysokiego_priorytetu": prog,
        "cechy": config.CECHY,
        "rundy": rundy,                      # jeden przebieg (z niego są mapy przed/po)
        "trafnosc_srednia": srednia,         # średnia z wielu powtórzeń (do wykresu)
        "pola": wpisy,
    }
    with open(config.PRIORYTETY_JSON, "w", encoding="utf-8") as f:
        json.dump(dane, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------------
def main():
    pola = wspolne.wczytaj_pola()
    X = np.array([[p[c] for c in config.CECHY] for p in pola], dtype=float)
    y = np.array([p["_PRAWDA_zaminowane"] for p in pola], dtype=int)

    # 1) Główny przebieg - z niego są mapy PRZED/PO i przydział robotów
    model_przed, model_po, historia, runda_sprawdzenia, testowe = petla_uczenia(X, y, config.LOSOWOSC)
    p_przed = ryzyko(model_przed, X)
    p_po = ryzyko(model_po, X)

    # 2) Powtórzenia z innym losowaniem - żeby wykres trafności nie zależał od szczęścia
    wyniki_powtorzen = []
    for k in range(config.POWTORZENIA):
        _, _, h, _, _ = petla_uczenia(X, y, config.LOSOWOSC + k)
        wyniki_powtorzen.append([r["trafnosc_zrownowazona"] for r in h])
    tabela = np.array(wyniki_powtorzen)          # wiersz = powtórzenie, kolumna = runda
    srednia = [{
        "runda": r,
        "sprawdzonych_pol": historia[r]["sprawdzonych_pol"],
        "trafnosc_srednia": round(float(tabela[:, r].mean()), 4),
        "trafnosc_p25": round(float(np.percentile(tabela[:, r], 25)), 4),
        "trafnosc_p75": round(float(np.percentile(tabela[:, r], 75)), 4),
    } for r in range(tabela.shape[1])]

    config.WYNIKI.mkdir(parents=True, exist_ok=True)
    rysuj_mapy(pola, p_przed, p_po, y, runda_sprawdzenia, historia, config.WYNIKI / "mapa_przed_po.png")
    rysuj_trafnosc(srednia, config.WYNIKI / "trafnosc.png")
    zapisz_priorytety(pola, p_przed, p_po, runda_sprawdzenia, testowe, historia, srednia)

    print(f"Runda | sprawdzonych pól | trafność: ten przebieg | średnia z {config.POWTORZENIA} powtórzeń")
    for h, s in zip(historia, srednia):
        print(f"  {h['runda']}   |       {h['sprawdzonych_pol']:3d}        |"
              f"        {h['trafnosc_zrownowazona']:.0%}         |  {s['trafnosc_srednia']:.0%}")
    prog = config.PROG_WYSOKIEGO_PRIORYTETU
    print(f"Pola wysokiego priorytetu (Unitree): przed {int((p_przed >= prog).sum())}, po {int((p_po >= prog).sum())}"
          f" z {len(pola)}")
    print("Zapisano: wyniki/mapa_przed_po.png, wyniki/trafnosc.png, wyniki/priorytety.json")


if __name__ == "__main__":
    main()
