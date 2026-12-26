@echo off
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
  where python >nul 2>nul
  if errorlevel 1 (
    echo Blad: nie znaleziono Pythona. Uruchom scripts\install-laptop.bat
    pause
    exit /b 1
  )
  python -m venv .venv
  if errorlevel 1 goto failed
)

rem Do not depend on PyPI or upgrade packages on every unattended startup.
".venv\Scripts\python.exe" -c "import fastapi,uvicorn,apscheduler,pydantic_settings; from zoneinfo import ZoneInfo; ZoneInfo('Europe/Warsaw')" >nul 2>nul
if errorlevel 1 (
  echo Instalacja brakujacych zaleznosci...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
)

where ffmpeg >nul 2>nul
if errorlevel 1 echo UWAGA: FFmpeg poza PATH. Sprawdz konfiguracje FFMPEG_PATH lub uruchom instalator.
where ffprobe >nul 2>nul
if errorlevel 1 echo UWAGA: FFprobe poza PATH. Sprawdz konfiguracje FFPROBE_PATH lub uruchom instalator.

if "%HOST%"=="" set HOST=0.0.0.0
if "%PORT%"=="" set PORT=8080

echo.
echo Raspberry PTZ Streamer
echo Panel: http://127.0.0.1:%PORT%
echo Dane i harmonogram: %CD%\data
echo Podlacz zasilacz i ustaw akcje zamkniecia pokrywy na Nic nie rob.
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host %HOST% --port %PORT%
if errorlevel 1 goto failed
exit /b 0

:failed
echo BLAD: Nie udalo sie uruchomic programu. Sprawdz powyzszy komunikat.
pause
exit /b 1
