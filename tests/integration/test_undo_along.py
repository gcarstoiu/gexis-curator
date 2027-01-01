# SPDX-License-Identifier: GPL-3.0-or-later
"""An Undo that takes back what was done to an album later too, as the question before it named
it: every file is what it was before the write that is undone, nothing goes that wasn't named,
and nothing at all where the album itself can't go."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
import world_for_tests
from copies_for_tests import picture
from loose_for_tests import Away, begun, idle, single
from test_every_action import OLD, left_behind
from test_one_undo import ALBUMS, MODES, WHOLE, beside, changes, copied, files, folders, source
from test_undo import UNDONE, ClientMaker, album, snapshot, song
from test_undo import Curator as Plain

from gexis_curator import jobs as jobs_module
from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.apply import APPLY_KEY
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY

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
        "Write edits",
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
    each = ["Rename", "Write edits"]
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


async def test_only_the_album_of_a_song_goes_back_into_its_mixed_folder(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """One song of a mixed folder was edited before the folder was sorted out: its Undo takes
    back that song's album alone, not the other two."""
    away = await begun(aiohttp_client, tmp_path, "inplace")
    before = files(away)
    given = {"folders": ["Many"], "album": {}, "tracks": {"3.mp3": {"lyrics": "mine"}}}
    answer = await away.client.post("/api/libraries/1/edit", json={**given, "write": True})
    assert answer.status == 202, await answer.json()
    await idle(away.client)
    jobs = away.client.app[APPLY_KEY].jobs
    edit = max(j["id"] for j in jobs.all() if j["kind"] == "apply")
    assert files(away) != before
    await away.client.post("/api/libraries/1/match", json={"folders": ["Many"]})
    await idle(away.client)
    job = await away.went(albums=WHOLE, singles=single("albums", 3, 4))
    stand = beside(files(away), ALBUMS["A"], ALBUMS["C"])
    said, result = await along(away, edit)
    assert [(a["title"], [w["job"] for w in a["writes"]]) for a in said["later"]] == [
        ("Album 3", [job])
    ]
    assert without(result) == UNDONE
    assert result["also"] == [
        {
            "job": job,
            "library": 1,
            "folder": "Many",
            "album": {"library": 1, "folder": ALBUMS["B"]},
        }
    ]
    now = files(away)
    assert beside(now, ALBUMS["A"], ALBUMS["C"]) == stand
    assert now["Many/3.mp3"] == before["Many/3.mp3"]
    assert {f for f in now if f.startswith("Many/")} == {"Many/3.mp3", "Many/5.mp3"}
