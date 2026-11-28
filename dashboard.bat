@echo off
rem Uruchamia dashboard ClearTrace (dziala offline) i otwiera go w przegladarce.
rem Zamkniecie tego okna wylacza dashboard.
cd /d "%~dp0cleartrace"
"..\.venv\Scripts\python.exe" -m streamlit run dashboard.py --server.headless false
