import subprocess, threading, time
from .settings import settings

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_should_run = False

def _command():
    output = f"{settings.youtube_rtmps_url}/{settings.youtube_stream_key}"
    return ["ffmpeg","-hide_banner","-loglevel","warning","-rtsp_transport","tcp","-i",settings.camera_rtsp_url,
            "-map","0:v:0","-map","0:a:0?","-c:v","copy","-c:a","aac","-b:a","128k","-f","flv",output]

def _supervisor():
    global _proc
    while _should_run:
        with _lock:
            _proc = subprocess.Popen(_command())
            p = _proc
        p.wait()
        with _lock:
            _proc = None
        if _should_run:
            time.sleep(settings.stream_restart_seconds)

def start_stream():
    global _should_run
    with _lock:
        if _should_run:
            return
        _should_run = True
    threading.Thread(target=_supervisor, daemon=True).start()

def stop_stream():
    global _should_run, _proc
    _should_run = False
    with _lock:
        if _proc and _proc.poll() is None:
            _proc.terminate()

def status():
    with _lock:
        return {"desired": _should_run, "running": bool(_proc and _proc.poll() is None), "pid": _proc.pid if _proc and _proc.poll() is None else None}
