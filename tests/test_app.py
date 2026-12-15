from __future__ import annotations

from datetime import datetime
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


def test_keep_awake_modes():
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
