# SPDX-License-Identifier: GPL-3.0-or-later
"""A library whose music comes from another folder (decision 0092): its albums moved or
copied into the library's own, where every action then works on them. Real files, mock
matching."""

import asyncio
import hashlib
import json
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"
PASSWORD = "a fairly long test passphrase"
# Three albums that name their release, one of them named otherwise than the library's
# names, one of two discs; and one that names none.
RIGHT, WRONG, DISCS = "Band/2001 - Right", "Band/odd name", "Band/Two Discs"
OTHER = "Unknown/Mixtape"
NAMED = ["Band/2001 - Discs", "Band/2001 - Right", "Band/2001 - Wrong"]


async def never_breached(_password: str) -> bool:
    return False


def album(folder: Path, title: str, release: str | None, disc: int | None = None) -> None:
    folder.mkdir(parents=True)
    for n in (1, 2):
        path = folder / f"{n:02d} Song {n}.mp3"
        shutil.copyfile(SILENCE, path)
        media = MediaFile(str(path))
        media.title, media.album, media.artist = f"Song {n}", title, "Band"
        media.albumartist, media.year, media.track, media.tracktotal = "Band", 2001, n, 2
        media.disc, media.disctotal = (disc, 2) if disc else (1, 1)
        media.mb_albumid = release
        media.save()
    (folder / "booklet.txt").write_text(f"{title} {disc or ''}")
    (folder / "scans").mkdir()
    (folder / "scans" / "front.png").write_bytes(b"not a picture")


def share(tmp_path: Path) -> Path:
    old = tmp_path / "share" / "old"
    album(old / RIGHT, "Right", "rel-1")
    album(old / WRONG, "Wrong", "rel-2")
    for disc in (1, 2):
        album(old / DISCS / f"CD{disc}", "Discs", "rel-3", disc)
    album(old / OTHER, "Mixtape", None)
    (tmp_path / "share" / "new").mkdir()
    return tmp_path / "share"


async def service(aiohttp_client: ClientMaker, tmp_path: Path, first: bool = True) -> Client:
    (tmp_path / "config").mkdir(exist_ok=True)
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "share",))
    client = await aiohttp_client(
        create_app(
            config,
            cost=Scrypt(n=2**10),
            breach_check=never_breached,
            kinds={**jobs.KINDS, "match": "kinds_for_tests:fake_match"},
        )
    )
    if first:
        await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    else:
        await client.post("/api/login", json={"password": PASSWORD})
    return client


async def idle(client: Client) -> None:
    for _ in range(1200):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def add(client: Client, tmp_path: Path, mode: str, **more: Any) -> dict[str, Any]:
    body = {
        "folder": str(tmp_path / "share" / "old"),
        "mode": mode,
        "copy_to": str(tmp_path / "share" / "new"),
        "players": ["lyrion"],
        "name": "Music",
        "load": "load",
        **more,
    }
    response = await client.post("/api/libraries", json=body)
    made: dict[str, Any] = await response.json()
    assert response.status == 201, made
    await idle(client)
    return made


async def said(client: Client, path: str) -> dict[str, Any]:
    response = await client.get(path)
    assert response.status == 200, await response.text()
    out: dict[str, Any] = await response.json()
    return out


async def posted(client: Client, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    response = await client.post(path, json=body)
    out = await response.json()
    await idle(client)
    return response.status, out


async def moved(client: Client, body: dict[str, Any] | None = None) -> int:
    """Move what is ready, and the job that wrote it."""
    status, out = await posted(client, "/api/libraries/1/move", body or {})
    assert status == 202, out
    return next(int(j["id"]) for j in client.app[JOBS_KEY].all() if j["kind"] == "apply")


async def source(client: Client, library: int = 2) -> dict[str, Any]:
    [found] = (await said(client, f"/api/libraries/{library}/sources"))["sources"]
    return dict(found)


async def shown(client: Client, library: int = 2) -> dict[str, str]:
    rows = (await said(client, f"/api/libraries/{library}/albums"))["albums"]
    return {r["folder"]: r["place"] for r in rows}


def snapshot(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def albums_in(folder: Path) -> list[str]:
    return sorted({p.parent.relative_to(folder).as_posix() for p in folder.rglob("*.mp3")})


@pytest.mark.parametrize("mode", ["move", "copy"])
async def test_every_identified_album_goes_whatever_it_is_named(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    old, new = share(tmp_path) / "old", tmp_path / "share" / "new"
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path)
    made = await add(client, tmp_path, mode)
    # The new folder is the library; the old one is where its music comes from.
    assert (made["library"]["id"], made["library"]["name"], made["source"]) == (2, "Music", 1)
    assert (made["library"]["folder"], made["library"]["mode"]) == (str(new), "inplace")
    assert made["library"]["profile"]["name"] == "Music"
    held = await source(client)
    assert (held["ready"], held["identify"], held["mode"], held["back"]) == (3, 1, mode, True)
    plan = await said(client, "/api/libraries/1/move")
    assert sorted(plan["ready"]) == sorted([RIGHT, WRONG, DISCS])
    assert (plan["stayed"], plan["waiting"], plan["renames"]) == ([], 0, mode == "move")
    # Each album's own, those of its disc folders together.
    sizes = {a: sum(p.stat().st_size for p in (old / a).rglob("*.mp3")) for a in plan["sizes"]}
    assert plan["sizes"] == sizes and set(sizes) == {RIGHT, WRONG, DISCS, OTHER}
    assert plan["free"] > 0 and snapshot(old) == before and albums_in(new) == []

    job = await moved(client)
    assert albums_in(new) == NAMED
    # All that is in an album's folder goes with it, both discs' booklets too.
    assert (new / NAMED[1] / "booklet.txt").read_text() == "Right "
    assert sorted(p.name for p in (new / NAMED[0]).glob("booklet*")) == [
        "booklet (2).txt",
        "booklet.txt",
    ]
    assert len(list(new.rglob("front.png"))) == 4
    if mode == "move":
        assert albums_in(old) == [OTHER] and not (old / "Band").exists()
    else:
        assert snapshot(old) == before
    assert await shown(client) == dict.fromkeys(NAMED, "library")
    held = await source(client)
    assert (held["ready"], held["stayed"], held["identify"], held["back"]) == (0, 0, 1, False)
    assert held["copied"] == (3 if mode == "copy" else 0)
    named = client.app[JOBS_KEY].get(job)
    assert named is not None
    act = "Move" if mode == "move" else "Copy"
    assert named["name"] == {"act": act, "what": "3 albums into the library"}
    status, out = await posted(client, "/api/libraries/1/move", {})
    assert (status, out["error"]) == (409, "nothing")

    # Every action works on them there, more than once: what a clean copy couldn't do.
    for genre in ("Folk", "Rock"):
        edit = {"folders": [NAMED[1]], "album": {"genre": genre}, "write": True}
        assert (await posted(client, "/api/libraries/2/edit", edit))[0] == 202
    assert MediaFile(str(new / NAMED[1] / "01 Song 1.mp3")).genre == "Rock"
    if mode == "copy":
        assert snapshot(old) == before

    # Its Changes go back to the old folder, and are undone from the last one.
    changes = (await said(client, f"/api/libraries/2/album/changes?folder={NAMED[1]}"))["changes"]
    assert [c["what"] for c in changes] == ["edit", "edit", mode]
    first = {"folder": changes[2]["folder"]}
    refused = await posted(client, f"/api/jobs/{changes[2]['job']}/undo", first)
    assert (refused[0], refused[1]["error"]) == (409, "later")
    # All but that one go back together, and it is left as it is.
    status, out = await posted(client, f"/api/jobs/{job}/undo", {})
    assert (status, out["later"]) == (202, 1)
    assert albums_in(new) == [NAMED[1]] and await shown(client) == {NAMED[1]: "library"}
    for change in changes:
        status, out = await posted(
            client, f"/api/jobs/{change['job']}/undo", {"folder": change["folder"]}
        )
        assert status == 202, out
    assert snapshot(old) == before and albums_in(new) == [] and await shown(client) == {}
    held = await source(client)
    assert (held["ready"], held["copied"], held["identify"], held["back"]) == (3, 0, 1, True)
    # And they can go again.
    await moved(client)
    assert albums_in(new) == NAMED


@pytest.mark.parametrize("mode", ["move", "copy"])
async def test_what_stays_in_the_old_folder_is_said_before_and_after(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    """George's question on rc.27: the sheet said that a music file the curator can't read
    stays, though every file has been read, and nothing said which had. Such a file also
    kept its whole album from going."""
    old, new = share(tmp_path) / "old", tmp_path / "share" / "new"
    (old / RIGHT / "03 Can't.mp3").write_bytes(b"no sound in it")
    (old / DISCS / "CD2" / "03 Lost.mp3").write_bytes(b"no sound in it")
    album(old / "Quiet", "Quiet", None)
    (old / "Quiet" / "01 Song 1.mp3").rename(old / "Quiet" / "01.mp3")
    (old / "Quiet" / "02 Song 2.mp3").rename(old / "Quiet" / "n2.mp3")
    first = MediaFile(str(old / "Quiet" / "01.mp3"))
    first.title = "tmp"
    first.save()
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, mode)
    # An album with a file that doesn't play goes once the user says so (decision 0127).
    aside = {"level": 4, "how": "tracks"}
    assert (await posted(client, "/api/libraries/1/damage/levels", aside))[0] == 200
    plan = await said(client, "/api/libraries/1/move")
    unread = [
        {"folder": RIGHT, "file": "03 Can't.mp3", "why": "unread", "of": None},
        {"folder": DISCS, "file": "CD2/03 Lost.mp3", "why": "unread", "of": None},
    ]
    in_order = sorted(unread, key=lambda left: str(left["folder"]))
    assert plan["behind"] == in_order
    assert (await said(client, "/api/libraries/1/left"))["files"] == []
    await moved(client)
    assert albums_in(new) == NAMED
    assert (old / RIGHT / "03 Can't.mp3").read_bytes() == b"no sound in it"
    assert (await source(client))["stayed"] == 0

    # One that fits no track of the release used stays too.
    assert (await posted(client, "/api/libraries/1/match", {"folders": ["Quiet"]}))[0] == 202
    rows = (await said(client, "/api/libraries/1/matches"))["rows"]
    quiet = next(r["proposal"] for r in rows if r["folder"] == "Quiet")
    assert (await posted(client, f"/api/proposals/{quiet}/use", {}))[0] == 202
    left = await said(client, "/api/libraries/1/left")
    if mode == "move":
        # What stays is a folder of its own there, which Identify shows after the next check.
        assert left["files"] == []
        return
    extra = {"folder": "Quiet", "file": "n2.mp3", "why": "extra", "of": "Quiet"}
    assert left["files"] == [*in_order, extra]
    assert (left["identify"], left["stayed"], left["ready"]) == (1, 0, 0)
    assert (await source(client))["behind"] == 3
    # Known of copies made before this was kept, by what is known of the files; and no
    # longer listed once a file is gone.
    conn = client.app[JOBS_KEY].conn
    conn.execute("UPDATE proposals SET detail = json_remove(detail, '$.behind')")
    client.app[MATCH_KEY].proposals.touched(1)
    assert (await said(client, "/api/libraries/1/left"))["files"] == left["files"]
    (old / RIGHT / "03 Can't.mp3").unlink()
    await posted(client, "/api/libraries/1/scan", {})
    files = (await said(client, "/api/libraries/1/left"))["files"]
    assert files == [f for f in left["files"] if f["folder"] != RIGHT]


@pytest.mark.parametrize("mode", ["move", "copy"])
async def test_a_release_used_takes_its_album_into_the_library(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    """A folder holding two albums (decision 0077) too: each goes into its own folder."""
    old, new = share(tmp_path) / "old", tmp_path / "share" / "new"
    (old / "Mixed").mkdir()
    for name in ("01.mp3", "02.mp3"):
        shutil.copyfile(SILENCE, old / "Mixed" / name)
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, mode, load="identify")
    assert (await source(client))["identify"] == 2
    found = client.app[MATCH_KEY].proposals.find(1, "Mixed")
    assert found is not None and found["state"] == "sure"
    use = {"proposals": [found["id"]]}
    assert (await posted(client, "/api/libraries/1/use", use))[0] == 202
    job = next(j for j in client.app[JOBS_KEY].all() if j["kind"] == "apply")
    act = "Tag and move" if mode == "move" else "Tag and copy"
    assert job["name"] == {"act": act, "what": "1 album into the library"}
    assert albums_in(new) == ["A", "B"] and sorted(await shown(client)) == ["A", "B"]
    held = await source(client)
    assert (held["ready"], held["identify"], held["copied"]) == (3, 1, int(mode == "copy"))
    assert (old / "Mixed").exists() == (mode == "copy")
    # Gone from Identify there; in the library, as the release it is.
    rows = (await said(client, "/api/libraries/1/matches"))["rows"]
    row = {r["folder"]: (r["place"], r["goes"], r["copied"]) for r in rows}
    assert row.get("Mixed") == (("library", None, "A") if mode == "copy" else None)
    assert row[RIGHT] == ("library", mode, None)
    status, _ = await posted(client, f"/api/jobs/{job['id']}/undo", {})
    assert status == 202 and albums_in(new) == [] and await shown(client) == {}
    assert snapshot(old) == before
    assert (await source(client))["identify"] == 2


async def test_one_with_a_musicbrainz_id_can_be_looked_up_and_keep_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    share(tmp_path)
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    ready = (await said(client, "/api/libraries/1/move"))["ready"]
    assert RIGHT in ready
    assert (await posted(client, "/api/libraries/1/match", {"folders": [RIGHT, OTHER]}))[0] == 202
    # Looked up, it waits for the user, and no longer goes as it is.
    assert RIGHT not in (await said(client, "/api/libraries/1/move"))["ready"]
    held = client.app[MATCH_KEY].proposals
    found, other = held.find(1, RIGHT), held.find(1, OTHER)
    assert found is not None and other is not None
    assert (await posted(client, f"/api/proposals/{found['id']}/keep-id", {}))[0] == 200
    assert (await said(client, "/api/libraries/1/move"))["ready"] == ready
    # Nothing is kept of it any more; and one whose files have no ID has none to keep.
    assert (await posted(client, f"/api/proposals/{found['id']}/keep-id", {}))[0] == 404
    status, refused = await posted(client, f"/api/proposals/{other['id']}/keep-id", {})
    assert (status, refused["error"]) == (409, "no id")


@pytest.mark.parametrize("mode", ["move", "copy"])
async def test_an_album_edited_by_hand_goes_once_it_is_added(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    """Edited, it isn't identified: it stays where it is, with its tags, until the user adds
    it. An original is never written to, so there the copy waits instead."""
    old, new = share(tmp_path) / "old", tmp_path / "share" / "new"
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, mode)
    edit = {"folders": [OTHER], "album": {"album": "Tape", "albumartist": "Us"}, "write": True}
    assert (await posted(client, "/api/libraries/1/edit", edit))[0] == 202
    library, home = (1, old) if mode == "move" else (2, new)
    assert MediaFile(str(home / OTHER / "01 Song 1.mp3")).album == "Tape"
    if mode == "copy":
        assert snapshot(old) == before and await shown(client) == {OTHER: "identify"}
    else:
        assert albums_in(new) == [] and (await source(client))["identify"] == 1
    found = client.app[MATCH_KEY].proposals.find(library, OTHER)
    assert found is not None
    assert (await posted(client, f"/api/proposals/{found['id']}/add", {}))[0] == 200
    if mode == "copy":
        assert await shown(client) == {OTHER: "library"}
        return
    assert (await source(client))["ready"] == 4
    assert (await posted(client, "/api/libraries/1/move", {"folders": [OTHER]}))[0] == 202
    assert await shown(client) == {"Us/2001 - Tape": "library"}
    path = "/api/libraries/2/album/changes?folder=Us/2001 - Tape"
    changes = (await said(client, path))["changes"]
    assert [c["what"] for c in changes] == ["move", "edit"]
    for change in changes:
        body = {"folder": change["folder"]}
        assert (await posted(client, f"/api/jobs/{change['job']}/undo", body))[0] == 202
    assert snapshot(old) == before and await shown(client) == {}


@pytest.mark.parametrize("mode", ["move", "copy"])
async def test_one_that_can_t_go_stays_and_says_why(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    old, new = share(tmp_path) / "old", tmp_path / "share" / "new"
    before = snapshot(old / WRONG)
    taken = new / "Band/2001 - Wrong"
    # Another album's music, there first (a folder with only notes in it is no album: the
    # album goes into it).
    album(taken, "Elsewhere", None)
    (taken / "mine.txt").write_text("here first")
    held_before = snapshot(taken)
    for path in (old / RIGHT).glob("*.mp3"):
        media = MediaFile(str(path))
        media.title = None
        media.track = None
        media.save()
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, mode)
    await moved(client)
    assert albums_in(new) == ["Band/2001 - Discs", "Band/2001 - Wrong"]
    assert snapshot(old / WRONG) == before and snapshot(taken) == held_before
    held = await source(client)
    assert (held["ready"], held["stayed"]) == (0, 2)
    why = {
        s["folder"]: s["reason"] for s in (await said(client, "/api/libraries/1/move"))["stayed"]
    }
    assert "already in the library" in why[WRONG]
    assert "names are made from" in why[RIGHT] or "same name" in why[RIGHT]
    # Nothing waits to be written there: the album is as it was.
    assert client.app[MATCH_KEY].proposals.find(1, WRONG) is None
    # The folder in its way gone, it is asked for again.
    shutil.rmtree(taken)
    await moved(client, {"folders": [WRONG]})
    assert "Band/2001 - Wrong" in albums_in(new)
    assert (await source(client))["stayed"] == 1


async def test_into_a_folder_of_a_library_there_already(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """0023: the albums come into that library, and are written as it says."""
    share(tmp_path)
    home = tmp_path / "share" / "home"
    album(home / "Band/2001 - Mine", "Mine", "rel-9")
    (home / "in").mkdir()
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "inplace", folder=str(home), copy_to=None, name="Home")
    status, _ = await posted(client, "/api/profiles/1/template", {"template": "%album%/%title%"})
    assert status == 200
    body = {
        "folder": str(tmp_path / "share" / "old"),
        "mode": "move",
        "copy_to": str(home / "in"),
        "players": ["plex"],
        "load": "load",
    }
    status, made = await posted(client, "/api/libraries", body)
    assert status == 201, made
    assert (made["library"]["id"], made["library"]["name"], made["source"]) == (1, "Home", 2)
    profiles = (await said(client, "/api/profiles"))["profiles"]
    assert [p["name"] for p in profiles] == ["Home"]
    status, out = await posted(client, "/api/libraries/2/move", {"folders": [WRONG]})
    assert status == 202, out
    assert (home / "in/Wrong/Song 1.mp3").is_file()
    assert await shown(client, 1) == {"Band/2001 - Mine": "library", "in/Wrong": "library"}
    [change] = (await said(client, "/api/libraries/1/album/changes?folder=in/Wrong"))["changes"]
    status, _ = await posted(client, f"/api/jobs/{change['job']}/undo", {"folder": WRONG})
    assert status == 202 and not (home / "in/Wrong").exists()
    assert await shown(client, 1) == {"Band/2001 - Mine": "library"}


async def test_names_without_a_folder_go_beside_each_other(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    new = share(tmp_path) / "new"
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "move")
    template = {"template": "%album% - %disc%-%track% %title%"}
    assert (await posted(client, "/api/profiles/1/template", template))[0] == 200
    await moved(client)
    assert len(list(new.glob("*.mp3"))) == 8 and (await source(client))["stayed"] == 0


async def test_the_new_folder_may_hold_the_old_one(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    folder = share(tmp_path)
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "move", copy_to=str(folder))
    # The albums still in the old folder aren't the library's.
    assert await shown(client) == {}
    await moved(client)
    assert sorted(await shown(client)) == NAMED
    assert (await posted(client, "/api/libraries/2/scan", {}))[0] == 202
    assert sorted(await shown(client)) == NAMED


async def test_what_happens_to_the_files_changes_while_nothing_went(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    folder = share(tmp_path)
    (folder / "newer").mkdir()
    client = await service(aiohttp_client, tmp_path)
    made = await add(client, tmp_path, "inplace", copy_to=None)
    assert (made["library"]["id"], made["source"]) == (1, None)
    (folder / "incoming").mkdir()
    watch = {"folder": str(folder / "incoming"), "every": 60}
    assert (await posted(client, "/api/libraries/1/watch", watch))[0] == 200

    async def change(library: int, mode: str, to: Path | None) -> tuple[int, dict[str, Any]]:
        body = {"mode": mode, "copy_to": str(to) if to else None}
        return await posted(client, f"/api/libraries/{library}/mode", body)

    status, out = await change(1, "copy", folder / "new")
    assert (status, out["library"]["id"], out["library"]["name"]) == (200, 3, "Music")
    # Its watched folder's albums go into the library, where it is now.
    watched = await said(client, "/api/libraries/3/watch")
    assert watched["folder"] == str(folder / "incoming")
    assert (await source(client, 3))["library"] == 1
    # The other way for its albums to go, and into another folder.
    assert (await change(1, "move", None))[0] == 200
    assert (await source(client, 3))["mode"] == "move"
    status, out = await change(1, "move", folder / "newer")
    assert (status, out["library"]["folder"]) == (200, str(folder / "newer"))
    home = out["library"]["id"]
    # Back in the folder it was, as nothing went.
    status, out = await change(1, "inplace", None)
    assert (status, out["library"]["id"], out["library"]["name"]) == (200, 1, "Music")
    assert (out["library"]["mode"], out["library"]["profile"]["name"]) == ("inplace", "Music")
    libraries = (await said(client, "/api/libraries"))["libraries"]
    assert [lib["id"] for lib in libraries] == [1, 2] and home not in (1, 2)
    assert (await said(client, "/api/libraries/1/watch"))["folder"] == str(folder / "incoming")
    # Once albums went, the library stays where they are; the old folder can be let go of.
    status, out = await change(1, "move", folder / "new")
    home = out["library"]["id"]
    await moved(client)
    status, out = await change(1, "inplace", None)
    assert (status, out["error"]) == (409, "there")
    status, out = await change(home, "copy", folder / "newer")
    assert (status, out["error"]) == (409, "sources")
    left = snapshot(folder)
    assert (await posted(client, "/api/libraries/1/remove", {}))[0] == 200
    assert (await said(client, f"/api/libraries/{home}/sources"))["sources"] == []
    assert sorted(await shown(client, home)) == NAMED and snapshot(folder) == left


async def test_the_old_folder_goes_with_its_library(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    folder = share(tmp_path)
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    await moved(client)
    before = snapshot(folder)
    what = await said(client, "/api/libraries/2/removal")
    assert (what["sources"], what["undo"]) == ([str(folder / "old")], 3)
    assert (await posted(client, "/api/libraries/2/remove", {}))[0] == 200
    assert (await said(client, "/api/libraries"))["libraries"] == []
    assert snapshot(folder) == before


@pytest.mark.parametrize(
    ("to", "status", "error"),
    [
        ("old", 422, "copy_to"),
        ("old/Band", 422, "copy_to"),
        ("nowhere", 422, "copy_to"),
        ("", 409, "holds"),
        ("incoming", 409, "taken"),
    ],
)
async def test_folders_albums_can_t_go_to(
    aiohttp_client: ClientMaker, tmp_path: Path, to: str, status: int, error: str
) -> None:
    folder = share(tmp_path)
    for name in ("home", "incoming"):
        (folder / name).mkdir()
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "inplace", folder=str(folder / "home"), copy_to=None, name="Home")
    watch = {"folder": str(folder / "incoming"), "every": 60}
    assert (await posted(client, "/api/libraries/1/watch", watch))[0] == 200
    body = {
        "folder": str(folder / "old"),
        "mode": "move",
        "copy_to": str(folder / to),
        "players": ["lyrion"],
    }
    refused, out = await posted(client, "/api/libraries", body)
    assert (refused, out["error"]) == (status, error)
    assert len((await said(client, "/api/libraries"))["libraries"]) == 2


async def test_a_clean_copy_from_before_is_brought_over_as_the_service_starts(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    folder = share(tmp_path)
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    await moved(client, {"folders": [WRONG]})
    # As release candidate 24 kept it: one library, its copies known to none.
    conn = client.app[JOBS_KEY].conn
    conn.execute(
        "UPDATE libraries SET source_for = NULL, name = 'Music', profile_id ="
        " (SELECT profile_id FROM libraries WHERE id = 2) WHERE id = 1"
    )
    conn.execute("DELETE FROM libraries WHERE id = 2")
    conn.execute("DELETE FROM jobs WHERE library LIKE '2%'")
    conn.execute("UPDATE proposals SET detail = json_remove(detail, '$.copied')")
    conn.execute("UPDATE units SET result = json_remove(result, '$.into') WHERE result IS NOT NULL")
    before = snapshot(folder)
    await client.close()

    client = await service(aiohttp_client, tmp_path, first=False)
    await idle(client)
    libraries = {lib["id"]: lib for lib in (await said(client, "/api/libraries"))["libraries"]}
    [home] = [n for n, lib in libraries.items() if not lib["source_for"]]
    assert (libraries[home]["name"], libraries[home]["folder"]) == ("Music", str(folder / "new"))
    assert (libraries[home]["mode"], libraries[1]["source_for"]) == ("inplace", home)
    assert snapshot(folder) == before
    assert await shown(client, home) == {"Band/2001 - Wrong": "library"}
    held = await source(client, home)
    # The one copied before isn't offered again; the others are, whatever they are named.
    assert (held["ready"], held["copied"], held["identify"]) == (2, 1, 1)
    await moved(client)
    assert sorted(await shown(client, home)) == NAMED
    # Its old undo record still takes the copy away.
    path = f"/api/libraries/{home}/album/changes?folder=Band/2001 - Wrong"
    [change] = (await said(client, path))["changes"]
    status, _ = await posted(client, f"/api/jobs/{change['job']}/undo", {"folder": WRONG})
    assert status == 202 and "Band/2001 - Wrong" not in albums_in(folder / "new")
    assert (await source(client, home))["ready"] == 1
    # Started again, nothing more is brought over.
    await client.close()
    client = await service(aiohttp_client, tmp_path, first=False)
    assert len((await said(client, "/api/libraries"))["libraries"]) == 2


async def test_moving_is_told_and_logged_by_the_library_s_name(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    share(tmp_path)
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "move")
    job = await moved(client)
    from gexis_curator.notify import NOTIFY_KEY

    of = client.app[JOBS_KEY].get(job)
    assert of is not None
    message = client.app[NOTIFY_KEY].compose(of)
    assert message is not None
    assert message.message["title"] == "Albums moved · Music"
    assert "have moved into the library" in str(message.message["body"])
    assert len(message.covers) == 0 and json.dumps(dict(message.message))
