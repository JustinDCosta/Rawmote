"""Everything the server reads from its environment."""

from __future__ import annotations

import fcntl
import os
import socket
import struct
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

SIOCGIFADDR = 0x8915
SIOCGIFBRDADDR = 0x8919


def lan_address() -> str:
    """The address this machine uses on the home network."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # picks a route, sends nothing
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def broadcast_for(address: str) -> str:
    """The broadcast address of the interface that owns `address`."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        for _, name in socket.if_nameindex():
            request = struct.pack("256s", name.encode()[:15])
            try:
                own = fcntl.ioctl(sock.fileno(), SIOCGIFADDR, request)[20:24]
                if socket.inet_ntoa(own) == address:
                    return socket.inet_ntoa(fcntl.ioctl(sock.fileno(), SIOCGIFBRDADDR, request)[20:24])
            except OSError:
                continue
    return "255.255.255.255"


def _bind(value: str) -> tuple[str, int]:
    host, _, port = value.rpartition(":")
    return host, int(port)


@dataclass(frozen=True)
class Settings:
    origin: str
    data_dir: Path
    web_dir: Path
    laptop_dir: Path
    widget: Path = Path("../widget/rawmote.apk")
    web_bind: tuple[str, int] = ("127.0.0.1", 8420)
    link_bind: tuple[str, int] = ("0.0.0.0", 8421)
    link_address: str = field(default_factory=lan_address)
    broadcast: str = ""
    bridge_url: str = "http://127.0.0.1:18473"
    push_contact: str = "mailto:admin@example.com"
    public_url: str = ""
    public_bind: tuple[str, int] = ("127.0.0.1", 8422)

    @property
    def rp_id(self) -> str:
        """The host name fingerprints are registered for."""
        return urlsplit(self.origin).hostname or "localhost"

    @property
    def link_url(self) -> str:
        return f"https://{self.link_address}:{self.link_bind[1]}"

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ.get
        address = env("RAWMOTE_LINK_ADDRESS") or lan_address()
        return cls(
            origin=env("RAWMOTE_ORIGIN", "http://localhost:8420").rstrip("/"),
            data_dir=Path(env("RAWMOTE_DATA", "./data")),
            web_dir=Path(env("RAWMOTE_WEB", "../web/dist")),
            laptop_dir=Path(env("RAWMOTE_LAPTOP", "../laptop/dist")),
            widget=Path(env("RAWMOTE_WIDGET", "../widget/rawmote.apk")),
            web_bind=_bind(env("RAWMOTE_WEB_BIND", "127.0.0.1:8420")),
            link_bind=_bind(env("RAWMOTE_LINK_BIND", "0.0.0.0:8421")),
            link_address=address,
            broadcast=env("RAWMOTE_BROADCAST") or broadcast_for(address),
            bridge_url=env("RAWMOTE_BRIDGE_URL", "http://127.0.0.1:18473").rstrip("/"),
            push_contact=env("RAWMOTE_PUSH_CONTACT", "mailto:admin@example.com"),
            public_url=env("RAWMOTE_PUBLIC_URL", "").rstrip("/"),
            public_bind=_bind(env("RAWMOTE_PUBLIC_BIND", "127.0.0.1:8422")),
        )
