from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from . import config_store, power, ptz, state, stream

DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
DAYS_PL = {
    "mon": "Poniedziałek",
    "tue": "Wtorek",
    "wed": "Środa",
    "thu": "Czwartek",
    "fri": "Piątek",
    "sat": "Sobota",
    "sun": "Niedziela",
}

_lock = threading.RLock()
_last_event_key: tuple[str, str | None] | None = None
_last_cue_key: tuple[str, str, int, int] | None = None
_last_tick_at: str | None = None


def _minutes(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def _resolve_active_cue(event: dict[str, Any], now_minute: int) -> tuple[int, dict[str, Any] | None]:
    """Return (target_preset, active_cue_or_None) for the given minute inside an active event."""
    start_m = _minutes(event["start"])
    candidates: list[tuple[int, int, dict[str, Any]]] = []
    for idx, cue in enumerate(event.get("cues") or []):
        if cue.get("type") == "relative":
            trigger_m = start_m + int(cue.get("offset_minutes", 0))
        else:
            trigger_m = _minutes(cue["time"])
        if trigger_m <= now_minute:
            candidates.append((trigger_m, idx, cue))

    if not candidates:
        return int(event.get("preset", 1)), None

    # Pick the latest triggered cue (ties broken by order in list)
    candidates.sort(key=lambda item: (item[0], item[1]))
    trigger_m, _, cue = candidates[-1]
    return int(cue["preset"]), {**cue, "resolved_minute": trigger_m}


def find_active_event(events: list[dict[str, Any]], now: datetime) -> dict[str, Any] | None:
    minute = now.hour * 60 + now.minute
    for e in events:
        if (
            e.get("enabled")
            and DAYS.get(e["weekday"]) == now.weekday()
            and _minutes(e["start"]) <= minute < _minutes(e["end"])
        ):
            return e
    return None


def find_next_event(events: list[dict[str, Any]], now: datetime) -> dict[str, Any] | None:
    enabled = [e for e in events if e.get("enabled")]
    if not enabled:
        return None

    best: tuple[datetime, dict[str, Any]] | None = None
    for day_offset in range(0, 8):
        target_date = (now + timedelta(days=day_offset)).date()
        wd = target_date.weekday()
        for e in enabled:
            if DAYS.get(e["weekday"]) != wd:
                continue
            start_m = _minutes(e["start"])
            start_dt = datetime(
                target_date.year,
                target_date.month,
                target_date.day,
                start_m // 60,
                start_m % 60,
                tzinfo=now.tzinfo,
            )
            if start_dt <= now:
                continue
            if best is None or start_dt < best[0]:
                best = (start_dt, e)

    if best is None:
        return None

    start_dt, ev = best
    delta_min = max(1, int((start_dt - now).total_seconds() // 60))
    return {
        "id": ev["id"],
        "name": ev["name"],
        "weekday": ev["weekday"],
        "weekday_pl": DAYS_PL.get(ev["weekday"], ev["weekday"]),
        "start": ev["start"],
        "end": ev["end"],
        "preset": ev["preset"],
        "starts_at": start_dt.isoformat(),
        "in_minutes": delta_min,
    }


def _safe_recall_preset(preset: int, context: str) -> None:
    """Fail-safe PTZ recall: PTZ errors are logged and NEVER block streaming."""
    try:
        ptz.recall_preset(preset)
    except Exception as exc:
        state.add_log("warning", "scheduler", f"PTZ preset {preset} ({context}) nie powiódł się: {exc}")


def tick(now_override: datetime | None = None) -> dict[str, Any]:
    global _last_event_key, _last_cue_key, _last_tick_at
    with _lock:
        cfg = config_store.get_config()
        sched = config_store.get_schedule()
        st = state.load()
        mode = st.get("mode", "auto")

        tz = ZoneInfo(str(cfg.get("tz") or "Europe/Warsaw"))
        now = now_override.astimezone(tz) if now_override else datetime.now(tz)
        now_utc = now.astimezone(timezone.utc)
        now_minute = now.hour * 60 + now.minute
        _last_tick_at = state.utcnow()

        # Auto-expire manual override so a forgotten manual STOP/START never ruins future broadcasts
        expires_raw = st.get("manual_override_expires_at")
        if mode in ("manual_start", "manual_stop") and expires_raw:
            try:
                expires_dt = datetime.fromisoformat(str(expires_raw))
                if expires_dt.tzinfo is None:
                    expires_dt = expires_dt.replace(tzinfo=timezone.utc)
                if now_utc >= expires_dt:
                    state.set_mode("auto", "automatyczny powrót po upływie limitu czasu ręcznego sterowania")
                    mode = "auto"
            except ValueError:
                pass

        events = sched.get("events") or []
        active = find_active_event(events, now)
        event_key = (now.date().isoformat(), active["id"] if active else None)

        if mode == "manual_start":
            stream.start_stream(reason="tryb ręczny START")
        elif mode == "manual_stop":
            stream.stop_stream(reason="tryb ręczny STOP")
        else:
            # AUTO mode — full reconciliation
            if active:
                target_preset, active_cue = _resolve_active_cue(active, now_minute)
                cue_trigger = active_cue["resolved_minute"] if active_cue else _minutes(active["start"])
                cue_key = (now.date().isoformat(), active["id"], cue_trigger, target_preset)

                if _last_event_key != event_key:
                    state.add_log(
                        "info",
                        "scheduler",
                        f"Aktywne okno harmonogramu: {active['name']} ({active['start']}–{active['end']})",
                    )
                    _safe_recall_preset(target_preset, f"start okna '{active['name']}'")
                    _last_cue_key = cue_key
                elif _last_cue_key != cue_key:
                    label = active_cue.get("label") if active_cue else ""
                    _safe_recall_preset(target_preset, f"cue '{label or active['name']}'")
                    _last_cue_key = cue_key

                # Streaming ALWAYS starts regardless of PTZ outcome
                stream.start_stream(reason=f"harmonogram: {active['name']}")
            else:
                was_active = _last_event_key is not None and _last_event_key[1] is not None
                stream.stop_stream(reason="poza oknem harmonogramu")
                _last_cue_key = None
                if was_active and cfg.get("return_to_idle_preset", True):
                    idle_p = int(cfg.get("idle_preset", 0))
                    _safe_recall_preset(idle_p, "koniec transmisji -> preset spoczynkowy")

            _last_event_key = event_key

        power.manager.reconcile(
            str(cfg.get("keep_awake_mode", "always")),
            stream.status()["desired"],
        )

        return {
            "mode": mode,
            "active_event": active,
            "next_event": find_next_event(events, now),
            "now_local": now.isoformat(),
            "last_tick_at": _last_tick_at,
        }


def get_schedule_status(now_override: datetime | None = None) -> dict[str, Any]:
    cfg = config_store.get_config()
    sched = config_store.get_schedule()
    tz = ZoneInfo(str(cfg.get("tz") or "Europe/Warsaw"))
    now = now_override.astimezone(tz) if now_override else datetime.now(tz)
    events = sched.get("events") or []
    active = find_active_event(events, now)
    active_cue = None
    if active:
        _, active_cue = _resolve_active_cue(active, now.hour * 60 + now.minute)
    return {
        "tz": str(cfg.get("tz") or "Europe/Warsaw"),
        "now_local": now.strftime("%Y-%m-%d %H:%M:%S"),
        "active_event": active,
        "active_cue": active_cue,
        "next_event": find_next_event(events, now),
        "last_tick_at": _last_tick_at,
    }


def reset_runtime_markers() -> None:
    """Helper for tests to reset in-memory transition tracking."""
    global _last_event_key, _last_cue_key, _last_tick_at
    with _lock:
        _last_event_key = None
        _last_cue_key = None
        _last_tick_at = None


def select_manual_mode(mode: str, reason: str) -> dict[str, Any]:
    """Serialize manual START/STOP with schedule reconciliation so STOP wins stale ticks."""
    with _lock:
        cfg = config_store.get_config()
        timeout_min = int(cfg.get("manual_override_timeout_minutes") or 0)
        state.set_mode(mode, reason, timeout_minutes=timeout_min)
        desired = mode == "manual_start"
        result = stream.start_stream(reason="ręczny START") if desired else stream.stop_stream(reason="ręczny STOP")
        power.manager.reconcile(str(cfg.get("keep_awake_mode", "always")), desired)
        return result


def return_to_auto() -> dict[str, Any]:
    with _lock:
        state.set_mode("auto", "powrót do harmonogramu")
        return tick()


def restart_active_stream() -> dict[str, Any] | None:
    with _lock:
        if not stream.status()["desired"]:
            return None
        return stream.restart_stream(reason="ręczny restart z panelu")
