from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .settings import settings

LOCK = threading.RLock()
MAX_LOG_ENTRIES = 200


def _state_path() -> Path:
    return settings.resolved_data_dir / "state.json"


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_state() -> dict[str, Any]:
    return {
        "mode": "auto",  # "auto" | "manual_start" | "manual_stop"
        "manual_override_at": None,
        "manual_override_expires_at": None,
        "boot_count": 0,
        "last_boot_at": None,
        "last_restart_reason": None,
        "last_stream_start_at": None,
        "last_stream_stop_at": None,
        "last_successful_stream_at": None,
        "last_preset": None,
        "last_preset_at": None,
        "last_ptz_error": None,
        "broadcasts": [],
        "logs": [],
    }


def load() -> dict[str, Any]:
    with LOCK:
        base = _default_state()
        path = _state_path()
        if not path.exists():
            return base
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                base.update(raw)
        except (json.JSONDecodeError, OSError):
            pass
        return base


def save(data: dict[str, Any]) -> None:
    with LOCK:
        path = _state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)


def update(**kwargs: Any) -> dict[str, Any]:
    with LOCK:
        data = load()
        data.update(kwargs)
        save(data)
        return data


def record_boot(reason: str = "startup") -> dict[str, Any]:
    with LOCK:
        data = load()
        data["boot_count"] = int(data.get("boot_count", 0)) + 1
        data["last_boot_at"] = utcnow()
        data["last_restart_reason"] = reason
        save(data)
        add_log("info", "system", f"Uruchomienie kontrolera (boot #{data['boot_count']}, powód: {reason})")
        return data


def set_mode(mode: str, reason: str = "", timeout_minutes: int = 0) -> dict[str, Any]:
    if mode not in ("auto", "manual_start", "manual_stop"):
        raise ValueError(f"Nieprawidłowy tryb sterowania: {mode}")
    with LOCK:
        data = load()
        now = datetime.now(timezone.utc)
        data["mode"] = mode
        data["manual_override_at"] = None if mode == "auto" else now.isoformat()
        if mode != "auto" and timeout_minutes > 0:
            data["manual_override_expires_at"] = (now + timedelta(minutes=timeout_minutes)).isoformat()
        else:
            data["manual_override_expires_at"] = None
        save(data)
        msg = f"Zmiana trybu sterowania na: {mode}"
        if reason:
            msg += f" ({reason})"
        if mode != "auto" and timeout_minutes > 0:
            msg += f" [auto-powrót do AUTO za {timeout_minutes} min]"
        add_log("info", "control", msg)
        return data


def add_log(level: str, category: str, message: str) -> None:
    with LOCK:
        data = load()
        logs = list(data.get("logs") or [])
        logs.append({
            "ts": utcnow(),
            "level": level,
            "category": category,
            "message": message,
        })
        if len(logs) > MAX_LOG_ENTRIES:
            logs = logs[-MAX_LOG_ENTRIES:]
        data["logs"] = logs
        save(data)


def clear_logs() -> None:
    with LOCK:
        data = load()
        data["logs"] = []
        save(data)
