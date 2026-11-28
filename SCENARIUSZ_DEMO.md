# ClearTrace: demo aplikacji dla jury (ok. 2 minuty)

Aplikacja to **centrum danych**: zbiera dane z kosmosu i pliki przejazdów robotów, agreguje je i oddaje
saperom listę oznaczonych min oraz certyfikat działki. Nie ma tu modelu ani przewidywania min.

Adres online: **https://cleartrace.streamlit.app** (kod QR jest na slajdach). Lokalnie: `dashboard.bat`.

## Przygotowanie
1. Otwórz aplikację **kilka minut przed** występem. Darmowa aplikacja w Streamlit Cloud usypia się po kilku dniach
   bez ruchu, a wybudzenie trwa ok. minuty.
2. Przeglądarka na pełny ekran (**F11**), powiększenie 100% (**Ctrl + 0**).
3. Na górze musi być zaznaczone **Demo dla jury**. Jeśli ktoś już klikał, naciśnij **Od nowa**.
4. Kółko myszy nad mapą przybliża i oddala mapę; stronę przewijaj obok mapy.

## Krok 1: Dane z kosmosu (ok. 20 s)
- Mapa pokazuje 1083 pola w okolicach Izium na zdjęciu Copernicus Sentinel-2.
- Przełącz **Zdjęcie Sentinel-2** na **2021** i z powrotem na **2024**: widać, jak pola zmieniły się od wojny.
- Najedź na pomarańczowe pole: dymek pokazuje spadek zieleni (NDVI) i ślady wypalenia (dNBR).
- Do powiedzenia: „Sentinel-2 nie wykrywa min. Mówi nam tylko, co się zmieniło na polu od 2021. Jawna reguła:
  pole z wyraźną zmianą sprawdza Go2 z wykrywaczem metali i georadarem, pole bez zmian tani walec.”
- **Dalej →**

## Krok 2: Przejazdy wpływają do centrum (ok. 30 s)
- Kliknij **Odbierz przejazd z robota** kilka razy. Kolejność jest ustawiona pod demo:
  1. `run-gen-004` walec, izium-427, nic nie odpaliło,
  2. `run-gen-005` walec, izium-422, nic nie odpaliło,
  3. `run-gen-001` **Go2, izium-223, 3 miny oznaczone**,
  4. `run-gen-002` Go2, izium-785, 2 miny oznaczone,
  5. `run-gen-007` walec, izium-063, **zagłuszanie GNSS**: 129 punktów bez uwierzytelnienia OSNMA,
  6. `run-gen-003` Go2, izium-624, bez alarmów,
  7. `run-gen-006` walec, izium-991, mina naciskowa odpaliła pod walcem.
- Po każdym kliknięciu zielony pasek mówi, co przyszło (robot, pole, alarmy, OSNMA, początek skrótu SHA-256),
  a kolory pól i lista odebranych przejazdów się aktualizują.
- Do powiedzenia: „Każdy robot po pracy oddaje plik: ślad z pozycją uwierzytelnioną przez Galileo OSNMA
  i miejsca wykrytych min. Centrum danych tylko to zlicza i układa na mapie.”
- Wystarczą 3–4 przejazdy (do pierwszego Go2 z minami). **Dalej →**

## Krok 3: Certyfikat działki (ok. 30 s)
- Otwiera się certyfikat pola z minami (izium-223). Przewiń w dół.
- Pokaż: zielony pasek **Pozycja uwierzytelniona przez Galileo OSNMA**, mapę pasa z pomarańczowymi punktami
  (najedź: „mina oznaczona: spray + chorągiewka”), zakres sprawdzenia (wykrywacz + GPR).
- Opcjonalnie kliknij **Pobierz certyfikat (PDF)**.
- Inne pole: kliknij na mapie pole z białym obrysem. Ciekawe przypadki:
  - **izium-063**: żółty fragment śladu i ostrzeżenie o zagłuszaniu,
  - **izium-427**: walec, „nigdy nie mówimy pole czyste”: walec nie odpala min przeciwpancernych.
- **Dalej →**

## Krok 4: Lista dla saperów (ok. 15 s)
- Tabela oznaczonych min: pole, czas, współrzędne, po której stronie stoi chorągiewka, czy pozycja z OSNMA.
- Przyciski **Pobierz CSV** i **Pobierz GeoJSON** (GeoJSON otwiera każdy program GIS i nawigacja w telefonie).
- Do powiedzenia: „Robot tylko wykrywa i oznacza. Saper wchodzi tylko tam, gdzie jest alarm, i to on neutralizuje minę.”
- **Dalej →**

## Krok 5: Czy dane są prawdziwe? (ok. 20 s)
- Po lewej: skrót SHA-256 oryginalnego pliku przejazdu, zielone „Skrót zgodny”.
- Po prawej włącz **Pokaż skutek zmiany**: ktoś zmienił jeden znak w pliku (`"osnma": true` na `false`),
  skrót jest zupełnie inny, czerwone „Skrót NIEZGODNY”.
- Do powiedzenia: „OSNMA wykrywa podrobiony sygnał Galileo w odbiorniku, a SHA-256 pokazuje,
  czy ktoś poprawiał plik po przejeździe.”

## Uczciwie, jeśli jury zapyta
- Przejazdy i miny są **symulowane**, etykiety syntetyczne: mówimy to otwarcie. Prawdziwe są zdjęcia
  Sentinel-2, model terenu Copernicus DEM i granice pól z OpenStreetMap.
- Aplikacja niczego nie przewiduje. Reguła przydziału robota jest jawna (progi w `config.py`) i może ją zmienić
  operator rozminowania.
- Status OSNMA w demo pochodzi z symulacji. W terenie daje go odbiornik z obsługą OSNMA (np. Septentrio mosaic-X5),
  a dokładność ok. 20 cm daje usługa Galileo HAS. Szczegóły potwierdzamy z EUSPA / GSC.
- O zwolnieniu terenu decyduje operator rozminowania według standardów IMAS. Certyfikat jest materiałem dowodowym.

## Pełny widok operatora
Przełącznik na górze **Pełny widok operatora** pokazuje wszystkie przejazdy naraz, mapę „Zmiany z Sentinel-2”,
wybór pola z listy i wczytywanie nowych plików przejazdów z folderu `cleartrace/przejazdy/`.
