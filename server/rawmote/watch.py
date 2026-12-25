"""Looks at a computer's screen every few minutes and powers it down once the job is finished."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import secrets
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import screens
from .computers import Computers, NotConnected, Refused
from .judge import Judge, Verdict
from .power import Power
from .push import Push
from .services import ServiceError
from .store import Store

log = logging.getLogger(__name__)

GOING = {"sleep": "goes to sleep", "shutdown": "shuts down"}
GONE = {"sleep": "is asleep", "shutdown": "is off"}
SHOTS_KEPT = 4


class Watches:
    SECOND_LOOK = 60  # one glance can be wrong, and a wrong one loses work
    GRACE = 120
    GONE_LIMIT = 3

    def __init__(
        self,
        store: Store,
        computers: Computers,
        power: Power,
        judge: Judge,
        push: Push,
        shots_dir: Path,
        changed: Callable[[], None],
    ):
        self.store = store
        self.computers = computers
        self.power = power
        self.judge = judge
        self.push = push
        self.shots_dir = shots_dir
        self.changed = changed
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._pokes: dict[str, asyncio.Event] = {}

    # Starting and stopping ----------------------------------------------------

    def active(self, computer_id: str) -> dict[str, Any] | None:
        return self.store.one("SELECT * FROM watches WHERE computer_id = ? AND ended_at IS NULL", computer_id)

    def get(self, watch_id: str) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM watches WHERE id = ?", watch_id)
        if not row:
            raise KeyError(watch_id)
        return row

    async def begin(self, computer_id: str, goal: str, every_minutes: int, then_do: str, cut_plug: bool) -> str:
        current = self.active(computer_id)
        if current:
            await self.stop(current["id"], "Replaced by a new one")
        watch_id, now = secrets.token_hex(8), time.time()
        self.store.insert(
            "watches",
            id=watch_id,
            computer_id=computer_id,
            goal=goal.strip(),
            every_minutes=every_minutes,
            then_do=then_do,
            cut_plug=int(cut_plug),
            status="watching",
            next_check_at=now,
            started_at=now,
        )
        name = self.computers.get(computer_id)["name"]
        self.store.log("watch", f"Watching {name}: {goal.strip() or 'until it is finished'}", computer_id)
        self._launch(watch_id)
        await self._stay_awake(computer_id, True)
        return watch_id

    def resume(self) -> None:
        """Pick up unfinished watches after a restart."""
        self._tidy()
        for row in self.store.all("SELECT * FROM watches WHERE ended_at IS NULL"):
            if row["status"] != "watching":
                self.store.update("watches", row["id"], status="watching", down_at=None, next_check_at=time.time())
            self._launch(row["id"])

    async def stop(self, watch_id: str, outcome: str) -> None:
        task = self._tasks.pop(watch_id, None)
        if task and task is not asyncio.current_task():
            task.cancel()
        watch = self.get(watch_id)
        if watch["ended_at"]:
            return
        self.store.update("watches", watch_id, status="ended", ended_at=time.time(), down_at=None, next_check_at=None, outcome=outcome)
        self.store.log("watch", outcome, watch["computer_id"])
        self._tidy()
        self.changed()
        if watch["status"] == "leaving":
            await self._tell_computer(watch["computer_id"], "countdown_over")
        await self._stay_awake(watch["computer_id"], False)

    def look_now(self, watch_id: str) -> None:
        if watch_id in self._pokes:
            self._pokes[watch_id].set()

    async def reconnected(self, computer_id: str) -> None:
        """A computer that restarted has forgotten that it must stay awake."""
        if self.active(computer_id):
            await self._stay_awake(computer_id, True)

    def _launch(self, watch_id: str) -> None:
        self._pokes[watch_id] = asyncio.Event()
        self._tasks[watch_id] = asyncio.create_task(self._guard(watch_id))
        self.changed()

    async def _guard(self, watch_id: str) -> None:
        poke = self._pokes[watch_id]
        try:
            await self._run(watch_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("watch %s failed", watch_id)
            await self.stop(watch_id, "Watching stopped because of a fault in Rawmote")
        finally:
            if self._pokes.get(watch_id) is poke:
                del self._pokes[watch_id]

    async def _stay_awake(self, computer_id: str, on: bool) -> None:
        await self._tell_computer(computer_id, "stay_awake", on=on)

    async def _tell_computer(self, computer_id: str, do: str, **details: Any) -> None:
        """Pass something on that is not worth failing for."""
        try:
            await self.computers.link(computer_id).ask(do, timeout=10, **details)
        except (NotConnected, Refused) as error:
            log.info("%s: %r", do, error)

    # The loop -----------------------------------------------------------------

    async def _run(self, watch_id: str) -> None:
        streak: dict[str, int] = {}
        while True:
            watch = self.get(watch_id)
            await self._until(watch_id, watch["next_check_at"])
            verdict = await self._look(watch)
            if verdict.status == "finished":
                self._set(watch_id, status="second_look", next_check_at=time.time() + self.SECOND_LOOK)
                await self._until(watch_id, time.time() + self.SECOND_LOOK)
                verdict = await self._look(watch)
                if verdict.status == "finished":
                    await self._leave(watch, verdict)
                    return
            streak = {verdict.status: streak.get(verdict.status, 0) + 1}
            if verdict.status == "gone" and streak["gone"] >= self.GONE_LIMIT:
                name = self.computers.get(watch["computer_id"])["name"]
                await self.push.send(f"Stopped watching {name}", "It is no longer connected.", tag=watch_id)
                await self.stop(watch_id, f"Stopped watching: {name} is no longer connected")
                return
            await self._tell(watch, verdict, streak[verdict.status])
            self._set(watch_id, status="watching", next_check_at=time.time() + watch["every_minutes"] * 60)

    async def _until(self, watch_id: str, moment: float) -> None:
        """Wait for a moment, or for somebody to press "Look now"."""
        poke = self._pokes[watch_id]
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(poke.wait(), max(0, moment - time.time()))
        poke.clear()

    def _set(self, watch_id: str, **values: Any) -> None:
        self.store.update("watches", watch_id, **values)
        self.changed()

    async def _look(self, watch: dict[str, Any]) -> Verdict:
        self._set(watch["id"], next_check_at=None)
        shots: list[bytes] = []
        try:
            answer = await self.computers.link(watch["computer_id"]).ask("look", timeout=45)
            shots = [base64.b64decode(screen) for screen in answer["screens"]]
            last = self.store.one("SELECT seen FROM checks WHERE watch_id = ? ORDER BY id DESC", watch["id"])
            minutes = int((time.time() - watch["started_at"]) / 60)
            verdict = await self.judge.decide(watch["goal"], shots, minutes, last["seen"] if last else None)
        except NotConnected:
            verdict = Verdict("gone", "Not connected")
        except Refused as error:
            verdict = Verdict("blind", str(error))
        except ServiceError as error:
            verdict = Verdict("no_answer", str(error))
        names = await asyncio.to_thread(self._keep_shots, watch["id"], shots)
        self.store.insert(
            "checks",
            watch_id=watch["id"],
            at=time.time(),
            verdict=verdict.status,
            seen=verdict.seen,
            method=verdict.method,
            shots=json.dumps(names),
        )
        self.changed()
        return verdict

    async def _tell(self, watch: dict[str, Any], verdict: Verdict, times: int) -> None:
        """Notify about things the owner can do something about, once per occurrence."""
        name = self.computers.get(watch["computer_id"])["name"]
        if verdict.status == "stuck" and times == 1:
            await self.push.send(f"{name} needs you", verdict.seen, tag=watch["id"])
        elif verdict.status == "blind" and times == 1:
            await self.push.send(f"Can't see {name}'s screen", verdict.seen, tag=watch["id"])
        elif verdict.status == "no_answer" and times == 2:
            await self.push.send(f"Can't check on {name}", f"{verdict.seen} Still trying.", tag=watch["id"])

    async def _leave(self, watch: dict[str, Any], verdict: Verdict) -> None:
        """Announce it, leave time to object, then power down."""
        watch_id, computer_id = watch["id"], watch["computer_id"]
        name = self.computers.get(computer_id)["name"]
        down_at = time.time() + self.GRACE
        self._set(watch_id, status="leaving", down_at=down_at, next_check_at=None)
        minutes = max(1, round(self.GRACE / 60))
        when = f"in {minutes} minute{'s' if minutes > 1 else ''}"
        await self.push.send(
            "Finished", f"{verdict.seen}. {name} {GOING[watch['then_do']]} {when}.", tag=watch_id, watchId=watch_id, canKeep=True
        )
        if await self._objected(computer_id, f"Finished: {verdict.seen}. This computer {GOING[watch['then_do']]} {when}."):
            await self.stop(watch_id, f"Finished: {verdict.seen}. Kept on from the computer")
            return
        await asyncio.sleep(max(0, down_at - time.time()))
        self._set(watch_id, status="powering_down", down_at=None)
        # Its own task, so that ending the watch does not interrupt the power sequence.
        work = self.power.start(computer_id, self.power.down(computer_id, watch["then_do"], cut_plug=bool(watch["cut_plug"])))
        await asyncio.wait({work})
        if work.cancelled():
            await self.stop(watch_id, f"Finished: {verdict.seen}. Turned on again right after")
        elif work.result():
            plug_id = self.computers.get(computer_id)["plug_id"]
            plug = " and the plug is off" if watch["cut_plug"] and plug_id and self.power.plugs.known_off(plug_id) else ""
            await self.push.send("All done", f"{name} {GONE[watch['then_do']]}{plug}.", tag=watch_id, quiet=True)
            await self.stop(watch_id, f"Finished: {verdict.seen}")
        else:
            problem = self.power.jobs.get(computer_id, {}).get("error") or "It came straight back on, so the plug stays on."
            await self.push.send(f"{name} is finished, but", problem, tag=watch_id)
            await self.stop(watch_id, f"Finished: {verdict.seen}. {problem}")

    async def _objected(self, computer_id: str, text: str) -> bool:
        """Show the countdown on the computer itself. True if someone there cancels it."""
        try:
            answer = await self.computers.link(computer_id).ask("countdown", text=text, seconds=self.GRACE, timeout=self.GRACE + 15)
            return bool(answer.get("cancelled"))
        except (NotConnected, Refused):
            return False

    # Screenshots ----------------------------------------------------------------

    def _keep_shots(self, watch_id: str, shots: list[bytes]) -> list[str]:
        """Save this look's screenshots and delete the oldest ones."""
        folder = self.shots_dir / watch_id
        folder.mkdir(parents=True, exist_ok=True)
        look = time.time_ns()
        names = [f"{look}-{number}.jpg" for number in range(len(shots))]
        for name, shot in zip(names, shots, strict=True):
            (folder / name).write_bytes(screens.shrink(shot))
        looks = sorted({path.stem.split("-")[0] for path in folder.glob("*.jpg")})
        for old in looks[:-SHOTS_KEPT]:
            for path in folder.glob(f"{old}-*.jpg"):
                path.unlink()
        return names

    def _tidy(self) -> None:
        """Screenshots can show private things, so they go as soon as their watch is over."""
        running = {row["id"] for row in self.store.all("SELECT id FROM watches WHERE ended_at IS NULL")}
        for folder in self.shots_dir.glob("*"):
            if folder.name not in running:
                shutil.rmtree(folder, ignore_errors=True)

    def shot(self, watch_id: str, name: str) -> Path | None:
        """The file of a screenshot, if it is one of ours and still there."""
        row = self.store.one("SELECT 1 FROM checks WHERE watch_id = ? AND instr(shots, ?) > 0", watch_id, f'"{name}"')
        path = self.shots_dir / watch_id / name
        return path if row and path.is_file() else None

    # What the app sees ------------------------------------------------------------

    def view(self, computer_id: str) -> dict[str, Any] | None:
        watch = self.active(computer_id)
        if not watch:
            return None
        checks = self.store.all("SELECT * FROM checks WHERE watch_id = ? ORDER BY id DESC LIMIT 12", watch["id"])
        return {
            "id": watch["id"],
            "goal": watch["goal"],
            "everyMinutes": watch["every_minutes"],
            "thenDo": watch["then_do"],
            "cutPlug": bool(watch["cut_plug"]),
            "status": watch["status"],
            "startedAt": watch["started_at"],
            "nextCheckAt": watch["next_check_at"],
            "downAt": watch["down_at"],
            "checks": [
                {
                    "id": c["id"],
                    "at": c["at"],
                    "verdict": c["verdict"],
                    "seen": c["seen"],
                    "method": c["method"],
                    "shots": json.loads(c["shots"]),
                }
                for c in checks
            ],
        }
