#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
OS="$(uname -s)"

echo "=================================================="
echo " Raspberry PTZ Streamer — Instalator na laptopa"
echo " System: $OS"
echo "=================================================="

if [ "$OS" = "Darwin" ]; then
  if ! command -v brew >/dev/null 2>&1; then
    echo "Błąd: brak Homebrew. Zainstaluj Homebrew ze strony https://brew.sh i uruchom skrypt ponownie."
    exit 1
  fi
  if ! command -v python3.12 >/dev/null 2>&1 && ! command -v python3.11 >/dev/null 2>&1; then
    echo "[1/3] Instalacja Python 3.12 przez Homebrew..."
    brew install python@3.12
  else
    echo "[1/3] Python 3.11+ już zainstalowany."
  fi
  if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "[2/3] Instalacja FFmpeg przez Homebrew..."
    brew install ffmpeg
  else
    echo "[2/3] FFmpeg już zainstalowany ($(command -v ffmpeg))."
  fi
elif [ "$OS" = "Linux" ]; then
  if command -v apt-get >/dev/null 2>&1; then
    echo "[1/3] Instalacja python3, venv, ffmpeg oraz narzędzi audio (alsa/pulse)..."
    sudo apt-get update
    sudo apt-get install -y python3 python3-venv python3-pip ffmpeg alsa-utils pulseaudio-utils
  else
    echo "UWAGA: Nie wykryto apt-get. Upewnij się, że masz zainstalowane: python3 (3.11+), python3-venv oraz ffmpeg."
  fi
fi

PYTHON_BIN=""
for candidate in python3.12 python3.11 python3.13 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v "$candidate")"
    break
  fi
done

echo "[3/3] Tworzenie .venv ($PYTHON_BIN) i instalacja zależności Python..."
"$PYTHON_BIN" -m venv "$ROOT_DIR/.venv"
"$ROOT_DIR/.venv/bin/pip" install --upgrade pip
"$ROOT_DIR/.venv/bin/pip" install -r "$ROOT_DIR/requirements.txt"

echo ""
echo "Instalacja zakończona! Uruchom teraz:"
echo "  ./scripts/run-local.sh"
