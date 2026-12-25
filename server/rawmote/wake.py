"""Wake-on-LAN."""

from __future__ import annotations

import re
import socket

PORTS = (9, 7)


def normalise_mac(mac: str) -> str:
    digits = re.sub(r"[^0-9a-fA-F]", "", mac).lower()
    if len(digits) != 12:
        raise ValueError(f"{mac!r} is not a network card address")
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


def magic_packet(mac: str) -> bytes:
    return b"\xff" * 6 + bytes.fromhex(normalise_mac(mac).replace(":", "")) * 16


def send(macs: list[str], broadcast: str) -> None:
    """Send the wake signal for every card. A sleeping card only hears broadcasts."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for mac in macs:
            packet = magic_packet(mac)
            for port in PORTS:
                sock.sendto(packet, (broadcast, port))
