# SPDX-License-Identifier: GPL-3.0-or-later
"""An Undo pressed while its job still runs, waits or is paused is kept by the service, not by
the open page: what hasn't begun is cancelled, what is written is put back
once it is, and the jobs list says so."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from test_undo import ClientMaker, Curator, album, snapshot

from gexis_curator import letting_go
from gexis_curator.apply import APPLY_KEY
from gexis_curator.jobs import SCHEDULER_KEY


def curator(aiohttp_client: ClientMaker, tmp_path: Path) -> Curator:
    return Curator(aiohttp_client, tmp_path)


async def start_slow(maker: Curator, names: tuple[str, ...]) -> tuple[int, dict[str, str]]:
    """A rename of these albums, begun and slow, with the first of them written."""
    for name in names:
        album(maker.music / name, name.title())
    await maker.up(apply="slow_apply")
    await maker.add()
    before = snapshot(maker.music)
    await maker.ask("1/edit", {"folders": list(names), "album": {}, "rename": True})
    for _ in range(600):
        if (maker.music / "Band").is_dir() and any((maker.music / "Band").iterdir()):
            break
        await asyncio.sleep(0.02)
    return maker.last(), before


async def undone(c: Curator, n: int = 1) -> None:
    """Until the job has stopped and the Undos that were kept for it have ended."""
    for _ in range(4500):
        undos = [j for j in c.jobs.all() if j["kind"] == "undo"]
        if len(undos) >= n and all(j["state"] == "finished" for j in undos):
            return
        await asyncio.sleep(0.02)
    raise TimeoutError


async def test_an_undo_of_a_job_under_way_is_kept_by_the_service(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """It answered 409 "hasn't finished", and the open page asked again every 0.7 s."""
    c = curator(aiohttp_client, tmp_path)
    job, before = await start_slow(c, ("tide", "ebb", "reef"))
    assert c.jobs.state(job) == "running"
    status, answer = await c.asked(f"/api/jobs/{job}/undo", {})
    assert status == 202, answer
    assert answer["job"]["id"] == job and answer["job"]["undoing"]["all"] is True
    shown = next(j for j in (await c.ask("/api/jobs"))["jobs"] if j["id"] == job)
    assert shown["undoing"]["says"] == "To be undone once it is written."
    assert "undo_asked" not in shown["params"]
    await undone(c)
    assert c.jobs.state(job) == "cancelled"
    assert snapshot(c.music) == before
    [undo] = [j for j in c.jobs.all() if j["kind"] == "undo"]
    assert undo["state"] == "finished"
    # Said once: a second press has nothing left to put back.
    status, answer = await c.asked(f"/api/jobs/{job}/undo", {})
    assert status == 409 and answer["error"] == "nothing"


async def test_an_undo_of_a_paused_job_goes_at_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    c = curator(aiohttp_client, tmp_path)
    job, before = await start_slow(c, ("tide", "ebb"))
    await c.ask(f"/api/jobs/{job}/pause", {})
    status, answer = await c.asked(f"/api/jobs/{job}/undo", {})
    assert status == 202, answer
    await undone(c)
    assert snapshot(c.music) == before and c.jobs.state(job) == "cancelled"


async def test_the_undo_of_an_album_not_begun_leaves_it_out_of_the_job(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    c = curator(aiohttp_client, tmp_path)
    job, _ = await start_slow(c, ("tide", "ebb", "reef"))
    status, answer = await c.asked(f"/api/jobs/{job}/undo", {"folder": "reef"})
    assert status == 202, answer
    await c.idle()
    assert c.jobs.state(job) == "finished"
    assert (c.music / "reef").is_dir() and not (c.music / "Band" / "2001 - Reef").exists()
    assert (c.music / "Band" / "2001 - Ebb").is_dir()
    assert not [j for j in c.jobs.all() if j["kind"] == "undo"]


async def test_the_undo_of_the_album_it_is_on_goes_once_it_is_written(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    c = curator(aiohttp_client, tmp_path)
    job, _ = await start_slow(c, ("tide", "ebb", "reef"))
    assert c.client.app[SCHEDULER_KEY].current[job] == ["tide"]
    status, answer = await c.asked(f"/api/jobs/{job}/undo", {"folder": "tide"})
    assert status == 202 and answer["job"]["undoing"]["folders"] == ["tide"], answer
    assert answer["job"]["undoing"]["says"] == "An album of it is to be undone once it is written."
    await undone(c)
    await c.idle()
    assert (c.music / "tide").is_dir() and not (c.music / "Band" / "2001 - Tide").exists()
    assert (c.music / "Band" / "2001 - Reef").is_dir() and c.jobs.state(job) == "finished"


async def test_an_undo_kept_for_a_job_is_begun_after_a_restart(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    c = curator(aiohttp_client, tmp_path)
    album(c.music / "tide", "Tide")
    await c.up()
    await c.add()
    before = snapshot(c.music)
    job = await c.write(1, "tide", rename=True)
    assert snapshot(c.music) != before
    service = c.client.app[APPLY_KEY]
    service.jobs.set_state(job, "cancelled")
    service.jobs.keep_undo(job, {"all": True})
    await c.client.close()
    again = await Curator(aiohttp_client, tmp_path).up(first=False)
    await undone(again)
    assert snapshot(again.music) == before
    assert again.client.app[APPLY_KEY].jobs.undo_asked(job) == {}


async def test_two_albums_of_one_run_undone_one_after_the_other_are_both_undone(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Each from its own Changes, the second pressed before the first has ended: it was taken
    for the first pressed twice."""
    c = curator(aiohttp_client, tmp_path)
    for name in ("tide", "ebb"):
        album(c.music / name, name.title())
    await c.up()
    await c.add()
    before = snapshot(c.music)
    await c.ask("1/edit", {"folders": ["tide", "ebb"], "album": {}, "rename": True})
    await c.idle()
    job = c.last()
    answers = [await c.asked(f"/api/jobs/{job}/undo", {"folder": f}) for f in ("tide", "ebb")]
    again = await c.asked(f"/api/jobs/{job}/undo", {"folder": "ebb"})
    assert [status for status, _ in (*answers, again)] == [202] * 3
    jobs = [answer["job"]["id"] for _, answer in (*answers, again)]
    assert jobs[0] != jobs[1] == jobs[2]
    await undone(c, 2)
    assert snapshot(c.music) == before


async def test_an_album_that_an_undo_gives_its_old_name_back_is_not_edited_meanwhile(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The Undo gave it its old folder back before the edit came to it: that found no album by
    the name it knew, and the album was being edited until the next start."""
    c = curator(aiohttp_client, tmp_path)
    for name in ("tide", "ebb"):
        album(c.music / name, name.title())
    await c.up()
    await c.add()
    job = await c.write(1, "tide", rename=True)
    to = str((c.jobs.result(job, "tide") or {})["to"])
    tags = await c.write(1, "ebb", album={"comments": "First"})

    def renamed(queue: str = "1:you", on: dict[tuple[str, str], int] | None = None) -> set[str]:
        return c.jobs.renamed_by_undo(1, queue, on or {})

    assert to != "tide" and renamed() == set()
    undo = c.jobs.add("1:you", "undo", ["tide"], {"library": 1, "of": job, "albums": 1})
    # One of its tags alone leaves it its name: an edit comes after it, as it was asked.
    c.jobs.add("1:you", "undo", ["ebb"], {"library": 1, "of": tags, "albums": 1})
    assert renamed() == {"tide", to}
    # One on another queue may come first, until the Undo is on the album.
    assert renamed("2:you") == set()
    assert renamed("2:you", {("1", to): undo}) == {"tide", to}
    typed = {"album": {"comments": "Typed"}, "write": True}
    status, said = await c.asked("1/edit", {"folders": [to], **typed})
    assert status == 409 and "an Undo of this album is under way" in said["message"]
    assert (await c.asked("1/edit", {"folders": ["ebb"], **typed}))[0] == 202
    c.client.app[SCHEDULER_KEY].poke()
    await c.idle()
    assert renamed() == set() and "tide" in c.index(1)
    assert (await c.asked("1/edit", {"folders": ["tide"], **typed}))[0] == 202
    await c.idle()
    assert c.states(1)["tide"] == "applied"


async def test_an_album_that_no_job_has_any_more_is_free_a_moment_after_a_job_ends(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(letting_go, "AFTER", 0.3)
    c = curator(aiohttp_client, tmp_path)
    for name in ("tide", "ebb"):
        album(c.music / name, name.title())
    await c.up()
    await c.add()
    await c.write(1, "tide", "ebb", album={"comments": "Typed"})
    before = c.states(1)
    matches = c.client.app[APPLY_KEY].proposals
    # Both taken, and the job of one only.
    matches.take_up(1, ["tide", "ebb"])
    waits = c.jobs.add("1:held", "edit", ["ebb"], {"library": 1, "album": {}, "tracks": {}})
    c.jobs.set_state(waits, "paused")
    assert c.states(1) == {"tide": "editing", "ebb": "editing"}
    await asyncio.sleep(1)  # the time it is taken at is kept in whole seconds
    await c.ask("1/scan", {})
    for _ in range(200):
        if c.states(1)["tide"] != "editing":
            break
        await asyncio.sleep(0.02)
    assert c.states(1) == {"tide": before["tide"], "ebb": "editing"}
