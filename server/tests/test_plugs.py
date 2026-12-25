"""Plug logic, plus the real Tuya driver against a small plug simulator."""

import json
import socket
import threading

import pytest
import tinytuya

from rawmote.plugs import PlugError, TuyaDriver

DEVICE, KEY = "bf0123456789abcdefgh", "0123456789abcdef"


async def test_a_plug_is_only_saved_once_it_answers(rawmote, plug):
    plug.reachable = False
    with pytest.raises(PlugError, match="not on the home network"):
        await rawmote.plugs.add("Desk plug", DEVICE, KEY)
    assert rawmote.plugs.all() == []


async def test_the_address_is_found_and_followed_when_it_moves(rawmote, plug):
    plug_id = await rawmote.plugs.add("Desk plug", DEVICE, KEY)
    assert rawmote.plugs.get(plug_id)["address"] == "192.168.1.50"
    plug.address = "192.168.1.77"
    await rawmote.plugs.switch(plug_id, True, by="hand")
    assert plug.on
    assert rawmote.plugs.get(plug_id)["address"] == "192.168.1.77"


async def test_adding_the_same_plug_again_updates_it(rawmote, plug):
    first = await rawmote.plugs.add("Desk plug", DEVICE, KEY)
    second = await rawmote.plugs.add("Charger", DEVICE, "f" * 16)
    assert first == second
    assert rawmote.plugs.get(first)["name"] == "Charger"
    assert rawmote.plugs.get(first)["local_key"] == "f" * 16


async def test_what_the_app_sees(rawmote, plug):
    plug_id = await rawmote.plugs.add("Desk plug", DEVICE, KEY)
    await rawmote.plugs.switch(plug_id, True, by="hand")
    await rawmote.plugs.refresh(plug_id)
    view = rawmote.snapshot()["plugs"][0]
    assert view == {"id": plug_id, "name": "Desk plug", "online": True, "on": True, "watts": 54.3}
    assert KEY not in json.dumps(rawmote.snapshot()), "the key never leaves the server"
    plug.reachable = False
    with pytest.raises(PlugError):
        await rawmote.plugs.refresh(plug_id)
    assert rawmote.snapshot()["plugs"][0]["online"] is False


async def test_who_switched_it(rawmote, plug):
    told = []
    rawmote.plugs.on_switched.append(lambda plug_id, on, by: told.append((on, by)))
    plug_id = await rawmote.plugs.add("Desk plug", DEVICE, KEY)
    await rawmote.plugs.switch(plug_id, True, by="hand")
    await rawmote.plugs.refresh(plug_id)
    assert told == [(True, "hand")]
    plug.on = False
    await rawmote.plugs.refresh(plug_id)
    assert told[1:] == [(False, "elsewhere")]
    plug.reachable = False
    with pytest.raises(PlugError):
        await rawmote.plugs.refresh(plug_id)
    plug.reachable = plug.on = True
    await rawmote.plugs.refresh(plug_id)
    assert len(told) == 2, "a plug that comes back from an outage was not switched by anybody"


class SimulatedPlug(threading.Thread):
    """Speaks just enough of Tuya's 3.3 protocol to be switched and read."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.points = {"1": False, "18": 0, "19": 0, "20": 2310}
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]

    def run(self) -> None:
        cipher = tinytuya.AESCipher(KEY.encode())
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            with client:
                while data := client.recv(1024):
                    request = tinytuya.unpack_message(data, no_retcode=True)
                    body = request.payload.removeprefix(b"3.3" + b"\0" * 12)
                    if request.cmd == tinytuya.CONTROL:
                        self.points.update(json.loads(cipher.decrypt(body, False))["dps"])
                        self.points["19"] = 543 if self.points["1"] else 0
                    payload = cipher.encrypt(json.dumps({"devId": DEVICE, "dps": self.points}).encode(), False)
                    answer = tinytuya.TuyaMessage(request.seqno, request.cmd, 0, payload, 0, True, tinytuya.PREFIX_VALUE, False)
                    client.sendall(tinytuya.pack_message(answer._replace(payload=b"\0\0\0\0" + payload)))


@pytest.fixture
def simulated(monkeypatch):
    plug = SimulatedPlug()
    plug.start()
    real = tinytuya.OutletDevice
    monkeypatch.setattr(tinytuya, "OutletDevice", lambda *args, **options: real(*args, **options, port=plug.port))
    yield plug
    plug.server.close()


def test_the_driver_switches_and_reads_a_plug(simulated):
    driver, plug = TuyaDriver(), {"device_id": DEVICE, "local_key": KEY, "address": "127.0.0.1", "version": "3.3"}
    assert driver.read(plug)["1"] is False
    driver.write(plug, True)
    assert simulated.points["1"] is True
    assert driver.read(plug)["19"] == 543
    driver.write(plug, False)
    assert simulated.points["1"] is False


def test_the_driver_reports_a_plug_that_is_gone():
    with socket.create_server(("127.0.0.1", 0)) as closed:
        port = closed.getsockname()[1]
    driver = TuyaDriver()
    real = tinytuya.OutletDevice
    driver._device = lambda plug: real(
        DEVICE, address="127.0.0.1", local_key=KEY, version=3.3, port=port, connection_timeout=1, connection_retry_limit=1
    )
    with pytest.raises(PlugError, match="not answering"):
        driver.read({})
