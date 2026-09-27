from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    tz: str = "Europe/Warsaw"
    camera_host: str
    camera_rtsp_url: str
    camera_visca_port: int = 3001
    camera_visca_transport: str = "udp"
    youtube_rtmps_url: str = "rtmps://a.rtmps.youtube.com/live2"
    youtube_stream_key: str
    startup_preset: int = 1
    idle_preset: int = 0
    stream_restart_seconds: int = 10
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
