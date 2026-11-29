# ClearTrace: centrum danych (hackathon CASSINI)

Centrum danych ClearTrace **zbiera i agreguje dane**, niczego nie przewiduje:

**obszary podejrzane i potwierdzone (SHA/CHA) z krajowej bazy IMSMA na mapie Copernicus Sentinel-2 → roboty sprawdzają pola → pliki przejazdów wracają do centrum → mapa wyników, lista oznaczonych min dla saperów i certyfikat działki z pozycją uwierzytelnioną przez Galileo OSNMA i skrótem SHA-256**

Skąd wiadomo, które pola sprawdzić: z krajowej bazy działań przeciwminowych Ukrainy **IMSMA**. Operatorzy
rozminowania wpisują tam obszary podejrzane (**SHA**) i potwierdzone (**CHA**) po badaniach nietechnicznych, a teren
sprawdzony jako zwolniony (*land release*). Bierzemy je z publicznej mapy Ministerstwa Obrony Ukrainy (Mine Action Centre
z GICHD, koordynacja NMAA), warstwy ArcGIS `Hazard_Area_Report_readonly_public_v2`, skryptem `pobierz_imsma.py`
(kopia w repo, aplikacja działa offline). Dwa roboty, dwa zadania: obszar **potwierdzony (CHA,
wysokie zagrożenie)** → **Unitree Go2** z wykrywaczem metali i GPR dokładnie bada pole i oznacza każdą minę dla saperów;
obszar **podejrzany (SHA, niskie zagrożenie)** → tani **walec** potwierdza, czy miny w ogóle są: mina naciskowa odpala
→ obszar staje się potwierdzony i idzie Go2, nic nie odpaliło → dowód do zwolnienia terenu (miny przeciwpiechotne). Ostatecznie pole i robota
wybiera operator. Dane IMSMA są niepełne (strefa przyfrontowa i tereny okupowane nie są badane): brak oznaczenia nie
znaczy, że teren jest czysty. Copernicus Sentinel-2 daje mapę pól; zmiana 2021 → 2024 to głównie żniwa, nie sygnał min.

Robot tylko **wykrywa i oznacza** miny (spray + chorągiewka). Neutralizację przeprowadza certyfikowany saper.

Obszar demo: 10 × 10 km pól rolnych w okolicach Izium (obwód charkowski), środek 49,095 N, 37,117 E.

## Co jest prawdziwe, a co nie

| Element | Status |
|---|---|
| Zdjęcia Sentinel-2 L2A (lato 2021, 2023, 2024), model terenu Copernicus DEM GLO-30, granice pól z OpenStreetMap | **prawdziwe** |
| Cechy działek (zmiana NDVI, dNBR, nachylenie) | **prawdziwe**, liczone z powyższych danych; zmiana 2021 → 2024 to głównie żniwa, więc nie wskazuje min |
| Które pola są „zaminowane” (`_PRAWDA_zaminowane`) | **syntetyczne**: zmyślony klucz, z którego generator robi przykładowe przejazdy |
| Przejazdy robotów i pozycje min | **symulowane** (Isaac Sim / `generator_przejazdow.py`) |

Aplikacja **nie wie**, gdzie naprawdę są miny, i nie próbuje tego zgadywać. Pokazuje, co roboty sprawdziły i co znalazły.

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
| `krok2_cechy_pol.py` | liczy dane o działkach (zmiana NDVI, dNBR, nachylenie; mediana z lata, maska chmur SCL) i syntetyczny klucz do symulacji | `wyniki/pola.json`, `wyniki/mapa_cech.png` |
| `trasa_pokrycia.py` | trasa „kosiarki” dla robotyka (domyślnie fragment 30 × 30 m) | `wyniki/trasa_*.json` |
| `generator_przejazdow.py` | 20 przykładowych (symulowanych) przejazdów w formacie v3, każdy po całym polu w wycinku aplikacji: wykrycia i oznaczenia min (Go2), jeden przejazd z zagłuszaniem GNSS | `przejazdy/przyklady/*.json` |
| `baza.py` | baza SQLite (pola, przejazdy, zdarzenia); wczytuje pliki przejazdów z `przejazdy/`, sprawdza format, liczy SHA-256 pliku i status OSNMA | `baza/cleartrace_v6.db` |
| `eksport_terenu.py` | teren dla robotyka (Isaac Sim): siatka OBJ z DEM + tekstura Sentinel-2 + mapa wysokości, dla pól z przejazdami i trasami | `wyniki/teren/<pole>/` |
| `certyfikat_pdf.py` | certyfikat działki jako PDF (A4) dla każdego przejazdu; dashboard ma przycisk „Pobierz certyfikat (PDF)” | `wyniki/certyfikaty/*.pdf` |
| `paczka_zip.py` | pakuje materiały dla zespołu (teren, trasy, przejazdy, certyfikaty, scenariusz demo) | `ClearTrace_informatyk_paczka_*.zip` |
| `podklad_mapy.py` | podkład mapy dla dashboardu z naszych zdjęć Sentinel-2 (2021 i 2024), przeliczony do Web Mercator | `static/s2_*.png`, `static/podklad.json` |
| `pobierz_imsma.py` | pobiera obszary SHA / CHA / zwolnione dla wycinka aplikacji z publicznej mapy IMSMA (MOD Ukrainy / GICHD) i liczy, które pola na nich leżą | `dane_imsma/obszary_niebezpieczne.geojson`, `wyniki/pola_imsma.json` |
| `podklad_obszar.py` | przycina podkład do wycinka ok. 7 × 4 km, który pokazuje aplikacja (`config.OBSZAR_APLIKACJI`) | `static/s2_*_obszar.png`, `static/podklad_obszar.json` |
| `dashboard.py` | centrum danych (Streamlit): tryb „Demo dla jury” krok po kroku (pełny widok operatora schowany); mapa wyników, lista dla saperów, certyfikat działki | strona `http://localhost:8501` |
| `krok1_falszywe_pola.py` | zapasowo: 225 zmyślonych pól (bez internetu) | `wyniki/pola.json` |

```powershell
cd cleartrace
..\.venv\Scripts\python krok1_prawdziwe_dane.py
..\.venv\Scripts\python krok2_cechy_pol.py
..\.venv\Scripts\python trasa_pokrycia.py
..\.venv\Scripts\python generator_przejazdow.py
..\.venv\Scripts\python baza.py --od-nowa
..\.venv\Scripts\python podklad_mapy.py
..\.venv\Scripts\python podklad_obszar.py
..\.venv\Scripts\python pobierz_imsma.py
..\.venv\Scripts\python eksport_terenu.py
..\.venv\Scripts\python certyfikat_pdf.py
..\.venv\Scripts\python paczka_zip.py
```

Jak pokazać aplikację jury (tryb demo, 4 kroki, ok. 1,5 min): `SCENARIUSZ_DEMO.md`.

## Wersja online (Streamlit Community Cloud)

Dashboard da się postawić za darmo w [Streamlit Community Cloud](https://share.streamlit.io) (Vercel nie uruchamia aplikacji Streamlit):

1. Zaloguj się na share.streamlit.io kontem GitHub, które ma dostęp do tego repo.
2. **Create app** → repo `Tempiusz/ClearTrace`, gałąź `main`, plik `cleartrace/dashboard.py`.
3. **Advanced settings** → Python 3.12. Sekretów nie trzeba (dashboard nie łączy się z Copernicusem).
4. **Deploy**. Pierwsza instalacja trwa kilka minut, baza SQLite buduje się sama przy pierwszym uruchomieniu.

Co jest przygotowane pod chmurę:
- `cleartrace/requirements.txt` – tylko biblioteki dashboardu (bez rasterio i geopandas, szybsza instalacja),
- `.streamlit/config.toml` w katalogu głównym – Streamlit Cloud czyta konfigurację stąd (podkład mapy z `cleartrace/static/`, ciemny motyw),
- adres podkładu mapy używa `https` poza `localhost` (inaczej przeglądarka blokuje obraz).

Uwaga: dane w aplikacji są publiczne dla każdego z linkiem. Miny i przejazdy są symulowane, etykiety syntetyczne.

## Dashboard (działa offline)

Dwuklik na `dashboard.bat` w głównym folderze albo:

```powershell
cd cleartrace
..\.venv\Scripts\python -m streamlit run dashboard.py
```

i w przeglądarce (Chrome/Edge): `http://localhost:8501`.

- **Demo dla jury** (domyślnie): 4 kroki z przyciskami Wstecz / Dalej: dane z kosmosu → przejazdy wpływają do centrum (przycisk „Odbierz wszystkie”: 20 przejazdów, mapa się aktualizuje) → certyfikat działki → lista dla saperów.
- Język: domyślnie **angielski**, przełącznik **EN | PL** w prawym górnym rogu (teksty w `t("pl", "en")` w `dashboard.py`; certyfikat PDF też w obu językach).
- Aplikacja pokazuje wycinek ok. 7 × 4 km (335 pól) z obszaru 10 × 10 km; granice w `config.OBSZAR_APLIKACJI`.
- **Pełny widok operatora** (schowany, `POKAZ_PRZELACZNIK_TRYBU = True` w `dashboard.py`): wszystkie przejazdy naraz, przełącznik mapy „Wyniki przejazdów / Pola na zdjęciu Sentinel-2”, wybór pola z listy, wczytywanie nowych plików.
- Kliknięcie pola z białym obrysem pokazuje **certyfikat działki**: ślad przejazdu (zielony = pozycja uwierzytelniona przez Galileo OSNMA, żółty = bez uwierzytelnienia), oznaczone miny ze stroną chorągiewki, skrót SHA-256 pliku przejazdu, PDF.
- **Lista dla saperów**: tabela oznaczonych min do pobrania jako CSV albo GeoJSON.
- Nic nie jest pobierane z internetu: mapy rysuje deck.gl wbudowany w Streamlit, a podkładem jest nasze zdjęcie z `cleartrace/static/`. Baza tworzy się sama przy pierwszym uruchomieniu.
- Nowe przejazdy od robotyka: wrzucić pliki do `cleartrace/przejazdy/` i kliknąć „Wczytaj nowe pliki” w dashboardzie.

Pliki przejazdów od robotyka wrzucamy do `cleartrace/przejazdy/` i wczytujemy poleceniem `python baza.py`. Plik o tym samym `run_id`, ale innym skrócie SHA-256, zostanie odrzucony (ktoś zmienił dane).

Wszystkie założenia (parametry robotów, które podała konstruktor Gosia, obszar, progi do symulacji przejazdów) są w `cleartrace/config.py`. Formaty plików JSON dla zespołu opisuje `cleartrace/FORMATY.md`.

## Źródła danych i licencje

- Zawiera zmodyfikowane dane Copernicus Sentinel [2021, 2023, 2024], pobrane przez Copernicus Data Space Ecosystem.
- Copernicus DEM GLO-30: © DLR e.V. 2010–2014 i © Airbus Defence and Space GmbH 2014–2018, udostępnione w ramach programu Copernicus przez Unię Europejską i ESA.
- Granice pól: © współtwórcy OpenStreetMap, licencja ODbL.
- Obszary SHA / CHA / zwolnione: krajowa baza IMSMA Ukrainy, publiczna mapa Ministerstwa Obrony (Mine Action Centre, GICHD, NMAA). Publicznie dostępne, bez jawnej licencji; do pilotażu potrzebna zgoda NMAA / Mine Action Centre.
