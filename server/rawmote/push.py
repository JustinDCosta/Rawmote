"""Notifications on the phone, sent with Web Push."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid02
from pywebpush import WebPushException, webpush

from .store import Store

log = logging.getLogger(__name__)


class Push:
    RETRY_AFTER = (3, 15)  # seconds; a name lookup or a connection can fail for a moment

    def __init__(self, store: Store, contact: str):
        self.store = store
        self.contact = contact
        self._sending: set[asyncio.Task[None]] = set()

    def _keys(self) -> Vapid02:
        pem = self.store.get("push_key")
        if pem:
            return Vapid02.from_pem(pem.encode())
        keys = Vapid02()
        keys.generate_keys()
        self.store.put("push_key", keys.private_pem().decode())
        return keys

    @property
    def public_key(self) -> str:
        """The key a browser needs to subscribe."""
        point = self._keys().public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        return base64.urlsafe_b64encode(point).rstrip(b"=").decode()

    def subscribe(self, passkey_id: str, subscription: dict[str, Any]) -> None:
        self.unsubscribe(subscription["endpoint"])
        self.store.insert("subscriptions", endpoint=subscription["endpoint"], data=json.dumps(subscription), passkey_id=passkey_id)

    def unsubscribe(self, endpoint: str) -> None:
        self.store.run("DELETE FROM subscriptions WHERE endpoint = ?", endpoint)

    async def send(self, title: str, body: str, *, tag: str, quiet: bool = False, **extra: Any) -> None:
        """Notify every phone, in the background. `tag` makes a newer message replace the older one."""
        payload = json.dumps({"title": title, "body": body, "tag": tag, "quiet": quiet, **extra})
        for row in self.store.all("SELECT data FROM subscriptions"):
            task = asyncio.create_task(self._deliver(json.loads(row["data"]), payload))
            self._sending.add(task)
            task.add_done_callback(self._sending.discard)

    async def _deliver(self, subscription: dict[str, Any], payload: str) -> None:
        problem = ""
        for wait in (0, *self.RETRY_AFTER):
            await asyncio.sleep(wait)
            try:
                await asyncio.to_thread(
                    webpush,
                    subscription,
                    payload,
                    vapid_private_key=self._keys(),
                    vapid_claims={"sub": self.contact},
                    ttl=3600,
                    timeout=15,
                    headers={"Urgency": "high"},
                )
                return
            except WebPushException as error:
                status = error.response.status_code if error.response is not None else 0
                if status in (404, 410):
                    self.unsubscribe(subscription["endpoint"])  # the app was removed from that phone
                    return
                problem = f"answered {status}"
                if status < 500 and status != 429:
                    break
            except OSError as error:
                problem = type(error).__name__
        # Only the host: the full address is enough to reach the phone.
        log.warning("notification not delivered: %s, %s", urlsplit(subscription["endpoint"]).hostname, problem)
