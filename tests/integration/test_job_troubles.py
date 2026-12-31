# SPDX-License-Identifier: GPL-3.0-or-later
"""What a job does when something goes wrong beside its albums: one that can't be prepared, a
full disk, the curator's own records, the library's folder gone, a worker that dies as it
greets (the review of release candidate 31). Real workers, a scheduler of its own."""

import asyncio
import shutil
import socket
import sqlite3
import threading
import time
from collections.abc import AsyncIterator, Callable, Mapping
from multiprocessing.connection import Client as Connect
from pathlib import Path
from typing import Any

import pytest

from gexis_curator import jobs as jobs_module
from gexis_curator.db import SharedConnection, open_database
from gexis_curator.jobs import Hooks, Jobs, Scheduler
from gexis_curator.limits import Limiter
from gexis_curator.slots import SlotServer

KINDS = {
    **dict.fromkeys(("scan", "match", "health", "edit", "sound"), "kinds_for_tests:record"),
    "apply": "kinds_for_tests:crowded",
    "undo": "kinds_for_tests:keeps",
    "lyrics": "kinds_for_tests:needs",
    "lookup": "kinds_for_tests:lookup",
    "ask": "kinds_for_tests:ask",
    "which": "kinds_for_tests:which",
    "shut": "kinds_for_tests:shut",
}


class Bench:
    """A scheduler on a database of its own, and what its hooks were told."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.conn: SharedConnection = open_database(folder / "x.db")
        self.jobs = Jobs(self.conn)
        self.slots = SlotServer(Limiter(), asyncio.get_running_loop())
        self.kept: list[tuple[str, str, Any]] = []
        self.free: list[tuple[int, str | None]] = []
        self.hooks: dict[str, Hooks] = {}
        self.scheduler = Scheduler(self.jobs, KINDS, self.slots, self.hooks)
        self.scheduler.hooks, self.scheduler.let_go = self.hooks, self._let_go
        self.task = asyncio.create_task(self.scheduler.run())

    async def _let_go(self, job: dict[str, Any], subject: str | None) -> None:
        self.free.append((job["id"], subject))

    def hook(
        self, kind: str, prepare: Callable[[dict[str, Any], str], Mapping[str, Any]] | None = None
    ) -> None:
        def record(_job: dict[str, Any], subject: str, outcome: str, detail: Any) -> Any:
            self.kept.append((subject, outcome, detail))
            return detail

        self.hooks[kind] = Hooks(prepare=prepare, record=record)

    def add(self, queue: str, kind: str, subjects: list[str], **params: Any) -> int:
        params = {"log": str(self.folder / "log"), "full": str(self.folder / "full"), **params}
        job = self.jobs.add(queue, kind, subjects, params)
        self.scheduler.poke()
        return job

    def done(self) -> list[str]:
        """The albums a worker had, in order."""
        log = self.folder / "log"
        return log.read_text().split() if log.exists() else []

    async def until(self, job: int, state: str, seconds: float = 15) -> None:
        for _ in range(int(seconds / 0.02)):
            if self.jobs.state(job) == state:
                return
            await asyncio.sleep(0.02)
        raise TimeoutError(f"{self.jobs.get(job)}")

    async def still(self) -> None:
        """Until no job is at work."""
        for _ in range(500):
            if not self.scheduler.running:
                return
            await asyncio.sleep(0.02)
        raise TimeoutError

    async def close(self) -> None:
        self.task.cancel()
        await self.scheduler.stop()
        self.slots.close()
        self.conn.close()


@pytest.fixture
async def bench(tmp_path: Path) -> AsyncIterator[Bench]:
    made = Bench(tmp_path)
    yield made
    await made.close()


def states(bench: Bench, job: int) -> list[str]:
    return [u["state"] for u in bench.jobs.results(job)]


# One after another; several lanes at a pace; several workers abreast, from 24 folders.
SORTS = [("edit", "1", 6), ("health", "1:health", 6), ("scan", "1", 30)]


@pytest.mark.parametrize(("kind", "queue", "many"), SORTS)
async def test_an_album_that_cant_be_prepared_fails_and_the_others_go_on(
    bench: Bench, kind: str, queue: str, many: int
) -> None:
    def prepare(_job: dict[str, Any], subject: str) -> dict[str, Any]:
        if subject == "a3":
            raise FileNotFoundError(2, "No such file or directory", "/config/undo-images/abc")
        return {}

    bench.hook(kind, prepare)
    job = bench.add(queue, kind, [f"a{i}" for i in range(many)])
    await bench.until(job, "finished")
    units = bench.jobs.results(job)
    assert [u["subject"] for u in units if u["state"] == "failed"] == ["a3"]
    assert units[3]["error"] == "a file it needs isn’t there any more"
    assert sorted(bench.done()) == sorted(f"a{i}" for i in range(many) if i != 3)
    # By the same step as any other failure, which lets go of its album.
    assert ("a3", "failed", units[3]["error"]) in bench.kept


@pytest.mark.parametrize(("kind", "queue", "many"), SORTS)
async def test_the_curators_own_records_pause_a_job_and_say_why(
    bench: Bench, kind: str, queue: str, many: int
) -> None:
    """It started over at once, for ever, thousands of times a second."""
    broken, asked = [True], [0]

    def prepare(_job: dict[str, Any], subject: str) -> dict[str, Any]:
        asked[0] += 1
        if broken[0] and subject == "a3":
            raise sqlite3.OperationalError("disk I/O error")
        return {}

    bench.hook(kind, prepare)
    behind = bench.jobs.add(queue, "edit", ["b0"], {"log": str(bench.folder / "log")})
    bench.jobs.set_state(behind, "paused")
    job = bench.add(queue, kind, [f"a{i}" for i in range(many)])
    await bench.until(job, "paused")
    await bench.still()
    await asyncio.sleep(0.3)
    shown = bench.jobs.get(job)
    assert shown is not None and shown["units"]["failed"] == 0
    assert "own records" in shown["params"]["why"] and "disk I/O error" in shown["params"]["why"]
    assert asked[0] < many and "a3" not in bench.done()
    assert bench.scheduler.running == {}
    # What waits behind it isn't held up, and Resume tries it again.
    bench.jobs.set_state(behind, "queued")
    bench.scheduler.poke()
    await bench.until(behind, "finished")
    broken[0] = False
    bench.jobs.set_state(job, "queued")
    bench.scheduler.poke()
    await bench.until(job, "finished")
    shown = bench.jobs.get(job)
    assert shown is not None and "why" not in shown["params"]
    assert sorted(set(bench.done())) == sorted([*(f"a{i}" for i in range(many)), "b0"])


async def test_a_full_disk_pauses_the_job_rather_than_fail_every_album(bench: Bench) -> None:
    (bench.folder / "full").touch()
    bench.hook("apply")
    job = bench.add("1", "apply", [f"a{i}" for i in range(50)])
    await bench.until(job, "paused")
    shown = bench.jobs.get(job)
    assert shown is not None and shown["params"]["why"] == "there is no room left on the disk"
    assert set(states(bench, job)) == {"pending"} and bench.done() == ["a0"]
    assert bench.kept == []  # the album stays the job's, and is written once there is room
    (bench.folder / "full").unlink()
    bench.jobs.set_state(job, "queued")
    bench.scheduler.poke()
    await bench.until(job, "finished")
    assert set(states(bench, job)) == {"done"} and len(bench.done()) == 51


async def test_a_read_only_library_pauses_the_job_as_a_full_disk_does(bench: Bench) -> None:
    (bench.folder / "shut").touch()
    bench.hook("shut")
    job = bench.add("1", "shut", [f"a{i}" for i in range(20)], shut=str(bench.folder / "shut"))
    await bench.until(job, "paused")
    shown = bench.jobs.get(job)
    assert shown is not None
    assert shown["params"]["why"].startswith("the library’s folder is read-only")
    assert set(states(bench, job)) == {"pending"} and bench.done() == ["a0"]
    (bench.folder / "shut").unlink()
    bench.jobs.set_state(job, "queued")
    bench.scheduler.poke()
    await bench.until(job, "finished")
    assert set(states(bench, job)) == {"done"}


async def test_undo_records_that_cant_be_kept_pause_it_too(bench: Bench) -> None:
    def keep(_payload: Any) -> None:
        raise sqlite3.OperationalError("database or disk is full")

    bench.slots.calls["keep"] = keep
    bench.hook("undo")
    job = bench.add("1", "undo", ["a0", "a1"])
    await bench.until(job, "paused")
    shown = bench.jobs.get(job)
    assert shown is not None
    assert shown["params"]["why"].startswith("there is no room left on the disk for the curator’s")
    assert states(bench, job) == ["pending", "pending"]


async def test_a_pause_that_cant_be_kept_holds_all_the_same(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full disk takes no word of it either: the job stands still, and is paused later."""
    real, full = bench.jobs.pause_for, [True]

    def pause_for(job: int, why: str) -> None:
        if full[0]:
            raise sqlite3.OperationalError("database or disk is full")
        real(job, why)

    def prepare(_job: dict[str, Any], _subject: str) -> dict[str, Any]:
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(bench.jobs, "pause_for", pause_for)
    bench.hook("edit", prepare)
    job = bench.add("1", "edit", ["a0", "a1"])
    for _ in range(100):
        await asyncio.sleep(0.02)
        if bench.scheduler.halted:
            break
    await asyncio.sleep(0.2)
    assert bench.jobs.state(job) == "running" and bench.scheduler.running == {}
    assert not bench.scheduler.going(job)
    full[0] = False
    bench.scheduler.poke()
    await bench.until(job, "paused")
    assert bench.scheduler.halted == {}


async def test_the_scheduler_goes_on_after_an_error_of_its_own(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    real, left = bench.jobs.runnable, [1]

    def runnable() -> list[dict[str, Any]]:
        if left[0]:
            left[0] -= 1
            raise sqlite3.OperationalError("disk I/O error")
        return real()

    await asyncio.sleep(0.05)
    monkeypatch.setattr(bench.jobs, "runnable", runnable)
    bench.scheduler.poke()
    await asyncio.sleep(0.05)
    assert left == [0]
    job = bench.add("1", "edit", ["a0"])
    await bench.until(job, "finished")


@pytest.mark.parametrize(("kind", "queue", "many"), SORTS)
async def test_a_job_waits_for_its_librarys_folder(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, kind: str, queue: str, many: int
) -> None:
    """The disk goes while albums are being done, and comes back: none is marked as gone, none
    is left out, and the job carries on by itself."""
    monkeypatch.setattr(jobs_module, "LOOK_AGAIN", 0.2)
    music = bench.folder / "music"
    music.mkdir()
    why = "the library’s folder isn’t there. Is its disk or share connected?"
    bench.scheduler.missing = lambda _job: None if music.exists() else why
    bench.hook(kind)
    job = bench.add(queue, kind, [f"a{i}" for i in range(many)], sleep=0.1)
    while len(bench.done()) < 3:
        await asyncio.sleep(0.01)
    shutil.rmtree(music)
    while not bench.scheduler.away:
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.5)
    seen, kept = len(bench.done()), len(bench.kept)
    assert bench.scheduler.away == {job: why} and bench.jobs.state(job) == "running"
    assert states(bench, job).count("done") == kept < seen  # those cut off are done again
    await asyncio.sleep(0.5)
    assert len(bench.done()) == seen
    music.mkdir()
    await bench.until(job, "finished")
    assert set(states(bench, job)) == {"done"} and bench.scheduler.away == {}
    assert sorted(s for s, _, _ in bench.kept) == sorted(f"a{i}" for i in range(many))


async def test_a_job_that_waits_for_its_folder_can_be_cancelled(bench: Bench) -> None:
    bench.scheduler.missing = lambda _job: "gone"
    job = bench.add("1", "edit", ["a0", "a1"])
    while not bench.scheduler.away:
        await asyncio.sleep(0.01)
    bench.jobs.set_state(job, "cancelled")
    for _ in range(100):
        await asyncio.sleep(0.02)
        if not bench.scheduler.running:
            break
    assert bench.scheduler.running == {} and bench.done() == []
    assert bench.free == [(job, None)]


async def test_albums_that_need_a_service_asking_for_hours_fail_and_the_job_goes_on(
    bench: Bench,
) -> None:
    limiter = bench.slots.limiter
    limiter.answered("lrclib.net", 429, wait=7200)
    job = bench.add("1", "lyrics", ["a0", "b0", "a1"], host="lrclib.net", asks=1)
    await bench.until(job, "finished", 10)
    units = bench.jobs.results(job)
    assert [u["state"] for u in units] == ["failed", "done", "failed"]
    assert units[0]["error"].startswith("LRCLIB asks to wait until ")
    shown = jobs_module.progress(bench.jobs, limiter, bench.jobs.get(job) or {})
    assert shown["services"] == []  # nothing was asked of it
    bench.jobs.count_requests(job, {"lrclib.net": 1})
    [service] = jobs_module.progress(bench.jobs, limiter, bench.jobs.get(job) or {})["services"]
    assert service["busy"] and service["until"]


async def test_a_worker_killed_as_it_greets_stops_no_other(bench: Bench) -> None:
    for _ in range(3):
        cut = socket.socket(socket.AF_UNIX)
        cut.connect(bench.slots.address)
        # Its greeting is read first: without it, the version before got past this too.
        cut.recv(4096)
        cut.close()
    bench.slots.calls["keep"] = lambda _payload: None
    job = bench.add("1", "undo", ["a0"])
    await bench.until(job, "finished", 10)
    Connect(bench.slots.address, family="AF_UNIX", authkey=bench.slots.authkey).close()


async def test_what_follows_a_jobs_end_is_queued_with_it_or_not_at_all(bench: Bench) -> None:
    """The sure albums a match found, say: finished and queued in two steps, a stop between
    them left them unwritten for good."""
    failing = [True]

    def follows(scheduler: Scheduler, job: dict[str, Any]) -> None:
        if job["kind"] == "match":
            scheduler.jobs.add("1", "edit", ["b0"], job["params"])

    def fails(_scheduler: Scheduler, _job: dict[str, Any]) -> None:
        if failing[0]:
            raise sqlite3.OperationalError("database or disk is full")

    bench.scheduler.finished.extend([follows, fails])
    job = bench.add("1", "match", ["a0"])
    await bench.until(job, "paused")
    assert [j["id"] for j in bench.jobs.all()] == [job] and bench.done() == ["a0"]
    failing[0] = False
    bench.jobs.set_state(job, "queued")
    bench.scheduler.poke()
    await bench.until(job, "finished")
    await bench.until(job + 1, "finished")
    assert bench.done() == ["a0", "b0"]


async def test_a_job_joined_while_it_ends_goes_on(bench: Bench) -> None:
    """What comes after its last album takes a while, and more albums join it meanwhile."""

    async def slowly(_scheduler: Scheduler, job: dict[str, Any]) -> None:
        if job["units"]["total"] == 1:
            bench.jobs.append(job["id"], ["a1"])
        await asyncio.sleep(0.05)

    bench.scheduler.ending.append(slowly)
    for queue, kind in (("1", "edit"), ("1:health", "health")):
        job = bench.add(queue, kind, ["a0"])
        await bench.until(job, "finished")
        assert states(bench, job) == ["done", "done"]


async def test_a_stop_as_a_worker_is_killed_in_its_greeting_ends(tmp_path: Path) -> None:
    """The stop greeted the slot server itself, and waited for an answer for ever where that
    had met the broken greeting just then."""
    for _ in range(150):
        slots = SlotServer(Limiter(), asyncio.get_running_loop())
        with socket.socket(socket.AF_UNIX) as cut:
            cut.connect(slots.address)
        await asyncio.wait_for(asyncio.to_thread(slots.close), 5)
        assert not Path(slots.address).exists()


async def test_every_worker_is_told_to_stop_at_once(tmp_path: Path) -> None:
    """One after the other, each with two seconds for what it is on: Docker waits ten."""
    bench = Bench(tmp_path)
    for n in range(6):
        bench.add(str(n), "edit", ["a0"], sleep=30)
    while len(bench.done()) < 6:
        await asyncio.sleep(0.02)
    began = time.monotonic()
    await bench.close()
    assert time.monotonic() - began < 4


async def test_a_worker_told_to_stop_ends_what_it_is_on(tmp_path: Path) -> None:
    """The service answers it meanwhile: its undo record was asked for in vain, and the album
    left half way."""
    bench = Bench(tmp_path)
    kept: list[str] = []
    bench.slots.calls["keep"] = kept.append
    job = bench.add("1", "undo", ["a0"])
    await bench.until(job, "finished")
    bench.add("1", "edit", ["b0"], sleep=0.8)
    while "b0" not in bench.done():
        await asyncio.sleep(0.02)
    process = next(iter(bench.scheduler.workers.values())).process
    await bench.close()
    assert process.exitcode == 0


async def test_a_worker_is_stopped_once_whoever_asks(bench: Bench) -> None:
    """Its connection closed twice could have been another file's by then."""
    bench.add("1", "edit", ["a0"], sleep=1)
    while not bench.done():
        await asyncio.sleep(0.02)
    [worker] = bench.scheduler.workers.values()
    errors: list[BaseException] = []

    def stop() -> None:
        try:
            worker.stop()
        except BaseException as error:
            errors.append(error)

    threads = [threading.Thread(target=stop) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        await asyncio.to_thread(thread.join)
    assert errors == [] and worker.conn.closed


async def test_long_albums_leave_the_pages_their_threads(bench: Bench) -> None:
    """Each worker in use held one of the few threads the pages are worked out in."""
    from concurrent.futures import ThreadPoolExecutor

    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(2))
    for n in range(4):  # as many as leave none of the two threads free at the look
        bench.add(str(n), "edit", ["a0"], sleep=2)
    while len(bench.done()) < 4:
        await asyncio.sleep(0.02)
    began = time.monotonic()
    await asyncio.to_thread(lambda: None)
    assert time.monotonic() - began < 0.5


def test_a_read_only_file_system_is_told_as_the_librarys_folder() -> None:
    import errno

    from gexis_curator.trouble import READ_ONLY, trouble, troubled

    assert trouble(OSError(errno.EROFS, "Read-only file system")) == READ_ONLY
    assert trouble(OSError(errno.EACCES, "Permission denied")) is None
    assert troubled({"state": "failed", "code": "readonly"}) == READ_ONLY
    assert troubled("[Errno 30] Read-only file system: '/m/a.mp3'") == READ_ONLY


@pytest.mark.parametrize(
    ("kind", "queue", "files"), [("edit", "1", "as they were"), ("apply", "1", "changed")]
)
async def test_a_result_that_could_not_be_kept_says_what_is_true_and_names_the_log_entry(
    bench: Bench, caplog: pytest.LogCaptureFixture, kind: str, queue: str, files: str
) -> None:
    """An assertion has no words: the unit said nothing at all."""

    def record(_job: dict[str, Any], subject: str, _outcome: str, detail: Any) -> Any:
        if subject == "a1":
            raise AssertionError
        return detail

    bench.hooks[kind] = Hooks(record=record)
    job = bench.add(queue, kind, ["a0", "a1", "a2"])
    await bench.until(job, "finished")
    units = bench.jobs.results(job)
    assert [u["state"] for u in units] == ["done", "failed", "done"]
    said = units[1]["error"]
    ref = next(str(r.__dict__["ref"]) for r in caplog.records if r.__dict__.get("ref"))
    assert f"({ref})" in said and files in said
    assert "couldn't be kept: " not in said
