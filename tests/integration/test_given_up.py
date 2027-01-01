# SPDX-License-Identifier: GPL-3.0-or-later
"""An album whose worker the system stops each time, as one short of memory does: after the third
it is put back as it was, its job says why and goes on with the next, and nothing hidden is left in
the library. Half a copy stayed there for good, and the album's row counted it."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import pytest
import undos_for_tests
from copies_for_tests import picture
from loose_for_tests import begun, brief, single, wrote
from test_one_undo import ALBUMS, changes, files, folders
from test_undo import UNDONE, ClientMaker, album, snapshot
from test_undo_along import Curator

from gexis_curator import applying
from gexis_curator import jobs as jobs_module
from gexis_curator.apply import APPLY_KEY
from gexis_curator.jobs import SCHEDULER_KEY, STOPPED

WHY = (
    "The system stopped the curator three times while it was on this album, as it does where "
    "memory runs out."
)
BACK = f"{WHY} What was written of it was put back."
HALF = (
    f"{WHY} What was put back of it stays so, and the rest is as it was. Undo is still offered, "
    "and does the rest."
)


@pytest.fixture
def dies(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Says which album the workers die at, and after how many of its files."""
    path = tmp_path / "dies"
    monkeypatch.setenv(undos_for_tests.DIES, str(path))
    return path


@pytest.fixture
def curator(aiohttp_client: ClientMaker, tmp_path: Path, dies: Path) -> Curator:
    return Curator(aiohttp_client, tmp_path)


def asked(dies: Path) -> list[str]:
    path = dies.with_name("asked")
    return path.read_text().splitlines() if path.exists() else []


def hidden(root: Path) -> list[str]:
    return sorted(p.name for p in root.rglob(".*"))


# ── An album is put back ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("after", [0, 1, 2])
@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_an_album_given_up_on_is_as_it_was_and_the_next_goes(
    curator: Curator, dies: Path, mode: str, after: int
) -> None:
    for name in ("tide", "ebb"):
        album(curator.music / "old" / name, name.title(), tracks=4)
        (curator.music / "old" / name / "booklet.pdf").write_bytes(b"%PDF made up")
    await curator.up(apply="dying_apply")
    await curator.add(mode, "old", "new")
    before, states = snapshot(curator.music), curator.states(1)
    dies.write_text(f"tide {after}")
    await curator.ask("1/move", {})
    await curator.idle()
    job = curator.last()
    came = curator.came(job)
    assert asked(dies).count("tide") == 3
    assert came["ebb"]["state"] == "applied"
    assert came["tide"]["state"] == "not applied" and came["tide"]["reason"] == BACK
    now = snapshot(curator.music)
    assert {k: v for k, v in now.items() if "tide" in k.lower()} == {
        k: v for k, v in before.items() if "tide" in k
    }
    assert hidden(curator.music) == [] and not list((curator.music / "new").rglob("*Tide*"))
    assert curator.index(2) == ["Band/2001 - Ebb"] and "tide" in curator.index(1)
    assert curator.states(1).get("tide") == states.get("tide")
    service = curator.client.app[APPLY_KEY]
    assert not service.undo.can(job, "tide") and curator.jobs.kept_with(job, 0) == {}
    # Nothing stands in its way the next time.
    dies.unlink()
    await curator.ask("1/move", {"folders": ["tide"]})
    await curator.idle()
    assert curator.index(2) == ["Band/2001 - Ebb", "Band/2001 - Tide"]


@pytest.mark.parametrize("after", [0, 1])
async def test_a_part_copied_into_an_albums_folder_leaves_what_was_there(
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    dies: Path,
    after: int,
) -> None:
    """Of a mixed folder, one song of an album is there already: the folder isn't the job's, so
    nothing but what it noted told what the stop left in it."""
    monkeypatch.setitem(jobs_module.KINDS, "apply", "undos_for_tests:dying_apply")
    away = await begun(aiohttp_client, tmp_path, "copy")
    await away.went(albums=[["release-Whole", ["0.mp3"]]])
    there, row = files(away), brief(await away.row())
    dies.write_text(f"Many {after}")
    scheduler = away.client.app[SCHEDULER_KEY]
    libraries, real = away.client.app[APPLY_KEY].libraries, scheduler.give_up

    async def read_meanwhile(job: Any, subject: str) -> Any:
        """A check of the library came in between, and has what there was of it."""
        libraries.left(away.home, ALBUMS["A"], applying._audio(away.new / ALBUMS["A"]))
        held = (libraries.album(away.home, ALBUMS["A"]) or {})["files"]
        assert len(held) == 1 + after
        return await real(job, subject)

    monkeypatch.setattr(scheduler, "give_up", read_meanwhile)
    spec: dict[str, Any] = {"albums": [["release-Whole", ["1.mp3", "2.mp3"]]]}
    job, result = await wrote(away.client, (await away.row())["proposal"], **spec)
    assert (result["state"], result["reason"]) == ("not applied", BACK)
    assert files(away) == there and hidden(away.new) == []
    assert brief(await away.row()) == row
    assert [f["name"] for f in (libraries.album(away.home, ALBUMS["A"]) or {})["files"]] == [
        Path(name).name for name in there
    ]
    assert [c["here"] for c in await changes(away, ALBUMS["A"])] == [1]
    dies.unlink()
    assert (await wrote(away.client, (await away.row())["proposal"], **spec))[1]["state"] == (
        "applied"
    )
    assert len(files(away)) == 3 and job


async def test_a_mixed_folder_whose_albums_have_folders_of_their_own(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dies: Path
) -> None:
    monkeypatch.setitem(jobs_module.KINDS, "apply", "undos_for_tests:dying_apply")
    away = await begun(aiohttp_client, tmp_path, "move")
    before, row = away.on_disk(), brief(await away.row())
    dies.write_text("Many 4")
    what = {"albums": [["release-Whole", ["0.mp3", "1.mp3", "2.mp3"]]]}
    of = (await away.row())["proposal"]
    _, result = await wrote(away.client, of, **what, singles=single("albums", 3, 4))
    assert (result["state"], result["reason"]) == ("not applied", BACK)
    assert away.on_disk() == before and files(away) == {} and folders(away) == []
    assert brief(await away.row()) == row and not await away.shelf()


async def test_covers_written_where_the_files_are(curator: Curator, dies: Path) -> None:
    """Too large for the space the old tags took, so each file is written whole beside itself."""
    album(curator.music / "tide", "Tide")
    await curator.up(apply="dying_apply")
    await curator.add()
    before = snapshot(curator.music)
    dies.write_text("tide 1")
    answer = await curator.client.post(
        "/api/uploads", data=picture(900, "red"), headers={"Content-Type": "image/jpeg"}
    )
    upload = (await answer.json())["upload"]
    await curator.ask("1/album/art/write", {"folder": "tide", "upload": upload})
    await curator.idle()
    job = curator.last()
    assert asked(dies) == ["tide"] * 3
    assert curator.came(job)["tide"] == {"state": "not applied", "reason": BACK}
    assert snapshot(curator.music) == before and hidden(curator.music) == []
    assert await curator.changes(1, "tide") == []


async def test_a_rename_given_up_on(curator: Curator, dies: Path) -> None:
    for name in ("tide", "ebb"):
        album(curator.music / name, name.title())
    await curator.up(apply="dying_apply")
    await curator.add()
    before, states = snapshot(curator.music), curator.states(1)
    dies.write_text("tide 1")
    job = await curator.write(1, "tide", "ebb", rename=True)
    came = curator.came(job)
    assert (came["tide"]["reason"], came["ebb"]["state"]) == (BACK, "applied")
    now = snapshot(curator.music)
    assert {k: v for k, v in now.items() if k.startswith("tide/")} == {
        k: v for k, v in before.items() if k.startswith("tide/")
    }
    assert curator.index(1) == ["Band/2001 - Ebb", "tide"]
    assert curator.states(1).get("tide") == states.get("tide")


async def test_nobody_gets_the_album_until_it_is_back(
    curator: Curator, dies: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    album(curator.music / "old" / "tide", "Tide")
    await curator.up(apply="dying_apply")
    await curator.add("copy", "old", "new")
    dies.write_text("tide 1")
    scheduler = curator.client.app[SCHEDULER_KEY]
    real, held = scheduler.ask, []

    async def ask(*given: Any) -> Any:
        if str(given[0]).endswith(":back"):
            held.append(dict(scheduler.on))
        return await real(*given)

    monkeypatch.setattr(scheduler, "ask", ask)
    job = await curator.write(1, "tide", album={"genre": "Folk"})
    assert curator.came(job)["tide"]["reason"] == BACK
    assert held == [{("1", "tide"): job, ("2", "tide"): job}] and scheduler.on == {}


async def test_a_folder_that_goes_away_before_it_is_back_is_waited_for(
    curator: Curator, dies: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs_module, "LOOK_AGAIN", 0.2)
    album(curator.music / "old" / "tide", "Tide")
    await curator.up(apply="dying_apply")
    await curator.add("copy", "old", "new")
    before = snapshot(curator.music)
    dies.write_text("tide 1")
    scheduler, new = curator.client.app[SCHEDULER_KEY], curator.music / "new"
    real = scheduler.give_up
    tries: list[str] = []

    async def goes(job: Any, subject: str) -> Any:
        if not tries:
            new.rename(curator.base / "away")
        tries.append(subject)
        return await real(job, subject)

    monkeypatch.setattr(scheduler, "give_up", goes)
    await curator.ask("1/edit", {"folders": ["tide"], "album": {"genre": "Folk"}, "write": True})
    async with asyncio.timeout(30):
        while not scheduler.away:
            await asyncio.sleep(0.02)
    job = next(iter(scheduler.away))
    assert "isn’t there" in scheduler.away[job] and curator.jobs.state(job) == "running"
    (curator.base / "away").rename(new)
    await curator.idle()
    assert curator.came(job)["tide"]["reason"] == BACK and asked(dies) == ["tide"] * 3
    assert tries == ["tide"] * 2
    assert snapshot(curator.music) == before and hidden(curator.music) == []


async def test_one_written_to_since_stays_and_says_so(curator: Curator, dies: Path) -> None:
    """Nothing is taken from under what another job wrote."""
    album(curator.music / "tide", "Tide")
    await curator.up(apply="dying_apply")
    await curator.add()
    dies.write_text("tide 1")
    scheduler, service = curator.client.app[SCHEDULER_KEY], curator.client.app[APPLY_KEY]
    real = scheduler.give_up

    async def written_to(job: Any, subject: str) -> Any:
        # As if another job's write had come in between.
        [record] = service.undo.bare(job["id"], subject)[-1:]
        other = curator.jobs.add("1", "apply", [subject], {"library": 1})
        curator.jobs.set_state(other, "finished")
        at = record["path_after"] or record["path_before"]
        like = {"action": "tags", "path_before": at, "detail": {}}
        service.undo._added({"job": other, "library": 1, "folder": subject, **like}, "written")
        return await real(job, subject)

    scheduler.give_up = written_to
    job = await curator.write(1, "tide", rename=True)
    result = curator.came(min(j for j in (job, job - 1) if curator.came(j)))["tide"]
    assert result["state"] == "not applied" and "Another job wrote to it since" in result["reason"]


# ── A stop of the service meanwhile ──────────────────────────────────────────────


@pytest.mark.parametrize("cancel", [False, True])
async def test_a_stop_while_it_is_put_back_is_made_good_at_the_next_start(
    curator: Curator, dies: Path, monkeypatch: pytest.MonkeyPatch, cancel: bool
) -> None:
    for name in ("tide", "ebb"):
        album(curator.music / "old" / name, name.title(), tracks=3)
    await curator.up(apply="dying_apply")
    await curator.add("copy", "old", "new")
    before = snapshot(curator.music)
    dies.write_text("tide 1")
    scheduler, begins = curator.client.app[SCHEDULER_KEY], asyncio.Event()

    async def never(*_given: Any) -> Any:
        begins.set()
        await asyncio.sleep(600)

    monkeypatch.setattr(scheduler, "ask", never)
    given = {"folders": ["tide", "ebb"], "album": {"genre": "Folk"}, "write": True}
    await curator.ask("1/edit", given)
    async with asyncio.timeout(60):
        await begins.wait()
    job = curator.last()
    assert hidden(curator.music) and curator.jobs.kept_with(job, 0)["given_up"]
    if cancel:
        curator.jobs.set_state(job, "cancelled")
    curator = await curator.again(apply="dying_apply")
    await curator.idle()
    async with asyncio.timeout(20):
        while hidden(curator.music) or "applying" in curator.states(1).values():
            await asyncio.sleep(0.05)
    # Not written once more: that is done with.
    assert asked(dies) == ["tide"] * 3 + ([] if cancel else ["ebb"])
    now = snapshot(curator.music)
    assert {k: v for k, v in now.items() if "ebb" not in k} == {
        k: v for k, v in before.items() if "ebb" not in k
    }
    if not cancel:
        came = curator.came(job)
        assert (came["tide"]["reason"], came["ebb"]["state"]) == (BACK, "applied")
    assert curator.states(1).get("tide") in (None, "edited")


# ── An Undo given up on ──────────────────────────────────────────────────────────


async def test_an_undo_given_up_on_half_way_says_so_and_does_the_rest_later(
    curator: Curator, dies: Path
) -> None:
    for name in ("tide", "ebb"):
        album(curator.music / "old" / name, name.title(), tracks=5)
    await curator.up(undo="dying_undo")
    await curator.add("copy", "old", "new")
    before = snapshot(curator.music)
    job = await curator.write(1, "tide", "ebb", album={"genre": "Folk"})
    dies.write_text("tide 1")
    came = await curator.undo(job)
    assert came["ebb"] == UNDONE and asked(dies).count("tide") == 3
    assert came["tide"] == {"state": "partly undone", "left": [HALF]}
    # Each time it got one file further; the last stays, and the library says so.
    left = sorted(p.name for p in (curator.music / "new" / "tide").iterdir())
    assert len(left) == 2 and hidden(curator.music) == []
    found = curator.client.app[APPLY_KEY].libraries.album(2, "tide") or {}
    assert [f["name"] for f in found["files"]] == left
    [change] = await curator.changes(2, "tide")
    assert change["job"] == job and change["copy"]["files"] == len(left)
    dies.unlink()
    assert await curator.undo(job) == {"tide": UNDONE}
    assert snapshot(curator.music) == before and curator.index(2) == []


async def test_an_undo_given_up_on_before_anything_is_back(curator: Curator, dies: Path) -> None:
    album(curator.music / "tide", "Tide")
    await curator.up(undo="dying_undo")
    await curator.add()
    before = snapshot(curator.music)
    answer = await curator.client.post(
        "/api/uploads", data=picture(900, "red"), headers={"Content-Type": "image/jpeg"}
    )
    upload = (await answer.json())["upload"]
    await curator.ask("1/album/art/write", {"folder": "tide", "upload": upload})
    await curator.idle()
    job, there = curator.last(), snapshot(curator.music)
    dies.write_text("tide 0")
    came = await curator.undo(job)
    assert came["tide"] == {"state": "not undone", "left": [HALF]}
    assert hidden(curator.music) == [] and set(snapshot(curator.music)) == set(there)
    assert len(await curator.changes(1, "tide")) == 1
    dies.unlink()
    assert await curator.undo(job) == {"tide": UNDONE}
    assert snapshot(curator.music) == before


async def test_a_later_write_whose_undo_is_given_up_on_is_told_in_words(
    curator: Curator, dies: Path
) -> None:
    album(curator.music / "old" / "tide", "Tide")
    await curator.up(undo="dying_undo")
    await curator.add("copy", "old", "new")
    before = snapshot(curator.music)
    job = await curator.write(1, "tide", album={"genre": "Folk"})
    await curator.write(2, "tide", rename=True)
    dies.write_text("tide 0")
    said = await curator.question(job)
    began = (await curator.press(job, said["seen"]))["job"]["id"]
    await curator.idle()
    [result] = curator.came(began).values()
    [why] = result["left"]
    assert result["state"] == "not undone" and why.startswith("“Rename” of ")
    assert WHY in why and STOPPED not in why
    dies.unlink()
    await curator.all_undone(job)
    assert snapshot(curator.music) == before


# ── Jobs of an earlier version ───────────────────────────────────────────────────


@pytest.mark.parametrize("mode", ["copy", "inplace"])
async def test_an_undo_of_what_an_earlier_version_gave_up_on_takes_the_hidden_files(
    curator: Curator, dies: Path, mode: str
) -> None:
    """It said no more than that the worker stopped, and left the album as the worker had."""
    album(curator.music / "old" / "tide", "Tide", tracks=5)
    await curator.up(apply="dying_apply")
    await curator.add(mode, "old", *(["new"] if mode == "copy" else []))
    (curator.music / "old" / "tide" / ".mine.curator-new.flac").write_bytes(b"not of this")
    before = snapshot(curator.music)
    scheduler = curator.client.app[SCHEDULER_KEY]

    async def as_before(_job: Any, _subject: str) -> Any:
        return "failed", STOPPED

    scheduler.give_up = as_before
    scheduler.slots.calls["undo.making"] = lambda _given: None
    dies.write_text("tide 2")
    if mode == "copy":
        job = await curator.write(1, "tide", album={"genre": "Folk"})
    else:
        answer = await curator.client.post(
            "/api/uploads", data=picture(900, "red"), headers={"Content-Type": "image/jpeg"}
        )
        upload = (await answer.json())["upload"]
        await curator.ask("1/album/art/write", {"folder": "tide", "upload": upload})
        await curator.idle()
        job = curator.last()
    assert len(hidden(curator.music)) > 1 and curator.came(job)["tide"] == STOPPED
    if mode == "copy":
        # Another job's, just begun, of music that is nowhere else.
        other = curator.music / "new" / "tide" / ".7.curator-new.flac"
        other.write_bytes(b"not a copy of anything here")
    curator = await curator.again(undo="much_later_undo")
    [came] = (await curator.undo(job)).values()
    assert came["state"] == "undone", came
    now = snapshot(curator.music)
    if mode == "copy":
        assert now.pop("new/tide/.7.curator-new.flac")
    assert now == before


def test_what_is_taken_away_hidden_is_the_albums_own_and_never_the_only_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from gexis_curator import applying, undoing, writing

    old, new = tmp_path / "old" / "tide", tmp_path / "new" / "tide"
    album(old, "Tide", tracks=6)
    new.mkdir(parents=True)
    whole = old / "1.flac"

    def copy(n: int, **more: Any) -> dict[str, Any]:
        paths = {"path_before": None, "path_after": str(new / f"{n}.flac")}
        detail = {"of": str(old / f"{n}.flac"), **more}
        return {"id": n, "action": "copy", "state": "written", "detail": detail, **paths}

    def left(n: int, data: bytes) -> Path:
        path = writing.beside(new / f"{n}.flac")
        path.write_bytes(data)
        return path

    (new / "1.flac").write_bytes(whole.read_bytes())
    half = whole.read_bytes()[:2000]
    begun_, second, another, gone = left(3, half), left(4, half), left(5, b"x" * 50), left(6, half)
    (old / "6.flac").unlink()
    # By name: those being copied whose originals are there.
    making = [[str(new / f"{n}.flac"), str(old / f"{n}.flac")] for n in (3, 6)]
    applying._hidden_gone([copy(1)], making)
    assert not begun_.exists() and second.exists() and another.exists() and gone.exists()
    # Without a word of them: only what is a copy of a file there, and long left.
    copied = {"root": str(tmp_path / "old"), "folders": ["tide"]}
    applying._unfinished_gone([copy(1)], copied)
    assert second.exists()
    monkeypatch.setattr(applying, "LEFT", -1.0)
    applying._unfinished_gone([copy(1)], copied)
    assert another.exists() and not second.exists() and not gone.exists()
    assert (new / "1.flac").exists() and undoing.begun_of(new / "1.flac", whole)


# ── An artist's files ────────────────────────────────────────────────────────────


async def test_an_artists_files_given_up_on_leave_nothing_hidden(
    curator: Curator, dies: Path
) -> None:
    from gexis_curator.artists import ARTISTS_KEY, left_half_way

    album(curator.music / "Band" / "Tide", "Tide")
    await curator.up()
    await curator.add()
    service, band = curator.client.app[ARTISTS_KEY], curator.music / "Band"
    service.artists.keep(1, "m-band", "writing", {"name": "Band", "written_in": "Band"})
    number = str((service.artists.one(1, "m-band") or {})["id"])
    job = {"id": 9, "kind": "artist-files", "params": {"library": 1, "action": "write"}}
    (band / ".own-folder.jpg.curator-new").write_bytes(b"the user's own")
    (band / ".artist.curator-new.jpg").write_bytes(b"half")
    left_half_way(service, job, number)
    assert (band / "folder.jpg").read_bytes() == b"the user's own" and hidden(band) == []
    # What took its place is there: the user's own goes only where it is kept for Put back.
    (band / ".own-folder.jpg.curator-new").write_bytes(b"another of the user's")
    left_half_way(service, job, number)
    assert hidden(band) == [".own-folder.jpg.curator-new"]
    assert os.path.exists(band / "folder.jpg")


def test_every_kind_says_what_it_was_on() -> None:
    from gexis_curator.jobs import given_up

    said = {k: given_up({"kind": k}).split("on this ")[1].split(",")[0] for k in jobs_module.KINDS}
    assert (said["apply"], said["match"], said["artists"], said["models"], said["report"]) == (
        "album",
        "folder",
        "artist",
        "file",
        "report",
    )
