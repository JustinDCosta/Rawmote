"""The app's API, over real HTTP and WebSocket."""

import asyncio

import httpx
import pytest
from conftest import ORIGIN
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from rawmote import web


@pytest.fixture
async def client(rawmote):
    transport = httpx.ASGITransport(web.build(rawmote))
    async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client:
        yield client


@pytest.fixture
async def phone(rawmote, client, key):
    """A client that joined with a fingerprint, the way a phone does."""
    code = rawmote.auth.new_code("phone", 5)
    begun = (await client.post("/api/phones/begin", json={"code": code, "label": "My phone"})).json()
    answer = await client.post(
        "/api/phones", json={"code": code, "label": "My phone", "ticket": begun["ticket"], "credential": key.register(begun["options"])}
    )
    client.headers["Authorization"] = f"Bearer {answer.json()['token']}"
    return client


async def test_nothing_works_without_signing_in(client, rawmote):
    app = web.build(rawmote)
    public = {"/api/health", "/api/hello", "/api/phones/begin", "/api/sign-in/begin", "/api/sign-in", "/{path:path}"}
    tried = 0
    for route in app.routes:
        for method in getattr(route, "methods", None) or ():
            if route.path in public or (route.path == "/api/phones" and method == "POST"):
                continue
            path = route.path.replace("{", "").replace("}", "")
            assert (await client.request(method, path, json={})).status_code in (401, 422), f"{method} {route.path}"
            if method in ("POST", "PATCH"):
                continue
            assert (await client.request(method, path)).status_code == 401, f"{method} {route.path}"
            tried += 1
    assert tried > 3


async def test_every_changing_route_checks_the_session(rawmote):
    """422 above could hide a missing check, so look at the wiring as well."""
    open_routes = {"/api/phones/begin", "/api/phones", "/api/sign-in/begin", "/api/sign-in"}
    for route in web.build(rawmote).routes:
        methods = getattr(route, "methods", None) or set()
        if methods & {"POST", "PATCH", "DELETE"} and route.path not in open_routes:
            assert "phone" in {d.call.__name__ for d in route.dependant.dependencies}, route.path


async def test_joining_and_the_first_look(phone):
    assert (await phone.get("/api/hello")).json() == {"signedIn": True, "hasPhones": True}
    assert (await phone.get("/api/state")).status_code == 200
    assert (await phone.get("/api/phones")).json()[0]["isThis"]


async def test_a_wrong_code_is_explained(client):
    answer = await client.post("/api/phones/begin", json={"code": "AAAA-BBBB-CCCC", "label": "My phone"})
    assert answer.status_code == 403
    assert answer.json()["detail"] == "This code is not valid any more. Make a new one."


async def test_a_plug_is_added_and_switched(phone, plug):
    answer = await phone.post("/api/plugs", json={"name": "Desk plug", "deviceId": "bf0123456789abcdef", "key": "0123456789abcdef"})
    plug_id = answer.json()["id"]
    assert (await phone.post(f"/api/plugs/{plug_id}", json={"on": True})).status_code == 200
    assert plug.on
    plug.reachable = False
    answer = await phone.post(f"/api/plugs/{plug_id}", json={"on": False})
    assert (answer.status_code, answer.json()["detail"]) == (502, "The plug is not answering.")
    await phone.delete(f"/api/plugs/{plug_id}")
    assert (await phone.get("/api/state")).json()["plugs"] == []


async def test_pages_and_headers(client):
    page = await client.get("/settings")
    assert "Rawmote" in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "immutable" in (await client.get("/assets/app.js")).headers["cache-control"]
    for path in ("/api/nothing", "/missing.png", "/..%2f..%2fdata/rawmote.db", "/%2e%2e/data/rawmote.db"):
        assert (await client.get(path)).status_code == 404, path


def test_live_updates(rawmote, key):
    async def change():
        rawmote.live.changed()

    code = rawmote.auth.new_code("phone", 5)
    begun = rawmote.auth.start_registration(code, "My phone")
    token = rawmote.auth.finish_registration(code, "My phone", begun["ticket"], key.register(begun["options"]))
    with TestClient(web.build(rawmote)) as client:
        with client.websocket_connect("/api/live") as feed:
            feed.send_text(token)
            assert feed.receive_json() == rawmote.snapshot()
            client.portal.call(change)
            assert feed.receive_json() == rawmote.snapshot()
        with client.websocket_connect("/api/live") as feed:
            feed.send_text("not a token")
            with pytest.raises(WebSocketDisconnect) as closed:
                feed.receive_json()
            assert closed.value.code == 4401
        client.portal.call(asyncio.sleep, 0)
