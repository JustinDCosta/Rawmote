"""The widget on a phone's home screen: getting it, connecting it, and what its buttons do."""

import hashlib
import io
import struct
import time
import zipfile

import httpx
import pytest
from conftest import ORIGIN, eventually
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from rawmote import web
from rawmote.app import Rawmote
from rawmote.judge import Verdict


@pytest.fixture
async def anyone(rawmote):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=web.build(rawmote)), base_url=ORIGIN) as client:
        yield client


def session_for(rawmote, name: str) -> str:
    rawmote.store.insert("passkeys", id=name, public_key=b"", sign_count=0, label=name, created_at=1.0)
    return rawmote.auth._open_session(name)


def as_owner(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def phone(rawmote) -> dict[str, str]:
    return as_owner(session_for(rawmote, "phone"))


@pytest.fixture
async def widget(anyone, phone):
    """Returns a function that does what the widget does: look, or tap a button."""
    key = (await anyone.post("/api/widget", headers=phone)).json()["key"]

    async def send(button: str = "", computer: str = "", **more) -> httpx.Response:
        if not button:
            return await anyone.get("/api/widget/state", headers=as_owner(key))
        return await anyone.post("/api/widget/tap", headers=as_owner(key), json={"button": button, "computer": computer, **more})

    send.key = key
    return send


# Getting it -----------------------------------------------------------------------------


def parts(packed: bytes) -> list[bytes]:
    """Split what is written as a row of lengths and contents."""
    found = []
    while packed:
        (length,) = struct.unpack_from("<I", packed)
        assert len(packed) >= 4 + length
        found.append(packed[4 : 4 + length])
        packed = packed[4 + length :]
    return found


def check_signature(apk: bytes) -> bytes:
    """What Android does before it installs an app. Returns the certificate it was signed with."""
    end = apk.rindex(b"PK\x05\x06")
    (listing,) = struct.unpack_from("<I", apk, end + 16)
    assert apk[listing - 16 : listing] == b"APK Sig Block 42"
    (size,) = struct.unpack_from("<Q", apk, listing - 24)
    begin = listing - size - 8
    assert struct.unpack_from("<Q", apk, begin) == (size,)
    length, scheme = struct.unpack_from("<QI", apk, begin + 8)
    assert (scheme, length) == (0x7109871A, size - 32)

    (signers,) = parts(apk[begin + 20 : begin + 16 + length])
    (signer,) = parts(signers)
    signed, signatures, public = parts(signer)
    (signature,) = parts(signatures)
    assert signature[:4] == struct.pack("<I", 0x0103)
    key = serialization.load_der_public_key(public)
    key.verify(parts(signature[4:])[0], signed, padding.PKCS1v15(), hashes.SHA256())

    digests, certificates, _ = parts(signed)
    (certificate,) = parts(certificates)
    assert x509.load_der_x509_certificate(certificate).public_key() == key
    record = bytearray(apk[end:])
    struct.pack_into("<I", record, 16, begin)
    chunks = [
        section[at : at + 2**20] for section in (apk[:begin], apk[listing:end], bytes(record)) for at in range(0, len(section), 2**20)
    ]
    hashed = b"".join(hashlib.sha256(b"\xa5" + struct.pack("<I", len(chunk)) + chunk).digest() for chunk in chunks)
    (digest,) = parts(digests)
    assert parts(digest[4:]) == [hashlib.sha256(b"\x5a" + struct.pack("<I", len(chunks)) + hashed).digest()]
    return certificate


async def test_the_app_is_signed_and_keeps_its_signature(settings, anyone):
    contents = {"AndroidManifest.xml": b"manifest", "classes.dex": bytes(3 * 2**20 + 5)}
    with zipfile.ZipFile(settings.widget, "w") as unsigned:
        for name, content in contents.items():
            unsigned.writestr(name, content)
    answer = await anyone.get("/api/widget/rawmote.apk")
    assert answer.headers["content-type"] == "application/vnd.android.package-archive"
    with zipfile.ZipFile(io.BytesIO(answer.content)) as signed:
        assert {name: signed.read(name) for name in signed.namelist()} == contents
    # Android only updates an app if the new version comes from the same place.
    assert check_signature(answer.content) == check_signature(Rawmote(settings).widget.package)


# Connecting it --------------------------------------------------------------------------


async def test_the_key_opens_nothing_but_the_widget(widget, anyone):
    assert (await widget()).status_code == 200
    for path in ("/api/state", "/api/activity", "/api/phones", "/api/services/offers", "/api/widget"):
        assert (await anyone.get(path, headers=as_owner(widget.key))).status_code == 401, path


async def test_a_session_does_not_open_the_widget(anyone, phone):
    assert (await anyone.get("/api/widget/state", headers=phone)).status_code == 401


async def test_the_app_knows_whether_the_widget_is_connected(widget, anyone, phone):
    assert (await anyone.get("/api/widget", headers=phone)).json() == {"connected": False}
    await widget()
    assert (await anyone.get("/api/widget", headers=phone)).json() == {"connected": True}
    await anyone.delete("/api/widget", headers=phone)
    assert (await anyone.get("/api/widget", headers=phone)).json() == {"connected": False}
    assert (await widget()).status_code == 401


async def test_a_new_key_replaces_the_old_one_once_it_is_used(widget, anyone, phone):
    await widget()
    new = (await anyone.post("/api/widget", headers=phone)).json()["key"]
    assert (await widget()).status_code == 200  # whoever changes their mind keeps a widget that works
    assert (await anyone.get("/api/widget/state", headers=as_owner(new))).status_code == 200
    assert (await widget()).status_code == 401


async def test_a_key_nobody_used_expires_but_a_used_one_stays(rawmote, anyone, phone, widget, monkeypatch):
    await widget()
    other = as_owner(session_for(rawmote, "tablet"))
    unused = (await anyone.post("/api/widget", headers=other)).json()["key"]
    later = time.time() + 3601
    monkeypatch.setattr(time, "time", lambda: later)
    assert (await anyone.get("/api/widget/state", headers=as_owner(unused))).status_code == 401
    assert (await widget()).status_code == 200


async def test_the_key_goes_with_the_phone(rawmote, anyone, phone, widget):
    await widget()
    other = session_for(rawmote, "tablet")
    second = (await anyone.post("/api/widget", headers=as_owner(other))).json()["key"]
    assert (await anyone.get("/api/widget/state", headers=as_owner(second))).status_code == 200
    assert (await anyone.delete("/api/phones/phone", headers=as_owner(other))).status_code == 200
    assert (await widget()).status_code == 401
    assert (await anyone.get("/api/widget/state", headers=as_owner(second))).status_code == 200
    await anyone.post("/api/sign-out", headers=as_owner(other))
    assert (await anyone.get("/api/widget/state", headers=as_owner(second))).status_code == 401


# What it shows --------------------------------------------------------------------------


async def test_what_it_shows(widget, rawmote, computer, plugged):
    assert (await widget()).json() == {
        "computers": [
            {
                "id": computer.id,
                "name": "Workbench",
                "text": "Not connected",
                "on": False,
                "busy": False,
                "locked": False,
                "canUnlock": False,
                "canLock": False,
                "canSleep": True,
                "plug": False,
            }
        ],
        "lookAgain": 0,
    }
    await computer.connect(battery={"percent": 84, "charging": False})
    shown = (await widget()).json()["computers"][0]
    assert (shown["text"], shown["on"], shown["canLock"]) == ("On, 84 %", True, True)
    rawmote.computers.heard(computer.link, {"type": "session", "session": "locked"})
    shown = (await widget()).json()["computers"][0]
    assert (shown["text"], shown["on"], shown["canLock"], shown["locked"]) == ("Locked, 84 %", True, False, True)


async def test_turning_on_and_off(widget, rawmote, computer, plugged, plug):
    answer = (await widget("up", computer.id)).json()
    assert (answer["computers"][0]["text"], answer["computers"][0]["busy"], answer["lookAgain"]) == ("Turning on", True, 4)
    await eventually(lambda: rawmote.sent)
    await computer.connect(battery={"percent": 84, "charging": True})
    await eventually(lambda: not rawmote.power.jobs)
    answer = (await widget()).json()
    assert (answer["computers"][0]["text"], answer["computers"][0]["plug"], answer["lookAgain"]) == ("On, 84 %", True, 0)

    assert (await widget("sleep", computer.id)).json()["computers"][0]["text"] == "Going to sleep"
    await eventually(lambda: rawmote.power.counting_down)
    # Down already. That the plug follows in a moment is no reason to wait with turning it on again.
    answer = (await widget()).json()
    assert (answer["computers"][0]["text"], answer["computers"][0]["busy"], answer["lookAgain"]) == ("Asleep", False, 4)
    await eventually(lambda: not plug.on and not rawmote.power.jobs)


async def test_a_locked_computer_goes_down_by_force_only(widget, computer):
    await computer.connect(session="locked")
    await widget("shutdown", computer.id, force=True)
    await eventually(lambda: computer.was_asked("shutdown"))
    assert computer.asked[-1]["force"] is True


async def test_locking(widget, computer):
    await computer.connect()
    answer = await widget("lock", computer.id)
    assert computer.was_asked("lock")
    assert answer.json()["lookAgain"] == 4  # Windows says that it is locked only a moment later


async def test_switching_the_plug(widget, rawmote, computer, plugged, plug):
    assert (await widget("plug-on", computer.id)).json()["computers"][0]["plug"] is True
    assert plug.on
    await computer.connect(battery={"percent": 50, "charging": True})
    assert (await widget("plug-off", computer.id)).json()["computers"][0]["plug"] is False
    assert not plug.on


async def test_it_does_not_cut_the_power_of_a_running_computer(widget, computer, plugged, plug):
    """What the widget shows can be a quarter of an hour old."""
    await widget("plug-on", computer.id)
    await computer.connect(battery=None)
    answer = await widget("plug-off", computer.id)
    assert (answer.status_code, answer.json()["detail"]) == (409, "Workbench is on and has no battery.")
    assert plug.on


async def test_a_computer_without_a_plug(widget, computer):
    assert (await widget()).json()["computers"][0]["plug"] is None
    assert (await widget("plug-on", computer.id)).status_code == 404


async def test_a_problem_is_told_on_the_phone(widget, rawmote, computer):
    await widget("up", computer.id)
    await eventually(lambda: rawmote.notes)
    assert rawmote.notes[0]["title"] == "Workbench needs you"
    answer = (await widget()).json()
    assert (answer["computers"][0]["text"], answer["computers"][0]["busy"], answer["lookAgain"]) == ("Needs you", False, 0)


async def test_what_cannot_be_done_is_explained(widget, computer):
    answer = await widget("sleep", computer.id)
    assert (answer.status_code, answer.json()["detail"]) == (409, "The computer is not connected.")


async def test_while_a_job_is_watched(widget, rawmote, computer):
    verdicts = [Verdict("working", "Steam at 62 %", "text")]

    async def judge(*_):
        return verdicts[-1]

    rawmote.judge.decide = judge
    await computer.connect(battery={"percent": 84, "charging": True})
    watch_id = await rawmote.watches.begin(computer.id, "Forza installs", 15, "sleep", False)
    await eventually(lambda: rawmote.watches.view(computer.id)["checks"])
    assert (await widget()).json()["computers"][0]["text"] == "On, watching"
    verdicts.append(Verdict("finished", "Steam is done", "text"))
    rawmote.watches.look_now(watch_id)
    await eventually(lambda: rawmote.watches.get(watch_id)["status"] == "leaving")
    answer = (await widget()).json()
    assert (answer["computers"][0]["text"], answer["computers"][0]["busy"], answer["lookAgain"]) == ("Going to sleep", True, 4)
