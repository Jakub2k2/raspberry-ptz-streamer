# Raspberry PTZ Streamer

Autonomiczny kontroler transmisji dla Raspberry Pi i kamery FEELWORLD POE20X.

> **Pełna specyfikacja projektu:** [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)  
> Dokument zawiera założenia sprzętowe i programowe, harmonogram, PTZ, YouTube, retencję 24 h, recovery po awarii/zasilaniu, watchdog, panel, deployment, przyszłe AI, kryteria akceptacji oraz listę otwartych parametrów.

## Zakres v0.1

- RTSP z kamery -> FFmpeg -> YouTube RTMPS
- centralny harmonogram w strefie Europe/Warsaw
- automatyczny start po restarcie Raspberry Pi
- recovery: jeśli urządzenie uruchomi się w aktywnym oknie transmisji, uruchamia stream
- wywoływanie presetów PTZ przez VISCA over IP
- prosty lokalny panel WWW/API
- healthcheck kamery i procesu FFmpeg
- konfiguracja przez zmienne środowiskowe
- trwałe dane w `./data`
- przygotowana warstwa pod YouTube Data API i retencję archiwów 24 h

AI nie jest częścią v0.1.

## Bezpieczeństwo

Nie commituj `.env`, tokenów OAuth, klucza streamu YouTube ani hasła kamery. Skopiuj `.env.example` do `.env` bezpośrednio na Raspberry Pi.

## Szybki start na Raspberry Pi OS 64-bit

```bash
sudo apt update
sudo apt install -y git docker.io docker-compose-plugin
sudo systemctl enable --now docker

sudo mkdir -p /opt/ptz-streamer
sudo chown "$USER":"$USER" /opt/ptz-streamer
git clone https://github.com/Jakub2k2/raspberry-ptz-streamer.git /opt/ptz-streamer
cd /opt/ptz-streamer
cp .env.example .env
nano .env
docker compose up -d --build
```

Panel: `http://ADRES_RASPBERRY:8080`

## Harmonogram

Znane godziny startu to środa 18:00 i niedziela 12:00. Czasy końca w bieżącym `schedule.json` są wyłącznie wartościami tymczasowymi i muszą zostać ustalone przed produkcją.

## FEELWORLD POE20X

Adres RTSP i sposób transportu VISCA należy potwierdzić na konkretnej kamerze/firmware. Implementacja PTZ używa konfigurowalnego transportu TCP/UDP i surowych komend VISCA preset recall.

## Dokumentacja

- [Pełne wymagania i założenia](docs/REQUIREMENTS.md)
- [Architektura](docs/ARCHITECTURE.md)
- [Procedura wdrożenia i testów](docs/DEPLOYMENT.md)

## Etapy

1. test RTSP/audio
2. test niepublicznego YouTube Live
3. test VISCA/presetów
4. test harmonogramu
5. test restartu Raspberry Pi podczas aktywnego okna
6. test zaniku zasilania i recovery
7. dopiero potem produkcja
