# SPDX-License-Identifier: GPL-3.0-or-later
"""An Undo that takes back what was done to an album later too, as the question before it named
it: every file is what it was before the write that is undone, nothing goes that wasn't named,
and nothing at all where the album itself can't go."""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import world_for_tests
from copies_for_tests import picture
from loose_for_tests import Away, begun, idle, single
from mediafile import MediaFile
from test_every_action import OLD, left_behind
from test_one_undo import ALBUMS, MODES, WHOLE, beside, changes, copied, files, folders, source
from test_undo import UNDONE, ClientMaker, album, snapshot, song
from test_undo import Curator as Plain

from gexis_curator import apply
from gexis_curator import jobs as jobs_module
from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.apply import APPLY_KEY, ApplyService
from gexis_curator.config import Config
from gexis_curator.db import open_database, whole
from gexis_curator.jobs import SCHEDULER_KEY, Step, Taken
from gexis_curator.library import Libraries
from gexis_curator.proposals import Proposals
from gexis_curator.undo import UndoStore

AGAIN = "it was changed again after you were asked. Undo it once more."
HOSTS = ("musicbrainz.org", "coverartarchive.org", "lrclib.net")
KINDS = {
    **jobs_module.KINDS,
    "match": "undos_for_tests:match",
    **{kind: f"world_for_tests:{kind}" for kind in ("edit", "lyrics", "apply")},
    "sound": "kinds_for_tests:fake_sound",
}


class Curator(Plain):
    """With lyrics to find for every song, and the question before an Undo."""

    def __init__(self, maker: ClientMaker, tmp_path: Path) -> None:
        super().__init__(maker, tmp_path)
        self.world = tmp_path / "world"
        os.environ[world_for_tests.WORLD] = str(self.world)
        if not self.world.exists():
            self.world.mkdir()
            sung = {"id": 1, "syncedLyrics": "[00:00.10] Sung", "plainLyrics": "Sung"}
            lyrics = {f"Song {n}": sung for n in range(1, 10)}
            known = {"covers": [], "fanart_albums": [], "artists": {}, "lyrics": lyrics}
            (self.world / "world.json").write_text(json.dumps(known))

    async def up(self, first: bool = True, **kinds: str) -> Curator:
        (self.base / "config").mkdir(exist_ok=True)
        config = Config(8484, self.base / "config", self.base / "no-ui", folders=(self.music,))

        async def fine(_password: str) -> bool:
            return False

        self.client = await self.maker(
            create_app(
                config,
                cost=Scrypt(n=2**10),
                breach_check=fine,
                kinds={**KINDS, **{k: f"undos_for_tests:{v}" for k, v in kinds.items()}},
                intervals=dict.fromkeys(HOSTS, 0.0),
            )
        )
        password = "a fairly long test passphrase"
        if first:
            await self.ask("/api/setup", {"password": password, "again": password})
        else:
            await self.ask("/api/login", {"password": password})
        return self

    async def again(self, **kinds: str) -> Curator:
        """Stopped, and started on the same folders."""
        await self.client.close()
        return await Curator(self.maker, self.base).up(first=False, **kinds)

    async def add(self, mode: str = "inplace", old: str = "", new: str = "") -> None:
        await super().add(mode, old, new)
        await self.ask("/api/lyrics?profile=1", {"on": True})

    async def write_only(self, library: int, folder: str, **body: Any) -> int:
        """An edit written beside what else is under way; its job."""
        was = self.last()
        await self.ask(f"{library}/edit", {"folders": [folder], "write": True, **body})
        async with asyncio.timeout(30):
            while (job := self.last()) == was or self.jobs.live_one(job):
                await asyncio.sleep(0.01)
        return job

    async def lyrics(self, library: int, *folders: str) -> int:
        await self.ask(f"{library}/lyrics", {"folders": list(folders)})
        await self.idle()
        return self.last()

    async def cover(self, library: int, folder: str, colour: str = "red") -> int:
        answer = await self.client.post(
            "/api/uploads", data=picture(80, colour), headers={"Content-Type": "image/jpeg"}
        )
        upload = (await answer.json())["upload"]
        await self.ask(f"{library}/album/art/write", {"folder": folder, "upload": upload})
        await self.idle()
        return self.last()

    async def question(
        self, job: int, folder: str | None = None, album: tuple[int, str] | None = None
    ) -> dict[str, Any]:
        given: dict[str, Any] = {} if folder is None else {"folder": folder}
        if album is not None:
            given |= {"library": album[0], "album": album[1]}
        answer = await self.client.get(f"/api/jobs/{job}/undo", params=given)
        said = dict(await answer.json())
        assert answer.status == 200, said
        return said

    async def press(
        self,
        job: int,
        along: int,
        folder: str | None = None,
        album: tuple[int, str] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"along": along, **({} if folder is None else {"folder": folder})}
        if album is not None:
            body["album"] = {"library": album[0], "folder": album[1]}
        return dict(await self.ask(f"/api/jobs/{job}/undo", body))

    async def all_undone(
        self, job: int, folder: str | None = None, album: tuple[int, str] | None = None
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Asked about, and pressed; what it said, and what each album came to."""
        said = await self.question(job, folder, album)
        began = await self.press(job, said["seen"], folder, album)
        assert began["stays"] == []
        await self.idle()
        return said, self.came(began["job"]["id"])


@pytest.fixture
def curator(aiohttp_client: ClientMaker, tmp_path: Path) -> Curator:
    return Curator(aiohttp_client, tmp_path)


def went(result: dict[str, Any]) -> list[int]:
    return [w["job"] for w in result.get("also") or []]


def without(result: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in result.items() if k != "also"}


def named(said: dict[str, Any]) -> dict[str, list[int]]:
    return {a["title"]: [w["job"] for w in a["writes"]] for a in said["later"]}


# ── Every file as it was ─────────────────────────────────────────────────────────


async def test_a_copy_with_an_edit_lyrics_and_a_cover_on_it(curator: Curator) -> None:
    old, new = curator.music / "old", curator.music / "new"
    album(old / "Band" / "tide", "Tide")
    album(old / "Band" / "ebb", "Ebb")
    (old / "Band" / "tide" / "booklet.pdf").write_bytes(b"%PDF made up")
    await curator.up()
    await curator.add("copy", "old", "new")
    before = snapshot(curator.music)
    copy = await curator.write(1, "Band/tide", "Band/ebb", album={"genre": "Folk"})
    there = snapshot(new)
    edit = await curator.write(2, "Band/tide", album={"comments": "mine"})
    lyrics = await curator.lyrics(2, "Band/tide")
    cover = await curator.cover(2, "Band/tide")
    rename = await curator.write(2, "Band/tide", rename=True)
    assert set(snapshot(new)) != set(there)
    # Without along, as before.
    status, answer = await curator.asked(f"/api/jobs/{copy}/undo", {"folder": "Band/tide"})
    assert (status, answer["error"]) == (409, "later")
    said, came = await curator.all_undone(copy, "Band/tide")
    assert (said["how"], said["albums"], said["title"], said["files"]) == ("copy", 1, "Tide", 3)
    assert (said["from"], said["what"], said["stays"], said["more"]) == ("old", ["copy"], [], 0)
    assert named(said) == {"Tide": [rename, cover, lyrics, edit]}
    assert [w["act"] for w in said["later"][0]["writes"]] == [
        "Rename",
        "Write a cover",
        "Look up lyrics",
        "Edit",
    ]
    assert said["later"][0]["artist"] == "Band"
    [(folder, result)] = came.items()
    assert folder == "Band/tide" and went(result) == [rename, cover, lyrics, edit]
    assert without(result) == UNDONE
    assert snapshot(new) == {k: v for k, v in there.items() if "/ebb/" in k}
    assert await curator.undo(copy) == {"Band/ebb": UNDONE}
    assert snapshot(curator.music) == before and curator.index(2) == []
    assert curator.client.app[APPLY_KEY].undo.space()["albums"] == 0


async def moved(curator: Curator, *names: str) -> tuple[int, dict[str, str]]:
    """Albums moved into the library; the job, and everything before it."""
    for name in names:
        album(curator.music / "old" / name, name.title())
    await curator.up()
    await curator.add("move", "old", "new")
    before = snapshot(curator.music)
    await curator.ask("1/move", {})
    await curator.idle()
    return curator.last(), before


async def test_a_moved_album_goes_back_to_its_folder_tags_and_names(curator: Curator) -> None:
    (curator.music / "old/tide").mkdir(parents=True)
    (curator.music / "old/tide/scans").mkdir()
    (curator.music / "old/tide/scans/1.jpg").write_bytes(picture(40))
    move, before = await moved(curator, "tide", "ebb")
    at = "Band/2001 - Tide"
    lyrics = await curator.lyrics(2, at)
    edit = await curator.write(2, at, album={"album": "High Tide"})
    cover = await curator.cover(2, at)
    rename = await curator.write(2, at, rename=True)
    said, came = await curator.all_undone(move, "tide")
    assert (said["how"], said["albums"], said["title"]) == ("move", 1, "High Tide")
    assert (said["files"], said["from"]) == (3, "old")
    assert named(said) == {"High Tide": [rename, cover, edit, lyrics]}
    assert went(came["tide"]) == [rename, cover, edit, lyrics]
    assert without(came["tide"]) == UNDONE
    assert await curator.undo(move) == {"ebb": UNDONE}
    assert snapshot(curator.music) == before
    assert curator.index(1) == ["ebb", "tide"] and curator.index(2) == []


async def test_use_then_rename_and_clean_up(curator: Curator) -> None:
    album(curator.music / "Tide", "Old")
    for path in (curator.music / "Tide").iterdir():
        left_behind(path)
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    use = await curator.use("Tide")
    rename = await curator.write(1, "Tide", rename=True)
    given = {"folders": ["Band/2001 - Tide"], "album": {}, "clean": [OLD], "keep": []}
    await curator.ask("1/edit", given)
    await curator.idle()
    clean = curator.last()
    assert clean > rename and curator.came(clean)["Band/2001 - Tide"]["state"] == "applied"
    said, came = await curator.all_undone(use)
    assert (said["how"], said["what"], said["files"], said["from"]) == (
        "back",
        ["identify"],
        None,
        None,
    )
    assert named(said) == {"Tide": [clean, rename]}
    assert went(came["Tide"]) == [clean, rename] and without(came["Tide"]) == UNDONE
    assert snapshot(curator.music) == before


async def test_two_albums_of_a_run_one_with_later_writes(curator: Curator) -> None:
    move, before = await moved(curator, "tide", "ebb")
    edit = await curator.write(2, "Band/2001 - Tide", album={"genre": "Folk"})
    said, came = await curator.all_undone(move)
    assert (said["albums"], said["title"], said["files"]) == (2, None, 4)
    assert named(said) == {"Tide": [edit]}
    assert came["ebb"] == UNDONE
    assert went(came["tide"]) == [edit] and without(came["tide"]) == UNDONE
    assert came["tide"]["also"] == [{"job": edit, "library": 2, "folder": "Band/2001 - Tide"}]
    assert snapshot(curator.music) == before


async def test_a_later_write_that_took_a_folder_apart(curator: Curator) -> None:
    """Used as one folder, which a Rename took apart; one of the two was written to since."""
    for name in ("a1", "a2", "b1", "b2"):
        song(curator.music / "Mixed" / f"{name}.mp3", name, "Old")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    use = await curator.use("Mixed")
    rename = await curator.write(1, "Mixed", rename=True)
    edit = await curator.write(1, "Band/2001 - Bute", album={"genre": "Folk"})
    said, came = await curator.all_undone(use)
    assert named(said) == {"Ayr": [rename], "Bute": [edit, rename]}
    assert went(came["Mixed"]) == [edit, rename] and without(came["Mixed"]) == UNDONE
    assert snapshot(curator.music) == before


async def test_what_a_later_write_did_to_another_album_goes_first(curator: Curator) -> None:
    """Of an album with a track in another's folder: that one was written to since, and what
    came after that is in the way of it. Each is named by its own album."""
    for n in (1, 2):
        song(curator.music / "Lacks" / f"{n}.mp3", f"l{n}", "Lacks", n)
    song(curator.music / "Guest" / "y own.mp3", "own", "Guest", mb_albumid="rel-Guest")
    song(curator.music / "Guest" / "z.mp3", "l3", "Lacks", 3, mb_albumid="rel-Guest")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    use = await curator.use("Lacks")
    edit = await curator.write(1, "Guest", album={"album": "Guest"})
    rename = await curator.write(1, "Guest", rename=True)
    said, came = await curator.all_undone(use, "Lacks")
    assert sorted(j for jobs in named(said).values() for j in jobs) == [edit, rename]
    assert went(came["Lacks"]) == [rename, edit] and without(came["Lacks"]) == UNDONE
    assert snapshot(curator.music) == before


async def test_a_file_put_in_quarantine_since_comes_back_first(curator: Curator) -> None:
    album(curator.music / "tide", "Tide")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    edit = await curator.write(1, "tide", album={"genre": "Folk"})
    broken = curator.music / "tide" / "9.flac"
    broken.write_bytes(bytes(5000))
    await curator.ask("1/scan", {})
    await curator.idle()
    unread = (await curator.ask("1/unreadable"))["files"]
    await curator.ask("1/quarantine", {"files": unread})
    await curator.idle()
    aside = curator.last()
    assert set(snapshot(curator.music / "tide")) == {"1.flac", "2.flac"}
    use = await curator.use("tide")
    said, came = await curator.all_undone(edit)
    assert [w["act"] for w in said["later"][0]["writes"]][-1] == "Put files in quarantine"
    assert went(came["tide"]) == [use, aside] and without(came["tide"]) == UNDONE
    assert broken.read_bytes() == bytes(5000)
    broken.unlink()
    assert snapshot(curator.music) == before


async def test_the_question_of_a_copy_in_quarantine(curator: Curator) -> None:
    old = curator.music / "old"
    album(old / "tide", "Tide")
    (old / "tide" / "9.mp3").write_bytes(bytes(5000))
    await curator.up()
    await curator.add("copy", "old", "new")
    unread = (await curator.ask("1/unreadable"))["files"]
    await curator.ask("1/quarantine", {"files": unread})
    await curator.idle()
    said = await curator.question(curator.last())
    told = (said["how"], said["files"], said["from"], said["title"], said["what"])
    assert told == ("aside", 1, "old", "Tide", ["copy"]) and said["later"] == []


# ── A mixed folder ───────────────────────────────────────────────────────────────


async def sorted_out(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> tuple[Away, dict[str, bytes], int]:
    """Three albums of a mixed folder in the library, two of them edited and renamed since."""
    away, before = await copied(aiohttp_client, tmp_path, mode)
    [(job, _)] = {(c["job"], c["folder"]) for c in await changes(away, ALBUMS["A"])}
    for key, more in (("A", {"album": {"album": "Whole Again"}}), ("B", {"album": {"year": 1999}})):
        given = {"folders": [ALBUMS[key]], "write": True, **more}
        answer = await away.client.post(f"/api/libraries/{away.home}/edit", json=given)
        assert answer.status == 202
        await idle(away.client)
        renames = {"folders": [ALBUMS[key]], "album": {}, "rename": True}
        answer = await away.client.post(f"/api/libraries/{away.home}/edit", json=renames)
        assert answer.status == 202
        await idle(away.client)
    shelf = set(await away.shelf())
    assert {"Duo/2001 - Whole Again", "Artist 3/1999 - Album 3", ALBUMS["C"]} <= shelf
    return away, before, job


async def along(
    away: Away, job: int, album: str | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The question, and the Undo as it was asked; what its one folder came to."""
    asked, body = {"folder": "Many"}, {"folder": "Many"}
    if album is not None:
        asked |= {"library": str(away.home), "album": album}
        body |= {"album": {"library": away.home, "folder": album}}  # type: ignore[dict-item]
    answer = await away.client.get(f"/api/jobs/{job}/undo", params=asked)
    said = dict(await answer.json())
    assert answer.status == 200, said
    path = f"/api/jobs/{job}/undo"
    answer = await away.client.post(path, json={**body, "along": said["seen"]})
    data = await answer.json()
    assert answer.status == 202 and data["stays"] == [], data
    await idle(away.client)
    return said, dict(away.client.app[APPLY_KEY].jobs.result(data["job"]["id"], "Many"))


@MODES
async def test_a_mixed_folder_whole(aiohttp_client: ClientMaker, tmp_path: Path, mode: str) -> None:
    away, before, job = await sorted_out(aiohttp_client, tmp_path, mode)
    said, result = await along(away, job)
    how = "copy" if mode == "copy" else "sort"
    assert (said["how"], said["albums"], said["files"]) == (how, 3, 5)
    assert said["from"] == ("Many" if mode == "inplace" else "old")
    titles = {a["title"]: [w["act"] for w in a["writes"]] for a in said["later"]}
    each = ["Rename", "Edit"]
    assert titles == {"Whole Again": each, "Album 3": each}
    assert len(went(result)) == 4 and without(result)["state"] == "undone"
    assert source(away, mode) == before
    if mode != "inplace":
        assert files(away) == {} and folders(away) == []


@MODES
async def test_one_album_of_a_mixed_folder(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away, before, job = await sorted_out(aiohttp_client, tmp_path, mode)
    stand = beside(files(away), "Artist 3/1999 - Album 3", ALBUMS["C"])
    said, result = await along(away, job, "Duo/2001 - Whole Again")
    assert (said["albums"], said["title"], said["files"]) == (1, "Whole Again", 3)
    assert [a["title"] for a in said["later"]] == ["Whole Again"]
    assert len(went(result)) == 2 and result["state"] == "undone"
    # The other, written to since as well, is as it was.
    assert beside(files(away), "Artist 3/1999 - Album 3", ALBUMS["C"]) == stand
    assert not any(f.startswith("Duo/") for f in files(away))
    _, result = await along(away, job)
    assert len(went(result)) == 2 and source(away, mode) == before


async def test_a_mixed_folder_said_to_stay_stays_whole(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """One song's original is gone: none of its albums goes, also not those of which all is
    there."""
    away, _, job = await sorted_out(aiohttp_client, tmp_path, "copy")
    for name in ("4.mp3", "5.mp3"):  # all of them sound the same: no other stands in for it
        (away.old / "Many" / name).unlink()
    there = files(away)
    answer = await away.client.get(f"/api/jobs/{job}/undo")
    said = await answer.json()
    assert (said["albums"], said["later"]) == (0, []) and len(said["stays"]) == 1
    assert said["stays"][0]["title"] == "Many" and "the only one" in said["stays"][0]["why"]
    answer = await away.client.post(f"/api/jobs/{job}/undo", json={"along": said["seen"]})
    refused = await answer.json()
    assert (answer.status, refused["message"]) == (409, said["stays"][0]["why"])
    assert files(away) == there
    # An album by itself goes.
    _, result = await along(away, job, "Duo/2001 - Whole Again")
    assert result["state"] == "undone" and len(went(result)) == 2


@pytest.mark.parametrize("songs", ["3", "03"])
async def test_only_the_albums_of_some_songs_go_back_into_their_mixed_folder(
    aiohttp_client: ClientMaker, tmp_path: Path, songs: str
) -> None:
    """Songs of a mixed folder were edited before the folder was sorted out: the Undo of that
    takes back the albums of those, each by itself, and no other."""
    away = await begun(aiohttp_client, tmp_path, "inplace")
    before = files(away)
    tracks = {f"{n}.mp3": {"lyrics": "mine"} for n in songs}
    given = {"folders": ["Many"], "album": {}, "tracks": tracks, "write": True}
    answer = await away.client.post("/api/libraries/1/edit", json=given)
    assert answer.status == 202, await answer.json()
    await idle(away.client)
    jobs = away.client.app[APPLY_KEY].jobs
    edit = max(j["id"] for j in jobs.all() if j["kind"] == "apply")
    assert files(away) != before
    await away.client.post("/api/libraries/1/match", json={"folders": ["Many"]})
    await idle(away.client)
    job = await away.went(albums=WHOLE, singles=single("albums", 3, 4))
    gone = {"3": ["B"], "03": ["B", "A"]}[songs]
    rest = [ALBUMS[key] for key in "ABC" if key not in gone]
    stand = beside(files(away), *rest)
    said, result = await along(away, edit)
    assert sorted(a["title"] for a in said["later"]) == ["Album 3", "Whole"][: len(gone)]
    assert all([w["job"] for w in a["writes"]] == [job] for a in said["later"])
    its = {"job": job, "library": 1, "folder": "Many"}
    albums = [{**its, "album": {"library": 1, "folder": ALBUMS[key]}} for key in gone]
    assert without(result) == UNDONE and result["also"] == albums
    now = files(away)
    assert beside(now, *rest) == stand and not beside(now, *(ALBUMS[key] for key in gone))
    back = {f: b for f, b in now.items() if f.startswith("Many/")}
    there = {"3": "35", "03": "01235"}[songs]
    assert back == {f"Many/{n}.mp3": before[f"Many/{n}.mp3"] for n in there}


# ── A stop, a kill, a pause ──────────────────────────────────────────────────────

Scene = tuple[int, int, dict[str, str]]  # the write undone, how many came later, all before it


async def a_copy(c: Curator) -> Scene:
    album(c.music / "old" / "tide", "Tide")
    await c.up()
    await c.add("copy", "old", "new")
    before = snapshot(c.music)
    job = await c.write(1, "tide", album={"genre": "Folk"})
    await c.write(2, *c.index(2), album={"comments": "mine"})
    await c.write(2, *c.index(2), rename=True)
    await c.cover(2, *c.index(2))
    return job, 3, before


async def a_move(c: Curator) -> Scene:
    move, before = await moved(c, "tide")
    await c.write(2, *c.index(2), album={"album": "High Tide"})
    await c.write(2, *c.index(2), rename=True)
    await c.lyrics(2, *c.index(2))
    return move, 3, before


async def a_use(c: Curator) -> Scene:
    for name in ("a1", "a2", "b1", "b2"):
        song(c.music / "Mixed" / f"{name}.mp3", name, "Old")
    await c.up()
    await c.add()
    before = snapshot(c.music)
    job = await c.use("Mixed")
    await c.write(1, "Mixed", rename=True)
    await c.write(1, "Band/2001 - Bute", album={"genre": "Folk"})
    await c.write(1, "Band/2001 - Ayr", album={"album": "Ayr II"})
    return job, 3, before


async def a_rename(c: Curator) -> Scene:
    """What came last gave the album another folder."""
    move, before = await moved(c, "tide")
    await c.write(2, *c.index(2), album={"album": "High Tide"})
    await c.write(2, *c.index(2), rename=True)
    return move, 2, before


SCENES = pytest.mark.parametrize("scene", [a_copy, a_move, a_use], ids=lambda s: s.__name__)


def kept(c: Curator, job: int) -> dict[str, Any]:
    """What an Undo's only unit has kept with it until it is done."""
    return c.jobs.kept_with(job, 0)


async def until(c: Curator, job: int, n: int) -> None:
    """Until so many later writes are undone, and the next is under way."""
    async with asyncio.timeout(60):
        while len(kept(c, job).get("also") or ()) < n or "now" not in kept(c, job):
            await asyncio.sleep(0.005)


def all_back(c: Curator, began: int, said: dict[str, Any], scene: Scene) -> None:
    """Everything as before the write, all that came later told once, and nothing left over."""
    [result] = c.came(began).values()
    asked = {w["job"] for a in said["later"] for w in a["writes"]}
    assert set(went(result)) == asked and len(went(result)) == scene[1]
    assert without(result) == UNDONE
    assert snapshot(c.music) == scene[2]
    assert c.client.app[APPLY_KEY].undo.space()["albums"] == 0


@SCENES
@pytest.mark.parametrize("after", [0, 1, 2])
async def test_stopped_between_the_steps_it_goes_on_where_it_was(
    curator: Curator, scene: Any, after: int
) -> None:
    given = await scene(curator)
    curator = await curator.again(undo="slow_undo")
    said = await curator.question(given[0])
    began = (await curator.press(given[0], said["seen"]))["job"]["id"]
    await until(curator, began, after)
    told = kept(curator, began).get("also") or []
    curator = await curator.again()
    await curator.idle()
    all_back(curator, began, said, given)
    [result] = curator.came(began).values()
    assert result["also"][:after] == told  # in the order they went


@pytest.mark.parametrize("scene", [a_copy, a_rename, a_use], ids=lambda s: s.__name__)
@pytest.mark.parametrize("told", ["by the worker", "the files", "all"])
async def test_a_stop_between_the_files_and_what_is_kept_of_them(
    curator: Curator, scene: Any, told: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The files of a later write were back when the service stopped, and its records said so, all
    of them or those the worker tells of at once; what follows from that, such as the album's
    place in the index, wasn't kept yet."""
    given = await scene(curator)
    said = await curator.question(given[0])
    service, real = curator.client.app[APPLY_KEY], apply._put_back
    stopped = asyncio.Event()

    def cut_off(service: Any, job: Any, folder: str, detail: dict[str, Any]) -> Any:
        if told != "by the worker":
            conn = service.proposals.conn
            held = {r[0] for r in conn.execute("SELECT id FROM undo WHERE action = 'folder'")}
            results = [r for r in detail["results"] if told == "all" or r["id"] not in held]
            service.undo.marked(results)
            conn.execute("COMMIT")
            conn.execute("BEGIN")
        stopped.set()
        raise asyncio.CancelledError

    monkeypatch.setattr(apply, "_put_back", cut_off)
    began = (await curator.press(given[0], said["seen"]))["job"]["id"]
    async with asyncio.timeout(30):
        await stopped.wait()
    now = kept(curator, began)["now"]
    assert told != "all" or not service.undo.can(now["job"], now["folder"])
    monkeypatch.setattr(apply, "_put_back", real)
    # A tidying meanwhile leaves the records it needs.
    service.undo.prune(service.undoing())
    curator = await curator.again()
    await curator.idle()
    all_back(curator, began, said, given)


@SCENES
async def test_workers_killed_under_it(curator: Curator, scene: Any) -> None:
    given = await scene(curator)
    curator = await curator.again(undo="slow_undo")
    said = await curator.question(given[0])
    began = (await curator.press(given[0], said["seen"]))["job"]["id"]
    for after in (0, 2):
        await until(curator, began, after)
        for worker in list(curator.client.app[SCHEDULER_KEY].workers.values()):
            worker.process.kill()
    await curator.idle()
    all_back(curator, began, said, given)


async def test_a_full_disk_half_way_pauses_it_and_the_rest_goes_once_there_is_room(
    curator: Curator,
) -> None:
    given = await a_move(curator)
    curator = await curator.again(undo="full_undo")
    said = await curator.question(given[0])
    began = (await curator.press(given[0], said["seen"]))["job"]["id"]
    await until(curator, began, 1)
    (curator.music / "full").touch()
    async with asyncio.timeout(30):
        while curator.jobs.state(began) != "paused":
            await asyncio.sleep(0.02)
    assert "no room" in (curator.jobs.get(began) or {})["params"]["why"]
    told = went(kept(curator, began))
    left = await curator.changes(2, curator.index(2)[0])
    assert len(told) + len(left) == 4 and not set(told) & {c["job"] for c in left}
    (curator.music / "full").unlink()
    await curator.ask(f"/api/jobs/{began}/resume", {})
    await curator.idle()
    all_back(curator, began, said, given)


async def test_clearing_the_records_meanwhile_leaves_it_all_it_needs(curator: Curator) -> None:
    given = await a_move(curator)
    curator = await curator.again(undo="slow_undo")
    said = await curator.question(given[0])
    began = (await curator.press(given[0], said["seen"]))["job"]["id"]
    await until(curator, began, 1)
    await curator.ask("/api/undo/clear", {})
    await curator.idle()
    all_back(curator, began, said, given)


async def test_a_later_write_whose_worker_dies_each_time_ends_it(curator: Curator) -> None:
    given = await a_move(curator)
    curator = await curator.again(undo="full_undo")
    said = await curator.question(given[0])
    (curator.music / "dies").touch()
    there = snapshot(curator.music)
    began = (await curator.press(given[0], said["seen"]))["job"]["id"]
    await curator.idle()
    [result] = curator.came(began).values()
    assert result["state"] == "not undone" and "also" not in result
    assert result["left"][0].startswith("“Look up lyrics” of ")
    assert "couldn’t be undone: The system stopped the curator three times" in result["left"][0]
    assert snapshot(curator.music) == there
    (curator.music / "dies").unlink()
    _, came = await curator.all_undone(given[0])
    assert without(came["tide"]) == UNDONE and snapshot(curator.music) == given[2]


@pytest.mark.parametrize("press", ["pause", "cancel"])
async def test_paused_or_cancelled_the_album_it_is_on_is_finished(
    curator: Curator, press: str
) -> None:
    """As of any job: and the next isn't begun, and asked again it does the rest."""
    move, before = await moved(curator, "tide", "ebb")
    for name in ("Tide", "Ebb"):
        await curator.write(2, f"Band/2001 - {name}", album={"genre": "Folk"})
        await curator.write(2, f"Band/2001 - {name}", rename=True)
    for name in ("Tide", "Ebb"):
        await curator.write(2, f"Band/2001 - {name}", album={"album": f"{name} II"})
    curator = await curator.again(undo="slow_undo")
    said = await curator.question(move)
    began = (await curator.press(move, said["seen"]))["job"]["id"]
    await until(curator, began, 1)
    await curator.ask(f"/api/jobs/{began}/{press}", {})
    async with asyncio.timeout(30):
        while curator.client.app[SCHEDULER_KEY].under_way:
            await asyncio.sleep(0.02)
    units = curator.jobs.results(began)
    assert [u["state"] for u in units] == ["done", "pending"]
    assert without(units[0]["result"]) == UNDONE and len(went(units[0]["result"])) == 2
    left = units[1]["subject"]
    assert len(await curator.changes(2, f"Band/2001 - {left.title()}")) == 3
    if press == "pause":
        await curator.ask(f"/api/jobs/{began}/resume", {})
        await curator.idle()
    else:
        _, came = await curator.all_undone(move)
        assert list(came) == [left]
    assert snapshot(curator.music) == before


# ── Nothing goes where the album itself can't ────────────────────────────────────


async def two_copies(c: Curator) -> tuple[int, Path, Path]:
    """Two albums copied, the first edited and renamed since, and given a cover."""
    old, new = c.music / "old", c.music / "new"
    for name in ("tide", "ebb"):
        album(old / name, name.title())
        (old / name / "booklet.pdf").write_bytes(b"%PDF made up")
    await c.up()
    await c.add("copy", "old", "new")
    job = await c.write(1, "tide", "ebb", album={"genre": "Folk"})
    await c.write(2, "tide", album={"comments": "mine"})
    await c.write(2, "tide", rename=True)
    await c.cover(2, "Band/2001 - Tide")
    return job, old, new


def gone(old: Path) -> str:
    (old / "tide").rename(old.parent.parent / "aside")
    return f"its original isn’t in {old / 'tide'} any more, so this copy is the only one. It stays."


def another(old: Path) -> str:
    """The same names and tags, and as much music, but not the same."""
    for path in (old / "tide").glob("*.flac"):
        data = bytearray(path.read_bytes())
        data[-40:-20] = bytes(20)
        path.write_bytes(data)
    return f"its original isn’t in {old / 'tide'} any more, so this copy is the only one. It stays."


def no_booklet(old: Path) -> str:
    (old / "tide" / "booklet.pdf").unlink()
    return "booklet.pdf is no longer in"


@pytest.mark.parametrize("lose", [gone, no_booklet])
async def test_a_copy_that_is_the_only_one_keeps_what_came_later(
    curator: Curator, lose: Any
) -> None:
    job, old, new = await two_copies(curator)
    there, why = snapshot(new), lose(old)
    answer = await curator.client.get(f"/api/jobs/{job}/undo", params={"folder": "tide"})
    refused = await answer.json()
    assert (answer.status, refused["error"]) == (409, "original") and why in refused["message"]
    seen = curator.client.app[APPLY_KEY].undo.seen()
    status, answer = await curator.asked(f"/api/jobs/{job}/undo", {"folder": "tide", "along": seen})
    assert (status, answer["error"]) == (409, "original") and why in answer["message"]
    # Of both: the question names it, and what came later to it isn't said to go.
    said = await curator.question(job)
    assert [s["title"] for s in said["stays"]] == ["Tide"] and why in said["stays"][0]["why"]
    assert (said["albums"], said["title"], said["later"]) == (1, "Ebb", [])
    # And so it does, also where its original is there again by then: none was named.
    began = await curator.press(job, said["seen"])
    assert began["stays"] == [{"folder": "tide", "why": said["stays"][0]["why"]}]
    await curator.idle()
    assert curator.came(began["job"]["id"]) == {"ebb": UNDONE}
    assert snapshot(new) == {f: s for f, s in there.items() if "Tide" in f}
    assert len(await curator.changes(2, "Band/2001 - Tide")) == 4


@pytest.mark.parametrize("lose", [gone, another, no_booklet])
async def test_what_is_lost_after_the_press_is_found_before_anything_is_undone(
    curator: Curator, lose: Any
) -> None:
    job, old, new = await two_copies(curator)
    curator = await curator.again(undo="slow_undo")
    said = await curator.question(job, "tide")
    began = (await curator.press(job, said["seen"], "tide"))["job"]["id"]
    there, why = snapshot(new), lose(old)
    await curator.idle()
    [result] = curator.came(began).values()
    assert result["state"] == "not undone" and why in result["left"][0]
    assert "also" not in result and snapshot(new) == there
    assert len(await curator.changes(2, "Band/2001 - Tide")) == 4


async def test_an_old_folder_that_is_another_albums_keeps_what_came_later(
    curator: Curator,
) -> None:
    move, _ = await moved(curator, "tide")
    at = "Band/2001 - Tide"
    await curator.write(2, at, album={"genre": "Folk"})
    await curator.write(2, at, album={"album": "High Tide"})
    await curator.write(2, at, rename=True)
    album(curator.music / "old" / "tide", "Neap")
    there = snapshot(curator.music)
    said = await curator.question(move, "tide")
    assert (said["albums"], said["title"], said["later"]) == (0, "High Tide", [])
    [stays] = said["stays"]
    assert stays["title"] == "High Tide" and "holds another album now: “Neap”" in stays["why"]
    body = {"folder": "tide", "along": said["seen"]}
    status, answer = await curator.asked(f"/api/jobs/{move}/undo", body)
    assert (status, answer["message"]) == (409, stays["why"])
    # Not remembered, as after a restart, it is found as its turn comes, and before anything goes.
    curator.client.app[APPLY_KEY].told.clear()
    began = (await curator.press(move, said["seen"], "tide"))["job"]["id"]
    await curator.idle()
    [result] = curator.came(began).values()
    assert result == {"state": "not undone", "left": [stays["why"]]}
    assert snapshot(curator.music) == there


# ── Nothing goes that wasn't named ───────────────────────────────────────────────


async def test_what_is_written_after_the_question_isnt_taken_along(curator: Curator) -> None:
    move, before = await moved(curator, "tide", "ebb")
    at = "Band/2001 - Tide"
    await curator.write(2, at, album={"genre": "Folk"})
    said = await curator.question(move, "tide")
    later = await curator.write(2, at, album={"comments": "mine"})
    there = snapshot(curator.music)
    status, answer = await curator.asked(
        f"/api/jobs/{move}/undo", {"folder": "tide", "along": said["seen"]}
    )
    assert (status, answer["error"], answer["message"]) == (409, "later", AGAIN)
    # Of both: that one stays, named, and the other goes.
    whole = await curator.press(move, said["seen"])
    assert whole["stays"] == [{"folder": "tide", "why": AGAIN}] and whole["later"] == 1
    await curator.idle()
    assert curator.came(whole["job"]["id"]) == {"ebb": UNDONE}
    now = snapshot(curator.music)
    assert {f: s for f, s in now.items() if "Tide" in f} == {
        f: s for f, s in there.items() if "Tide" in f
    }
    # Asked once more, it is named, and goes.
    said, came = await curator.all_undone(move, "tide")
    assert said["later"][0]["writes"][0]["job"] == later and len(went(came["tide"])) == 2
    assert snapshot(curator.music) == before


async def test_what_is_written_before_its_turn_comes_isnt_taken_along(curator: Curator) -> None:
    move, before = await moved(curator, "tide", "ebb")
    for name in ("Tide", "Ebb"):
        await curator.write(2, f"Band/2001 - {name}", album={"genre": "Folk"})
    curator = await curator.again(undo="slow_undo")
    said = await curator.question(move)
    began = (await curator.press(move, said["seen"]))["job"]["id"]
    _, last = [u["subject"] for u in curator.jobs.results(began)]
    await until(curator, began, 0)
    at = f"Band/2001 - {last.title()}"
    given = {"folders": [at], "album": {"comments": "mine"}, "write": True}
    await curator.ask("2/edit", given)
    await curator.idle()
    there = snapshot(curator.music / "new")
    result = curator.came(began)[last]
    assert result == {"state": "not undone", "left": [AGAIN]}
    assert len(await curator.changes(2, at)) == 3 and len(there) == 2
    _, came = await curator.all_undone(move)
    assert len(went(came[last])) == 2 and snapshot(curator.music) == before


async def test_an_older_write_that_was_not_named_is_not_taken_along(curator: Curator) -> None:
    """A Rename could go from under the edit after it, which was said to stay. Another album has
    come to the old folder and left it since, and now it couldn't: the edit is older than the
    question, and still wasn't named."""
    album(curator.music / "tide", "Tide")
    album(curator.music / "other", "Other")
    await curator.up()
    await curator.add()
    at = "Band/2001 - Tide"
    rename = await curator.write(1, "tide", rename=True)
    edit = await curator.write(1, at, album={"genre": "Folk"})
    said = await curator.question(rename)
    assert said["later"] == []
    (curator.music / "other").rename(curator.music / "tide")
    await curator.ask("1/scan", {})
    await curator.idle()
    await curator.write(1, "tide", rename=True)
    there = snapshot(curator.music)
    status, answer = await curator.asked(f"/api/jobs/{rename}/undo", {"along": said["seen"]})
    assert (status, answer.get("message")) == (409, AGAIN)
    assert snapshot(curator.music) == there
    assert [c["job"] for c in await curator.changes(1, at)] == [edit, rename]
    # Asked again it is named, and goes.
    said, came = await curator.all_undone(rename)
    assert named(said) == {"Tide": [edit]} and went(came["tide"]) == [edit]
    assert {"tide/1.flac", "tide/2.flac"} <= set(snapshot(curator.music))


# ── One that doesn't go ──────────────────────────────────────────────────────────


async def test_a_later_write_that_cant_go_ends_it_and_is_named(curator: Curator) -> None:
    """The Rename's old folder is another album's now: what came after it is undone and told,
    the copy and what came before the Rename stay."""
    job, old, new = await two_copies(curator)
    lyrics = await curator.lyrics(2, "Band/2001 - Tide")
    album(new / "tide", "Neap")
    await curator.ask("2/scan", {})
    await curator.idle()
    changes = await curator.changes(2, "Band/2001 - Tide")
    assert [c["what"] for c in changes] == ["lyrics", "covers", "rename", "edit", "copy"]
    said = await curator.question(job, "tide")
    began = (await curator.press(job, said["seen"], "tide"))["job"]["id"]
    await curator.idle()
    [result] = curator.came(began).values()
    assert result["state"] == "not undone" and went(result) == [lyrics, changes[1]["job"]]
    [why] = result["left"]
    today = datetime.now().astimezone()
    day = f"{today.day} {today:%B}"
    assert why.startswith(f"“Rename” of {day} couldn’t be undone: its old folder, tide, holds")
    left = await curator.changes(2, "Band/2001 - Tide")
    assert [c["what"] for c in left] == ["rename", "edit", "copy"]
    # The library is checked after it, though its album stayed.
    checks = [j for j in curator.jobs.all() if j["kind"] == "scan" and j["id"] > began]
    assert checks and curator.jobs.get(began)["also"] == 2  # type: ignore[index]
    # Once that album is elsewhere, the rest goes.
    (new / "tide").rename(new / "elsewhere")
    await curator.ask("2/scan", {})
    await curator.idle()
    said, came = await curator.all_undone(job, "tide")
    assert len(went(came["tide"])) == 2 and without(came["tide"]) == UNDONE
    assert {f.split("/")[0] for f in snapshot(new)} == {"ebb", "elsewhere"}
    assert snapshot(old) and curator.index(2) == ["ebb", "elsewhere"]


async def test_a_file_the_user_changed_since_is_left_and_stops_nothing(curator: Curator) -> None:
    """The later write's record of it is given up, so nothing of that write is in the way."""
    move, before = await moved(curator, "tide")
    at = "Band/2001 - Tide"
    lyrics = await curator.lyrics(2, at)
    edit = await curator.write(2, at, album={"genre": "Folk"})
    path = curator.music / "new" / at / "02 Song 2.flac"
    media = MediaFile(str(path))
    media.comments = "by another program"
    media.save()
    await curator.ask("2/scan", {})
    await curator.idle()
    _, came = await curator.all_undone(move)
    result = came["tide"]
    assert went(result) == [edit, lyrics] and result["left"] == []
    # What of them couldn't go back is told with the album.
    said = [("02 Song 2.flac changed since" in x, x.split("”")[0]) for x in result["said"]]
    assert said == [(True, "“Edit"), (True, "“Look up lyrics")]
    now = snapshot(curator.music)
    assert now["old/tide/1.flac"] == before["old/tide/1.flac"]
    back = curator.music / "old" / "tide" / "2.flac"
    assert MediaFile(str(back)).comments == "by another program"


async def test_a_write_that_isnt_done_with_the_album_yet(curator: Curator) -> None:
    """Paused half way through it, its job would write the album again once it goes on."""
    move, _ = await moved(curator, "tide")
    at = "Band/2001 - Tide"
    edit = await curator.write(2, at, album={"genre": "Folk"})
    conn = curator.jobs.conn
    conn.execute("UPDATE units SET state = 'pending', result = NULL WHERE job_id = ?", (edit,))
    curator.jobs.set_state(edit, "paused")
    said = await curator.question(move)
    assert said["albums"] == 0 and "isn’t done with it yet" in said["stays"][0]["why"]
    there = snapshot(curator.music)
    curator.client.app[APPLY_KEY].told.clear()
    began = (await curator.press(move, said["seen"]))["job"]["id"]
    async with asyncio.timeout(30):
        while curator.jobs.state(began) != "finished":
            await asyncio.sleep(0.02)
    assert curator.came(began)["tide"] == {
        "state": "not undone",
        "left": [said["stays"][0]["why"]],
    }
    assert snapshot(curator.music) == there


# ── Others on the same album ─────────────────────────────────────────────────────


async def test_no_other_job_comes_to_the_album_between_the_steps(curator: Curator) -> None:
    """In none of the folders it goes back through; and one asked for meanwhile finds it there, or
    says it is gone."""
    move, before = await moved(curator, "tide")
    at, then = "Band/2001 - Tide", "Band/2001 - High Tide"
    await curator.write(2, at, album={"album": "High Tide"})
    await curator.write(2, at, rename=True)
    await curator.write(2, then, album={"genre": "Folk"})
    curator = await curator.again(undo="slow_undo")
    said = await curator.question(move)
    began = (await curator.press(move, said["seen"]))["job"]["id"]
    await until(curator, began, 0)
    scheduler = curator.client.app[SCHEDULER_KEY]
    places = {("2", at), ("2", then), ("1", "tide")}
    # An edit by hand of it is refused: the album will have another folder.
    typed = {"folders": [then], "album": {"comments": "mine"}, "write": True}
    status, answer = await curator.asked("2/edit", typed)
    assert status == 409 and "an Undo of this album is under way" in answer["message"], answer
    cover = await curator.client.post(
        "/api/uploads", data=picture(80, "red"), headers={"Content-Type": "image/jpeg"}
    )
    upload = (await cover.json())["upload"]
    await curator.ask("2/album/art/write", {"folder": then, "upload": upload})
    while curator.jobs.live_one(began):
        assert not scheduler.on or {p for p in places if scheduler.on.get(p) == began} == places
        await asyncio.sleep(0.01)
    await curator.idle()
    [result] = curator.came(began).values()
    assert without(result) == UNDONE and snapshot(curator.music) == before


async def test_an_edit_behind_an_undo_that_takes_a_rename_back_is_refused(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It would look for the album in a folder that it hasn't any more by then."""
    for name in ("tide", "ebb"):
        album(curator.music / name, name.title())
    await curator.up()
    await curator.add()
    use = await curator.use("tide")
    await curator.write(1, "tide", "ebb", rename=True)
    said = await curator.question(use)
    pausing(curator, monkeypatch)
    await curator.press(use, said["seen"])
    [at] = [f for f in curator.index(1) if f.lower().endswith("tide")]
    typed = {"album": {"comments": "mine"}, "write": True}
    status, answer = await curator.asked("1/edit", {"folders": [at], **typed})
    assert status == 409 and "an Undo of this album is under way" in answer["message"]
    assert (await curator.asked("1/edit", {"folders": ["Band/2001 - Ebb"], **typed}))[0] == 202


async def test_two_undos_that_want_each_others_album_both_end(curator: Curator) -> None:
    """Each has an album with a track in the other's folder."""
    for n in (1, 2):
        song(curator.music / "Lacks" / f"{n}.mp3", f"l{n}", "Lacks", n)
    song(curator.music / "Guest" / "y own.mp3", "own", "Guest", mb_albumid="rel-Guest")
    song(curator.music / "Guest" / "z.mp3", "l3", "Lacks", 3, mb_albumid="rel-Guest")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    first = await curator.use("Guest")
    use = await curator.use("Lacks")
    edit = await curator.write(1, "Guest", "Lacks", album={"comments": "mine"})
    curator = await curator.again(undo="slow_undo")
    asked = [(use, await curator.question(use)), (first, await curator.question(first))]
    jobs = [(await curator.press(job, said["seen"]))["job"]["id"] for job, said in asked]
    # Side by side, as on two queues: of one library they come one after the other.
    curator.jobs.conn.execute("UPDATE jobs SET library = '1:other' WHERE id = ?", (jobs[1],))
    await curator.idle()
    told = [curator.came(job) for job in jobs]
    assert all(r["state"] in ("undone", "not undone") for came in told for r in came.values())
    for job in (edit, use, first):
        if curator.client.app[APPLY_KEY].undo.folders(job):
            await curator.all_undone(job)
    assert snapshot(curator.music) == before


async def test_a_folder_that_goes_away_between_the_steps_is_waited_for(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The write undone is in the folder music came from, what came later in the library, whose
    folder isn't there."""
    monkeypatch.setattr(jobs_module, "LOOK_AGAIN", 0.2)
    album(curator.music / "old" / "tide", "Tide")
    await curator.up()
    await curator.add("move", "old", "new")
    before = snapshot(curator.music)
    there = await curator.write(1, "tide", album={"comments": "mine"})
    await curator.ask("1/move", {})
    await curator.idle()
    move = curator.last()
    [at] = curator.index(2)
    edit = await curator.write(2, at, album={"genre": "Folk"})
    said = await curator.question(there)
    assert [w["job"] for w in said["later"][0]["writes"]] == [edit, move]
    (curator.music / "new").rename(curator.base / "away")
    began = (await curator.press(there, said["seen"]))["job"]["id"]
    scheduler = curator.client.app[SCHEDULER_KEY]
    async with asyncio.timeout(30):
        while began not in scheduler.away:
            await asyncio.sleep(0.02)
            assert curator.jobs.live_one(began), curator.came(began)
    assert "isn’t there" in scheduler.away[began]
    await asyncio.sleep(0.5)
    assert curator.jobs.state(began) == "running" and "also" not in kept(curator, began)
    (curator.base / "away").rename(curator.music / "new")
    await curator.idle()
    assert went(curator.came(began)["tide"]) == [edit, move]
    assert snapshot(curator.music) == before


# ── What is asked, and who is told ───────────────────────────────────────────────


async def test_an_undo_asked_for_while_the_job_runs_takes_later_writes_along(
    curator: Curator,
) -> None:
    """It is kept for the job with what the question named, and begun once the job has stopped."""
    for name in ("tide", "ebb"):
        album(curator.music / name, name.title())
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    use = await curator.use("Tide" if (curator.music / "Tide").exists() else "tide", "ebb")
    edit = await curator.write(1, "tide", album={"genre": "Folk"})
    # As if it had more to do.
    conn = curator.jobs.conn
    conn.execute(
        "INSERT INTO units (job_id, seq, subject, state) VALUES (?, 9, 'not there', 'pending')",
        (use,),
    )
    curator.jobs.set_state(use, "paused")
    said = await curator.question(use)
    assert said["albums"] == 2 and named(said) == {"tide": [edit]}
    service = curator.client.app[APPLY_KEY]
    asked = service.told[use, None, None, said["seen"]].kept()
    for kept in ({"all": True, "along": asked}, {"items": [{"folder": "tide", "along": asked}]}):
        curator.jobs.keep_undo(use, kept)
        assert edit in service.busy()
    curator.jobs.keep_undo(use, None)
    assert edit not in service.busy()
    answer = await curator.press(use, said["seen"])
    assert answer["job"]["id"] == use and "along" not in json.dumps(answer["job"]["undoing"])
    async with asyncio.timeout(30):
        while not [j for j in curator.jobs.all() if j["kind"] == "undo"]:
            await asyncio.sleep(0.02)
    await curator.idle()
    came = curator.came(curator.last("undo"))
    assert went(came["tide"]) == [edit] and without(came["tide"]) == UNDONE
    assert came["ebb"] == UNDONE and snapshot(curator.music) == before


async def test_what_is_asked_badly_or_of_nothing(curator: Curator) -> None:
    move, _ = await moved(curator, "tide")

    async def asked(job: int, **params: str) -> tuple[int, dict[str, Any]]:
        answer = await curator.client.get(f"/api/jobs/{job}/undo", params=params)
        return answer.status, dict(await answer.json())

    assert (await asked(999))[0] == 404
    scan = next(j["id"] for j in curator.jobs.all() if j["kind"] == "scan")
    assert (await asked(scan))[0] == 404
    for bad in (
        {"library": "2", "album": "tide"},
        {"folder": "tide", "album": "tide"},
        {"folder": "tide", "library": "two", "album": "tide"},
        {"folder": "tide", "library": "2"},
    ):
        assert (await asked(move, **bad))[0] == 422, bad
    status, answer = await asked(move, folder="not there")
    assert (status, answer["error"]) == (409, "nothing")
    for along in (-1, True):
        status, answer = await curator.asked(f"/api/jobs/{move}/undo", {"along": along})
        assert (status, answer["error"]) == (422, "along")
    await curator.all_undone(move)
    status, answer = await asked(move)
    assert (status, answer["error"]) == (409, "nothing")
    refused = await curator.asked(f"/api/jobs/{move}/undo", {"along": 1})
    assert refused == (409, answer)


async def test_a_number_from_the_future_lets_nothing_later_through(curator: Curator) -> None:
    move, _ = await moved(curator, "tide", "ebb")
    at = "Band/2001 - Tide"
    await curator.write(2, at, album={"genre": "Folk"})
    curator = await curator.again(undo="slow_undo")
    began = (await curator.press(move, 10**12))["job"]["id"]
    assert curator.jobs.along(began) == curator.client.app[APPLY_KEY].undo.seen()
    await curator.idle()


@pytest.mark.parametrize("stops", [1, 2])
async def test_a_number_is_given_once_over_a_restart_too(curator: Curator, stops: int) -> None:
    """The records there were as the question was asked are forgotten since, and an edit of after
    the restart had their numbers: it was undone, and was never named."""
    move, _ = await moved(curator, "tide")
    at = "Band/2001 - Tide"
    edits = [await curator.write(2, at, album={"genre": g}) for g in ("Folk", "Jazz")]
    asked = (await curator.question(move))["seen"]
    for job in reversed(edits):
        await curator.undo(job)
    async with asyncio.timeout(10):
        while curator.client.app[APPLY_KEY].undo.seen() >= asked:
            await asyncio.sleep(0.02)
    curator = await curator.again()
    await curator.write(2, at, album={"genre": "Blues"})
    if stops > 1:
        curator = await curator.again()
    there = snapshot(curator.music)
    refused = await curator.asked(f"/api/jobs/{move}/undo", {"along": asked})
    assert (refused[0], refused[1]["message"]) == (409, apply.AGAIN_SINCE)
    assert snapshot(curator.music) == there and curator.client.app[APPLY_KEY].undo.seen() > asked


async def test_what_went_along_counts_as_put_back(curator: Curator) -> None:
    move, _ = await moved(curator, "tide", "ebb")
    edit = await curator.write(2, "Band/2001 - Tide", "Band/2001 - Ebb", album={"genre": "Folk"})
    assert curator.jobs.taken_back(edit) == set()
    await curator.all_undone(move, "tide")
    assert curator.jobs.taken_back(edit) == {"Band/2001 - Tide"}
    assert curator.jobs.taken_back(move) == {"tide"}
    assert curator.client.app[APPLY_KEY].undo.folders(edit) == ["Band/2001 - Ebb"]


def pausing(curator: Curator, monkeypatch: pytest.MonkeyPatch) -> None:
    """Undos asked for from here on are paused before they begin."""
    real = curator.jobs.add

    def add(library: str, kind: str, *more: Any) -> int:
        job = real(library, kind, *more)
        if kind == "undo":
            curator.jobs.set_state(job, "paused")
        return job

    monkeypatch.setattr(curator.jobs, "add", add)


@pytest.mark.parametrize("when", ["before the press", "before its turn"])
async def test_a_write_that_grew_after_the_question_isnt_taken_along(
    curator: Curator, when: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Named, but its job was still at it: what it wrote then wasn't there to be named."""
    move, _ = await moved(curator, "tide")
    edit = await curator.write(2, "Band/2001 - Tide", album={"genre": "Folk"})
    said = await curator.question(move)
    assert named(said) == {"Tide": [edit]}
    began = 0
    if when == "before its turn":
        pausing(curator, monkeypatch)
        began = (await curator.press(move, said["seen"]))["job"]["id"]
    conn = curator.jobs.conn
    conn.execute(
        "UPDATE undo SET id = (SELECT MAX(id) + 1 FROM undo) WHERE id ="
        " (SELECT MAX(id) FROM undo WHERE job_id = ?)",
        (edit,),
    )
    there = snapshot(curator.music)
    if began:
        await curator.ask(f"/api/jobs/{began}/resume", {})
        await curator.idle()
        assert curator.came(began) == {"tide": {"state": "not undone", "left": [AGAIN]}}
    else:
        status, answer = await curator.asked(f"/api/jobs/{move}/undo", {"along": said["seen"]})
        assert (status, answer["message"]) == (409, AGAIN)
    assert snapshot(curator.music) == there


async def test_of_a_folder_taken_apart_the_album_written_to_again_stays(curator: Curator) -> None:
    for name in ("a1", "a2", "b1", "b2"):
        song(curator.music / "Mixed" / f"{name}.mp3", name, "Old")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    use = await curator.use("Mixed")
    rename = await curator.write(1, "Mixed", rename=True)
    ayr, bute = "Band/2001 - Ayr", "Band/2001 - Bute"
    edits = [await curator.write(1, at, album={"genre": "Folk"}) for at in (ayr, bute)]
    said = await curator.question(rename)
    assert named(said) == {"Ayr": [edits[0]], "Bute": [edits[1]]}
    last = await curator.write(1, bute, album={"comments": "mine"})
    answer = await curator.press(rename, said["seen"])
    assert answer["stays"] == [{"folder": bute, "why": AGAIN}]
    await curator.idle()
    assert went(curator.came(answer["job"]["id"])["Mixed"]) == [edits[0]]
    assert len([j for j in curator.jobs.all() if j["kind"] == "undo"]) == 1
    assert {"Mixed/a1.mp3", "Mixed/a2.mp3"} <= set(snapshot(curator.music))
    assert [c["job"] for c in await curator.changes(1, bute)] == [last, edits[1], rename, use]
    _, came = await curator.all_undone(rename)
    assert went(came["Mixed"]) == [last, edits[1]]
    await curator.all_undone(use)
    assert snapshot(curator.music) == before


async def test_pressed_twice_it_is_one_undo_with_all_that_was_named(curator: Curator) -> None:
    move, before = await moved(curator, "tide", "ebb")
    curator = await curator.again(undo="slow_undo")
    first = await curator.question(move)
    # Behind another, so that it waits.
    busy = curator.jobs.add("1:you", "undo", ["ebb"], {"library": 1, "of": move, "albums": 1})
    one = await curator.press(move, first["seen"], "tide")
    edit = await curator.write_only(2, "Band/2001 - Tide", album={"genre": "Folk"})
    second = await curator.question(move, "tide")
    two = await curator.press(move, second["seen"], "tide")
    assert one["job"]["id"] == two["job"]["id"] != busy
    await curator.idle()
    [result] = curator.came(one["job"]["id"]).values()
    assert went(result) == [edit] and without(result) == UNDONE
    assert snapshot(curator.music) == before


def test_two_thousand_albums_are_asked_about_in_seconds(tmp_path: Path) -> None:
    """Each copied, and written to three times since."""
    conn = open_database(tmp_path / "curator.db")
    libraries, jobs, undo = Libraries(conn), jobs_module.Jobs(conn), UndoStore(conn, tmp_path / "i")
    (tmp_path / "new").mkdir()
    libraries.add(tmp_path / "new", "inplace", None, ["lyrion"])
    libraries.add(tmp_path / "old", "copy", tmp_path / "new", ["lyrion"])
    conn.execute("UPDATE libraries SET source_for = 1 WHERE id = 2")
    service = ApplyService(Proposals(conn), libraries, jobs, undo)
    folders = [f"Band/{n}" for n in range(2000)]
    writes = []
    with whole(conn):
        for library, what in ((2, "copy"), (1, "edit"), (1, "lyrics"), (1, "covers")):
            given = {"library": library, "what": [what]}
            writes.append(number := jobs.add(str(library), "apply", folders, given))
            mode = {"mode": "copy", "into": 1} if what == "copy" else {"mode": "inplace"}
            result = {"state": "applied", **mode, "what": what, "wrote": [what]}
            conn.executemany(
                "UPDATE units SET state = 'done', result = ? WHERE job_id = ? AND subject = ?",
                [(json.dumps({**result, "to": f}), number, f) for f in folders],
            )
            jobs.set_state(number, "finished")
            for at, track in itertools.product(folders, range(4)):
                here, old = f"{tmp_path}/new/{at}/{track}.flac", f"{tmp_path}/old/{at}/{track}.flac"
                record = {"job": number, "library": library, "folder": at, "path_after": here}
                if what == "copy":
                    record |= {"action": "copy", "detail": {"of": old}}
                else:
                    record |= {"action": "tags", "path_before": here}
                undo._added(record, "written")
    of = jobs.get(writes[0])
    assert of is not None
    began = time.monotonic()
    said = apply._question(service, of, None, None)
    assert time.monotonic() - began < 15
    assert (said["files"], len(said["later"]), said["more"]) == (8000, 200, 1800)
    assert [w["job"] for w in said["later"][0]["writes"]] == writes[:0:-1]


async def test_what_was_not_named_at_its_turn_is_not_taken_along(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As above, with the other album there only once the Undo was asked for, and waited."""
    album(curator.music / "tide", "Tide")
    album(curator.music / "other", "Other")
    await curator.up()
    await curator.add()
    at = "Band/2001 - Tide"
    rename = await curator.write(1, "tide", rename=True)
    edit = await curator.write(1, at, album={"genre": "Folk"})
    said = await curator.question(rename)
    pausing(curator, monkeypatch)
    began = (await curator.press(rename, said["seen"]))["job"]["id"]
    (curator.music / "other").rename(curator.music / "tide")
    await curator.ask("1/scan", {})
    await curator.idle()
    await curator.write(1, "tide", rename=True)
    there = snapshot(curator.music)
    await curator.ask(f"/api/jobs/{began}/resume", {})
    await curator.idle()
    assert curator.came(began) == {"tide": {"state": "not undone", "left": [AGAIN]}}
    assert snapshot(curator.music) == there
    assert [c["job"] for c in await curator.changes(1, at)] == [edit, rename]


async def test_a_cover_alone_in_the_folder_an_album_had_goes_too(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Saved beside the tracks, which had it already, so that no track says so; and the album
    was renamed after it."""
    away, before = await copied(aiohttp_client, tmp_path, "copy")
    [entry] = await changes(away, ALBUMS["A"])

    async def done(path: str, body: dict[str, Any]) -> int:
        answer = await away.client.post(f"/api/libraries/{away.home}/{path}", json=body)
        assert answer.status < 300, await answer.json()
        await idle(away.client)
        every = away.client.app[APPLY_KEY].jobs.all()
        return max(int(j["id"]) for j in every if j["kind"] == "apply")

    async def cover() -> int:
        answer = await away.client.post(
            "/api/uploads", data=picture(80, "red"), headers={"Content-Type": "image/jpeg"}
        )
        upload = (await answer.json())["upload"]
        return await done("album/art/write", {"folder": ALBUMS["A"], "upload": upload})

    first = await cover()
    (away.new / ALBUMS["A"] / "cover.jpg").unlink()
    alone = await cover()
    given = {"folders": [ALBUMS["A"]], "album": {"album": "Whole Again"}, "write": True}
    edit = await done("edit", given)
    rename = await done("edit", {"folders": [ALBUMS["A"]], "album": {}, "rename": True})
    said, result = await along(away, entry["job"], "Duo/2001 - Whole Again")
    assert [w["job"] for w in said["later"][0]["writes"]] == [rename, edit, alone, first]
    assert went(result) == [rename, edit, alone, first] and result["state"] == "undone"
    assert not any(f.startswith("Duo/") for f in files(away))
    _, result = await along(away, entry["job"])
    assert away.on_disk() == before and files(away) == {}
    assert away.client.app[APPLY_KEY].undo.space()["albums"] == 0


async def test_an_album_another_job_has_isnt_waited_for_with_its_own_held(
    curator: Curator,
) -> None:
    """Two that each held what the other waits for stood still for ever: the unit lets go of all
    it holds, and is taken up again."""
    await curator.up()
    scheduler = curator.client.app[SCHEDULER_KEY]
    job = {"id": 7, "library": "1:you", "kind": "undo", "params": {"of": 999, "library": 1}}
    step = Step(job, "tide")
    hooks = replace(scheduler.hooks["undo"], first=lambda *_: step)
    scheduler.hooks = {**scheduler.hooks, "undo": hooks}
    scheduler.on["1", "tide"] = 8
    with pytest.raises(Taken):
        async with asyncio.timeout(5):
            await scheduler._first("1:you", 7, job, "ebb", scheduler._worker)
    assert scheduler.on == {("1", "tide"): 8}


def test_what_went_along_is_told_though_the_album_itself_failed(tmp_path: Path) -> None:
    jobs = jobs_module.Jobs(open_database(tmp_path / "curator.db"))
    undo = jobs.add("1:you", "undo", ["tide", "ebb"], {"library": 1, "of": 1, "along": 5})
    jobs.may_go_first(undo, {"tide": [[2, "tide", None], [3, "tide", None]]}, 7)
    assert jobs.along(undo) == 7 and jobs.kept_with(undo, 1) == {}
    edit, lyrics = ({"job": n, "library": 1, "folder": "tide"} for n in (2, 3))
    jobs.begins_first(undo, 0, lyrics)
    assert jobs.undoing_first() == {3}
    jobs.went_first(undo, 0, lyrics)
    jobs.went_first(undo, 0, edit, ["“Edit” of 1 January: 1.flac stays."])
    jobs.went_first(undo, 0, edit)  # once more, as after a stop
    jobs.unit_finished(undo, 0, "failed", "The worker stopped.")
    jobs.unit_finished(undo, 1, "done", {"state": "undone", "left": []})
    first, second = jobs.results(undo)
    assert (first["state"], first["error"]) == ("failed", "The worker stopped.")
    assert first["result"] == {
        "also": [lyrics, edit],
        "said": ["“Edit” of 1 January: 1.flac stays."],
    }
    assert second["result"] == {"state": "undone", "left": []}
    assert jobs.taken_back(3) == {"tide"} and jobs.taken_back(1) == {"ebb"}
    assert (jobs.get(undo) or {})["also"] == 2 and jobs.undoing_first() == set()
