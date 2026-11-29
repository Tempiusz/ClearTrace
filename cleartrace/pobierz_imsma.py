"""
pobierz_imsma.py - obszary niebezpieczne z krajowej bazy działań przeciwminowych Ukrainy (IMSMA).

Źródło: publiczna mapa „Implementation of humanitarian demining activities” Ministerstwa Obrony Ukrainy
(Mine Action Centre + GICHD, koordynacja NMAA), warstwy ArcGIS „Hazard_Area_Report_readonly_public_v2”:
  - obszary podejrzane (SHA) i potwierdzone (CHA): wielokąty + typ, powierzchnia, ID w IMSMA,
  - teren zwolniony (land release): wielokąty + status (released / cancelled).
Mapa: https://ua.imsma.org/portal/apps/webappviewer/index.html?id=1260fdb6ad224627b3f67c394ee94437

Pobieramy tylko wycinek aplikacji (config.OBSZAR_APLIKACJI + margines) i zapisujemy kopię w repo, żeby
aplikacja działała offline. Dane są niepełne: brak oznaczenia NIE znaczy, że teren jest czysty.

Wynik:
  dane_imsma/obszary_niebezpieczne.geojson   wielokąty SHA / CHA / released (lon, lat)
  wyniki/pola_imsma.json                     dla każdego pola: czy leży na SHA / CHA (do przydziału robota)

Uruchomienie (z folderu cleartrace/, potrzebny internet i shapely):
  ..\\.venv\\Scripts\\python pobierz_imsma.py
"""

import json
from datetime import date

import requests
from shapely.geometry import Polygon, box, mapping, shape

import config
import wspolne

URL = "https://ua.imsma.org/server/rest/services/mod/Hazard_Area_Report_readonly_public_v2/FeatureServer"
MARGINES_ST = 0.01           # ok. 1 km wokół wycinka aplikacji
MIN_UDZIAL = 0.10            # pole uznajemy za leżące na obszarze, gdy obszar pokrywa >= 10% pola


def zapytaj(warstwa, pola, geometria=True):
    o = config.OBSZAR_APLIKACJI
    bbox = f"{o['lon_min'] - MARGINES_ST},{o['lat_min'] - MARGINES_ST},{o['lon_max'] + MARGINES_ST},{o['lat_max'] + MARGINES_ST}"
    p = {"where": "1=1", "geometry": bbox, "geometryType": "esriGeometryEnvelope", "inSR": 4326,
         "spatialRel": "esriSpatialRelIntersects", "outFields": pola, "returnGeometry": str(geometria).lower(),
         "outSR": 4326, "f": "geojson" if geometria else "json"}
    r = requests.get(f"{URL}/{warstwa}/query", params=p, timeout=60)
    r.raise_for_status()
    d = r.json()
    return d["features"]


def main():
    # punkty z atrybutami (typ SHA/CHA) i wielokąty, łączone przez globalid -> parentglobalid
    atr = {f["attributes"]["globalid"]: f["attributes"]
           for f in zapytaj(2, "globalid,area_type,imsma_ha_id,hz_polygons_area", geometria=False)}
    status = {f["attributes"]["globalid"]: f["attributes"]
              for f in zapytaj(0, "globalid,ha_status,imsma_ha_id,hz_polygons_area", geometria=False)}
    obiekty = []
    for f in zapytaj(3, "parentglobalid,pol_imsma_ha_id"):
        a = atr.get(f["properties"]["parentglobalid"])
        if a and f["geometry"]:
            obiekty.append({"type": "Feature", "geometry": f["geometry"],
                            "properties": {"typ": a["area_type"], "imsma_id": a["imsma_ha_id"],
                                           "ha": round((a["hz_polygons_area"] or 0) / 10_000, 1)}})
    for f in zapytaj(1, "parentglobalid,pol_imsma_ha_id"):
        s = status.get(f["properties"]["parentglobalid"])
        if s and f["geometry"] and s["ha_status"] == "released":
            obiekty.append({"type": "Feature", "geometry": f["geometry"],
                            "properties": {"typ": "released", "imsma_id": s["imsma_ha_id"],
                                           "ha": round((s["hz_polygons_area"] or 0) / 10_000, 1)}})

    # do mapy: wielokąty przycięte do zdjęcia Sentinel-2 wycinka (static/podklad_obszar.json), żeby nic nie
    # wystawało poza podkład; do przydziału pól (niżej) bierzemy pełne wielokąty
    with open(config.KATALOG / "static" / "podklad_obszar.json", encoding="utf-8") as f:
        ramka = box(*json.load(f)["2024"]["granice"])
    pelne = obiekty
    obiekty = []
    for f in pelne:
        g = shape(f["geometry"]).buffer(0).intersection(ramka)
        if not g.is_empty and g.geom_type in ("Polygon", "MultiPolygon"):
            obiekty.append({**f, "geometry": mapping(g)})

    katalog = config.KATALOG / "dane_imsma"
    katalog.mkdir(exist_ok=True)
    geo = {"type": "FeatureCollection",
           "zrodlo": "IMSMA Ukraina, mapa MOD/GICHD (Hazard_Area_Report_readonly_public_v2)",
           "pobrano": date.today().isoformat(), "features": obiekty}
    (katalog / "obszary_niebezpieczne.geojson").write_text(json.dumps(geo, ensure_ascii=False), encoding="utf-8")

    # które pola leżą na SHA / CHA (CHA ważniejsze od SHA)
    ksztalty = [(shape(f["geometry"]).buffer(0), f["properties"]) for f in pelne if f["properties"]["typ"] in ("SHA", "CHA")]
    wynik = {}
    for p in wspolne.wczytaj_pola():
        if not wspolne.w_obszarze_aplikacji(p):
            continue
        pole = Polygon([(lon, lat) for lat, lon in p["wielokat_latlon"]]).buffer(0)
        trafienia = [(w, props) for w, props in ksztalty if pole.intersects(w)
                     and pole.intersection(w).area >= MIN_UDZIAL * pole.area]
        if trafienia:
            typ = "CHA" if any(props["typ"] == "CHA" for _, props in trafienia) else "SHA"
            wynik[p["field_id"]] = {"typ": typ, "imsma_id": [props["imsma_id"] for _, props in trafienia][:3]}
    (config.WYNIKI / "pola_imsma.json").write_text(
        json.dumps({"pobrano": geo["pobrano"], "min_udzial": MIN_UDZIAL, "pola": wynik}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    licz = {t: sum(1 for f in obiekty if f["properties"]["typ"] == t) for t in ("SHA", "CHA", "released")}
    print("obszary:", licz, "| pola na SHA/CHA:", len(wynik),
          {t: sum(1 for v in wynik.values() if v["typ"] == t) for t in ("SHA", "CHA")})


if __name__ == "__main__":
    main()
