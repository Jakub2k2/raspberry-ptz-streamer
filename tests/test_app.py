from __future__ import annotations

import threading
from collections import deque
from datetime import datetime
from io import StringIO
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app import config_store, main, power, ptz, scheduler, state, stream
from app.settings import settings


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    scheduler.reset_runtime_markers()
    stream.stop_stream()
    yield
    stream.stop_stream()
    power.manager.disable()
    scheduler.reset_runtime_markers()


def test_ui_and_health_endpoints():
    with TestClient(main.app) as client:
        r_home = client.get("/")
        assert r_home.status_code == 200
        assert "PTZ Streamer" in r_home.text

        assert client.get("/static/styles.css").status_code == 200
        assert client.get("/static/app.js").status_code == 200

        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["ok"] is True

        r_status = client.get("/api/status")
        assert r_status.status_code == 200
        data = r_status.json()
        assert data["control"]["mode"] == "auto"
        assert data["youtube"]["deletion_enabled"] is False


def test_config_persistence_and_stream_key_masking():
    with TestClient(main.app) as client:
        r = client.put(
            "/api/config",
            json={
                "camera_host": "10.0.0.50",
                "camera_rtsp_url": "rtsp://10.0.0.50:554/live/av0",
                "youtube_stream_key": "abcd-1234-efgh-5678",
                "dry_run": True,
                "camera_visca_framing": "sony_ip",
            },
        )
        assert r.status_code == 200
        pub = r.json()
        assert "youtube_stream_key" not in pub
        assert pub["youtube_stream_key_set"] is True
        assert pub["youtube_stream_key_masked"].startswith("abc")
        assert pub["youtube_stream_key_masked"].endswith("678")
        assert pub["camera_visca_framing"] == "sony_ip"

        # Invalid timezone rejected with 400
        bad = client.put("/api/config", json={"tz": "Invalid/Timezone"})
        assert bad.status_code == 400


def test_schedule_validation_and_cues():
    with TestClient(main.app) as client:
        good = {
            "events": [
                {
                    "name": "Środa wieczór",
                    "weekday": "wed",
                    "start": "18:00",
                    "end": "19:30",
                    "preset": 1,
                    "enabled": True,
                    "cues": [
                        {"type": "relative", "offset_minutes": 15, "preset": 2, "label": "Kazanie"},
                        {"type": "absolute", "time": "19:00", "preset": 3, "label": "Zakończenie"},
                    ],
                }
            ]
        }
        r = client.put("/api/schedule", json=good)
        assert r.status_code == 200
        saved = r.json()
        assert len(saved["events"]) == 1
        assert len(saved["events"][0]["cues"]) == 2

        # End before start -> 400
        bad_time = {
            "events": [
                {"name": "Bad", "weekday": "wed", "start": "19:00", "end": "18:00", "preset": 1, "enabled": True}
            ]
        }
        assert client.put("/api/schedule", json=bad_time).status_code == 400

        # Cue outside event window -> 400
        bad_cue = {
            "events": [
                {
                    "name": "Bad cue",
                    "weekday": "wed",
                    "start": "18:00",
                    "end": "19:00",
                    "preset": 1,
                    "enabled": True,
                    "cues": [{"type": "absolute", "time": "19:15", "preset": 2}],
                }
            ]
        }
        assert client.put("/api/schedule", json=bad_cue).status_code == 400


def test_manual_override_beats_scheduler_and_auto_reconciles():
    config_store.update_config({"dry_run": True})
    config_store.save_schedule(
        {
            "events": [
                {"name": "Wed", "weekday": "wed", "start": "18:00", "end": "19:00", "preset": 1, "enabled": True}
            ]
        }
    )
    tz = ZoneInfo("Europe/Warsaw")
    outside_window = datetime(2026, 12, 16, 15, 0, tzinfo=tz)  # Wednesday 15:00
    inside_window = datetime(2026, 12, 16, 18, 15, tzinfo=tz)  # Wednesday 18:15

    # Manual START outside window must NOT be stopped by scheduler.tick()
    state.set_mode("manual_start")
    scheduler.tick(now_override=outside_window)
    assert stream.status()["desired"] is True

    # Manual STOP inside window must NOT be restarted by scheduler.tick()
    state.set_mode("manual_stop")
    scheduler.tick(now_override=inside_window)
    assert stream.status()["desired"] is False

    # Returning to AUTO inside window immediately starts stream
    state.set_mode("auto")
    scheduler.tick(now_override=inside_window)
    assert stream.status()["desired"] is True


def test_ptz_failure_does_not_block_streaming(monkeypatch):
    config_store.update_config({"dry_run": True, "idle_preset": 0, "return_to_idle_preset": True})
    config_store.save_schedule(
        {
            "events": [
                {
                    "name": "Wed",
                    "weekday": "wed",
                    "start": "18:00",
                    "end": "19:00",
                    "preset": 1,
                    "enabled": True,
                    "cues": [
                        {"type": "relative", "offset_minutes": 10, "preset": 2, "label": "Rel"},
                        {"type": "absolute", "time": "18:30", "preset": 3, "label": "Abs"},
                    ],
                }
            ]
        }
    )
    calls: list[int] = []

    def flaky_recall(preset: int):
        calls.append(preset)
        raise OSError("Camera unreachable")

    monkeypatch.setattr(ptz, "recall_preset", flaky_recall)
    tz = ZoneInfo("Europe/Warsaw")

    # Start of window: PTZ fails, but stream MUST still start
    scheduler.tick(now_override=datetime(2026, 12, 16, 18, 0, tzinfo=tz))
    assert calls == [1]
    assert stream.status()["desired"] is True

    # Relative cue at 18:10 triggers preset 2
    scheduler.tick(now_override=datetime(2026, 12, 16, 18, 10, tzinfo=tz))
    assert calls == [1, 2]
    assert stream.status()["desired"] is True

    # Absolute cue at 18:30 triggers preset 3
    scheduler.tick(now_override=datetime(2026, 12, 16, 18, 30, tzinfo=tz))
    assert calls == [1, 2, 3]
    assert stream.status()["desired"] is True

    # After end at 19:01: stream stops and idle_preset (0) is called
    scheduler.tick(now_override=datetime(2026, 12, 16, 19, 1, tzinfo=tz))
    assert calls == [1, 2, 3, 0]
    assert stream.status()["desired"] is False


def test_ptz_dry_run_and_sony_framing():
    config_store.update_config({"dry_run": True, "camera_visca_framing": "sony_ip"})
    res = ptz.recall_preset(2)
    assert res["ok"] is True
    assert res["dry_run"] is True
    # Sony VISCA-over-IP header starts with 01 00 00 07 ...
    assert res["hex"].startswith("01 00 00 07")

    assert ptz.move("up", 10, 10)["ok"] is True
    assert ptz.zoom("in", 4)["ok"] is True
    assert ptz.home()["ok"] is True


def test_keep_awake_modes(monkeypatch):
    # Verify mode transitions independently of the host sleep inhibitor.
    for method in ("_start_windows", "_start_macos", "_start_linux"):
        monkeypatch.setattr(power.manager, method, lambda: (True, "test", ""))
    # "always" activates keep-awake even when stream is stopped
    st_always = power.manager.reconcile("always", stream_desired=False)
    assert st_always["active"] is True

    # "streaming" disables when not streaming, enables when streaming
    st_idle = power.manager.reconcile("streaming", stream_desired=False)
    assert st_idle["active"] is False

    st_live = power.manager.reconcile("streaming", stream_desired=True)
    assert st_live["active"] is True

    # "off" always disables
    st_off = power.manager.reconcile("off", stream_desired=True)
    assert st_off["active"] is False


def test_jack_audio_command_and_delay():
    cfg = {
        "camera_rtsp_url": "rtsp://192.168.1.100:554/live/av0",
        "rtsp_transport": "tcp",
        "video_mode": "copy",
        "audio_source": "jack",
        "audio_device": "0",
        "audio_delay_ms": 400,
        "audio_bitrate": "128k",
        "youtube_rtmps_url": "rtmps://a.rtmps.youtube.com/live2",
        "youtube_stream_key": "test-key-123",
    }
    cmd = stream._build_command("/usr/bin/ffmpeg", cfg)
    assert "-itsoffset" in cmd
    assert "0.400" in cmd
    assert "-map" in cmd
    assert "1:a:0" in cmd
    assert cmd[cmd.index("-timeout") + 1] == "10000000"
    assert "-rw_timeout" not in cmd


def test_manual_override_auto_expires():
    config_store.update_config({"dry_run": True})
    tz = ZoneInfo("Europe/Warsaw")
    state.set_mode("manual_stop", "test", timeout_minutes=1)
    # Simulate time 2 hours later -> must auto-return to "auto"
    future = datetime(2030, 1, 1, 12, 0, tzinfo=tz)
    res = scheduler.tick(now_override=future)
    assert res["mode"] == "auto"
    assert state.load()["mode"] == "auto"


def test_pin_auth_and_backup_export_import():
    with TestClient(main.app) as client:
        # Configure PIN and secret key
        r = client.put(
            "/api/config",
            json={"panel_pin": "1234", "youtube_stream_key": "secret-key-999", "audio_source": "jack", "audio_delay_ms": 350},
        )
        assert r.status_code == 200

        # Without login cookie: /api/status is 401, /health stays 200
        assert client.get("/api/status").status_code == 401
        assert client.get("/health").status_code == 200

        # Wrong PIN -> 401
        assert client.post("/api/auth/login", json={"pin": "0000"}).status_code == 401

        # Correct PIN -> 200 + cookie allows access
        assert client.post("/api/auth/login", json={"pin": "1234"}).status_code == 200
        assert client.get("/api/status").status_code == 200

        # Export backup does NOT leak secrets
        backup = client.get("/api/backup/export").json()
        assert "youtube_stream_key" not in backup["config"]
        assert "panel_pin" not in backup["config"]
        assert backup["config"]["audio_source"] == "jack"
        assert backup["config"]["audio_delay_ms"] == 350

        # Import backup succeeds
        backup["config"]["audio_delay_ms"] = 500
        imp = client.post("/api/backup/import", json=backup)
        assert imp.status_code == 200
        assert client.get("/api/config").json()["audio_delay_ms"] == 500


def test_rtsp_snapshot_and_probe_use_rtsp_timeout(monkeypatch):
    url = "rtsp://192.168.1.100:554/live/av0"
    config_store.update_config({"camera_rtsp_url": url, "rtsp_transport": "tcp"})
    monkeypatch.setattr(stream, "resolve_binary", lambda name, configured="": name)
    commands = []

    def run(cmd, **kwargs):
        commands.append(cmd)
        if cmd[0] == "ffmpeg":
            return SimpleNamespace(returncode=0, stdout=b"\xff\xd8test\xff\xd9", stderr=b"")
        return SimpleNamespace(returncode=0, stdout='{"streams": [{"codec_type": "video", "codec_name": "h264"}]}', stderr="")

    monkeypatch.setattr(stream.subprocess, "run", run)
    assert stream.capture_snapshot().startswith(b"\xff\xd8")
    with TestClient(main.app) as client:
        response = client.post("/api/diagnostics/probe-rtsp", json={"rtsp_url": url, "rtsp_transport": "udp"})
        assert response.json()["ok"] is True
    assert commands[0][commands[0].index("-rtsp_transport") + 1] == "tcp"
    assert commands[1][commands[1].index("-rtsp_transport") + 1] == "udp"
    for cmd in commands:
        assert cmd[cmd.index("-timeout") + 1] == "5000000"
        assert "-rw_timeout" not in cmd


def test_probe_requires_video(monkeypatch):
    monkeypatch.setattr(stream, "resolve_binary", lambda name, configured="": name)
    monkeypatch.setattr(stream.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(
        returncode=0, stdout='{"streams": [{"codec_type": "audio"}]}', stderr=""
    ))
    result = stream.probe_rtsp("rtsp://camera/live/av0")
    assert result["ok"] is False
    assert "wideo" in result["error"]


def test_stop_during_stream_validation_prevents_late_launch(monkeypatch):
    config_store.update_config({"dry_run": False})
    validating = threading.Event()
    launched = threading.Event()

    def validate(cfg):
        validating.set()
        assert stream._stop_event.wait(5)
        return None

    def popen(*args, **kwargs):
        launched.set()
        raise OSError("Should not launch after STOP")

    monkeypatch.setattr(stream, "_validate_stream_config", validate)
    monkeypatch.setattr(stream, "_build_command", lambda *args: ["ffmpeg"])
    monkeypatch.setattr(stream, "resolve_binary", lambda *args: "ffmpeg")
    monkeypatch.setattr(stream.subprocess, "Popen", popen)
    stream.start_stream()
    assert validating.wait(2)
    result = stream.stop_stream()
    assert not result["desired"]
    assert not result["running"]
    assert not launched.is_set()


def test_ffmpeg_logs_mask_youtube_key(monkeypatch):
    monkeypatch.setattr(stream, "_stderr_lines", deque(maxlen=150))
    proc = SimpleNamespace(stderr=StringIO("Error opening output rtmps://server/live2/secret-key\n"))
    stream._drain_stderr(proc, "secret-key")
    logs = stream.get_stderr_tail()
    assert "secret-key" not in logs[0]
    assert "[KLUCZ UKRYTY]" in logs[0]


def test_windows_audio_detection_preserves_device_name(monkeypatch):
    monkeypatch.setattr(stream.platform, "system", lambda: "Windows")
    monkeypatch.setattr(stream, "resolve_binary", lambda *args: "ffmpeg")
    name = "Wejście liniowe (Realtek Audio)"

    def run(cmd, **kwargs):
        assert kwargs["encoding"] == "utf-8"
        return SimpleNamespace(stderr=f'[dshow @ 123] "{name}" (audio)')

    monkeypatch.setattr(stream.subprocess, "run", run)
    assert stream.list_audio_devices()["devices"] == [{"id": name, "name": name}]


@pytest.mark.parametrize("source", ["rtsp", "jack", "silent"])
@pytest.mark.parametrize("platform_name", ["Windows", "Darwin", "Linux"])
def test_no_removed_input_queue_option(source, platform_name, monkeypatch):
    monkeypatch.setattr(stream.platform, "system", lambda: platform_name)
    cfg = {**config_store.get_config(), "camera_rtsp_url": "rtsp://camera/live/av0",
           "audio_source": source, "audio_device": "USB Audio (Line In)", "youtube_stream_key": "fake"}
    cmd = stream._build_command("ffmpeg", cfg)
    assert "-thread_queue_size" not in cmd
    assert cmd[cmd.index("-i") + 1] == cfg["camera_rtsp_url"]
    assert cmd[cmd.index("-progress") + 1] == "pipe:1"
    if source == "jack" and platform_name == "Windows":
        assert "audio=USB Audio (Line In)" in cmd
    assert cmd[-2:] == ["flv", cfg["youtube_rtmps_url"] + "/fake"]


def test_windows_ambiguous_audio_must_be_selected(monkeypatch):
    monkeypatch.setattr(stream.platform, "system", lambda: "Windows")
    monkeypatch.setattr(stream, "list_audio_devices", lambda: {"devices": [
        {"id": "Laptop microphone"}, {"id": "USB Audio"},
    ]})
    with pytest.raises(ValueError, match="Wybierz konkretne"):
        stream._jack_audio_input_args({"audio_device": ""})
    assert stream._jack_audio_input_args({"audio_device": "USB Audio"})[-1] == "audio=USB Audio"


def test_windows_duplicate_audio_use_distinct_alternative_ids(monkeypatch):
    monkeypatch.setattr(stream.platform, "system", lambda: "Windows")
    monkeypatch.setattr(stream, "resolve_binary", lambda *args: "ffmpeg")
    stderr = '''[dshow @ 1] "USB Audio" (audio)
[dshow @ 1]   Alternative name "@device_1"
[dshow @ 1] "USB Audio" (audio)
[dshow @ 1]   Alternative name "@device_2"
[dshow @ 1] "Camera" (video)
[dshow @ 1]   Alternative name "@video"
'''
    monkeypatch.setattr(stream.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stderr=stderr))
    assert stream.list_audio_devices()["devices"] == [
        {"id": "@device_1", "name": "USB Audio"}, {"id": "@device_2", "name": "USB Audio"},
    ]


def test_progress_defines_live(monkeypatch):
    proc = SimpleNamespace(stdout=StringIO("out_time_us=N/A\nout_time_us=0\nout_time_us=1000000\nout_time_us=1000000\nout_time_us=2000000\n"),
                           pid=123, poll=lambda: None)
    # Reset runtime state explicitly; no actual process/network needed.
    monkeypatch.setattr(stream, "_proc", proc)
    monkeypatch.setattr(stream, "_last_progress_at", None)
    monkeypatch.setattr(stream, "_last_media_us", 0)
    monkeypatch.setattr(stream, "_stop_event", threading.Event())
    monkeypatch.setattr(stream, "_last_error", "old error")
    assert stream.status()["phase"] == "starting"
    assert not stream.status()["running"]
    stream._drain_progress(proc)
    assert stream.status()["phase"] == "streaming"
    assert stream.status()["running"]
    assert stream.status()["output_seconds"] == 2
    assert state.load()["last_successful_stream_at"]
    assert stream.status()["last_error"] is None
    monkeypatch.setattr(stream, "_proc", None)


def test_diagnostics_show_actual_failure_and_mask_credentials():
    raw = "Option thread_queue_size cannot be applied to input url rtsp://user:pass@camera/live"
    redacted = stream._redact(raw)
    assert "pass@" not in redacted and "user:" not in redacted
    assert "thread_queue_size" in stream._error_detail([redacted, "Error opening input files: Invalid argument"])
    assert stream._signed_exit_code(4294967274) == -22


def test_pipeline_probe_uses_same_saved_arguments_without_youtube(monkeypatch):
    config_store.update_config({"camera_rtsp_url": "rtsp://camera/live/av0", "audio_source": "rtsp", "youtube_stream_key": "protected"})
    monkeypatch.setattr(stream, "resolve_binary", lambda *args: "ffmpeg")
    def run(cmd, **kwargs):
        import os
        assert cmd[-1] == os.devnull
        assert not any("protected" in a or "rtmps://" in a for a in cmd)
        assert cmd[cmd.index("-t") + 1] == "5"
        assert "-thread_queue_size" not in cmd
        return SimpleNamespace(returncode=0, stdout="out_time_us=5000000\nprogress=end\n", stderr="")
    monkeypatch.setattr(stream.subprocess, "run", run)
    with TestClient(main.app) as client:
        assert client.post("/api/diagnostics/test-pipeline").json()["output_seconds"] == 5


def test_real_ffmpeg_build_command_flv_smoke(tmp_path):
    # No music, network, camera, or YouTube: generate a local visual test pattern + silence.
    import shutil
    import subprocess
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg not installed")
    video = tmp_path / "sample.mp4"
    fixture = subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10",
                              "-f", "lavfi", "-i", "anullsrc", "-t", "2", "-c:v", "libx264", "-c:a", "aac", "-y", str(video)],
                             capture_output=True, timeout=20)
    assert fixture.returncode == 0, fixture.stderr.decode(errors="replace")
    for audio in ("rtsp", "silent"):
        cfg = {**config_store.get_config(), "camera_rtsp_url": str(video), "audio_source": audio}
        target = tmp_path / f"{audio}.flv"
        cmd = stream._build_command(ffmpeg, cfg, output_override=str(target), duration=2)
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        assert result.returncode == 0, result.stderr
        assert target.stat().st_size > 1000
        assert "progress=end" in result.stdout


def test_dry_run_does_not_record_real_output():
    config_store.update_config({"dry_run": True})
    import time
    stream.start_stream()
    try:
        deadline = time.monotonic() + 2
        while not stream.status()["dry_run_active"] and time.monotonic() < deadline:
            time.sleep(0.01)
        assert stream.status()["dry_run_active"]
        assert state.load()["last_successful_stream_at"] is None
    finally:
        stream.stop_stream()


def test_stalled_ffmpeg_restarts_and_does_not_record_success(monkeypatch):
    import time
    config_store.update_config({"camera_rtsp_url": "rtsp://camera/live/av0", "youtube_stream_key": "fake", "audio_source": "rtsp"})
    monkeypatch.setattr(stream, "resolve_binary", lambda *args: "ffmpeg")
    monkeypatch.setattr(stream, "PROGRESS_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(stream, "_last_error", None)
    monkeypatch.setattr(stream, "_restart_count", 0)
    class Stalled:
        pid = 123
        stdout = StringIO("")
        stderr = StringIO("")
        rc = None
        def poll(self): return self.rc
        def terminate(self): self.rc = -15
        def wait(self, timeout=None): return self.rc
    proc = Stalled()
    monkeypatch.setattr(stream.subprocess, "Popen", lambda *args, **kwargs: proc)
    stream.start_stream()
    try:
        deadline = time.monotonic() + 3
        while stream.status()["restart_count"] == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert proc.poll() == -15
        assert stream.status()["restart_count"] == 1
        assert "watchdog" in stream.status()["last_error"]
        assert stream.status()["phase"] == "retrying"
        assert state.load()["last_successful_stream_at"] is None
    finally:
        stream.stop_stream()


def test_restart_does_not_override_manual_stop():
    config_store.update_config({"dry_run": True})
    with TestClient(main.app) as client:
        assert client.post("/api/stream/stop").status_code == 200
        assert client.post("/api/stream/restart").status_code == 409
        assert not stream.status()["desired"]
        assert state.load()["mode"] == "manual_stop"
        assert client.post("/api/stream/start").status_code == 200
        assert client.post("/api/stream/restart").status_code == 200
        assert stream.status()["desired"]


def test_manual_stop_serialized_with_active_schedule_tick(monkeypatch):
    config_store.update_config({"dry_run": True})
    config_store.save_schedule({"events": [{"name": "Wed", "weekday": "wed", "start": "18:00", "end": "19:00", "preset": 1, "enabled": True}]})
    entered = threading.Event()
    continue_tick = threading.Event()
    def blocking_ptz(*args):
        entered.set()
        assert continue_tick.wait(2)
    monkeypatch.setattr(scheduler, "_safe_recall_preset", blocking_ptz)
    tick = threading.Thread(target=scheduler.tick, kwargs={"now_override": datetime(2026, 12, 16, 18, 30, tzinfo=ZoneInfo("Europe/Warsaw"))})
    tick.start()
    assert entered.wait(1)
    stop = threading.Thread(target=scheduler.select_manual_mode, args=("manual_stop", "test"))
    stop.start()
    continue_tick.set()
    tick.join(3)
    stop.join(3)
    assert not tick.is_alive() and not stop.is_alive()
    assert state.load()["mode"] == "manual_stop"
    assert not stream.status()["desired"]
