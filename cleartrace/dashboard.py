"""
dashboard.py - centrum danych ClearTrace (Streamlit). Działa OFFLINE i w Streamlit Community Cloud.

To jest AGREGACJA DANYCH, bez modelu i bez przewidywania:
  * dane z kosmosu o każdym polu: zmiana zieleni od 2021 (NDVI) i ślady wypalenia (dNBR) z Sentinel-2,
  * wyniki przejazdów robotów: które pola sprawdzono, ile hektarów pasów, gdzie są alarmy,
  * ślad każdego przejazdu z pozycją uwierzytelnioną przez Galileo OSNMA i skrótem SHA-256 pliku,
  * lista oznaczonych min dla saperów (CSV / GeoJSON) i certyfikat działki (PDF).
Robot tylko wykrywa i oznacza miny. Neutralizację przeprowadza certyfikowany saper.

Tryb „Demo dla jury” prowadzi krok po kroku: dane z kosmosu -> przejazdy wpływają do centrum
-> certyfikat działki -> lista dla saperów -> czy dane są prawdziwe (SHA-256).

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

import baza
import config
import wspolne

st.set_page_config(page_title="ClearTrace · centrum danych", layout="wide")

# Kolory statusu pola (zawsze z podpisem w legendzie)
SZARY = [140, 140, 135]
TURKUS = [43, 163, 160]          # walec: sprawdzone na miny naciskowe
ZIELONY = [12, 163, 12]          # Go2: sprawdzone, bez alarmu
POMARANCZOWY = [232, 119, 46]    # Go2: alarm, mina oznaczona, przekazana saperom
CZERWONY = [208, 59, 59]         # walec: mina odpaliła pod walcem
ZOLTY, BIALY = [250, 178, 25], [240, 239, 236]
STATIC = config.KATALOG / "static"
TEKST = pdk.types.String

# Mapę swobodnie przybliżamy i oddalamy: kółkiem myszy, dwoma palcami, podwójnym kliknięciem i klawiszami +/-.
WIDOK_MAPY = pdk.View(type="MapView", controller={"scrollZoom": {"smooth": True, "speed": 0.02},
                                                  "doubleClickZoom": True, "touchZoom": True,
                                                  "keyboard": True, "dragPan": True,
                                                  "dragRotate": False, "touchRotate": False})

st.markdown("""
<style>
  .block-container {padding-top: 1.6rem; padding-bottom: 1rem;}
  .kafel {background: #1a1a19; border-radius: 10px; padding: 14px 18px; height: 100%;}
  .kafel .opis {color: #c3c2b7; font-size: 0.85rem;}
  .kafel .liczba {color: #f0efec; font-size: 1.9rem; font-weight: 600; line-height: 1.2;}
  .kafel .pod {color: #898781; font-size: 0.8rem;}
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
def wczytaj_podklad():
    with open(STATIC / "podklad.json", encoding="utf-8") as f:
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


def zoom_dla(zasieg_m, szerokosc_px, lat):
    """Poziom przybliżenia mapy, przy którym 'zasieg_m' metrów mieści się w 'szerokosc_px' pikselach."""
    return math.log2(78_271.5 * math.cos(math.radians(lat)) * szerokosc_px / zasieg_m)


def kafel(opis, liczba, pod=""):
    st.markdown(f'<div class="kafel"><div class="opis">{opis}</div><div class="liczba">{liczba}</div>'
                f'<div class="pod">{pod}</div></div>', unsafe_allow_html=True)


def ha(m2):
    """Metry kwadratowe -> czytelny tekst."""
    return f"{m2 / 10_000:.2f} ha".replace(".", ",") if m2 >= 1000 else f"{m2:.0f} m²"


def pas_m2(r):
    """Powierzchnia sprawdzonego pasa: długość śladu × szerokość walca / cewki (przybliżenie)."""
    return r["dlugosc_m"] * config.ROBOTY[r["robot"]]["szerokosc_pasa_m"]


def odmiana(n, jeden, kilka, wiele):
    """Polska odmiana: 1 pole, 2 pola, 5 pól."""
    if n == 1:
        return f"{n} {jeden}"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} {kilka}"
    return f"{n} {wiele}"


def nazwa_robota(robot):
    return "Unitree Go2" if robot == "unitree" else "walec"


def kolejnosc_demo(przejazdy):
    """Kolejność przejazdów w demo: najpierw czysty walec, potem Go2 z alarmami, zagłuszanie, reszta."""
    def klucz(r):
        if r["robot"] == "walec" and r["odpalenia"] == 0 and r["osnma_ok"]:
            return (0, r["start"])
        if r["robot"] == "unitree" and r["wykrycia"] > 0:
            return (1, r["start"])
        if not r["osnma_ok"]:
            return (2, r["start"])
        return (3, r["start"])
    return [r["run_id"] for r in sorted(przejazdy, key=klucz)]


# ---------------------------------------------------------------------------
# Stan: tryb demo albo pełny widok
# ---------------------------------------------------------------------------
przygotuj_baze()
pola = wczytaj_pola()
wszystkie_przejazdy = wczytaj_przejazdy()
wszystkie_zdarzenia = wczytaj_zdarzenia()
KOLEJKA = kolejnosc_demo(wszystkie_przejazdy)

st.session_state.setdefault("krok", 1)
st.session_state.setdefault("odebrane", [])

st.markdown("## ClearTrace · centrum danych")
st.caption(f"Pola rolne w okolicach Izium (obwód charkowski) · obszar 10 × 10 km · środek {config.SRODEK_LAT} N, "
           f"{config.SRODEK_LON} E · dane: Copernicus Sentinel-2 · pozycje robotów uwierzytelnione przez Galileo OSNMA")

tryb = st.segmented_control("Widok", ["Demo dla jury", "Pełny widok operatora"], default="Demo dla jury",
                            key="tryb", label_visibility="collapsed") or "Demo dla jury"
demo = tryb == "Demo dla jury"

KROKI = [
    ("Dane z kosmosu", "Copernicus Sentinel-2 pokazuje, jak zmieniło się każde pole od 2021: czy przestało być "
     "zielone (porzucone) albo czy się paliło. To nie wykrywa min - mówi tylko, gdzie warto zacząć. Jawna reguła: "
     "pole z wyraźną zmianą -> Go2 z wykrywaczem metali i georadarem, pole bez zmian -> tani walec."),
    ("Przejazdy wpływają do centrum", "Każdy robot po pracy oddaje plik przejazdu: ślad z pozycją uwierzytelnioną "
     "przez Galileo OSNMA i miejsca wykrytych min. Kliknij „Odbierz przejazd z robota” i patrz, jak zmienia się mapa "
     "i liczby u góry."),
    ("Certyfikat działki", "Dla każdego przejazdu powstaje certyfikat: pas, który robot naprawdę sprawdził, "
     "oznaczone miny, status Galileo OSNMA i odcisk SHA-256 pliku. To materiał dla operatora rozminowania."),
    ("Lista dla saperów", "Robot tylko wykrywa i oznacza miny (spray + chorągiewka). Saperzy dostają gotową listę "
     "punktów i wchodzą tylko tam, gdzie są alarmy. Do pobrania jako CSV albo GeoJSON."),
    ("Czy dane są prawdziwe?", "Skrót SHA-256 to odcisk palca pliku. Zmień w pliku jeden znak, a skrót przestanie "
     "się zgadzać - widać, że ktoś poprawiał dane po przejeździe."),
]

if demo:
    widoczne_id = [r for r in KOLEJKA if r in st.session_state["odebrane"]]
else:
    widoczne_id = [r["run_id"] for r in wszystkie_przejazdy]
przejazdy = [r for r in wszystkie_przejazdy if r["run_id"] in widoczne_id]
zdarzenia = [z for z in wszystkie_zdarzenia if z["run_id"] in widoczne_id]


def odbierz_kolejny():
    zostalo = [r for r in KOLEJKA if r not in st.session_state["odebrane"]]
    if zostalo:
        st.session_state["odebrane"].append(zostalo[0])
        r = next(x for x in wszystkie_przejazdy if x["run_id"] == zostalo[0])
        if r["robot"] == "unitree" and r["wykrycia"]:
            st.session_state["pole"] = r["field_id"]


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
                zostalo = len(KOLEJKA) - len(st.session_state["odebrane"])
                if st.button(f"Odbierz przejazd z robota ({zostalo} czeka)", type="primary", width="stretch",
                             disabled=zostalo == 0):
                    odbierz_kolejny()
                    st.rerun()
                if st.button("Odbierz wszystkie", width="stretch", disabled=zostalo == 0):
                    for _ in range(zostalo):
                        odbierz_kolejny()
                    st.rerun()
            nav1, nav2 = st.columns(2)
            if nav1.button("← Wstecz", width="stretch", disabled=krok == 1):
                st.session_state["krok"] = krok - 1
                st.rerun()
            if nav2.button("Dalej →", width="stretch", type="primary" if krok != 2 else "secondary",
                           disabled=krok == len(KROKI)):
                st.session_state["krok"] = krok + 1
                if krok + 1 >= 3 and not any(
                        x["robot"] == "unitree" and x["wykrycia"] and x["run_id"] in st.session_state["odebrane"]
                        for x in wszystkie_przejazdy):
                    while len(st.session_state["odebrane"]) < len(KOLEJKA) and not st.session_state.get("pole"):
                        odbierz_kolejny()
                st.rerun()
            if st.button("Od nowa", width="stretch"):
                for klucz in ("krok", "odebrane", "pole", "ostatni_klik"):
                    st.session_state.pop(klucz, None)
                st.rerun()
        if krok == 2 and st.session_state["odebrane"]:
            ost = st.session_state["odebrane"][-1]
            r = next(x for x in wszystkie_przejazdy if x["run_id"] == ost)
            if r["robot"] == "unitree":
                wynik = f"{r['wykrycia']} alarm(y), miny oznaczone" if r["wykrycia"] else "bez alarmów"
            else:
                wynik = f"{r['odpalenia']} mina odpaliła pod walcem" if r["odpalenia"] else "nic nie odpaliło"
            osnma = ("OSNMA: wszystkie punkty uwierzytelnione" if r["osnma_ok"] else
                     f"OSNMA: {r['liczba_punktow'] - r['punkty_osnma']} punktów bez uwierzytelnienia (zagłuszanie)")
            st.success(f"Odebrano **{ost}** · {nazwa_robota(r['robot'])} · pole {r['field_id']} · "
                       f"{r['liczba_punktow']} punktów śladu · {wynik} · {osnma} · SHA-256 {r['sha256'][:16]}…")

# ---------------------------------------------------------------------------
# Liczby (agregacja)
# ---------------------------------------------------------------------------
pola_sprawdzone = {r["field_id"] for r in przejazdy}
pow_pasow = sum(pas_m2(r) for r in przejazdy)
alarmy = sum(r["wykrycia"] for r in przejazdy if r["robot"] == "unitree")
odpalenia = sum(r["odpalenia"] for r in przejazdy)
punkty = sum(r["liczba_punktow"] for r in przejazdy)
punkty_osnma = sum(r["punkty_osnma"] for r in przejazdy)
go2_pol = sum(p["robot"] == "unitree" for p in pola)
pow_obszaru = sum(p["powierzchnia_ha"] or 0 for p in pola)

k1, k2, k3, k4 = st.columns(4)
with k1:
    kafel("Pola w obszarze", f"{len(pola)}",
          f"{pow_obszaru:,.0f} ha".replace(",", " ") + f" · Go2: {odmiana(go2_pol, 'pole', 'pola', 'pól')}, "
          f"walec: {len(pola) - go2_pol}")
with k2:
    kafel("Sprawdzone przez roboty", odmiana(len(pola_sprawdzone), "pole", "pola", "pól"),
          f"{ha(pow_pasow)} pasów · {odmiana(len(przejazdy), 'przejazd', 'przejazdy', 'przejazdów')}")
with k3:
    kafel("Miny oznaczone, przekazane saperom", f"{alarmy}",
          f"Go2: spray + chorągiewka · pod walcem odpaliło: {odpalenia}")
with k4:
    kafel("Ślad uwierzytelniony (Galileo OSNMA)", f"{punkty_osnma / punkty:.0%}" if punkty else "–",
          f"{punkty_osnma} z {punkty} punktów śladu" if punkty else "brak przejazdów")
st.write("")

# ---------------------------------------------------------------------------
# Mapa + panel boczny
# ---------------------------------------------------------------------------
kol_mapa, kol_bok = st.columns([2.3, 1], gap="large")
WARSTWY = ["Wyniki przejazdów", "Zmiany z Sentinel-2"]

with kol_bok:
    if demo:
        warstwa = "Zmiany z Sentinel-2" if krok == 1 else "Wyniki przejazdów"
        st.markdown(f"**Mapa: {warstwa.lower()}**")
    else:
        warstwa = st.segmented_control("Mapa", WARSTWY, default="Wyniki przejazdów", key="warstwa") \
            or "Wyniki przejazdów"
    rok_podkladu = st.segmented_control("Zdjęcie Sentinel-2", ["2021", "2024"], default="2024",
                                        key="podklad") or "2024"
    if warstwa == "Zmiany z Sentinel-2":
        st.markdown(f"""<div class="legenda">
          <div><span class="kw" style="background:#e8772e"></span>wyraźna zmiana od 2021 (spadek zieleni NDVI
               ≤ {config.PROG_SPADEK_NDVI:+.2f} albo wypalenie dNBR ≥ {config.PROG_DNBR:+.2f}) → Go2</div>
          <div><span class="kw" style="background:#2ba3a0"></span>bez wyraźnych zmian → walec</div>
          <div class="przypis">To są tylko dane z satelity (10 m na piksel), nie wykrywanie min. Reguła ustala
               rodzaj sprawdzenia; o terenie decyduje operator rozminowania.</div>
        </div>""", unsafe_allow_html=True)
    else:
        st.markdown("""<div class="legenda">
          <div><span class="kw" style="background:#e8772e"></span>Go2: alarm, mina oznaczona → saperzy</div>
          <div><span class="kw" style="background:#0ca30c"></span>Go2: sprawdzony pas bez alarmu</div>
          <div><span class="kw" style="background:#2ba3a0"></span>walec: sprawdzone na miny naciskowe</div>
          <div><span class="kw" style="background:#d03b3b"></span>walec: mina odpaliła pod walcem</div>
          <div><span class="kw" style="background:none; border:1px solid #8c8c87"></span>jeszcze nie sprawdzone</div>
          <div class="przypis">Kliknij pole z przejazdem, żeby zobaczyć certyfikat.</div>
        </div>""", unsafe_allow_html=True)
    st.markdown(f'<div class="przypis">Zdjęcie: Sentinel-2, {wczytaj_podklad()[rok_podkladu]["data"]}</div>',
                unsafe_allow_html=True)

    if przejazdy:
        tabela = pd.DataFrame([{
            "Przejazd": r["run_id"], "Robot": "Go2" if r["robot"] == "unitree" else "walec",
            "Pole": r["field_id"], "Pas": ha(pas_m2(r)),
            "Alarmy": r["wykrycia"] if r["robot"] == "unitree" else r["odpalenia"],
            "OSNMA": "100%" if r["osnma_ok"] else f"{r['punkty_osnma'] / r['liczba_punktow']:.0%}",
        } for r in reversed(przejazdy)])
        st.write("")
        st.markdown("**Odebrane przejazdy**")
        st.dataframe(tabela, hide_index=True, width="stretch", height=min(36 * (len(tabela) + 1) + 4, 300))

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
    OPIS_STATUSU = {"alarm": "Go2: alarm, mina oznaczona", "go2_ok": "Go2: bez alarmu",
                    "walec_ok": "walec: sprawdzone na miny naciskowe", "odpalenie": "walec: mina odpaliła",
                    None: "jeszcze nie sprawdzone"}
    KOLOR_STATUSU = {"alarm": POMARANCZOWY, "go2_ok": ZIELONY, "walec_ok": TURKUS, "odpalenie": CZERWONY}

    wybrane = st.session_state.get("pole")
    dane_mapy = []
    for p in pola:
        status = status_pola.get(p["field_id"])
        if warstwa == "Zmiany z Sentinel-2":
            kolor = (POMARANCZOWY if p["robot"] == "unitree" else TURKUS) + [120]
        else:
            kolor = KOLOR_STATUSU[status] + [190] if status else [0, 0, 0, 0]
        if p["field_id"] == wybrane and warstwa != "Zmiany z Sentinel-2":
            obrys, grubosc = ZOLTY, 4
        elif status and warstwa != "Zmiany z Sentinel-2":
            obrys, grubosc = BIALY, 2.5
        else:
            obrys, grubosc = SZARY, 0.6
        dane_mapy.append({
            "field_id": p["field_id"],
            "polygon": [[lon, lat] for lat, lon in json.loads(p["wielokat_latlon"])],
            "kolor": kolor, "obrys": obrys, "grubosc": grubosc,
            "status": OPIS_STATUSU[status],
            "zmiana": wspolne.powod_przydzialu(p),
            "robot": "Go2 z wykrywaczem i GPR" if p["robot"] == "unitree" else "walec",
        })
    warstwa_pol = pdk.Layer(
        "PolygonLayer", id="pola", data=dane_mapy, get_polygon="polygon",
        get_fill_color="kolor", get_line_color="obrys", get_line_width="grubosc",
        line_width_units=TEKST("pixels"), stroked=True, filled=True, pickable=True, auto_highlight=True,
        highlight_color=[255, 255, 255, 60],
    )
    mapa = pdk.Deck(
        layers=[warstwa_podkladu(rok_podkladu), warstwa_pol],
        initial_view_state=pdk.ViewState(latitude=config.SRODEK_LAT, longitude=config.SRODEK_LON,
                                         zoom=zoom_dla(config.BOK_OBSZARU_M * 1.06, 720, config.SRODEK_LAT),
                                         min_zoom=9, max_zoom=19),
        map_provider=None,
        views=[WIDOK_MAPY],
        tooltip={"html": "<b>{field_id}</b><br/>{status}<br/>Sentinel-2: {zmiana}<br/>robot wg reguły: {robot}",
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
        "Co": "mina oznaczona (Go2)" if z["typ"] == "marking" else "odpaliła pod walcem: sprawdzić okolicę",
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
    st.info("Najedź na pole, żeby zobaczyć dane z Sentinel-2. Kliknij **Dalej →**, żeby roboty zaczęły pracę.")
    stopka()
    st.stop()

if demo and krok == 2:
    st.info("Odbierz kilka przejazdów, potem kliknij **Dalej →**, żeby zobaczyć certyfikat działki.")
    stopka()
    st.stop()

if demo and krok == 4:
    lista_dla_saperow()
    stopka()
    st.stop()

# ---------------------------------------------------------------------------
# Krok 5: czy dane są prawdziwe (SHA-256)
# ---------------------------------------------------------------------------
if demo and krok == 5:
    run_id = next((r["run_id"] for r in przejazdy if r["wykrycia"]), przejazdy[0]["run_id"] if przejazdy else None)
    if not run_id:
        st.info("Najpierw odbierz przejazd w kroku 2.")
        st.stop()
    r = next(x for x in przejazdy if x["run_id"] == run_id)
    plik = config.KATALOG / r["plik"]
    oryginal = plik.read_bytes()
    zmieniony = oryginal.replace(b'"osnma": true', b'"osnma": false', 1)
    st.markdown(f"### Odcisk palca pliku przejazdu {run_id}")
    a, b = st.columns(2, gap="large")
    with a:
        st.markdown("**Oryginalny plik z robota.** Skrót zapisany w centrum danych w chwili odebrania:")
        st.code(r["sha256"], language=None)
        ok = hashlib.sha256(oryginal).hexdigest() == r["sha256"]
        st.markdown(f'<div class="status {"ok" if ok else "zle"}"><b>'
                    f'{"Skrót zgodny: plik nie był zmieniany." if ok else "Skrót niezgodny!"}</b></div>',
                    unsafe_allow_html=True)
    with b:
        st.markdown("**Ktoś zmienia jeden znak:** w pierwszym punkcie śladu `\"osnma\": true` na `false`. "
                    "Skrót zmienionego pliku:")
        if st.toggle("Pokaż skutek zmiany", key="pokaz_zmiane"):
            st.code(hashlib.sha256(zmieniony).hexdigest(), language=None)
            st.markdown('<div class="status zle"><b>Skrót NIEZGODNY: widać, że plik zmieniono po przejeździe.</b>'
                        '</div>', unsafe_allow_html=True)
    st.markdown('<div class="przypis">OSNMA uwierzytelnia sygnał Galileo w odbiorniku (wykrywa podrobiony sygnał), '
                "a SHA-256 pilnuje, żeby nikt nie poprawił zapisu po fakcie w centrum danych. Ochrona zapisu już "
                "w robocie wymaga odbiornika, który sam podpisuje dane.</div>", unsafe_allow_html=True)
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
przejazdy_pola = [r for r in przejazdy if r["field_id"] == pole_id]

st.markdown(f"### Certyfikat działki {pole_id}")
st.markdown(
    f'<div class="przypis">Powierzchnia {pole["powierzchnia_ha"]:.1f} ha · Sentinel-2: '.replace(".", ",") +
    f'{wspolne.powod_przydzialu(pole)} · nachylenie {pole["nachylenie"]:.1f}° · robot wg reguły: '.replace(".", ",") +
    f'{"Go2 z wykrywaczem i GPR" if pole["robot"] == "unitree" else "walec"}</div>', unsafe_allow_html=True)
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
    st.markdown('<div class="przypis"><b>Zakres sprawdzenia:</b> walec, miny przeciwpiechotne naciskowe '
                "(PMN-2, PFM-1). Walec nie odpala min przeciwpancernych (np. TM-62), więc certyfikat nigdy nie mówi "
                "„pole czyste”.</div>", unsafe_allow_html=True)
else:
    st.markdown('<div class="przypis"><b>Zakres sprawdzenia:</b> Go2 z wykrywaczem metali (cewka Ø 0,30 m) i '
                "georadarem (GPR), który widzi też miny plastikowe. Robot tylko wykrywa i oznacza; neutralizację "
                "przeprowadza certyfikowany saper.</div>", unsafe_allow_html=True)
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
    lat0 = sum(p["lat"] for p in slad_pasa) / len(slad_pasa)
    lon0 = sum(p["lon"] for p in slad_pasa) / len(slad_pasa)
    mapa_sladu = pdk.Deck(
        layers=[
            warstwa_podkladu(rok_podkladu, przezroczystosc=0.45),
            pdk.Layer("PolygonLayer", id="obrys_pola",
                      data=[{"polygon": [[lon, lat] for lat, lon in json.loads(pole["wielokat_latlon"])]}],
                      get_polygon="polygon", filled=False, stroked=True, get_line_color=BIALY,
                      get_line_width=2, line_width_units=TEKST("pixels")),
            pdk.Layer("PathLayer", id="slad", data=kawalki, get_path="path", get_color="kolor",
                      get_width=1.6 if walec else 1.0, width_units=TEKST("pixels")),
            pdk.Layer("ScatterplotLayer", id="zdarzenia", data=punkty_zdarzen, get_position="pozycja",
                      get_fill_color="kolor", get_line_color=BIALY, get_radius="promien",
                      radius_units=TEKST("meters"), stroked=True, filled=True,
                      get_line_width=1.5, line_width_units=TEKST("pixels"), pickable=True),
        ],
        initial_view_state=pdk.ViewState(latitude=lat0, longitude=lon0, min_zoom=12, max_zoom=23,
                                         zoom=zoom_dla(42, 520, lat0)),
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
    a1.metric("Robot", "Go2" if r["robot"] == "unitree" else "Walec")
    a2.metric("Czas przejazdu", f"{minuty // 60} h {minuty % 60:02d} min")
    a3, a4 = st.columns(2)
    a3.metric("Sprawdzony pas", ha(pas_m2(r)))
    a4.metric("Odpalenia pod walcem" if walec else "Miny oznaczone", int(r["odpalenia"] if walec else r["wykrycia"]))
    st.caption(f"Przejazd {run_id} · {r['start'].replace('T', ' ').replace('Z', '')} – {r['koniec'][11:19]} UTC "
               f"· ślad {r['dlugosc_m']:.0f} m · {r['liczba_punktow']} punktów")
    if not zd:
        st.success("Sprawdzone na miny przeciwpiechotne naciskowe: walec nic nie odpalił. To nie wyklucza min "
                   "przeciwpancernych." if walec else "Wykrywacz i georadar nie wskazały min na sprawdzonym pasie.")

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
