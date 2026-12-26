@echo off
setlocal
cd /d "%~dp0.."

echo ==================================================
echo  Raspberry PTZ Streamer - Instalator na Windows
echo ==================================================
echo.

where winget >nul 2>nul
if errorlevel 1 (
  echo UWAGA: Brak winget. Zainstaluj recznie Python 3.12 (python.org) oraz FFmpeg (gyan.dev/ffmpeg).
) else (
  where python >nul 2>nul
  if errorlevel 1 (
    echo [1/4] Instalacja Python 3.12 przez winget...
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  ) else (
    echo [1/4] Python juz zainstalowany.
  )

  where ffmpeg >nul 2>nul
  if errorlevel 1 (
    echo [2/4] Instalacja FFmpeg przez winget...
    winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
  ) else (
    echo [2/4] FFmpeg juz zainstalowany.
  )
)

echo.
echo [3/4] Tworzenie srodowiska Python (.venv) i instalacja pakietow...
where python >nul 2>nul
if errorlevel 1 (
  echo BLAD: Po instalacji Pythona zamknij to okno, otworz ponownie terminal i uruchom scripts\install-laptop.bat jeszcze raz.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

echo.
echo [4/4] Opcjonalna konfiguracja zasilania i zapory (Windows)...
echo   - Aby ustawic brak usypiania przy zamknietej klapie na zasilaczu:
echo     powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0 ^&^& powercfg /setactive SCHEME_CURRENT
echo   - Aby otworzyc port 8080 w sieci prywatnej (uruchom jako Administrator):
echo     netsh advfirewall firewall add rule name="PTZ Streamer 8080" dir=in action=allow protocol=TCP localport=8080 profile=private
echo.
echo Instalacja zakonczona! Uruchom teraz: scripts\run-local.bat
pause

exit /b 0

:failed
echo BLAD: Instalacja nie powiodla sie. Sprawdz powyzszy komunikat.
pause
exit /b 1
