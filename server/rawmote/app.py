"""Puts the parts together and runs the two web servers."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Coroutine
from typing import Any

import uvicorn

from . import __version__, google, link, web
from .auth import Auth
from .computers import Computers
from .follow import Followers
from .google import GoogleHome
from .judge import Judge
from .live import Live
from .plugs import Driver, Plugs
from .power import Power
from .push import Push
from .services import Services
from .settings import Settings
from .smartlife import SmartLife
from .store import Store
from .watch import Watches
from .widget import Widget

log = logging.getLogger("rawmote")


class Rawmote:
    def __init__(self, settings: Settings, *, plug_driver: Driver | None = None):
        self.settings = settings
        self.store = Store(settings.data_dir / "rawmote.db")
        self.certificate = link.certificate(settings.data_dir, settings.link_address)
        self.live = Live()
        self.auth = Auth(self.store, settings)
        self.push = Push(self.store, settings.push_contact)
        self.computers = Computers(self.store, self.live.changed)
        self.plugs = Plugs(self.store, self.live.changed, plug_driver)
        self.power = Power(self.computers, self.plugs, settings.broadcast, self.live.changed)
        self.services = Services(self.store, settings.bridge_url)
        self.judge = Judge(self.services)
        self.smart_life = SmartLife()
        self.watches = Watches(
            self.store, self.computers, self.power, self.judge, self.push, settings.data_dir / "shots", self.live.changed
        )
        self.live.snapshot = self.snapshot
        self.power.on_ready = self._tell_it_is_up
        self.computers.on_connect += [self.watches.reconnected, self.power.came_up]
        self.computers.on_disconnect.append(self.power.went_down)
        self.followers = Followers(self)
        self.google = GoogleHome(self)
        self.widget = Widget(self)
        self._background: set[asyncio.Task[Any]] = set()

    def background(self, work: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        task = asyncio.create_task(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task

    # Turning computers on and off, for everything that may do so -------------------

    def turn_on(self, computer_id: str) -> asyncio.Future[bool]:
        self.computers.get(computer_id)
        return self.power.start(computer_id, self.power.up(computer_id))

    async def turn_off(
        self, computer_id: str, action: str, *, cut_plug: bool | None = None, force: bool = False, unattended: bool = False
    ) -> asyncio.Future[bool]:
        """Start powering down. `unattended` means that nobody can be asked about a locked screen."""
        self.computers.link(computer_id)
        computer = self.computers.get(computer_id)
        watch = self.watches.active(computer_id)
        if watch and action != "restart":
            await self.watches.stop(watch["id"], "Stopped watching: powered down by hand")
        if unattended and computer["force_locked"] and self.computers.state(computer) == "locked":
            force = True
        cut = bool(computer["cut_plug"]) if cut_plug is None else cut_plug
        return self.power.start(computer_id, self.power.down(computer_id, action, cut_plug=cut, force=force))

    async def lock(self, computer_id: str) -> None:
        await self.computers.link(computer_id).ask("lock")
        self.store.log("lock", f"{self.computers.get(computer_id)['name']} locked", computer_id)

    async def switch_plug(self, plug_id: str, on: bool) -> None:
        kept = on and self.power.counting_down and not self.plugs.known_off(plug_id)
        await self.plugs.switch(plug_id, on, by="hand")
        self.store.log("plug", f"{self.plugs.get(plug_id)['name']} {'stays on' if kept else 'switched on' if on else 'switched off'}")

    async def report(self, computer_id: str, work: asyncio.Future[bool]) -> None:
        """Whoever did not use the app does not see what went wrong, so tell their phone."""
        await asyncio.wait({work})
        problem = (self.power.jobs.get(computer_id) or {}).get("error")
        if problem and not work.cancelled() and not work.result() and not self.live.someone_is_looking:
            await self.push.send(f"{self.computers.get(computer_id)['name']} needs you", problem, tag=f"problem-{computer_id}")

    # What the app sees ---------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        return {
            "version": __version__,
            "computers": [
                {**self.computers.view(row), "job": self.power.jobs.get(row["id"]), "watch": self.watches.view(row["id"])}
                for row in self.computers.all()
            ],
            "plugs": [self.plugs.view(row) for row in self.plugs.all()],
            "services": [self.services.view(service) for service in self.services.all()],
        }

    def install_command(self, minutes: float) -> str:
        """The line to paste into PowerShell on a computer that should be added."""
        code = self.auth.new_code("computer", minutes)
        script = '"$env:TEMP\\rawmote.ps1"'
        return (
            f'curl.exe -fsSk --pinnedpubkey "sha256//{self.certificate.key_pin}" {self.settings.link_url}/install/{code} -o {script}; '
            f"if ($?) {{ powershell -ExecutionPolicy Bypass -File {script} }}"
        )

    def join_link(self, minutes: float) -> str:
        """A one-time link that lets a new phone register its fingerprint."""
        return f"{self.settings.origin}/#/join/{self.auth.new_code('phone', minutes)}"

    def _plug_pause(self) -> float:
        """Seconds between two looks at the plugs. Some things have to notice quickly that one was switched."""
        if self.power.counting_down:
            return 3
        if self.followers.exist():
            return 5
        return 10 if self.live.someone_is_looking else 60

    async def _tell_it_is_up(self, computer: dict[str, Any]) -> None:
        if self.live.someone_is_looking:
            return
        title, tag = f"{computer['name']} is on", f"up-{computer['id']}"
        if self.computers.view(computer)["unlock"]:
            await self.push.send(title, "Tap to unlock it with your fingerprint.", tag=tag, unlock=computer["id"])
        else:
            await self.push.send(title, "It is ready.", tag=tag)

    async def serve(self) -> None:
        if not self.auth.passkeys():
            log.info("No phone is registered yet. Open this link on yours: %s", self.join_link(minutes=60))
        self.watches.resume()
        self.background(self.plugs.poll(self._plug_pause))
        shared: dict[str, Any] = {"log_config": None, "access_log": False, "ws_ping_interval": 10, "ws_ping_timeout": 10}
        phone_side = uvicorn.Server(
            uvicorn.Config(web.build(self), *self.settings.web_bind, proxy_headers=True, forwarded_allow_ips="127.0.0.1", **shared)
        )
        computer_side = uvicorn.Server(
            uvicorn.Config(
                link.build(self),
                *self.settings.link_bind,
                ssl_certfile=self.certificate.cert_file,
                ssl_keyfile=self.certificate.key_file,
                ws_max_size=32 * 1024 * 1024,
                **shared,
            )
        )
        sides = [phone_side, computer_side]
        log.info("App on http://%s:%s, computers connect to %s", *self.settings.web_bind, self.settings.link_url)
        if self.settings.public_url:
            config = uvicorn.Config(google.build(self), *self.settings.public_bind, limit_concurrency=32, **shared)
            sides.append(uvicorn.Server(config))
            log.info("Google Home on http://%s:%s, reachable as %s", *self.settings.public_bind, self.settings.public_url)
        servers = [asyncio.create_task(side.serve()) for side in sides]
        # Any of them ending (Ctrl+C, a taken port) ends all.
        await asyncio.wait(servers, return_when=asyncio.FIRST_COMPLETED)
        for side in sides:
            side.should_exit = True
        await asyncio.gather(*servers)
        for task in tuple(self._background):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
