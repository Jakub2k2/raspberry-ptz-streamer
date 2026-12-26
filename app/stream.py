from __future__ import annotations

import collections
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from typing import Any

from . import config_store, state
from .settings import settings

_lock = threading.RLock()
_lifecycle_lock = threading.RLock()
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
_last_failed_stderr: list[str] = []
_last_progress_at: float | None = None
_last_media_us = 0
# Bound launch and stalls even when FFmpeg itself fails to return from a socket/device.
PROGRESS_TIMEOUT_SECONDS = 60.0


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
    if not rtsp.lower().startswith("rtsp://") or "REPLACE_WITH_CAMERA_PATH" in rtsp:
        return "Brak poprawnego adresu RTSP kamery (camera_rtsp_url)"
    if not rtmps.lower().startswith(("rtmp://", "rtmps://")):
        return "Brak poprawnego adresu YouTube RTMP/RTMPS (youtube_rtmps_url)"
    if not key or key == "REPLACE_ME":
        return "Brak klucza streamu YouTube (youtube_stream_key)"
    return None


def list_audio_devices() -> dict[str, Any]:
    """Discover local audio input devices (USB interface, jack, microphone) for FFmpeg."""
    ffmpeg_bin = resolve_binary("ffmpeg", settings.ffmpeg_path)
    sys_name = platform.system().lower()
    devices: list[dict[str, str]] = []

    if sys_name == "darwin":
        if not ffmpeg_bin:
            return {"ok": False, "os": "macOS", "devices": [], "error": "Brak ffmpeg w systemie"}
        try:
            res = subprocess.run(
                [ffmpeg_bin, "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                capture_output=True,
                text=True,
                timeout=6,
            )
            in_audio = False
            for line in (res.stderr or "").splitlines():
                if "AVFoundation audio devices:" in line:
                    in_audio = True
                    continue
                if in_audio:
                    m = re.search(r"\[(\d+)\]\s+(.+)$", line)
                    if m:
                        devices.append({"id": m.group(1), "name": m.group(2).strip()})
            return {"ok": True, "os": "macOS", "driver": "avfoundation", "devices": devices}
        except Exception as exc:
            return {"ok": False, "os": "macOS", "devices": [], "error": str(exc)}

    if sys_name == "windows":
        if not ffmpeg_bin:
            return {"ok": False, "os": "Windows", "devices": [], "error": "Brak ffmpeg w systemie"}
        try:
            res = subprocess.run(
                [ffmpeg_bin, "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=6,
            )
            # New DirectShow releases list media types; older ones group audio devices.
            audio_section = False
            for line in (res.stderr or "").splitlines():
                if "DirectShow audio devices" in line:
                    audio_section = True
                    continue
                if "DirectShow video devices" in line:
                    audio_section = False
                    continue
                alt = re.search(r'Alternative name "([^"]+)"', line)
                if alt:
                    if devices and devices[-1].get("alternative") == "":
                        devices[-1]["alternative"] = alt.group(1)
                    continue
                m = re.search(r'"([^"]+)"(?:\s*\(([^)]*)\))?', line)
                if m and ("audio" in (m.group(2) or "").lower() or (audio_section and not m.group(2))):
                    name = m.group(1).strip()
                    devices.append({"id": name, "name": name, "alternative": ""})
                elif devices and devices[-1].get("alternative") == "":
                    # Do not associate a following video device's alternative name.
                    devices[-1]["alternative"] = None
            counts = collections.Counter(d["name"] for d in devices)
            result = []
            for d in devices:
                alternative = d.pop("alternative", None)
                if counts[d["name"]] > 1:
                    if not alternative:
                        continue  # ambiguous friendly name: do not silently select wrong input
                    d["id"] = alternative
                result.append(d)
            return {"ok": True, "os": "Windows", "driver": "dshow", "devices": result}
        except Exception as exc:
            return {"ok": False, "os": "Windows", "devices": [], "error": str(exc)}

    # Linux (PulseAudio / PipeWire / ALSA)
    pactl = shutil.which("pactl")
    if pactl:
        try:
            res = subprocess.run([pactl, "list", "short", "sources"], capture_output=True, text=True, timeout=5)
            for line in (res.stdout or "").splitlines():
                parts = line.split("\t")
                if len(parts) >= 2 and ".monitor" not in parts[1]:
                    devices.append({"id": parts[1], "name": parts[1]})
            if devices:
                return {"ok": True, "os": "Linux", "driver": "pulse", "devices": devices}
        except Exception:
            pass

    arecord = shutil.which("arecord")
    if arecord:
        try:
            res = subprocess.run([arecord, "-l"], capture_output=True, text=True, timeout=5)
            for line in (res.stdout or "").splitlines():
                m = re.search(r"card\s+(\d+):.*?\[([^\]]+)\],\s*device\s+(\d+):.*?\[([^\]]+)\]", line)
                if m:
                    dev_id = f"plughw:{m.group(1)},{m.group(3)}"
                    devices.append({"id": dev_id, "name": f"{m.group(2)} — {m.group(4)} ({dev_id})"})
            return {"ok": True, "os": "Linux", "driver": "alsa", "devices": devices}
        except Exception as exc:
            return {"ok": False, "os": "Linux", "devices": [], "error": str(exc)}

    return {"ok": True, "os": platform.system(), "driver": "default", "devices": [{"id": "default", "name": "Domyślne wejście audio"}]}


def _jack_audio_input_args(cfg: dict[str, Any]) -> list[str]:
    sys_name = platform.system().lower()
    device = str(cfg.get("audio_device") or "").strip()
    delay_ms = int(cfg.get("audio_delay_ms") or 0)
    # Input-side -thread_queue_size was removed upstream in September 2026.
    # Do not pass it on any input (RTSP or local audio).
    args: list[str] = []
    if delay_ms != 0:
        args += ["-itsoffset", f"{delay_ms / 1000.0:.3f}"]

    if sys_name == "windows":
        if not device:
            detected = list_audio_devices().get("devices") or []
            if len(detected) != 1:
                raise ValueError("Wybierz konkretne wejście audio USB/Jack w Konfiguracji → Wykryj (brak jednoznacznego urządzenia)")
            device = detected[0]["id"]
        return args + ["-f", "dshow", "-i", f"audio={device}"]

    if sys_name == "darwin":
        dev_idx = device if device else "0"
        return args + ["-f", "avfoundation", "-i", f":{dev_idx}"]

    # Linux
    if device.startswith(("hw:", "plughw:")):
        return args + ["-f", "alsa", "-i", device]
    return args + ["-f", "pulse", "-i", device or "default"]


def _build_command(ffmpeg_bin: str, cfg: dict[str, Any], *, output_override: str | None = None, duration: int | None = None) -> list[str]:
    rtsp_url = str(cfg["camera_rtsp_url"]).strip()
    rtsp_transport = str(cfg.get("rtsp_transport") or "tcp").lower()
    video_mode = str(cfg.get("video_mode") or "copy").lower()
    audio_source = str(cfg.get("audio_source") or "jack").lower()
    audio_bitrate = str(cfg.get("audio_bitrate") or "128k")
    output = output_override if output_override is not None else f"{str(cfg['youtube_rtmps_url']).rstrip('/')}/{str(cfg['youtube_stream_key']).strip()}"

    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "warning",
        "-nostats",
        "-nostdin",
        "-progress", "pipe:1",
    ]
    if rtsp_url.lower().startswith("rtsp://"):
        cmd += ["-rtsp_transport", rtsp_transport, "-timeout", "10000000"]

    cmd += ["-i", rtsp_url]

    if audio_source == "jack":
        cmd += _jack_audio_input_args(cfg)
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]
    elif audio_source == "silent":
        cmd += ["-re", "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]
    elif audio_source == "rtsp":
        cmd += ["-map", "0:v:0", "-map", "0:a:0"]
    else:
        raise ValueError("Nieznane źródło audio: wybierz USB/Jack, RTSP lub ciszę")

    # An external audio source must not keep broadcasting after the camera ends.
    if audio_source in ("jack", "silent"):
        cmd += ["-shortest"]
    if duration is not None:
        cmd += ["-t", str(duration), "-y"]

    if video_mode == "libx264":
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-pix_fmt", "yuv420p", "-g", "60"]
    else:
        cmd += ["-c:v", "copy"]

    cmd += ["-c:a", "aac", "-b:a", audio_bitrate, "-ar", "44100", "-ac", "2", "-f", "flv", output]
    return cmd


def _redact(text: str, stream_key: str = "") -> str:
    if stream_key:
        text = text.replace(stream_key, "[KLUCZ UKRYTY]")
    return re.sub(r"((?:rtsp|rtsps|rtmp|rtmps)://)[^/\s@]+@", r"\1[LOGOWANIE UKRYTE]@", text, flags=re.I)


def _error_detail(lines: list[str]) -> str:
    # Keep the actual failing option/device/URL, not just the final generic summary.
    cleaned = [line.split("] ", 1)[-1] if line.startswith("[20") else line for line in lines]
    meaningful = [line for line in cleaned if not line.startswith(("Error opening input files:", "Error opening output files:"))]
    return " | ".join((meaningful or cleaned)[-3:])[:1200]


def _signed_exit_code(code: int) -> int:
    return code - 2**32 if 2**31 <= code < 2**32 else code


def _drain_stderr(proc: subprocess.Popen[str], stream_key: str) -> None:
    if proc.stderr is None:
        return
    try:
        for raw_line in proc.stderr:
            line = _redact(raw_line.strip(), stream_key)
            if not line:
                continue
            with _lock:
                _stderr_lines.append(f"[{state.utcnow()}] {line}")
    except Exception:
        pass


def _drain_progress(proc: subprocess.Popen[str]) -> None:
    """Record actual advancing output timestamps (not merely a live process)."""
    global _last_progress_at, _last_media_us, _last_error
    if proc.stdout is None:
        return
    for line in proc.stdout:
        key, sep, value = line.strip().partition("=")
        if not sep or key != "out_time_us":
            continue
        try:
            media_us = int(value)
        except ValueError:
            continue
        with _lock:
            if _proc is not proc or _stop_event.is_set() or media_us <= _last_media_us:
                continue
            first = _last_progress_at is None
            _last_progress_at = time.monotonic()
            _last_media_us = media_us
            if first:
                _last_error = None
        if first:
            try:
                state.update(last_successful_stream_at=state.utcnow())
                state.add_log("info", "stream", "FFmpeg wysyła dane (postęp wyjścia potwierdzony; status publiczny sprawdź w YouTube Studio)")
            except OSError:
                # A failed disk write must not stop pipe draining and stall FFmpeg.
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
    global _last_progress_at, _last_media_us, _last_failed_stderr
    first_iteration = True
    while not _stop_event.is_set():
        cfg = config_store.get_config()
        restart_delay = max(2, int(cfg.get("stream_restart_seconds") or 10))

        if cfg.get("dry_run"):
            with _lock:
                if _stop_event.is_set():
                    break
                _dry_running = True
                _last_error = None
                if _started_at is None:
                    _started_at = state.utcnow()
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

        try:
            cmd = _build_command(ffmpeg_bin, cfg)
        except (ValueError, KeyError) as exc:
            err = f"Błąd konfiguracji FFmpeg: {exc}"
            with _lock:
                changed = _last_error != err
                _last_error = err
            if changed:
                state.add_log("warning", "stream", err)
            _stop_event.wait(timeout=restart_delay)
            continue
        try:
            with _lock:
                if _stop_event.is_set():
                    break
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                )
                _proc = proc
                _started_at = state.utcnow()
                _last_progress_at = None
                _last_media_us = 0
                _stderr_lines.clear()
        except OSError as exc:
            err = f"Błąd uruchomienia FFmpeg: {exc}"
            with _lock:
                _last_error = err
            state.add_log("error", "stream", err)
            _stop_event.wait(timeout=restart_delay)
            continue

        first_iteration = False
        launch_time = time.monotonic()
        state.add_log("info", "stream", f"Uruchomiono FFmpeg (PID {proc.pid})")
        stream_key = str(cfg.get("youtube_stream_key") or "").strip()
        stderr_thread = threading.Thread(target=_drain_stderr, args=(proc, stream_key), daemon=True)
        stderr_thread.start()

        progress_thread = threading.Thread(target=_drain_progress, args=(proc,), daemon=True)
        progress_thread.start()
        watchdog_error = ""
        while proc.poll() is None:
            if _stop_event.wait(timeout=0.5):
                _terminate_proc(proc)
                break
            with _lock:
                last_activity = _last_progress_at if _last_progress_at is not None else launch_time
            if time.monotonic() - last_activity >= PROGRESS_TIMEOUT_SECONDS:
                watchdog_error = f"Brak postępu wyjścia FFmpeg przez {int(PROGRESS_TIMEOUT_SECONDS)} s (watchdog)"
                _terminate_proc(proc)
                break
        rc = proc.wait()
        stderr_thread.join(timeout=1.0)
        progress_thread.join(timeout=1.0)
        elapsed = time.monotonic() - launch_time

        with _lock:
            _proc = None
            _started_at = None
            _last_exit_code = _signed_exit_code(rc)
            _last_progress_at = None
            _last_media_us = 0

        if _stop_event.is_set():
            break

        with _lock:
            _restart_count += 1
            _last_failed_stderr = list(_stderr_lines)
            detail = watchdog_error or _error_detail(_last_failed_stderr)
            _last_error = f"FFmpeg zakończył się kodem {_signed_exit_code(rc)}" + (f" ({detail})" if detail else "")

        state.add_log(
            "warning",
            "stream",
            f"{_last_error} (czas={elapsed:.1f}s). Restart za {restart_delay}s.",
        )
        _stop_event.wait(timeout=restart_delay)

    with _lock:
        _dry_running = False
        _started_at = None


def start_stream(reason: str = "") -> dict[str, Any]:
    global _should_run, _supervisor_thread, _last_error
    with _lifecycle_lock:
        with _lock:
            if _supervisor_thread and _supervisor_thread.is_alive():
                if not _should_run:
                    _last_error = "Poprzedni proces FFmpeg jeszcze się zatrzymuje"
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
    global _should_run, _dry_running
    with _lifecycle_lock:
        with _lock:
            was_desired = _should_run
            _should_run = False
            _dry_running = False
            _stop_event.set()
            proc = _proc
            thread = _supervisor_thread

        _terminate_proc(proc)
        if thread and thread.is_alive() and thread is not threading.current_thread():
            # Audio discovery can take up to 6 seconds per call before FFmpeg is launched.
            thread.join(timeout=15.0)

        if was_desired:
            state.update(last_stream_stop_at=state.utcnow())
            msg = "Zatrzymano transmisję"
            if reason:
                msg += f" ({reason})"
            state.add_log("info", "stream", msg)
        return status()


def restart_stream(reason: str = "restart") -> dict[str, Any]:
    with _lifecycle_lock:
        stop_stream(reason=reason)
        return start_stream(reason=reason)


def capture_snapshot(url: str | None = None) -> bytes:
    """Capture a single JPEG frame from the camera RTSP stream for PTZ framing."""
    cfg = config_store.get_config()
    target = (url or str(cfg.get("camera_rtsp_url") or "")).strip()
    if not target or "REPLACE_WITH_CAMERA_PATH" in target:
        raise ValueError("Brak skonfigurowanego adresu RTSP kamery")

    ffmpeg_bin = resolve_binary("ffmpeg", settings.ffmpeg_path)
    if not ffmpeg_bin:
        raise RuntimeError("Nie znaleziono ffmpeg w systemie")

    cmd = [ffmpeg_bin, "-hide_banner", "-loglevel", "error"]
    if target.lower().startswith("rtsp://"):
        rtsp_transport = str(cfg.get("rtsp_transport") or "tcp").lower()
        cmd += ["-rtsp_transport", rtsp_transport, "-timeout", "5000000"]
    cmd += ["-i", target, "-frames:v", "1", "-q:v", "5", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"]

    try:
        res = subprocess.run(cmd, capture_output=True, timeout=8)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Timeout pobierania podglądu z kamery (8 s)") from exc

    if res.returncode != 0 or not res.stdout:
        err = (res.stderr.decode("utf-8", errors="ignore") or f"Kod błędu {res.returncode}").strip()
        raise RuntimeError(f"Nie udało się pobrać klatki: {_redact(err)}")
    return res.stdout


def status() -> dict[str, Any]:
    with _lock:
        proc_running = bool(_proc and _proc.poll() is None)
        running = (proc_running and _last_progress_at is not None) or _dry_running
        phase = "simulation" if _dry_running else "streaming" if running else "starting" if proc_running else "retrying" if _should_run and _last_error else "starting" if _should_run else "stopped"
        return {
            "phase": phase,
            "process_running": proc_running,
            "output_seconds": _last_media_us / 1_000_000,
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
        return (list(_stderr_lines) or _last_failed_stderr)[-limit:]


def probe_rtsp(url: str | None = None, transport: str | None = None) -> dict[str, Any]:
    cfg = config_store.get_config()
    target = (url or str(cfg.get("camera_rtsp_url") or "")).strip()
    if not target or "REPLACE_WITH_CAMERA_PATH" in target:
        return {"ok": False, "error": "Brak poprawnego adresu RTSP do przetestowania"}

    ffprobe_bin = resolve_binary("ffprobe", settings.ffprobe_path)
    if not ffprobe_bin:
        return {"ok": False, "error": "Nie znaleziono narzędzia ffprobe w systemie"}

    cmd = [ffprobe_bin, "-v", "error", "-print_format", "json", "-show_streams"]
    if target.lower().startswith("rtsp://"):
        rtsp_transport = str(transport or cfg.get("rtsp_transport") or "tcp").lower()
        if rtsp_transport not in ("tcp", "udp"):
            return {"ok": False, "error": "Transport RTSP musi być TCP lub UDP"}
        cmd += ["-rtsp_transport", rtsp_transport, "-timeout", "5000000"]
    cmd.append(target)

    try:
        res = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=10)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Timeout połączenia RTSP (10 s)"}
    except OSError as exc:
        return {"ok": False, "error": f"Błąd uruchomienia ffprobe: {exc}"}

    if res.returncode != 0:
        return {"ok": False, "error": _redact((res.stderr or f"ffprobe zwrócił kod {res.returncode}").strip())}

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

    if video_info is None:
        return {"ok": False, "error": "Brak strumienia wideo w odpowiedzi RTSP"}

    return {
        "ok": True,
        "has_video": True,
        "has_audio": audio_info is not None,
        "video": video_info,
        "audio": audio_info,
    }


def probe_pipeline() -> dict[str, Any]:
    """Run the actual FLV encoder/muxer for 5 seconds to the OS null device."""
    current = status()
    if current["desired"] or current["process_running"]:
        return {"ok": False, "error": "Najpierw zatrzymaj transmisję, aby test nie konkurował o kamerę lub audio"}
    cfg = config_store.get_config()
    rtsp = str(cfg.get("camera_rtsp_url") or "").strip()
    if not rtsp.lower().startswith("rtsp://") or "REPLACE_WITH_CAMERA_PATH" in rtsp:
        return {"ok": False, "error": "Zapisz poprawny adres RTSP w Konfiguracji"}
    ffmpeg_bin = resolve_binary("ffmpeg", settings.ffmpeg_path)
    if not ffmpeg_bin:
        return {"ok": False, "error": "Nie znaleziono FFmpeg"}
    try:
        cmd = _build_command(ffmpeg_bin, cfg, output_override=os.devnull, duration=5)
        res = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Test FFmpeg przekroczył 30 s; sprawdź kamerę i wybrane wejście audio"}
    except (OSError, ValueError, KeyError) as exc:
        return {"ok": False, "error": _redact(str(exc), str(cfg.get("youtube_stream_key") or ""))}
    stderr = _redact(res.stderr or "", str(cfg.get("youtube_stream_key") or ""))
    seconds = max((int(v) for v in re.findall(r"^out_time_us=(-?\d+)$", res.stdout or "", re.M)), default=0) / 1_000_000
    if res.returncode or seconds < 1:
        return {"ok": False, "error": _error_detail(stderr.splitlines()) or f"Brak danych wyjściowych FFmpeg (kod {_signed_exit_code(res.returncode)})", "output_seconds": seconds}
    return {"ok": True, "output_seconds": seconds, "audio_source": cfg.get("audio_source", "jack")}
