# Raspberry PTZ Streamer

Autonomiczny kontroler transmisji dla laptopa (v1 testowa) oraz Raspberry Pi i kamery FEELWORLD POE20X.

> **Pełna specyfikacja projektu:** [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)

## Zakres v1

- **Pełny lokalny panel WWW** (`http://127.0.0.1:8080` lub `http://ADRES_RASPBERRY:8080`):
  - **Panel główny**: stan LIVE/STOP, priorytetowe sterowanie ręczne START / STOP / powrót do AUTO, odliczanie do następnej transmisji, status kamery, sieci, FFmpeg i Watchdoga
  - **Harmonogram**: edycja tygodniowych okien transmisji oraz zdarzeń presetów (względnych `START + X min` i absolutnych `HH:MM`)
  - **PTZ i Presety**: sterowanie kierunkowe (Pan/Tilt/Zoom/Home), wywoływanie i zapisywanie presetów VISCA (UDP/TCP, surowy VISCA lub Sony VISCA-over-IP)
  - **Konfiguracja**: pełna edycja parametrów kamery, RTSP (z testem `ffprobe` wideo/audio), YouTube RTMPS + maskowany klucz streamu, strefa czasowa, tryb **DRY-RUN** (symulacja bez fizycznej kamery)
  - **Logi i Diagnostyka**: dziennik zdarzeń + bieżące wyjście `stderr` z FFmpeg
- **Bezpieczna rekoncyliacja i fail-safe**:
  - po restarcie w aktywnym oknie transmisja wznawia się automatycznie
  - awaria PTZ nigdy nie blokuje ani nie przerywa transmisji FFmpeg
  - konfiguracja i harmonogram użytkownika zapisują się trwale w `./data/` (niezależnie od aktualizacji kodu)
  - retencja YouTube 24 h pozostaje fail-closed do czasu konfiguracji OAuth i testu end-to-end

## Szybki start na laptopie (macOS / Linux) — bez Dockera

```bash
chmod +x scripts/run-local.sh
./scripts/run-local.sh
```

Następnie otwórz w przeglądarce: **http://127.0.0.1:8080**

- Nie musisz tworzyć pliku `.env` — wszystko skonfigurujesz z zakładki **Konfiguracja** w panelu WWW.
- Jeśli testujesz na laptopie bez podłączonej kamery, włącz opcję **Tryb symulacji (DRY-RUN)** w zakładce **Konfiguracja**.
- Do prawdziwego streamingu wymagany jest `ffmpeg` (na macOS: `brew install ffmpeg`, na Linux: `sudo apt install ffmpeg`).

### Uruchomienie na laptopie w Dockerze (macOS / Windows)

```bash
docker compose -f docker-compose.yml -f docker-compose.laptop.yml up -d --build
```

## Szybki start na Raspberry Pi OS 64-bit

```bash
sudo apt update
sudo apt install -y git docker.io docker-compose-plugin
sudo systemctl enable --now docker

sudo mkdir -p /opt/ptz-streamer
sudo chown "$USER":"$USER" /opt/ptz-streamer
git clone https://github.com/Jakub2k2/raspberry-ptz-streamer.git /opt/ptz-streamer
cd /opt/ptz-streamer
docker compose up -d --build
```

Panel: `http://ADRES_RASPBERRY:8080`

## Bezpieczeństwo

Nie commituj `.env` ani plików z katalogu `./data/` (zawierają klucz streamu YouTube i lokalną konfigurację — są już dodane do `.gitignore`).

## Dokumentacja

- [Pełne wymagania i założenia](docs/REQUIREMENTS.md)
- [Architektura](docs/ARCHITECTURE.md)
- [Procedura wdrożenia i testów](docs/DEPLOYMENT.md)
