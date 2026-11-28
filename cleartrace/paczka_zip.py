"""
paczka_zip.py - pakuje materiały informatyka dla zespołu w jeden plik .zip (w głównym folderze projektu).

Zawartość:
  01_dla_robotyka/   teren do Isaac Sim (OBJ + tekstura + mapa wysokości), trasy pokrycia,
                     przydział pól (priorytety.json), format przejazdu (FORMATY.md), przykładowe przejazdy
  02_film_i_pitch/   scenariusz nagrania dashboardu, wykresy i mapy na slajdy
  03_certyfikaty/    certyfikaty działek w PDF (z przykładowych przejazdów)

Uruchomienie (z folderu cleartrace/, po eksport_terenu.py i certyfikat_pdf.py):
  ..\\.venv\\Scripts\\python paczka_zip.py
"""

import zipfile
from datetime import date

import config

NAZWA = f"ClearTrace_informatyk_paczka_{date.today().isoformat()}"
GLOWNY = config.KATALOG.parent

CZYTAJ_MNIE = """ClearTrace: PACZKA OD INFORMATYKA ({data})
============================================
Kod i dashboard są w repozytorium (README.md). Ta paczka to gotowe pliki dla zespołu.
Uczciwie: zdjęcia satelitarne, teren i granice pól są prawdziwe; miny, etykiety i przejazdy są symulowane.

01_dla_robotyka/
  teren/<pole>/teren_<pole>.obj (+ .mtl, tekstura_<pole>.png)
      Teren pod Isaac Sim: METRY, X = wschód, Y = północ, Z = w górę (jak modele Gosi).
      Wysokości: Copernicus DEM GLO-30, tekstura: Sentinel-2 (lato 2024). Oczko siatki 2 m,
      ale prawdziwa szczegółowość danych to 30 m (teren) i 10 m (zdjęcie).
  teren/<pole>/wysokosci_<pole>.png   mapa wysokości 16-bit (zakres w teren_<pole>.json)
  teren/<pole>/teren_<pole>.json      początek układu w UTM, obrys działki, jak połączyć z trasą
  trasy/trasa_*.json                  trasa "kosiarki" (fragment 30 x 30 m) dla Unitree i walca,
                                      ze stroną zrzutu ładunku dla każdej ścieżki
  priorytety.json                     przydział robotów do wszystkich 1083 działek
  FORMATY.md                          format pliku przejazdu (wersja 2: trace = antena + "hdg",
                                      "side" przy neutralizacji Unitree)
  przyklady_przejazdow/*.json         7 przykładowych przejazdów w tym formacie

  Trasa na terenie: punkt (e_utm, n_utm) z trasy -> (e_utm - poczatek_utm[0], n_utm - poczatek_utm[1]).
  Pliki przejazdów z symulacji wrzucamy do cleartrace/przejazdy/ i wczytujemy w dashboardzie.

02_film_i_pitch/
  SCENARIUSZ_NAGRANIA.md   co klikać w dashboardzie do ujęć 4-8 s, 22-26 s, 26-30 s
  *.png                    mapa przed/po nauce, wykres trafności, cechy pól, podgląd Sentinel-2

03_certyfikaty/
  certyfikat_<pole>_<przejazd>.pdf   certyfikaty działek (status Galileo OSNMA, pas, zdarzenia, SHA-256)

Liczby do pitchu: 1083 działki · wysoki priorytet 571 -> 393 · trafność 80% -> 88% (etykiety z symulacji)
· pole 300 x 300 m: walec ok. 93 h, Unitree ok. 400 h.
"""


def main():
    plik_zip = GLOWNY / f"{NAZWA}.zip"
    w = config.WYNIKI
    with zipfile.ZipFile(plik_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr(f"{NAZWA}/CZYTAJ_MNIE.txt", CZYTAJ_MNIE.format(data=date.today().isoformat()))
        for p in sorted((w / "teren").rglob("*")):
            if p.is_file():
                z.write(p, f"{NAZWA}/01_dla_robotyka/teren/{p.relative_to(w / 'teren').as_posix()}")
        for p in sorted(w.glob("trasa_*")):
            z.write(p, f"{NAZWA}/01_dla_robotyka/trasy/{p.name}")
        z.write(config.PRIORYTETY_JSON, f"{NAZWA}/01_dla_robotyka/priorytety.json")
        z.write(config.KATALOG / "FORMATY.md", f"{NAZWA}/01_dla_robotyka/FORMATY.md")
        for p in sorted(config.PRZEJAZDY_PRZYKLADY.glob("*.json")):
            z.write(p, f"{NAZWA}/01_dla_robotyka/przyklady_przejazdow/{p.name}")
        z.write(GLOWNY / "SCENARIUSZ_NAGRANIA.md", f"{NAZWA}/02_film_i_pitch/SCENARIUSZ_NAGRANIA.md")
        for nazwa in ("mapa_przed_po.png", "trafnosc.png", "mapa_cech.png", "podglad_rgb_pola.png"):
            z.write(w / nazwa, f"{NAZWA}/02_film_i_pitch/{nazwa}")
        for p in sorted((w / "certyfikaty").glob("*.pdf")):
            z.write(p, f"{NAZWA}/03_certyfikaty/{p.name}")
        ile = len(z.namelist())
    print(f"{plik_zip.name}: {ile} plików, {plik_zip.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
