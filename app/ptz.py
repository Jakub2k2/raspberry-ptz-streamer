import socket
from .settings import settings

# VISCA preset recall: 81 01 04 3F 02 pp FF
# pp is preset number. Verify preset numbering on the target POE20X firmware.
def recall_preset(preset: int) -> None:
    if not 0 <= preset <= 255:
        raise ValueError("preset must be 0..255")
    packet = bytes([0x81,0x01,0x04,0x3F,0x02,preset & 0xFF,0xFF])
    sock_type = socket.SOCK_DGRAM if settings.camera_visca_transport.lower() == "udp" else socket.SOCK_STREAM
    with socket.socket(socket.AF_INET, sock_type) as s:
        s.settimeout(2)
        if sock_type == socket.SOCK_STREAM:
            s.connect((settings.camera_host, settings.camera_visca_port))
            s.sendall(packet)
        else:
            s.sendto(packet, (settings.camera_host, settings.camera_visca_port))
