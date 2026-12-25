"""Fetches a plug's key from the owner's Smart Life account.

Tuya hands out device keys through a QR login: the Smart Life app scans a code and
approves it. The login is only used to read the device list and is then thrown away;
from there on the plug is controlled over the home network.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

# Tuya only issues client ids for this login to integrations it knows. This is the one
# Home Assistant publishes, which other local-control projects use as well.
CLIENT_ID = os.environ.get("RAWMOTE_TUYA_CLIENT_ID", "HA_3y9q4ak7g4ephrvke")
SCHEMA = "haauthorize"
SOCKET_CATEGORIES = {"cz", "pc", "kg", "tdq", "dlq"}


class SmartLifeError(Exception):
    """The message is safe to show."""


class SmartLife:
    def __init__(self) -> None:
        self._token = ""
        self._user_code = ""

    async def start(self, user_code: str) -> str:
        """Begin a login. Returns the text to show as a QR code."""
        from tuya_sharing import LoginControl

        answer = await asyncio.to_thread(LoginControl().qr_code, CLIENT_ID, SCHEMA, user_code)
        if not answer.get("success"):
            raise SmartLifeError("Smart Life did not accept that user code. Check it in the app and try again.")
        self._user_code = user_code
        self._token = answer["result"]["qrcode"]
        return f"tuyaSmart--qrLogin?token={self._token}"

    async def devices(self) -> list[dict[str, Any]] | None:
        """The account's plugs once the code has been scanned, or None while waiting."""
        if not self._token:
            raise SmartLifeError("Start again with your user code.")
        found = await asyncio.to_thread(self._fetch)
        if found is not None:
            self._token = self._user_code = ""
        return found

    def _fetch(self) -> list[dict[str, Any]] | None:
        from tuya_sharing import LoginControl, Manager

        ok, login = LoginControl().login_result(self._token, CLIENT_ID, self._user_code)
        if not ok:
            return None
        tokens = {key: login[key] for key in ("t", "uid", "expire_time", "access_token", "refresh_token")}
        manager = Manager(CLIENT_ID, self._user_code, login["terminal_id"], login["endpoint"], tokens)
        manager.update_device_cache()
        devices = [device for device in manager.device_map.values() if getattr(device, "local_key", "")]
        # Some plugs are filed under an unusual category. Rather offer everything than hide them.
        sockets = [device for device in devices if device.category in SOCKET_CATEGORIES] or devices
        return [{"deviceId": device.id, "name": device.name, "key": device.local_key, "online": device.online} for device in sockets]
