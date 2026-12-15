from __future__ import annotations

import collections
import json
import os
import shutil
import subprocess
import threading
import time
from typing import Any

from . import config_store, state
from .settings import settings

_lock = threading.RLock()
_proc: subprocess.Popen[str] | None = None
_supervisor_thread: threading.Thread | None = None
_stop_event = threading.Event()
_should_run = False
_dry_running = False

_started_at: str | None = None
_restart_count = 0
_last_exit_code: int | None = None
_last_error: str | None = None
_stderr_lines: collections.deque[str] = collections.deque(maxlen=150)


def resolve_binary(name: str, configured: str = "") -> str | None:
    if configured:
        p = shutil.which(configured) or (configured if os.path.isfile(configured) else None)
        if p:
            return p
    found = shutil.which(name)
    if found:
        return found
    for candidate in (f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}", f"/usr/bin/{name}"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def _validate_stream_config(cfg: dict[str, Any]) -> str | None:
    rtsp = str(cfg.get("camera_rtsp_url") or "").strip()
    rtmps = str(cfg.get("youtube_rtmps_url") or "").strip()
    key = str(cfg.get("youtube_stream_key") or "").strip()
    if not rtsp or "REPLACE_WITH_CAMERA_PATH" in rtsp:
        return "Brak skonfigurowanego adresu RTSP kamery (camera_rtsp_url)"
    if not rtmps:
        return "Brak adresu YouTube RTMPS (youtube_rtmps_url)"
    if not key or key == "REPLACE_ME":
        return "Brak klucza streamu YouTube (youtube_stream_key)"
    return None


def _build_command(ffmpeg_bin: str, cfg: dict[str, Any]) -> list[str]:
    rtsp_url = str(cfg["camera_rtsp_url"]).strip()
    rtsp_transport = str(cfg.get("rtsp_transport") or "tcp").lower()
    video_mode = str(cfg.get("video_mode") or "copy").lower()
    audio_bitrate = str(cfg.get("audio_bitrate") or "128k")
    output = f"{str(cfg['youtube_rtmps_url']).rstrip('/')}/{str(cfg['youtube_stream_key']).strip()}"

    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "warning",
        "-nostats",
    ]
    if rtsp_url.lower().startswith("rtsp://"):
        cmd += ["-rtsp_transport", rtsp_transport, "-rw_timeout", "10000000"]

    cmd += ["-i", rtsp_url, "-map", "0:v:0", "-map", "0:a:0?"]

    if video_mode == "libx264":
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-pix_fmt", "yuv420p", "-g", "60"]
    else:
        cmd += ["-c:v", "copy"]

    cmd += ["-c:a", "aac", "-b:a", audio_bitrate, "-ar", "44100", "-f", "flv", output]
    return cmd


def _drain_stderr(proc: subprocess.Popen[str]) -> None:
    if proc.stderr is None:
        return
    try:
        for raw_line in proc.stderr:
            line = raw_line.strip()
            if not line:
                continue
            with _lock:
                _stderr_lines.append(f"[{state.utcnow()}] {line}")
    except Exception:
        pass


def _terminate_proc(proc: subprocess.Popen[str] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
    except OSError:
        pass


def _supervisor() -> None:
    global _proc, _started_at, _restart_count, _last_exit_code, _last_error, _dry_running
    first_iteration = True
    while not _stop_event.is_set():
        cfg = config_store.get_config()
        restart_delay = max(2, int(cfg.get("stream_restart_seconds") or 10))

        if cfg.get("dry_run"):
            with _lock:
                _dry_running = True
                _last_error = None
                if _started_at is None:
                    _started_at = state.utcnow()
            state.update(last_successful_stream_at=state.utcnow())
            _stop_event.wait(timeout=2.0)
            continue

        with _lock:
            _dry_running = False

        cfg_err = _validate_stream_config(cfg)
        if cfg_err:
            with _lock:
                _last_error = cfg_err
            if first_iteration:
                state.add_log("warning", "stream", f"Nie można uruchomić FFmpeg: {cfg_err}")
                first_iteration = False
            _stop_event.wait(timeout=restart_delay)
            continue

        ffmpeg_bin = resolve_binary("ffmpeg", settings.ffmpeg_path)
        if not ffmpeg_bin:
            err = "Nie znaleziono pliku binarnego ffmpeg w systemie"
            with _lock:
                _last_error = err
            if first_iteration:
                state.add_log("error", "stream", err)
                first_iteration = False
            _stop_event.wait(timeout=restart_delay)
            continue

        cmd = _build_command(ffmpeg_bin, cfg)
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            err = f"Błąd uruchomienia FFmpeg: {exc}"
            with _lock:
                _last_error = err
            state.add_log("error", "stream", err)
            _stop_event.wait(timeout=restart_delay)
            continue

        first_iteration = False
        launch_time = time.monotonic()
        with _lock:
            _proc = proc
            _started_at = state.utcnow()
            _last_error = None

        state.add_log("info", "stream", f"Uruchomiono FFmpeg (PID {proc.pid})")
        stderr_thread = threading.Thread(target=_drain_stderr, args=(proc,), daemon=True)
        stderr_thread.start()

        rc = proc.wait()
        stderr_thread.join(timeout=1.0)
        elapsed = time.monotonic() - launch_time

        with _lock:
            _proc = None
            _last_exit_code = rc
            if elapsed >= 15 and rc == 0:
                state.update(last_successful_stream_at=state.utcnow())
            elif elapsed >= 15:
                state.update(last_successful_stream_at=state.utcnow())

        if _stop_event.is_set():
            break

        with _lock:
            _restart_count += 1
            tail = _stderr_lines[-1] if _stderr_lines else ""
            _last_error = f"FFmpeg zakończył się kodem {rc}" + (f" ({tail})" if tail else "")

        state.add_log(
            "warning",
            "stream",
            f"FFmpeg zatrzymany (kod={rc}, czas={elapsed:.1f}s). Restart za {restart_delay}s.",
        )
        _stop_event.wait(timeout=restart_delay)

    with _lock:
        _dry_running = False
        _started_at = None


def start_stream(reason: str = "") -> dict[str, Any]:
    global _should_run, _supervisor_thread
    with _lock:
        if _should_run and _supervisor_thread and _supervisor_thread.is_alive():
            return status()
        _should_run = True
        _stop_event.clear()
        _supervisor_thread = threading.Thread(target=_supervisor, name="ffmpeg-supervisor", daemon=True)
        _supervisor_thread.start()

    state.update(last_stream_start_at=state.utcnow())
    msg = "Żądanie uruchomienia transmisji"
    if reason:
        msg += f" ({reason})"
    state.add_log("info", "stream", msg)
    return status()


def stop_stream(reason: str = "") -> dict[str, Any]:
    global _should_run, _proc, _dry_running
    with _lock:
        was_desired = _should_run
        _should_run = False
        _dry_running = False
        _stop_event.set()
        proc = _proc
        thread = _supervisor_thread

    _terminate_proc(proc)
    if thread and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=3.0)

    if was_desired:
        state.update(last_stream_stop_at=state.utcnow())
        msg = "Zatrzymano transmisję"
        if reason:
            msg += f" ({reason})"
        state.add_log("info", "stream", msg)
    return status()


def status() -> dict[str, Any]:
    with _lock:
        proc_running = bool(_proc and _proc.poll() is None)
        running = proc_running or _dry_running
        return {
            "desired": _should_run,
            "running": running,
            "dry_run_active": _dry_running,
            "pid": _proc.pid if proc_running and _proc else None,
            "started_at": _started_at,
            "restart_count": _restart_count,
            "last_exit_code": _last_exit_code,
            "last_error": _last_error,
            "ffmpeg_available": resolve_binary("ffmpeg", settings.ffmpeg_path) is not None,
            "ffprobe_available": resolve_binary("ffprobe", settings.ffprobe_path) is not None,
        }


def get_stderr_tail(limit: int = 80) -> list[str]:
    with _lock:
        return list(_stderr_lines)[-limit:]


def probe_rtsp(url: str | None = None) -> dict[str, Any]:
    cfg = config_store.get_config()
    target = (url or str(cfg.get("camera_rtsp_url") or "")).strip()
    if not target or "REPLACE_WITH_CAMERA_PATH" in target:
        return {"ok": False, "error": "Brak poprawnego adresu RTSP do przetestowania"}

    ffprobe_bin = resolve_binary("ffprobe", settings.ffprobe_path)
    if not ffprobe_bin:
        return {"ok": False, "error": "Nie znaleziono narzędzia ffprobe w systemie"}

    cmd = [ffprobe_bin, "-v", "error", "-print_format", "json", "-show_streams"]
    if target.lower().startswith("rtsp://"):
        rtsp_transport = str(cfg.get("rtsp_transport") or "tcp").lower()
        cmd += ["-rtsp_transport", rtsp_transport, "-rw_timeout", "5000000"]
    cmd.append(target)

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Timeout połączenia RTSP (10 s)"}
    except OSError as exc:
        return {"ok": False, "error": f"Błąd uruchomienia ffprobe: {exc}"}

    if res.returncode != 0:
        return {"ok": False, "error": (res.stderr or f"ffprobe zwrócił kod {res.returncode}").strip()}

    try:
        parsed = json.loads(res.stdout or "{}")
    except json.JSONDecodeError:
        return {"ok": False, "error": "Nie udało się sparsować odpowiedzi ffprobe"}

    streams = parsed.get("streams") or []
    video_info = None
    audio_info = None
    for s in streams:
        ctype = s.get("codec_type")
        if ctype == "video" and video_info is None:
            video_info = {
                "codec": s.get("codec_name"),
                "width": s.get("width"),
                "height": s.get("height"),
                "fps": s.get("avg_frame_rate") or s.get("r_frame_rate"),
            }
        elif ctype == "audio" and audio_info is None:
            audio_info = {
                "codec": s.get("codec_name"),
                "channels": s.get("channels"),
                "sample_rate": s.get("sample_rate"),
            }

    return {
        "ok": True,
        "has_video": video_info is not None,
        "has_audio": audio_info is not None,
        "video": video_info,
        "audio": audio_info,
    }
