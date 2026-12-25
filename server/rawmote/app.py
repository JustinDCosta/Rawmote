"""Puts the parts together and runs the web server."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

import uvicorn

from . import __version__, web
from .auth import Auth
from .live import Live
from .plugs import Driver, Plugs
from .settings import Settings
from .smartlife import SmartLife
from .store import Store

log = logging.getLogger("rawmote")


class Rawmote:
    def __init__(self, settings: Settings, *, plug_driver: Driver | None = None):
        self.settings = settings
        self.store = Store(settings.data_dir / "rawmote.db")
        self.live = Live()
        self.auth = Auth(self.store, settings)
        self.plugs = Plugs(self.store, self.live.changed, plug_driver)
        self.smart_life = SmartLife()
        self.live.snapshot = self.snapshot
        self._background: set[asyncio.Task[Any]] = set()

    def background(self, work: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        task = asyncio.create_task(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task

    def snapshot(self) -> dict[str, Any]:
        return {
            "version": __version__,
            "plugs": [self.plugs.view(row) for row in self.plugs.all()],
        }

    def join_link(self, minutes: float) -> str:
        """A one-time link that lets a new phone register its fingerprint."""
        return f"{self.settings.origin}/#/join/{self.auth.new_code('phone', minutes)}"

    async def serve(self) -> None:
        if not self.auth.passkeys():
            log.info("No phone is registered yet. Open this link on yours: %s", self.join_link(minutes=60))
        self.background(self.plugs.poll(lambda: self.live.someone_is_looking))
        config = uvicorn.Config(
            web.build(self),
            *self.settings.web_bind,
            log_config=None,
            access_log=False,
            ws_ping_interval=10,
            ws_ping_timeout=10,
            proxy_headers=True,
            forwarded_allow_ips="127.0.0.1",
        )
        log.info("App on http://%s:%s", *self.settings.web_bind)
        await uvicorn.Server(config).serve()
