# ClearTrace: centrum danych (hackathon CASSINI)

ClearTrace zamyka pętlę między zdjęciami satelitarnymi a rozminowaniem:

**zdjęcia Copernicus → mapa priorytetów pól → roboty sprawdzają pola → wynik przejazdu wraca i uczy model → certyfikat działki z pozycją podpisaną przez Galileo (OSNMA)**

- Pole o **wysokim** priorytecie → Unitree Go2 z wykrywaczem.
- Pole o **niskim** priorytecie → tani robot z walcem.

Obszar demo: 10 × 10 km pól rolnych w okolicach Izium (obwód charkowski), środek 49,095 N, 37,117 E.

## Co jest prawdziwe, a co nie

| Element | Status |
|---|---|
| Zdjęcia Sentinel-2 L2A (lato 2021, 2023, 2024), model terenu Copernicus DEM GLO-30, granice pól z OpenStreetMap | **prawdziwe** |
| Cechy działek (zmiana NDVI, dNBR, nachylenie) | **prawdziwe**, liczone z powyższych danych |
| Które pola są „zaminowane” (`_PRAWDA_zaminowane`) | **syntetyczne**: zmyślony klucz odpowiedzi (cechy + szum), żeby pokazać mechanizm uczenia |
| Przejazdy robotów | **symulowane** (Isaac Sim) |

Model **nie wie**, gdzie naprawdę są miny. Pokazuje, jak system uczyłby się na prawdziwych wynikach z terenu.

## Instalacja (Windows, PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

Utwórz plik `.env` w głównym folderze (nie trafia do repo) z kontem [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu):

```
CDSE_USER=twój_email
CDSE_PASSWORD=twoje_hasło
```

Test połączenia (ma wypisać `OK`):

```powershell
.\.venv\Scripts\python test_cdse.py
```

## Uruchomienie po kolei (z folderu `cleartrace/`)

| Skrypt | Co robi | Wynik |
|---|---|---|
| `krok1_prawdziwe_dane.py` | pobiera wycinki Sentinel-2 (Sentinel Hub Process API w CDSE), DEM GLO-30, pola z OSM (Overpass) i dzieli duże pola na działki ok. 300 × 300 m | `dane/obszar_.../`, `wyniki/podglad_rgb_pola.png` |
| `krok2_cechy_pol.py` | liczy cechy działek (mediana z lata, maska chmur SCL) i syntetyczny klucz odpowiedzi | `wyniki/pola.json`, `wyniki/mapa_cech.png` |
| `krok3_petla_uczenia.py` | pętla uczenia: las losowy, roboty sprawdzają pola, przy których model jest najmniej pewny | `wyniki/priorytety.json`, `wyniki/mapa_przed_po.png`, `wyniki/trafnosc.png` |
| `trasa_pokrycia.py` | trasa „kosiarki” dla robotyka (domyślnie fragment 30 × 30 m) | `wyniki/trasa_*.json` |
| `generator_przejazdow.py` | 7 przykładowych (symulowanych) przejazdów w uzgodnionym formacie: detekcje i neutralizacje na polach z klucza odpowiedzi, jeden przejazd z zagłuszaniem GNSS | `przejazdy/przyklady/*.json` |
| `baza.py` | baza SQLite (pola, przejazdy, zdarzenia); wczytuje pliki przejazdów z `przejazdy/`, sprawdza format, liczy SHA-256 pliku i status OSNMA | `baza/cleartrace.db` |
| `krok1_falszywe_pola.py` | zapasowo: 225 zmyślonych pól (bez internetu) | `wyniki/pola.json` |

```powershell
cd cleartrace
..\.venv\Scripts\python krok1_prawdziwe_dane.py
..\.venv\Scripts\python krok2_cechy_pol.py
..\.venv\Scripts\python krok3_petla_uczenia.py
..\.venv\Scripts\python trasa_pokrycia.py
..\.venv\Scripts\python generator_przejazdow.py
..\.venv\Scripts\python baza.py --od-nowa
```

Pliki przejazdów od robotyka wrzucamy do `cleartrace/przejazdy/` i wczytujemy poleceniem `python baza.py`. Plik o tym samym `run_id`, ale innym skrócie SHA-256, zostanie odrzucony (ktoś zmienił dane).

Wszystkie założenia (parametry robotów od konstruktorki, obszar, parametry pętli) są w `cleartrace/config.py`. Formaty plików JSON dla zespołu opisuje `cleartrace/FORMATY.md`.

## Do zrobienia

- dashboard Streamlit z mapą priorytetów i certyfikatem działki.

## Źródła danych i licencje

- Zawiera zmodyfikowane dane Copernicus Sentinel [2021, 2023, 2024], pobrane przez Copernicus Data Space Ecosystem.
- Copernicus DEM GLO-30: © DLR e.V. 2010–2014 i © Airbus Defence and Space GmbH 2014–2018, udostępnione w ramach programu Copernicus przez Unię Europejską i ESA.
- Granice pól: © współtwórcy OpenStreetMap, licencja ODbL.
