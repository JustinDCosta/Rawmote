"""Turning computers on and off, with the plug in the right order."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from . import wake
from .computers import Computers, NotConnected, Refused
from .plugs import By, PlugError, Plugs

log = logging.getLogger(__name__)

DOWN_ACTIONS = {"sleep": "went to sleep", "shutdown": "shut down", "restart": "is restarting"}


class Power:
    # Seconds. A charger needs a moment before a network card can hear anything.
    PLUG_SETTLES = 4
    SIGNAL_EVERY = 4
    GIVE_UP_WAKING = 150
    GIVE_UP_LEAVING = 90
    BEFORE_CUTTING = 20
    # Without a battery, a power cut hits whatever Windows is still finishing, such as updates.
    BEFORE_CUTTING_BARE = 90

    def __init__(
        self,
        computers: Computers,
        plugs: Plugs,
        broadcast: str,
        changed: Callable[[], None],
        send_signal: Callable[[list[str], str], None] = wake.send,
    ):
        self.computers = computers
        self.plugs = plugs
        self.broadcast = broadcast
        self.changed = changed
        self.send_signal = send_signal
        self.jobs: dict[str, dict[str, Any]] = {}
        self.on_ready: Callable[[dict[str, Any]], Awaitable[None]] | None = None
        self._tasks: dict[str, asyncio.Future[bool]] = {}
        self._decided: dict[str, asyncio.Event] = {}
        plugs.on_switched.append(self._plug_switched)

    def start(self, computer_id: str, work: Awaitable[bool]) -> asyncio.Future[bool]:
        """Run a power job in the background. A new one replaces the old one."""
        running = self._tasks.get(computer_id)
        if running:
            running.cancel()
        task = self._tasks[computer_id] = asyncio.ensure_future(work)
        return task

    def busy(self, computer_id: str) -> bool:
        job = self.jobs.get(computer_id)
        return bool(job and not job["error"])

    def is_going_up(self, computer_id: str) -> bool:
        return self.busy(computer_id) and self.jobs[computer_id]["kind"] == "up"

    def _job(self, computer_id: str, **values: Any) -> None:
        self.jobs[computer_id] = {**self.jobs.get(computer_id, {}), **values}
        self.changed()

    def _done(self, computer_id: str) -> None:
        self.jobs.pop(computer_id, None)
        self.changed()

    def _about_to_cut(self) -> list[tuple[str, dict[str, Any]]]:
        """Jobs that are counting down to cutting a plug, or that could not cut it."""
        return [(computer_id, job) for computer_id, job in self.jobs.items() if job["kind"] == "down" and job["step"] == "plug"]

    @property
    def counting_down(self) -> bool:
        return any(not job["error"] for _, job in self._about_to_cut())

    def _plug_switched(self, plug_id: str, on: bool, by: By) -> None:
        """Whoever switches a plug has decided about it, so no countdown may do so afterwards."""
        if by == "job":
            return
        for computer_id, job in self._about_to_cut():
            if self.computers.get(computer_id)["plug_id"] != plug_id:
                continue
            if job["error"]:
                self._done(computer_id)
            else:
                self._decided[computer_id].set()

    def dismiss(self, computer_id: str) -> None:
        if not self.busy(computer_id):
            self._done(computer_id)

    async def up(self, computer_id: str) -> bool:
        """Plug on, wake signal until it answers. Returns whether it came up."""
        computer = self.computers.get(computer_id)
        name, macs = computer["name"], json.loads(computer["macs"])
        self.jobs[computer_id] = {"kind": "up", "step": "plug", "startedAt": time.time(), "error": None, "note": None}
        self.changed()
        if computer["plug_id"]:
            try:
                if not await self.plugs.is_on(computer["plug_id"]):
                    await self.plugs.switch(computer["plug_id"], True, by="job")
                    await asyncio.sleep(self.PLUG_SETTLES)
            except PlugError as error:
                self._job(computer_id, note=f"{error} Trying the wake signal anyway.")
        self._job(computer_id, step="signal")
        deadline = time.monotonic() + self.GIVE_UP_WAKING
        while not self.computers.is_connected(computer_id):
            if time.monotonic() > deadline:
                self._job(computer_id, error=f"{name} did not wake up.")
                self.computers.store.log("problem", f"{name} did not answer the wake signal", computer_id)
                return False
            try:
                self.send_signal(macs, self.broadcast)
            except OSError as error:
                log.warning("wake signal failed: %s", error)
            await self.computers.until(computer_id, connected=True, seconds=self.SIGNAL_EVERY)
        self._done(computer_id)
        return await self._is_up(computer_id)

    async def _is_up(self, computer_id: str) -> bool:
        computer = self.computers.get(computer_id)
        self.computers.store.log("on", f"{computer['name']} is on", computer_id)
        if self.on_ready:
            await self.on_ready(computer)
        return True

    # A computer can still get there after its job was given up on.

    async def came_up(self, computer_id: str) -> None:
        job = self.jobs.get(computer_id)
        if not job or not job["error"]:
            return
        if job["kind"] == "up" or job["step"] == "returning":
            self._done(computer_id)
            self.start(computer_id, self._is_up(computer_id))
        elif job["step"] == "plug":
            self._done(computer_id)  # the plug could not be switched off, which is just as well now

    def went_down(self, computer_id: str) -> None:
        job = self.jobs.get(computer_id)
        if job and job["error"] and job["kind"] == "down" and job["step"] in ("asking", "leaving"):
            self._done(computer_id)

    async def down(self, computer_id: str, action: str, *, cut_plug: bool, force: bool = False) -> bool:
        """Sleep, shut down or restart; cut the plug only once the computer is really gone."""
        computer = self.computers.get(computer_id)
        name = computer["name"]
        self.jobs[computer_id] = {"kind": "down", "action": action, "step": "asking", "startedAt": time.time(), "error": None, "note": None}
        self.changed()
        try:
            await self.computers.link(computer_id).ask(action, force=force)
        except NotConnected:
            pass  # it can be gone before its answer gets out
        except Refused as error:
            self._job(computer_id, error=str(error), canForce=action != "sleep")
            return False
        self._job(computer_id, step="leaving")
        if not await self.computers.until(computer_id, connected=False, seconds=self.GIVE_UP_LEAVING):
            self._job(computer_id, error=f"An open program is keeping {name} from going down.", canForce=action != "sleep")
            self.computers.store.log("problem", f"{name} would not go down", computer_id)
            return False
        self.computers.store.log("off", f"{name} {DOWN_ACTIONS[action]}", computer_id)
        if action == "restart":
            self._job(computer_id, step="returning")
            if not await self.computers.until(computer_id, connected=True, seconds=self.GIVE_UP_WAKING):
                self._job(computer_id, error=f"{name} has not come back yet.")
                return False
        elif cut_plug and computer["plug_id"] and not await self._plug_is_off(computer["plug_id"]):
            wait = self.BEFORE_CUTTING if self.computers.view(computer)["battery"] else self.BEFORE_CUTTING_BARE
            decided = self._decided[computer_id] = asyncio.Event()
            self._job(computer_id, step="plug", until=time.time() + wait)
            if await self.computers.until(computer_id, connected=True, seconds=wait, unless=decided):
                self.computers.store.log("on", f"{name} came straight back on, so the plug stays on", computer_id)
                self._done(computer_id)
                return False
            try:
                await self.plugs.switch(computer["plug_id"], False, by="job", unless=decided)
                if not decided.is_set():
                    self.computers.store.log("plug", f"{self.plugs.get(computer['plug_id'])['name']} switched off", computer_id)
            except PlugError as error:
                self._job(computer_id, error=f"{name} is down, but the plug is still on. {error}")
                return False
        self._done(computer_id)
        return True

    async def _plug_is_off(self, plug_id: str) -> bool:
        """Asks the plug itself, because the last reading can be a minute old."""
        try:
            return not await self.plugs.is_on(plug_id)
        except PlugError:
            return False
