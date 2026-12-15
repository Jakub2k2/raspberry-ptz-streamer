from __future__ import annotations

import json
import re
import threading
import uuid
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .settings import settings

LOCK = threading.RLock()

VALID_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

DEFAULT_PRESETS = [
    {"id": 1, "name": "Plan główny"},
    {"id": 2, "name": "Zbliżenie 1"},
    {"id": 3, "name": "Zbliżenie 2"},
    {"id": 4, "name": "Szeroki kadr"},
    {"id": 0, "name": "Spoczynkowy (Idle)"},
]


def _config_path() -> Path:
    return settings.resolved_data_dir / "config.json"


def _schedule_path() -> Path:
    return settings.resolved_data_dir / "schedule.json"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _default_config() -> dict[str, Any]:
    return {
        "tz": settings.tz,
        "camera_host": settings.camera_host,
        "camera_rtsp_url": settings.camera_rtsp_url,
        "camera_visca_port": settings.camera_visca_port,
        "camera_visca_transport": settings.camera_visca_transport.lower(),
        "camera_visca_framing": settings.camera_visca_framing.lower(),
        "youtube_rtmps_url": settings.youtube_rtmps_url,
        "youtube_stream_key": settings.youtube_stream_key,
        "startup_preset": settings.startup_preset,
        "idle_preset": settings.idle_preset,
        "return_to_idle_preset": settings.return_to_idle_preset,
        "stream_restart_seconds": settings.stream_restart_seconds,
        "video_mode": settings.video_mode,
        "audio_source": settings.audio_source.lower(),
        "audio_device": settings.audio_device,
        "audio_delay_ms": settings.audio_delay_ms,
        "audio_bitrate": settings.audio_bitrate,
        "rtsp_transport": settings.rtsp_transport,
        "manual_override_timeout_minutes": settings.manual_override_timeout_minutes,
        "panel_pin": settings.panel_pin,
        "dry_run": settings.dry_run,
        "keep_awake_mode": settings.keep_awake_mode.lower(),
        "presets": list(DEFAULT_PRESETS),
    }


def _mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 6:
        return "•" * len(value)
    return f"{value[:3]}{'•' * 6}{value[-3:]}"


def get_config() -> dict[str, Any]:
    with LOCK:
        base = _default_config()
        path = _config_path()
        if path.exists():
            try:
                stored = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(stored, dict):
                    base.update(stored)
            except (json.JSONDecodeError, OSError):
                pass
        return base


def get_public_config() -> dict[str, Any]:
    cfg = get_config()
    raw_key = str(cfg.get("youtube_stream_key") or "")
    is_placeholder = raw_key.strip() in ("", "REPLACE_ME")
    raw_pin = str(cfg.get("panel_pin") or "").strip()
    public = dict(cfg)
    public.pop("youtube_stream_key", None)
    public.pop("panel_pin", None)
    public["youtube_stream_key_set"] = not is_placeholder
    public["youtube_stream_key_masked"] = "" if is_placeholder else _mask_secret(raw_key)
    public["panel_pin_set"] = bool(raw_pin)
    return public


def validate_config_patch(patch: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    merged = dict(current)

    if "tz" in patch:
        tz = str(patch["tz"]).strip()
        try:
            ZoneInfo(tz)
        except Exception as exc:
            raise ValueError(f"Nieprawidłowa strefa czasowa: {tz}") from exc
        merged["tz"] = tz

    if "camera_host" in patch:
        merged["camera_host"] = str(patch["camera_host"]).strip()

    if "camera_rtsp_url" in patch:
        merged["camera_rtsp_url"] = str(patch["camera_rtsp_url"]).strip()

    if "camera_visca_port" in patch:
        port = int(patch["camera_visca_port"])
        if not 1 <= port <= 65535:
            raise ValueError("camera_visca_port musi być w zakresie 1..65535")
        merged["camera_visca_port"] = port

    if "camera_visca_transport" in patch:
        tr = str(patch["camera_visca_transport"]).strip().lower()
        if tr not in ("udp", "tcp"):
            raise ValueError("camera_visca_transport musi być 'udp' lub 'tcp'")
        merged["camera_visca_transport"] = tr

    if "camera_visca_framing" in patch:
        fr = str(patch["camera_visca_framing"]).strip().lower()
        if fr not in ("raw", "sony_ip"):
            raise ValueError("camera_visca_framing musi być 'raw' lub 'sony_ip'")
        merged["camera_visca_framing"] = fr

    if "youtube_rtmps_url" in patch:
        url = str(patch["youtube_rtmps_url"]).strip().rstrip("/")
        if url and not (url.startswith("rtmp://") or url.startswith("rtmps://")):
            raise ValueError("youtube_rtmps_url musi zaczynać się od rtmp:// lub rtmps://")
        merged["youtube_rtmps_url"] = url

    if patch.get("clear_stream_key"):
        merged["youtube_stream_key"] = ""
    elif "youtube_stream_key" in patch:
        new_key = str(patch["youtube_stream_key"]).strip()
        if new_key:
            merged["youtube_stream_key"] = new_key

    for field in ("startup_preset", "idle_preset"):
        if field in patch:
            val = int(patch[field])
            if not 0 <= val <= 255:
                raise ValueError(f"{field} musi być w zakresie 0..255")
            merged[field] = val

    if "return_to_idle_preset" in patch:
        merged["return_to_idle_preset"] = bool(patch["return_to_idle_preset"])

    if "stream_restart_seconds" in patch:
        sec = int(patch["stream_restart_seconds"])
        if not 2 <= sec <= 300:
            raise ValueError("stream_restart_seconds musi być w zakresie 2..300")
        merged["stream_restart_seconds"] = sec

    if "video_mode" in patch:
        vm = str(patch["video_mode"]).strip().lower()
        if vm not in ("copy", "libx264"):
            raise ValueError("video_mode musi być 'copy' lub 'libx264'")
        merged["video_mode"] = vm

    if "audio_source" in patch:
        asrc = str(patch["audio_source"]).strip().lower()
        if asrc not in ("jack", "rtsp", "silent"):
            raise ValueError("audio_source musi być 'jack', 'rtsp' lub 'silent'")
        merged["audio_source"] = asrc

    if "audio_device" in patch:
        merged["audio_device"] = str(patch["audio_device"]).strip()

    if "audio_delay_ms" in patch:
        delay = int(patch["audio_delay_ms"])
        if not -5000 <= delay <= 5000:
            raise ValueError("audio_delay_ms musi być w zakresie -5000..5000 ms")
        merged["audio_delay_ms"] = delay

    if "audio_bitrate" in patch:
        ab = str(patch["audio_bitrate"]).strip()
        if ab not in ("64k", "96k", "128k", "160k", "192k", "256k"):
            raise ValueError("audio_bitrate musi być jedną z wartości: 64k, 96k, 128k, 160k, 192k, 256k")
        merged["audio_bitrate"] = ab

    if "manual_override_timeout_minutes" in patch:
        tmin = int(patch["manual_override_timeout_minutes"])
        if not 0 <= tmin <= 1440:
            raise ValueError("manual_override_timeout_minutes musi być w zakresie 0..1440")
        merged["manual_override_timeout_minutes"] = tmin

    if patch.get("clear_panel_pin"):
        merged["panel_pin"] = ""
    elif "panel_pin" in patch:
        new_pin = str(patch["panel_pin"]).strip()
        if new_pin:
            if len(new_pin) < 4:
                raise ValueError("PIN panelu musi mieć co najmniej 4 znaki")
            merged["panel_pin"] = new_pin

    if "rtsp_transport" in patch:
        rt = str(patch["rtsp_transport"]).strip().lower()
        if rt not in ("tcp", "udp"):
            raise ValueError("rtsp_transport musi być 'tcp' lub 'udp'")
        merged["rtsp_transport"] = rt

    if "dry_run" in patch:
        merged["dry_run"] = bool(patch["dry_run"])

    if "keep_awake_mode" in patch:
        kam = str(patch["keep_awake_mode"]).strip().lower()
        if kam not in ("always", "streaming", "off"):
            raise ValueError("keep_awake_mode musi być 'always', 'streaming' lub 'off'")
        merged["keep_awake_mode"] = kam

    if "presets" in patch:
        presets_in = patch["presets"]
        if not isinstance(presets_in, list):
            raise ValueError("presets musi być listą")
        cleaned: list[dict[str, Any]] = []
        seen: set[int] = set()
        for item in presets_in:
            if not isinstance(item, dict):
                raise ValueError("Każdy preset musi być obiektem")
            pid = int(item["id"])
            if not 0 <= pid <= 255:
                raise ValueError("Numer presetu musi być w zakresie 0..255")
            if pid in seen:
                continue
            seen.add(pid)
            name = str(item.get("name", f"Preset {pid}")).strip() or f"Preset {pid}"
            cleaned.append({"id": pid, "name": name})
        merged["presets"] = cleaned

    return merged


def update_config(patch: dict[str, Any]) -> dict[str, Any]:
    with LOCK:
        current = get_config()
        updated = validate_config_patch(patch, current)
        _atomic_write_json(_config_path(), updated)
        return get_public_config()


def parse_hhmm(value: str) -> int:
    m = TIME_RE.match(value.strip())
    if not m:
        raise ValueError(f"Nieprawidłowy format godziny (oczekiwano HH:MM): {value}")
    return int(m.group(1)) * 60 + int(m.group(2))


def _normalize_event(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Zdarzenie harmonogramu musi być obiektem")
    name = str(raw.get("name", "")).strip()
    if not name:
        raise ValueError("Nazwa zdarzenia nie może być pusta")

    weekday = str(raw.get("weekday", "")).strip().lower()
    if weekday not in VALID_DAYS:
        raise ValueError(f"Nieprawidłowy dzień tygodnia: {weekday}")

    start = str(raw.get("start", "")).strip()
    end = str(raw.get("end", "")).strip()
    start_m = parse_hhmm(start)
    end_m = parse_hhmm(end)
    if end_m <= start_m:
        raise ValueError(f"Godzina końca ({end}) musi być późniejsza niż startu ({start}) w '{name}'")

    preset = int(raw.get("preset", settings.startup_preset))
    if not 0 <= preset <= 255:
        raise ValueError(f"Preset startowy poza zakresem 0..255 w '{name}'")

    enabled = bool(raw.get("enabled", True))
    event_id = str(raw.get("id") or uuid.uuid4().hex[:8]).strip()

    raw_cues = raw.get("cues") or []
    if not isinstance(raw_cues, list):
        raise ValueError(f"cues musi być listą w '{name}'")

    cues: list[dict[str, Any]] = []
    duration = end_m - start_m
    for idx, c in enumerate(raw_cues):
        if not isinstance(c, dict):
            raise ValueError(f"Nieprawidłowy cue #{idx + 1} w '{name}'")
        ctype = str(c.get("type", "relative")).strip().lower()
        cpreset = int(c.get("preset", preset))
        if not 0 <= cpreset <= 255:
            raise ValueError(f"Preset w cue #{idx + 1} poza zakresem 0..255")
        label = str(c.get("label", "")).strip()
        if ctype == "relative":
            offset = int(c.get("offset_minutes", 0))
            if offset < 0 or offset >= duration:
                raise ValueError(
                    f"Przesunięcie cue '{label or idx + 1}' ({offset} min) musi mieścić się w czasie trwania zdarzenia (0..{duration - 1} min)"
                )
            cues.append({
                "type": "relative",
                "offset_minutes": offset,
                "preset": cpreset,
                "label": label,
            })
        elif ctype == "absolute":
            ctime = str(c.get("time", "")).strip()
            cm = parse_hhmm(ctime)
            if not (start_m <= cm < end_m):
                raise ValueError(
                    f"Godzina cue ({ctime}) musi mieścić się w oknie {start}..{end} w '{name}'"
                )
            cues.append({
                "type": "absolute",
                "time": ctime,
                "preset": cpreset,
                "label": label,
            })
        else:
            raise ValueError(f"Nieznany typ cue: {ctype} (dozwolone: relative, absolute)")

    return {
        "id": event_id,
        "name": name,
        "weekday": weekday,
        "start": start,
        "end": end,
        "preset": preset,
        "enabled": enabled,
        "cues": cues,
    }


def get_schedule() -> dict[str, Any]:
    with LOCK:
        path = _schedule_path()
        if not path.exists():
            seed_path = settings.default_schedule_path
            if seed_path.exists():
                raw = json.loads(seed_path.read_text(encoding="utf-8"))
            else:
                raw = {"events": []}
            events = [_normalize_event(e) for e in raw.get("events", [])]
            data = {"events": events}
            _atomic_write_json(path, data)
            return data

        raw = json.loads(path.read_text(encoding="utf-8"))
        events = [_normalize_event(e) for e in raw.get("events", [])]
        return {"events": events}


def save_schedule(payload: dict[str, Any]) -> dict[str, Any]:
    with LOCK:
        if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
            raise ValueError("Harmonogram musi zawierać listę 'events'")
        events = [_normalize_event(e) for e in payload["events"]]
        data = {"events": events}
        _atomic_write_json(_schedule_path(), data)
        return data


def export_backup() -> dict[str, Any]:
    """Export configuration (without secrets) and schedule for easy laptop -> Pi migration."""
    with LOCK:
        cfg = get_public_config()
        cfg.pop("youtube_stream_key_set", None)
        cfg.pop("youtube_stream_key_masked", None)
        cfg.pop("panel_pin_set", None)
        sched = get_schedule()
        return {
            "schema_version": 1,
            "config": cfg,
            "schedule": sched,
        }


def import_backup(payload: dict[str, Any]) -> dict[str, Any]:
    with LOCK:
        if not isinstance(payload, dict):
            raise ValueError("Plik kopii musi być obiektem JSON")
        result: dict[str, Any] = {}
        if isinstance(payload.get("config"), dict):
            result["config"] = update_config(payload["config"])
        if isinstance(payload.get("schedule"), dict):
            result["schedule"] = save_schedule(payload["schedule"])
        if not result:
            raise ValueError("Plik kopii nie zawiera sekcji 'config' ani 'schedule'")
        return result
