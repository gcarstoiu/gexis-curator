# SPDX-License-Identifier: GPL-3.0-or-later
"""What a cancelled job had taken is given back: albums and artists as they were, and an album
cut off half way put back, whatever is stopped when (the review of release candidate 31)."""

import asyncio
import io
import os
import shutil
import signal
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from test_every_action import (  # noqa: F401  (a fixture)
    CHECKS,
    PASSWORD,
    ClientMaker,
    Curator,
    curator,
    folders_of,
    music_of,
    opened,
    snapshot,
    sounds,
)
from world_for_tests import ident

from gexis_curator import jobs as jobs_module
from gexis_curator import letting_go
from gexis_curator.app import JOBS_KEY
from gexis_curator.artists import ARTISTS_KEY
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.proposals import MATCH_KEY

pytestmark = pytest.mark.parametrize("curator", ["inplace"], indirect=True)
NEW, SECOND = "Ida/2009 - Not Identified", "Aldo/2002 - Second"
HELD = "SELECT folder, state FROM proposals WHERE state IN ('working', 'editing', 'applying')"


def hold(curator: Curator, queue: str) -> asyncio.Task[None]:  # noqa: F811
    """A queue on which something else is still at work."""
    task = asyncio.create_task(asyncio.sleep(3600))
    curator.client.app[SCHEDULER_KEY].running[queue] = task
    return task


async def freed(curator: Curator, queue: str) -> None:  # noqa: F811
    scheduler = curator.client.app[SCHEDULER_KEY]
    scheduler.running.pop(queue).cancel()
    scheduler.poke()
    await curator.idle()


def held(curator: Curator) -> list[Any]:  # noqa: F811
    return list(curator.client.app[JOBS_KEY].conn.execute(HELD).fetchall())


def sure(curator: Curator, folder: str) -> int:  # noqa: F811
    """An album in Identify, sure of its release."""
    matches = curator.client.app[MATCH_KEY]
    album = matches.libraries.album(1, folder)
    assert album is not None
    tags = [{"field": "genre", "from": None, "to": "Folk"}]
    changes = [{"file": f["name"], "tags": tags, "path": None} for f in album["files"]]
    chosen = {"release": ident(folder), "changes": changes, "cover": None}
    offered = {"release": ident(folder), "title": "x", "artist": "y", "files": [], "distance": 0.0}
    matches.proposals.keep(1, folder, "sure", [offered], chosen, {"seen": "s"}, None)
    found = matches.proposals.find(1, folder)
    assert found is not None
    return int(found["id"])


async def cancel(curator: Curator, job: int) -> None:  # noqa: F811
    await curator.ask(f"/api/jobs/{job}/cancel", {})


async def restarted(client_maker: ClientMaker, tmp_path: Path) -> Curator:
    again = await opened(client_maker, tmp_path, 1)
    await again.client.post("/api/login", json={"password": PASSWORD})
    return again


async def killed(curator: Curator) -> None:  # noqa: F811
    """The service gone at once, as in a power cut: what its workers were on is cut off."""
    scheduler = curator.client.app[SCHEDULER_KEY]
    for worker in list(scheduler.workers.values()):
        if worker.process.pid:
            os.kill(worker.process.pid, signal.SIGKILL)
    for task in scheduler.running.values():
        task.cancel()
    await curator.client.close()


async def test_a_waiting_use_cancelled_gives_its_albums_back(curator: Curator) -> None:  # noqa: F811
    proposals = curator.client.app[MATCH_KEY].proposals
    ids = [sure(curator, NEW)]
    before = proposals.get(ids[0])
    hold(curator, "1:you")
    job = (await curator.ask("use", {"proposals": ids}))["job"]["id"]
    assert held(curator) == [(NEW, "applying")]
    await cancel(curator, job)
    now = proposals.get(ids[0])
    assert now is not None and before is not None
    assert {**now, "updated": 0} == {**before, "updated": 0}
    # And at once it can be asked for again.
    await curator.ask("use", {"proposals": ids})
    await freed(curator, "1:you")
    assert held(curator) == [] and curator.failures() == []


async def test_a_pick_an_edit_and_a_move_of_one_cancelled(curator: Curator) -> None:  # noqa: F811
    proposals = curator.client.app[MATCH_KEY].proposals
    number = sure(curator, NEW)
    before = proposals.get(number)
    hold(curator, "1:you")
    other = {"release": ident("another")}
    job = (await curator.ask(f"/api/proposals/{number}/pick", other))["job"]["id"]
    assert held(curator) == [(NEW, "working")]
    await cancel(curator, job)
    now = proposals.get(number)
    assert now is not None and before is not None
    assert {**now, "updated": 0} == {**before, "updated": 0}
    # An edit of an album in Library, one with and one without a proposal of its own.
    known = proposals.find(1, SECOND)
    body = {"folders": [SECOND, "Cyd/2004 - Alone"], "album": {"genre": "Folk"}, "write": True}
    job = (await curator.ask("edit", body))["job"]["id"]
    assert len(held(curator)) == 2
    await cancel(curator, job)
    assert held(curator) == []
    assert (proposals.find(1, SECOND) or {}).get("state") == (known or {}).get("state")
    await freed(curator, "1:you")


async def test_an_edit_whose_writing_is_cancelled_waits_for_the_user(
    curator: Curator,  # noqa: F811
) -> None:
    proposals = curator.client.app[MATCH_KEY].proposals
    hold(curator, "1")
    # The library's own queue: the album is on it already, and for more than an Identify.
    curator.client.app[JOBS_KEY].add("1", "scan", [SECOND], {"library": 1})
    body = {"folders": [SECOND], "album": {"genre": "Folk"}, "write": True}
    await curator.ask("edit", body)
    for _ in range(200):
        await asyncio.sleep(0.05)
        if held(curator) == [(SECOND, "applying")]:
            break
    jobs = curator.client.app[JOBS_KEY]
    [writes] = [j["id"] for j in jobs.all() if j["kind"] == "apply" and j["state"] == "queued"]
    await cancel(curator, writes)
    found = proposals.find(1, SECOND)
    assert found is not None and found["state"] == "edited"
    assert "cancelled" in found["detail"]["apply_error"]


def picture(side: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (side, side), (side % 255, 20, 90)).save(out, "JPEG")
    return out.getvalue()


async def test_an_artist_whose_picture_waited_is_as_before(
    curator: Curator,  # noqa: F811
    aiohttp_client: ClientMaker,
    tmp_path: Path,
) -> None:
    artists = curator.client.app[ARTISTS_KEY].artists
    listed = (await curator.ask("artists"))["artists"]
    mbid = next(a["mbid"] for a in listed if a["folder"])
    path = f"/api/libraries/1/artists/art/upload?mbid={mbid}&topic=picture"
    jpeg = {"Content-Type": "image/jpeg"}

    async def upload(side: int) -> tuple[int, Any]:
        r = await curator.client.post(path, data=picture(side), headers=jpeg)
        return r.status, await r.json()

    hold(curator, "1:you")
    status, said = await upload(800)
    assert status == 202 and artists.all(1)[mbid]["state"] == "writing"
    await cancel(curator, said["job"]["id"])
    assert mbid not in artists.all(1)  # nothing was kept of it before
    await freed(curator, "1:you")
    status, _ = await upload(810)
    assert status == 202
    await curator.idle()
    before = artists.all(1)[mbid]
    assert before["state"] == "written" and "back" not in before["detail"]
    # Chosen anew, and the service gone before its turn: at the start it is as before.
    hold(curator, "1:you")
    status, said = await upload(820)
    assert status == 202 and artists.all(1)[mbid]["state"] == "writing"
    curator.client.app[JOBS_KEY].set_state(said["job"]["id"], "cancelled")
    await killed(curator)
    again = await restarted(aiohttp_client, tmp_path)
    now = again.client.app[ARTISTS_KEY].artists.all(1)[mbid]
    assert {**now, "updated": 0} == {**before, "updated": 0}


@pytest.mark.parametrize("wait", [0.0, 0.02, 0.05, 0.1, 0.2, 0.4])
@pytest.mark.parametrize("action", ["rename", "covers"])
async def test_an_action_cancelled_and_cut_off_leaves_no_album_half_done(
    curator: Curator,  # noqa: F811
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    action: str,
    wait: float,
) -> None:
    before, heard = snapshot(curator.root), sounds(curator.root)
    folders = [f for f in await folders_of(curator) if f != "Hana/2008 - Has All"]
    job = await curator.start(action, folders)
    jobs = curator.client.app[JOBS_KEY]
    while (jobs.get(job) or {})["units"]["done"] < 2:
        await asyncio.sleep(0.005)
    await asyncio.sleep(wait)
    # Refused where it has just finished.
    await curator.client.post(f"/api/jobs/{job}/cancel", json={})
    await killed(curator)
    again = await restarted(aiohttp_client, tmp_path)
    await settled(again)
    jobs = again.client.app[JOBS_KEY]
    assert held(again) == [] and sounds(again.root) == heard
    # Each album whole, one way or the other: those done, and the rest as they were.
    done = {u["subject"] for u in jobs.results(job) if u["state"] == "done"}
    now = snapshot(again.root)
    for path, digest in before.items():
        if not any(path.startswith(f"{folder}/") for folder in done):
            assert now.get(path) == digest, path
    assert not [p for p in again.root.rglob(".*")]
    states = {a["folder"]: a["state"] for a in (await again.ask("albums"))["albums"]}
    assert set(states.values()) <= {None, "applied"}, states
    # Free for any other action, and Undo of what was done puts all of it back.
    if again.client.app[JOBS_KEY].conn.execute("SELECT 1 FROM undo LIMIT 1").fetchone():
        await again.ask(f"/api/jobs/{job}/undo", {})
        await again.idle()
    assert again.left() == [] and snapshot(again.root) == before
    started = await again.start("clean", await folders_of(again))
    await again.idle()
    assert {u["result"]["state"] for u in jobs.results(started)} <= {"applied", "no old tags"}


async def settled(curator: Curator) -> None:  # noqa: F811
    """Until nothing is being put back, and no job runs."""
    scheduler = curator.client.app[SCHEDULER_KEY]
    for _ in range(600):
        await asyncio.sleep(0.05)
        if not scheduler.on and not curator.client.app[JOBS_KEY].runnable():
            return
    raise TimeoutError(f"{scheduler.on}")


async def test_an_album_cut_off_is_put_back_once_its_folder_is_there(
    curator: Curator,  # noqa: F811
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The share is late at the start after a power cut."""
    monkeypatch.setattr(letting_go, "LOOK_AGAIN", 0.2)
    before = snapshot(curator.root)
    folders = await folders_of(curator)
    job = await curator.start("rename", folders)
    jobs = curator.client.app[JOBS_KEY]
    # Cut off at an album some of whose files have their new names.
    kept = "SELECT folder FROM undo WHERE job_id = ? GROUP BY folder HAVING COUNT(*) > 0"
    while not (
        cut := {r[0] for r in jobs.conn.execute(kept, (job,)).fetchall()}
        - {u["subject"] for u in jobs.results(job) if u["state"] == "done"}
    ):
        await asyncio.sleep(0.001)
    jobs.set_state(job, "cancelled")
    await killed(curator)
    away = tmp_path / "away"
    shutil.move(curator.root, away)
    again = await restarted(aiohttp_client, tmp_path)
    await asyncio.sleep(0.5)
    scheduler = again.client.app[SCHEDULER_KEY]
    # Held until then, so that nothing else is done to it.
    assert {folder for _, folder in scheduler.on} == cut
    shutil.move(away, curator.root)
    await settled(again)
    assert held(again) == [] and scheduler.on == {}
    now = snapshot(again.root)
    for folder in cut:
        mine = {p: d for p, d in before.items() if p.startswith(f"{folder}/")}
        assert mine and {p: d for p, d in now.items() if p in mine} == mine


async def test_two_actions_dont_wait_for_each_other(curator: Curator) -> None:  # noqa: F811
    """An album a paused job has, and two actions that both want it: each leaves it, with why.
    Both stood one album short of the end for ever."""
    jobs = curator.client.app[JOBS_KEY]
    number = sure(curator, SECOND)
    hold(curator, "1:you")
    use = (await curator.ask(f"/api/proposals/{number}/use", {}))["job"]["id"]
    await curator.ask(f"/api/jobs/{use}/pause", {})
    await freed(curator, "1:you")
    folders = [SECOND, "Cyd/2004 - Alone"]
    from gexis_curator import one_go

    started = [
        one_go.start(jobs, 1, "covers", folders, {"find_cover": True}),
        one_go.start(jobs, 1, "rename", folders, {"rename": True}),
    ]
    curator.client.app[SCHEDULER_KEY].poke()
    await curator.idle()
    for job in started:
        came = {u["subject"]: u["result"] for u in jobs.results(job)}
        assert came[SECOND]["code"] == "busy" and "paused" in came[SECOND]["reason"]
        assert came["Cyd/2004 - Alone"]["state"] != "not applied"
    # One that waits its turn does let go of it: it is waited for.
    hold(curator, "1:you")
    await curator.ask(f"/api/jobs/{use}/resume", {})
    job = one_go.start(jobs, 1, "covers", [SECOND], {"find_cover": True})
    curator.client.app[SCHEDULER_KEY].poke()
    await asyncio.sleep(3)
    assert jobs.state(job) == "running"
    await freed(curator, "1:you")
    [unit] = jobs.results(job)
    assert unit["result"].get("code") != "busy"


def shut(curator: Curator, folder: str, on: bool) -> None:  # noqa: F811
    """An album's folder that can't be written into, or can again."""
    files = music_of(curator, folder)
    files[0].parent.chmod(0o555 if on else 0o755)
    for file in files:
        file.chmod(0o444 if on else 0o644)


async def test_an_edit_that_cant_be_written_is_told_and_dropped(
    curator: Curator,  # noqa: F811
) -> None:
    matches = curator.client.app[MATCH_KEY]
    before = matches.proposals.find(1, SECOND)
    shut(curator, SECOND, True)
    body = {"folders": [SECOND], "album": {"genre": "Folk"}, "write": True}
    await curator.ask("edit", body)
    await curator.idle()
    shut(curator, SECOND, False)

    async def row() -> dict[str, Any]:
        listed = (await curator.ask("albums"))["albums"]
        return next(a for a in listed if a["folder"] == SECOND)

    album = await row()
    assert "may not write" in album["unwritten"] and album["place"] == "library"
    refused = await curator.client.post("/api/libraries/1/edit", json=body)
    said = await refused.json()
    assert refused.status == 409 and "Try it again or drop it first" in said["message"]
    await curator.ask(f"/api/proposals/{album['proposal']}/drop", {})
    album = await row()
    assert album["unwritten"] is None and album["place"] == "library"
    now = matches.proposals.find(1, SECOND)
    assert (now or {}).get("state") == (before or {}).get("state")
    # Free for another, which is written.
    await curator.ask("edit", body)
    await curator.idle()
    assert (await row())["state"] == "applied"


async def test_an_album_and_its_unit_are_known_as_written_together(
    curator: Curator,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gone between the two, the curator took an album it had written for one that it hadn't:
    another start said that nothing waited to be written."""
    before = snapshot(curator.root)
    jobs = curator.client.app[JOBS_KEY]
    real, left = jobs.unit_finished, [1]

    def unit_finished(job: int, seq: int, outcome: str, detail: Any) -> None:
        if left[0]:
            left[0] -= 1
            raise sqlite3.OperationalError("disk I/O error")
        real(job, seq, outcome, detail)

    monkeypatch.setattr(jobs, "unit_finished", unit_finished)
    job = await curator.start("rename", [SECOND, "Cyd/2004 - Alone"])
    await curator.idle()
    assert jobs.state(job) == "paused"
    assert held(curator) == [(SECOND, "applying")]  # as it was before its unit's end
    await curator.ask(f"/api/jobs/{job}/resume", {})
    await curator.idle()
    assert [u["result"]["state"] for u in jobs.results(job)] == ["applied", "applied"]
    await curator.ask(f"/api/jobs/{job}/undo", {})
    await curator.idle()
    assert curator.left() == [] and snapshot(curator.root) == before


async def test_a_job_paused_half_way_through_an_album_and_cancelled(
    curator: Curator,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = snapshot(curator.root)
    jobs = curator.client.app[JOBS_KEY]

    def unit_finished(*_args: Any) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(jobs, "unit_finished", unit_finished)
    job = await curator.start("rename", [SECOND])
    await curator.idle()
    monkeypatch.undo()
    assert jobs.state(job) == "paused" and snapshot(curator.root) != before
    await cancel(curator, job)
    await settled(curator)
    assert held(curator) == [] and snapshot(curator.root) == before
    listed = (await curator.ask("albums"))["albums"]
    assert next(a for a in listed if a["folder"] == SECOND)["state"] in (None, "applied")
    # As the index has it, too: a check finds nothing to read.
    await curator.ask("scan", {})
    await curator.idle()
    [scan] = [j for j in jobs.all() if j["kind"] == "scan"][:1]
    assert scan["units"]["total"] == 0


@pytest.mark.parametrize("action", ["rename", "covers", "lyrics"])
async def test_a_disk_gone_and_back_while_albums_are_written(
    curator: Curator,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    action: str,
) -> None:
    """Each album left was marked as gone, and lost its place; now the run waits, and carries
    on by itself."""
    monkeypatch.setattr(jobs_module, "LOOK_AGAIN", 0.2)
    before = snapshot(curator.root)
    folders = await folders_of(curator)
    if action == "covers":
        folders.remove("Hana/2008 - Has All")
    job = await curator.start(action, folders)
    jobs, scheduler = curator.client.app[JOBS_KEY], curator.client.app[SCHEDULER_KEY]
    while (jobs.get(job) or {})["units"]["done"] < 2:
        await asyncio.sleep(0.005)
    away = tmp_path / "away"
    shutil.move(curator.root, away)
    for _ in range(400):
        await asyncio.sleep(0.02)
        if scheduler.away or jobs.state(job) != "running":
            break
    assert jobs.state(job) == "running" and "isn’t there" in scheduler.away[job]
    listed = (await curator.ask("/api/jobs"))["jobs"]
    assert "isn’t there" in next(j for j in listed if j["id"] == job)["away"]
    shutil.move(away, curator.root)
    await curator.idle()
    assert curator.failures() == [] and held(curator) == []
    CHECKS[action](curator)
    await curator.ask(f"/api/jobs/{job}/undo", {})
    await curator.idle()
    assert curator.left() == [] and snapshot(curator.root) == before


async def test_a_job_cancelled_while_it_waits_for_the_folder_lets_go_at_once(
    curator: Curator,  # noqa: F811
    tmp_path: Path,
) -> None:
    """Its lanes with nothing to do yet slept on for half a minute, and it kept its albums."""
    folders = await folders_of(curator)
    away = tmp_path / "away"
    shutil.move(curator.root, away)
    job = await curator.start("clean", folders)
    scheduler = curator.client.app[SCHEDULER_KEY]
    async with asyncio.timeout(20):
        while job not in scheduler.away:
            await asyncio.sleep(0.02)
    await cancel(curator, job)
    async with asyncio.timeout(5):
        while held(curator) or scheduler.running:
            await asyncio.sleep(0.05)
    shutil.move(away, curator.root)


async def test_the_last_album_out_of_a_folder_leaves_it_empty_and_no_job_waits(
    curator: Curator,  # noqa: F811
    tmp_path: Path,
) -> None:
    """An empty folder is a disk that isn't connected only while the library has albums: moved
    out one by one, and back, and copied and the copies taken away."""
    for way in ("move", "copy"):
        old, new = tmp_path / "music" / f"{way} from", tmp_path / "music" / f"{way} to"
        for album in (SECOND, "Cyd/2004 - Alone"):
            shutil.copytree(curator.root / album, old / album)
        new.mkdir()
        before = snapshot(old)
        body = {"folder": str(old), "mode": way, "copy_to": str(new), "players": ["lyrion"]}
        await curator.ask("/api/libraries", {**body, "load": "load"})
        await curator.idle()
        listed = (await curator.ask("/api/libraries"))["libraries"]
        source = next(lib["id"] for lib in listed if lib["folder"] == str(old))
        async with asyncio.timeout(20):
            job = (await curator.ask(f"/api/libraries/{source}/move", {}))["job"]["id"]
            await curator.idle()
            assert curator.failures() == [], way
            assert snapshot(old) == ({} if way == "move" else before) and snapshot(new)
            jobs = curator.client.app[JOBS_KEY].all()
            [writes] = [j["id"] for j in jobs if j["kind"] == "apply" and j["id"] > job]
            await curator.ask(f"/api/jobs/{writes}/undo", {})
            await curator.idle()
        assert curator.left() == [] and snapshot(old) == before and snapshot(new) == {}


async def test_an_edit_that_cant_be_written_waits_whatever_starts(
    curator: Curator,  # noqa: F811
    aiohttp_client: ClientMaker,
    tmp_path: Path,
) -> None:
    """It was written by itself at a later start, once its folder could be written into."""
    before = snapshot(curator.root)
    shut(curator, SECOND, True)
    body = {"folders": [SECOND], "album": {"genre": "Folk"}, "write": True}
    await curator.ask("edit", body)
    await curator.idle()
    shut(curator, SECOND, False)
    await curator.client.close()
    for turn in range(2):
        again = await restarted(aiohttp_client, tmp_path)
        await asyncio.sleep(0.3)
        await again.idle()
        found = again.client.app[MATCH_KEY].proposals.find(1, SECOND)
        assert found is not None and found["state"] == "edited"
        assert "may not write" in found["detail"]["apply_error"]
        assert snapshot(again.root) == before
        number = int(found["id"])
        if turn == 0:
            await again.client.close()
    # Asked for again, it is written.
    await again.ask(f"/api/proposals/{number}/apply?now=1", {})
    await again.idle()
    now = again.client.app[MATCH_KEY].proposals.find(1, SECOND)
    assert now is not None and now["state"] == "applied" and not now["detail"]["apply_error"]
    assert snapshot(again.root) != before


@pytest.mark.parametrize("action", ["clean", "rename", "covers", "lyrics", "sound"])
async def test_an_action_leaves_out_an_album_whose_edit_waits(
    curator: Curator,  # noqa: F811
    action: str,
) -> None:
    """It wrote the edit that couldn't be written along with what it had found, unasked."""
    before = snapshot(curator.root)
    shut(curator, SECOND, True)
    await curator.ask("edit", {"folders": [SECOND], "album": {"genre": "Folk"}, "write": True})
    await curator.idle()
    shut(curator, SECOND, False)
    job = await curator.start(action, [SECOND])
    await curator.idle()
    (unit,) = curator.client.app[JOBS_KEY].results(job)
    assert unit["result"]["state"] == "not applied"
    assert "Try it again or drop it first" in unit["result"]["reason"]
    assert snapshot(curator.root) == before
    found = curator.client.app[MATCH_KEY].proposals.find(1, SECOND)
    assert found is not None and "may not write" in found["detail"]["apply_error"]
    await curator.ask(f"/api/proposals/{found['id']}/apply?now=1", {})
    await curator.idle()
    now = curator.client.app[MATCH_KEY].proposals.find(1, SECOND)
    assert now is not None and now["state"] == "applied"
