# SPDX-License-Identifier: GPL-3.0-or-later
"""Jobs that wait, for an album, for a folder or for a lane, and what goes on meanwhile: none
waits for what only comes after it, for a folder it doesn't need, or longer than it must (the
second review of the fixes after release candidate 31)."""

import asyncio
import json
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
import test_moving as moving
from test_changing_settings import with_albums
from test_every_action import (  # noqa: F401  (a fixture)
    IN_LIBRARY,
    ClientMaker,
    Curator,
    curator,
    folders_of,
    snapshot,
)
from test_job_troubles import KINDS, Bench, bench  # noqa: F401  (a fixture)
from test_letting_go import held, hold, killed, restarted, settled

from gexis_curator import jobs as jobs_module
from gexis_curator import one_go, removing
from gexis_curator.app import JOBS_KEY, ONE_KEY
from gexis_curator.jobs import SCHEDULER_KEY, Hooks, Scheduler
from gexis_curator.letting_go import _needed
from gexis_curator.library import SERVICE_KEY
from gexis_curator.listing import Unlisted
from gexis_curator.one_go import ADOPTED
from gexis_curator.proposals import MATCH_KEY

IN_PLACE = pytest.mark.parametrize("curator", ["inplace"], indirect=True)
ALONE, SECOND = "Cyd/2004 - Alone", "Aldo/2002 - Second"
GONE = "the library’s folder isn’t there. Is its disk or share connected?"


async def within(seconds: float, check: Any) -> None:
    async with asyncio.timeout(seconds):
        while not check():
            await asyncio.sleep(0.02)


# For an album ────────────────────────────────────────────────────────────────


@IN_PLACE
@pytest.mark.parametrize("body", [{"find_cover": True}, {"rename": True}], ids=["covers", "rename"])
async def test_an_albums_own_action_doesnt_wait_for_the_edit_behind_it(
    curator: Curator,  # noqa: F811
    body: dict[str, Any],
) -> None:
    """Both on the queue of what the user waits for: the edit has the album from the moment it
    is asked for, and its turn comes only after the action's."""
    hold(curator, "1:you")
    first = await curator.ask("edit", {"folders": [ALONE], "album": {}, "now": True, **body})
    typed = {"folders": [ALONE], "album": {"genre": "Folk"}, "write": True}
    await curator.ask("edit", typed)
    jobs, scheduler = curator.client.app[JOBS_KEY], curator.client.app[SCHEDULER_KEY]
    scheduler.running.pop("1:you").cancel()
    scheduler.poke()
    async with asyncio.timeout(15):
        await curator.idle()
    [unit] = jobs.results(first["job"]["id"])
    assert unit["result"]["code"] == "busy" and "after this one" in unit["result"]["reason"]
    found = curator.client.app[MATCH_KEY].proposals.find(1, ALONE)
    assert found is not None and found["state"] == "applied" and held(curator) == []


@IN_PLACE
async def test_two_queues_dont_wait_for_each_other(curator: Curator) -> None:  # noqa: F811
    """Each queue's action wants an album that a job behind the other's has: an edit asked for
    behind the first, and an action resumed behind the second, half way through the album."""
    jobs, scheduler = curator.client.app[JOBS_KEY], curator.client.app[SCHEDULER_KEY]
    hold(curator, "1:you")
    hold(curator, "1:rename")
    first = one_go.start(jobs, 1, "lyrics", [ALONE], None, True)
    ahead = await curator.start("rename", [SECOND])
    params = (jobs.get(ahead) or {})["params"]
    behind = one_go.start(jobs, 1, "rename", [ALONE], params)
    await curator.ask("edit", {"folders": [SECOND], "album": {"genre": "Folk"}, "write": True})
    resumed = jobs.get(behind)
    assert resumed is not None
    curator.client.app[ONE_KEY].taken(resumed, ALONE)
    for queue in ("1:you", "1:rename"):
        scheduler.running.pop(queue).cancel()
    scheduler.poke()
    async with asyncio.timeout(20):
        await curator.idle()
    assert scheduler.waits == {}
    came = [jobs.results(job)[0]["result"] for job in (first, ahead, behind)]
    left = [one for one in came if one.get("code") == "busy"]
    assert len(left) == 1 and "after this one" in left[0]["reason"]
    assert came[-1].get("code") != "busy" and held(curator) == []


@IN_PLACE
async def test_what_a_cancelled_edit_had_found_is_given_back_at_the_first_start(
    curator: Curator,  # noqa: F811
    aiohttp_client: ClientMaker,
    tmp_path: Path,
) -> None:
    """Release candidate 31 left it on the albums; the step for what older versions left would
    have written it, though the user had cancelled it."""
    before, matches = snapshot(curator.root), curator.client.app[MATCH_KEY]
    jobs, proposals = curator.client.app[JOBS_KEY], matches.proposals
    job = jobs.add("1:you", "edit", [SECOND, ALONE], {"library": 1, "typed": True, "write": True})
    jobs.unit_finished(job, 0, "done", {"state": "edited"})
    jobs.set_state(job, "cancelled")
    names = [f["name"] for f in (matches.libraries.album(1, SECOND) or {})["files"]]
    tags = [{"field": "genre", "from": None, "to": "Folk"}]
    changes = [{"file": n, "tags": tags, "path": None} for n in names]
    chosen = {"release": None, "changes": changes, "cover": None}
    proposals.keep(1, SECOND, "edited", [], chosen, {"pre_edit": None}, job)
    proposals.conn.execute("DELETE FROM settings WHERE key = ?", (ADOPTED,))
    await curator.client.close()
    again = await restarted(aiohttp_client, tmp_path)
    await again.idle()
    assert again.client.app[MATCH_KEY].proposals.find(1, SECOND) is None
    assert snapshot(again.root) == before


# For a folder ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_an_undo_waits_only_for_the_folders_it_changes(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    """Copies are taken away from the library, whether or not the disk they came from is
    there; albums moved go back into that folder, and wait for it."""
    monkeypatch.setattr(jobs_module, "LOOK_AGAIN", 0.2)
    old, new = moving.share(tmp_path) / "old", tmp_path / "share" / "new"
    client = await moving.service(aiohttp_client, tmp_path)
    await moving.add(client, tmp_path, mode)
    before = snapshot(old)
    job = await moving.moved(client)
    shutil.move(old, tmp_path / "unplugged")
    undo = (await (await client.post(f"/api/jobs/{job}/undo", json={})).json())["job"]["id"]
    jobs, scheduler = client.app[JOBS_KEY], client.app[SCHEDULER_KEY]
    await within(10, lambda: undo in scheduler.away or jobs.state(undo) == "finished")
    assert (undo in scheduler.away) == (mode == "move")
    if mode == "move":
        there = snapshot(new)
        assert there and not old.exists()
        shutil.move(tmp_path / "unplugged", old)
        await within(15, lambda: jobs.state(undo) == "finished")
        assert snapshot(old) == before


async def test_which_folders_a_job_needs(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    """What an album goes into another folder for needs both; anything else only its own."""
    moving.share(tmp_path)
    client = await moving.service(aiohttp_client, tmp_path)
    await moving.add(client, tmp_path, "copy")
    jobs, libraries = client.app[JOBS_KEY], client.app[SERVICE_KEY].libraries

    def needs(kind: str, **params: Any) -> list[str]:
        job = {"id": 0, "kind": kind, "library": "1", "params": {"library": 1, "of": 0, **params}}
        return [Path(one["folder"]).name for one, _ in _needed(jobs, libraries, job, "x")]

    for kind in ("scan", "match", "pick", "edit", "lyrics", "sound", "health", "delete"):
        assert needs(kind) == ["old"]
    assert needs("apply", what=["covers"]) == needs("apply", what=["identify"]) == ["old", "new"]
    assert needs("apply", cover_only="x") == needs("apply", quarantine="x") == ["old"]
    assert (needs("undo"), needs("undo", quarantine=True)) == (["new"], [])
    jobs.conn.execute("UPDATE libraries SET mode = 'move' WHERE id = 1")
    assert needs("apply", what=["covers"]) == needs("apply", what=["together"]) == ["old"]
    for goes in ({"tags_only": True}, {"place": "move"}, {"what": ["sort"]}):
        assert needs("apply", **goes) == ["old", "new"]
    assert (needs("undo"), needs("undo", quarantine=True)) == (["old", "new"], ["old"])


@IN_PLACE
async def test_a_library_whose_job_waits_can_be_removed(
    curator: Curator,  # noqa: F811
    tmp_path: Path,
) -> None:
    """The album the job was on last counted as being written, for as long as it waited."""
    scheduler, jobs = curator.client.app[SCHEDULER_KEY], curator.client.app[JOBS_KEY]
    job = await curator.start("rename", IN_LIBRARY)
    await within(15, lambda: (jobs.get(job) or {})["units"]["done"])
    curator.root.rename(tmp_path / "elsewhere")
    await within(15, lambda: job in scheduler.away)
    shown = next(j for j in (await curator.ask("/api/jobs"))["jobs"] if j["id"] == job)
    assert "now" not in shown and shown["away"]
    assert (await curator.ask("removal"))["writing"] is None
    await curator.ask("/api/libraries/1/remove", {})
    libraries = curator.client.app[SERVICE_KEY].libraries
    await within(15, lambda: not libraries.leaving)


@IN_PLACE
async def test_a_job_that_waits_and_hasnt_begun_doesnt_hold_the_settings(
    curator: Curator,  # noqa: F811
    tmp_path: Path,
) -> None:
    """The disk may be away for days. Part of its albums done, or one half done, the job holds
    them, as the rest would be named another way."""
    scheduler, jobs = curator.client.app[SCHEDULER_KEY], curator.client.app[JOBS_KEY]

    async def refused() -> str | None:
        names = {"template": "%albumartist%/%album%/%track% %title%"}
        r = await curator.client.post("/api/profiles/1/template", json=names)
        assert r.status in (200, 409)
        return None if r.status == 200 else str((await r.json())["message"])

    curator.root.rename(tmp_path / "elsewhere")
    job = await curator.start("rename", IN_LIBRARY)
    await within(15, lambda: job in scheduler.away)
    assert await refused() is None
    jobs.conn.execute(
        "INSERT INTO undo (job_id, library_id, folder, action, detail, images, state, created)"
        " VALUES (?, 1, ?, 'tags', '{}', '[]', 'kept', 'x')",
        (job, IN_LIBRARY[0]),
    )
    assert "waits for the music folder" in (await refused() or "")
    jobs.conn.execute("DELETE FROM undo WHERE job_id = ?", (job,))
    jobs.unit_finished(job, 0, "done", {"state": "applied"})
    assert "waits for the music folder" in (await refused() or "")
    await curator.ask(f"/api/jobs/{job}/cancel", {})
    assert await refused() is None


@IN_PLACE
async def test_a_removal_waits_for_the_album_that_is_put_back(
    curator: Curator,  # noqa: F811
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before, jobs = snapshot(curator.root), curator.client.app[JOBS_KEY]
    job = await curator.start("rename", await folders_of(curator))
    begun = "SELECT DISTINCT folder FROM undo WHERE job_id = ?"
    async with asyncio.timeout(20):
        while not (
            cut := {r[0] for r in jobs.conn.execute(begun, (job,)).fetchall()}
            - {u["subject"] for u in jobs.results(job) if u["state"] == "done"}
        ):
            await asyncio.sleep(0.001)
    jobs.set_state(job, "cancelled")
    await killed(curator)
    real = Scheduler.ask

    async def slowly(self: Scheduler, *asked: Any) -> Any:
        await asyncio.sleep(0.8)
        return await real(self, *asked)

    monkeypatch.setattr(Scheduler, "ask", slowly)
    monkeypatch.setattr(removing, "RETRY", 0.1)
    again = await restarted(aiohttp_client, tmp_path)
    scheduler = again.client.app[SCHEDULER_KEY]
    await within(5, lambda: scheduler.current.get(job))
    # Refused until it is done, or waited for as its records are cleared.
    async with asyncio.timeout(30):
        while (await again.client.post("/api/libraries/1/remove", json={})).status == 409:
            await asyncio.sleep(0.1)
    await within(20, lambda: not again.client.app[SERVICE_KEY].libraries.leaving)
    assert not scheduler.on  # its records stay until it is put back
    await settled(again)
    now = snapshot(again.root)
    for path, digest in before.items():
        if any(path.startswith(f"{folder}/") for folder in cut):
            assert now.get(path) == digest


async def test_cancelling_a_look_up_of_many_artists_is_done_at_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Each artist left read them all: half a minute for 1,500, and no page meanwhile."""
    client = await with_albums(aiohttp_client, tmp_path)
    jobs, many = client.app[JOBS_KEY], [str(uuid.UUID(int=n)) for n in range(1500)]
    words = {"name": "x", "bio": {"text": "Words about the artist. " * 120}}
    jobs.conn.executemany(
        "INSERT INTO artists (library_id, mbid, state, detail, updated) VALUES (1, ?, ?, ?, 'x')",
        [(m, "writing" if n < 2 else "kept", json.dumps(words)) for n, m in enumerate(many)],
    )
    running: dict[str, Any] = client.app[SCHEDULER_KEY].running
    running["1:artists"] = None
    job = jobs.add("1:artists", "artists", many, {"library": 1, "names": {}})
    began = time.monotonic()
    assert (await client.post(f"/api/jobs/{job}/cancel", json={})).status == 200
    assert time.monotonic() - began < 2
    states = "SELECT state, COUNT(*) FROM artists GROUP BY state"
    assert jobs.conn.execute(states).fetchall() == [("kept", 1500)]
    running.clear()


# For a lane ──────────────────────────────────────────────────────────────────


@pytest.fixture
def lanes(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> Bench:  # noqa: F811
    """A bench whose library's folder is away, and whose checks can't be listed."""
    for kind in ("listing", "report"):
        monkeypatch.setitem(KINDS, kind, "kinds_for_tests:record")
    bench.scheduler.missing = lambda _job: GONE

    async def listed(*_: Any) -> list[str]:
        raise Unlisted(GONE)

    bench.hooks["scan"] = Hooks(listed=listed)
    return bench


async def test_one_check_at_a_time_goes_ahead_of_an_identify_with_lanes(lanes: Bench) -> None:
    """Each lane looked for one: the check and its report ran at once, and the job that waited
    met an error as the second of them ended."""
    job = lanes.add("1", "match", [f"a{i}" for i in range(60)])
    await within(10, lambda: job in lanes.scheduler.away)
    check = lanes.add("1", "scan", [], listing=True, sleep=0.4)
    report = lanes.add("1", "report", ["report"], group=check, sleep=0.4)
    together = 0

    def ended() -> bool:
        nonlocal together
        both = {lanes.jobs.state(check), lanes.jobs.state(report)}
        together += both == {"running"}
        return both == {"finished"}

    await within(15, ended)
    await asyncio.sleep(0.6)
    assert together == 0
    assert lanes.jobs.state(job) == "running" and lanes.scheduler.checking == {}


async def test_a_check_cut_off_as_it_ran_ahead_does_so_again(lanes: Bench) -> None:
    """After the restart it counts as running already, and stood behind the job that waits."""
    job = lanes.jobs.add("1", "match", ["a", "b"], {})
    check = lanes.jobs.add("1", "scan", [], {"listing": True, "log": str(lanes.folder / "log")})
    for each in (job, check):
        lanes.jobs.set_state(each, "running")
    lanes.scheduler.poke()
    await lanes.until(check, "finished", 10)
    assert lanes.jobs.state(job) == "running"


@pytest.mark.parametrize("action", ["cancelled", "paused"])
async def test_lanes_that_wait_look_up_as_their_job_stops(lanes: Bench, action: str) -> None:
    """Those beyond the pace looked again only after half a minute, and its queue stood still."""
    job = lanes.add("1:health", "health", ["a", "b", "c"])
    await within(10, lambda: job in lanes.scheduler.away)
    lanes.jobs.set_state(job, action)
    await within(3, lambda: not lanes.scheduler.running)


async def test_lanes_that_wait_look_up_as_the_last_album_is_left(
    bench: Bench,  # noqa: F811
) -> None:
    bench.scheduler.held = lambda _job, _subject: True  # by a paused job
    # The first lane is held up for a moment, as by a look at the disk.
    looks = [asyncio.ensure_future(asyncio.sleep(0.1))]
    bench.scheduler.settling = lambda _job: looks.pop() if looks else None
    job = bench.add("1:clean", "apply", ["a"], find="clean", now=True)
    await bench.until(job, "finished", 3)
    [unit] = bench.jobs.results(job)
    assert unit["result"]["code"] == "busy"
