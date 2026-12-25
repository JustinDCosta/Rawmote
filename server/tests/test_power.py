import asyncio
import time

import pytest
from conftest import eventually


def last_event(rawmote):
    return rawmote.store.one("SELECT text FROM events ORDER BY id DESC LIMIT 1")["text"]


async def test_turning_on_powers_the_plug_first_then_signals(rawmote, computer, plugged, plug):
    up = asyncio.create_task(rawmote.power.up(computer.id))
    await eventually(lambda: rawmote.sent)
    assert plug.history == [True]
    assert rawmote.sent[0] == (("02:4a:6f:10:9c:3e",), "192.168.1.255")
    assert rawmote.snapshot()["computers"][0]["job"]["step"] == "signal"
    await computer.connect(session="signin")
    assert await up
    assert rawmote.snapshot()["computers"][0]["job"] is None
    assert rawmote.snapshot()["computers"][0]["state"] == "signin"
    assert rawmote.notes[0]["title"] == "Workbench is on"


async def test_the_signal_repeats_until_it_answers(rawmote, computer):
    up = asyncio.create_task(rawmote.power.up(computer.id))
    await eventually(lambda: len(rawmote.sent) >= 3)
    await computer.connect()
    assert await up


async def test_a_dead_plug_does_not_stop_the_wake_signal(rawmote, computer, plugged, plug):
    plug.reachable = False
    up = asyncio.create_task(rawmote.power.up(computer.id))
    await eventually(lambda: rawmote.sent)
    assert "Trying the wake signal anyway" in rawmote.power.jobs[computer.id]["note"]
    await computer.connect()
    assert await up


async def test_no_answer_is_reported(rawmote, computer):
    assert not await rawmote.power.up(computer.id)
    assert rawmote.power.jobs[computer.id]["error"] == "Workbench did not wake up."
    assert not rawmote.power.busy(computer.id)
    rawmote.power.dismiss(computer.id)
    assert computer.id not in rawmote.power.jobs


async def test_sleep_cuts_the_plug_after_the_computer_is_gone(rawmote, computer, plugged, plug):
    plug.on = True
    await computer.connect()
    down = asyncio.create_task(rawmote.power.down(computer.id, "sleep", cut_plug=True))
    await eventually(lambda: rawmote.power.jobs.get(computer.id, {}).get("step") == "plug")
    assert plug.on, "the plug must stay on until the computer has had time to leave"
    assert await down
    assert not plug.on
    assert rawmote.snapshot()["computers"][0]["state"] == "asleep"


@pytest.mark.parametrize(("battery", "wait"), [({"percent": 80, "charging": True}, 0.1), (None, 0.4)])
async def test_a_computer_without_a_battery_gets_more_time(rawmote, computer, plugged, plug, battery, wait):
    plug.on = True
    await computer.connect(battery=battery)
    down = asyncio.create_task(rawmote.power.down(computer.id, "shutdown", cut_plug=True))
    await eventually(lambda: rawmote.power.jobs.get(computer.id, {}).get("step") == "plug")
    assert rawmote.power.jobs[computer.id]["until"] == pytest.approx(time.time() + wait, abs=0.05)
    assert await down
    assert not plug.on


async def test_the_plug_stays_on_when_the_computer_will_not_leave(rawmote, computer, plugged, plug):
    plug.on = True
    computer.goes_down = False
    await computer.connect()
    assert not await rawmote.power.down(computer.id, "shutdown", cut_plug=True)
    job = rawmote.power.jobs[computer.id]
    assert "keeping Workbench from going down" in job["error"]
    assert job["canForce"]
    assert plug.on


async def test_the_plug_stays_on_when_the_computer_comes_straight_back(rawmote, computer, plugged, plug):
    plug.on = True
    await computer.connect()
    down = asyncio.create_task(rawmote.power.down(computer.id, "sleep", cut_plug=True))
    await eventually(lambda: rawmote.power.jobs.get(computer.id, {}).get("step") == "plug")
    await computer.connect()
    assert not await down
    assert plug.on
    assert computer.id not in rawmote.power.jobs, "it is in use again, so there is nothing to decide"
    assert last_event(rawmote) == "Workbench came straight back on, so the plug stays on"


async def test_a_plug_that_stayed_on_is_no_problem_once_the_computer_is_back(rawmote, computer, plugged, plug):
    plug.on = True
    await computer.connect()
    plug.reachable = False
    assert not await rawmote.power.down(computer.id, "sleep", cut_plug=True)
    assert "the plug is still on" in rawmote.power.jobs[computer.id]["error"]
    await computer.connect()
    assert computer.id not in rawmote.power.jobs


async def countdown(rawmote, computer, plug, battery=None):
    """Put the computer to sleep and stop where the plug is about to be cut."""
    plug.on = True
    await computer.connect(battery=battery)
    await rawmote.plugs.refresh(rawmote.plugs.all()[0]["id"])
    down = asyncio.create_task(rawmote.power.down(computer.id, "sleep", cut_plug=True))
    await eventually(lambda: rawmote.power.jobs.get(computer.id, {}).get("step") == "plug")
    return down


async def test_switching_the_plug_off_by_hand_ends_the_countdown(rawmote, computer, plugged, plug):
    down = await countdown(rawmote, computer, plug)
    await rawmote.plugs.switch(plugged, False, by="hand")
    await eventually(lambda: computer.id not in rawmote.power.jobs, seconds=0.3)
    assert await down
    await rawmote.plugs.switch(plugged, True, by="hand")
    await asyncio.sleep(rawmote.power.BEFORE_CUTTING_BARE + 0.1)
    assert plug.on, "nothing may cut the plug after somebody has decided about it"
    assert plug.history == [False, True]


async def test_the_plug_can_be_kept_on_during_the_countdown(rawmote, computer, plugged, plug):
    down = await countdown(rawmote, computer, plug)
    await rawmote.plugs.switch(plugged, True, by="hand")
    await eventually(lambda: computer.id not in rawmote.power.jobs, seconds=0.3)
    assert await down
    assert plug.on
    assert False not in plug.history


async def test_the_button_on_the_plug_ends_the_countdown_too(rawmote, computer, plugged, plug):
    down = await countdown(rawmote, computer, plug)
    plug.on = False
    await rawmote.plugs.refresh(plugged)
    await eventually(lambda: computer.id not in rawmote.power.jobs, seconds=0.3)
    assert await down
    assert plug.history == []


async def test_another_plug_does_not_end_the_countdown(rawmote, computer, plugged, plug):
    other = await rawmote.plugs.add("Lamp", "bf9876543210fedcba", "0123456789abcdef", "192.168.1.50", "3.3")
    down = await countdown(rawmote, computer, plug)
    await rawmote.plugs.switch(other, True, by="hand")
    await asyncio.sleep(0.1)
    assert rawmote.power.jobs[computer.id]["step"] == "plug"
    assert await down
    assert not plug.on


async def test_there_is_no_countdown_for_a_plug_that_is_off(rawmote, computer, plugged, plug):
    await computer.connect(battery={"percent": 80, "charging": False})
    await rawmote.plugs.refresh(plugged)
    steps = []
    rawmote.power.changed = lambda: steps.append(rawmote.power.jobs.get(computer.id, {}).get("step"))
    assert await rawmote.power.down(computer.id, "sleep", cut_plug=True)
    assert "plug" not in steps
    assert plug.history == []


async def test_switching_the_plug_by_hand_settles_a_plug_that_stayed_on(rawmote, computer, plugged, plug):
    down = await countdown(rawmote, computer, plug)
    plug.reachable = False
    assert not await down
    assert "the plug is still on" in rawmote.power.jobs[computer.id]["error"]
    plug.reachable = True
    await rawmote.plugs.switch(plugged, False, by="hand")
    assert computer.id not in rawmote.power.jobs


async def test_restart_waits_for_the_return_and_never_touches_the_plug(rawmote, computer, plugged, plug):
    plug.on = True
    await computer.connect()
    down = asyncio.create_task(rawmote.power.down(computer.id, "restart", cut_plug=True))
    await eventually(lambda: computer.was_asked("restart"))
    computer.disconnect("shutdown")
    await eventually(lambda: rawmote.power.jobs[computer.id]["step"] == "returning")
    await computer.connect(session="signin")
    assert await down
    assert plug.on


async def test_a_refusal_is_passed_on(rawmote, computer):
    computer.answers["sleep"] = {"ok": False, "error": "Sleep is turned off on this computer."}
    await computer.connect()
    assert not await rawmote.power.down(computer.id, "sleep", cut_plug=False)
    assert rawmote.power.jobs[computer.id]["error"] == "Sleep is turned off on this computer."


async def test_a_refused_shutdown_can_be_forced(rawmote, computer):
    computer.answers["shutdown"] = {"ok": False, "error": "Somebody else is signed in on this computer as well."}
    computer.goes_down = False
    await computer.connect()
    assert not await rawmote.power.down(computer.id, "shutdown", cut_plug=False)
    assert rawmote.power.jobs[computer.id]["canForce"]


async def test_getting_there_late_clears_the_error(rawmote, computer):
    assert not await rawmote.power.up(computer.id)
    assert rawmote.power.jobs[computer.id]["error"]
    await computer.connect(session="signin")
    assert computer.id not in rawmote.power.jobs
    await eventually(lambda: rawmote.notes)
    assert rawmote.notes[0]["title"] == "Workbench is on"

    computer.goes_down = False
    assert not await rawmote.power.down(computer.id, "shutdown", cut_plug=False)
    assert rawmote.power.jobs[computer.id]["error"]
    computer.disconnect("shutdown")
    assert computer.id not in rawmote.power.jobs


async def test_states(rawmote, computer):
    def state():
        return rawmote.snapshot()["computers"][0]["state"]

    assert state() == "lost"
    await computer.connect(session="locked")
    assert state() == "locked"
    computer.disconnect("sleep")
    assert state() == "asleep"
    await computer.connect()
    assert state() == "on"
    computer.disconnect("shutdown")
    assert state() == "off"
    await computer.connect()
    computer.disconnect()
    assert state() == "lost"
