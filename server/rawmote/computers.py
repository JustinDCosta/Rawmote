"""The computers at home: who is connected, what state they are in, and asking them to do things."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from typing import Any

from .auth import digest
from .store import Store
from .wake import normalise_mac

log = logging.getLogger(__name__)


class NotConnected(Exception):
    """The computer is off, asleep or out of reach."""


class Refused(Exception):
    """The computer answered, but could not do it. The message is safe to show."""


class Link:
    """One connected computer."""

    def __init__(self, computer_id: str, send: Callable[[dict[str, Any]], Awaitable[None]]):
        self.computer_id = computer_id
        self.session = "unknown"
        self.battery: dict[str, Any] | None = None
        self._send = send
        self._waiting: dict[str, asyncio.Future[dict[str, Any]]] = {}

    async def ask(self, do: str, *, timeout: float = 15, **details: Any) -> dict[str, Any]:
        """Send a request and wait for its answer."""
        ask_id = secrets.token_hex(6)
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._waiting[ask_id] = future
        try:
            await self._send({"id": ask_id, "do": do, **details})
            answer = await asyncio.wait_for(future, timeout)
        except TimeoutError:
            raise Refused("The computer did not answer in time.") from None
        except (RuntimeError, OSError) as error:  # the socket closed under us
            raise NotConnected from error
        finally:
            self._waiting.pop(ask_id, None)
        if not answer.get("ok"):
            raise Refused(answer.get("error") or "The computer could not do that.")
        return answer

    def answer(self, message: dict[str, Any]) -> None:
        future = self._waiting.get(message.get("id", ""))
        if future and not future.done():
            future.set_result(message)

    def drop(self) -> None:
        for future in self._waiting.values():
            if not future.done():
                future.set_exception(NotConnected())


class Computers:
    def __init__(self, store: Store, changed: Callable[[], None]):
        self.store = store
        self.changed = changed
        self.links: dict[str, Link] = {}
        self.on_connect: list[Callable[[str], Awaitable[None]]] = []
        self.on_disconnect: list[Callable[[str], None]] = []

    # Rows -------------------------------------------------------------------

    def all(self) -> list[dict[str, Any]]:
        return self.store.all("SELECT * FROM computers ORDER BY created_at")

    def get(self, computer_id: str) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM computers WHERE id = ?", computer_id)
        if not row:
            raise KeyError(computer_id)
        return row

    def by_token(self, token: str) -> dict[str, Any] | None:
        return self.store.one("SELECT * FROM computers WHERE token_hash = ?", digest(token))

    def add(self, name: str, macs: list[str]) -> tuple[str, str]:
        """Register a computer. Returns its id and the token it signs in with."""
        computer_id, token = secrets.token_hex(8), secrets.token_urlsafe(32)
        now = time.time()
        self.store.insert(
            "computers",
            id=computer_id,
            name=name,
            token_hash=digest(token),
            macs=json.dumps([normalise_mac(mac) for mac in macs]),
            changed_at=now,
            created_at=now,
        )
        self.changed()
        return computer_id, token

    def remove(self, computer_id: str) -> None:
        self.store.run("DELETE FROM computers WHERE id = ?", computer_id)
        link = self.links.pop(computer_id, None)
        if link:
            link.drop()
        self.changed()

    # Links ------------------------------------------------------------------

    def is_connected(self, computer_id: str) -> bool:
        return computer_id in self.links

    def link(self, computer_id: str) -> Link:
        try:
            return self.links[computer_id]
        except KeyError:
            raise NotConnected from None

    async def attach(self, link: Link) -> None:
        previous = self.links.get(link.computer_id)
        if previous:
            previous.drop()
        self.links[link.computer_id] = link
        self.store.update("computers", link.computer_id, down_reason=None, changed_at=time.time())
        self.changed()
        for listener in self.on_connect:
            await listener(link.computer_id)

    def detach(self, link: Link) -> None:
        link.drop()
        if self.links.get(link.computer_id) is link:
            del self.links[link.computer_id]
            self.store.update("computers", link.computer_id, changed_at=time.time())
            self.changed()
            for listener in self.on_disconnect:
                listener(link.computer_id)

    def heard(self, link: Link, message: dict[str, Any]) -> None:
        """Handle a message the computer sent by itself or as an answer."""
        kind = message.get("type")
        if kind == "answer":
            link.answer(message)
            return
        if kind == "hello":
            info = {key: message.get(key) for key in ("version", "os", "power", "unlock")}
            values: dict[str, Any] = {"info": json.dumps(info)}
            if message.get("macs"):
                values["macs"] = json.dumps([normalise_mac(mac) for mac in message["macs"]])
            self.store.update("computers", link.computer_id, **values)
        if kind == "down":
            # Said just before it goes, so a lost link can be told apart from sleep.
            self.store.update("computers", link.computer_id, down_reason=message.get("reason"))
        if message.get("session") and message["session"] != link.session:
            link.session = message["session"]
            self.store.update("computers", link.computer_id, changed_at=time.time())
        if "battery" in message:
            link.battery = message["battery"]
            self.store.put(f"battery:{link.computer_id}", link.battery)
        self.changed()

    async def until(self, computer_id: str, *, connected: bool, seconds: float, unless: asyncio.Event | None = None) -> bool:
        """Wait for a computer to connect or to go. Returns False when time runs out or `unless` happens."""
        deadline = time.monotonic() + seconds
        while self.is_connected(computer_id) != connected:
            if time.monotonic() >= deadline or (unless and unless.is_set()):
                return False
            await asyncio.sleep(0.2)
        return True

    async def tell(self, computer_id: str, do: str, **details: Any) -> None:
        """Pass something on that is not worth failing for."""
        try:
            await self.link(computer_id).ask(do, timeout=10, **details)
        except (NotConnected, Refused) as error:
            log.info("%s: %r", do, error)

    async def objected(self, computer_id: str, text: str, seconds: float) -> bool:
        """Show a countdown on the computer itself. True if someone there cancels it."""
        try:
            answer = await self.link(computer_id).ask("countdown", text=text, seconds=seconds, timeout=seconds + 15)
            return bool(answer.get("cancelled"))
        except (NotConnected, Refused):
            return False

    # What the app sees --------------------------------------------------------

    def state(self, row: dict[str, Any]) -> str:
        link = self.links.get(row["id"])
        if link:
            return {"unlocked": "on", "locked": "locked", "signin": "signin"}.get(link.session, "on")
        return {"sleep": "asleep", "hibernate": "off", "shutdown": "off"}.get(row["down_reason"] or "", "lost")

    def view(self, row: dict[str, Any]) -> dict[str, Any]:
        link = self.links.get(row["id"])
        info = json.loads(row["info"])
        return {
            "id": row["id"],
            "name": row["name"],
            "state": self.state(row),
            "since": row["changed_at"],
            "battery": link.battery if link else self.store.get(f"battery:{row['id']}"),
            "plugId": row["plug_id"],
            "cutPlug": bool(row["cut_plug"]),
            "followPlug": bool(row["follow_plug"]),
            "forceLocked": bool(row["force_locked"]),
            "os": info.get("os"),
            "version": info.get("version"),
            "power": info.get("power"),
            "unlock": info.get("unlock"),
            "macs": json.loads(row["macs"]),
        }
