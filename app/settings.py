from __future__ import annotations

import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    tz: str = "Europe/Warsaw"
    host: str = "0.0.0.0"
    port: int = 8080
    data_dir: str = ""

    camera_host: str = "192.168.1.100"
    camera_rtsp_url: str = ""
    camera_visca_port: int = 3001
    camera_visca_transport: str = "udp"
    camera_visca_framing: str = "raw"

    youtube_rtmps_url: str = "rtmps://a.rtmps.youtube.com/live2"
    youtube_stream_key: str = ""

    startup_preset: int = 1
    idle_preset: int = 0
    return_to_idle_preset: bool = True

    stream_restart_seconds: int = 10
    video_mode: str = "copy"
    audio_source: str = "jack"  # "jack" | "rtsp" | "silent"
    audio_device: str = ""
    audio_delay_ms: int = 0
    audio_bitrate: str = "128k"
    rtsp_transport: str = "tcp"
    manual_override_timeout_minutes: int = 120
    panel_pin: str = ""
    dry_run: bool = False
    keep_awake_mode: str = "always"  # "always" | "streaming" | "off"

    ffmpeg_path: str = ""
    ffprobe_path: str = ""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        extra="ignore",
    )

    @property
    def resolved_data_dir(self) -> Path:
        if self.data_dir:
            return Path(self.data_dir).expanduser().resolve()
        env_dir = os.environ.get("DATA_DIR")
        if env_dir:
            return Path(env_dir).expanduser().resolve()
        return BASE_DIR / "data"

    @property
    def default_schedule_path(self) -> Path:
        return BASE_DIR / "config" / "schedule.json"


settings = Settings()
