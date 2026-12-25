from __future__ import annotations

import asyncio
import base64
import io
from pathlib import Path
from typing import Any

import httpx
import pytest
from fakemodels import NUMBER, FakeModels
from PIL import Image
from softkey import SoftKey

from rawmote.app import Rawmote
from rawmote.computers import Link
from rawmote.plugs import PlugError, Plugs
from rawmote.power import Power
from rawmote.services import Services
from rawmote.settings import Settings
from rawmote.watch import Watches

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


class FakeComputer:
    """A laptop that answers what the agent would answer."""

    def __init__(self, rawmote: Rawmote, computer_id: str):
        self.rawmote = rawmote
        self.id = computer_id
        self.asked: list[dict[str, Any]] = []
        self.answers: dict[str, dict[str, Any]] = {"look": {"screens": [base64.b64encode(picture()).decode()]}}
        self.goes_down = True
        self.silent: set[str] = set()  # requests it takes its time with
        self.link: Link | None = None

    async def connect(self, session: str = "unlocked", battery: dict[str, Any] | None = None) -> None:
        self.link = Link(self.id, self._receive)
        self.rawmote.computers.heard(
            self.link, {"type": "hello", "version": "1.0.0", "os": "Windows 11", "session": session, "battery": battery}
        )
        await self.rawmote.computers.attach(self.link)

    def disconnect(self, reason: str | None = None) -> None:
        if reason:
            self.rawmote.computers.heard(self.link, {"type": "down", "reason": reason})
        self.rawmote.computers.detach(self.link)

    async def _receive(self, message: dict[str, Any]) -> None:
        self.asked.append(message)
        if message["do"] in self.silent:
            return
        answer = {"type": "answer", "id": message["id"], "ok": True, **self.answers.get(message["do"], {})}
        asyncio.get_running_loop().call_soon(self.rawmote.computers.heard, self.link, answer)
        if message["do"] in ("sleep", "shutdown") and self.goes_down:
            asyncio.get_running_loop().call_later(0.05, self.disconnect, message["do"])

    def was_asked(self, do: str) -> bool:
        return any(message["do"] == do for message in self.asked)


def picture(text: str = "", size: tuple[int, int] = (320, 200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "navy").save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    laptop, web = tmp_path / "laptop", tmp_path / "web"
    for folder in (laptop, web / "assets"):
        folder.mkdir(parents=True)
    (laptop / "RawmoteAgent.exe").write_bytes(b"agent")
    (laptop / "RawmoteUnlock.dll").write_bytes(b"unlock")
    (laptop / "uninstall.ps1").write_text("# uninstall")
    (laptop / "install.ps1").write_text("server=@SERVER@ pin=@PIN@ print=@FINGERPRINT@ code=@CODE@ exe=@HASH:RawmoteAgent.exe@")
    (web / "index.html").write_text("<!doctype html><title>Rawmote</title>")
    (web / "assets" / "app.js").write_text("1")
    return Settings(
        origin=ORIGIN,
        data_dir=tmp_path / "data",
        web_dir=web,
        laptop_dir=laptop,
        widget=tmp_path / "rawmote.apk",
        link_address="192.168.1.10",
        broadcast="192.168.1.255",
    )


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Real waits are minutes long. Tests keep their order, not their length."""
    for owner, values in {
        Power: {
            "PLUG_SETTLES": 0.01,
            "SIGNAL_EVERY": 0.05,
            "GIVE_UP_WAKING": 0.6,
            "GIVE_UP_LEAVING": 0.6,
            "BEFORE_CUTTING": 0.1,
            "BEFORE_CUTTING_BARE": 0.4,
        },
        Watches: {"SECOND_LOOK": 0.05, "GRACE": 0.3, "CONNECTING": 0.2},
        Plugs: {"SETTLES": 0},
    }.items():
        for name, value in values.items():
            monkeypatch.setattr(owner, name, value)


@pytest.fixture
def plug() -> FakePlug:
    return FakePlug()


@pytest.fixture
def rawmote(settings: Settings, plug: FakePlug) -> Rawmote:
    app = Rawmote(settings, plug_driver=plug)
    app.sent = []
    app.power.send_signal = lambda macs, broadcast: app.sent.append((tuple(macs), broadcast))

    async def note(title: str, body: str, **extra: Any) -> None:
        app.notes.append({"title": title, "body": body, **extra})

    app.notes = []
    app.push.send = note
    return app


@pytest.fixture
def models(monkeypatch: pytest.MonkeyPatch) -> FakeModels:
    monkeypatch.setattr("rawmote.services.secrets.randbelow", lambda _: int(NUMBER) - 1000)
    return FakeModels()


@pytest.fixture
def services(rawmote: Rawmote, models: FakeModels) -> Services:
    """The list of services, with everything on the internet replaced by `models`."""
    rawmote.services._transport = httpx.MockTransport(models)
    return rawmote.services


@pytest.fixture
def computer(rawmote: Rawmote) -> FakeComputer:
    computer_id, _ = rawmote.computers.add("Workbench", ["02-4A-6F-10-9C-3E"])
    return FakeComputer(rawmote, computer_id)


@pytest.fixture
async def plugged(rawmote: Rawmote, computer: FakeComputer) -> str:
    """The computer's charger hangs on the plug."""
    plug_id = await rawmote.plugs.add("Desk plug", "bf0123456789abcdef", "0123456789abcdef", "192.168.1.50", "3.3")
    rawmote.store.update("computers", computer.id, plug_id=plug_id)
    return plug_id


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
