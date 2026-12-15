@echo off
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
  echo Brak srodowiska .venv. Uruchom najpierw scripts\install-laptop.bat
  pause
  exit /b 1
)

ffmpeg -version >nul 2>nul
if errorlevel 1 (
  echo UWAGA: Nie znaleziono ffmpeg w PATH. Jesli dopiero go zainstalowales, uruchom ponownie komputer lub terminal.
)

if "%HOST%"=="" set HOST=0.0.0.0
if "%PORT%"=="" set PORT=8080

echo.
echo ==========================================
echo  Raspberry PTZ Streamer - uruchomiono!
echo  Panel na tym laptopie: http://127.0.0.1:%PORT%
echo  Panel z telefonu LAN:  http://ADRES_IP_LAPTOPA:%PORT%
echo  Blokada usypiania Windows aktywna - zostaw laptop na zasilaczu.
echo ==========================================
echo.

".venv\Scripts\uvicorn.exe" app.main:app --host %HOST% --port %PORT%
echo.
echo Serwer zakonczyl dzialanie.
pause
