@echo off
REM Setup und Start fuer die Finance App (Windows)
REM Aufruf: start.bat
setlocal
cd /d "%~dp0"

REM Venv anlegen wenn noch nicht da
if not exist ".venv" (
    echo Erstelle Python venv...
    python -m venv .venv
)

REM Aktivieren
call ".venv\Scripts\activate.bat"

REM Dependencies installieren wenn noetig
python -c "import streamlit" 2>nul
if errorlevel 1 (
    echo Installiere Dependencies ^(einmalig, dauert ein paar Minuten^)...
    python -m pip install --upgrade pip --quiet
    pip install -r requirements.txt --quiet
)

REM Streamlit starten
echo.
echo Starte Dashboard auf http://localhost:8501
echo Zum Beenden: Strg+C in diesem Fenster
echo.
streamlit run src/app.py
