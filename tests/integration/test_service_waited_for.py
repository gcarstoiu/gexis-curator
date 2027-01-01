# SPDX-License-Identifier: GPL-3.0-or-later
"""A service a job needs that doesn't answer is waited for, as a missing music folder is:
no album is failed for it, the job says so and tries again, and Cancel
works meanwhile."""

import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from test_job_troubles import Bench, states

from gexis_curator import jobs as jobs_module
from gexis_curator import limits
from gexis_curator.limits import Limiter
from gexis_curator.slots import SlotServer

HOST = "mb.test"
SAYS = "MusicBrainz isn’t answering. It carries on by itself once it does."


@pytest.fixture
async def bench(tmp_path: Path) -> AsyncIterator[Bench]:
    made = Bench(tmp_path)
    yield made
    await made.close()


def prepare(bench: Bench, monkeypatch: pytest.MonkeyPatch, needs: bool = True) -> None:
    monkeypatch.setattr(jobs_module, "ANSWER_AGAIN", 0.2)
    monkeypatch.setattr(jobs_module, "ANSWER_MOST", 0.4)
    bench.slots.limiter.intervals[HOST] = 0.0
    bench.slots.limiter.names[HOST] = "MusicBrainz"
    bench.scheduler.needs = lambda _job: [HOST] if needs else []
    bench.hook("lookup")


def lookups(bench: Bench, *subjects: str) -> int:
    return bench.add(
        "1",
        "lookup",
        list(subjects),
        host=HOST,
        down=str(bench.folder / "down"),
        busy=str(bench.folder / "busy"),
    )


async def test_a_service_a_job_needs_that_doesnt_answer_is_waited_for(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each album failed at once, though none of them was to blame."""
    prepare(bench, monkeypatch)
    (bench.folder / "down").touch()
    job = lookups(bench, *(f"a{i}" for i in range(6)))
    for _ in range(300):
        if bench.scheduler.unanswered:
            break
        await asyncio.sleep(0.02)
    await asyncio.sleep(1)
    assert bench.jobs.state(job) == "running" and set(states(bench, job)) == {"pending"}
    assert bench.scheduler.unanswered[job].says == SAYS
    assert bench.done() == []
    (bench.folder / "down").unlink()
    await bench.until(job, "finished")
    assert set(states(bench, job)) == {"done"} and bench.scheduler.unanswered == {}


async def test_a_service_that_refuses_for_minutes_is_waited_for_as_one_that_is_down(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every album failed with "answered HTTP 503", though none was to blame."""
    prepare(bench, monkeypatch)
    monkeypatch.setattr(limits, "MAX_INTERVAL", 0.4)
    (bench.folder / "busy").touch()
    job = lookups(bench, *(f"a{i}" for i in range(6)))
    for _ in range(300):
        if bench.scheduler.unanswered:
            break
        await asyncio.sleep(0.02)
    await asyncio.sleep(1)
    assert bench.jobs.state(job) == "running" and set(states(bench, job)) == {"pending"}
    assert bench.scheduler.unanswered[job].says == (
        "MusicBrainz is busy, and is asked again. It carries on by itself once it answers."
    )
    assert bench.done() == []
    (bench.folder / "busy").unlink()
    await bench.until(job, "finished")
    assert set(states(bench, job)) == {"done"} and bench.scheduler.unanswered == {}


async def test_a_job_that_waits_for_a_service_can_be_cancelled(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepare(bench, monkeypatch)
    (bench.folder / "down").touch()
    job = lookups(bench, "a0", "a1")
    while not bench.scheduler.unanswered:
        await asyncio.sleep(0.02)
    bench.jobs.set_state(job, "cancelled")
    for _ in range(200):
        await asyncio.sleep(0.02)
        if not bench.scheduler.running:
            break
    assert bench.scheduler.running == {} and bench.scheduler.unanswered == {}


async def test_only_a_refusal_of_that_one_thing_fails_its_album(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepare(bench, monkeypatch)
    job = lookups(bench, "a0", "refused", "a1")
    await bench.until(job, "finished")
    assert states(bench, job) == ["done", "failed", "done"]


async def test_one_album_the_service_never_answers_for_holds_no_other(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mirror took over a minute for one release: its job waited, and 1,496 behind it."""
    prepare(bench, monkeypatch)
    asked: list[str] = []

    async def answers(host: str) -> bool:
        asked.append(host)
        bench.slots.limiter.answered(host, 200)
        return True

    bench.scheduler.answers = answers
    job = lookups(bench, "a0", "heavy", "a1")
    behind = lookups(bench, "b0")
    await bench.until(behind, "finished")
    assert states(bench, job) == ["done", "failed", "done"] and states(bench, behind) == ["done"]
    assert asked == [HOST]  # not before it had waited for it as for any other
    why = str(bench.jobs.results(job)[1])
    assert "MusicBrainz answers, but gave no answer for this one." in why
    assert bench.scheduler.unanswered == {} and bench.scheduler.unheard == {}


async def test_a_service_that_answers_nothing_else_either_is_waited_for_on(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepare(bench, monkeypatch)
    asked: list[str] = []

    async def answers(host: str) -> bool:
        asked.append(host)
        if len(asked) == 1:
            raise RuntimeError("one that can't be asked is no answer")
        return False

    bench.scheduler.answers = answers
    (bench.folder / "down").touch()
    job = lookups(bench, "a0", "a1")
    for _ in range(500):
        if len(asked) > 2:
            break
        await asyncio.sleep(0.02)
    assert len(asked) > 2 and set(states(bench, job)) == {"pending"}
    (bench.folder / "down").unlink()
    await bench.until(job, "finished")
    assert set(states(bench, job)) == {"done"}


async def test_an_answer_that_reaches_the_service_late_counts_for_its_album(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The album's result was there before the last of its service's answers had been read: the
    service wasn't known to be down yet, and the album failed for it."""

    class Late:
        def __init__(self, conn: Any) -> None:
            self.conn = conn

        def __getattr__(self, name: str) -> Any:
            return getattr(self.conn, name)

        def recv(self) -> Any:
            if (message := self.conn.recv())[0] == "answered":
                time.sleep(0.1)
            return message

    serve: Any = SlotServer._serve
    monkeypatch.setattr(SlotServer, "_serve", lambda s, conn, of: serve(s, Late(conn), of))
    prepare(bench, monkeypatch)
    (bench.folder / "down").touch()
    job = lookups(bench, "a0", "a1", "a2")
    for _ in range(300):
        if bench.scheduler.unanswered:
            break
        await asyncio.sleep(0.02)
    assert set(states(bench, job)) == {"pending"}
    (bench.folder / "down").unlink()
    await bench.until(job, "finished")
    assert set(states(bench, job)) == {"done"}


async def test_a_service_no_job_needs_fails_the_album_as_before(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepare(bench, monkeypatch, needs=False)
    (bench.folder / "down").touch()
    job = lookups(bench, "a0", "a1")
    await bench.until(job, "finished")
    assert states(bench, job) == ["failed", "failed"]


async def test_what_a_job_waits_for_is_known_while_its_unit_runs(bench: Bench) -> None:
    """The services of a job of one unit were named once the unit was done."""
    limiter = bench.slots.limiter
    limiter.intervals["slow.test"] = 0.5
    limiter.names["slow.test"] = "MusicBrainz"
    bench.hook("ask")
    job = bench.add("1", "ask", ["only"], host="slow.test", asks=4)
    seen: list[dict[str, Any]] = []
    for _ in range(400):
        shown = bench.jobs.get(job) or {}
        if shown.get("state") == "finished":
            break
        if bench.scheduler.current.get(job):
            found = jobs_module.progress(bench.jobs, limiter, shown)
            if found["waiting_for"]:
                seen.append(found)
        await asyncio.sleep(0.05)
    assert seen and seen[0]["waiting_for"] == ["MusicBrainz"]
    assert [(s["name"], s["waiting"]) for s in seen[0]["services"]] == [("MusicBrainz", True)]
    await bench.until(job, "finished")
    assert jobs_module.progress(bench.jobs, limiter, bench.jobs.get(job) or {})["waiting_for"] == []


async def test_a_new_mirror_is_used_by_the_jobs_that_run_from_their_next_unit(
    bench: Bench,
) -> None:
    """Workers were set up with the mirror of the day they started, and kept it."""
    mirror: list[dict[str, object] | None] = [None]
    bench.hook("which", lambda _job, _subject: {"musicbrainz": mirror[0]})
    job = bench.add("1", "which", [f"a{i}" for i in range(6)], sleep=0.4)
    while len(bench.kept) < 2:
        await asyncio.sleep(0.01)
    mirror[0] = {"host": "192.0.2.7:5000", "https": False}
    await bench.until(job, "finished")
    ours = [detail for _, _, detail in bench.kept]
    before = [d for d in ours if d["musicbrainz"] is None]
    after = [d for d in ours if d["musicbrainz"] is not None]
    assert before and after and len(before) + len(after) == 6
    assert {d["pid"] for d in before}.isdisjoint({d["pid"] for d in after})


async def test_a_request_with_no_answer_is_waited_for_and_then_said_not_to_be_heard_from(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing was said while one request was out, for as long as it took to fail."""
    limiter = bench.slots.limiter
    monkeypatch.setattr(limits, "ASKED_AFTER", 0.3)
    monkeypatch.setattr(limits, "NO_ANSWER_AFTER", 0.8)
    limiter.intervals[HOST] = 0.0
    limiter.names[HOST] = "MusicBrainz"
    job = 7
    token = await limiter.slot(HOST, job=job)
    assert limiter.waiting_for(job) == [] and limiter.silent_for(job) == []
    await asyncio.sleep(0.4)
    assert limiter.waiting_for(job) == ["MusicBrainz"] and limiter.silent_for(job) == []
    await asyncio.sleep(0.5)
    assert limiter.silent_for(job) == ["MusicBrainz"]
    assert limiter.silent_for(8) == []
    limiter.answered(HOST, 200, token=token)
    assert limiter.waiting_for(job) == [] and limiter.silent_for(job) == []


async def test_a_service_that_gave_no_answer_twice_in_a_row_is_said_not_to_answer() -> None:
    """Requests given up on after ten seconds are never out for as long as it takes to say so."""
    limiter = Limiter({HOST: 0.0})
    limiter.names[HOST] = "MusicBrainz"
    limiter.answered(HOST, 0)
    assert limiter.waiting_for(7, [HOST]) == ["MusicBrainz"] and limiter.silent_for(7, [HOST]) == []
    limiter.answered(HOST, 0)
    assert limiter.silent_for(7, [HOST]) == ["MusicBrainz"] and limiter.silent_for(7) == []
    limiter.answered(HOST, 200)
    assert limiter.waiting_for(7, [HOST]) == [] and limiter.silent_for(7, [HOST]) == []
