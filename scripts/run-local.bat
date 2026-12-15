@echo off
setlocal
cd /d "%~dp0.."

where python >nul 2>nul
if errorlevel 1 (
  echo Blad: nie znaleziono Pythona w PATH. Uruchom najpierw: scripts\install-laptop.bat
  pause
  exit /b 1
)

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo UWAGA: Nie znaleziono ffmpeg w PATH. Uruchom scripts\install-laptop.bat aby go zainstalowac.
)

if not exist ".venv\Scripts\python.exe" (
  echo Tworzenie srodowiska wirtualnego .venv...
  python -m venv .venv
)

echo Instalacja / aktualizacja zaleznosci...
".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt

if "%HOST%"=="" set HOST=0.0.0.0
if "%PORT%"=="" set PORT=8080

echo.
echo ==========================================
echo  Raspberry PTZ Streamer - uruchomiono!
echo  Panel na tym laptopie: http://127.0.0.1:%PORT%
echo  Panel z telefonu (LAN): http://ADRES_IP_LAPTOPA:%PORT%
echo  Blokada usypiania Windows aktywna (zostaw laptop na zasilaczu).
echo ==========================================
echo.

".venv\Scripts\uvicorn.exe" app.main:app --host %HOST% --port %PORT%
