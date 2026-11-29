# ClearTrace: formaty plików (dla zespołu)

Wszystkie pliki leżą w `cleartrace/wyniki/`. Współrzędne w metrach są w układzie **UTM 37N (EPSG:32637)**: x = na wschód, y = na północ. Współrzędne geograficzne zapisujemy jako **[lat, lon]**.

## pola.json (krok 1)
```json
{"opis": "...", "uwaga": "...", "uklad_wielokat_m": "EPSG:32637", "kolejnosc_wielokat_latlon": "[lat, lon]",
 "pola": [{"field_id": "izium-017",
           "wielokat_m": [[x, y], ...],          // zamknięty: ostatni punkt = pierwszy
           "wielokat_latlon": [[lat, lon], ...],
           "ndvi_zmiana": -0.21,                 // NDVI 2023/24 minus NDVI 2021 (ujemne = pole straciło zieleń)
           "dnbr": 0.12,                         // wzrost wskaźnika wypalenia
           "nachylenie": 2.4,                    // stopnie
           "_PRAWDA_zaminowane": false}]}        // ETYKIETA SYNTETYCZNA (zmyślona), tylko do symulacji przejazdów
```

## Obszary z IMSMA i przydział robota
`dane_imsma/obszary_niebezpieczne.geojson` (pobierz_imsma.py): wielokąty [lon, lat] z `properties`:
`typ` (`"SHA"` podejrzany, `"CHA"` potwierdzony, `"released"` zwolniony), `imsma_id`, `ha`; w nagłówku `pobrano`.

`wyniki/pola_imsma.json`: `{"pobrano", "min_udzial", "pola": {"izium-318": {"typ": "SHA", "imsma_id": [...]}}}`:
pole leży na obszarze, gdy obszar pokrywa co najmniej `min_udzial` (10%) pola; CHA ma pierwszeństwo przed SHA.

Robot (`wspolne.robot_dla_pola`, kolumna `pola.robot`): pole na CHA (wysokie zagrożenie, dokładne badanie) → `"unitree"`,
SHA i reszta (niskie zagrożenie, potwierdzenie) → `"walec"`.
W terenie ostatecznie wybiera operator rozminowania.

## trasa_<field_id>_<robot>[_fragment30m].json (dla robotyka)
To jest plan przejazdu. Punkty to **punkt roboczy** (środek walca lub cewki), nie antena.
```json
{"field_id": "izium-095", "robot": "unitree", "fragment_m": 30,
 "uklad_utm": "EPSG:32637", "poczatek_lokalny_utm": [E0, N0],   // (0,0) układu lokalnego
 "szerokosc_pasa_m": 0.3, "odstep_sciezek_m": 0.25, "predkosc_m_s": 0.25,
 "liczba_sciezek": 120, "powierzchnia_m2": 900, "dlugosc_m": 3629.7, "czas_h": 4.03,
 "czas_calego_pola_h_szacunek": 400.0,
 "uwagi": ["..."],
 "obszar_latlon": [[lat, lon], ...],
 "sciezki": [{"nr": 1,
              "start":  {"x_lok_m": 29.85, "y_lok_m": 0.0, "e_utm": ..., "n_utm": ..., "lat": ..., "lon": ...},
              "koniec": {...},
              "kurs_stopnie": 0.0,              // od północy, zgodnie z ruchem wskazówek zegara
              "strona_zrzutu": "right"}]}        // tylko Unitree: "left" / "right"
```

## Plik przejazdu (od robotyka), wersja 3
Ustalone przez zespół (dokument Gosi „ClearTrace_roboty_dla_informatyka”, rozdz. 2). Wersja 3 zmienia tylko nazwy zdarzeń:
robot **wykrywa i oznacza** miny, a neutralizację przeprowadza certyfikowany saper.
```json
{"run_id": "run-001", "robot": "unitree", "field_id": "izium-017",
 "trace": [{"t": "2026-11-29T10:00:00Z", "lat": 49.21, "lon": 37.25, "osnma": true, "hdg": 12.5}],
 "events": [{"type": "detection", "t": "...", "lat": ..., "lon": ...},
            {"type": "marking", "t": "...", "lat": ..., "lon": ..., "side": "left"}]}
```
- `robot`: `"walec"` albo `"unitree"`.
- `type`:
  - `detection`: alarm wykrywacza metali / georadaru, pozycja środka cewki (Go2),
  - `marking`: Go2 oznaczył minę sprayem i chorągiewką; pozycja miny, `side` (`"left"`/`"right"`) mówi, po której stronie stoi chorągiewka,
  - `triggered`: mina naciskowa odpaliła pod walcem; pozycja miny, bez `side`.
- Stare pliki z `"neutralization"` (wersja 2) nadal się wczytają: baza zamienia to na `marking` (Go2) albo `triggered` (walec).
- `trace` to pozycja **anteny GNSS** (tę pozycję uwierzytelnia Galileo OSNMA i z tych surowych danych liczymy skrót SHA-256).
- `hdg`: kurs robota w stopniach (0 = północ, zgodnie z ruchem wskazówek zegara). Pas, który robot naprawdę sprawdził, liczy centrum danych: walec 1,77 m przed anteną, cewka Go2 0,93 m przed anteną (`wspolne.slad_roboczy`). Jeśli `hdg` brak, kurs liczymy z kierunku ruchu.
- Pola `hdg` i `side` są opcjonalne: plik bez nich też się wczyta.
- Certyfikat z przejazdu walca: „sprawdzone na miny przeciwpiechotne naciskowe”, nigdy „pole czyste”.

## Lista dla saperów (eksport z dashboardu)
CSV albo GeoJSON (punkty, `[lon, lat]`) z kolumnami: pole, co (mina oznaczona / odpaliła pod walcem), czas UTC,
strona chorągiewki, czy pozycja z OSNMA, przejazd.
