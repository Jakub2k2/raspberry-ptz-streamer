# Architecture v0.1

POE20X main RTSP -> FFmpeg (video copy, AAC audio) -> YouTube RTMPS

Controller responsibilities:
- schedule reconciliation every 15 seconds
- start/restart/stop FFmpeg
- VISCA preset recall
- health endpoint and local web UI
- restart recovery

Persistent state is mounted at /app/data. Secrets are injected from .env and are excluded from Git.

## Fail-safe principle
Streaming is the primary function. PTZ failure must not terminate the controller. Future AI is explicitly out of scope and must remain optional.
