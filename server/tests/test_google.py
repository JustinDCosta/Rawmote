"""Google Home: linking it, and what happens when somebody speaks to it."""

import dataclasses
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from conftest import eventually

from rawmote import google
from rawmote.app import Rawmote
from rawmote.plugs import PlugError

BACK = "https://oauth-redirect.googleusercontent.com/r/rawmote-1234"


@pytest.fixture
def settings(settings):
    return dataclasses.replace(settings, public_url="https://home.example.ts.net:8443/rawmote")


@pytest.fixture
async def outside(rawmote: Rawmote, monkeypatch):
    """Somebody on the internet."""
    monkeypatch.setattr(google.GoogleHome, "QUICK", 0.2)
    transport = httpx.ASGITransport(app=google.build(rawmote))
    async with httpx.AsyncClient(transport=transport, base_url="https://home.example.ts.net:8443") as client:
        yield client


def question(rawmote, **changes):
    asked = {"client_id": rawmote.google.client["id"], "redirect_uri": BACK, "response_type": "code", "state": "st/ate=1", **changes}
    return "/authorize", asked


async def allow(rawmote, outside) -> str:
    """Go through the page as the owner. Returns what Google gets."""
    path, asked = question(rawmote)
    answer = await outside.post(path, params=asked, data={"code": rawmote.auth.new_code("google", 5).lower()})
    assert answer.status_code == 303
    back = urlsplit(answer.headers["location"])
    assert f"{back.scheme}://{back.netloc}{back.path}" == BACK
    assert parse_qs(back.query)["state"] == ["st/ate=1"]
    return parse_qs(back.query)["code"][0]


async def trade(rawmote, outside, **form):
    client = rawmote.google.client
    return await outside.post("/token", data={"client_id": client["id"], "client_secret": client["secret"], **form})


@pytest.fixture
async def say(rawmote, outside):
    """Returns a function that sends what Google sends for a spoken command."""
    code = await allow(rawmote, outside)
    tokens = (await trade(rawmote, outside, grant_type="authorization_code", code=code, redirect_uri=BACK)).json()

    async def send(intent: str, payload: dict | None = None) -> dict:
        body = {"requestId": "r1", "inputs": [{"intent": f"action.devices.{intent}", "payload": payload or {}}]}
        answer = await outside.post("/commands", json=body, headers={"Authorization": f"Bearer {tokens['access_token']}"})
        assert answer.json()["requestId"] == "r1"
        return answer.json()["payload"]

    async def order(device: str, command: str, **params) -> dict:
        execution = [{"command": f"action.devices.commands.{command}", "params": params}]
        answer = await send("EXECUTE", {"commands": [{"devices": [{"id": device}], "execution": execution}]})
        return answer["commands"][0]

    send.on = lambda device: order(device, "OnOff", on=True)
    send.off = lambda device: order(device, "OnOff", on=False)
    send.scene = lambda device: order(device, "ActivateScene", deactivate=False)
    send.tokens = tokens
    return send


# Linking ----------------------------------------------------------------------------


async def test_the_page_explains_itself(rawmote, outside):
    path, asked = question(rawmote)
    page = await outside.get(path, params=asked)
    assert page.status_code == 200
    assert "It cannot unlock them" in page.text
    assert "<script" not in page.text
    assert "form-action 'self' https://oauth-redirect.googleusercontent.com" in page.headers["content-security-policy"]


@pytest.mark.parametrize(
    "changes",
    [
        {"client_id": "somebody-else"},
        {"response_type": "token"},
        {"redirect_uri": "https://evil.example/r/rawmote-1234"},
        {"redirect_uri": "https://oauth-redirect.googleusercontent.com.evil.example/r/rawmote"},
        {"redirect_uri": f"{BACK}/../../else"},
    ],
)
async def test_only_google_can_ask(rawmote, outside, changes):
    path, asked = question(rawmote, **changes)
    code = rawmote.auth.new_code("google", 5)
    for answer in (await outside.get(path, params=asked), await outside.post(path, params=asked, data={"code": code})):
        assert answer.status_code == 400
        assert "<form" not in answer.text
    assert rawmote.auth.code_is_valid(code, "google"), "and the code is still good"


async def test_a_wrong_code_links_nothing(rawmote, outside, monkeypatch):
    monkeypatch.setattr(google, "WRONG_CODE_PAUSE", 0)
    path, asked = question(rawmote)
    for wrong in ("", "AAAA-BBBB-CCCC", rawmote.auth.new_code("phone", 5)):
        answer = await outside.post(path, params=asked, data={"code": wrong})
        assert answer.status_code == 400
        assert "not valid" in answer.text


async def test_a_link_can_be_traded_in_once(rawmote, outside):
    code = await allow(rawmote, outside)
    first = await trade(rawmote, outside, grant_type="authorization_code", code=code)
    assert first.json().keys() == {"token_type", "access_token", "refresh_token", "expires_in"}
    second = await trade(rawmote, outside, grant_type="authorization_code", code=code)
    assert (second.status_code, second.json()) == (400, {"error": "invalid_grant"})
    assert rawmote.google.view()["links"] == 1


async def test_tokens_are_renewed(rawmote, outside, say):
    renewed = (await trade(rawmote, outside, grant_type="refresh_token", refresh_token=say.tokens["refresh_token"])).json()
    assert renewed.keys() == {"token_type", "access_token", "expires_in"}
    assert renewed["access_token"] != say.tokens["access_token"]


@pytest.mark.parametrize(
    "form",
    [
        {"client_secret": "guessed"},
        {"client_secret": "gèssed"},
        {"client_id": "somebody-else"},
        {"grant_type": "password"},
        {"refresh_token": "guessed"},
    ],
)
async def test_nobody_else_gets_tokens(rawmote, outside, say, form):
    asked = {"grant_type": "refresh_token", "refresh_token": say.tokens["refresh_token"], **form}
    assert (await trade(rawmote, outside, **asked)).status_code == 400


async def test_a_link_is_only_good_where_it_was_asked_for(rawmote, outside):
    code = await allow(rawmote, outside)
    elsewhere = await trade(rawmote, outside, grant_type="authorization_code", code=code, redirect_uri=f"{BACK}5")
    assert elsewhere.status_code == 400


async def test_commands_need_a_token(rawmote, outside, say):
    body = {"requestId": "r1", "inputs": [{"intent": "action.devices.SYNC"}]}
    for token in ("", "guessed", say.tokens["refresh_token"]):
        assert (await outside.post("/commands", json=body, headers={"Authorization": f"Bearer {token}"})).status_code == 401
    rawmote.store.run("UPDATE keys SET expires_at = 1 WHERE kind = 'google access'")
    answer = await outside.post("/commands", json=body, headers={"Authorization": f"Bearer {say.tokens['access_token']}"})
    assert answer.status_code == 401


@pytest.mark.parametrize("body", [b"", b"[]", b"{}", b'{"requestId": "1", "inputs": []}', b"x" * 70_000])
async def test_nonsense_is_turned_away(outside, say, body):
    answer = await outside.post("/commands", content=body, headers={"Authorization": f"Bearer {say.tokens['access_token']}"})
    assert answer.status_code == 400


async def test_nothing_else_is_reachable_from_outside(outside):
    for path in ("/", "/api/state", "/api/health", "/index.html", "/docs"):
        assert (await outside.get(path)).status_code == 404


async def test_google_can_leave_and_can_be_sent_away(rawmote, outside, say):
    another = await allow(rawmote, outside)
    await trade(rawmote, outside, grant_type="authorization_code", code=another)
    await say("DISCONNECT")
    assert rawmote.google.view()["links"] == 1, "only this one"
    rawmote.google.unlink()
    assert not rawmote.store.all("SELECT * FROM keys")


# Speaking -------------------------------------------------------------------------------


async def test_what_there_is_to_control(rawmote, computer, say):
    await computer.connect(battery={"percent": 80, "charging": True})
    found = await say("SYNC")
    laptop, *scenes = found["devices"]
    assert laptop["name"] == {"name": "Workbench", "defaultNames": ["Workbench"], "nicknames": ["Workbench", "Laptop", "PC", "Computer"]}
    assert laptop["traits"] == ["action.devices.traits.OnOff"]
    assert [scene["name"]["name"] for scene in scenes] == ["Sleep Workbench", "Restart Workbench", "Lock Workbench"]
    assert found["agentUserId"]
    rawmote.computers.add("Tower", [])
    names = [device["name"].get("nicknames") for device in (await say("SYNC"))["devices"]]
    assert [name for name in names if name] == [["Workbench"], ["Tower"]], "which PC would it be?"


async def test_how_it_is(rawmote, computer, say):
    asked = {"devices": [{"id": computer.id}, {"id": f"{computer.id}-sleep"}, {"id": "gone"}]}
    assert (await say("QUERY", asked))["devices"] == {
        computer.id: {"online": True, "status": "SUCCESS", "on": False},
        f"{computer.id}-sleep": {"online": True, "status": "SUCCESS"},
        "gone": {"online": False, "status": "ERROR", "errorCode": "deviceNotFound"},
    }
    await computer.connect()
    assert (await say("QUERY", asked))["devices"][computer.id]["on"] is True


async def test_turn_on_the_laptop(rawmote, computer, plugged, plug, say):
    assert await say.on(computer.id) == {"ids": [computer.id], "status": "SUCCESS", "states": {"online": True, "on": True}}
    assert (await say("QUERY", {"devices": [{"id": computer.id}]}))["devices"][computer.id]["on"] is True, "it is on its way"
    await eventually(lambda: plug.on and rawmote.sent)
    started = rawmote.power.jobs[computer.id]["startedAt"]
    assert (await say.on(computer.id))["status"] == "SUCCESS"
    assert rawmote.power.jobs[computer.id]["startedAt"] == started, "saying it twice does not start over"
    await computer.connect()
    await eventually(lambda: rawmote.notes)
    assert rawmote.notes[0]["title"] == "Workbench is on"
    assert (await say.on(computer.id))["errorCode"] == "alreadyOn"


async def test_turn_on_a_laptop_that_runs_on_battery(rawmote, computer, plugged, plug, say):
    await computer.connect()
    assert (await say.on(computer.id))["status"] == "SUCCESS"
    assert plug.on


async def test_turn_off_the_laptop(rawmote, computer, plugged, plug, say):
    plug.on = True
    await computer.connect(battery={"percent": 80, "charging": True})
    assert (await say.off(computer.id))["states"] == {"online": True, "on": False}
    await eventually(lambda: not plug.on)
    assert computer.was_asked("shutdown"), "and not sleep"
    assert not rawmote.notes
    assert (await say.off(computer.id))["errorCode"] == "alreadyOff"


async def test_turn_off_a_laptop_that_sleeps_on_a_live_plug(rawmote, computer, plugged, plug, say):
    await computer.connect()
    computer.disconnect("sleep")
    plug.on = True
    await rawmote.plugs.refresh(plugged)
    assert (await say.off(computer.id))["status"] == "SUCCESS"
    assert not plug.on


async def test_a_computer_nobody_has_heard_of_keeps_its_power(rawmote, computer, plugged, plug, say):
    await computer.connect()
    computer.disconnect()
    plug.on = True
    assert (await say.off(computer.id))["errorCode"] == "deviceOffline"
    assert plug.on


async def test_a_refusal_is_not_called_a_success(rawmote, computer, say):
    computer.answers["shutdown"] = {"ok": False, "error": "It is locked, so open programs cannot speak up about unsaved work."}
    await computer.connect(session="locked")
    assert (await say.off(computer.id))["errorCode"] == "hardError"
    await eventually(lambda: rawmote.notes)
    assert rawmote.notes[0]["title"] == "Workbench needs you"


@pytest.mark.parametrize("scene", ["sleep", "restart", "lock"])
async def test_scenes(rawmote, computer, say, scene):
    assert (await say.scene(f"{computer.id}-{scene}"))["errorCode"] == "deviceOffline"
    await computer.connect()
    assert (await say.scene(f"{computer.id}-{scene}"))["status"] == "SUCCESS"
    assert computer.was_asked(scene)


async def test_unknown_devices_and_plugs_that_do_not_answer(rawmote, computer, plugged, plug, say):
    assert (await say.on("gone"))["errorCode"] == "deviceNotFound"
    await computer.connect()
    await rawmote.plugs.refresh(plugged)
    plug.reachable = False
    assert (await say.on(computer.id))["errorCode"] == "hardError"
    with pytest.raises(PlugError):
        await rawmote.plugs.refresh(plugged)


# In the app ------------------------------------------------------------------------------


async def test_without_a_public_address_there_is_nothing(rawmote):
    rawmote.settings = dataclasses.replace(rawmote.settings, public_url="")
    assert rawmote.google.view() is None


def test_what_the_owner_copies_into_the_console(rawmote):
    shown = rawmote.google.view()
    assert shown["commandUrl"] == "https://home.example.ts.net:8443/rawmote/commands"
    assert shown == rawmote.google.view(), "the same every time"
