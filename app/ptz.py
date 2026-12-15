from __future__ import annotations

import socket
import struct
import threading
from typing import Any

from . import config_store, state

_seq_lock = threading.Lock()
_seq_counter = 0

PAN_TILT_DIRS: dict[str, tuple[int, int]] = {
    "up": (0x03, 0x01),
    "down": (0x03, 0x02),
    "left": (0x01, 0x03),
    "right": (0x02, 0x03),
    "up_left": (0x01, 0x01),
    "up_right": (0x02, 0x01),
    "down_left": (0x01, 0x02),
    "down_right": (0x02, 0x02),
    "stop": (0x03, 0x03),
}


def _next_seq() -> int:
    global _seq_counter
    with _seq_lock:
        _seq_counter = (_seq_counter + 1) & 0xFFFFFFFF
        return _seq_counter


def _wrap_packet(payload: bytes, framing: str) -> bytes:
    if framing == "sony_ip":
        # Sony VISCA over IP header: type=0x0100 (VISCA command), length (2B), sequence (4B)
        header = struct.pack(">HHI", 0x0100, len(payload), _next_seq())
        return header + payload
    return payload


def _send_visca(payload: bytes, description: str) -> dict[str, Any]:
    cfg = config_store.get_config()
    host = str(cfg.get("camera_host") or "").strip()
    port = int(cfg.get("camera_visca_port") or 3001)
    transport = str(cfg.get("camera_visca_transport") or "udp").lower()
    framing = str(cfg.get("camera_visca_framing") or "raw").lower()
    dry_run = bool(cfg.get("dry_run", False))

    packet = _wrap_packet(payload, framing)

    if dry_run:
        state.update(last_ptz_error=None)
        state.add_log("info", "ptz", f"[DRY-RUN] {description} ({packet.hex(' ')})")
        return {"ok": True, "dry_run": True, "description": description, "hex": packet.hex(" ")}

    if not host:
        err = "Brak adresu IP kamery (camera_host)"
        state.update(last_ptz_error=err)
        state.add_log("error", "ptz", f"{description}: {err}")
        raise ValueError(err)

    sock_type = socket.SOCK_DGRAM if transport == "udp" else socket.SOCK_STREAM
    try:
        with socket.socket(socket.AF_INET, sock_type) as s:
            s.settimeout(2.5)
            if sock_type == socket.SOCK_STREAM:
                s.connect((host, port))
                s.sendall(packet)
            else:
                s.sendto(packet, (host, port))
        state.update(last_ptz_error=None)
        state.add_log("info", "ptz", f"{description} -> {host}:{port} ({transport}/{framing})")
        return {"ok": True, "dry_run": False, "description": description, "hex": packet.hex(" ")}
    except OSError as exc:
        err = f"{type(exc).__name__}: {exc}"
        state.update(last_ptz_error=err)
        state.add_log("error", "ptz", f"Błąd VISCA ({description}) -> {host}:{port}: {err}")
        raise


def recall_preset(preset: int) -> dict[str, Any]:
    if not 0 <= preset <= 255:
        raise ValueError("preset musi być w zakresie 0..255")
    payload = bytes([0x81, 0x01, 0x04, 0x3F, 0x02, preset & 0xFF, 0xFF])
    res = _send_visca(payload, f"Recall preset {preset}")
    state.update(last_preset=preset, last_preset_at=state.utcnow())
    res["preset"] = preset
    return res


def set_preset(preset: int) -> dict[str, Any]:
    if not 0 <= preset <= 255:
        raise ValueError("preset musi być w zakresie 0..255")
    payload = bytes([0x81, 0x01, 0x04, 0x3F, 0x01, preset & 0xFF, 0xFF])
    res = _send_visca(payload, f"Zapisz preset {preset}")
    res["preset"] = preset
    return res


def home() -> dict[str, Any]:
    payload = bytes([0x81, 0x01, 0x06, 0x04, 0xFF])
    return _send_visca(payload, "Pozycja Home")


def move(direction: str, pan_speed: int = 8, tilt_speed: int = 8) -> dict[str, Any]:
    d = direction.strip().lower()
    if d not in PAN_TILT_DIRS:
        raise ValueError(f"Nieznany kierunek PTZ: {direction}")
    vv = max(1, min(0x18, int(pan_speed)))
    ww = max(1, min(0x14, int(tilt_speed)))
    dd, ee = PAN_TILT_DIRS[d]
    payload = bytes([0x81, 0x01, 0x06, 0x01, vv, ww, dd, ee, 0xFF])
    return _send_visca(payload, f"Ruch PTZ: {d} (pan={vv}, tilt={ww})")


def zoom(action: str, speed: int = 4) -> dict[str, Any]:
    a = action.strip().lower()
    spd = max(0, min(7, int(speed)))
    if a == "in":
        code = 0x20 | spd
    elif a == "out":
        code = 0x30 | spd
    elif a == "stop":
        code = 0x00
    else:
        raise ValueError("action musi być 'in', 'out' lub 'stop'")
    payload = bytes([0x81, 0x01, 0x04, 0x07, code, 0xFF])
    return _send_visca(payload, f"Zoom: {a} (speed={spd})")
