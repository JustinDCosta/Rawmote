"""The widget for the home screen of an Android phone.

It is a small app of its own, and nobody updates it along with this server. So it is told what to show
in finished words, and only sends back which button was tapped. Its key opens nothing else.
"""

from __future__ import annotations

import asyncio
from functools import cached_property
from typing import TYPE_CHECKING, Any

from cryptography import x509
from cryptography.hazmat.primitives import serialization

from . import apk, certificates
from .computers import Refused

if TYPE_CHECKING:
    from .app import Rawmote

STATES = {"on": "On", "locked": "Locked", "signin": "Signed out", "asleep": "Asleep", "off": "Off", "lost": "Not connected"}
LEAVING = {"sleep": "Going to sleep", "shutdown": "Shutting down", "restart": "Restarting"}
UP = ("on", "locked", "signin")


class Widget:
    LOOK_AGAIN = 4  # seconds, for as long as something is going on

    def __init__(self, rawmote: Rawmote):
        self.rawmote = rawmote

    @cached_property
    def package(self) -> bytes:
        """The app for Android. Every version needs the same signature, or Android refuses to update it."""
        settings = self.rawmote.settings
        cert_file, key_file = certificates.own(settings.data_dir, "widget")
        key = serialization.load_pem_private_key(key_file.read_bytes(), password=None)
        return apk.sign(settings.widget.read_bytes(), key, x509.load_pem_x509_certificate(cert_file.read_bytes()))

    def view(self, *, just_tapped: bool = False) -> dict[str, Any]:
        state = self.rawmote.snapshot()
        plugs = {plug["id"]: plug for plug in state["plugs"]}
        # Some things, such as a lock screen, only show a moment after the tap.
        moving = just_tapped or any(_is_moving(computer) for computer in state["computers"])
        return {
            "computers": [_view(computer, plugs.get(computer["plugId"])) for computer in state["computers"]],
            "lookAgain": self.LOOK_AGAIN if moving else 0,
        }

    async def tap(self, computer_id: str, button: str, *, force: bool = False) -> None:
        rawmote = self.rawmote
        row = rawmote.computers.get(computer_id)
        if button == "lock":
            await rawmote.lock(computer_id)
        elif button in ("plug-on", "plug-off"):
            computer = rawmote.computers.view(row)
            if not row["plug_id"]:
                raise KeyError(computer_id)
            if button == "plug-off" and computer["state"] in UP and not computer["battery"]:
                raise Refused(f"{row['name']} is on and has no battery.")
            await rawmote.switch_plug(row["plug_id"], button == "plug-on")
        else:
            work = rawmote.turn_on(computer_id) if button == "up" else await rawmote.turn_off(computer_id, button, force=force)
            rawmote.background(rawmote.report(computer_id, work))
            await asyncio.sleep(0)  # lets it begin, so that the answer already shows it


def _view(computer: dict[str, Any], plug: dict[str, Any] | None) -> dict[str, Any]:
    state, power, busy = computer["state"], computer["power"] or {}, _is_busy(computer)
    waiting = state in ("locked", "signin")
    return {
        "id": computer["id"],
        "name": computer["name"],
        "text": _describe(computer),
        "on": state in UP,
        "busy": busy,
        "locked": waiting,
        "canUnlock": waiting and bool(computer["unlock"]) and not busy,
        "canLock": state == "on" and not busy,
        "canSleep": power.get("sleep") != "none",
        "plug": bool(plug["on"]) if plug else None,
    }


def _describe(computer: dict[str, Any]) -> str:
    state, job, watch, battery = computer["state"], computer["job"], computer["watch"], computer["battery"]
    if job and job["error"]:
        return "Needs you"
    if _is_busy(computer):
        if job and job["kind"] == "up":
            return "Turning on"
        return LEAVING[job["action"] if job else watch["thenDo"]]
    if state in UP and watch:
        return f"{STATES[state]}, watching"
    return f"{STATES[state]}, {battery['percent']} %" if state in UP and battery else STATES[state]


def _is_moving(computer: dict[str, Any]) -> bool:
    job, watch = computer["job"], computer["watch"]
    return bool(job and not job["error"]) or bool(watch and watch["status"] == "leaving")


def _is_busy(computer: dict[str, Any]) -> bool:
    """Waiting for the plug to go off is not a reason to wait with turning the computer on again."""
    job = computer["job"]
    return _is_moving(computer) and not (job and job["kind"] == "down" and job["step"] == "plug")
