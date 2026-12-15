@echo off
setlocal
cd /d "%~dp0.."

echo ==================================================
echo  Raspberry PTZ Streamer - Instalator na Windows
echo ==================================================
echo.

set "HAS_PY=0"
python --version >nul 2>nul
if not errorlevel 1 set "HAS_PY=1"

set "HAS_FFMPEG=0"
ffmpeg -version >nul 2>nul
if not errorlevel 1 set "HAS_FFMPEG=1"

where winget >nul 2>nul
if errorlevel 1 goto :no_winget

if "%HAS_PY%"=="0" (
  echo [1/4] Instalacja Python 3.12 przez winget...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
) else (
  echo [1/4] Python juz zainstalowany.
)

if "%HAS_FFMPEG%"=="0" (
  echo [2/4] Instalacja FFmpeg przez winget...
  winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
) else (
  echo [2/4] FFmpeg juz zainstalowany.
)
goto :after_winget

:no_winget
echo UWAGA: Brak winget. Zainstaluj recznie Python 3.12 ze strony python.org oraz FFmpeg ze strony gyan.dev/ffmpeg.

:after_winget
echo.
echo [3/4] Tworzenie srodowiska Python .venv i instalacja pakietow...

set "PY_CMD="
py -3 --version >nul 2>nul
if not errorlevel 1 set "PY_CMD=py -3"
if "%PY_CMD%"=="" (
  python --version >nul 2>nul
  if not errorlevel 1 set "PY_CMD=python"
)

if "%PY_CMD%"=="" (
  echo.
  echo UWAGA: Python zostal dopiero zainstalowany lub nie jest jeszcze widoczny w PATH.
  echo Zamknij to okno i uruchom scripts\install-laptop.bat jeszcze raz.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  %PY_CMD% -m venv .venv
  if errorlevel 1 (
    echo BLAD tworzenia .venv!
    pause
    exit /b 1
  )
)

".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo BLAD instalacji pakietow z requirements.txt!
  pause
  exit /b 1
)

echo.
echo [4/4] Gotowe!
echo   Opcjonalnie na laptopie:
echo   - W Opcjach zasilania ustaw akcje zamkniecia pokrywy na "Nic nie rob".
echo   - Uruchom teraz: scripts\run-local.bat
echo.
pause
