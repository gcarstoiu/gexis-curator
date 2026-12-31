# SPDX-License-Identifier: GPL-3.0-or-later
"""What a check must not forget: a library whose disk isn't connected, a folder that can't be
listed, and albums that an action moves while the check goes on. With the real workers, on
made-up music."""

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import pytest
import sounds_for_tests as made
from test_health import track
from test_unread import Client, ClientMaker, album, idle, posted, said, service

from gexis_curator import jobs as jobs_module
from gexis_curator import watch
from gexis_curator.jobs import plain
from gexis_curator.library import SERVICE_KEY, Libraries
from gexis_curator.listing import Passed, walk, walking
from gexis_curator.proposals import MATCH_KEY

ADDED = "2026-01-01T00:00:00+00:00"


def known(client: Client) -> dict[str, tuple[int, str | None]]:
    """How many files of each folder were played whole, and when it came in."""
    libraries = client.app[SERVICE_KEY].libraries
    rows = libraries.conn.execute(
        "SELECT f.folder, COUNT(f.played), MIN(d.added) FROM files f JOIN folders d"
        " ON d.library_id = f.library_id AND d.folder = f.folder WHERE f.library_id = 1"
        " GROUP BY f.folder"
    )
    return {folder: (played, added) for folder, played, added in rows}


def learnt(client: Client) -> None:
    conn = client.app[SERVICE_KEY].libraries.conn
    conn.execute("UPDATE files SET played = '2026-12-01T00:00:00+00:00'")
    conn.execute("UPDATE folders SET added = ?", (ADDED,))


async def shown(client: Client, number: int = 1) -> dict[str, Any]:
    every = (await said(client, "/api/libraries"))["libraries"]
    return next(one for one in every if one["id"] == number)


async def check(client: Client, number: int = 1) -> dict[str, Any]:
    status, out = await posted(client, f"/api/libraries/{number}/scan", {})
    assert status == 202, out
    job = client.app[SERVICE_KEY].jobs.get(out["job"]["id"])
    assert job is not None
    return {**job, "came": client.app[SERVICE_KEY].jobs.results(job["id"])}


@pytest.fixture
def old(tmp_path: Path) -> Path:
    root = tmp_path / "share" / "old"
    for n in range(2):
        album(root / "Band" / f"Named {n}", f"Named {n}", f"rel-{n}")
        album(root / "Other" / f"New {n}", f"New {n}", None)
    return root


def disconnect(root: Path) -> Path:
    """Its disk isn't there: what is left is the folder it is mounted on."""
    away = root.rename(root.with_name("disconnected"))
    root.mkdir()
    return away


async def test_a_library_whose_disk_isnt_connected_is_kept(
    aiohttp_client: ClientMaker, tmp_path: Path, old: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await service(aiohttp_client, tmp_path, "inplace")
    learnt(client)
    folders = {"folders": ["Other/New 0", "Other/New 1"]}
    await posted(client, "/api/libraries/1/match", folders)
    proposals = client.app[MATCH_KEY].proposals
    before, waiting = known(client), proposals.states(1)
    assert len(before) == 4 and len(waiting) == 2
    away = disconnect(old)
    job = await check(client)
    assert [(u["subject"], u["state"]) for u in job["came"]] == [("/", "failed")]
    assert job["came"][0]["error"] == (
        "The library’s folder is empty. Is its disk or share connected? Everything known of its "
        "4 albums is kept."
    )
    assert (known(client), (await shown(client))["empty"]) == (before, True)
    # Identify then forgets nothing either: it waits for the folder.
    monkeypatch.setattr(jobs_module, "LOOK_AGAIN", 0.1)
    assert (await client.post("/api/libraries/1/match", json={})).status == 202
    await asyncio.sleep(0.5)
    assert proposals.states(1) == waiting
    # Connected again, it goes on by itself, and the next check finds it all as it was.
    old.rmdir()
    away.rename(old)
    await idle(client)
    assert (await check(client))["units"]["total"] == 0
    assert (known(client), (await shown(client))["empty"]) == (before, False)
    refused, out = await posted(client, "/api/libraries/1/emptied", {})
    assert (refused, out["error"]) == (409, "changed")


async def test_a_library_that_really_is_empty_is_forgotten_when_the_user_says_so(
    aiohttp_client: ClientMaker, tmp_path: Path, old: Path
) -> None:
    client = await service(aiohttp_client, tmp_path, "inplace")
    await posted(client, "/api/libraries/1/match", {"folders": ["Other/New 0"]})
    away = disconnect(old)
    await check(client)
    status, _ = await posted(client, "/api/libraries/1/emptied", {})
    assert (status, known(client), (await shown(client))["empty"]) == (202, {}, False)
    assert client.app[MATCH_KEY].proposals.states(1) == {}
    assert len(list(away.rglob("*.mp3"))) == 8
    # From now on it is a library without albums, which a check leaves as it is.
    assert (await check(client))["units"] == {"total": 0, "done": 0, "failed": 0}


async def test_said_to_be_empty_but_connected_again_meanwhile(
    aiohttp_client: ClientMaker, tmp_path: Path, old: Path
) -> None:
    client = await service(aiohttp_client, tmp_path, "inplace")
    learnt(client)
    before = known(client)
    away = disconnect(old)
    await check(client)
    old.rmdir()
    away.rename(old)
    status, _ = await posted(client, "/api/libraries/1/emptied", {})
    assert (status, known(client)) == (202, before)


@pytest.mark.parametrize("mode", ["move", "copy"])
async def test_nothing_goes_into_a_library_whose_disk_isnt_connected(
    aiohttp_client: ClientMaker, tmp_path: Path, old: Path, mode: str
) -> None:
    client = await service(aiohttp_client, tmp_path, mode)
    new = tmp_path / "share" / "new"
    held = (await said(client, "/api/libraries/1/move"))["ready"]
    assert held == ["Band/Named 0", "Band/Named 1"]
    # One album is in the library; then its disk goes.
    status, _ = await posted(client, "/api/libraries/1/move", {"folders": held[:1]})
    assert status == 202
    landed = sorted(p.relative_to(new) for p in new.rglob("*.mp3"))
    assert len(landed) == 2
    away = disconnect(new)
    status, out = await posted(client, "/api/libraries/1/move", {"folders": held[1:]})
    assert (status, out["error"]) == (409, "away")
    assert out["message"] == "the library’s folder is empty. Is its disk or share connected?"
    # Nor by Use, nor by a job that was waiting already.
    await posted(client, "/api/libraries/1/match", {"folders": ["Other/New 0"]})
    found = client.app[MATCH_KEY].proposals.find(1, "Other/New 0")
    assert found is not None
    body = {"proposals": [found["id"]]}
    assert (await posted(client, "/api/libraries/1/use", body))[0] == 409
    assert (await posted(client, f"/api/proposals/{found['id']}/use", {}))[0] == 409
    assert list(new.iterdir()) == []
    assert len(list(old.rglob("*.mp3"))) == (8 if mode == "copy" else 6)
    new.rmdir()
    away.rename(new)
    status, _ = await posted(client, "/api/libraries/1/move", {"folders": held[1:]})
    assert status == 202 and len(list(new.rglob("*.mp3"))) == 4


async def test_a_folder_that_cant_be_listed_keeps_its_albums(
    aiohttp_client: ClientMaker, tmp_path: Path, old: Path
) -> None:
    client = await service(aiohttp_client, tmp_path, "inplace")
    learnt(client)
    before = known(client)
    album(old / "Other" / "Late", "Late", "rel-late")
    os.chmod(old / "Band", 0)
    os.chmod(old / "Other" / "New 0", 0o444)  # its names are given, and nothing of its files
    try:
        job = await check(client)
    finally:
        os.chmod(old / "Band", 0o755)
        os.chmod(old / "Other" / "New 0", 0o755)
    # It is named, with why, and tried once more; the rest is checked as ever.
    came = {u["subject"]: u["error"] and plain(u["error"]) for u in job["came"]}
    said_so = "The folder can’t be read (Permission denied). What is known of its music is kept."
    assert came == {"Band": said_so, "Other/New 0": said_so, "Other/Late": None}
    after = known(client)
    assert {k: v for k, v in after.items() if k != "Other/Late"} == before
    assert (await check(client))["units"]["total"] == 0 and known(client) == after


def test_what_a_walk_couldnt_list(tmp_path: Path, old: Path) -> None:
    os.chmod(old / "Band", 0)
    passed = Passed()
    try:
        found = dict(walking(old, passed=passed))
    finally:
        os.chmod(old / "Band", 0o755)
    assert sorted(found) == ["Other/New 0", "Other/New 1"]
    assert passed == Passed(shut={"Band": "Permission denied"})
    assert passed.keeps("Band") and passed.keeps("Band/Named 0")
    assert not passed.keeps("Bandits") and not passed.keeps("Other/New 0")


async def test_an_album_renamed_while_a_check_goes_on_stays(
    aiohttp_client: ClientMaker, tmp_path: Path, old: Path
) -> None:
    client = await service(aiohttp_client, tmp_path, "inplace")
    learnt(client)
    libraries: Libraries = client.app[SERVICE_KEY].libraries
    listed = walk(old)
    # Renamed since the check's walk went by: on the disk, and in the index.
    files = [
        {**r, "wrong": None, "played": ADDED, "read_v": 9}
        for r in libraries.rows(1, ["Band/Named 0"])
    ]
    (old / "Band" / "Named 0").rename(old / "Band" / "2001 - Named 0")
    libraries.moved(1, "Band/Named 0", "Band/2001 - Named 0", files, None)
    before = known(client)
    assert before["Band/2001 - Named 0"] == (2, ADDED)
    await libraries.planned(1, listed)
    assert known(client) == before
    # Under way still, only the disk knows of the new name: its job tells the index.
    (old / "Band" / "Named 1").rename(old / "Band" / "2001 - Named 1")
    libraries.on = {("1", "Band/Named 1"): 7}
    await libraries.planned(1, walk(old))
    assert known(client)["Band/Named 1"] == (2, ADDED)
    libraries.on = {}
    await libraries.planned(1, walk(old))
    assert "Band/Named 1" not in known(client)


async def test_what_is_known_of_an_album_goes_with_it_though_a_check_read_it_first(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A check that comes by between a rename and the index hearing of it reads the files under
    their new names, as new ones."""
    for n in (1, 2):  # not as long as one another
        track(tmp_path / "share" / "old" / "Band" / "Tide" / f"Song {n}.mp3", n, made.mp3(10 * n))
    client = await service(aiohttp_client, tmp_path, "inplace")
    libraries: Libraries = client.app[SERVICE_KEY].libraries
    await posted(client, "/api/libraries/1/health", {"folders": ["Band/Tide"]})
    left = {"kind": "damaged", "why": "Damaged inside.", "left": True}
    libraries.conn.execute(
        "UPDATE files SET wrong = ? WHERE name = 'Song 2.mp3'", (json.dumps(left),)
    )
    marks = "SELECT played, wrong FROM files WHERE folder LIKE 'Band/%' ORDER BY name"
    before = libraries.conn.execute(marks).fetchall()
    assert all(played for played, _ in before)
    real = libraries.moved
    names: list[str] = []

    def moved(library: int, gone: str, folder: str, files: Any, *more: Any, **by: Any) -> None:
        names.extend(f["name"] for f in files)
        libraries.keep(library, folder, [{**f, "wrong": None} for f in files])
        real(library, gone, folder, files, *more, **by)

    monkeypatch.setattr(libraries, "moved", moved)
    body: dict[str, Any] = {"folders": ["Band/Tide"], "album": {}, "rename": True}
    await posted(client, "/api/libraries/1/edit", body)
    assert libraries.folders(1) == ["Band/2001 - Tide"] and "Song 1.mp3" not in names
    assert libraries.conn.execute(marks).fetchall() == before


async def test_a_folder_that_only_changed_its_capitals_is_no_second_album(
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    old: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A disk that ignores capitals answers to the old name too."""
    client = await service(aiohttp_client, tmp_path, "inplace")
    (old / "Band").rename(old / "BAND")
    real = os.path.lexists
    monkeypatch.setattr(os.path, "lexists", lambda p: real(str(p).replace("Band", "BAND")))
    await check(client)
    assert sorted(known(client)) == [
        "BAND/Named 0",
        "BAND/Named 1",
        "Other/New 0",
        "Other/New 1",
    ]


async def test_what_waits_in_a_watched_folder_outlasts_its_disk(
    aiohttp_client: ClientMaker, tmp_path: Path, old: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is empty whenever its albums went into the library, so nothing is asked; but what was
    found for them, and edited by hand, is kept until its music is read again."""
    client = await service(aiohttp_client, tmp_path, "inplace")
    incoming = tmp_path / "share" / "incoming"
    album(incoming / "One", "One", None)
    album(incoming / "Two", "Two", None)
    for path in incoming.rglob("*.mp3"):
        os.utime(path, (1_000_000_000, 1_000_000_000))
    monkeypatch.setattr(watch, "SETTLE", 0.0)
    looks = client.app[watch.WATCH_KEY]
    body = {"folder": str(incoming), "every": 60}
    assert (await posted(client, "/api/libraries/1/watch", body))[0] == 200

    async def look() -> None:
        looks.due.clear()
        await watch._round(client.app)
        await idle(client)

    await look()
    await look()
    proposals = client.app[MATCH_KEY].proposals
    before = {f: proposals.find(2, f) for f in ("One", "Two")}
    assert all(before.values())
    away = disconnect(incoming)
    await look()
    assert (await said(client, "/api/libraries/2/albums"))["albums"] == []
    assert (await shown(client, 2))["empty"] is False
    await posted(client, "/api/libraries/2/match", {})
    incoming.rmdir()
    away.rename(incoming)
    # Back, one of them has settled and is read before the other.
    monkeypatch.setattr(watch, "SETTLE", 60.0)
    await look()
    mark, since = looks.seen[(2, "One")]
    looks.seen[(2, "One")] = (mark, since - 61)
    await look()
    assert client.app[SERVICE_KEY].libraries.folders(2) == ["One"]
    assert {f: proposals.find(2, f) for f in before} == before
    monkeypatch.setattr(watch, "SETTLE", 0.0)
    await look()
    assert {f: proposals.find(2, f) for f in before} == before
    rows = {
        r["folder"]: r["changed"] for r in (await said(client, "/api/libraries/2/matches"))["rows"]
    }
    assert rows == {"One": 0, "Two": 0}
    # One that really changed since is identified again, as any new one there.
    with (incoming / "One" / "01.mp3").open("ab") as f:
        f.write(b"\0" * 10)
    await look()
    await look()
    assert proposals.find(2, "Two") == before["Two"]
    one, then = proposals.find(2, "One"), before["One"]
    assert one is not None and then is not None
    assert one["detail"]["seen"] != then["detail"]["seen"] and not one["detail"].get("changed")


async def test_new_music_waits_while_the_library_isnt_there(
    aiohttp_client: ClientMaker, tmp_path: Path, old: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await service(aiohttp_client, tmp_path, "inplace")
    incoming = tmp_path / "share" / "incoming"
    album(incoming / "One", "One", None)
    monkeypatch.setattr(watch, "SETTLE", 0.0)
    monkeypatch.setattr(watch, "TICK", 600.0)
    away = disconnect(old)
    body = {"folder": str(incoming), "every": 60}
    await posted(client, "/api/libraries/1/watch", body)
    looks = client.app[watch.WATCH_KEY]
    looks.due.clear()
    await watch._round(client.app)
    assert not [j for j in client.app[SERVICE_KEY].jobs.all() if j["library"] == "2"]
    assert (await said(client, "/api/libraries/1/watch"))["fault"] == (
        "New albums wait: the library’s folder is empty. Is its disk or share connected?"
    )
    old.rmdir()
    away.rename(old)
    looks.due.clear()
    await watch._round(client.app)
    assert [j["kind"] for j in client.app[SERVICE_KEY].jobs.all() if j["library"] == "2"]
    assert (await said(client, "/api/libraries/1/watch"))["fault"] is None
    await idle(client)


async def test_a_library_folder_that_is_gone_says_so(
    aiohttp_client: ClientMaker, tmp_path: Path, old: Path
) -> None:
    """Not only empty: the folder isn't there. The library says gone beside empty, its albums
    are kept, and the check failed."""
    client = await service(aiohttp_client, tmp_path, "inplace")
    learnt(client)
    before = known(client)
    away = old.rename(old.with_name("disconnected"))
    job = await check(client)
    assert [(u["subject"], u["state"]) for u in job["came"]] == [("/", "failed")]
    assert job["units"] == {"total": 1, "done": 0, "failed": 1}
    shown_now = await shown(client)
    assert (shown_now["gone"], shown_now["empty"], known(client)) == (True, True, before)
    # Connected again: found, and no longer gone.
    away.rename(old)
    await check(client)
    shown_now = await shown(client)
    assert (shown_now["gone"], shown_now["empty"]) == (False, False)
    # A folder that is there but empty is empty, not gone.
    disconnect(old)
    await check(client)
    shown_now = await shown(client)
    assert (shown_now["gone"], shown_now["empty"]) == (False, True)
