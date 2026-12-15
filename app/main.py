from __future__ import annotations

import platform
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config_store, power, ptz, scheduler as sched_mod, state, stream, youtube
from .settings import settings

STATIC_DIR = Path(__file__).resolve().parent / "static"
bg_scheduler = BackgroundScheduler()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    state.record_boot("startup")
    # Ensure initial schedule & config files are initialized in data/
    config_store.get_schedule()
    bg_scheduler.add_job(
        sched_mod.tick,
        "interval",
        seconds=15,
        id="reconcile_schedule",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    if not bg_scheduler.running:
        bg_scheduler.start()
    sched_mod.tick()
    try:
        yield
    finally:
        if bg_scheduler.running:
            bg_scheduler.shutdown(wait=False)
        stream.stop_stream(reason="zamknięcie aplikacji")
        power.manager.disable()


app = FastAPI(title="Raspberry PTZ Streamer", version="1.0.0", lifespan=lifespan)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class PtzMoveRequest(BaseModel):
    direction: str
    pan_speed: int = 8
    tilt_speed: int = 8


class PtzZoomRequest(BaseModel):
    action: str
    speed: int = 4


class ProbeRequest(BaseModel):
    rtsp_url: str | None = None


def _check_tcp(host: str, port: int, timeout: float = 1.0) -> bool:
    if not host:
        return False
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _camera_rtsp_endpoint(cfg: dict[str, Any]) -> tuple[str, int]:
    rtsp_url = str(cfg.get("camera_rtsp_url") or "").strip()
    if rtsp_url:
        try:
            parsed = urlparse(rtsp_url)
            if parsed.hostname:
                return parsed.hostname, parsed.port or 554
        except ValueError:
            pass
    return str(cfg.get("camera_host") or "").strip(), 554


def _youtube_endpoint(cfg: dict[str, Any]) -> tuple[str, int]:
    url = str(cfg.get("youtube_rtmps_url") or "rtmps://a.rtmps.youtube.com/live2").strip()
    try:
        parsed = urlparse(url)
        if parsed.hostname:
            default_port = 443 if parsed.scheme == "rtmps" else 1935
            return parsed.hostname, parsed.port or default_port
    except ValueError:
        pass
    return "a.rtmps.youtube.com", 443


@app.get("/", response_class=FileResponse)
def home():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(500, "Brak pliku interfejsu app/static/index.html")
    return FileResponse(str(index_file))


@app.get("/health")
def health():
    cfg = config_store.get_config()
    cam_host, cam_port = _camera_rtsp_endpoint(cfg)
    yt_host, yt_port = _youtube_endpoint(cfg)
    cam_ok = True if cfg.get("dry_run") else _check_tcp(cam_host, cam_port, timeout=0.8)
    yt_ok = _check_tcp(yt_host, yt_port, timeout=1.0)
    return {
        "ok": True,
        "dry_run": bool(cfg.get("dry_run", False)),
        "camera_rtsp_port": cam_ok,
        "camera_endpoint": f"{cam_host}:{cam_port}" if cam_host else None,
        "youtube_reachable": yt_ok,
        "stream": stream.status(),
    }


@app.get("/api/status")
def api_status():
    cfg = config_store.get_public_config()
    st = state.load()
    h = health()
    return {
        "health": h,
        "stream": h["stream"],
        "schedule": sched_mod.get_schedule_status(),
        "control": {
            "mode": st.get("mode", "auto"),
            "manual_override_at": st.get("manual_override_at"),
        },
        "ptz": {
            "last_preset": st.get("last_preset"),
            "last_preset_at": st.get("last_preset_at"),
            "last_ptz_error": st.get("last_ptz_error"),
            "presets": cfg.get("presets") or [],
        },
        "watchdog": {
            "boot_count": st.get("boot_count", 0),
            "last_boot_at": st.get("last_boot_at"),
            "last_restart_reason": st.get("last_restart_reason"),
            "last_stream_start_at": st.get("last_stream_start_at"),
            "last_stream_stop_at": st.get("last_stream_stop_at"),
            "last_successful_stream_at": st.get("last_successful_stream_at"),
        },
        "youtube": youtube.retention_status(),
        "power": {
            "mode": cfg.get("keep_awake_mode", "always"),
            **power.manager.status(),
        },
        "config_summary": {
            "dry_run": cfg.get("dry_run", False),
            "tz": cfg.get("tz"),
            "youtube_stream_key_set": cfg.get("youtube_stream_key_set", False),
            "camera_rtsp_configured": bool(
                cfg.get("camera_rtsp_url") and "REPLACE_WITH_CAMERA_PATH" not in str(cfg.get("camera_rtsp_url"))
            ),
        },
        "system": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "data_dir": str(settings.resolved_data_dir),
        },
    }


@app.post("/api/stream/start")
def api_stream_start():
    state.set_mode("manual_start", "przycisk START w panelu")
    st = stream.start_stream(reason="ręczny START")
    cfg = config_store.get_config()
    power.manager.reconcile(str(cfg.get("keep_awake_mode", "always")), True)
    return {"mode": "manual_start", "stream": st}


@app.post("/api/stream/stop")
def api_stream_stop():
    state.set_mode("manual_stop", "przycisk STOP w panelu")
    st = stream.stop_stream(reason="ręczny STOP")
    cfg = config_store.get_config()
    power.manager.reconcile(str(cfg.get("keep_awake_mode", "always")), False)
    return {"mode": "manual_stop", "stream": st}


@app.post("/api/mode/auto")
def api_mode_auto():
    state.set_mode("auto", "powrót do harmonogramu")
    reconcile = sched_mod.tick()
    return {"mode": "auto", "reconcile": reconcile, "stream": stream.status()}


@app.get("/api/config")
def api_get_config():
    return config_store.get_public_config()


@app.put("/api/config")
def api_put_config(payload: dict[str, Any]):
    try:
        updated = config_store.update_config(payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    state.add_log("info", "config", "Zapisano nową konfigurację z panelu WWW")
    sched_mod.tick()
    return updated


@app.get("/api/schedule")
def api_get_schedule():
    return config_store.get_schedule()


@app.put("/api/schedule")
def api_put_schedule(payload: dict[str, Any]):
    try:
        saved = config_store.save_schedule(payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    state.add_log("info", "schedule", f"Zapisano harmonogram ({len(saved['events'])} zdarzeń)")
    sched_mod.tick()
    return saved


@app.post("/api/preset/{preset}")
@app.post("/api/ptz/preset/{preset}")
def api_ptz_recall(preset: int):
    try:
        return ptz.recall_preset(preset)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/ptz/preset/{preset}/set")
def api_ptz_set_preset(preset: int):
    try:
        return ptz.set_preset(preset)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/ptz/home")
def api_ptz_home():
    try:
        return ptz.home()
    except Exception as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/ptz/move")
def api_ptz_move(req: PtzMoveRequest):
    try:
        return ptz.move(req.direction, req.pan_speed, req.tilt_speed)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/ptz/zoom")
def api_ptz_zoom(req: PtzZoomRequest):
    try:
        return ptz.zoom(req.action, req.speed)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/diagnostics/probe-rtsp")
def api_probe_rtsp(req: ProbeRequest | None = None):
    url = req.rtsp_url if req else None
    result = stream.probe_rtsp(url)
    level = "info" if result.get("ok") else "warning"
    state.add_log(level, "diagnostics", f"Test RTSP ffprobe: {'OK' if result.get('ok') else result.get('error')}")
    return result


@app.get("/api/logs")
def api_logs():
    st = state.load()
    return {
        "events": list(reversed(st.get("logs") or [])),
        "ffmpeg_stderr": list(reversed(stream.get_stderr_tail(100))),
    }


@app.post("/api/logs/clear")
def api_logs_clear():
    state.clear_logs()
    return {"ok": True}
