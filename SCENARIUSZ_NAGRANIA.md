# ClearTrace: scenariusz nagrania dashboardu (ujęcia do filmu 30 s)

Plan filmu przewiduje trzy ujęcia z dashboardu: **4–8 s** (mapa priorytetów), **22–26 s** (mapa zmienia się po nauce) i **26–30 s** (certyfikat z zielonym Galileo). Każde nagrywamy osobno, po kilka sekund zapasu, a tniemy w montażu.

## Przygotowanie (raz, przed nagraniem)
1. Dwuklik na `dashboard.bat`. Dashboard otworzy się w przeglądarce (najlepiej Chrome albo Edge).
2. Pełny ekran przeglądarki: **F11**. Ekran 1920 × 1080, powiększenie przeglądarki 100% (Ctrl + 0).
3. Odśwież stronę (F5), żeby zacząć od widoku „Przed nauką”.
4. Nagrywanie: Windows **Win + Alt + R** (Xbox Game Bar) albo OBS. Kursor myszy odsuń z kadru, gdy nie klikasz.
5. Dashboard działa bez internetu. Można wyłączyć Wi-Fi, żeby nic nie wyskakiwało.

## Ujęcie A (do 4–8 s): mapa priorytetów
- Start: widok **Przed nauką**, zdjęcie **2024**.
- 0–2 s: nieruchomy kadr na mapę (czerwone i zielone działki na zdjęciu Sentinel-2).
- 2–4 s: przełącz **Zdjęcie Sentinel-2** na **2021**, potem z powrotem na **2024** (widać, jak pola zmieniły się od wojny).
- 4–6 s: najedź myszą na jedno czerwone pole, pojawi się dymek z priorytetem i robotem.
- Tekst na filmie (dodać w montażu): „Copernicus Sentinel-2 → priorytet każdego pola”.

## Ujęcie B (do 22–26 s): mapa zmienia się po nauce
- Start: widok **Przed nauką**.
- 0–1 s: nieruchomy kadr.
- 1 s: klik **Po nauce**. Dużo czerwonych pól robi się zielonych (571 → 393 pól wysokiego priorytetu).
- 3 s: klik **Po przejazdach**. Kilka pól wokół działki izium-991 (walec odpalił tam minę) zmienia kolor.
- Na końcu: zbliżenie montażowe na kafelek „Trafność modelu 80% → 88%”.
- Tekst na filmie: „Każdy przejazd robota uczy mapę”. Uczciwie w głosie lub napisie: „etykiety z symulacji”.

**Wariant „na żywo” na scenie:** wrzuć nowy plik przejazdu do `cleartrace\przejazdy\`, rozwiń „Wczytaj nowe przejazdy z folderu przejazdy/”, kliknij **Wczytaj nowe pliki i naucz model**, potem **Po przejazdach**.

## Ujęcie C (do 26–30 s): certyfikat z zielonym Galileo
- Z listy „…albo wybierz pole z przejazdem” wybierz **izium-223** (Unitree, 3 detekcje).
- Przewiń w dół do certyfikatu (kółko myszy nad mapą przybliża i oddala, obok mapy przewija stronę).
- 0–2 s: kadr na zielony pasek „Pozycja uwierzytelniona przez Galileo OSNMA” i mapę pasa z detekcjami.
- 2–3 s: klik **Sprawdź skrót teraz**, pojawia się „Skrót zgodny”.
- Tekst na filmie: „Galileo OSNMA podpisuje pozycję · certyfikat działki”.

## Ujęcia zapasowe (na slajdy albo pytania jury)
- **izium-063**: zagłuszanie GNSS, pomarańczowy fragment śladu i pomarańczowy status.
- **izium-991**: walec odpala minę na polu „zielonym” (pomyłka modelu wraca jako etykieta).
- **izium-427**: walec bez min: „sprawdzone na miny przeciwpiechotne naciskowe… nie wyklucza min przeciwpancernych”.
- Przycisk **Pobierz certyfikat (PDF)**: gotowy certyfikat do pokazania jury.

## Czego nie pokazywać / nie mówić
- Nie mówić „pole czyste” przy walcu.
- Nie mówić, że model „wie, gdzie są miny”: miny i etykiety są syntetyczne, pokazujemy mechanizm.
