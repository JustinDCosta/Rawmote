"""The app on the phone and the API behind it."""

from __future__ import annotations

import asyncio
import io
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urlsplit

import segno
from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from .auth import AuthError
from .computers import NotConnected, Refused
from .google import CODE_MINUTES
from .plugs import PlugError
from .services import KINDS, ServiceError
from .smartlife import SmartLifeError

if TYPE_CHECKING:
    from .app import Rawmote

UNLOCK_SECONDS = 45


class Code(BaseModel):
    code: str = Field(max_length=40)
    label: str = Field(min_length=1, max_length=60)


class NewPasskey(Code):
    ticket: str
    credential: dict[str, Any]


class SignIn(BaseModel):
    ticket: str
    credential: dict[str, Any]


class Down(BaseModel):
    action: Literal["sleep", "shutdown", "restart"]
    cutPlug: bool | None = None  # as the computer is set up, unless said otherwise
    force: bool = False


class NewWatch(BaseModel):
    goal: str = Field(default="", max_length=1000)
    everyMinutes: int = Field(default=15, ge=1, le=240)
    thenDo: Literal["sleep", "shutdown"] = "sleep"
    cutPlug: bool = True


class ComputerChanges(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    plugId: str | None = None
    cutPlug: bool | None = None
    followPlug: bool | None = None
    forceLocked: bool | None = None


class NewService(BaseModel):
    kind: Literal[tuple(KINDS)]
    key: str = Field(default="", max_length=300)
    url: str = Field(default="", max_length=300)


class ServiceChanges(BaseModel):
    key: str | None = Field(default=None, max_length=300)
    url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=200)


class NewPlug(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    deviceId: str = Field(min_length=10, max_length=60)
    key: str = Field(min_length=16, max_length=16)


class Switch(BaseModel):
    on: bool


class UserCode(BaseModel):
    userCode: str = Field(min_length=3, max_length=40)


class Tap(BaseModel):
    computer: str
    button: Literal["up", "sleep", "shutdown", "restart", "lock", "plug-on", "plug-off"]
    force: bool = False


class Subscription(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: dict[str, str]


def build(rawmote: Rawmote) -> FastAPI:
    app = FastAPI(title="Rawmote", docs_url=None, redoc_url=None, openapi_url=None)
    auth, computers, plugs, power = rawmote.auth, rawmote.computers, rawmote.plugs, rawmote.power
    watches, services, push, store, live = rawmote.watches, rawmote.services, rawmote.push, rawmote.store, rawmote.live

    def bearer(authorization: str = Header("")) -> str:
        return authorization.removeprefix("Bearer ")

    def phone(token: str = Depends(bearer)) -> dict[str, Any]:
        session = auth.session(token)
        if not session:
            raise HTTPException(401, "Sign in first.")
        return session

    def widget(token: str = Depends(bearer)) -> None:
        if not auth.widget(token):
            raise HTTPException(401, "Connect the widget again.")

    signed_in = [Depends(phone)]

    # Errors the owner can read. Anything else stays a plain 500.
    def explain(status: int):
        async def handler(_: Request, error: Exception) -> JSONResponse:
            return JSONResponse({"detail": str(error)}, status)

        return handler

    for kind, status in {AuthError: 403, Refused: 409, PlugError: 502, ServiceError: 502, SmartLifeError: 502}.items():
        app.add_exception_handler(kind, explain(status))

    @app.exception_handler(NotConnected)
    async def not_connected(*_: Any) -> JSONResponse:
        return JSONResponse({"detail": "The computer is not connected."}, 409)

    @app.exception_handler(KeyError)
    async def not_found(*_: Any) -> JSONResponse:
        return JSONResponse({"detail": "That no longer exists."}, 404)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        host = urlsplit(rawmote.settings.origin).netloc
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; img-src 'self' blob: data:; connect-src 'self' ws://{host} wss://{host}; "
            "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    # Signing in ---------------------------------------------------------------

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"ok": True}

    @app.get("/api/hello")
    async def hello(token: str = Depends(bearer)) -> dict[str, Any]:
        return {"signedIn": bool(auth.session(token)), "hasPhones": bool(auth.passkeys())}

    @app.post("/api/phones/begin")
    async def begin_phone(body: Code) -> dict[str, Any]:
        return auth.start_registration(body.code, body.label)

    @app.post("/api/phones")
    async def add_phone(body: NewPasskey) -> dict[str, str]:
        token = auth.finish_registration(body.code, body.label, body.ticket, body.credential)
        store.log("phone", f"{body.label} can now sign in")
        return {"token": token}

    @app.post("/api/sign-in/begin")
    async def begin_sign_in() -> dict[str, Any]:
        return auth.start_sign_in()

    @app.post("/api/sign-in")
    async def sign_in(body: SignIn) -> dict[str, str]:
        return {"token": auth.finish_sign_in(body.ticket, body.credential)}

    @app.post("/api/sign-out", dependencies=signed_in)
    async def sign_out(token: str = Depends(bearer)) -> None:
        auth.close_session(token)

    @app.get("/api/phones", dependencies=signed_in)
    async def phones(session: dict = Depends(phone)) -> list[dict[str, Any]]:
        return [
            {
                "id": p["id"],
                "label": p["label"],
                "createdAt": p["created_at"],
                "usedAt": p["used_at"],
                "isThis": p["id"] == session["passkey_id"],
            }
            for p in auth.passkeys()
        ]

    @app.post("/api/phones/code", dependencies=signed_in)
    async def phone_code() -> dict[str, Any]:
        code = auth.new_code("phone", minutes=15)
        link = f"{rawmote.settings.origin}/#/join/{code}"
        return {"code": code, "link": link, "qr": qr_svg(link), "minutes": 15}

    @app.delete("/api/phones/{passkey_id}", dependencies=signed_in)
    async def remove_phone(passkey_id: str) -> None:
        auth.remove_passkey(passkey_id)

    # State ----------------------------------------------------------------------

    @app.websocket("/api/live")
    async def live_feed(socket: WebSocket) -> None:
        await socket.accept()
        try:
            token = await asyncio.wait_for(socket.receive_text(), 10)
            if not auth.session(token):
                await socket.close(4401)
                return
            await live.serve(socket)
        except (WebSocketDisconnect, TimeoutError):
            pass

    @app.get("/api/state", dependencies=signed_in)
    async def state() -> dict[str, Any]:
        return rawmote.snapshot()

    @app.get("/api/activity", dependencies=signed_in)
    async def activity() -> list[dict[str, Any]]:
        return store.all("SELECT id, at, kind, text FROM events ORDER BY id DESC LIMIT 200")

    # Computers --------------------------------------------------------------------

    @app.post("/api/computers/code", dependencies=signed_in)
    async def computer_code() -> dict[str, Any]:
        return {"command": rawmote.install_command(minutes=60), "minutes": 60}

    @app.patch("/api/computers/{computer_id}", dependencies=signed_in)
    async def change_computer(computer_id: str, body: ComputerChanges) -> None:
        computers.get(computer_id)
        changes = body.model_dump(exclude_unset=True)
        if changes.get("name"):
            store.update("computers", computer_id, name=changes["name"])
        if "plugId" in changes:
            if changes["plugId"]:
                plugs.get(changes["plugId"])
            store.update("computers", computer_id, plug_id=changes["plugId"])
        for option, column in {"cutPlug": "cut_plug", "followPlug": "follow_plug", "forceLocked": "force_locked"}.items():
            if changes.get(option) is not None:
                store.update("computers", computer_id, **{column: int(changes[option])})
        live.changed()

    @app.delete("/api/computers/{computer_id}", dependencies=signed_in)
    async def remove_computer(computer_id: str) -> None:
        watch = watches.active(computer_id)
        if watch:
            await watches.stop(watch["id"], "The computer was removed")
        computers.remove(computer_id)

    @app.post("/api/computers/{computer_id}/up", dependencies=signed_in)
    async def turn_on(computer_id: str) -> None:
        rawmote.turn_on(computer_id)

    @app.post("/api/computers/{computer_id}/down", dependencies=signed_in)
    async def turn_off(computer_id: str, body: Down) -> None:
        await rawmote.turn_off(computer_id, body.action, cut_plug=body.cutPlug, force=body.force)

    @app.post("/api/computers/{computer_id}/dismiss", dependencies=signed_in)
    async def dismiss(computer_id: str) -> None:
        power.dismiss(computer_id)

    @app.post("/api/computers/{computer_id}/lock", dependencies=signed_in)
    async def lock(computer_id: str) -> None:
        await rawmote.lock(computer_id)

    # The fingerprint for unlocking is checked by the computer itself, not here: it picks
    # the challenge and knows which phones to accept. This server only carries the messages.
    @app.post("/api/computers/{computer_id}/unlock/begin", dependencies=signed_in)
    async def begin_unlock(computer_id: str, session: dict = Depends(phone)) -> dict[str, Any]:
        answer = await computers.link(computer_id).ask("unlock_begin")
        mine = session["passkey_id"]
        if mine not in answer["keys"]:
            name = computers.get(computer_id)["name"]
            raise Refused(f"{name} does not know this phone yet. The settings of {name} show how to set up unlocking.")
        return {
            "challenge": answer["challenge"],
            "rpId": rawmote.settings.rp_id,
            "allowCredentials": [{"type": "public-key", "id": mine}],
            "userVerification": "required",
            "timeout": 60000,
        }

    @app.post("/api/computers/{computer_id}/unlock", dependencies=signed_in)
    async def unlock(computer_id: str, body: dict[str, Any]) -> None:
        response = body.get("response", {})
        await computers.link(computer_id).ask(
            "unlock",
            timeout=UNLOCK_SECONDS,
            key=str(body.get("id", "")),
            clientData=str(response.get("clientDataJSON", "")),
            authenticatorData=str(response.get("authenticatorData", "")),
            signature=str(response.get("signature", "")),
        )
        store.log("unlock", f"{computers.get(computer_id)['name']} unlocked from a phone", computer_id)

    # Watching ------------------------------------------------------------------------

    @app.post("/api/computers/{computer_id}/watch", dependencies=signed_in)
    async def begin_watch(computer_id: str, body: NewWatch) -> dict[str, str]:
        computers.link(computer_id)
        if not services.ready:
            raise ServiceError("Choose a model in the settings first, under Screen reading.")
        cut_plug = body.cutPlug and bool(computers.get(computer_id)["plug_id"])
        return {"id": await watches.begin(computer_id, body.goal, body.everyMinutes, body.thenDo, cut_plug)}

    @app.post("/api/watches/{watch_id}/look", dependencies=signed_in)
    async def look_now(watch_id: str) -> None:
        watches.get(watch_id)
        watches.look_now(watch_id)

    @app.delete("/api/watches/{watch_id}", dependencies=signed_in)
    async def stop_watch(watch_id: str) -> None:
        leaving = watches.get(watch_id)["status"] == "leaving"
        await watches.stop(watch_id, "Finished, but kept on from the phone" if leaving else "Stopped watching")

    @app.get("/api/watches/{watch_id}/shots/{name}", dependencies=signed_in)
    async def shot(watch_id: str, name: str) -> FileResponse:
        path = watches.shot(watch_id, name)
        if not path:
            raise HTTPException(404, "That screenshot is gone.")
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    # Plugs ------------------------------------------------------------------------------

    @app.post("/api/plugs", dependencies=signed_in)
    async def add_plug(body: NewPlug) -> dict[str, str]:
        plug_id = await plugs.add(body.name, body.deviceId, body.key)
        lone = [c for c in computers.all() if not c["plug_id"]]
        if len(plugs.all()) == 1 and len(lone) == 1:
            store.update("computers", lone[0]["id"], plug_id=plug_id)
        store.log("plug", f"{body.name} added")
        live.changed()
        return {"id": plug_id}

    @app.post("/api/plugs/{plug_id}", dependencies=signed_in)
    async def switch_plug(plug_id: str, body: Switch) -> None:
        await rawmote.switch_plug(plug_id, body.on)

    @app.delete("/api/plugs/{plug_id}", dependencies=signed_in)
    async def remove_plug(plug_id: str) -> None:
        plugs.remove(plug_id)

    @app.post("/api/smart-life/begin", dependencies=signed_in)
    async def begin_smart_life(body: UserCode) -> dict[str, str]:
        text = await rawmote.smart_life.start(body.userCode.strip())
        return {"qr": qr_svg(text), "png": qr_png(text)}

    @app.get("/api/smart-life/devices", dependencies=signed_in)
    async def smart_life_devices() -> dict[str, Any]:
        return {"devices": await rawmote.smart_life.devices()}

    # Model services --------------------------------------------------------------------------

    @app.get("/api/services/offers", dependencies=signed_in)
    async def service_offers() -> list[dict[str, Any]]:
        return services.offers()

    @app.post("/api/services", dependencies=signed_in)
    async def add_service(body: NewService) -> dict[str, Any]:
        service_id = await services.add(body.kind, body.key, body.url)
        live.changed()
        return services.details(service_id)

    @app.get("/api/services/{service_id}", dependencies=signed_in)
    async def service(service_id: str) -> dict[str, Any]:
        return services.details(service_id)

    @app.patch("/api/services/{service_id}", dependencies=signed_in)
    async def change_service(service_id: str, body: ServiceChanges) -> dict[str, Any]:
        await services.change(service_id, **body.model_dump())
        live.changed()
        return services.details(service_id)

    @app.post("/api/services/{service_id}/first", dependencies=signed_in)
    async def put_service_first(service_id: str) -> None:
        services.put_first(service_id)
        live.changed()

    @app.delete("/api/services/{service_id}", dependencies=signed_in)
    async def remove_service(service_id: str) -> None:
        services.remove(service_id)
        live.changed()

    # Google Home ------------------------------------------------------------------------------

    @app.get("/api/google", dependencies=signed_in)
    async def google_home() -> dict[str, Any]:
        return {"home": rawmote.google.view()}

    @app.post("/api/google/code", dependencies=signed_in)
    async def google_code() -> dict[str, Any]:
        return {"code": auth.new_code("google", CODE_MINUTES), "minutes": CODE_MINUTES}

    @app.delete("/api/google", dependencies=signed_in)
    async def unlink_google() -> None:
        rawmote.google.unlink()
        store.log("phone", "No longer linked with Google Home")

    # The widget on the home screen ------------------------------------------------------------

    @app.get("/api/widget")
    async def widget_connection(session: dict = Depends(phone)) -> dict[str, bool]:
        return {"connected": auth.has_widget(session)}

    @app.post("/api/widget")
    async def connect_widget(session: dict = Depends(phone)) -> dict[str, str]:
        return {"key": auth.new_widget_key(session)}

    @app.delete("/api/widget")
    async def disconnect_widget(session: dict = Depends(phone)) -> None:
        auth.drop_keys("widget", session["token_hash"])

    # A browser downloads without saying who is asking. There is nothing secret in the app.
    @app.get("/api/widget/rawmote.apk")
    async def widget_app() -> Response:
        named = {"Content-Disposition": 'attachment; filename="rawmote-widget.apk"'}
        return Response(rawmote.widget.package, media_type="application/vnd.android.package-archive", headers=named)

    @app.get("/api/widget/state", dependencies=[Depends(widget)])
    async def widget_state() -> dict[str, Any]:
        return rawmote.widget.view()

    @app.post("/api/widget/tap", dependencies=[Depends(widget)])
    async def widget_tap(body: Tap) -> dict[str, Any]:
        await rawmote.widget.tap(body.computer, body.button, force=body.force)
        return rawmote.widget.view(just_tapped=True)

    # Notifications ----------------------------------------------------------------------------

    @app.get("/api/notifications", dependencies=signed_in)
    async def notification_key() -> dict[str, str]:
        return {"key": push.public_key}

    @app.post("/api/notifications")
    async def subscribe(body: Subscription, session: dict = Depends(phone)) -> None:
        push.subscribe(session["passkey_id"], body.model_dump())
        await push.send("Notifications are on", "This is what they look like.", tag="hello")

    @app.post("/api/notifications/off", dependencies=signed_in)
    async def unsubscribe(body: dict[str, str]) -> None:
        push.unsubscribe(body.get("endpoint", ""))

    # The app itself ---------------------------------------------------------------------------

    @app.get("/{path:path}", include_in_schema=False)
    async def files(path: str) -> FileResponse:
        root = rawmote.settings.web_dir.resolve()
        wanted = (root / path).resolve()
        if path and wanted.is_relative_to(root) and wanted.is_file():
            forever = path.startswith("assets/")
            return FileResponse(wanted, headers={"Cache-Control": "public, max-age=31536000, immutable" if forever else "no-cache"})
        if path.startswith("api/") or "." in path.rsplit("/", 1)[-1]:
            raise HTTPException(404)
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})

    return app


def qr_svg(text: str) -> str:
    out = io.BytesIO()
    segno.make(text, error="m").save(out, kind="svg", xmldecl=False, svgns=True, omitsize=True, border=2, light="#fff")
    return out.getvalue().decode()


def qr_png(text: str) -> str:
    return segno.make(text, error="m").png_data_uri(scale=12, border=4)
