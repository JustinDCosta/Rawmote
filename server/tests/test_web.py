"""The app's API, over real HTTP and WebSocket."""

import asyncio

import httpx
import pytest
from conftest import ORIGIN, eventually
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from rawmote import web
from rawmote.judge import Verdict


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
    public = {
        "/api/health",
        "/api/hello",
        "/api/phones/begin",
        "/api/sign-in/begin",
        "/api/sign-in",
        "/api/widget/rawmote.apk",
        "/{path:path}",
    }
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
    assert tried > 5


async def test_every_changing_route_checks_the_session(rawmote):
    """422 above could hide a missing check, so look at the wiring as well."""
    open_routes = {"/api/phones/begin", "/api/phones", "/api/sign-in/begin", "/api/sign-in"}
    for route in web.build(rawmote).routes:
        methods = getattr(route, "methods", None) or set()
        if methods & {"POST", "PATCH", "DELETE"} and route.path not in open_routes:
            guard = "widget" if route.path == "/api/widget/tap" else "phone"
            assert guard in {d.call.__name__ for d in route.dependant.dependencies}, route.path


async def test_joining_and_the_first_look(phone, computer):
    assert (await phone.get("/api/hello")).json() == {"signedIn": True, "hasPhones": True}
    state = (await phone.get("/api/state")).json()
    assert [(c["name"], c["state"]) for c in state["computers"]] == [("Workbench", "lost")]
    assert (await phone.get("/api/phones")).json()[0]["isThis"]


async def test_a_wrong_code_is_explained(client):
    answer = await client.post("/api/phones/begin", json={"code": "AAAA-BBBB-CCCC", "label": "My phone"})
    assert answer.status_code == 403
    assert answer.json()["detail"] == "This code is not valid any more. Make a new one."


async def test_turning_on_and_off(phone, rawmote, computer):
    assert (await phone.post(f"/api/computers/{computer.id}/up")).status_code == 200
    await eventually(lambda: rawmote.sent)
    await computer.connect()
    await eventually(lambda: not rawmote.power.jobs)
    assert (await phone.post(f"/api/computers/{computer.id}/down", json={"action": "sleep"})).status_code == 200
    await eventually(lambda: rawmote.snapshot()["computers"][0]["state"] == "asleep")
    answer = await phone.post(f"/api/computers/{computer.id}/down", json={"action": "sleep"})
    assert (answer.status_code, answer.json()["detail"]) == (409, "The computer is not connected.")
    assert (await phone.post(f"/api/computers/{computer.id}/down", json={"action": "explode"})).status_code == 422
    assert (await phone.post("/api/computers/nope/up")).status_code == 404


async def test_unlocking_carries_the_fingerprint_to_the_computer(phone, rawmote, computer, key):
    mine = rawmote.auth.passkeys()[0]["id"]
    computer.answers["unlock_begin"] = {"challenge": "Y2hhbGxlbmdl", "keys": ["a2V5", mine]}
    await computer.connect(session="locked")
    begun = (await phone.post(f"/api/computers/{computer.id}/unlock/begin")).json()
    assert begun["userVerification"] == "required"
    assert begun["allowCredentials"] == [{"type": "public-key", "id": mine}], "no point in asking for another phone's fingerprint"
    signed = key.sign(begun)
    assert (await phone.post(f"/api/computers/{computer.id}/unlock", json=signed)).status_code == 200
    sent = next(message for message in computer.asked if message["do"] == "unlock")
    assert (sent["key"], sent["signature"]) == (signed["id"], signed["response"]["signature"])


async def test_a_refused_unlock_says_why(phone, computer):
    computer.answers["unlock_begin"] = {"ok": False, "error": "Fingerprint unlock is not set up on this computer."}
    await computer.connect(session="locked")
    answer = await phone.post(f"/api/computers/{computer.id}/unlock/begin")
    assert (answer.status_code, answer.json()["detail"]) == (409, "Fingerprint unlock is not set up on this computer.")


async def test_a_phone_the_computer_does_not_know_is_told_what_to_do(phone, computer):
    computer.answers["unlock_begin"] = {"challenge": "Y2hhbGxlbmdl", "keys": ["a2V5"]}
    await computer.connect(session="locked")
    answer = await phone.post(f"/api/computers/{computer.id}/unlock/begin")
    assert answer.status_code == 409
    assert "does not know this phone yet" in answer.json()["detail"]


async def test_watching_needs_a_model(phone, rawmote, computer):
    await computer.connect()
    answer = await phone.post(f"/api/computers/{computer.id}/watch", json={})
    assert answer.json()["detail"] == "Choose a model in the settings first, under Screen reading."


async def test_a_watch_from_start_to_screenshot(phone, rawmote, computer, services):
    async def judge(*_):
        return Verdict("working", "Steam at 62 %", "text")

    await services.add("groq", "good")
    rawmote.judge.decide = judge
    await computer.connect()
    watch_id = (await phone.post(f"/api/computers/{computer.id}/watch", json={"goal": "Forza"})).json()["id"]
    await eventually(lambda: rawmote.snapshot()["computers"][0]["watch"]["checks"])
    watch = (await phone.get("/api/state")).json()["computers"][0]["watch"]
    assert (watch["goal"], watch["everyMinutes"], watch["thenDo"], watch["cutPlug"]) == ("Forza", 15, "sleep", False)
    shot = await phone.get(f"/api/watches/{watch_id}/shots/{watch['checks'][0]['shots'][0]}")
    assert shot.headers["content-type"] == "image/jpeg"
    assert (await phone.get(f"/api/watches/{watch_id}/shots/other.jpg")).status_code == 404
    assert (await phone.delete(f"/api/watches/{watch_id}")).status_code == 200
    assert (await phone.get("/api/state")).json()["computers"][0]["watch"] is None


async def test_a_plug_joins_the_only_computer(phone, rawmote, computer, plug):
    answer = await phone.post("/api/plugs", json={"name": "Desk plug", "deviceId": "bf0123456789abcdef", "key": "0123456789abcdef"})
    plug_id = answer.json()["id"]
    assert rawmote.computers.get(computer.id)["plug_id"] == plug_id
    assert (await phone.post(f"/api/plugs/{plug_id}", json={"on": True})).status_code == 200
    assert plug.on
    plug.reachable = False
    answer = await phone.post(f"/api/plugs/{plug_id}", json={"on": False})
    assert (answer.status_code, answer.json()["detail"]) == (502, "The plug is not answering.")
    await phone.delete(f"/api/plugs/{plug_id}")
    assert rawmote.computers.get(computer.id)["plug_id"] is None


async def test_whether_the_plug_goes_off_too_is_up_to_each_computer(phone, rawmote, computer, plugged, plug):
    async def shut_down(**body) -> None:
        plug.on = True
        await computer.connect()
        await phone.post(f"/api/computers/{computer.id}/down", json={"action": "shutdown", **body})
        await eventually(lambda: rawmote.snapshot()["computers"][0]["state"] == "off" and not rawmote.power.jobs)

    await shut_down()
    assert not plug.on, "it does unless told otherwise"
    assert (await phone.patch(f"/api/computers/{computer.id}", json={"cutPlug": False})).status_code == 200
    assert rawmote.snapshot()["computers"][0]["cutPlug"] is False
    await shut_down()
    assert plug.on
    await shut_down(cutPlug=True)
    assert not plug.on, "said for this one time"


async def test_the_switch_in_the_app_stops_the_countdown(phone, rawmote, computer, plugged, plug):
    plug.on = True
    await computer.connect()
    await phone.post(f"/api/computers/{computer.id}/down", json={"action": "sleep", "cutPlug": True})
    await eventually(lambda: rawmote.power.jobs.get(computer.id, {}).get("step") == "plug")
    assert (await phone.post(f"/api/plugs/{plugged}", json={"on": False})).status_code == 200
    await eventually(lambda: not rawmote.power.jobs, seconds=0.3)
    assert [event["text"] for event in (await phone.get("/api/activity")).json()][:2] == [
        "Desk plug switched off",
        "Workbench went to sleep",
    ]


async def test_model_services_from_the_app(phone, services):
    assert [offer["kind"] for offer in (await phone.get("/api/services/offers")).json()][:2] == ["google", "groq"]
    added = (await phone.post("/api/services", json={"kind": "groq", "key": "good"})).json()
    other = (await phone.post("/api/services", json={"kind": "other", "key": "good", "url": "box.test"})).json()
    path = f"/api/services/{added['id']}"
    assert (await phone.get(path)).json() == added

    answer = await phone.patch(path, json={"key": "bad"})
    assert (answer.status_code, answer.json()["detail"]) == (502, "Groq did not accept the key.")
    assert (await phone.patch(path, json={"model": "blind"})).json()["seesPictures"] is False

    await phone.post(f"/api/services/{other['id']}/first")
    shown = (await phone.get("/api/state")).json()["services"]
    assert [(service["name"], service["model"]) for service in shown] == [("box.test", "seeing"), ("Groq", "blind")]
    await phone.delete(path)
    assert len(services.all()) == 1
    assert (await phone.get(path)).status_code == 404
    assert (await phone.post("/api/services", json={"kind": "nonsense"})).status_code == 422


async def test_google_home_from_the_app(phone, rawmote):
    assert (await phone.get("/api/google")).json() == {"home": None}, "not without a public address"
    made = (await phone.post("/api/google/code")).json()
    assert rawmote.auth.code_is_valid(made["code"], "google")
    rawmote.auth.new_key("google refresh", "me")
    await phone.delete("/api/google")
    assert not rawmote.auth.keys("google refresh")


async def test_secrets_never_reach_the_app(phone, rawmote, computer, plugged, services, models):
    models.key = "the-key-of-the-service"
    service_id = await services.add("groq", models.key)
    text = (await phone.get("/api/state")).text + (await phone.get(f"/api/services/{service_id}")).text
    assert "the-key-of-the-service" not in text
    assert "0123456789abcdef" not in text
    assert "token" not in text


async def test_pages_and_headers(client):
    page = await client.get("/settings")
    assert "Rawmote" in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "immutable" in (await client.get("/assets/app.js")).headers["cache-control"]
    for path in ("/api/nothing", "/missing.png", "/..%2f..%2fdata/rawmote.db", "/%2e%2e/data/rawmote.db"):
        assert (await client.get(path)).status_code == 404, path


def test_live_updates(rawmote, key):
    async def add():
        rawmote.computers.add("Workbench", ["02:4a:6f:10:9c:3e"])

    code = rawmote.auth.new_code("phone", 5)
    begun = rawmote.auth.start_registration(code, "My phone")
    token = rawmote.auth.finish_registration(code, "My phone", begun["ticket"], key.register(begun["options"]))
    with TestClient(web.build(rawmote)) as client:
        with client.websocket_connect("/api/live") as feed:
            feed.send_text(token)
            assert feed.receive_json()["computers"] == []
            client.portal.call(add)
            assert feed.receive_json()["computers"][0]["name"] == "Workbench"
        with client.websocket_connect("/api/live") as feed:
            feed.send_text("not a token")
            with pytest.raises(WebSocketDisconnect) as closed:
                feed.receive_json()
            assert closed.value.code == 4401
        client.portal.call(asyncio.sleep, 0)
