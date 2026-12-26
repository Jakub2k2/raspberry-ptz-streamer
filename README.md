# Raspberry PTZ Streamer

Autonomiczny kontroler transmisji dla laptopa (v1 testowa) oraz Raspberry Pi i kamery FEELWORLD POE20X.

> **Pełna specyfikacja projektu:** [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)

## Aktualizacja Windows — wersja 1.1.0 (26.12.2026)

Naprawa współpracy z nowymi kompilacjami FFmpeg: usunięto przestarzałe `-thread_queue_size` ze wszystkich wejść. Zmiana obejmuje również wejścia USB/Jack. Zgodność konfiguracji zachowana: dotychczasowe `audio_source=jack` oznacza dowolne lokalne wejście audio, w tym interfejs USB.

1. Zatrzymaj transmisję i zamknij okno programu (Ctrl+C). Skopiuj w bezpieczne miejsce cały katalog `data/` i plik `.env`, jeśli istnieje (zawierają sekrety).
2. Jeśli masz klon Git, otwórz terminal w katalogu projektu i użyj `git pull --ff-only`. Jeśli instalowałeś z ZIP, pobierz aktualny kod, rozpakuj do nowego folderu i skopiuj do niego swój **dotychczasowy** `data/` oraz `.env`. Nie publikuj tych plików. Jeśli ustawiłeś `DATA_DIR`, pozostaw go bez zmian.
3. Uruchom `scripts\run-local.bat`. Jeśli brakuje zależności, skrypt je zainstaluje; kolejne uruchomienia nie wymagają aktualizacji przez Internet.
4. Panel: **Konfiguracja → Testuj RTSP**, potem zapisz ustawienia. Wybierz RTSP (audio z kamery), ciszę lub lokalne USB/Jack. Na Windows po podłączeniu USB kliknij **Wykryj**, wybierz dokładną nazwę interfejsu i zapisz.
5. Przy zatrzymanej transmisji kliknij **Testuj pełny tor FFmpeg (bez YouTube)**. Test używa zapisanych ustawień, otwiera rzeczywiste wejścia, koduje/muksuje do FLV i odrzuca wynik lokalnie. Nie wymaga klucza YouTube ani niczego nie publikuje. Nie uruchamiaj testu tuż przed zaplanowanym oknem.
6. Uruchom kontrolowaną transmisję testową (najlepiej niepubliczną). `STARTING` oznacza proces oczekujący na dane, `RETRYING` — ponowną próbę, `LIVE` — postęp wyjścia FFmpeg, nie niezależne potwierdzenie publicznego statusu YouTube. Zweryfikuj obraz i dźwięk w YouTube Studio, następnie wróć do AUTO.

Watchdog restartuje FFmpeg po 60 s bez postępu danych. Ręczny STOP ma priorytet nad równoczesnym harmonogramem; przycisk Restart działa tylko wtedy, gdy nadawanie jest żądane. Aby rozpocząć po STOP, użyj START. Gdy wybrano audio z kamery, musi istnieć strumień audio; aby świadomie nadawać bez mikrofonu, wybierz cichą ścieżkę. Program nie przełącza samoczynnie audio na mikrofon laptopa, jeśli Windows wykrył kilka urządzeń. Błędy są widoczne w panelu i `/api/logs`.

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

## Szybki start na laptopie (macOS / Linux / Windows) — bez Dockera

### 1. Pierwsza instalacja (instaluje Python, FFmpeg i pakiety)

- **Windows:** kliknij dwukrotnie `scripts\install-laptop.bat`
- **macOS / Linux:**
  ```bash
  chmod +x scripts/install-laptop.sh scripts/run-local.sh
  ./scripts/install-laptop.sh
  ```

### 2. Uruchomienie

- **Windows:** kliknij dwukrotnie `scripts\run-local.bat`
- **macOS / Linux:** `./scripts/run-local.sh`

Następnie otwórz w przeglądarce:
- na tym laptopie: **http://127.0.0.1:8080**
- z telefonu w tej samej sieci Wi-Fi/LAN: **http://ADRES_IP_LAPTOPA:8080** (możesz ustawić opcjonalny **PIN** w zakładce *Konfiguracja*).

### 3. Dźwięk przez wejście Jack 3.5 mm i YouTube

- Domyślne źródło dźwięku to **`jack`** (lokalne wejście USB, Jack 3.5 mm / Line-In laptopa). W zakładce **Konfiguracja → Audio** kliknij **🎙 Wykryj**, aby wybrać konkretne wejście audio oraz w razie potrzeby skorygować **Opóźnienie audio A/V (ms)** (np. `400` ms, gdy obraz RTSP jest lekko opóźniony względem jacka).
- W zakładce **Konfiguracja → YouTube RTMPS** wklej swój klucz streamu. W YouTube Studio włącz **Automatyczne uruchamianie** i **Automatyczne zatrzymywanie**.
- **Ochrona przed usypianiem laptopa (Keep-Awake):** domyślnie włączona (`KEEP_AWAKE_MODE=always`) — używa natywnie `SetThreadExecutionState` (Windows), `caffeinate -i -s` (macOS) lub `systemd-inhibit` (Linux). Podłącz zasilacz i ustaw w systemie akcję zamknięcia klapy na **„Nic nie rób”**.
- **Migracja na Raspberry Pi:** użyj przycisków **Eksport / Import kopii JSON** w zakładce *Konfiguracja*.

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

Nie wystawiaj panelu na publiczny Internet. W sieci lokalnej skonfiguruj PIN. Nie commituj `.env` ani plików z katalogu `./data/` (zawierają klucz streamu YouTube i lokalną konfigurację — są już dodane do `.gitignore`).

## Dokumentacja

- [Pełne wymagania i założenia](docs/REQUIREMENTS.md)
- [Architektura](docs/ARCHITECTURE.md)
- [Procedura wdrożenia i testów](docs/DEPLOYMENT.md)
