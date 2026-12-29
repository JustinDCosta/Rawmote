import asyncio

import pytest
from conftest import eventually

from rawmote.judge import Verdict
from rawmote.services import ServiceError

WORKING = Verdict("working", "Steam at 62 %", "text")
FINISHED = Verdict("finished", "Steam says Forza is ready to play", "text")


class Judge:
    """Gives out prepared verdicts; the last one repeats."""

    def __init__(self, *verdicts):
        self.verdicts = list(verdicts)
        self.goals = []

    async def __call__(self, goal, shots, minutes, last_seen):
        self.goals.append((goal, last_seen))
        verdict = self.verdicts.pop(0) if len(self.verdicts) > 1 else self.verdicts[0]
        if isinstance(verdict, Exception):
            raise verdict
        return verdict


@pytest.fixture
def judge(rawmote):
    def use(*verdicts):
        rawmote.judge.decide = judge = Judge(*verdicts)
        return judge

    return use


async def begin(rawmote, computer, **changes):
    options = {"goal": "Forza installs", "every_minutes": 15, "then_do": "sleep", "cut_plug": True, **changes}
    return await rawmote.watches.begin(computer.id, **options)


def checks(rawmote):
    return [row["verdict"] for row in rawmote.store.all("SELECT verdict FROM checks ORDER BY id")]


async def test_finished_twice_means_sleep_then_plug_off(rawmote, computer, plugged, plug, judge):
    plug.on = True
    judge(FINISHED)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: rawmote.watches.get(watch_id)["ended_at"])
    assert checks(rawmote) == ["finished", "finished"]
    assert computer.was_asked("countdown")
    assert computer.was_asked("sleep")
    assert not plug.on
    assert [note["title"] for note in rawmote.notes] == ["Finished", "All done"]
    assert "goes to sleep in" in rawmote.notes[0]["body"]
    assert rawmote.notes[1]["body"] == "Workbench is asleep and the plug is off."


async def test_turning_it_on_again_calls_off_the_plug(rawmote, computer, plugged, plug, judge):
    plug.on = True
    judge(FINISHED)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: rawmote.power.jobs.get(computer.id, {}).get("step") == "plug")
    up = rawmote.power.start(computer.id, rawmote.power.up(computer.id))
    await eventually(lambda: rawmote.watches.get(watch_id)["ended_at"])
    await asyncio.sleep(rawmote.power.BEFORE_CUTTING_BARE + 0.1)
    assert plug.on, "the old countdown must not cut the power of a computer that is starting"
    await computer.connect()
    assert await up


async def test_a_plug_kept_on_is_not_reported_as_off(rawmote, computer, plugged, plug, judge):
    plug.on = True
    judge(FINISHED)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: rawmote.power.jobs.get(computer.id, {}).get("step") == "plug")
    await rawmote.plugs.switch(plugged, True, by="hand")
    await eventually(lambda: rawmote.watches.get(watch_id)["ended_at"])
    assert rawmote.notes[-1]["body"] == "Workbench is asleep."


async def test_one_glance_is_not_enough(rawmote, computer, judge):
    judge(FINISHED, WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: checks(rawmote) == ["finished", "working"])
    await eventually(lambda: rawmote.watches.get(watch_id)["status"] == "watching")
    assert not computer.was_asked("countdown")
    assert not computer.was_asked("sleep")


async def test_it_waits_the_chosen_time_and_look_now_skips_the_wait(rawmote, computer, judge):
    used = judge(WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer, every_minutes=30)
    await eventually(lambda: rawmote.watches.get(watch_id)["next_check_at"] and checks(rawmote))
    watch = rawmote.watches.get(watch_id)
    assert 1795 < watch["next_check_at"] - watch["started_at"] < 1805
    await asyncio.sleep(0.1)
    assert len(checks(rawmote)) == 1
    rawmote.watches.look_now(watch_id)
    await eventually(lambda: len(checks(rawmote)) == 2)
    assert used.goals == [("Forza installs", None), ("Forza installs", "Steam at 62 %")]


async def test_keep_it_on_from_the_phone(rawmote, computer, plugged, plug, judge):
    plug.on = True
    judge(FINISHED)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: rawmote.watches.get(watch_id)["status"] == "leaving")
    await rawmote.watches.stop(watch_id, "Finished, but kept on from the phone")
    await asyncio.sleep(0.5)
    assert not computer.was_asked("sleep")
    assert computer.was_asked("countdown_over"), "the window on the computer has to go as well"
    assert plug.on


async def test_keep_it_on_from_the_computer(rawmote, computer, judge):
    judge(FINISHED)
    computer.answers["countdown"] = {"cancelled": True}
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: rawmote.watches.get(watch_id)["ended_at"])
    assert "Kept on from the computer" in rawmote.watches.get(watch_id)["outcome"]
    assert not computer.was_asked("sleep")


async def test_a_silent_model_never_powers_anything_down(rawmote, computer, judge):
    judge(ServiceError("Groq is not answering."))
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    for count in range(1, 5):
        await eventually(lambda count=count: len(checks(rawmote)) == count)
        await eventually(lambda: rawmote.watches.get(watch_id)["next_check_at"])
        rawmote.watches.look_now(watch_id)
    assert not computer.was_asked("sleep")
    assert rawmote.watches.get(watch_id)["ended_at"] is None
    assert [note["title"] for note in rawmote.notes] == ["Can't check on Workbench"], "told once, not every time"


async def test_a_locked_screen_is_reported(rawmote, computer, judge):
    judge(FINISHED)
    computer.answers["look"] = {"ok": False, "error": "The screen is locked, so there is nothing to see."}
    await computer.connect(session="locked")
    await begin(rawmote, computer)
    await eventually(lambda: rawmote.notes)
    assert rawmote.notes[0] == {
        "title": "Can't see Workbench's screen",
        "body": "The screen is locked, so there is nothing to see.",
        "tag": rawmote.notes[0]["tag"],
    }


async def test_a_job_that_needs_the_owner_is_reported(rawmote, computer, judge):
    judge(Verdict("stuck", "The installer asks for a licence key", "text"))
    await computer.connect()
    await begin(rawmote, computer)
    await eventually(lambda: rawmote.notes)
    assert rawmote.notes[0]["title"] == "Workbench needs you"


async def test_it_gives_up_when_the_computer_is_gone(rawmote, computer, judge):
    judge(WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: checks(rawmote))
    computer.disconnect("shutdown")
    for count in (2, 3, 4):
        await eventually(lambda: rawmote.watches.get(watch_id)["next_check_at"])
        rawmote.watches.look_now(watch_id)
        await eventually(lambda count=count: len(checks(rawmote)) == count)
    await eventually(lambda: rawmote.watches.get(watch_id)["ended_at"])
    assert "no longer connected" in rawmote.watches.get(watch_id)["outcome"]


async def test_the_plug_stays_on_when_the_computer_does_not_go_down(rawmote, computer, plugged, plug, judge):
    plug.on = True
    computer.goes_down = False
    judge(FINISHED)
    await computer.connect()
    watch_id = await begin(rawmote, computer, then_do="shutdown")
    await eventually(lambda: rawmote.watches.get(watch_id)["ended_at"])
    assert plug.on
    assert rawmote.notes[-1]["title"] == "Workbench is finished, but"


async def test_the_computer_stays_awake_only_while_watched(rawmote, computer, judge):
    judge(WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await computer.connect()  # it restarted halfway
    await rawmote.watches.stop(watch_id, "Stopped watching")
    assert [message["on"] for message in computer.asked if message["do"] == "stay_awake"] == [True, True, False]


async def test_a_watch_survives_a_server_restart(rawmote, computer, judge):
    judge(WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: checks(rawmote))
    rawmote.watches._tasks.pop(watch_id).cancel()
    rawmote.store.update("watches", watch_id, status="leaving", down_at=1.0)
    rawmote.watches.resume()
    await eventually(lambda: len(checks(rawmote)) == 2)
    assert rawmote.snapshot()["computers"][0]["watch"]["status"] == "watching"


async def test_a_restart_in_the_middle_of_a_look_does_not_end_the_watch(rawmote, computer, judge):
    judge(WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: checks(rawmote))
    rawmote.watches._tasks.pop(watch_id).cancel()
    rawmote.store.update("watches", watch_id, next_check_at=None)
    rawmote.watches.resume()
    await eventually(lambda: len(checks(rawmote)) == 2)
    assert not rawmote.watches.get(watch_id)["ended_at"]


async def test_after_a_restart_the_computer_has_time_to_connect_again(rawmote, computer, judge):
    judge(WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: checks(rawmote))
    rawmote.watches._tasks.pop(watch_id).cancel()
    computer.disconnect()
    rawmote.store.update("watches", watch_id, next_check_at=1.0)
    rawmote.watches.resume()
    await asyncio.sleep(0.05)
    await computer.connect()
    await eventually(lambda: len(checks(rawmote)) == 2)
    assert checks(rawmote) == ["working", "working"]


async def test_old_screenshots_are_deleted(rawmote, computer, judge):
    judge(WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    for count in range(1, 8):
        await eventually(lambda count=count: len(checks(rawmote)) == count)
        await eventually(lambda: rawmote.watches.get(watch_id)["next_check_at"])
        rawmote.watches.look_now(watch_id)
    await eventually(lambda: len(checks(rawmote)) == 8)
    await eventually(lambda: rawmote.watches.get(watch_id)["next_check_at"])
    assert len(list((rawmote.settings.data_dir / "shots" / watch_id).glob("*.jpg"))) == 4
    newest = rawmote.snapshot()["computers"][0]["watch"]["checks"][0]["shots"][0]
    assert rawmote.watches.shot(watch_id, newest)
    assert rawmote.watches.shot(watch_id, "../../rawmote.db") is None


async def test_a_new_watch_replaces_the_old_one(rawmote, computer, judge):
    judge(WORKING)
    await computer.connect()
    first = await begin(rawmote, computer)
    second = await begin(rawmote, computer, goal="Something else")
    assert rawmote.watches.get(first)["outcome"] == "Replaced by a new one"
    assert rawmote.watches.active(computer.id)["id"] == second


async def test_screenshots_go_when_the_watch_is_over(rawmote, computer, judge):
    judge(WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    folder = rawmote.settings.data_dir / "shots" / watch_id
    await eventually(lambda: checks(rawmote) and list(folder.glob("*.jpg")))
    await rawmote.watches.stop(watch_id, "Stopped from the phone")
    assert not folder.exists()


async def test_screenshots_of_another_watch_stay(rawmote, computer, judge):
    judge(WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    folder = rawmote.settings.data_dir / "shots" / watch_id
    await eventually(lambda: checks(rawmote) and list(folder.glob("*.jpg")))
    second, _ = rawmote.computers.add("Attic", ["02-4A-6F-10-9C-3F"])
    await rawmote.watches.begin(second, goal="", every_minutes=15, then_do="sleep", cut_plug=False)
    assert list(folder.glob("*.jpg"))


async def test_forgotten_screenshots_go_at_the_next_start(rawmote):
    left_behind = rawmote.settings.data_dir / "shots" / "0123456789abcdef"
    left_behind.mkdir(parents=True)
    (left_behind / "1-0.jpg").write_bytes(b"")
    rawmote.watches.resume()
    assert not left_behind.exists()


async def test_a_computer_that_comes_straight_back_is_reported(rawmote, computer, plugged, plug, judge):
    plug.on = True
    judge(FINISHED)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: rawmote.power.jobs.get(computer.id, {}).get("step") == "plug")
    await computer.connect()
    await eventually(lambda: rawmote.watches.get(watch_id)["ended_at"])
    assert plug.on
    assert rawmote.notes[-1] == {
        "title": "Workbench is finished, but",
        "body": "It came straight back on, so the plug stays on.",
        "tag": watch_id,
    }


async def test_a_second_look_without_an_answer_is_taken_again(rawmote, computer, judge):
    judge(FINISHED, ServiceError("OmniBridge took too long."), FINISHED)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: rawmote.watches.get(watch_id)["ended_at"])
    assert checks(rawmote) == ["finished", "no_answer", "finished"]
    assert computer.was_asked("sleep")


async def test_but_never_forever(rawmote, computer, judge):
    judge(FINISHED, *[ServiceError("OmniBridge took too long.")] * rawmote.watches.SECOND_LOOK_TRIES, WORKING)
    await computer.connect()
    watch_id = await begin(rawmote, computer)
    await eventually(lambda: checks(rawmote) == ["finished"] + ["no_answer"] * rawmote.watches.SECOND_LOOK_TRIES)
    await eventually(lambda: rawmote.watches.get(watch_id)["status"] == "watching")
    assert not computer.was_asked("countdown")
