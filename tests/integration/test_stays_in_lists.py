# SPDX-License-Identifier: GPL-3.0-or-later
"""What stays in Identify's lists: a copy left as it is isn't to do, a copy that
left the library is followed or offered again, music that came after a copy, an album edited
by hand in copy mode. Real files, mock matching."""

import asyncio
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestClient
from audio_for_tests import make
from mediafile import MediaFile
from test_moving import (
    OTHER,
    RIGHT,
    WRONG,
    add,
    album,
    albums_in,
    moved,
    posted,
    said,
    service,
    share,
    shown,
    snapshot,
    source,
)

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
KINDS = {"match": "kinds_for_tests:fake_match", "pick": "kinds_for_tests:fake_pick"}
PASSWORD = "a fairly long test passphrase"


async def never_breached(_password: str) -> bool:
    return False


async def idle(client: Client) -> None:
    for _ in range(1200):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def start_plain(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    (tmp_path / "config").mkdir()
    config = Config(
        8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "music",),
        acoustid_app_key="APPKEY",
    )  # fmt: skip
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=KINDS)
    )
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    return client


async def rows_of(client: Client, library: int = 1) -> dict[str, dict[str, Any]]:
    listed = await (await client.get(f"/api/libraries/{library}/matches")).json()
    return {r["folder"]: r for r in listed["rows"]}


async def post(client: Client, path: str, body: dict[str, Any]) -> int:
    response = await client.post(path, json=body)
    await idle(client)
    return response.status


# ── 1. A copy, left as it is ────────────────────────────────────────────────


async def test_a_copy_left_as_it_is_is_not_to_do(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Same new folder: left. The copy that stays is kept as it is, as a copy kept beside one
    in Library is: Waiting for you and the source's counts leave it out."""
    music = tmp_path / "music"
    tags: dict[str, Any] = {
        **{"title": "Star", "album": "Lanterns", "artist": "Duo", "albumartist": "Duo"},
        **{"year": 2012, "track": 1, "mb_albumid": "lanterns"},
    }
    make(music / "Lanterns" / "01.flac", **tags)
    make(music / "Lanterns MP3" / "01.mp3", **tags)
    make(music / "Other" / "01.mp3", title="tmp", album="Other")
    client = await start_plain(aiohttp_client, tmp_path)
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    await post(client, "/api/libraries/1/scan", {})
    await post(client, "/api/libraries/1/match", {})
    rows = await rows_of(client)
    assert rows["Lanterns MP3"]["state"] == "left"
    expected = sum(1 for r in rows.values() if r["place"] == "identify" and r["state"] != "left")
    counted = await (await client.get("/api/libraries/1/proposals?counts=1")).json()
    assert counted["identify"] == expected
    # What an ordinary row offers is open to it: a copy beside the other.
    pid = rows["Lanterns MP3"]["proposal"]
    again = await post(client, f"/api/proposals/{pid}/pair", {"how": "apart"})
    assert again == 200
    assert (await rows_of(client))["Lanterns MP3"]["state"] in ("sure", "picked")


# ── 2. "In Library" follows the copy ────────────────────────────────────────


async def test_in_library_follows_the_copy(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    """The folder a copy was made into is kept once. Renamed since, in the app or on the disk,
    the album that names the same release is the copy; gone, the album can be copied again
    and says so."""
    share(tmp_path)
    new = tmp_path / "share" / "new"
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    await moved(client)
    rows = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    assert [rows[f]["copied"] for f in (RIGHT, WRONG)] == ["Band/2001 - Right", "Band/2001 - Wrong"]
    assert not any(r["copy_gone"] for r in rows.values())

    # Renamed on the disk, and the library checked: the copy is the album there now.
    (new / "Band/2001 - Right").rename(new / "Band/Right, renamed")
    # Another copy is gone for good.
    shutil.rmtree(new / "Band/2001 - Wrong")
    await posted(client, "/api/libraries/2/scan", {})
    rows = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    assert (rows[RIGHT]["copied"], rows[RIGHT]["goes"]) == ("Band/Right, renamed", None)
    assert (rows[WRONG]["copied"], rows[WRONG]["goes"], rows[WRONG]["copy_gone"]) == (
        None, "copy", True,
    )  # fmt: skip
    assert rows[WRONG]["place"] == "library"
    held = await source(client)
    assert (held["ready"], held["copied"]) == (1, 2)
    # Asked for again, it is copied again.
    status, out = await posted(client, "/api/libraries/1/move", {})
    assert status == 202, out
    assert "Band/2001 - Wrong" in albums_in(new)
    rows = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    assert (rows[WRONG]["copied"], rows[WRONG]["copy_gone"]) == ("Band/2001 - Wrong", False)


# ── 3. Music added to a source folder after it was copied ───────────────────


async def test_music_that_came_after_a_copy_is_still_only_in_the_source(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old = share(tmp_path) / "old"
    new = tmp_path / "share" / "new"
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    await moved(client)
    before = sorted(p.name for p in new.rglob("*.mp3"))
    album(old / RIGHT / "x", "Right", "rel-1")  # a folder inside is no news
    shutil.rmtree(old / RIGHT / "x")
    shutil.copyfile(old / RIGHT / "01 Song 1.mp3", old / RIGHT / "03 Song 3.mp3")
    await posted(client, "/api/libraries/1/scan", {})
    left = await said(client, "/api/libraries/1/left")
    assert [(f["folder"], f["file"], f["why"]) for f in left["files"]] == [
        (RIGHT, "03 Song 3.mp3", "after")
    ]
    rows = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    assert rows[RIGHT]["after"] == ["03 Song 3.mp3"]
    assert (await source(client))["behind"] == 1
    # Identified again, it is looked at for what it is now; the copy isn't written into twice.
    status, _ = await posted(client, "/api/libraries/1/match", {"folders": [RIGHT]})
    assert status == 202
    again = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    assert (again[RIGHT]["state"], again[RIGHT]["place"]) == ("sure", "identify")
    status, out = await posted(client, f"/api/proposals/{again[RIGHT]['proposal']}/use", {})
    assert status == 202, out
    assert sorted(p.name for p in new.rglob("*.mp3")) == before
    stuck = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    assert stuck[RIGHT]["stuck"] is not None


# ── 4. An album edited by hand in copy mode ─────────────────────────────────


async def test_an_album_edited_by_hand_in_copy_mode_is_in_identify_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The source stays as it is and the library's copy carries the edit, which waits in the
    library's Identify until it is added: the source's row says its copy is there, and doesn't
    count as something to do."""
    old = share(tmp_path) / "old"
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    held = await source(client)
    assert held["identify"] == 1
    edit = {"folders": [OTHER], "album": {"album": "Tape", "albumartist": "Us"}, "write": True}
    assert (await posted(client, "/api/libraries/1/edit", edit))[0] == 202
    assert snapshot(old) == before
    there = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    row = there[OTHER]
    assert (row["place"], row["hand"], row["copied"], row["goes"]) == ("library", True, OTHER, None)
    assert (await source(client))["identify"] == 0
    counted = await said(client, "/api/libraries/1/proposals?counts=1")
    assert counted["identify"] == 0
    # The copy is what waits in Identify, and names what its files say.
    own = {r["folder"]: r for r in (await said(client, "/api/libraries/2/matches"))["rows"]}
    assert (own[OTHER]["place"], own[OTHER]["hand"], own[OTHER]["title"]) == (
        "identify",
        True,
        "Tape",
    )
    counted = await said(client, "/api/libraries/2/proposals?counts=1")
    assert counted["identify"] == 1


async def test_a_file_the_disk_refuses_says_so(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    """An album whose folder the curator may not enter: the disk's refusal, with the album's
    folder named, and no raw exception text."""
    old = share(tmp_path) / "old"
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    (old / RIGHT).chmod(0)
    try:
        await moved(client)
        rows = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    finally:
        (old / RIGHT).chmod(0o755)
    stuck = rows[RIGHT]["stuck"]
    assert stuck["why"].startswith("2001 - Right: the disk doesn’t let the curator in")
    assert "Errno" not in stuck["why"] and str(tmp_path) not in stuck["why"]
    assert stuck["code"] == "disk"


def test_what_the_disk_refused_is_said_in_words() -> None:
    from gexis_curator.jobs import disk_said

    denied = "PermissionError: [Errno 13] Permission denied: '/music/Band/Tide'"
    assert disk_said(denied) == ("Tide: the disk doesn’t let the curator in", "disk")
    assert disk_said("[Errno 28] No space left on device: '/music/new'") == (
        "new: there is no room left on the disk",
        "room",
    )
    assert disk_said("[Errno 5] Input/output error") == (
        "The disk gave an error (Input/output error)",
        "disk",
    )
    assert disk_said("ValueError: no such album") is None


async def test_the_source_has_a_name_of_its_own(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The screens show the folder a library's music comes from under the library's name where
    it is that library; where both are listed they tell them apart by the service's names."""
    share(tmp_path)
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    listed = (await said(client, "/api/libraries"))["libraries"]
    names = {x["id"]: x["name"] for x in listed}
    assert names == {1: "Music (old folder)", 2: "Music"}


async def test_an_edited_copy_is_added_and_edited_again_in_the_library(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Copy mode: the edit lives in the library's copy. Add to Library on the source's row adds
    that copy in one press, and the row then says it is in Library; a second Edit edits the copy,
    not a copy of the copy; the counts follow what Identify lists."""
    share(tmp_path)
    new = tmp_path / "share" / "new"
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    edit = {"folders": [OTHER], "album": {"genre": "Jazz"}, "write": True}
    assert (await posted(client, "/api/libraries/1/edit", edit))[0] == 202
    again = {"folders": [OTHER], "album": {"genre": "Rock"}, "write": True}
    assert (await posted(client, "/api/libraries/1/edit", again))[0] == 202
    rows = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    assert (rows[OTHER]["stuck"], rows[OTHER]["copy_waits"]) == (None, True)
    assert MediaFile(str(new / OTHER / "01 Song 1.mp3")).genre == "Rock"
    held = await source(client)
    assert (held["copied"], held["identify"], held["ready"]) == (0, 0, 3)
    # One press adds the copy, in the library, and the source's row says it is there.
    pid = rows[OTHER]["proposal"]
    assert (await posted(client, f"/api/proposals/{pid}/add", {}))[0] == 200
    assert await shown(client) == {OTHER: "library"}
    rows = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    assert (rows[OTHER]["place"], rows[OTHER]["copy_waits"], rows[OTHER]["goes"]) == (
        "library", False, None,
    )  # fmt: skip
    assert (await source(client))["copied"] == 1


async def test_an_edit_of_an_album_that_is_gone_says_so(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    from gexis_curator.editing import edit_album

    out = edit_album("Band/Gone", {"album": {"genre": "Jazz"}}, None)  # type: ignore[arg-type]
    assert out == {"state": "refused", "reason": "The album isn’t there any more."}


async def test_music_added_to_a_copied_folder_and_identified_again_is_said_to_have_come_after(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Looked at again with the new music in it, the folder fits no release well enough, but
    it is still the folder that was copied: its row says how many files came after the copy,
    not that a release is to be picked, and Left lists them."""
    old = share(tmp_path) / "old"
    (tmp_path / "config").mkdir(exist_ok=True)
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "share",))
    client = await aiohttp_client(
        create_app(
            config,
            cost=Scrypt(n=2**10),
            breach_check=never_breached,
            kinds={**jobs.KINDS, "match": "kinds_new_after_copy:new_match"},
        )
    )
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    await add(client, tmp_path, "copy")
    await moved(client)
    shutil.copyfile(old / RIGHT / "01 Song 1.mp3", old / RIGHT / "05 New.mp3")
    await posted(client, "/api/libraries/1/scan", {})
    status, _ = await posted(client, "/api/libraries/1/match", {"folders": [RIGHT]})
    assert status == 202
    row = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}[RIGHT]
    # Not sure of a release, and still linked to its copy: what came after it is told.
    assert (row["state"], row["place"], row["copied"]) == (
        "review",
        "identify",
        "Band/2001 - Right",
    )
    assert (row["after"], row["copy_gone"]) == (["05 New.mp3"], False)
    left = await said(client, "/api/libraries/1/left")
    assert [(f["folder"], f["file"], f["why"]) for f in left["files"]] == [
        (RIGHT, "05 New.mp3", "after")
    ]


async def test_the_copy_sheet_counts_the_copies_of_one_release_that_stay(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Two copies of one release bound for one folder: the better one is copied, the other is
    left as it is, and the plan the copy sheet is drawn from says how many stay so."""
    old = share(tmp_path) / "old"
    album(old / "Lanterns", "Lanterns", "lanterns")
    album(old / "Lanterns MP3", "Lanterns", "lanterns")
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    await posted(client, "/api/libraries/1/match", {})
    rows = {r["folder"]: r for r in (await said(client, "/api/libraries/1/matches"))["rows"]}
    assert [rows[f]["state"] for f in ("Lanterns", "Lanterns MP3")].count("left") == 1
    plan = await said(client, "/api/libraries/1/move")
    assert plan["pairs"] == 1
