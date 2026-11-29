"""
dashboard.py - centrum danych ClearTrace (Streamlit). Działa OFFLINE i w Streamlit Community Cloud.

To jest AGREGACJA DANYCH, bez modelu i bez przewidywania:
  * mapa z kosmosu: zdjęcia Copernicus Sentinel-2 (2021, 2024) z granicami pól z OpenStreetMap,
  * wyniki przejazdów robotów: które pola sprawdzono, ile hektarów pasów, gdzie są alarmy,
  * ślad każdego przejazdu z pozycją uwierzytelnioną przez Galileo OSNMA i skrótem SHA-256 pliku,
  * lista oznaczonych min dla saperów (CSV / GeoJSON) i certyfikat działki (PDF).
Robot tylko wykrywa i oznacza miny. Neutralizację przeprowadza certyfikowany saper.

Tryb „Demo dla jury” prowadzi krok po kroku: dane z kosmosu -> przejazdy wpływają do centrum
-> certyfikat działki -> lista dla saperów.
Aplikacja pokazuje wycinek ok. 7 x 4 km (config.OBSZAR_APLIKACJI), podkład z podklad_obszar.py.

Uruchomienie (z folderu cleartrace/):
  ..\\.venv\\Scripts\\python -m streamlit run dashboard.py
"""

import hashlib
import json
import math
from datetime import datetime

import pandas as pd
import pydeck as pdk
import streamlit as st

import importlib

import baza
import config
import wspolne

# Streamlit Cloud po aktualizacji kodu przeładowuje tylko dashboard.py, a nasze moduły zostają w pamięci
# w starej wersji. Przeładowujemy je jawnie (kolejność: config, potem moduły, które z niego korzystają).
for _modul in (config, wspolne, baza):
    importlib.reload(_modul)


@st.cache_resource
def _stan_serwera():
    return {}


# Pamięć podręczna (st.cache_data) przeżywa aktualizację kodu. Gdy zmienia się plik bazy, czyścimy ją,
# żeby nie pokazywać danych ze starej bazy.
if _stan_serwera().get("baza") != str(config.BAZA):
    st.cache_data.clear()
    _stan_serwera()["baza"] = str(config.BAZA)

st.set_page_config(page_title="ClearTrace · centrum danych", layout="wide")

# Kolory statusu pola (zawsze z podpisem w legendzie)
SZARY = [140, 140, 135]
TURKUS = [43, 163, 160]          # walec: sprawdzone na miny naciskowe
ZIELONY = [12, 163, 12]          # Go2: sprawdzone, bez alarmu
POMARANCZOWY = [232, 119, 46]    # Go2: alarm, mina oznaczona, przekazana saperom
CZERWONY = [208, 59, 59]         # walec: mina odpaliła pod walcem
ZOLTY, BIALY = [250, 178, 25], [240, 239, 236]
STATIC = config.KATALOG / "static"
OBSZAR = config.OBSZAR_APLIKACJI
SZEROKOSC_OBSZARU_M = (OBSZAR["lon_max"] - OBSZAR["lon_min"]) * 111_320 * math.cos(math.radians(config.SRODEK_LAT))
TEKST = pdk.types.String
# Warstwy rysowane na zdjęciu leżą na tej samej wysokości co ono; bez tego test głębi chowa je pod zdjęciem.
NAD_ZDJECIEM = {"depthCompare": "always", "depthTest": False}

# Telefon czy komputer? Rozpoznajemy po nagłówku przeglądarki (User-Agent).
_agent = st.context.headers.get("User-Agent", "")
TELEFON = any(s in _agent for s in ("Mobi", "Android", "iPhone", "iPad"))

# Komputer: mapę przesuwamy myszą, przybliżamy kółkiem, podwójnym kliknięciem i klawiszami +/-.
# Telefon: JEDEN palec przewija stronę (mapa go nie łapie), DWA palce przybliżają, oddalają i przesuwają mapę
# (gest „szczypania” w deck.gl przesuwa mapę razem z palcami).
WIDOK_MAPY = pdk.View(type="MapView", controller={"scrollZoom": {"smooth": True, "speed": 0.02},
                                                  "doubleClickZoom": True, "touchZoom": True,
                                                  "keyboard": True, "dragPan": not TELEFON,
                                                  "dragRotate": False, "touchRotate": False})

st.markdown("""
<style>
  .block-container {padding-top: 1.6rem; padding-bottom: 1rem;}
  .status {border-radius: 10px; padding: 14px 18px; font-size: 1.05rem; margin-bottom: 0.8rem;}
  .status.ok {background: rgba(12,163,12,0.16); border: 1px solid #0ca30c;}
  .status.uwaga {background: rgba(250,178,25,0.14); border: 1px solid #fab219;}
  .status.zle {background: rgba(208,59,59,0.16); border: 1px solid #d03b3b;}
  .legenda span.kw {display:inline-block; width:14px; height:14px; border-radius:3px;
                    margin-right:8px; vertical-align:-2px;}
  .legenda div {margin-bottom: 6px; color: #c3c2b7;}
  .przypis {color: #898781; font-size: 0.78rem;}
  .krok-nr {color: #e8772e; font-weight: 600; letter-spacing: 0.08em; font-size: 0.8rem;}
</style>""", unsafe_allow_html=True)

if TELEFON:
    # deck.gl domyślnie blokuje przewijanie strony nad mapą (touch-action: none).
    # pan-y = jeden palec w górę/dół przewija stronę; gest dwoma palcami trafia do mapy.
    st.markdown("""<style>
      [data-testid="stDeckGlJsonChart"], [data-testid="stDeckGlJsonChart"] * {touch-action: pan-y !important;}
    </style>""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Dane (z pamięcią podręczną)
# ---------------------------------------------------------------------------
def przygotuj_baze():
    """Jeśli bazy nie ma albo jest pusta - buduje ją z pola.json i plików przejazdów."""
    b = baza.polacz()
    if b.execute("SELECT COUNT(*) FROM pola").fetchone()[0] == 0:
        baza.zaladuj_pola(b)
    if b.execute("SELECT COUNT(*) FROM przejazdy").fetchone()[0] == 0:
        baza.wczytaj_wszystkie(b)
    b.close()


@st.cache_data
def wczytaj_pola():
    b = baza.polacz()
    wiersze = b.execute("SELECT * FROM pola").fetchall()
    b.close()
    return [dict(w) for w in wiersze]


@st.cache_data
def wczytaj_przejazdy():
    b = baza.polacz()
    wiersze = b.execute(
        """SELECT r.run_id, r.field_id, r.robot, r.start, r.koniec, r.liczba_punktow, r.punkty_osnma,
                  r.osnma_ok, r.dlugosc_m, r.sha256, r.plik, r.wczytano,
                  COALESCE(SUM(z.typ = 'detection'), 0) AS wykrycia,
                  COALESCE(SUM(z.typ = 'marking'), 0) AS oznaczenia,
                  COALESCE(SUM(z.typ = 'triggered'), 0) AS odpalenia
           FROM przejazdy r LEFT JOIN zdarzenia z ON z.run_id = r.run_id
           GROUP BY r.run_id ORDER BY r.start""").fetchall()
    b.close()
    return [dict(w) for w in wiersze]


@st.cache_data
def wczytaj_zdarzenia():
    b = baza.polacz()
    wiersze = b.execute(
        """SELECT z.run_id, z.typ, z.t, z.lat, z.lon, z.dodatkowe, r.field_id, r.robot, r.osnma_ok
           FROM zdarzenia z JOIN przejazdy r ON r.run_id = z.run_id ORDER BY z.t""").fetchall()
    b.close()
    wynik = []
    for w in wiersze:
        z = dict(w)
        z["side"] = json.loads(z.pop("dodatkowe") or "{}").get("side")
        wynik.append(z)
    return wynik


@st.cache_data
def wczytaj_slad(run_id):
    b = baza.polacz()
    slad = json.loads(b.execute("SELECT slad FROM przejazdy WHERE run_id = ?", (run_id,)).fetchone()[0])
    b.close()
    return slad


@st.cache_data
def wczytaj_imsma():
    """Obszary SHA / CHA / zwolnione z krajowej bazy IMSMA (kopia z pobierz_imsma.py)."""
    if not config.IMSMA_GEOJSON.exists():
        return {"features": [], "pobrano": "-"}
    with open(config.IMSMA_GEOJSON, encoding="utf-8") as f:
        return json.load(f)


def warstwa_imsma(tylko_obrys=False):
    """Wielokąty IMSMA jako warstwa mapy: CHA czerwone, SHA żółte, teren zwolniony zielony."""
    kolory = {"CHA": [208, 59, 59], "SHA": [250, 178, 25], "released": [12, 163, 12]}
    opisy = {"CHA": "potwierdzony obszar niebezpieczny (CHA)", "SHA": "podejrzany obszar niebezpieczny (SHA)",
             "released": "teren zwolniony (land release)"}
    dane = []
    for f in wczytaj_imsma()["features"]:
        g, pr = f["geometry"], f["properties"]
        wielokaty = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        for w in wielokaty:
            k = kolory[pr["typ"]]
            dane.append({"polygon": w[0], "kolor": k + ([0] if tylko_obrys else [120]), "obrys": k + [255],
                         # te same klucze co pola, bo mapa ma jeden szablon dymka
                         "field_id": opisy[pr["typ"]], "ha": f"{pr['ha']:.1f} ha".replace(".", ","),
                         "status": "obszar z krajowej bazy", "imsma": pr["imsma_id"]})
    return pdk.Layer("PolygonLayer", id="imsma", data=dane, get_polygon="polygon", get_fill_color="kolor",
                     get_line_color="obrys", get_line_width=2.5,
                     line_width_units=TEKST("pixels"), stroked=True, filled=True, pickable=not tylko_obrys,
                     parameters=NAD_ZDJECIEM)


@st.cache_data
def wczytaj_podklad():
    plik = STATIC / "podklad_obszar.json"          # podkład przycięty do wycinka (podklad_obszar.py)
    if not plik.exists():
        plik = STATIC / "podklad.json"
    with open(plik, encoding="utf-8") as f:
        return json.load(f)


def warstwa_podkladu(rok, przezroczystosc=1.0):
    """Zdjęcie Sentinel-2 jako warstwa mapy (zamiast map z internetu)."""
    p = wczytaj_podklad()[rok]
    serwer = st.context.headers.get("Host", "localhost:8501")
    lokalnie = serwer.startswith(("localhost", "127.0.0.1"))
    schemat = st.context.headers.get("X-Forwarded-Proto", "http" if lokalnie else "https")
    prefiks = "/~/+" if serwer.endswith(".streamlit.app") else ""     # Streamlit Community Cloud
    return pdk.Layer("BitmapLayer", id="podklad", image=f"{schemat}://{serwer}{prefiks}/app/static/{p['plik']}",
                     bounds=p["granice"], opacity=przezroczystosc)


def granice_mapy():
    """Mapy nie da się przesunąć poza zdjęcie Sentinel-2 wycinka (deck.gl maxBounds): [[lon, lat], [lon, lat]]."""
    lon0, lat0, lon1, lat1 = wczytaj_podklad()[max(wczytaj_podklad())]["granice"]
    return [[lon0, lat0], [lon1, lat1]]


def zoom_dla(zasieg_m, szerokosc_px, lat):
    """Poziom przybliżenia mapy, przy którym 'zasieg_m' metrów mieści się w 'szerokosc_px' pikselach."""
    return math.log2(78_271.5 * math.cos(math.radians(lat)) * szerokosc_px / zasieg_m)


def ha(m2):
    """Metry kwadratowe -> czytelny tekst."""
    return f"{m2 / 10_000:.2f} ha".replace(".", ",") if m2 >= 1000 else f"{m2:.0f} m²"


def pas_m2(r):
    """Powierzchnia sprawdzonego pasa: długość śladu × szerokość walca / cewki (przybliżenie)."""
    return r["dlugosc_m"] * config.ROBOTY[r["robot"]]["szerokosc_pasa_m"]


def nazwa_robota(robot):
    return "robot z wykrywaczem" if robot == "unitree" else "walec"


def pole_do_pokazania(przejazdy):
    """Pole na certyfikat w demo: przejazd Go2 z największą liczbą oznaczonych min."""
    z_minami = [r for r in przejazdy if r["robot"] == "unitree" and r["wykrycia"]]
    return max(z_minami, key=lambda r: r["wykrycia"])["field_id"] if z_minami else None


# ---------------------------------------------------------------------------
# Stan: tryb demo albo pełny widok
# ---------------------------------------------------------------------------
przygotuj_baze()
pola = wczytaj_pola()
wszystkie_przejazdy = wczytaj_przejazdy()
wszystkie_zdarzenia = wczytaj_zdarzenia()

st.session_state.setdefault("krok", 1)
st.session_state.setdefault("odebrane", [])

st.markdown("## ClearTrace · centrum danych")
st.caption(f"Pola rolne w okolicach Izium (obwód charkowski) · wycinek ok. 7 × 4 km, {len(pola)} pól · "
           f"dane: Copernicus Sentinel-2 · pozycje robotów uwierzytelnione przez Galileo OSNMA")

# Przełącznik „Demo dla jury / Pełny widok operatora” jest schowany - na stronie zawsze jest demo.
# Logika pełnego widoku została w kodzie; żeby go przywrócić, zamień POKAZ_PRZELACZNIK_TRYBU na True.
POKAZ_PRZELACZNIK_TRYBU = False
if POKAZ_PRZELACZNIK_TRYBU:
    tryb = st.segmented_control("Widok", ["Demo dla jury", "Pełny widok operatora"], default="Demo dla jury",
                                key="tryb", label_visibility="collapsed") or "Demo dla jury"
else:
    tryb = "Demo dla jury"
demo = tryb == "Demo dla jury"

KROKI = [
    ("Gdzie szukać", "Obszary podejrzane (SHA, żółte) i potwierdzone (CHA, czerwone) pochodzą z krajowej bazy działań "
     "przeciwminowych Ukrainy (IMSMA), z publicznej mapy Ministerstwa Obrony. Copernicus Sentinel-2 daje pod spodem "
     "bezpłatną mapę pól (nowe zdjęcia co kilka dni). Dwa roboty, dwa zadania: na obszarze potwierdzonym (CHA, wysokie "
     "zagrożenie) robot z wykrywaczem metali i georadarem dokładnie bada pole i oznacza każdą minę; na obszarze "
     "podejrzanym (SHA, niskie zagrożenie) tani walec potwierdza, czy miny w ogóle tam są. Ostatecznie wybiera "
     "operator rozminowania."),
    ("Przejazdy wpływają do centrum", "Każdy robot po pracy oddaje plik przejazdu: ślad z pozycją uwierzytelnioną "
     "przez Galileo OSNMA i miejsca wykrytych min. Kliknij „Odbierz wszystkie”: 20 robotów oddaje swoje przejazdy, "
     "a na mapie widać, które pola są już sprawdzone i gdzie są oznaczone miny."),
    ("Certyfikat działki", "Dla każdego przejazdu powstaje certyfikat: pas, który robot naprawdę sprawdził, "
     "oznaczone miny, status Galileo OSNMA i odcisk SHA-256 pliku. To materiał dla operatora rozminowania."),
    ("Lista dla saperów", "Robot tylko wykrywa i oznacza miny (spray + chorągiewka). Saperzy dostają gotową listę "
     "punktów i wchodzą tylko tam, gdzie są alarmy. Do pobrania jako CSV albo GeoJSON."),
]

if demo:
    widoczne_id = st.session_state["odebrane"]
else:
    widoczne_id = [r["run_id"] for r in wszystkie_przejazdy]
przejazdy = [r for r in wszystkie_przejazdy if r["run_id"] in widoczne_id]
zdarzenia = [z for z in wszystkie_zdarzenia if z["run_id"] in widoczne_id]


def odbierz_wszystkie():
    st.session_state["odebrane"] = [r["run_id"] for r in wszystkie_przejazdy]
    st.session_state["pole"] = pole_do_pokazania(wszystkie_przejazdy)


# ---------------------------------------------------------------------------
# Panel demo (krok po kroku)
# ---------------------------------------------------------------------------
krok = 0
if demo:
    krok = st.session_state["krok"]
    with st.container(border=True):
        c1, c2 = st.columns([3, 1.2], gap="large")
        with c1:
            st.markdown(f'<div class="krok-nr">KROK {krok} Z {len(KROKI)}</div>', unsafe_allow_html=True)
            st.markdown(f"### {KROKI[krok - 1][0]}")
            st.write(KROKI[krok - 1][1])
        with c2:
            if krok == 2:
                if st.button("Odbierz wszystkie", type="primary", width="stretch",
                             disabled=bool(st.session_state["odebrane"])):
                    odbierz_wszystkie()
                    st.rerun()
            nav1, nav2 = st.columns(2)
            if nav1.button("← Wstecz", width="stretch", disabled=krok == 1):
                st.session_state["krok"] = krok - 1
                st.rerun()
            if nav2.button("Dalej →", width="stretch",
                           type="primary" if krok != 2 or st.session_state["odebrane"] else "secondary",
                           disabled=krok == len(KROKI)):
                st.session_state["krok"] = krok + 1
                if krok + 1 >= 3 and not st.session_state["odebrane"]:
                    odbierz_wszystkie()
                st.rerun()
            if st.button("Od nowa", width="stretch"):
                for klucz in ("krok", "odebrane", "pole", "ostatni_klik"):
                    st.session_state.pop(klucz, None)
                st.rerun()
        if krok == 2 and st.session_state["odebrane"]:
            go2 = [r for r in przejazdy if r["robot"] == "unitree"]
            walce = [r for r in przejazdy if r["robot"] == "walec"]
            miny = sum(r["wykrycia"] for r in go2)
            zagluszone = sum(not r["osnma_ok"] for r in przejazdy)
            potwierdzone = sum(1 for r in walce if r["odpalenia"])
            st.success(f"Odebrano **{len(przejazdy)} przejazdów**. **Wysokie zagrożenie (CHA):** robot z wykrywaczem dokładnie zbadał "
                       f"{len(go2)} pola i oznaczył {miny} min dla saperów. **Niskie zagrożenie (SHA):** walec sprawdził "
                       f"{len(walce)} pól; na {potwierdzone} mina odpaliła, więc obszar jest potwierdzony i idzie tam robot z wykrywaczem, "
                       f"na pozostałych nic nie odpaliło (dowód do zwolnienia terenu). Każdy plik ze skrótem SHA-256; "
                       f"zagłuszanie GNSS w {zagluszone} przejeździe - ten fragment śladu jest nieuwierzytelniony.")

pola_sprawdzone = {r["field_id"] for r in przejazdy}
st.write("")

# ---------------------------------------------------------------------------
# Mapa + panel boczny
# ---------------------------------------------------------------------------
kol_mapa, kol_bok = st.columns([2.3, 1], gap="large")
WARSTWY = ["Wyniki przejazdów", "Obszary niebezpieczne (IMSMA)"]

with kol_bok:
    if demo:
        warstwa = "Obszary niebezpieczne (IMSMA)" if krok == 1 else "Wyniki przejazdów"
        st.markdown(f"**Mapa: {warstwa.lower()}**")
    else:
        warstwa = st.segmented_control("Mapa", WARSTWY, default="Wyniki przejazdów", key="warstwa") \
            or "Wyniki przejazdów"
    # Bez wyboru daty: zawsze najnowsze zdjęcie Sentinel-2, jakie mamy (dziś 2024).
    rok_podkladu = max(wczytaj_podklad())
    if warstwa == "Obszary niebezpieczne (IMSMA)":
        st.markdown(f"""<div class="legenda">
          <div><span class="kw" style="background:#d03b3b"></span>potwierdzony obszar niebezpieczny (CHA)</div>
          <div><span class="kw" style="background:#fab219"></span>podejrzany obszar niebezpieczny (SHA)</div>
          <div><span class="kw" style="background:#0ca30c"></span>teren już zwolniony (land release)</div>
          <div><span class="kw" style="background:none; border:1px solid #f0efec"></span>granice pól (OpenStreetMap,
               {len(pola)} pól)</div>
          <div class="przypis">Źródło: krajowa baza IMSMA, publiczna mapa Ministerstwa Obrony Ukrainy (Mine Action
               Centre, GICHD), stan na {wczytaj_imsma()["pobrano"]}. Dane są niepełne: brak oznaczenia nie znaczy,
               że teren jest czysty.</div>
        </div>""", unsafe_allow_html=True)
    else:
        st.markdown("""<div class="legenda">
          <div><span class="kw" style="background:#e8772e"></span>robot z wykrywaczem (CHA): mina oznaczona → saperzy</div>
          <div><span class="kw" style="background:#0ca30c"></span>robot z wykrywaczem (CHA): zbadane, bez alarmu</div>
          <div><span class="kw" style="background:#2ba3a0"></span>walec (SHA): nic nie odpaliło, dowód do zwolnienia</div>
          <div><span class="kw" style="background:#d03b3b"></span>walec (SHA): mina odpaliła → obszar potwierdzony, do robota z wykrywaczem</div>
          <div><span class="kw" style="background:none; border:1px solid #8c8c87"></span>jeszcze nie sprawdzone</div>
          <div class="przypis">Kliknij pole z przejazdem, żeby zobaczyć certyfikat.</div>
        </div>""", unsafe_allow_html=True)
    st.markdown(f'<div class="przypis">Zdjęcie: Sentinel-2, {wczytaj_podklad()[rok_podkladu]["data"]}</div>',
                unsafe_allow_html=True)
    if TELEFON:
        st.markdown('<div class="przypis">Mapę przesuwasz i przybliżasz dwoma palcami. '
                    'Jeden palec przewija stronę.</div>', unsafe_allow_html=True)

    if not demo:
        def _wybor_z_listy():
            st.session_state["pole"] = st.session_state["lista_pol"]
        st.selectbox("…albo wybierz pole z przejazdem", sorted(pola_sprawdzone), index=None, key="lista_pol",
                     placeholder="pole z przejazdem robota", on_change=_wybor_z_listy)
        with st.expander("Wczytaj nowe pliki przejazdów z folderu przejazdy/"):
            if st.button("Wczytaj"):
                b = baza.polacz()
                for linia in baza.wczytaj_wszystkie(b):
                    st.text(linia)
                b.close()
                st.cache_data.clear()

with kol_mapa:
    WAGA = {"alarm": 3, "odpalenie": 2, "go2_ok": 1, "walec_ok": 0}
    status_pola = {}
    for r in przejazdy:
        if r["robot"] == "unitree":
            nowy = "alarm" if r["wykrycia"] else "go2_ok"
        else:
            nowy = "odpalenie" if r["odpalenia"] else "walec_ok"
        s = status_pola.get(r["field_id"])
        if s is None or WAGA[nowy] > WAGA[s]:
            status_pola[r["field_id"]] = nowy
    OPIS_STATUSU = {"alarm": "robot z wykrywaczem: alarm, mina oznaczona", "go2_ok": "robot z wykrywaczem: bez alarmu",
                    "walec_ok": "walec: nic nie odpaliło (dowód do zwolnienia)",
                    "odpalenie": "walec: mina odpaliła → obszar potwierdzony, do robota z wykrywaczem",
                    None: "jeszcze nie sprawdzone"}
    KOLOR_STATUSU = {"alarm": POMARANCZOWY, "go2_ok": ZIELONY, "walec_ok": TURKUS, "odpalenie": CZERWONY}

    wybrane = st.session_state.get("pole")
    dane_mapy = []
    for p in pola:
        status = status_pola.get(p["field_id"])
        tylko_mapa = warstwa == "Obszary niebezpieczne (IMSMA)"
        if tylko_mapa:
            kolor, obrys, grubosc = [0, 0, 0, 0], BIALY + [170], 1.0
        else:
            kolor = KOLOR_STATUSU[status] + [190] if status else [0, 0, 0, 0]
            if p["field_id"] == wybrane:
                obrys, grubosc = ZOLTY, 4
            elif status:
                obrys, grubosc = BIALY, 2.5
            else:
                obrys, grubosc = SZARY, 0.6
        dane_mapy.append({
            "field_id": p["field_id"],
            "polygon": [[lon, lat] for lat, lon in json.loads(p["wielokat_latlon"])],
            "kolor": kolor, "obrys": obrys, "grubosc": grubosc,
            "status": OPIS_STATUSU[status],
            "ha": f"{p['powierzchnia_ha'] or 0:.1f} ha".replace(".", ","),
            "imsma": (wspolne.obszar_imsma(p["field_id"]) or {}).get("typ", "poza obszarami SHA/CHA"),
        })
    warstwa_pol = pdk.Layer(
        "PolygonLayer", id="pola", data=dane_mapy, get_polygon="polygon",
        get_fill_color="kolor", get_line_color="obrys", get_line_width="grubosc",
        line_width_units=TEKST("pixels"), stroked=True, filled=True, pickable=True, auto_highlight=True,
        highlight_color=[255, 255, 255, 60], parameters=NAD_ZDJECIEM,
    )
    mapa = pdk.Deck(
        layers=([warstwa_podkladu(rok_podkladu), warstwa_imsma(), warstwa_pol] if tylko_mapa
                else [warstwa_podkladu(rok_podkladu), warstwa_pol, warstwa_imsma(tylko_obrys=True)]),
        initial_view_state=pdk.ViewState(latitude=(OBSZAR["lat_min"] + OBSZAR["lat_max"]) / 2,
                                         longitude=(OBSZAR["lon_min"] + OBSZAR["lon_max"]) / 2,
                                         zoom=zoom_dla(SZEROKOSC_OBSZARU_M * 1.04, 1000, config.SRODEK_LAT),
                                         min_zoom=11, max_zoom=19, max_bounds=granice_mapy()),
        map_provider=None,
        views=[WIDOK_MAPY],
        tooltip={"html": "<b>{field_id}</b> · {ha}<br/>{status}<br/>IMSMA: {imsma}",
                 "style": {"backgroundColor": "#1a1a19", "color": "#f0efec", "fontSize": "13px"}},
    )
    zdarzenie = st.pydeck_chart(mapa, height=720, on_select="rerun", selection_mode="single-object",
                                key="mapa_pol")
    obiekty = (zdarzenie.selection.get("objects", {}) if zdarzenie else {}).get("pola", [])
    klik = obiekty[0]["field_id"] if obiekty else None
    if klik and klik != st.session_state.get("ostatni_klik"):
        st.session_state["pole"] = klik
        st.session_state["ostatni_klik"] = klik
        st.rerun()

st.divider()


# ---------------------------------------------------------------------------
# Lista dla saperów
# ---------------------------------------------------------------------------
def lista_dla_saperow():
    oznaczone = [z for z in zdarzenia if z["typ"] in ("marking", "triggered")]
    st.markdown("### Lista dla saperów")
    if not oznaczone:
        st.info("Brak oznaczonych min w odebranych przejazdach.")
        return
    strony = {"left": "po lewej", "right": "po prawej"}
    wiersze = [{
        "Pole": z["field_id"],
        "Co": "mina oznaczona (robot z wykrywaczem)" if z["typ"] == "marking" else "odpaliła pod walcem: obszar potwierdzony, do zbadania przez robota z wykrywaczem",
        "Czas (UTC)": z["t"].replace("T", " ").replace("Z", ""),
        "Szerokość": round(z["lat"], 7), "Długość": round(z["lon"], 7),
        "Chorągiewka": strony.get(z["side"], "") if z["side"] else "",
        "Pozycja OSNMA": "tak" if z["osnma_ok"] else "częściowo",
        "Przejazd": z["run_id"],
    } for z in oznaczone]
    df = pd.DataFrame(wiersze)
    st.dataframe(df, hide_index=True, width="stretch")
    geo = {"type": "FeatureCollection", "features": [{
        "type": "Feature", "geometry": {"type": "Point", "coordinates": [w["Długość"], w["Szerokość"]]},
        "properties": {k: v for k, v in w.items() if k not in ("Szerokość", "Długość")}} for w in wiersze]}
    d1, d2, _ = st.columns([1, 1, 2])
    d1.download_button("Pobierz CSV", df.to_csv(index=False).encode("utf-8"), "lista_dla_saperow.csv",
                       "text/csv", width="stretch")
    d2.download_button("Pobierz GeoJSON", json.dumps(geo, ensure_ascii=False, indent=1).encode("utf-8"),
                       "lista_dla_saperow.geojson", "application/geo+json", width="stretch")
    st.markdown('<div class="przypis">Robot tylko wykrywa i oznacza. Neutralizację przeprowadza certyfikowany saper. '
                "Pozycje min w demo są symulowane.</div>", unsafe_allow_html=True)


def stopka():
    st.write("")
    st.markdown('<div class="przypis">Przejazdy w demo są symulowane, a miny syntetyczne: pokazujemy, jak działa '
                "system. Status OSNMA pochodzi z danych symulacji. Certyfikat jest materiałem dowodowym dla "
                "operatora rozminowania; o zwolnieniu terenu decyduje operator według standardów IMAS. Dane: "
                "Copernicus Sentinel-2 (zmodyfikowane), Copernicus DEM GLO-30, © współtwórcy OpenStreetMap.</div>",
                unsafe_allow_html=True)


if demo and krok == 1:
    st.info("Najedź na obszar albo pole, żeby zobaczyć jego typ i numer w IMSMA. Kliknij **Dalej →**, żeby roboty "
            "zaczęły pracę.")
    stopka()
    st.stop()

if demo and krok == 2:
    st.info("Kliknij **Dalej →**, żeby zobaczyć certyfikat działki z oznaczonymi minami.")
    stopka()
    st.stop()

if demo and krok == 4:
    lista_dla_saperow()
    stopka()
    st.stop()

# ---------------------------------------------------------------------------
# Certyfikat działki
# ---------------------------------------------------------------------------
pole_id = st.session_state.get("pole")
if not pole_id or pole_id not in pola_sprawdzone:
    st.info("Kliknij pole z przejazdem robota (białe obrysy), żeby zobaczyć certyfikat działki.")
    if not demo:
        lista_dla_saperow()
    stopka()
    st.stop()

pole = next(p for p in pola if p["field_id"] == pole_id)


def _opis_imsma(field_id):
    o = wspolne.obszar_imsma(field_id)
    if not o:
        return "poza obszarami SHA/CHA (mniejsze prawdopodobieństwo)"
    return f"{o['typ']} ({', '.join(o['imsma_id'][:2])})"


przejazdy_pola = [r for r in przejazdy if r["field_id"] == pole_id]

st.markdown(f"### Certyfikat działki {pole_id}")
st.markdown(
    f'<div class="przypis">Powierzchnia {pole["powierzchnia_ha"]:.1f} ha · nachylenie {pole["nachylenie"]:.1f}° '
    f'(Copernicus DEM)'.replace(".", ",", 2) + f' · w IMSMA: {_opis_imsma(pole["field_id"])}</div>',
    unsafe_allow_html=True)
st.write("")

run_id = (st.selectbox("Przejazd", [r["run_id"] for r in przejazdy_pola]) if len(przejazdy_pola) > 1
          else przejazdy_pola[0]["run_id"])
r = next(x for x in przejazdy_pola if x["run_id"] == run_id)
slad = wczytaj_slad(run_id)
zd = [z for z in zdarzenia if z["run_id"] == run_id]
slad_pasa = wspolne.slad_roboczy(slad, r["robot"])
d_anteny = config.ROBOTY[r["robot"]]["antena_do_punktu_m"]
walec = r["robot"] == "walec"

if r["osnma_ok"]:
    st.markdown(f'<div class="status ok"><b>Pozycja uwierzytelniona przez Galileo OSNMA</b>: '
                f'{r["punkty_osnma"]} z {r["liczba_punktow"]} punktów śladu</div>', unsafe_allow_html=True)
else:
    brak = r["liczba_punktow"] - r["punkty_osnma"]
    st.markdown(f'<div class="status uwaga"><b>Ślad niepełnie uwierzytelniony</b>: {brak} z '
                f'{r["liczba_punktow"]} punktów bez uwierzytelnienia Galileo OSNMA (np. zagłuszanie GNSS, jazda na '
                f'odometrii). Ten fragment wymaga weryfikacji.</div>', unsafe_allow_html=True)

if walec:
    st.markdown('<div class="przypis"><b>Zadanie walca: potwierdzić.</b> Obszar podejrzany (SHA, niskie zagrożenie): '
                "walec przejeżdża całe pole; mina przeciwpiechotna naciskowa (PMN-2, PFM-1) odpala pod walcem i obszar "
                "staje się potwierdzony (idzie robot z wykrywaczem i saperzy). Walec nie odpala min przeciwpancernych (np. TM-62), "
                "więc certyfikat nigdy nie mówi „pole czyste”.</div>", unsafe_allow_html=True)
else:
    st.markdown('<div class="przypis"><b>Zadanie robota z wykrywaczem: dokładnie zbadać.</b> Obszar potwierdzony (CHA, wysokie '
                "zagrożenie): wykrywacz metali (cewka Ø 0,30 m) i georadar (GPR, widzi też miny plastikowe) pas po "
                "pasie. Robot tylko wykrywa i oznacza; neutralizację przeprowadza certyfikowany saper.</div>",
                unsafe_allow_html=True)
st.write("")

kol_slad, kol_dane = st.columns([1.4, 1], gap="large")
with kol_slad:
    kawalki, obecny = [], [slad_pasa[0]]
    for a, b in zip(slad_pasa, slad_pasa[1:]):
        if b["osnma"] != a["osnma"]:
            kawalki.append({"path": [[p["lon"], p["lat"]] for p in obecny + [b]],
                            "kolor": ZIELONY if a["osnma"] else ZOLTY})
            obecny = [b]
        else:
            obecny.append(b)
    kawalki.append({"path": [[p["lon"], p["lat"]] for p in obecny],
                    "kolor": ZIELONY if obecny[-1]["osnma"] else ZOLTY})
    punkty_zdarzen = [{
        "pozycja": [z["lon"], z["lat"]], "t": z["t"].replace("T", " ").replace("Z", " UTC"),
        "nazwa": {"detection": "wykrycie (alarm)", "marking": "mina oznaczona: spray + chorągiewka",
                  "triggered": "mina naciskowa odpaliła pod walcem"}[z["typ"]],
        "kolor": (POMARANCZOWY if z["typ"] != "triggered" else CZERWONY) + [255],
        "promien": 0.45 if z["typ"] == "detection" else 0.8,
    } for z in zd]
    obrys = json.loads(pole["wielokat_latlon"])
    lat0 = (min(a for a, _ in obrys) + max(a for a, _ in obrys)) / 2
    lon0 = (min(b for _, b in obrys) + max(b for _, b in obrys)) / 2
    rozpietosc_m = max((max(b for _, b in obrys) - min(b for _, b in obrys)) * 111_320 * math.cos(math.radians(lat0)),
                       (max(a for a, _ in obrys) - min(a for a, _ in obrys)) * 111_320 * 1.4)
    mapa_sladu = pdk.Deck(
        layers=[
            warstwa_podkladu(rok_podkladu, przezroczystosc=0.45),
            pdk.Layer("PolygonLayer", id="obrys_pola",
                      data=[{"polygon": [[lon, lat] for lat, lon in json.loads(pole["wielokat_latlon"])]}],
                      get_polygon="polygon", filled=False, stroked=True, get_line_color=BIALY,
                      get_line_width=2, line_width_units=TEKST("pixels")),
            pdk.Layer("PathLayer", id="slad", data=kawalki, get_path="path", get_color="kolor",
                      get_width=config.ROBOTY[r["robot"]]["szerokosc_pasa_m"], width_units=TEKST("meters"),
                      width_min_pixels=1),
            pdk.Layer("ScatterplotLayer", id="zdarzenia", data=punkty_zdarzen, get_position="pozycja",
                      get_fill_color="kolor", get_line_color=BIALY, get_radius="promien",
                      radius_units=TEKST("meters"), radius_min_pixels=7, stroked=True, filled=True,
                      get_line_width=1.5, line_width_units=TEKST("pixels"), pickable=True),
        ],
        initial_view_state=pdk.ViewState(latitude=lat0, longitude=lon0, min_zoom=12, max_zoom=23,
                                         zoom=zoom_dla(rozpietosc_m * 1.15, 620, lat0), max_bounds=granice_mapy()),
        map_provider=None, views=[WIDOK_MAPY],
        tooltip={"html": "<b>{nazwa}</b><br/>{t}",
                 "style": {"backgroundColor": "#1a1a19", "color": "#f0efec", "fontSize": "13px"}},
    )
    st.pydeck_chart(mapa_sladu, height=520, key=f"slad_{run_id}")
    st.markdown(
        '<div class="legenda"><div><span class="kw" style="background:#0ca30c"></span>pas z pozycją uwierzytelnioną '
        'przez OSNMA &nbsp; <span class="kw" style="background:#fab219"></span>pas bez uwierzytelnienia &nbsp; '
        '<span class="kw" style="background:#e8772e; border-radius:50%"></span>wykrycie / oznaczenie &nbsp; '
        '<span class="kw" style="background:#d03b3b; border-radius:50%"></span>odpalenie pod walcem</div>'
        f'<div class="przypis">Linia pokazuje środek {"walca" if walec else "cewki"}: pozycja anteny Galileo '
        f"przesunięta o {f'{d_anteny:.2f}'.replace('.', ',')} m do przodu wzdłuż kursu robota.</div></div>",
        unsafe_allow_html=True)

with kol_dane:
    start, koniec = datetime.fromisoformat(r["start"][:-1]), datetime.fromisoformat(r["koniec"][:-1])
    minuty = int((koniec - start).total_seconds() // 60)
    a1, a2 = st.columns(2)
    a1.metric("Robot", "z wykrywaczem" if r["robot"] == "unitree" else "walec")
    a2.metric("Czas przejazdu", f"{minuty // 60} h {minuty % 60:02d} min")
    a3, a4 = st.columns(2)
    a3.metric("Sprawdzony pas", ha(pas_m2(r)))
    a4.metric("Odpalenia pod walcem" if walec else "Miny oznaczone", int(r["odpalenia"] if walec else r["wykrycia"]))
    st.caption(f"Przejazd {run_id} · {r['start'].replace('T', ' ').replace('Z', '')} – {r['koniec'][11:19]} UTC "
               f"· ślad {r['dlugosc_m']:.0f} m · {r['liczba_punktow']} punktów")
    if not zd:
        st.success("Sprawdzone na miny przeciwpiechotne." if walec else "Wykrywacz i georadar nie wskazały min na sprawdzonym pasie.")

    st.markdown("**Skrót SHA-256 pliku przejazdu** (odcisk palca danych)")
    st.code(r["sha256"], language=None)
    plik = config.KATALOG / r["plik"]
    b1, b2 = st.columns(2)
    if b1.button("Sprawdź skrót teraz", width="stretch"):
        if not plik.exists():
            st.error("Nie znaleziono pliku przejazdu.")
        elif hashlib.sha256(plik.read_bytes()).hexdigest() == r["sha256"]:
            st.success("Skrót zgodny: plik nie był zmieniany od wczytania do centrum danych.")
        else:
            st.error("Skrót NIEZGODNY: plik został zmieniony po wczytaniu!")
    if plik.exists():
        b2.download_button("Pobierz plik przejazdu", plik.read_bytes(), file_name=f"{run_id}.json",
                           mime="application/json", width="stretch")
    from certyfikat_pdf import certyfikat_pdf
    st.download_button("Pobierz certyfikat (PDF)", certyfikat_pdf(run_id),
                       file_name=f"certyfikat_{pole_id}_{run_id}.pdf", mime="application/pdf", width="stretch")

if not demo:
    st.divider()
    lista_dla_saperow()

stopka()
