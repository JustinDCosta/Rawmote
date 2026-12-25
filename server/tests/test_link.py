"""The door for the computers."""

import hashlib
import ssl

import httpx
import pytest
from conftest import ORIGIN
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from rawmote import link


@pytest.fixture
def door(rawmote):
    with TestClient(link.build(rawmote)) as client:
        yield client


def pair(rawmote, door, **changes):
    body = {"code": rawmote.auth.new_code("computer", 5), "name": "Workbench", "macs": ["02-4A-6F-10-9C-3E"], **changes}
    return door.post("/pair", json=body)


def test_the_certificate_is_made_once_and_kept_private(settings):
    first = link.certificate(settings.data_dir, "192.168.1.10")
    second = link.certificate(settings.data_dir, "192.168.1.10")
    assert first == second
    assert first.key_file.stat().st_mode & 0o777 == 0o600
    der = ssl.PEM_cert_to_DER_cert(first.cert_file.read_text())
    assert first.fingerprint == hashlib.sha256(der).hexdigest()


def test_the_install_script_is_filled_in(rawmote, door):
    code = rawmote.auth.new_code("computer", 5)
    script = door.get(f"/install/{code}")
    assert script.text.startswith("\ufeff")
    assert f"code={code}" in script.text
    assert f"exe={hashlib.sha256(b'agent').hexdigest()}" in script.text
    assert "server=https://192.168.1.10:8421" in script.text
    assert "@" not in script.text


def test_the_install_command_can_be_repeated_until_it_expires(rawmote, door):
    code = rawmote.auth.new_code("computer", 5)
    assert pair(rawmote, door, code=code).status_code == 200
    assert f"code={code}" in door.get(f"/install/{code}").text
    for unknown in ("AAAA-BBBB-CCCC", rawmote.auth.new_code("computer", -1), rawmote.auth.new_code("phone", 5)):
        assert "has expired" in door.get(f"/install/{unknown}").text


def test_the_install_command_pins_the_certificate(rawmote):
    command = rawmote.install_command(minutes=5)
    assert f'--pinnedpubkey "sha256//{rawmote.certificate.key_pin}"' in command
    assert "\n" not in command


def test_only_program_files_are_handed_out(door):
    assert door.get("/files/RawmoteAgent.exe").content == b"agent"
    assert door.get("/files/install.ps1").status_code == 404
    assert door.get("/files/..%2Fdata%2Frawmote.db").status_code == 404


def test_pairing_works_once_per_code(rawmote, door):
    code = rawmote.auth.new_code("computer", 5)
    assert pair(rawmote, door, code=code).status_code == 200
    assert pair(rawmote, door, code=code).status_code == 403
    assert len(rawmote.computers.all()) == 1
    assert pair(rawmote, door, macs=["nonsense"]).status_code == 422


def test_a_connection_from_hello_to_sleep(rawmote, door):
    token = pair(rawmote, door).json()["token"]
    with door.websocket_connect("/link", headers={"Authorization": f"Bearer {token}"}) as socket:
        socket.send_json(
            {
                "type": "hello",
                "version": "1.0.0",
                "os": "Windows 11 Home",
                "session": "signin",
                "macs": ["02:4a:6f:10:9c:3e"],
                "battery": {"percent": 82, "charging": True},
            }
        )
        socket.send_json({"type": "state", "session": "unlocked"})

        async def ask():
            computer_id = rawmote.computers.all()[0]["id"]
            await rawmote.computers.until(computer_id, connected=True, seconds=2)
            return await rawmote.computers.link(computer_id).ask("lock")

        future = door.portal.start_task_soon(ask)
        request = socket.receive_json()
        assert request["do"] == "lock"
        socket.send_json({"type": "answer", "id": request["id"], "ok": True})
        assert future.result(3)["ok"]
        view = rawmote.snapshot()["computers"][0]
        assert (view["state"], view["os"], view["battery"]["percent"]) == ("on", "Windows 11 Home", 82)
        socket.send_json({"type": "down", "reason": "sleep"})
        socket.send_json({"type": "state", "session": "locked"})
    assert rawmote.snapshot()["computers"][0]["state"] == "asleep"


def test_strangers_cannot_connect(door):
    with pytest.raises(WebSocketDisconnect), door.websocket_connect("/link", headers={"Authorization": "Bearer wrong"}):
        pass
    assert door.get("/phones").status_code == 401


def test_the_computer_learns_which_phones_exist(rawmote, door, key):
    code = rawmote.auth.new_code("phone", 5)
    begun = rawmote.auth.start_registration(code, "My phone")
    rawmote.auth.finish_registration(code, "My phone", begun["ticket"], key.register(begun["options"]))
    token = pair(rawmote, door).json()["token"]
    answer = door.get("/phones", headers={"Authorization": f"Bearer {token}"}).json()
    assert (answer["origin"], answer["rpId"]) == (ORIGIN, "home.example.ts.net")
    assert answer["phones"][0]["label"] == "My phone"
    assert len(httpx.QueryParams({"x": answer["phones"][0]["x"]})["x"]) == 43
