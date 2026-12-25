"""Tuya-based Wi-Fi plugs (LSC Smart Connect and friends), controlled over the home network."""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections.abc import Callable
from typing import Any, Literal, Protocol

from .store import Store

log = logging.getLogger(__name__)

SWITCH, POWER = "1", "19"  # data points used by Tuya sockets; power comes in tenths of a watt

# Who switched a plug: a power job of ours, a person in the app, or anything else, such as the button on it.
By = Literal["job", "hand", "elsewhere"]


class PlugError(Exception):
    """The plug did not do as told. The message is safe to show."""


class Driver(Protocol):
    def read(self, plug: dict[str, Any]) -> dict[str, Any]: ...
    def write(self, plug: dict[str, Any], on: bool) -> None: ...
    def locate(self, device_id: str) -> tuple[str, str] | None: ...


class TuyaDriver:
    """Thin layer over tinytuya. Every call opens and closes its own connection."""

    def _device(self, plug: dict[str, Any]):
        import tinytuya

        device = tinytuya.OutletDevice(
            plug["device_id"],
            address=plug["address"],
            local_key=plug["local_key"],
            version=float(plug["version"] or 3.3),
            connection_timeout=4,
            connection_retry_limit=1,
        )
        return device

    @staticmethod
    def _checked(answer: Any) -> dict[str, Any]:
        if isinstance(answer, dict) and answer.get("Error"):
            code = str(answer.get("Err", ""))
            if code == "914":
                raise PlugError("The plug's key is wrong. It changes when the plug is paired again.")
            raise PlugError("The plug is not answering.")
        return answer or {}

    def read(self, plug: dict[str, Any]) -> dict[str, Any]:
        points = self._checked(self._device(plug).status()).get("dps")
        if not points or SWITCH not in points:
            raise PlugError("The plug answered with something unexpected.")
        return points

    def write(self, plug: dict[str, Any], on: bool) -> None:
        self._checked(self._device(plug).set_value(SWITCH, on))

    def locate(self, device_id: str) -> tuple[str, str] | None:
        import tinytuya

        found = tinytuya.find_device(device_id)
        return (found["ip"], str(found["version"])) if found.get("ip") else None


class Plugs:
    SETTLES = 5  # seconds in which a plug may still report how it was before we switched it

    def __init__(self, store: Store, changed: Callable[[], None], driver: Driver | None = None):
        self.store = store
        self.changed = changed
        self.driver = driver or TuyaDriver()
        self.readings: dict[str, dict[str, Any]] = {}
        self.on_switched: list[Callable[[str, bool, By], None]] = []
        self._locks: dict[str, asyncio.Lock] = {}
        self._told: dict[str, tuple[bool, float]] = {}  # what we told a plug last, and when

    def all(self) -> list[dict[str, Any]]:
        return self.store.all("SELECT * FROM plugs ORDER BY created_at")

    def get(self, plug_id: str) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM plugs WHERE id = ?", plug_id)
        if not row:
            raise KeyError(plug_id)
        return row

    async def add(self, name: str, device_id: str, local_key: str, address: str = "", version: str = "") -> str:
        """Save a plug, but only once it has really answered."""
        plug = {"device_id": device_id, "local_key": local_key, "address": address, "version": version}
        points = await self._talk(plug, self.driver.read)
        known = self.store.one("SELECT id FROM plugs WHERE device_id = ?", device_id)
        plug_id = known["id"] if known else secrets.token_hex(8)
        if known:
            self.store.update("plugs", plug_id, name=name, **plug)
        else:
            self.store.insert("plugs", id=plug_id, name=name, created_at=time.time(), **plug)
        self._note(plug_id, points)
        return plug_id

    def remove(self, plug_id: str) -> None:
        self.store.run("DELETE FROM plugs WHERE id = ?", plug_id)
        self.readings.pop(plug_id, None)
        self.changed()

    async def refresh(self, plug_id: str) -> dict[str, Any]:
        async with self._lock(plug_id):
            plug = self.get(plug_id)
            before = self.readings.get(plug_id, {}).get("on")
            try:
                points = await self._talk(plug, self.driver.read)
                told, when = self._told.get(plug_id, (None, 0))
                if points[SWITCH] == told or time.monotonic() - when > self.SETTLES:
                    self._note(plug_id, points)
            except PlugError:
                self.readings[plug_id] = {"online": False, "on": None, "watts": None}
                self.changed()
                raise
            reading = self.readings[plug_id]
            # After an outage nobody can tell whether it was switched or just came back that way.
            if before is not None and reading["on"] != before:
                self._tell(plug_id, reading["on"], "elsewhere")
            return reading

    async def switch(self, plug_id: str, on: bool, *, by: By, unless: asyncio.Event | None = None) -> None:
        """Switch a plug, `unless` that was overtaken by events while an earlier request was still being served."""
        async with self._lock(plug_id):
            if unless and unless.is_set():
                return
            plug = self.get(plug_id)
            await self._talk(plug, lambda p: self.driver.write(p, on))
            self._told[plug_id] = (on, time.monotonic())
            self._note(plug_id, {SWITCH: on})
            self._tell(plug_id, on, by)

    async def is_on(self, plug_id: str) -> bool:
        return bool((await self.refresh(plug_id))["on"])

    def known_off(self, plug_id: str) -> bool:
        return self.readings.get(plug_id, {}).get("on") is False

    async def poll(self, pause: Callable[[], float]) -> None:
        """Keep readings fresh. `pause` says how many seconds may pass between two looks."""
        while True:
            for plug in self.all():
                try:
                    await self.refresh(plug["id"])
                except PlugError as error:
                    log.debug("plug %s: %s", plug["name"], error)
                except KeyError:
                    pass  # removed while we were looking
            waited = 0
            while waited < pause():
                await asyncio.sleep(1)
                waited += 1

    async def _talk(self, plug: dict[str, Any], action: Callable[[dict[str, Any]], Any]) -> Any:
        """Run a driver call; if the plug has moved to another address, find it and try again."""
        if plug.get("address"):
            try:
                return await asyncio.to_thread(action, plug)
            except PlugError as error:
                first_error = error
        else:
            first_error = PlugError("The plug is not on the home network. Is it plugged in?")
        found = await asyncio.to_thread(self.driver.locate, plug["device_id"])
        if not found or found == (plug.get("address"), plug.get("version")):
            raise first_error
        plug["address"], plug["version"] = found
        if plug.get("id"):
            self.store.update("plugs", plug["id"], address=found[0], version=found[1])
        return await asyncio.to_thread(action, plug)

    def _note(self, plug_id: str, points: dict[str, Any]) -> None:
        before = self.readings.get(plug_id)
        on = bool(points[SWITCH])
        watts = points.get(POWER)
        reading = {
            "online": True,
            "on": on,
            "watts": round(watts / 10, 1) if isinstance(watts, int | float) else (before or {}).get("watts") if on else None,
        }
        self.readings[plug_id] = reading
        if reading != before:
            self.changed()

    def _tell(self, plug_id: str, on: bool, by: By) -> None:
        for listener in self.on_switched:
            listener(plug_id, on, by)

    def _lock(self, plug_id: str) -> asyncio.Lock:
        return self._locks.setdefault(plug_id, asyncio.Lock())

    def view(self, row: dict[str, Any]) -> dict[str, Any]:
        reading = self.readings.get(row["id"], {"online": None, "on": None, "watts": None})
        return {"id": row["id"], "name": row["name"], **reading}
