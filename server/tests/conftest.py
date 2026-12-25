from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from softkey import SoftKey

from rawmote.app import Rawmote
from rawmote.settings import Settings

ORIGIN = "https://home.example.ts.net:8420"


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
def rawmote(settings: Settings) -> Rawmote:
    return Rawmote(settings)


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
