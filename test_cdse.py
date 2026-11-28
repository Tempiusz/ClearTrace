"""
Test połączenia z Copernicus Data Space Ecosystem (CDSE).

Co robi:
  1. Czyta login i hasło z pliku .env (nie z kodu!).
  2. Prosi serwer logowania CDSE o "token" - to jak przepustka ważna kilka minut,
     którą potem pokazujemy przy pobieraniu danych.
  3. Dodatkowo sprawdza katalog zdjęć (STAC) - czy widzi jakąkolwiek scenę
     Sentinel-2 nad Izium. Ten krok nie wymaga logowania.

Uruchomienie:  .venv\\Scripts\\python test_cdse.py
Hasło nigdy nie jest wypisywane na ekran.
"""

import os
import sys

import requests
from dotenv import load_dotenv

# Adres serwera logowania CDSE (oficjalny, z dokumentacji CDSE)
TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/"
    "protocol/openid-connect/token"
)
# Katalog zdjęć CDSE w standardzie STAC
STAC_URL = "https://stac.dataspace.copernicus.eu/v1/search"


def pobierz_token(uzytkownik: str, haslo: str) -> str:
    """Loguje się do CDSE i zwraca token dostępu (tekst)."""
    odpowiedz = requests.post(
        TOKEN_URL,
        data={
            "client_id": "cdse-public",  # publiczny klient CDSE
            "grant_type": "password",
            "username": uzytkownik,
            "password": haslo,
        },
        timeout=30,
    )
    if odpowiedz.status_code != 200:
        # Wypisujemy tylko kod błędu, nigdy hasła
        raise RuntimeError(
            f"Logowanie nieudane (kod {odpowiedz.status_code}). "
            "Sprawdź login i hasło w pliku .env."
        )
    return odpowiedz.json()["access_token"]


def sprawdz_katalog() -> int:
    """Pyta katalog STAC o sceny Sentinel-2 L2A nad Izium z lipca 2021."""
    zapytanie = {
        "collections": ["sentinel-2-l2a"],
        "bbox": [37.18, 49.16, 37.32, 49.26],  # ok. 10x10 km wokół Izium
        "datetime": "2021-07-01T00:00:00Z/2021-07-31T23:59:59Z",
        "limit": 5,
    }
    odpowiedz = requests.post(STAC_URL, json=zapytanie, timeout=30)
    odpowiedz.raise_for_status()
    return len(odpowiedz.json().get("features", []))


def main() -> None:
    load_dotenv()  # wczytuje zmienne z pliku .env
    uzytkownik = os.getenv("CDSE_USER", "").strip()
    haslo = os.getenv("CDSE_PASSWORD", "").strip()

    if not uzytkownik or not haslo:
        print("Brak CDSE_USER lub CDSE_PASSWORD w pliku .env - uzupełnij go.")
        sys.exit(1)

    token = pobierz_token(uzytkownik, haslo)
    print(f"Logowanie: OK (token ma {len(token)} znaków, nie pokazuję go)")

    liczba = sprawdz_katalog()
    print(f"Katalog STAC: OK (znaleziono {liczba} scen Sentinel-2 nad Izium, lipiec 2021)")

    print("OK")


if __name__ == "__main__":
    main()
