# SPDX-License-Identifier: GPL-3.0-or-later
"""A library's watched folder for new music (decision 0056): set and refused, albums taken
once settled, matched, moved into the library when applied and put back, with the real
workers on generated files; matching stood in for by kinds_for_tests.watch_match."""

import asyncio
import errno
import hashlib
import os
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile
from sounds_for_tests import SILENCE

from gexis_curator import watch, writing
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.listing import walk
from gexis_curator.proposals import MATCH_KEY, SURE_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
KINDS = {"match": "kinds_for_tests:watch_match"}


async def never_breached(_password: str) -> bool:
    return False


def arrive(folder: Path) -> None:
    """An album landing in the watched folder: two files with names of their own."""
    folder.mkdir(parents=True)
    for name, source in (("track one.mp3", "silence.mp3"), ("track two.flac", "silence.flac")):
        shutil.copyfile(AUDIO / source, folder / name)
        media = MediaFile(str(folder / name))
        media.title = name.split(".")[0]
        media.save()
    (folder / "front.jpg").write_bytes(b"\xff\xd8 not really a picture")


def sums(folder: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}


@pytest.fixture
async def client(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Client:
    # Nothing is taken until a test says it has settled; the poller looks often.
    monkeypatch.setattr(watch, "SETTLE", 3600.0)
    monkeypatch.setattr(watch, "TICK", 0.05)
    share = tmp_path / "share"
    (share / "music" / "Old" / "2001 - Kept").mkdir(parents=True)
    shutil.copyfile(AUDIO / "silence.mp3", share / "music" / "Old" / "2001 - Kept" / "01.mp3")
    (share / "incoming").mkdir()
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(share,))
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=KINDS)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {
        "folder": str(share / "music"),
        "mode": "inplace",
        "copy_to": None,
        "players": ["lyrion"],
    }
    assert (await client.post("/api/libraries", json=body)).status == 201
    return client


async def until(check: Callable[[], Any], seconds: float = 30) -> None:
    for _ in range(int(seconds / 0.05)):
        if check():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def idle(client: Client) -> None:
    await until(lambda: not client.app[JOBS_KEY].runnable())


async def set_watch(client: Client, folder: Any, every: int = 5) -> tuple[int, Any]:
    response = await client.post("/api/libraries/1/watch", json={"folder": folder, "every": every})
    return response.status, await response.json()


async def test_a_watched_folder_is_set_changed_and_turned_off(
    client: Client, tmp_path: Path
) -> None:
    share = tmp_path / "share"
    off = await (await client.get("/api/libraries/1/watch")).json()
    nothing: dict[str, Any] = {"fault": None, "unopened": []}
    assert off == {"folder": None, "every": 5, "library": None, **nothing}
    status, on = await set_watch(client, str(share / "incoming"))
    assert status == 200
    assert on == {"folder": str(share / "incoming"), "every": 5, "library": 2, **nothing}
    assert await (await client.get("/api/libraries/1/watch")).json() == on
    listed = (await (await client.get("/api/libraries")).json())["libraries"]
    by_id = {lib["id"]: lib for lib in listed}
    watched = {"folder": str(share / "incoming"), "every": 5, "library": 2, "unopened": []}
    assert by_id[1]["watch"] == watched
    assert (by_id[2]["watched_for"], by_id[2]["mode"], by_id[2]["copy_to"]) == (
        1,
        "move",
        str(share / "music"),
    )
    # Its names, players and ID3 version are the library's.
    assert by_id[2]["set_by"] == 1
    status, changed = await set_watch(client, str(share / "incoming"), 15)
    assert (status, changed["every"], changed["library"]) == (200, 15, 2)
    # The watched folder's own library takes no watch, and keeps its mode.
    refused = await client.post("/api/libraries/2/watch", json={"folder": None, "every": 5})
    assert refused.status == 422
    mode = await client.post("/api/libraries/2/mode", json={"mode": "inplace", "copy_to": None})
    assert mode.status == 409
    status, gone = await set_watch(client, None)
    assert (status, gone["folder"], gone["library"]) == (200, None, None)
    assert [
        lib["id"] for lib in (await (await client.get("/api/libraries")).json())["libraries"]
    ] == [1]


@pytest.mark.parametrize(
    ("where", "every", "error"),
    [
        ("share/incoming", 3, "every"),
        ("share/music/Old", 5, "inside"),
        ("share", 5, "holds"),
        ("share/music", 5, "taken"),
        ("elsewhere", 5, "folder"),
        ("share/nowhere", 5, "folder"),
    ],
)
async def test_folders_that_cant_be_watched(
    client: Client, tmp_path: Path, where: str, every: int, error: str
) -> None:
    status, body = await set_watch(client, str(tmp_path / where), every)
    assert (status, body["error"]) == (422, error)


async def test_new_music_goes_where_the_library_s_albums_do(client: Client, tmp_path: Path) -> None:
    """A watched folder is the library's, never of the folder its music comes from (0092)."""
    share = tmp_path / "share"
    (share / "copies").mkdir()
    body = {"mode": "copy", "copy_to": str(share / "copies")}
    assert (await client.post("/api/libraries/1/mode", json=body)).status == 200
    watch = {"folder": str(share / "incoming"), "every": 5}
    refused = await client.post("/api/libraries/1/watch", json=watch)
    assert (refused.status, (await refused.json())["error"]) == (422, "watched")
    assert (await client.post("/api/libraries/2/watch", json=watch)).status == 200
    shown = (await (await client.get("/api/libraries")).json())["libraries"]
    assert (shown[2]["watched_for"], shown[2]["copy_to"]) == (2, str(share / "copies"))


async def test_an_album_is_taken_once_settled_matched_moved_and_put_back(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    share = tmp_path / "share"
    await set_watch(client, str(share / "incoming"))
    arrive(share / "incoming" / "New Album")
    before = sums(share / "incoming" / "New Album")
    # Still arriving: looked at, but not taken.
    await asyncio.sleep(0.3)
    assert not [j for j in client.app[JOBS_KEY].all() if j["library"] == "2"]
    monkeypatch.setattr(watch, "SETTLE", 0.0)
    client.app[watch.WATCH_KEY].due.clear()
    client.app[watch.WATCH_KEY].wake.set()
    proposals = client.app[MATCH_KEY].proposals
    await until(lambda: (proposals.find(2, "New Album") or {}).get("state") == "sure")
    kinds = [j["kind"] for j in client.app[JOBS_KEY].all() if j["library"] == "2"]
    assert sorted(kinds) == ["match", "scan"]
    # Jobs shows the match in the check's group (rc.11 findings).
    jobs = {j["kind"]: j for j in client.app[JOBS_KEY].all() if j["library"] == "2"}
    assert jobs["match"]["params"]["group"] == jobs["scan"]["id"]
    found = proposals.find(2, "New Album")
    assert found is not None
    # Nothing written yet: it waits in Identify for Use, in the watched folder (0079).
    assert sums(share / "incoming" / "New Album") == before

    assert (await client.post(f"/api/proposals/{found['id']}/use", json={})).status == 202
    await idle(client)
    new = share / "music" / "Band" / "2020 - New Album"
    assert sorted(os.listdir(new)) == ["01 Song 1.mp3", "02 Song 2.flac", "front.jpg"]
    assert MediaFile(str(new / "02 Song 2.flac")).title == "Song 2"
    # The emptied folder in the watched folder is gone; the watched folder stays.
    assert not (share / "incoming" / "New Album").exists()
    assert (share / "incoming").is_dir()
    # The album is the library's now: its index and its proposal.
    libraries = client.app[MATCH_KEY].libraries
    assert "Band/2020 - New Album" in libraries.folders(1)
    assert libraries.folders(2) == []
    moved = proposals.find(1, "Band/2020 - New Album")
    assert moved is not None and moved["state"] == "applied" and moved["id"] == found["id"]
    assert proposals.find(2, "New Album") is None
    # Matching the library's new music doesn't take it again.
    assert "Band/2020 - New Album" not in client.app[MATCH_KEY].reasons(libraries.get(1) or {})
    # It can't be stopped while the album can be put back.
    status, body = await set_watch(client, None)
    assert (status, body["error"]) == (409, "written")

    job = moved["detail"]["applied_by"]
    # The library it moved into is checked by itself, in the apply's group; the watched
    # folder is left to its own watch, which waits for albums still arriving (0065).
    queue = client.app[JOBS_KEY]

    def checks(after: int) -> list[dict[str, Any]]:
        return [j for j in queue.all() if j["kind"] == "scan" and j["params"].get("group") == after]

    await until(lambda: [j["state"] for j in checks(job)] == ["finished"] and not queue.runnable())
    assert checks(job)[0]["library"] == "1"
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    assert sums(share / "incoming" / "New Album") == before
    assert not (share / "music" / "Band").exists()
    back = proposals.find(2, "New Album")
    assert back is not None and back["state"] == "sure" and back["id"] == found["id"]
    assert libraries.folders(2) == ["New Album"]
    assert "Band/2020 - New Album" not in libraries.folders(1)


async def test_a_copy_keeping_old_file_times_is_taken_only_once_still(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    share = tmp_path / "share"
    monkeypatch.setattr(watch, "SETTLE", 60.0)
    await set_watch(client, str(share / "incoming"))
    service = client.app[watch.WATCH_KEY]
    arrive(share / "incoming" / "Old Rip")
    for path in (share / "incoming" / "Old Rip").iterdir():
        os.utime(path, (1_000_000_000, 1_000_000_000))  # 2001, as cp -a keeps them
    library = service.libraries.get(2)
    assert library is not None
    found = walk(share / "incoming")
    assert watch.look(service, library, found) == (None, True)
    # The same listing a minute later: taken.
    mark, since = service.seen[(2, "Old Rip")]
    service.seen[(2, "Old Rip")] = (mark, since - 61)
    job, changing = watch.look(service, library, walk(share / "incoming"))
    assert job is not None and not changing
    assert (client.app[JOBS_KEY].get(job) or {})["kind"] == "scan"


async def test_a_file_dated_ahead_of_the_clock_doesnt_hold_its_album_up(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It waited until that date, and nothing said so."""
    share = tmp_path / "share"
    monkeypatch.setattr(watch, "SETTLE", 60.0)
    await set_watch(client, str(share / "incoming"))
    service = client.app[watch.WATCH_KEY]
    arrive(share / "incoming" / "New")
    ahead = share / "incoming" / "New" / "track one.mp3"
    os.utime(ahead, (4_000_000_000, 4_000_000_000))
    os.utime(share / "incoming" / "New" / "track two.flac", (1_000_000_000, 1_000_000_000))
    library = service.libraries.get(2)
    assert library is not None
    # Only its listing says when it has settled: the same for as long.
    assert watch.look(service, library, walk(share / "incoming")) == (None, True)
    mark, since = service.seen[(2, "New")]
    service.seen[(2, "New")] = (mark, since - 61)
    job, changing = watch.look(service, library, walk(share / "incoming"))
    assert job is not None and not changing


async def test_a_file_no_one_may_open_isnt_read_at_every_look(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At five minutes a look, it made 288 checks a day in Jobs."""
    monkeypatch.setattr(watch, "SETTLE", 0.0)
    monkeypatch.setattr(watch, "TICK", 600.0)
    share = tmp_path / "share"
    arrive(share / "incoming" / "New")
    shut = share / "incoming" / "New" / "track one.mp3"
    os.chmod(shut, 0)
    await set_watch(client, str(share / "incoming"))
    service = client.app[watch.WATCH_KEY]

    async def look() -> int:
        """After a look, how many checks there were of the watched folder."""
        await idle(client)
        service.due.clear()
        await watch._round(client.app)
        await idle(client)
        return sum(
            1 for j in client.app[JOBS_KEY].all() if (j["library"], j["kind"]) == ("2", "scan")
        )

    first = await look()
    assert first == 1 and [await look() for _ in range(3)] == [1, 1, 1]
    shown = await (await client.get("/api/libraries/1/watch")).json()
    assert shown["unopened"] == ["New/track one.mp3"]
    # A day later it is tried again; and once something about it changes, its rights too.
    monkeypatch.setattr(watch, "TRY_AGAIN", 0.0)
    assert await look() == 2
    monkeypatch.setattr(watch, "TRY_AGAIN", 86400.0)
    assert await look() == 2
    os.chmod(shut, 0o644)
    assert await look() == 3
    assert (await (await client.get("/api/libraries/1/watch")).json())["unopened"] == []
    assert await look() == 3


@pytest.fixture
def moody(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(KINDS, "scan", "kinds_for_tests:moody_scan")


@pytest.mark.parametrize("how", ["failed", "cancelled"])
async def test_an_album_whose_reading_failed_or_was_cancelled_is_read_at_the_next_look(
    moody: None, client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    """It counted as read, and waited a day without a word."""
    monkeypatch.setattr(watch, "SETTLE", 0.0)
    monkeypatch.setattr(watch, "TICK", 600.0)
    share = tmp_path / "share"
    arrive(share / "incoming" / "A first")
    arrive(share / "incoming" / "New")
    mood = share / ("away" if how == "failed" else "held")
    mood.touch()
    await set_watch(client, str(share / "incoming"))
    service, jobs = client.app[watch.WATCH_KEY], client.app[JOBS_KEY]

    def checks() -> list[dict[str, Any]]:
        return [j for j in jobs.all() if (j["library"], j["kind"]) == ("2", "scan")]

    service.due.clear()
    await watch._round(client.app)
    if how == "cancelled":
        await until(lambda: checks()[0]["state"] == "running")
        assert (await client.post(f"/api/jobs/{checks()[0]['id']}/cancel", json={})).status == 200
        mood.unlink()
    await idle(client)
    mood.unlink(missing_ok=True)
    # Cancelled, the check is done with the album it was on.
    first = ["A first"] if how == "cancelled" else []
    await until(lambda: service.libraries.folders(2) == first)
    for _ in range(3):
        service.due.clear()
        await watch._round(client.app)
        await idle(client)
    assert service.libraries.folders(2) == ["A first", "New"]
    assert len(checks()) == 2


async def test_sure_matches_are_moved_in_at_once_when_set(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    share = tmp_path / "share"
    # Set on the library's profile, which its watched folder follows (decision 0070).
    client.app[MATCH_KEY].settings.of_library(1).put(SURE_KEY, "apply")  # type: ignore[union-attr]
    monkeypatch.setattr(watch, "SETTLE", 0.0)
    arrive(share / "incoming" / "Live")
    await set_watch(client, str(share / "incoming"))
    new = share / "music" / "Band" / "2020 - Live"
    await until(lambda: (new / "02 Song 2.flac").is_file())
    await idle(client)
    assert not (share / "incoming" / "Live").exists()
    # Named for all it does: Use's tags, and the move into the library it is watched for.
    names = [j["name"] for j in client.app[JOBS_KEY].all() if j["kind"] == "apply"]
    assert names == [{"act": "Tag and move", "what": "1 album into the library"}]


async def test_an_album_already_in_the_library_stays_where_it_is(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    share = tmp_path / "share"
    (share / "music" / "Band" / "2020 - Twice").mkdir(parents=True)
    there = share / "music" / "Band" / "2020 - Twice" / "notes.mp3"
    shutil.copyfile(SILENCE / "silence.mp3", there)
    monkeypatch.setattr(watch, "SETTLE", 0.0)
    arrive(share / "incoming" / "Twice")
    before = sums(share / "incoming" / "Twice")
    await set_watch(client, str(share / "incoming"))
    proposals = client.app[MATCH_KEY].proposals
    await until(lambda: (proposals.find(2, "Twice") or {}).get("state") == "sure")
    found = proposals.find(2, "Twice")
    assert found is not None
    assert (await client.post(f"/api/proposals/{found['id']}/use", json={})).status == 202
    await idle(client)
    after = proposals.find(2, "Twice")
    assert after is not None and after["state"] == "sure"
    assert after["detail"]["apply_error"] == (
        "Band/2020 - Twice is already in the library, so the album stays where it is. "
        "Nothing was written."
    )
    assert sums(share / "incoming" / "Twice") == before
    assert os.listdir(share / "music" / "Band" / "2020 - Twice") == ["notes.mp3"]


def test_a_move_between_mounts_copies_checks_then_removes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "a" / "01.mp3"
    source.parent.mkdir()
    shutil.copyfile(AUDIO / "silence.mp3", source)
    data = source.read_bytes()

    def across(_src: Any, _dst: Any) -> None:
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(os, "rename", across)
    target = tmp_path / "b" / "c" / "01.mp3"
    made = writing.move(source, target)
    assert made == [tmp_path / "b", tmp_path / "b" / "c"]
    assert target.read_bytes() == data and not source.exists()
    assert not [p for p in target.parent.iterdir() if p.name.startswith(".")]
