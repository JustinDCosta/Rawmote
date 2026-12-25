"""Keeps every open app in step with what is going on."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from fastapi import WebSocket

SETTLE = 0.05  # several changes in a row become one message


class Live:
    def __init__(self) -> None:
        self.snapshot: Callable[[], dict[str, Any]] = dict
        self._clients: set[WebSocket] = set()
        self._pending: asyncio.Task[None] | None = None

    @property
    def someone_is_looking(self) -> bool:
        return bool(self._clients)

    def changed(self) -> None:
        if self._clients and (self._pending is None or self._pending.done()):
            self._pending = asyncio.ensure_future(self._publish())

    async def _publish(self) -> None:
        await asyncio.sleep(SETTLE)
        state = self.snapshot()
        await asyncio.gather(*(self._send(client, state) for client in tuple(self._clients)))

    async def _send(self, client: WebSocket, state: dict[str, Any]) -> None:
        try:
            await asyncio.wait_for(client.send_json(state), 5)
        except Exception:  # a phone that lost its signal; it reconnects by itself
            self._clients.discard(client)

    async def serve(self, client: WebSocket) -> None:
        """Feed one app until it goes away."""
        self._clients.add(client)
        try:
            await client.send_json(self.snapshot())
            while True:
                await client.receive_text()
        finally:
            self._clients.discard(client)
