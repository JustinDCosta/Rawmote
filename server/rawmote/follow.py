"""Lets a computer go on and off with its plug.

Google Home, Smart Life, a timer or the button on the plug itself: whatever can switch the plug can
then switch the computer as well, without having heard of Rawmote.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from .plugs import By

if TYPE_CHECKING:
    from .app import Rawmote


class Followers:
    GRACE = 30  # seconds for somebody at the computer to object

    def __init__(self, rawmote: Rawmote):
        self.rawmote = rawmote
        self._tasks: dict[str, asyncio.Task[None]] = {}
        rawmote.plugs.on_switched.append(self._switched)

    def exist(self) -> bool:
        return bool(self.rawmote.store.one("SELECT 1 FROM computers WHERE follow_plug AND plug_id IS NOT NULL"))

    def _switched(self, plug_id: str, on: bool, by: By) -> None:
        for computer in self.rawmote.computers.all():
            if computer["plug_id"] != plug_id or not computer["follow_plug"]:
                continue
            overtaken = self._tasks.pop(computer["id"], None)
            if overtaken:
                overtaken.cancel()
            if by == "elsewhere":
                follow = self._go_up if on else self._go_down
                self._tasks[computer["id"]] = self.rawmote.background(follow(computer["id"]))

    async def _go_up(self, computer_id: str) -> None:
        if not self.rawmote.computers.is_connected(computer_id) and not self.rawmote.power.busy(computer_id):
            await self.rawmote.report(computer_id, self.rawmote.turn_on(computer_id))

    async def _go_down(self, computer_id: str) -> None:
        computers, power = self.rawmote.computers, self.rawmote.power
        computer = computers.get(computer_id)
        # Without a battery the power went with the plug, and there is nothing left to shut down.
        if not computers.is_connected(computer_id) or not computers.view(computer)["battery"] or power.busy(computer_id):
            return
        text = f"The plug was switched off, so this computer shuts down in {self.GRACE} seconds."
        try:
            if await computers.objected(computer_id, text, self.GRACE):
                self.rawmote.store.log("on", f"{computer['name']} kept on, without the plug", computer_id)
                return
        except asyncio.CancelledError:
            await computers.tell(computer_id, "countdown_over")
            raise
        if computers.is_connected(computer_id) and not power.busy(computer_id):
            await self.rawmote.report(computer_id, await self.rawmote.turn_off(computer_id, "shutdown", unattended=True))
