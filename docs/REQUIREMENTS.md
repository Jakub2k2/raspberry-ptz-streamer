# Założenia systemu — Raspberry PTZ Streamer

Ten dokument jest źródłem wymagań i kryteriów akceptacji projektu. Aktualizujemy go wraz ze zmianą założeń.

## 1. Cel

Zbudować możliwie niezawodne, autonomiczne urządzenie oparte na Raspberry Pi, które bez obecności operatora:
- odbiera obraz i audio z kamery FEELWORLD POE20X,
- przekazuje transmisję do YouTube,
- uruchamia i zatrzymuje transmisje według harmonogramu,
- ustawia kamerę i zmienia zapisane presety PTZ,
- po restarcie lub zaniku zasilania samodzielnie wraca do prawidłowego stanu,
- udostępnia lokalny panel sterowania i diagnostyki.

Pierwsza wersja produkcyjna działa BEZ AI. AI będzie później opcjonalnym modułem i jego awaria nie może zatrzymać transmisji.

## 2. Sprzęt i sieć

- komputer sterujący: Raspberry Pi; preferowany Pi 5 dla rozwoju projektu,
- produkcyjny nośnik: preferowany SSD/NVMe zamiast zwykłej microSD,
- aktywne chłodzenie,
- kamera: FEELWORLD POE20X PTZ,
- podstawowe połączenie: przewodowy Ethernet,
- kamera i Raspberry Pi w tej samej sieci LAN,
- kamera może być zasilana przez odpowiedni tor PoE,
- dla wysokiej niezawodności UPS powinien obejmować Raspberry Pi, kamerę/PoE, switch oraz router, a nie tylko Pi.

Dokładny model Raspberry Pi, adresy IP, RTSP i parametry konkretnego firmware kamery są parametrami wdrożeniowymi, nie są hardkodowane.

## 3. Obraz i audio

Preferowany tor:
POE20X main stream -> RTSP -> Raspberry Pi/FFmpeg -> YouTube RTMPS.

Założenie wydajnościowe: jeśli strumień kamery jest zgodny z wymaganiami YouTube, wideo ma być przekazywane bez ponownego kodowania (stream copy/remux), aby ograniczyć obciążenie Pi.

Audio ma być pobierane razem ze strumieniem kamery. Planowane źródło audio jest podawane do wejścia audio kamery. Przed produkcją trzeba potwierdzić poziom sygnału, obecność audio w RTSP oraz długoterminową synchronizację A/V.

Przed wdrożeniem produkcyjnym obowiązkowy jest fizyczny test POE20X -> Pi -> niepubliczny YouTube Live.

## 4. Harmonogram

Znane godziny startu:
- środa: 18:00,
- niedziela: 12:00,
- strefa czasowa: Europe/Warsaw.

Godziny zakończenia NIE zostały jeszcze ustalone. Obecne wartości 19:00 i 13:00 są wyłącznie tymczasowe i nie mogą być traktowane jako wymaganie produkcyjne.

System ma obsługiwać:
- zdarzenia absolutne, np. 18:10 -> preset 2,
- zdarzenia względne, np. START + 10 min -> preset 2.

Zmiana godziny rozpoczęcia powinna automatycznie przesuwać zdarzenia względne.

## 5. PTZ i presety

Sterowanie kamerą przez VISCA over IP, po potwierdzeniu protokołu/portu/transportu na konkretnej POE20X.

Funkcje docelowe v1:
- recall zapisanych presetów,
- preset początkowy przed transmisją,
- zmiany presetów podczas transmisji według harmonogramu,
- preset spoczynkowy po zakończeniu,
- ręczne wywoływanie presetów z panelu,
- ręczne PTZ/zoom w panelu po walidacji komend.

Kadry i numery rzeczywistych presetów ustalamy po fizycznym montażu kamery.

## 6. Priorytety sterowania

W wersji bez AI:
1. ręczna interwencja operatora,
2. harmonogram/automatyzacja,
3. stan domyślny/spoczynkowy.

W przyszłości po dodaniu AI wymagany będzie jawny arbiter stanów; AI nie może walczyć z harmonogramem ani operatorem.

## 7. YouTube

System ma:
- wysyłać obraz/audio do YouTube,
- rozróżniać wysyłanie sygnału od cyklu życia wydarzenia YouTube,
- docelowo obsługiwać YouTube API/OAuth,
- rejestrować ID transmisji/filmu utworzonych lub obsługiwanych przez system.

Sekrety (stream key, OAuth client secret, tokeny) pozostają lokalnie na Raspberry Pi i nigdy nie trafiają do Git.

### Retencja

Archiwum transmisji ma zostać automatycznie usunięte po 24 godzinach.

Zasada bezpieczeństwa: automat może usuwać WYŁĄCZNIE filmy/transmisje, których ID zostały bezpiecznie zarejestrowane jako należące do tego systemu. Nie wolno wykonywać masowego kasowania ani usuwać zwykłych filmów kanału.

Kasowanie pozostaje fail-closed, dopóki OAuth i tracking ID nie przejdą testu end-to-end.

## 8. Odporność na awarie

System ma samodzielnie obsługiwać:
- restart Raspberry Pi,
- zanik i powrót zasilania,
- restart kontenera/procesu,
- awarię FFmpeg,
- chwilowy brak internetu,
- zerwanie połączenia z YouTube,
- niedostępność RTSP,
- restart/niedostępność kamery,
- brak audio — diagnostyka/alert stanu,
- power loss w trakcie transmisji.

Kluczowe zachowanie: po uruchomieniu system nie może jedynie czekać na następny trigger. Musi wykonać RECONCILIATION bieżącego czasu ze stanem harmonogramu. Jeśli Pi uruchomi się np. w środę 18:27 i transmisja powinna trwać, system ma próbować wznowić LIVE.

## 9. Watchdog

Warstwy odporności:
- restart policy kontenera/systemd,
- supervisor procesu FFmpeg,
- healthcheck aplikacji,
- kontrola dostępności kamery,
- retry z kontrolowanym opóźnieniem,
- docelowo sprzętowy watchdog Raspberry Pi,
- logowanie przyczyny restartu i błędów.

Awaria PTZ, panelu lub przyszłego AI nie może zatrzymać podstawowego streamingu.

## 10. Scheduler

Jeden centralny scheduler aplikacyjny, a nie zbiór niezależnych timerów systemowych.

Harmonogram i konfiguracja użytkownika mają być trwałe i niezależne od aktualizacji kodu.

Scheduler po każdym starcie wykonuje reconciliation, a następnie cyklicznie kontroluje wymagany stan.

## 11. Lokalny panel

Docelowa nazwa w LAN: http://stream.local (po konfiguracji mDNS).

Panel ma działać z telefonu/PC oraz opcjonalnie na monitorze/touchscreenie podłączonym do Raspberry Pi w trybie kiosk.

Zakres panelu:
- stan LIVE/STOP,
- ręczny START/STOP,
- status kamery/RTSP,
- status audio,
- status internetu/YouTube,
- harmonogram i jego edycja,
- PTZ/zoom,
- presety,
- logi i ostatnie błędy,
- ostatni restart i jego przyczyna,
- ostatnia udana transmisja,
- status watchdog/recovery.

Awaria przeglądarki/ekranu nie może wpływać na backend.

## 12. Start po zaniku zasilania

Docelowy przebieg:
1. powrót zasilania,
2. boot Raspberry Pi,
3. automatyczny start usług,
4. oczekiwanie na LAN/kamerę/internet,
5. healthcheck RTSP/audio,
6. odczyt harmonogramu,
7. reconciliation,
8. jeśli powinien trwać LIVE -> preset + start/reconnect transmisji,
9. jeśli nie -> standby.

Nie jest wymagana ręczna interwencja operatora.

## 13. Repozytorium i deployment

Repo: Jakub2k2/raspberry-ptz-streamer (private).

Założenia:
- main = wersja stabilna,
- zmiany rozwijane/testowane przed produkcją,
- konfiguracja i sekrety poza Git,
- .env.example bez prawdziwych sekretów,
- trwałe dane w data/,
- Docker dla aplikacji,
- automatyczny start usług po boot,
- deploy z healthcheckiem i rollbackiem,
- nie wykonywać ryzykownego automatycznego pull tuż przed transmisją.

## 14. AI — poza zakresem v1

AI nie jest obecnie wdrażane jako element sterujący.

Przyszły kierunek:
- main stream do YouTube,
- low-resolution substream do detekcji,
- detection -> tracking -> zone/state -> confidence/time -> hysteresis -> decision engine -> preset,
- tryby: HARMONOGRAM / AI AUTO / RĘCZNY,
- operator ma najwyższy priorytet,
- minimalny dwell time/histereza, aby kamera nie przeskakiwała między presetami,
- awaria AI nigdy nie może przerwać transmisji.

## 15. Kryteria akceptacji v1

System nie jest uznany za produkcyjny, dopóki nie przejdzie co najmniej:
- testu RTSP z realnej POE20X,
- testu audio i synchronizacji A/V,
- niepublicznej transmisji YouTube,
- testu presetów VISCA,
- testu harmonogramu,
- restartu aplikacji podczas LIVE,
- restartu Raspberry Pi podczas LIVE,
- zaniku/powrotu internetu,
- zaniku/powrotu kamery,
- testu powrotu po odłączeniu zasilania,
- dłuższego testu stabilności,
- testu bezpiecznej retencji YouTube przed włączeniem kasowania.

## 16. Otwarte parametry przed produkcją

Do ustalenia na rzeczywistym sprzęcie:
- model/RAM Raspberry Pi,
- typ nośnika,
- IP kamery,
- dokładny RTSP URL,
- kodeki/GOP/parametry strumienia,
- źródło i poziom audio,
- potwierdzony port/transport VISCA,
- rzeczywiste numery i kadry presetów,
- godzina końca środowej transmisji,
- godzina końca niedzielnej transmisji,
- sposób tworzenia/kończenia wydarzeń YouTube,
- OAuth YouTube,
- konfiguracja UPS i ewentualnego sprzętowego watchdog.

## 17. Zasada nadrzędna

Najpierw niezawodny streaming i automatyzacja, następnie funkcje dodatkowe. System ma degradować się bezpiecznie: utrata PTZ, panelu, API pomocniczego lub przyszłego AI nie powinna zatrzymywać podstawowego przekazywania obrazu i audio, o ile kamera, sieć i YouTube pozostają dostępne.
