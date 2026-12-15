#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

PYTHON_BIN=""
for candidate in python3.12 python3.11 python3.13 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v "$candidate")"
    break
  fi
done

if [ -z "$PYTHON_BIN" ]; then
  echo "Błąd: nie znaleziono Pythona 3. Uruchom najpierw: ./scripts/install-laptop.sh"
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "UWAGA: Nie znaleziono ffmpeg w PATH (uruchom ./scripts/install-laptop.sh, aby go zainstalować)."
fi

VENV_DIR="$ROOT_DIR/.venv"
if [ ! -d "$VENV_DIR" ]; then
  echo "Tworzenie środowiska wirtualnego w $VENV_DIR ($PYTHON_BIN)..."
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

echo "Instalacja / aktualizacja zależności..."
"$VENV_DIR/bin/pip" install --quiet --upgrade pip
"$VENV_DIR/bin/pip" install --quiet -r requirements.txt

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8080}"
LAN_IP="$(python3 -c 'import socket; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("8.8.8.8",80)); print(s.getsockname()[0]); s.close()' 2>/dev/null || echo "ADRES_IP_LAPTOPA")"

echo ""
echo "=========================================="
echo " Raspberry PTZ Streamer — uruchomiono!"
echo " Panel na tym laptopie: http://127.0.0.1:${PORT}"
echo " Panel z telefonu (LAN): http://${LAN_IP}:${PORT}"
echo " Konfiguracja i harmonogram: ${ROOT_DIR}/data/"
echo "=========================================="
echo ""

exec "$VENV_DIR/bin/uvicorn" app.main:app --host "$HOST" --port "$PORT"
