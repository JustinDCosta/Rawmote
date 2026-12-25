from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from softkey import SoftKey

from rawmote.app import Rawmote
from rawmote.plugs import PlugError
from rawmote.settings import Settings

ORIGIN = "https://home.example.ts.net:8420"


class FakePlug:
    """Stands in for the Tuya driver."""

    def __init__(self) -> None:
        self.on = False
        self.reachable = True
        self.address = "192.168.1.50"
        self.history: list[bool] = []

    def read(self, plug: dict[str, Any]) -> dict[str, Any]:
        if not self.reachable or plug["address"] != self.address:
            raise PlugError("The plug is not answering.")
        return {"1": self.on, "19": 543 if self.on else 0}

    def write(self, plug: dict[str, Any], on: bool) -> None:
        self.read(plug)
        self.on = on
        self.history.append(on)

    def locate(self, device_id: str) -> tuple[str, str] | None:
        return (self.address, "3.3") if self.reachable else None


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    laptop, web = tmp_path / "laptop", tmp_path / "web"
    for folder in (laptop, web / "assets"):
        folder.mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>Rawmote</title>")
    (web / "assets" / "app.js").write_text("1")
    return Settings(
        origin=ORIGIN, data_dir=tmp_path / "data", web_dir=web, laptop_dir=laptop, link_address="192.168.1.10", broadcast="192.168.1.255"
    )


@pytest.fixture
def plug() -> FakePlug:
    return FakePlug()


@pytest.fixture
def rawmote(settings: Settings, plug: FakePlug) -> Rawmote:
    return Rawmote(settings, plug_driver=plug)


@pytest.fixture
def key() -> SoftKey:
    return SoftKey("home.example.ts.net", ORIGIN)


async def eventually(check, seconds: float = 4) -> None:
    """Wait until `check()` is true."""
    for _ in range(int(seconds / 0.02)):
        if check():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("it never happened")
