"""
dashboard.py - dashboard centrum danych ClearTrace (Streamlit). Działa OFFLINE.

Co pokazuje:
  * mapę działek na prawdziwym zdjęciu Sentinel-2, pokolorowaną priorytetem
    (przełącznik: PRZED nauką / PO nauce),
  * wykres trafności modelu (rośnie z każdym przejazdem robotów),
  * po kliknięciu pola - CERTYFIKAT DZIAŁKI: ślad przejazdu na mapie, detekcje i neutralizacje,
    skrót SHA-256 pliku przejazdu (z możliwością sprawdzenia na żywo) i status Galileo OSNMA.

Dlaczego offline działa: mapy rysuje deck.gl wbudowany w Streamlit, a podkładem nie są
kafelki z internetu, tylko nasze zdjęcie Sentinel-2 (static/, z podklad_mapy.py).

Uruchomienie (z folderu cleartrace/):
  ..\\.venv\\Scripts\\python -m streamlit run dashboard.py
i w przeglądarce: http://localhost:8501
"""

import hashlib
import json
import math
from datetime import datetime

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

import baza
import config
import wspolne

st.set_page_config(page_title="ClearTrace · centrum danych", layout="wide")

# Kolory: czerwony = wysoki priorytet, zielony = niski (zawsze z podpisem w legendzie)
CZERWONY, ZIELONY = [208, 59, 59], [12, 163, 12]
POMARANCZOWY, NIEBIESKI, BIALY = [250, 178, 25], [57, 135, 229], [240, 239, 236]
STATIC = config.KATALOG / "static"

# pydeck zamienia każdy napis na "wyrażenie" (np. nazwę kolumny danych). Napisy, które mają zostać
# zwykłym tekstem (np. jednostki "pixels"/"meters"), trzeba oznaczyć - inaczej mapa się nie narysuje.
TEKST = pdk.types.String

# Mapę swobodnie przybliżamy i oddalamy: kółkiem myszy, dwoma palcami (touchpad, telefon),
# podwójnym kliknięciem i klawiszami +/-. Przesuwanie: przeciągnięcie myszą. Bez obracania mapy.
# Żeby przewinąć stronę w dół, kręć kółkiem obok mapy (np. nad wykresem po prawej).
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
  .legenda span.kw {display:inline-block; width:14px; height:14px; border-radius:3px;
                    margin-right:8px; vertical-align:-2px;}
  .legenda div {margin-bottom: 6px; color: #c3c2b7;}
  .przypis {color: #898781; font-size: 0.78rem;}
</style>""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Dane (z pamięcią podręczną - liczone raz, nie przy każdym kliknięciu)
# ---------------------------------------------------------------------------
def przygotuj_baze():
    """Jeśli bazy nie ma albo jest pusta - buduje ją z pola.json, priorytety.json i plików przejazdów."""
    b = baza.polacz()
    if b.execute("SELECT COUNT(*) FROM pola").fetchone()[0] == 0:
        baza.zaladuj_pola(b)
    if b.execute("SELECT COUNT(*) FROM przejazdy").fetchone()[0] == 0:
        baza.wczytaj_wszystkie(b)
    b.close()


@st.cache_data
def wczytaj_pola():
    b = baza.polacz()
    wiersze = b.execute(
        """SELECT p.*, COUNT(r.run_id) AS przejazdow FROM pola p
           LEFT JOIN przejazdy r ON r.field_id = p.field_id GROUP BY p.field_id""").fetchall()
    b.close()
    return [dict(w) for w in wiersze]


@st.cache_data
def wczytaj_przejazdy():
    b = baza.polacz()
    wiersze = b.execute(
        """SELECT r.run_id, r.field_id, r.robot, r.start, r.koniec, r.liczba_punktow, r.punkty_osnma,
                  r.osnma_ok, r.dlugosc_m, r.sha256, r.plik, r.wczytano,
                  SUM(z.typ = 'detection') AS detekcje, SUM(z.typ = 'neutralization') AS neutralizacje
           FROM przejazdy r LEFT JOIN zdarzenia z ON z.run_id = r.run_id
           GROUP BY r.run_id ORDER BY r.start""").fetchall()
    b.close()
    return [dict(w) for w in wiersze]


@st.cache_data
def wczytaj_slad_i_zdarzenia(run_id):
    b = baza.polacz()
    slad = json.loads(b.execute("SELECT slad FROM przejazdy WHERE run_id = ?", (run_id,)).fetchone()[0])
    zdarzenia = []
    for w in b.execute("SELECT typ, t, lat, lon, dodatkowe FROM zdarzenia WHERE run_id = ? ORDER BY t",
                       (run_id,)).fetchall():
        z = dict(w)
        z["side"] = json.loads(z.pop("dodatkowe") or "{}").get("side")   # strona ładunku (tylko Unitree)
        zdarzenia.append(z)
    b.close()
    return slad, zdarzenia


@st.cache_data
def wczytaj_priorytety():
    with open(config.PRIORYTETY_JSON, encoding="utf-8") as f:
        return json.load(f)


@st.cache_data
def wczytaj_podklad():
    with open(STATIC / "podklad.json", encoding="utf-8") as f:
        return json.load(f)


def warstwa_podkladu(rok, przezroczystosc=1.0):
    """Zdjęcie Sentinel-2 jako warstwa mapy (zamiast map z internetu)."""
    p = wczytaj_podklad()[rok]
    # Obraz pobiera przeglądarka z LOKALNEGO serwera Streamlit (/app/static/...), raz, potem z pamięci.
    # Pełny adres (np. http://localhost:8501/...) - inaczej pydeck wkleja cały plik (kilka MB)
    # do strony przy każdym kliknięciu. Adres serwera bierzemy z nagłówka zapytania przeglądarki.
    serwer = st.context.headers.get("Host", "localhost:8501")
    # Lokalnie http, w Streamlit Cloud https (inaczej przeglądarka zablokuje obraz jako „mixed content”).
    lokalnie = serwer.startswith(("localhost", "127.0.0.1"))
    schemat = st.context.headers.get("X-Forwarded-Proto", "http" if lokalnie else "https")
    # Streamlit Community Cloud serwuje aplikację pod ścieżką /~/+/ (bez niej dostajemy przekierowanie na HTML).
    prefiks = "/~/+" if serwer.endswith(".streamlit.app") else ""
    return pdk.Layer("BitmapLayer", id="podklad", image=f"{schemat}://{serwer}{prefiks}/app/static/{p['plik']}",
                     bounds=p["granice"], opacity=przezroczystosc)


def zoom_dla(zasieg_m, szerokosc_px, lat):
    """Poziom przybliżenia mapy, przy którym 'zasieg_m' metrów mieści się w 'szerokosc_px' pikselach."""
    # deck.gl: przy przybliżeniu 0 cała Ziemia ma 512 px, czyli ok. 78 271 m na piksel na równiku
    return math.log2(78_271.5 * math.cos(math.radians(lat)) * szerokosc_px / zasieg_m)


def kafel(opis, liczba, pod=""):
    st.markdown(f'<div class="kafel"><div class="opis">{opis}</div><div class="liczba">{liczba}</div>'
                f'<div class="pod">{pod}</div></div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Nagłówek i liczby
# ---------------------------------------------------------------------------
przygotuj_baze()
pola = wczytaj_pola()
przejazdy = wczytaj_przejazdy()
priorytety = wczytaj_priorytety()
srednia = priorytety["trafnosc_srednia"]

st.markdown("## ClearTrace · centrum danych")
st.caption(f"Pola rolne w okolicach Izium (obwód charkowski) · obszar 10 × 10 km · środek {config.SRODEK_LAT} N, "
           f"{config.SRODEK_LON} E · zdjęcia Copernicus Sentinel-2 · pozycje robotów podpisane przez Galileo OSNMA")

wysokie_przed = sum(p["priorytet_przed"] == "wysoki" for p in pola)
wysokie_po = sum(p["priorytet_po"] == "wysoki" for p in pola)
z_minami = sum(1 for r in przejazdy if (r["detekcje"] or 0) + (r["neutralizacje"] or 0) > 0)
k1, k2, k3, k4 = st.columns(4)
with k1:
    kafel("Działki w obszarze", f"{len(pola)}", "granice z OpenStreetMap, ok. 300 × 300 m")
with k2:
    kafel("Wysoki priorytet → Unitree", f"{wysokie_przed} → {wysokie_po}",
          f"przed nauką → po nauce · reszta ({len(pola) - wysokie_po}) jedzie tani walec")
with k3:
    kafel("Trafność modelu", f"{srednia[0]['trafnosc_srednia']:.0%} → {srednia[-1]['trafnosc_srednia']:.0%}",
          f"po {srednia[-1]['sprawdzonych_pol']} polach sprawdzonych przez roboty")
with k4:
    kafel("Przejazdy robotów", f"{len(przejazdy)}", f"{z_minami} z minami · każdy z podpisanym śladem")
st.write("")

# ---------------------------------------------------------------------------
# Mapa priorytetów + panel boczny
# ---------------------------------------------------------------------------
kol_mapa, kol_bok = st.columns([2.3, 1], gap="large")

# Trzeci widok mapy: model douczony na plikach przejazdów z bazy (krok4_nauka_z_przejazdow.py)
po_przejazdach = {p["field_id"]: p for p in priorytety["pola"] if "priorytet_przejazdy" in p}
WIDOKI = ["Przed nauką", "Po nauce"] + (["Po przejazdach"] if po_przejazdach else [])

with kol_bok:
    widok = st.segmented_control("Mapa priorytetów", WIDOKI, default="Przed nauką",
                                 key="widok") or "Przed nauką"
    if widok == "Po przejazdach":
        nz = priorytety.get("nauka_z_przejazdow", {})
        st.markdown(f'<div class="przypis">Model douczony na {nz.get("pol_z_przejazdow", "?")} polach z plików '
                    f'przejazdów (z minami: {nz.get("w_tym_z_minami", "?")}). Zmienione priorytety względem '
                    f'„Po nauce”: {nz.get("zmienionych_priorytetow", "?")}.</div>', unsafe_allow_html=True)
    rok_podkladu = st.segmented_control("Zdjęcie Sentinel-2", ["2021", "2024"], default="2024",
                                        key="podklad") or "2024"
    st.markdown(f"""<div class="legenda">
      <div><span class="kw" style="background:#d03b3b"></span>wysoki priorytet → Unitree z wykrywaczem</div>
      <div><span class="kw" style="background:#0ca30c"></span>niski priorytet → tani robot z walcem</div>
      <div><span class="kw" style="background:none; border:2px solid #f0efec"></span>pole z przejazdem robota
           (kliknij, żeby zobaczyć certyfikat)</div>
      <div class="przypis">Zdjęcie: Sentinel-2, {wczytaj_podklad()[rok_podkladu]['data']}</div>
    </div>""", unsafe_allow_html=True)

    # Wykres trafności: średnia z wielu powtórzeń + pasmo (połowa powtórzeń)
    df = pd.DataFrame(srednia)
    df["srednia"] = df["trafnosc_srednia"] * 100
    df["p25"], df["p75"] = df["trafnosc_p25"] * 100, df["trafnosc_p75"] * 100
    os_x = alt.X("sprawdzonych_pol:Q", title="pola sprawdzone przez roboty")
    pasmo = alt.Chart(df).mark_area(opacity=0.25, color="#3987e5").encode(
        os_x, alt.Y("p25:Q", scale=alt.Scale(domain=[40, 100]), title="trafność zrównoważona [%]"), y2="p75:Q")
    linia = alt.Chart(df).mark_line(color="#3987e5", strokeWidth=2.5,
                                    point=alt.OverlayMarkDef(size=70, filled=True, color="#3987e5")).encode(
        os_x, alt.Y("srednia:Q"),
        tooltip=[alt.Tooltip("sprawdzonych_pol:Q", title="sprawdzonych pól"),
                 alt.Tooltip("srednia:Q", title="trafność [%]", format=".0f")])
    rzut = alt.Chart(pd.DataFrame({"y": [50]})).mark_rule(color="#898781", strokeDash=[4, 4]).encode(y="y:Q")
    st.markdown("**Model uczy się z każdym przejazdem**")
    st.altair_chart((pasmo + linia + rzut).properties(height=230), width="stretch")
    st.markdown(f'<div class="przypis">Średnia z {config.POWTORZENIA} powtórzeń, przerywana linia = rzut monetą. '
                "Etykiety min są syntetyczne: wykres pokazuje mechanizm uczenia, nie prawdziwe miny.</div>",
                unsafe_allow_html=True)

with kol_mapa:
    def priorytet_i_ryzyko(p):
        """Priorytet i ryzyko pola w wybranym widoku mapy."""
        if widok == "Po przejazdach" and p["field_id"] in po_przejazdach:
            q = po_przejazdach[p["field_id"]]
            return q["priorytet_przejazdy"], q["ryzyko_przejazdy"]
        if widok == "Przed nauką":
            return p["priorytet_przed"], p["ryzyko_przed"]
        return p["priorytet_po"], p["ryzyko_po"]

    wybrane = st.session_state.get("pole")
    dane_mapy = []
    for p in pola:
        priorytet, ryzyko_pola = priorytet_i_ryzyko(p)
        kolor = CZERWONY if priorytet == "wysoki" else ZIELONY
        if p["field_id"] == wybrane:
            obrys, grubosc = POMARANCZOWY, 4
        elif p["przejazdow"]:
            obrys, grubosc = BIALY, 2.5
        else:
            obrys, grubosc = [13, 13, 13], 0.5
        dane_mapy.append({
            "field_id": p["field_id"],
            "polygon": [[lon, lat] for lat, lon in json.loads(p["wielokat_latlon"])],
            "kolor": kolor + [150], "obrys": obrys, "grubosc": grubosc,
            "priorytet": priorytet, "ryzyko": f"{ryzyko_pola:.0%}",
            "robot": "Unitree z wykrywaczem" if priorytet == "wysoki" else "walec",
            "przejazdow": p["przejazdow"],
        })
    warstwa_pol = pdk.Layer(
        "PolygonLayer", id="pola", data=dane_mapy, get_polygon="polygon",
        get_fill_color="kolor", get_line_color="obrys", get_line_width="grubosc",
        line_width_units=TEKST("pixels"), stroked=True, filled=True, pickable=True, auto_highlight=True,
        highlight_color=[255, 255, 255, 60],
    )
    mapa = pdk.Deck(
        layers=[warstwa_podkladu(rok_podkladu), warstwa_pol],
        # cały obszar (10 km + margines) ma się zmieścić w wysokości mapy (720 px)
        # min_zoom: da się oddalić, ale nie tak, żeby obszar zniknął; max_zoom: zbliżenie do kilku metrów
        initial_view_state=pdk.ViewState(latitude=config.SRODEK_LAT, longitude=config.SRODEK_LON,
                                         zoom=zoom_dla(config.BOK_OBSZARU_M * 1.06, 720, config.SRODEK_LAT),
                                         min_zoom=9, max_zoom=19),
        map_provider=None,   # BEZ map z internetu - podkładem jest nasze zdjęcie Sentinel-2
        views=[WIDOK_MAPY],
        tooltip={"html": "<b>{field_id}</b><br/>priorytet: {priorytet} (ryzyko wg modelu {ryzyko})<br/>"
                         "robot: {robot}<br/>przejazdy: {przejazdow}",
                 "style": {"backgroundColor": "#1a1a19", "color": "#f0efec", "fontSize": "13px"}},
    )
    zdarzenie = st.pydeck_chart(mapa, height=720, on_select="rerun", selection_mode="single-object",
                                key="mapa_pol")
    # Kliknięcie w pole -> zapamiętujemy, które pole wybrano
    obiekty = (zdarzenie.selection.get("objects", {}) if zdarzenie else {}).get("pola", [])
    klik = obiekty[0]["field_id"] if obiekty else None
    if klik and klik != st.session_state.get("ostatni_klik"):
        st.session_state["pole"] = klik
        st.session_state["ostatni_klik"] = klik
        st.rerun()

# Lista pól z przejazdami (pewniejsza niż klikanie przy nagrywaniu)
with kol_bok:
    pola_z_przejazdem = sorted({r["field_id"] for r in przejazdy})

    def _wybor_z_listy():
        st.session_state["pole"] = st.session_state["lista_pol"]

    st.selectbox("…albo wybierz pole z przejazdem", pola_z_przejazdem, index=None, key="lista_pol",
                 placeholder="pole z przejazdem robota", on_change=_wybor_z_listy)

    # Odświeżenie: wczytanie nowych plików przejazdów od robotyka bez restartu dashboardu
    with st.expander("Wczytaj nowe przejazdy z folderu przejazdy/"):
        if st.button("Wczytaj nowe pliki i naucz model"):
            b = baza.polacz()
            for linia in baza.wczytaj_wszystkie(b):
                st.text(linia)
            b.close()
            # Domknięcie pętli: model uczy się ponownie na wynikach przejazdów -> widok "Po przejazdach"
            from krok4_nauka_z_przejazdow import naucz_z_przejazdow
            o = naucz_z_przejazdow()
            st.success(f"Model douczony: {o['pol_z_przejazdow']} pól z przejazdów, "
                       f"zmienione priorytety: {o['zmienionych_priorytetow']}. Wybierz widok „Po przejazdach”.")
            st.cache_data.clear()

# ---------------------------------------------------------------------------
# Certyfikat działki
# ---------------------------------------------------------------------------
st.divider()
pole_id = st.session_state.get("pole")
if not pole_id:
    st.info("Kliknij pole na mapie (białe obrysy = pola z przejazdem robota), żeby zobaczyć certyfikat działki.")
    st.stop()

pole = next(p for p in pola if p["field_id"] == pole_id)
przejazdy_pola = [r for r in przejazdy if r["field_id"] == pole_id]

st.markdown(f"### Certyfikat działki {pole_id}")
st.markdown(
    f'<div class="przypis">Priorytet przed nauką: <b>{pole["priorytet_przed"]}</b> → po nauce: '
    f'<b>{pole["priorytet_po"]}</b> (ryzyko wg modelu {pole["ryzyko_po"]:.0%}) · powierzchnia '
    f'{pole["powierzchnia_ha"]:.1f} ha · zmiana NDVI {pole["ndvi_zmiana"]:+.2f} · dNBR {pole["dnbr"]:+.2f} · '
    f'nachylenie {pole["nachylenie"]:.1f}°</div>', unsafe_allow_html=True)
st.write("")

if not przejazdy_pola:
    robot = "Unitree z wykrywaczem" if pole["priorytet_po"] == "wysoki" else "tani robot z walcem"
    st.warning(f"To pole nie ma jeszcze przejazdu. Według mapy po nauce jedzie tu: **{robot}**.")
    st.stop()

if len(przejazdy_pola) > 1:
    run_id = st.selectbox("Przejazd", [r["run_id"] for r in przejazdy_pola])
else:
    run_id = przejazdy_pola[0]["run_id"]
r = next(x for x in przejazdy_pola if x["run_id"] == run_id)
slad, zdarzenia = wczytaj_slad_i_zdarzenia(run_id)
# W pliku jest pozycja ANTENY. Pas, który robot naprawdę sprawdził (środek walca / cewki),
# liczymy wzorami Gosi: antena + kurs "hdg" + odległość antena -> walec / cewka.
slad_pasa = wspolne.slad_roboczy(slad, r["robot"])
d_anteny = config.ROBOTY[r["robot"]]["antena_do_punktu_m"]
walec = r["robot"] == "walec"

# Status OSNMA: zielony tylko wtedy, gdy WSZYSTKIE punkty śladu są uwierzytelnione
if r["osnma_ok"]:
    st.markdown(f'<div class="status ok"><b>Pozycja uwierzytelniona przez Galileo OSNMA</b> - '
                f'{r["punkty_osnma"]} z {r["liczba_punktow"]} punktów śladu</div>', unsafe_allow_html=True)
else:
    brak = r["liczba_punktow"] - r["punkty_osnma"]
    st.markdown(f'<div class="status uwaga"><b>Ślad niepełnie uwierzytelniony</b> - {brak} z '
                f'{r["liczba_punktow"]} punktów bez podpisu Galileo OSNMA (np. zagłuszanie GNSS, jazda na '
                f'odometrii). Ten fragment wymaga weryfikacji.</div>', unsafe_allow_html=True)

# Zakres sprawdzenia: co dany robot potrafi wykluczyć (reguła Gosi - walec nigdy nie daje "pole czyste")
if walec:
    st.markdown('<div class="przypis"><b>Zakres sprawdzenia:</b> walec - miny przeciwpiechotne naciskowe '
                "(PMN-2, PFM-1). Walec nie odpala i nie wykrywa min przeciwpancernych (np. TM-62); "
                "to ryzyko ocenia model priorytetów.</div>", unsafe_allow_html=True)
else:
    st.markdown('<div class="przypis"><b>Zakres sprawdzenia:</b> Unitree z wykrywaczem metalu (cewka Ø 0,30 m) - '
                "miny z elementami metalowymi. Miny prawie całe plastikowe (np. PFM-1) wykrywacz widzi słabo."
                "</div>", unsafe_allow_html=True)
st.write("")

kol_slad, kol_dane = st.columns([1.4, 1], gap="large")

with kol_slad:
    # Ślad PASA (walec / cewka) dzielimy na kawałki: zielone (OSNMA) i pomarańczowe (bez uwierzytelnienia)
    kawalki, obecny = [], [slad_pasa[0]]
    for a, b in zip(slad_pasa, slad_pasa[1:]):
        if b["osnma"] != a["osnma"]:
            kawalki.append({"path": [[p["lon"], p["lat"]] for p in obecny + [b]],
                            "kolor": ZIELONY if a["osnma"] else POMARANCZOWY})
            obecny = [b]
        else:
            obecny.append(b)
    kawalki.append({"path": [[p["lon"], p["lat"]] for p in obecny],
                    "kolor": ZIELONY if obecny[-1]["osnma"] else POMARANCZOWY})

    punkty_zdarzen = [{
        "pozycja": [z["lon"], z["lat"]], "t": z["t"].replace("T", " ").replace("Z", " UTC"),
        "nazwa": ("detekcja miny" if z["typ"] == "detection" else
                  "mina odpalona pod walcem (niszczenie na miejscu)" if walec else
                  "neutralizacja (niszczenie na miejscu)"),
        "kolor": CZERWONY + [255] if z["typ"] == "detection" else [0, 0, 0, 0],
        "obrys": CZERWONY if z["typ"] == "detection" else BIALY,
        "promien": 0.45 if z["typ"] == "detection" else 0.9,
    } for z in zdarzenia]

    lat0 = sum(p["lat"] for p in slad_pasa) / len(slad_pasa)
    lon0 = sum(p["lon"] for p in slad_pasa) / len(slad_pasa)
    mapa_sladu = pdk.Deck(
        layers=[
            warstwa_podkladu(rok_podkladu, przezroczystosc=0.45),   # przyciemnione - ślad ma być widoczny
            pdk.Layer("PolygonLayer", id="obrys_pola",
                      data=[{"polygon": [[lon, lat] for lat, lon in json.loads(pole["wielokat_latlon"])]}],
                      get_polygon="polygon", filled=False, stroked=True, get_line_color=BIALY,
                      get_line_width=2, line_width_units=TEKST("pixels")),
            pdk.Layer("PathLayer", id="slad", data=kawalki, get_path="path", get_color="kolor",
                      get_width=1.6 if r["robot"] == "walec" else 1.0, width_units=TEKST("pixels")),
            pdk.Layer("ScatterplotLayer", id="zdarzenia", data=punkty_zdarzen, get_position="pozycja",
                      get_fill_color="kolor", get_line_color="obrys", get_radius="promien",
                      radius_units=TEKST("meters"), stroked=True, filled=True,
                      get_line_width=2.5, line_width_units=TEKST("pixels"), pickable=True),
        ],
        initial_view_state=pdk.ViewState(latitude=lat0, longitude=lon0, min_zoom=12, max_zoom=23,
                                         zoom=zoom_dla(42, 520, lat0)),
        map_provider=None,
        views=[WIDOK_MAPY],
        tooltip={"html": "<b>{nazwa}</b><br/>{t}",
                 "style": {"backgroundColor": "#1a1a19", "color": "#f0efec", "fontSize": "13px"}},
    )
    st.pydeck_chart(mapa_sladu, height=520, key=f"slad_{run_id}")
    st.markdown(
        '<div class="legenda"><div><span class="kw" style="background:#0ca30c"></span>pas z podpisem Galileo '
        'OSNMA &nbsp; <span class="kw" style="background:#fab219"></span>pas bez podpisu &nbsp; '
        '<span class="kw" style="background:#d03b3b; border-radius:50%"></span>detekcja &nbsp; '
        '<span class="kw" style="border:2px solid #f0efec; border-radius:50%"></span>neutralizacja</div>'
        f'<div class="przypis">Linia pokazuje środek {"walca" if walec else "cewki"}: pozycja anteny Galileo '
        f"przesunięta o {f'{d_anteny:.2f}'.replace('.', ',')} m do przodu wzdłuż kursu robota "
        "(pole „hdg”).</div></div>",
        unsafe_allow_html=True)

with kol_dane:
    start, koniec = datetime.fromisoformat(r["start"][:-1]), datetime.fromisoformat(r["koniec"][:-1])
    minuty = int((koniec - start).total_seconds() // 60)
    a1, a2 = st.columns(2)
    a1.metric("Robot", "Unitree" if r["robot"] == "unitree" else "Walec",
              help="Unitree Go2 z wykrywaczem i podajnikiem ładunku" if r["robot"] == "unitree"
              else "tani robot gąsienicowy z walcem")
    a2.metric("Czas przejazdu", f"{minuty // 60} h {minuty % 60:02d} min")
    a3, a4 = st.columns(2)
    a3.metric("Detekcje", int(r["detekcje"] or 0))
    a4.metric("Neutralizacje", int(r["neutralizacje"] or 0))
    st.caption(f"Przejazd {run_id} · {r['start'].replace('T', ' ').replace('Z', '')} – "
               f"{r['koniec'][11:19]} UTC · ślad {r['dlugosc_m']:.0f} m · {r['liczba_punktow']} punktów")

    if zdarzenia:
        strony = {"left": "w lewo", "right": "w prawo"}
        wiersze = []
        for z in zdarzenia:
            wiersz = {
                "Zdarzenie": ("Detekcja miny" if z["typ"] == "detection" else
                              "Odpalona pod walcem" if walec else "Neutralizacja (na miejscu)"),
                "Czas (UTC)": z["t"][11:19], "Szerokość": f"{z['lat']:.7f}", "Długość": f"{z['lon']:.7f}",
            }
            if not walec:   # Unitree: gdzie leżał ładunek (0,19 m w bok od miny)
                wiersz["Ładunek"] = strony.get(z["side"], "") if z["side"] else ""
            wiersze.append(wiersz)
        st.dataframe(pd.DataFrame(wiersze), hide_index=True, width="stretch")
    elif walec:
        # Reguła Gosi: z przejazdu walca NIGDY "pole czyste"
        st.success("Sprawdzone na miny przeciwpiechotne naciskowe: walec nie odpalił żadnej miny na tym fragmencie. "
                   "To nie wyklucza min przeciwpancernych.")
    else:
        st.success("Wykrywacz metalu nie wskazał min na sprawdzonym fragmencie.")

    st.markdown("**Skrót SHA-256 pliku przejazdu** (odcisk palca danych)")
    st.code(r["sha256"], language=None)
    plik = config.KATALOG / r["plik"]
    b1, b2 = st.columns(2)
    if b1.button("Sprawdź skrót teraz", width="stretch"):
        if not plik.exists():
            st.error("Nie znaleziono pliku przejazdu na dysku.")
        elif hashlib.sha256(plik.read_bytes()).hexdigest() == r["sha256"]:
            st.success("Skrót zgodny - plik nie był zmieniany od wczytania do centrum danych.")
        else:
            st.error("Skrót NIEZGODNY - plik został zmieniony po wczytaniu!")
    if plik.exists():
        b2.download_button("Pobierz plik przejazdu", plik.read_bytes(), file_name=f"{run_id}.json",
                           mime="application/json", width="stretch")
    from certyfikat_pdf import certyfikat_pdf
    st.download_button("Pobierz certyfikat (PDF)", certyfikat_pdf(run_id),
                       file_name=f"certyfikat_{pole_id}_{run_id}.pdf", mime="application/pdf", width="stretch")

st.write("")
st.markdown('<div class="przypis">Przejazdy w demo są symulowane, a miny i etykiety syntetyczne - pokazujemy '
            "mechanizm. Status OSNMA pochodzi z danych symulacji. Certyfikat jest materiałem dowodowym dla "
            "operatora rozminowania; o zwolnieniu terenu decyduje operator według standardów IMAS. Dane: "
            "Copernicus Sentinel-2 (zmodyfikowane), Copernicus DEM GLO-30, © współtwórcy OpenStreetMap.</div>",
            unsafe_allow_html=True)
