# ClearTrace: demo aplikacji dla jury (ok. 1,5 minuty)

Aplikacja to **centrum danych**: zbiera dane z kosmosu i pliki przejazdów robotów, agreguje je i oddaje
saperom listę oznaczonych min oraz certyfikat działki. Nie ma tu modelu ani przewidywania min.

Adres online: **https://cleartrace.streamlit.app** (kod QR jest na slajdach). Lokalnie: `dashboard.bat`.

## Przygotowanie
1. Otwórz aplikację **kilka minut przed** występem. Darmowa aplikacja w Streamlit Cloud usypia się po kilku dniach
   bez ruchu, a wybudzenie trwa ok. minuty.
2. Przeglądarka na pełny ekran (**F11**), powiększenie 100% (**Ctrl + 0**).
3. Strona zawsze otwiera się w demo, **po angielsku** (przełącznik **EN | PL** w prawym górnym rogu; przyciski po
   angielsku: **Next →**, **Receive all**, **Start over**). Jeśli ktoś już klikał, naciśnij **Start over**.
4. Kółko myszy nad mapą przybliża i oddala mapę; stronę przewijaj obok mapy.

## Krok 1: Gdzie szukać (ok. 20 s)
- Na zdjęciu Sentinel-2 widać obszary z krajowej bazy IMSMA: podejrzane (SHA, żółte), potwierdzone (CHA, czerwone)
  i teren już zwolniony (zielony). Najedź na obszar: dymek pokazuje typ, powierzchnię i numer w IMSMA.
- Do powiedzenia: „We start from Ukraine's national mine action database: suspected and confirmed hazardous areas,
  on a free Copernicus map. Two robots, two jobs: on confirmed, high-threat areas the robot dog with a metal
  detector and radar investigates every strip and marks each mine; on suspected, low-threat areas the cheap roller
  confirms whether there are mines at all.”
- Jeśli jury zapyta: dane IMSMA są publiczne, ale niepełne (strefa przyfrontowa i tereny okupowane nie są badane).
- **Dalej →**

## Krok 2: Przejazdy wpływają do centrum (ok. 20 s)
- Kliknij **Odbierz wszystkie**. Do centrum trafia 20 przejazdów, każdy po **całym polu**:
  - **wysokie zagrożenie (CHA):** Go2 dokładnie zbadał 4 pola i oznaczył miny dla saperów,
  - **niskie zagrożenie (SHA):** walec sprawdził 16 pól; na 3 mina odpaliła (obszar potwierdzony, idzie Go2),
    na reszcie nic nie odpaliło (dowód do zwolnienia terenu); na jednym było **zagłuszanie GNSS**.
- Zielony pasek podsumowuje, co przyszło, a pola na mapie zmieniają kolor (pomarańczowe = oznaczone miny).
- Do powiedzenia: „Każdy robot po pracy oddaje plik: ślad z pozycją uwierzytelnioną przez Galileo OSNMA
  i miejsca wykrytych min. Centrum danych tylko to zbiera i układa na mapie.”
- **Dalej →**

## Krok 3: Certyfikat działki (ok. 30 s)
- Otwiera się certyfikat pola Go2 z największą liczbą min (obszar CHA, numer IMSMA w nagłówku). Przewiń w dół.
- Pokaż: zielony pasek **Pozycja uwierzytelniona przez Galileo OSNMA**, mapę pola pokrytego w całości pasami
  cewki i pomarańczowe punkty min (najedź: „mina oznaczona: spray + chorągiewka”), zakres sprawdzenia
  (wykrywacz + GPR) i skrót SHA-256 pliku przejazdu.
- Opcjonalnie kliknij **Pobierz certyfikat (PDF)**.
- Inne pole: kliknij na mapie pole z białym obrysem. Ciekawe przypadki:
  - **izium-312**: walec z zagłuszaniem GNSS, żółty fragment śladu i ostrzeżenie,
  - dowolne turkusowe pole: walec, „nigdy nie mówimy pole czyste”, bo walec nie odpala min przeciwpancernych.
- **Dalej →**

## Krok 4: Lista dla saperów (ok. 15 s)
- Tabela oznaczonych min: pole, czas, współrzędne, po której stronie stoi chorągiewka, czy pozycja z OSNMA.
- Przyciski **Pobierz CSV** i **Pobierz GeoJSON** (GeoJSON otwiera każdy program GIS i nawigacja w telefonie).
- Do powiedzenia: „Robot tylko wykrywa i oznacza. Saper wchodzi tylko tam, gdzie jest alarm, i to on neutralizuje minę.”

## Uczciwie, jeśli jury zapyta
- Przejazdy i miny są **symulowane**, etykiety syntetyczne: mówimy to otwarcie. Prawdziwe są zdjęcia
  Sentinel-2, model terenu Copernicus DEM i granice pól z OpenStreetMap.
- Aplikacja niczego nie przewiduje. Reguła przydziału robota jest jawna (progi w `config.py`) i może ją zmienić
  operator rozminowania.
- Pełne pokrycie pola przez Go2 to w symulacji ok. 100 h jazdy (cewka 30 cm, 0,25 m/s). W praktyce na jedno pole
  wysyła się kilka robotów albo walec robi pierwsze przejście.
- Status OSNMA w demo pochodzi z symulacji. W terenie daje go odbiornik z obsługą OSNMA (np. Septentrio mosaic-X5),
  a dokładność ok. 20 cm daje usługa Galileo HAS. Szczegóły potwierdzamy z EUSPA / GSC.
- O zwolnieniu terenu decyduje operator rozminowania według standardów IMAS. Certyfikat jest materiałem dowodowym.

## Pełny widok operatora
Jest schowany (w `dashboard.py` `POKAZ_PRZELACZNIK_TRYBU = False`). Po ustawieniu `True` na górze pojawia się
przełącznik: wszystkie przejazdy naraz, mapa „Pola na zdjęciu Sentinel-2”, wybór pola z listy i wczytywanie
nowych plików przejazdów z folderu `cleartrace/przejazdy/`.
