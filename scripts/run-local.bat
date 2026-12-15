@echo off
setlocal
cd /d "%~dp0.."

where python >nul 2>nul
if errorlevel 1 (
  echo Blad: nie znaleziono Pythona w PATH. Zainstaluj Python 3.11+ ze strony python.org i zaznacz "Add Python to PATH".
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Tworzenie srodowiska wirtualnego .venv...
  python -m venv .venv
)

echo Instalacja / aktualizacja zaleznosci...
".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt

if "%HOST%"=="" set HOST=127.0.0.1
if "%PORT%"=="" set PORT=8080

echo.
echo ==========================================
echo  Raspberry PTZ Streamer - uruchomiono!
echo  Panel WWW: http://%HOST%:%PORT%
echo  Blokada usypiania Windows aktywna (zostaw laptop na zasilaczu).
echo ==========================================
echo.

".venv\Scripts\uvicorn.exe" app.main:app --host %HOST% --port %PORT%
