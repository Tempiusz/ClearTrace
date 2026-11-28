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
| `krok4_nauka_z_przejazdow.py` | domknięcie pętli: model douczony na wynikach plików przejazdów z bazy (widok „Po przejazdach”; dashboard robi to też przyciskiem) | `wyniki/priorytety.json` |
| `eksport_terenu.py` | teren dla robotyka (Isaac Sim): siatka OBJ z DEM + tekstura Sentinel-2 + mapa wysokości, dla pól z przejazdami i trasami | `wyniki/teren/<pole>/` |
| `certyfikat_pdf.py` | certyfikat działki jako PDF (A4) dla każdego przejazdu; dashboard ma przycisk „Pobierz certyfikat (PDF)” | `wyniki/certyfikaty/*.pdf` |
| `paczka_zip.py` | pakuje materiały dla zespołu (teren, trasy, przejazdy, certyfikaty, scenariusz nagrania) | `ClearTrace_informatyk_paczka_*.zip` |
| `podklad_mapy.py` | podkład mapy dla dashboardu z naszych zdjęć Sentinel-2 (2021 i 2024), przeliczony do Web Mercator | `static/s2_*.png`, `static/podklad.json` |
| `dashboard.py` | dashboard Streamlit: mapa priorytetów (przed/po nauce), wykres trafności, certyfikat działki | strona `http://localhost:8501` |
| `krok1_falszywe_pola.py` | zapasowo: 225 zmyślonych pól (bez internetu) | `wyniki/pola.json` |

```powershell
cd cleartrace
..\.venv\Scripts\python krok1_prawdziwe_dane.py
..\.venv\Scripts\python krok2_cechy_pol.py
..\.venv\Scripts\python krok3_petla_uczenia.py
..\.venv\Scripts\python trasa_pokrycia.py
..\.venv\Scripts\python generator_przejazdow.py
..\.venv\Scripts\python baza.py --od-nowa
..\.venv\Scripts\python krok4_nauka_z_przejazdow.py
..\.venv\Scripts\python podklad_mapy.py
..\.venv\Scripts\python eksport_terenu.py
..\.venv\Scripts\python certyfikat_pdf.py
..\.venv\Scripts\python paczka_zip.py
```

Scenariusz nagrania ujęć z dashboardu do filmu: `SCENARIUSZ_NAGRANIA.md`.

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

- Mapa: działki na prawdziwym zdjęciu Sentinel-2, kolor = priorytet; przełącznik **Przed nauką / Po nauce**.
- Kliknięcie pola z białym obrysem (albo wybór z listy) pokazuje **certyfikat działki**: ślad przejazdu (zielony = pozycja podpisana przez Galileo OSNMA, pomarańczowy = bez podpisu), detekcje i neutralizacje, skrót SHA-256 pliku przejazdu z przyciskiem „Sprawdź skrót teraz”.
- Nic nie jest pobierane z internetu: mapy rysuje deck.gl wbudowany w Streamlit, a podkładem jest nasze zdjęcie z `cleartrace/static/`. Baza tworzy się sama przy pierwszym uruchomieniu.
- Nowe przejazdy od robotyka: wrzucić pliki do `cleartrace/przejazdy/` i kliknąć „Wczytaj nowe pliki” w dashboardzie.

Pliki przejazdów od robotyka wrzucamy do `cleartrace/przejazdy/` i wczytujemy poleceniem `python baza.py`. Plik o tym samym `run_id`, ale innym skrócie SHA-256, zostanie odrzucony (ktoś zmienił dane).

Wszystkie założenia (parametry robotów od Gosi, konstruktor, obszar, parametry pętli) są w `cleartrace/config.py`. Formaty plików JSON dla zespołu opisuje `cleartrace/FORMATY.md`.

## Źródła danych i licencje

- Zawiera zmodyfikowane dane Copernicus Sentinel [2021, 2023, 2024], pobrane przez Copernicus Data Space Ecosystem.
- Copernicus DEM GLO-30: © DLR e.V. 2010–2014 i © Airbus Defence and Space GmbH 2014–2018, udostępnione w ramach programu Copernicus przez Unię Europejską i ESA.
- Granice pól: © współtwórcy OpenStreetMap, licencja ODbL.
