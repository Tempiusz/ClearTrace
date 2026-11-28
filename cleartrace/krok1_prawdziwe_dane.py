"""
krok1_prawdziwe_dane.py - pobiera PRAWDZIWE dane dla obszaru 10 x 10 km wokół Izium.

Co pobieramy i skąd:
  1. Sentinel-2 L2A (lato 2021, 2023, 2024) - Copernicus Data Space Ecosystem (CDSE),
     przez Sentinel Hub Process API. Wysyłamy prostokąt i datę, serwer odsyła gotowy
     WYCINEK (GeoTIFF ok. 12 MB) zamiast całej sceny (ok. 1 GB). Logowanie: login/hasło z .env.
       Pasma: B02, B03, B04 (niebieski, zielony, czerwony - do podglądu RGB),
              B08 (bliska podczerwień), B12 (podczerwień krótkofalowa), SCL (maska chmur).
       NDVI = (B08 - B04) / (B08 + B04)   -> "jak bardzo zielone"
       NBR  = (B08 - B12) / (B08 + B12)   -> spadek NBR = "coś się paliło"
  2. Copernicus DEM GLO-30 (model terenu, piksel 30 m). Kafel znaleźliśmy w katalogu CDSE
     (kolekcja cop-dem-glo-30-dged-cog), ale CDSE udostępnia go tylko przez osobne klucze S3.
     Dlatego czytamy TEN SAM plik z publicznej kopii Copernicus DEM w AWS Open Data
     (format COG - pobieramy tylko nasz wycinek).
  3. Granice pól z OpenStreetMap (landuse=farmland) przez Overpass API.
     Duże bloki pól dzielimy siatką na działki ok. 300 x 300 m.

Wszystko zapisujemy w jednym układzie (UTM 37N, piksel 10 m), żeby piksele z różnych
lat i z DEM leżały dokładnie na sobie.

Uruchomienie:   ..\\.venv\\Scripts\\python krok1_prawdziwe_dane.py
Ponownie, od zera (kasuje zapamiętane daty i pobiera jeszcze raz):  ... --od-nowa
Wyniki (w podfolderze obszaru, np. dane/obszar_49.095N_37.117E/):
        sentinel2/*.tif, dem/*.tif, osm/*, pola_dzialki.geojson
        oraz cleartrace/wyniki/podglad_rgb_pola.png
"""

import argparse
import json
import os
import time

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
import requests
from dotenv import load_dotenv
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import from_bounds
from shapely.geometry import LineString, Polygon, box
from shapely.ops import polygonize, unary_union

import config

# ---------------------------------------------------------------------------
# Adresy usług
# ---------------------------------------------------------------------------
TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"
STAC_URL = "https://stac.dataspace.copernicus.eu/v1/search"
DEM_URL = ("https://copernicus-dem-30m.s3.amazonaws.com/"
           "Copernicus_DSM_COG_10_N{lat:02d}_00_E{lon:03d}_00_DEM/Copernicus_DSM_COG_10_N{lat:02d}_00_E{lon:03d}_00_DEM.tif")
OVERPASS_URL = [                                   # główny serwer + zapasowe
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
NAGLOWEK = {"User-Agent": "ClearTrace-hackathon-demo"}

KAT_S2 = config.DANE_OBSZARU / "sentinel2"
KAT_DEM = config.DANE_OBSZARU / "dem"
KAT_OSM = config.DANE_OBSZARU / "osm"
PLIK_DAT = KAT_S2 / "daty.json"
PLIK_DEM = KAT_DEM / "dem_glo30_10m_utm.tif"
PLIK_OSM = KAT_OSM / "farmland_overpass.json"
PLIK_DZIALKI = config.DANE_OBSZARU / "pola_dzialki.geojson"

PASMA = ["B02", "B03", "B04", "B08", "B12", "SCL"]
CRS_URL = "http://www.opengis.net/def/crs/EPSG/0/32637"


# ---------------------------------------------------------------------------
# Obszar
# ---------------------------------------------------------------------------
def obszar_utm():
    """Prostokąt 10 x 10 km wokół środka, w metrach UTM, z rogami na równej siatce 10 m."""
    from wspolne import latlon_na_metry
    x0, y0 = latlon_na_metry(config.SRODEK_LAT, config.SRODEK_LON)
    r = config.ROZDZIELCZOSC_M
    xmin = round((x0 - config.BOK_OBSZARU_M / 2) / r) * r
    ymin = round((y0 - config.BOK_OBSZARU_M / 2) / r) * r
    return xmin, ymin, xmin + config.BOK_OBSZARU_M, ymin + config.BOK_OBSZARU_M


def obszar_latlon():
    """Ten sam prostokąt w stopniach: (zachód, południe, wschód, północ)."""
    return transform_bounds(config.UKLAD_METRYCZNY, config.UKLAD_GPS, *obszar_utm())


def siatka():
    """Opis siatki pikseli: przekształcenie (gdzie leży piksel) i rozmiar w pikselach."""
    xmin, ymin, xmax, ymax = obszar_utm()
    r = config.ROZDZIELCZOSC_M
    transform = from_origin(xmin, ymax, r, r)       # lewy GÓRNY róg, piksel r x r metrów
    return transform, int((xmax - xmin) / r), int((ymax - ymin) / r)


# ---------------------------------------------------------------------------
# Logowanie do CDSE (token = przepustka ważna ok. 10 minut)
# ---------------------------------------------------------------------------
_token = {"wartosc": None, "czas": 0.0}


def token():
    """Zwraca aktualny token; odświeża go co 8 minut. Hasło nigdy nie jest wypisywane."""
    if _token["wartosc"] is None or time.time() - _token["czas"] > 480:
        load_dotenv(config.KATALOG.parent / ".env")
        r = requests.post(TOKEN_URL, timeout=30, data={
            "client_id": "cdse-public", "grant_type": "password",
            "username": os.getenv("CDSE_USER", ""), "password": os.getenv("CDSE_PASSWORD", ""),
        })
        if r.status_code != 200:
            raise RuntimeError(f"Logowanie do CDSE nieudane (kod {r.status_code}) - sprawdź plik .env")
        _token.update(wartosc=r.json()["access_token"], czas=time.time())
    return _token["wartosc"]


def process_api(evalscript, dzien, szerokosc, wysokosc):
    """
    Jedno zapytanie do Sentinel Hub Process API: wycinek Sentinel-2 L2A z jednego dnia.
    'evalscript' to mały program (JavaScript), który serwer wykonuje dla każdego piksela
    - u nas tylko wybiera pasma. Zwraca bajty pliku GeoTIFF.
    """
    zapytanie = {
        "input": {
            "bounds": {"bbox": list(obszar_utm()), "properties": {"crs": CRS_URL}},
            "data": [{
                "type": "sentinel-2-l2a",
                "dataFilter": {
                    "timeRange": {"from": f"{dzien}T00:00:00Z", "to": f"{dzien}T23:59:59Z"},
                    "mosaickingOrder": "leastCC",
                },
                # Ujednolica wartości między wersjami przetwarzania ESA (od 2022 r. doszło przesunięcie
                # o 1000), żeby 2021 i 2024 dało się uczciwie porównać.
                "processing": {"harmonizeValues": True},
            }],
        },
        "output": {"width": szerokosc, "height": wysokosc,
                   "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}]},
        "evalscript": evalscript,
    }
    for proba in range(5):
        r = requests.post(PROCESS_URL, json=zapytanie, timeout=180,
                          headers={"Authorization": f"Bearer {token()}"})
        if r.status_code == 429:               # za dużo zapytań naraz - czekamy i próbujemy znowu
            time.sleep(5 * (proba + 1))
            continue
        if r.status_code != 200:
            raise RuntimeError(f"Process API: kod {r.status_code}: {r.text[:300]}")
        return r.content
    raise RuntimeError("Process API: wciąż 'za dużo zapytań' (429), spróbuj za chwilę")


# ---------------------------------------------------------------------------
# 1. Wybór dat: które dni lata mają najmniej chmur nad NASZYM wycinkiem
# ---------------------------------------------------------------------------
def kandydaci_stac(rok):
    """Lista dni z przelotem Sentinel-2 nad obszarem (katalog STAC, chmury < 60% na całej scenie)."""
    zapytanie = {
        "collections": ["sentinel-2-l2a"],
        "bbox": list(obszar_latlon()),
        "datetime": f"{rok}-{config.LATO_OD}T00:00:00Z/{rok}-{config.LATO_DO}T23:59:59Z",
        "filter-lang": "cql2-json",
        "filter": {"op": "<=", "args": [{"property": "eo:cloud_cover"}, 60]},
        "limit": 100,
    }
    dni = set()
    while zapytanie:
        r = requests.post(STAC_URL, json=zapytanie, timeout=60)
        if r.status_code == 429:
            time.sleep(10)
            continue
        r.raise_for_status()
        dane = r.json()
        dni.update(f["properties"]["datetime"][:10] for f in dane["features"])
        dalej = next((l for l in dane.get("links", []) if l.get("rel") == "next"), None)
        zapytanie = dalej.get("body") if dalej else None
        time.sleep(1)                           # grzecznie, katalog ma limit zapytań
    return sorted(dni)


EVAL_SCL = """//VERSION=3
function setup() { return {input: ["SCL"], output: {bands: 1, sampleType: "UINT8"}}; }
function evaluatePixel(s) { return [s.SCL]; }"""


def czesc_czysta(dzien):
    """Jaka część wycinka jest bez chmur w danym dniu (szybki podgląd maski SCL w pikselu 60 m)."""
    n = config.BOK_OBSZARU_M // 60
    with MemoryFile(process_api(EVAL_SCL, dzien, n, n)) as plik, plik.open() as zrodlo:
        scl = zrodlo.read(1)
    return float(np.isin(scl, config.SCL_CZYSTE).mean())


def wybierz_daty():
    """Dla każdego roku: sprawdza wszystkie dni lata i wybiera najczystsze. Zapisuje daty.json."""
    wynik = {}
    for rok in config.LATA:
        dni = kandydaci_stac(rok)
        print(f"  {rok}: {len(dni)} dni z przelotem, sprawdzam chmury nad wycinkiem...")
        ocenione = [{"data": d, "czyste": round(czesc_czysta(d), 3)} for d in dni]
        ocenione.sort(key=lambda o: -o["czyste"])
        wybrane = [o for o in ocenione if o["czyste"] >= config.MIN_CZYSTE][: config.MAX_DAT_NA_ROK]
        if not wybrane:   # awaryjnie: 3 najlepsze, nawet jeśli trochę chmur (maska i tak je usunie)
            wybrane = ocenione[:3]
            print(f"  UWAGA {rok}: brak dni z >= {config.MIN_CZYSTE:.0%} czystych pikseli, biorę 3 najlepsze")
        wynik[str(rok)] = {"wybrane": sorted(wybrane, key=lambda o: o["data"]), "wszystkie": ocenione}
        print(f"  {rok}: wybrane {[o['data'] for o in wynik[str(rok)]['wybrane']]}")
    KAT_S2.mkdir(parents=True, exist_ok=True)
    with open(PLIK_DAT, "w", encoding="utf-8") as f:
        json.dump(wynik, f, ensure_ascii=False, indent=1)
    return wynik


# ---------------------------------------------------------------------------
# 2. Pobranie wycinków Sentinel-2
# ---------------------------------------------------------------------------
EVAL_PASMA = """//VERSION=3
function setup() {
  return {input: [{bands: ["B02", "B03", "B04", "B08", "B12", "SCL"]}],
          output: {bands: 6, sampleType: "UINT16"}};
}
// Odbicie (0-1) mnożymy przez 10000, żeby zmieścić je w liczbach całkowitych
function evaluatePixel(s) {
  return [s.B02 * 10000, s.B03 * 10000, s.B04 * 10000, s.B08 * 10000, s.B12 * 10000, s.SCL];
}"""


def pobierz_sentinel(dzien):
    """Pobiera wycinek z jednego dnia do dane/sentinel2/S2_<dzień>.tif (skompresowany, z nazwami pasm)."""
    plik = KAT_S2 / f"S2_{dzien}.tif"
    if plik.exists():
        return plik
    _, szer, wys = siatka()
    with MemoryFile(process_api(EVAL_PASMA, dzien, szer, wys)) as pamiec, pamiec.open() as zrodlo:
        profil = zrodlo.profile
        dane = zrodlo.read()
    profil.update(compress="deflate", predictor=2, tiled=True)
    with rasterio.open(plik, "w", **profil) as cel:
        cel.write(dane)
        cel.descriptions = tuple(PASMA)
        cel.update_tags(zrodlo="Copernicus Sentinel-2 L2A (CDSE, Sentinel Hub Process API)", dzien=dzien,
                        skala="odbicie x 10000 (pasma B..), SCL bez zmian")
    return plik


# ---------------------------------------------------------------------------
# 3. Model terenu (DEM)
# ---------------------------------------------------------------------------
def pobierz_dem():
    """Czyta wycinek Copernicus DEM GLO-30 i przelicza go na naszą siatkę 10 m (UTM)."""
    if PLIK_DEM.exists():
        return PLIK_DEM
    zach, pld, wsch, pln = obszar_latlon()
    lat, lon = int(np.floor(pld)), int(np.floor(zach))
    if int(np.floor(pln)) != lat or int(np.floor(wsch)) != lon:
        raise RuntimeError("Obszar leży na kilku kaflach DEM - ten skrypt obsługuje tylko jeden")
    url = DEM_URL.format(lat=lat, lon=lon)

    transform, szer, wys = siatka()
    wynik = np.full((wys, szer), np.nan, dtype="float32")
    # GDAL_DISABLE_READDIR_ON_OPEN: nie listuj całego katalogu na serwerze, otwórz tylko ten plik
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), rasterio.open(url) as zrodlo:
        okno = from_bounds(zach - 0.01, pld - 0.01, wsch + 0.01, pln + 0.01, zrodlo.transform)
        kawalek = zrodlo.read(1, window=okno)                     # pobiera tylko ten fragment
        reproject(
            source=kawalek, destination=wynik,
            src_transform=zrodlo.window_transform(okno), src_crs=zrodlo.crs,
            dst_transform=transform, dst_crs=config.UKLAD_METRYCZNY,
            resampling=Resampling.bilinear,                     # płynne przejścia między pikselami 30 m
        )
    KAT_DEM.mkdir(parents=True, exist_ok=True)
    profil = dict(driver="GTiff", width=szer, height=wys, count=1, dtype="float32",
                  crs=config.UKLAD_METRYCZNY, transform=transform, nodata=np.nan,
                  compress="deflate", predictor=3, tiled=True)
    with rasterio.open(PLIK_DEM, "w", **profil) as cel:
        cel.write(wynik, 1)
        cel.update_tags(zrodlo=f"Copernicus DEM GLO-30 ({url})", jednostka="metry n.p.m.")
    return PLIK_DEM


# ---------------------------------------------------------------------------
# 4. Pola z OpenStreetMap
# ---------------------------------------------------------------------------
def pobierz_osm():
    """Zapytanie Overpass: wszystkie obiekty landuse=farmland w prostokącie. Zapisuje surowy JSON."""
    if PLIK_OSM.exists():
        with open(PLIK_OSM, encoding="utf-8") as f:
            return json.load(f)
    zach, pld, wsch, pln = obszar_latlon()
    zapytanie = f"""[out:json][timeout:180];
(
  way["landuse"="farmland"]({pld},{zach},{pln},{wsch});
  relation["landuse"="farmland"]({pld},{zach},{pln},{wsch});
);
out geom;"""
    # Publiczne serwery Overpass bywają przeciążone (błędy 502/504), więc próbujemy kilku po kolei
    for proba in range(3):
        for url in OVERPASS_URL:
            try:
                r = requests.post(url, data={"data": zapytanie}, headers=NAGLOWEK, timeout=240)
            except requests.RequestException:
                continue
            if r.status_code == 200:
                # Serwery zapasowe bywają nieaktualne - wypisujemy, z jakiego dnia są ich dane OSM
                stan = r.json().get("osm3s", {}).get("timestamp_osm_base", "?")
                print(f"  Overpass {url}: OK, dane OSM ze stanu na {stan}")
                KAT_OSM.mkdir(parents=True, exist_ok=True)
                with open(PLIK_OSM, "w", encoding="utf-8") as f:
                    f.write(r.text)
                return r.json()
            print(f"  Overpass {url}: kod {r.status_code}, próbuję dalej...")
        time.sleep(15 * (proba + 1))
    raise RuntimeError("Wszystkie serwery Overpass odmówiły - spróbuj za kilka minut")


def wielokaty_osm(dane):
    """
    Zamienia odpowiedź Overpass na wielokąty.
      - 'way' (droga/obrys) zamknięty = zwykły wielokąt,
      - 'relation' (multipolygon) = sklejamy obrysy zewnętrzne ('outer'), wycinamy wewnętrzne ('inner').
    """
    wynik = []
    for el in dane["elements"]:
        if el["type"] == "way":
            punkty = [(p["lon"], p["lat"]) for p in el.get("geometry", [])]
            if len(punkty) >= 4 and punkty[0] == punkty[-1]:
                wynik.append({"osm_id": f"way/{el['id']}", "geometry": Polygon(punkty)})
        elif el["type"] == "relation":
            def linie(rola):
                return [LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
                        for m in el.get("members", [])
                        if m.get("role") == rola and len(m.get("geometry", [])) >= 2]
            zewn = unary_union(list(polygonize(unary_union(linie("outer")))))
            wewn = linie("inner")
            if wewn:
                zewn = zewn.difference(unary_union(list(polygonize(unary_union(wewn)))))
            if not zewn.is_empty:
                wynik.append({"osm_id": f"relation/{el['id']}", "geometry": zewn})
    gdf = gpd.GeoDataFrame(wynik, crs=config.UKLAD_GPS)
    gdf["geometry"] = gdf.geometry.make_valid()            # naprawia ewentualne błędy w rysunku OSM
    return gdf


def podziel_na_dzialki(gdf_utm):
    """
    Duże pola (> POLE_MAX_HA) tniemy siatką DZIALKA_BOK_M x DZIALKA_BOK_M.
    Kawałki mniejsze niż POLE_MIN_HA pomijamy (okruchy na brzegach).
    Siatka jest wspólna dla całego obszaru (zaczyna się w lewym dolnym rogu).
    """
    xmin0, ymin0, _, _ = obszar_utm()
    bok = config.DZIALKA_BOK_M
    dzialki = []
    for _, wiersz in gdf_utm.iterrows():
        geom = wiersz.geometry
        if geom.area / 1e4 <= config.POLE_MAX_HA:
            kawalki, podzielone = [geom], False
        else:
            minx, miny, maxx, maxy = geom.bounds
            kawalki, podzielone = [], True
            for ix in range(int((minx - xmin0) // bok), int((maxx - xmin0) // bok) + 1):
                for iy in range(int((miny - ymin0) // bok), int((maxy - ymin0) // bok) + 1):
                    kom = box(xmin0 + ix * bok, ymin0 + iy * bok, xmin0 + (ix + 1) * bok, ymin0 + (iy + 1) * bok)
                    kawalki.append(geom.intersection(kom))
        for k in kawalki:
            for czesc in getattr(k, "geoms", [k]):                # wielokąt mógł się rozpaść na części
                if isinstance(czesc, Polygon) and czesc.area / 1e4 >= config.POLE_MIN_HA:
                    dzialki.append({"osm_id": wiersz.osm_id, "podzielone": podzielone,
                                    "powierzchnia_ha": round(czesc.area / 1e4, 2), "geometry": czesc})
    wynik = gpd.GeoDataFrame(dzialki, crs=config.UKLAD_METRYCZNY)
    # Numeracja od północnego zachodu: rzędami co 300 m, w rzędzie z zachodu na wschód
    srodki = wynik.geometry.representative_point()
    wynik["_rzad"] = -(srodki.y // bok)
    wynik["_x"] = srodki.x
    wynik = wynik.sort_values(["_rzad", "_x"]).drop(columns=["_rzad", "_x"]).reset_index(drop=True)
    wynik.insert(0, "field_id", [f"izium-{i + 1:03d}" for i in range(len(wynik))])
    return wynik


def przygotuj_pola():
    """OSM -> wielokąty -> przycięcie do obszaru -> podział -> dane/pola_dzialki.geojson."""
    surowe = wielokaty_osm(pobierz_osm())
    utm = surowe.to_crs(config.UKLAD_METRYCZNY)
    utm["geometry"] = utm.geometry.intersection(box(*obszar_utm()))      # tylko nasz prostokąt
    utm = utm[~utm.geometry.is_empty].explode(index_parts=False).reset_index(drop=True)
    utm = utm[utm.geometry.geom_type == "Polygon"]
    ha = utm.geometry.area / 1e4
    print(f"  OSM: {len(utm)} wielokątów farmland w obszarze, łącznie {ha.sum():.0f} ha; "
          f"mediana {ha.median():.1f} ha, największy {ha.max():.0f} ha, "
          f"większych niż {config.POLE_MAX_HA} ha: {(ha > config.POLE_MAX_HA).sum()}")
    dzialki = podziel_na_dzialki(utm)
    print(f"  Po podziale: {len(dzialki)} działek (mediana {dzialki.powierzchnia_ha.median():.1f} ha), "
          f"z czego {int(dzialki.podzielone.sum())} powstało z podziału dużych pól")
    dzialki.to_crs(config.UKLAD_GPS).to_file(PLIK_DZIALKI, driver="GeoJSON")
    utm.to_crs(config.UKLAD_GPS).to_file(KAT_OSM / "farmland_wielokaty.geojson", driver="GeoJSON")
    return utm, dzialki


# ---------------------------------------------------------------------------
# 5. Podgląd: zdjęcie RGB z polami
# ---------------------------------------------------------------------------
def rgb(plik):
    """Składa obrazek w naturalnych kolorach (B04, B03, B02) z rozciągnięciem jasności."""
    with rasterio.open(plik) as z:
        r, g, b = (z.read(i).astype(float) / 10000 for i in (3, 2, 1))
    obraz = np.dstack([r, g, b])
    dol, gora = np.percentile(obraz, 2), np.percentile(obraz, 98)
    return np.clip((obraz - dol) / (gora - dol), 0, 1) ** 0.8


def podglad(daty, osm_utm, dzialki):
    """Dwa panele: najczystsze zdjęcie z 2021 i z 2024, na nich granice działek."""
    xmin, ymin, xmax, ymax = obszar_utm()
    zasieg = [0, (xmax - xmin) / 1000, 0, (ymax - ymin) / 1000]          # osie w km od lewego dolnego rogu
    lata = [config.LATA[0], config.LATA[-1]]
    fig, osie = plt.subplots(1, 2, figsize=(15, 7.8), facecolor="#fcfcfb")
    for ax, rok in zip(osie, lata):
        najlepszy = max(daty[str(rok)]["wybrane"], key=lambda o: o["czyste"])["data"]
        ax.imshow(rgb(KAT_S2 / f"S2_{najlepszy}.tif"), extent=zasieg)
        przesuniete = dzialki.geometry.translate(-xmin, -ymin).scale(0.001, 0.001, origin=(0, 0))
        gpd.GeoSeries(przesuniete).boundary.plot(ax=ax, color="#ffd400", linewidth=0.5)
        ax.set_title(f"Sentinel-2, {najlepszy}  ·  {len(dzialki)} działek z OSM", loc="left", fontsize=12)
        ax.set_xlabel("km")
        ax.set_ylabel("km")              # nadpisuje podpis, który geopandas dokłada z układu współrzędnych
        ax.set_xlim(zasieg[:2])
        ax.set_ylim(zasieg[2:])
    fig.suptitle(f"ClearTrace · obszar 10 × 10 km w okolicach Izium (środek {config.SRODEK_LAT} N, "
                 f"{config.SRODEK_LON} E) · granice pól: OpenStreetMap (żółte)",
                 x=0.01, ha="left", fontsize=13)
    fig.tight_layout()
    plik = config.WYNIKI / "podglad_rgb_pola.png"
    config.WYNIKI.mkdir(parents=True, exist_ok=True)
    fig.savefig(plik, dpi=130, facecolor="#fcfcfb")
    plt.close(fig)
    return plik


# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Pobiera prawdziwe dane dla ClearTrace")
    parser.add_argument("--od-nowa", action="store_true", help="wybierz daty jeszcze raz")
    args = parser.parse_args()

    print("1/5 Wybór dat z najmniejszym zachmurzeniem")
    if PLIK_DAT.exists() and not args.od_nowa:
        with open(PLIK_DAT, encoding="utf-8") as f:
            daty = json.load(f)
        print("  (zapamiętane w dane/sentinel2/daty.json)")
    else:
        daty = wybierz_daty()

    print("2/5 Pobieranie wycinków Sentinel-2")
    for rok, wpis in daty.items():
        for o in wpis["wybrane"]:
            plik = pobierz_sentinel(o["data"])
            print(f"  {o['data']}  czyste {o['czyste']:.0%}  -> {plik.name} ({plik.stat().st_size / 1e6:.1f} MB)")

    print("3/5 Model terenu Copernicus DEM GLO-30")
    with rasterio.open(pobierz_dem()) as z:
        wys = z.read(1)
    print(f"  wysokość terenu: {np.nanmin(wys):.0f}-{np.nanmax(wys):.0f} m n.p.m.")

    print("4/5 Granice pól z OpenStreetMap")
    osm_utm, dzialki = przygotuj_pola()

    print("5/5 Podgląd")
    print(f"  {podglad(daty, osm_utm, dzialki)}")


if __name__ == "__main__":
    main()
