"""Rawmote as a service in Google Home, for turning computers on and off by voice.

Google's servers use three addresses: a page on which the owner allows the link, one that hands out
tokens, and one that takes the commands. All of them have to be reachable from the internet. They are
therefore a small web app of their own, apart from the rest, that only runs if it has a public address.
https://developers.home.google.com/cloud-to-cloud
"""

from __future__ import annotations

import asyncio
import hmac
import json
import re
import secrets
from html import escape
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from . import __version__
from .computers import NotConnected, Refused
from .plugs import PlugError

if TYPE_CHECKING:
    from .app import Rawmote

CODE_MINUTES = 15
EXCHANGE_MINUTES = 10
ACCESS_MINUTES = 60
LARGEST_REQUEST = 64 * 1024
WRONG_CODE_PAUSE = 1  # seconds
# Where Google may send somebody back to after linking. Anywhere else would be a way to steal the link.
RETURN_ADDRESS = re.compile(r"https://oauth-redirect(-sandbox)?\.googleusercontent\.com/r/[\w-]+")

SCENES = {"sleep": "Sleep", "restart": "Restart", "lock": "Lock"}


class GoogleHome:
    QUICK = 2  # seconds to wait for a refusal, so that the voice does not claim that it worked

    def __init__(self, rawmote: Rawmote):
        self.rawmote = rawmote

    # Linking ------------------------------------------------------------------

    @property
    def client(self) -> dict[str, str]:
        """What Google identifies itself with. The owner copies it into Google's console."""
        client = self.rawmote.store.get("google")
        if not client:
            client = {"id": f"rawmote-{secrets.token_hex(6)}", "secret": secrets.token_urlsafe(32)}
            self.rawmote.store.put("google", client)
        return client

    def view(self) -> dict[str, Any] | None:
        address = self.rawmote.settings.public_url
        if not address:
            return None
        return {
            "clientId": self.client["id"],
            "clientSecret": self.client["secret"],
            "authorizeUrl": f"{address}/authorize",
            "tokenUrl": f"{address}/token",
            "commandUrl": f"{address}/commands",
            "links": len(self.rawmote.auth.keys("google refresh")),
        }

    def link(self, return_address: str) -> str:
        """The owner has agreed. Returns what Google exchanges for its tokens."""
        return self.rawmote.auth.new_key("google link", return_address, minutes=EXCHANGE_MINUTES)

    def unlink(self) -> None:
        for kind in ("google link", "google refresh", "google access"):
            self.rawmote.auth.drop_keys(kind)

    def exchange(self, form: dict[str, str]) -> dict[str, Any] | None:
        """Tokens for a fresh link or for a refresh token, or None if Google gets nothing."""
        auth = self.rawmote.auth
        secret = form.get("client_secret", "")
        if form.get("client_id") != self.client["id"] or not hmac.compare_digest(secret.encode(), self.client["secret"].encode()):
            return None
        answer: dict[str, Any] = {"token_type": "Bearer", "expires_in": ACCESS_MINUTES * 60}
        if form.get("grant_type") == "authorization_code":
            link = auth.key(form.get("code", ""), "google link")
            if not link or form.get("redirect_uri", link["label"]) != link["label"] or not auth.drop_key(link["id"]):
                return None
            owner = secrets.token_hex(8)
            answer["refresh_token"] = auth.new_key("google refresh", owner)
            self.rawmote.store.log("phone", "Linked with Google Home")
        elif form.get("grant_type") == "refresh_token":
            refresh = auth.key(form.get("refresh_token", ""), "google refresh")
            if not refresh:
                return None
            owner = refresh["label"]
        else:
            return None
        return {**answer, "access_token": auth.new_key("google access", owner, minutes=ACCESS_MINUTES)}

    # Commands -------------------------------------------------------------------

    async def answer(self, request: dict[str, Any], owner: str) -> dict[str, Any]:
        """What Google calls an intent: which devices are there, how are they, do this, forget me."""
        entry = request["inputs"][0]
        payload = entry.get("payload", {})
        match entry["intent"].removeprefix("action.devices."):
            case "SYNC":
                return {"agentUserId": owner, "devices": self.devices()}
            case "QUERY":
                return {"devices": {device["id"]: self.status(device["id"]) for device in payload["devices"]}}
            case "EXECUTE":
                return {"commands": [await self._execute(device["id"], order) for device, order in _orders(payload)]}
            case "DISCONNECT":
                for kind in ("google refresh", "google access"):
                    self.rawmote.auth.drop_keys(kind, owner)
        return {}

    def devices(self) -> list[dict[str, Any]]:
        rows = self.rawmote.computers.all()
        return [device for row in rows for device in (self._switch(row, alone=len(rows) == 1), *_scenes(row))]

    def _switch(self, row: dict[str, Any], *, alone: bool) -> dict[str, Any]:
        portable = self.rawmote.computers.view(row)["battery"]
        # What people call it. With several computers nobody could tell which one is meant.
        names = ["Laptop" if portable else "Desktop", "PC", "Computer"] if alone else []
        return {
            "id": row["id"],
            "type": "action.devices.types.SWITCH",
            "traits": ["action.devices.traits.OnOff"],
            "name": {"name": row["name"], "defaultNames": [row["name"]], "nicknames": list(dict.fromkeys([row["name"], *names]))},
            "willReportState": False,
            "deviceInfo": {"manufacturer": "Rawmote", "model": "Computer", "swVersion": __version__},
        }

    def status(self, device_id: str) -> dict[str, Any]:
        computer_id, _, scene = device_id.partition("-")
        try:
            self.rawmote.computers.get(computer_id)
        except KeyError:
            return {"online": False, "status": "ERROR", "errorCode": "deviceNotFound"}
        # A computer that is off still counts as online, because it can be turned on.
        if scene:
            return {"online": True, "status": "SUCCESS"}
        on = self.rawmote.computers.is_connected(computer_id) or self.rawmote.power.is_going_up(computer_id)
        return {"online": True, "status": "SUCCESS", "on": on}

    async def _execute(self, device_id: str, order: dict[str, Any]) -> dict[str, Any]:
        computer_id, _, scene = device_id.partition("-")
        problem, on = None, None
        try:
            if scene == "lock":
                await self.rawmote.lock(computer_id)
            elif scene in SCENES:
                problem = await self._power_down(computer_id, scene)
            else:
                on = bool(order["params"]["on"])
                problem = await (self._turn_on if on else self._turn_off)(computer_id)
        except KeyError:
            problem = "deviceNotFound"
        except NotConnected:
            problem = "deviceOffline"
        except (Refused, PlugError):
            problem = "hardError"
        if problem:
            return {"ids": [device_id], "status": "ERROR", "errorCode": problem}
        # Powering up or down takes longer than Google waits. If it fails later, the phone gets a notification.
        return {"ids": [device_id], "status": "SUCCESS", "states": {"online": True, **({} if on is None else {"on": on})}}

    async def _turn_on(self, computer_id: str) -> str | None:
        rawmote = self.rawmote
        plug_id = rawmote.computers.get(computer_id)["plug_id"]
        if rawmote.computers.is_connected(computer_id) and not rawmote.power.busy(computer_id):
            if not plug_id or not rawmote.plugs.known_off(plug_id):
                return "alreadyOn"
            await self._switch_plug(plug_id, True)
        elif not rawmote.power.is_going_up(computer_id):
            rawmote.background(rawmote.report(computer_id, rawmote.turn_on(computer_id)))
        return None

    async def _turn_off(self, computer_id: str) -> str | None:
        rawmote = self.rawmote
        computer = rawmote.computers.get(computer_id)
        if rawmote.computers.is_connected(computer_id):
            return await self._power_down(computer_id, "shutdown")
        if rawmote.computers.state(computer) == "lost":
            return "deviceOffline"  # it may well be running, so its plug has to stay as it is
        if not computer["plug_id"] or not computer["cut_plug"] or rawmote.plugs.known_off(computer["plug_id"]):
            return "alreadyOff"
        await self._switch_plug(computer["plug_id"], False)
        return None

    async def _switch_plug(self, plug_id: str, on: bool) -> None:
        await self.rawmote.plugs.switch(plug_id, on, by="hand")
        self.rawmote.store.log("plug", f"{self.rawmote.plugs.get(plug_id)['name']} switched {'on' if on else 'off'}")

    async def _power_down(self, computer_id: str, action: str) -> str | None:
        work = await self.rawmote.turn_off(computer_id, action, unattended=True)
        self.rawmote.background(self.rawmote.report(computer_id, work))
        await asyncio.wait({work}, timeout=self.QUICK)
        refused = work.done() and not work.cancelled() and not work.result()
        return "hardError" if refused else None


def _scenes(row: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "id": f"{row['id']}-{scene}",
            "type": "action.devices.types.SCENE",
            "traits": ["action.devices.traits.Scene"],
            "name": {"name": f"{verb} {row['name']}"},
            "willReportState": False,
            "attributes": {"sceneReversible": False},
        }
        for scene, verb in SCENES.items()
    ]


def _orders(payload: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    return [(device, order) for command in payload["commands"] for device in command["devices"] for order in command["execution"]]


# The part that faces the internet -------------------------------------------------------


def build(rawmote: Rawmote) -> FastAPI:
    app = FastAPI(title="Rawmote for Google Home", docs_url=None, redoc_url=None, openapi_url=None)
    google, auth = rawmote.google, rawmote.auth

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        # The browser also checks where a form leads in the end, which is back to Google.
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'self' https://oauth-redirect.googleusercontent.com https://oauth-redirect-sandbox.googleusercontent.com"
        )
        return response

    def comes_from_google(request: Request) -> bool:
        asked = request.query_params
        return (
            asked.get("client_id") == google.client["id"]
            and asked.get("response_type") == "code"
            and bool(RETURN_ADDRESS.fullmatch(asked.get("redirect_uri", "")))
        )

    @app.get("/authorize")
    async def ask_owner(request: Request) -> HTMLResponse:
        return _page() if comes_from_google(request) else _page("Open this page from the Google Home app.", form=False)

    @app.post("/authorize")
    async def owner_agrees(request: Request) -> Response:
        if not comes_from_google(request):
            return _page("Open this page from the Google Home app.", form=False)
        form = await _form(request)
        if not auth.spend_code(form.get("code", ""), "google"):
            await asyncio.sleep(WRONG_CODE_PAUSE)
            return _page("This code is not valid. Get a new one in Rawmote.")
        back = request.query_params["redirect_uri"]
        answer = urlencode({"code": google.link(back), "state": request.query_params.get("state", "")})
        return RedirectResponse(f"{back}?{answer}", 303)

    @app.post("/token")
    async def token(request: Request) -> JSONResponse:
        tokens = google.exchange(await _form(request))
        return JSONResponse(tokens) if tokens else JSONResponse({"error": "invalid_grant"}, 400)

    @app.post("/commands")
    async def commands(request: Request) -> JSONResponse:
        key = auth.key(request.headers.get("authorization", "").removeprefix("Bearer "), "google access")
        if not key:
            return JSONResponse({"error": "invalid_token"}, 401)
        try:
            asked = json.loads(await _body(request))
            return JSONResponse({"requestId": asked["requestId"], "payload": await google.answer(asked, key["label"])})
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return JSONResponse({"error": "bad_request"}, 400)

    return app


async def _body(request: Request) -> bytes:
    """The request's body, unless it is larger than anything Google would send."""
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > LARGEST_REQUEST:
            raise ValueError("too large")
    return body


async def _form(request: Request) -> dict[str, str]:
    try:
        return dict(parse_qsl((await _body(request)).decode()))
    except ValueError:
        return {}


def _page(problem: str = "", *, form: bool = True) -> HTMLResponse:
    """A page without scripts: this one is open to the whole internet."""
    note = f'<p class="problem" role="alert">{escape(problem)}</p>' if problem else ""
    fields = """
      <p>Google Home will be able to turn your computers on and off, lock them and see whether they are on. It cannot unlock them.</p>
      <form method="post">
        <label for="code">Code</label>
        <input id="code" name="code" required autofocus autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="40">
        <button>Allow</button>
      </form>
      <p class="hint">Rawmote shows the code under Settings, Voice control, Google Home.</p>"""
    return HTMLResponse(PAGE.replace("@CONTENT@", note + (fields if form else "")), 400 if problem else 200)


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rawmote and Google Home</title>
<style>
  :root { color-scheme: light dark; --ground: light-dark(#dde3e6, #0f1518); --raised: light-dark(#eef2f3, #1a2328);
    --line: light-dark(#b9c4c9, #2f3b41); --ink: light-dark(#12191d, #e6ecee); --quiet: light-dark(#4d5b62, #9aa8af); }
  body { margin: 0 auto; padding: 3rem 1.25rem; max-width: 26rem; background: var(--ground); color: var(--ink);
    font: 1.0625rem/1.45 system-ui, sans-serif; }
  h1 { margin: 0 0 1rem; font-size: 1.75rem; line-height: 1.2; }
  form { margin: 1.75rem 0 1rem; }
  label { display: block; margin: 0 0 .375rem; font-weight: 700; }
  input, button { box-sizing: border-box; width: 100%; min-height: 3.25rem; border: 0; border-radius: .875rem; font: inherit; }
  input { padding: 0 .875rem; border: 1.5px solid var(--line); background: var(--raised); color: inherit; letter-spacing: .06em; }
  button { margin-top: 1rem; background: var(--ink); color: var(--ground); font-weight: 700; }
  :focus-visible { outline: 3px solid var(--ink); outline-offset: 2px; }
  .hint { color: var(--quiet); font-size: .9375rem; }
  .problem { color: light-dark(#c4001a, #ff6961); }
</style>
</head>
<body>
<main>
<h1>Link Rawmote with Google Home</h1>
@CONTENT@
</main>
</body>
</html>
"""
