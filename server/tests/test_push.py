import json
from types import SimpleNamespace

import pytest
from conftest import eventually
from pywebpush import WebPushException

from rawmote.push import Push

PHONE = {"endpoint": "https://push.example.com/send/secret-address", "keys": {"p256dh": "x", "auth": "y"}}


@pytest.fixture
def push(rawmote, monkeypatch):
    """The real sender with a prepared outcome for each attempt instead of a network."""
    monkeypatch.setattr(Push, "RETRY_AFTER", (0.01, 0.01))
    push = Push(rawmote.store, "mailto:admin@example.com")
    rawmote.store.insert("passkeys", id="k", label="Phone", public_key=b"", sign_count=0, created_at=0)
    push.subscribe("k", PHONE)
    push.outcomes, push.sent = [], []

    def deliver(subscription, payload, **_):
        push.sent.append(json.loads(payload))
        outcome = push.outcomes.pop(0) if push.outcomes else None
        if outcome:
            raise outcome

    monkeypatch.setattr("rawmote.push.webpush", deliver)
    return push


def refusal(status):
    return WebPushException(f"Push failed: {status}", response=SimpleNamespace(status_code=status, text="no"))


def phones(push):
    return push.store.all("SELECT endpoint FROM subscriptions")


async def test_a_short_network_failure_does_not_lose_a_notification(push, caplog):
    push.outcomes = [OSError("cannot look up https://push.example.com/send/secret-address"), refusal(503)]
    await push.send("Finished", "Steam is done", tag="t")
    await eventually(lambda: len(push.sent) == 3)
    assert {note["title"] for note in push.sent} == {"Finished"}
    assert not push.outcomes
    assert "secret-address" not in caplog.text


async def test_it_gives_up_in_the_end_and_says_so_without_the_address(push, caplog):
    push.outcomes = [OSError("https://push.example.com/send/secret-address")] * 3
    await push.send("Finished", "Steam is done", tag="t")
    await eventually(lambda: "not delivered" in caplog.text)
    assert len(push.sent) == 3
    assert "push.example.com" in caplog.text
    assert "secret-address" not in caplog.text


async def test_a_phone_without_the_app_is_forgotten(push):
    push.outcomes = [refusal(410)]
    await push.send("Finished", "Steam is done", tag="t")
    await eventually(lambda: not phones(push))
    assert len(push.sent) == 1


async def test_a_refusal_is_not_repeated(push, caplog):
    push.outcomes = [refusal(403)]
    await push.send("Finished", "Steam is done", tag="t")
    await eventually(lambda: "not delivered" in caplog.text)
    assert len(push.sent) == 1
    assert phones(push)
