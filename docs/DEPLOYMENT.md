# Deployment checklist

## 1. Hardware
- Raspberry Pi 4/5, preferably SSD/NVMe for production
- wired Ethernet
- FEELWORLD POE20X on the same LAN
- router/switch/camera/Pi preferably protected by UPS

## 2. Camera validation
Before production, determine the exact RTSP URL from the POE20X configuration and verify that the main stream contains H.264 video and expected audio.

Test locally:

    ffprobe -hide_banner 'rtsp://CAMERA/...'

## 3. VISCA validation
The project currently sends standard VISCA preset-recall bytes to configurable port 3001 over UDP/TCP. FEELWORLD firmware/network settings must be checked on the physical camera before relying on PTZ automation.

## 4. YouTube
Create a private/unlisted test Live. Put the stream key only in local .env. Never commit it.

## 5. Failure tests
Production acceptance requires:
- reboot outside schedule -> controller returns to standby
- reboot during schedule -> stream resumes
- camera unavailable -> stream supervisor keeps recovering
- Internet interruption -> FFmpeg exits/restarts until output returns
- Docker/process crash -> Docker restart policy restores controller

## 6. Retention
Target retention is 24 hours. Automatic deletion is intentionally fail-closed until OAuth is configured and the application can prove that a video ID was created/recorded by this appliance. It must never enumerate and delete unrelated channel videos.
