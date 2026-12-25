"""Fetching the key of a plug, with Tuya's cloud replaced."""

from types import SimpleNamespace

import pytest
import tuya_sharing

from rawmote.smartlife import SmartLife, SmartLifeError

LOGIN = {
    "t": 1,
    "uid": "u",
    "expire_time": 7200,
    "access_token": "a",
    "refresh_token": "r",
    "terminal_id": "t",
    "endpoint": "https://example.com",
}


def device(name: str, category: str, key: str = "0123456789abcdef"):
    return SimpleNamespace(id=f"id-{name}", name=name, category=category, local_key=key, online=True)


@pytest.fixture
def cloud(monkeypatch):
    cloud = SimpleNamespace(approved=False, devices=[])

    class LoginControl:
        def qr_code(self, client_id, schema, user_code):
            return {"success": user_code == "right", "result": {"qrcode": "abc"}}

        def login_result(self, token, client_id, user_code):
            assert (token, user_code) == ("abc", "right")
            return (True, dict(LOGIN)) if cloud.approved else (False, {})

    class Manager:
        def __init__(self, client_id, user_code, terminal_id, endpoint, tokens):
            assert (terminal_id, endpoint) == ("t", "https://example.com")
            self.device_map = {}

        def update_device_cache(self):
            self.device_map = {device.id: device for device in cloud.devices}

    monkeypatch.setattr(tuya_sharing, "LoginControl", LoginControl)
    monkeypatch.setattr(tuya_sharing, "Manager", Manager)
    return cloud


async def test_a_wrong_user_code_is_explained(cloud):
    with pytest.raises(SmartLifeError, match="did not accept that user code"):
        await SmartLife().start("wrong")


async def test_plugs_appear_once_the_code_was_scanned(cloud):
    smart_life = SmartLife()
    assert await smart_life.start("right") == "tuyaSmart--qrLogin?token=abc"
    assert await smart_life.devices() is None

    cloud.approved = True
    cloud.devices = [device("Desk plug", "cz"), device("Lamp", "dj"), device("Old plug", "cz", key="")]
    assert await smart_life.devices() == [{"deviceId": "id-Desk plug", "name": "Desk plug", "key": "0123456789abcdef", "online": True}]

    # The login is used once and then forgotten.
    with pytest.raises(SmartLifeError, match="Start again"):
        await smart_life.devices()


async def test_a_plug_in_an_unknown_category_is_not_hidden(cloud):
    smart_life = SmartLife()
    await smart_life.start("right")
    cloud.approved = True
    cloud.devices = [device("Desk plug", "something new")]
    assert [found["name"] for found in await smart_life.devices()] == ["Desk plug"]
