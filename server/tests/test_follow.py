"""Computers that go on and off with their plug, whoever switches it."""

import asyncio

import pytest
from conftest import eventually


@pytest.fixture
async def following(rawmote, computer, plugged, plug, monkeypatch):
    """Returns how the plug gets switched by something else, such as a loudspeaker."""
    monkeypatch.setattr("rawmote.follow.Followers.GRACE", 0.2)
    rawmote.store.update("computers", computer.id, follow_plug=1)
    await rawmote.plugs.refresh(plugged)

    async def switch(on: bool) -> None:
        plug.on = on
        await rawmote.plugs.refresh(plugged)

    return switch


async def switched_on(rawmote, computer, following, **state):
    """The computer runs, and its plug is on."""
    await computer.connect(**{"battery": {"percent": 80, "charging": True}, **state})
    await following(True)


async def test_the_computer_comes_up_with_the_plug(rawmote, computer, following):
    await following(True)
    await eventually(lambda: rawmote.sent)
    await computer.connect()
    await eventually(lambda: rawmote.notes)
    assert rawmote.notes[0]["title"] == "Workbench is on"


async def test_it_shuts_down_with_the_plug(rawmote, computer, following):
    await switched_on(rawmote, computer, following)
    await following(False)
    await eventually(lambda: not rawmote.computers.is_connected(computer.id))
    assert [message["do"] for message in computer.asked] == ["countdown", "shutdown"]
    assert "shuts down in" in computer.asked[0]["text"]
    await eventually(lambda: not rawmote.power.jobs)
    assert not rawmote.notes


async def test_somebody_at_the_computer_can_object(rawmote, computer, following):
    computer.answers["countdown"] = {"cancelled": True}
    await switched_on(rawmote, computer, following)
    await following(False)
    await eventually(lambda: computer.was_asked("countdown"))
    await asyncio.sleep(0.1)
    assert not computer.was_asked("shutdown")


async def test_switching_it_on_again_is_an_objection_too(rawmote, computer, following):
    computer.silent = {"countdown"}
    await switched_on(rawmote, computer, following)
    await following(False)
    await eventually(lambda: computer.was_asked("countdown"))
    await following(True)
    await eventually(lambda: computer.was_asked("countdown_over"))
    await asyncio.sleep(0.4)
    assert not computer.was_asked("shutdown")


async def test_a_watch_ends_with_it(rawmote, computer, following):
    await switched_on(rawmote, computer, following)
    watch_id = await rawmote.watches.begin(computer.id, "", 15, "sleep", True)
    await following(False)
    await eventually(lambda: rawmote.watches.get(watch_id)["ended_at"])


@pytest.mark.parametrize(("allowed", "forced"), [(0, False), (1, True)])
async def test_a_locked_computer_is_only_forced_if_that_is_wanted(rawmote, computer, following, allowed, forced):
    rawmote.store.update("computers", computer.id, force_locked=allowed)
    if not allowed:
        computer.answers["shutdown"] = {"ok": False, "error": "It is locked, so open programs cannot speak up about unsaved work."}
        computer.goes_down = False
    await switched_on(rawmote, computer, following, session="locked")
    await following(False)
    await eventually(lambda: computer.was_asked("shutdown"))
    assert computer.asked[-1]["force"] is forced
    if not allowed:
        await eventually(lambda: rawmote.notes)
        assert rawmote.notes[0]["title"] == "Workbench needs you"
        assert "unsaved work" in rawmote.notes[0]["body"]


async def test_nothing_is_done_without_a_battery(rawmote, computer, following):
    await switched_on(rawmote, computer, following, battery=None)
    await following(False)
    await asyncio.sleep(0.1)
    assert not computer.asked


async def test_only_if_it_is_switched_on_and_only_for_others(rawmote, computer, plugged, following):
    await rawmote.plugs.switch(plugged, True, by="hand")
    await rawmote.plugs.switch(plugged, False, by="job")
    rawmote.store.update("computers", computer.id, follow_plug=0)
    await following(True)
    await asyncio.sleep(0.1)
    assert not rawmote.sent
    assert not rawmote.power.jobs


async def test_a_plug_that_lags_behind_is_not_somebody_else(rawmote, computer, plugged, plug, following, monkeypatch):
    """Right after being switched, a plug can still report how it was before."""
    monkeypatch.setattr("rawmote.plugs.Plugs.SETTLES", 0.2)
    await rawmote.plugs.switch(plugged, True, by="job")
    await rawmote.plugs.switch(plugged, False, by="job")
    await following(True)
    assert rawmote.plugs.known_off(plugged)
    await following(False)
    await asyncio.sleep(0.25)
    assert not rawmote.sent, "it would have switched the computer on right after cutting its power"
    await following(True)
    await eventually(lambda: rawmote.sent)


async def test_plugs_that_are_followed_are_looked_at_more_often(rawmote, computer, following):
    assert rawmote._plug_pause() == 5
    rawmote.store.update("computers", computer.id, follow_plug=0)
    assert rawmote._plug_pause() == 60


async def test_a_computer_that_does_not_come_up_is_reported(rawmote, computer, following):
    await following(True)
    await eventually(lambda: rawmote.notes)
    assert rawmote.notes[0]["body"] == "Workbench did not wake up."
