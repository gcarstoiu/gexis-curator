# SPDX-License-Identifier: GPL-3.0-or-later
"""Undo as the screens ask for it (the review of release candidate 31): which writes an album
lists, what is refused and why, and that nothing is lost whatever comes in between."""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import shutil
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from copies_for_tests import picture
from mediafile import MediaFile

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.apply import APPLY_KEY, ApplyService
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.library import SERVICE_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
PASSWORD = "a fairly long test passphrase"
HOSTS = ("musicbrainz.org", "coverartarchive.org")


async def never_breached(_password: str) -> bool:
    return False


def song(path: Path, title: str, album: str, track: int = 1, **tags: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SILENCE / f"silence{path.suffix}", path)
    media = MediaFile(str(path))
    media.title, media.album, media.track, media.year = title, album, track, 2001
    media.artist = media.albumartist = "Band"
    for field, value in tags.items():
        setattr(media, field, value)
    media.save()


def album(folder: Path, title: str, kind: str = "flac", tracks: int = 2, **tags: Any) -> None:
    for n in range(1, tracks + 1):
        release = {"mb_albumid": f"rel-{title}"}
        song(folder / f"{n}.{kind}", f"Song {n}", title, n, **{**release, **tags})


def snapshot(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


class Curator:
    """The service over made-up music; one or two libraries, asked as the screens do."""

    def __init__(self, maker: ClientMaker, tmp_path: Path) -> None:
        self.maker, self.base = maker, tmp_path
        self.music = tmp_path / "music"
        self.music.mkdir(exist_ok=True)

    async def up(self, first: bool = True, **kinds: str) -> Curator:
        (self.base / "config").mkdir(exist_ok=True)
        config = Config(8484, self.base / "config", self.base / "no-ui", folders=(self.music,))
        given = {"match": "undos_for_tests:match"}
        given |= {k: f"undos_for_tests:{v}" for k, v in kinds.items()}
        self.client = await self.maker(
            create_app(
                config,
                cost=Scrypt(n=2**10),
                breach_check=never_breached,
                kinds={**jobs.KINDS, **given},
                intervals=dict.fromkeys(HOSTS, 0.0),
            )
        )
        if first:
            await self.ask("/api/setup", {"password": PASSWORD, "again": PASSWORD})
        else:
            await self.ask("/api/login", {"password": PASSWORD})
        return self

    async def asked(self, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
        address = path if path.startswith("/api") else f"/api/libraries/{path}"
        response = await (
            self.client.get(address) if body is None else self.client.post(address, json=body)
        )
        return response.status, await response.json()

    async def ask(self, path: str, body: dict[str, Any] | None = None) -> Any:
        status, data = await self.asked(path, body)
        assert status < 300, (path, status, data)
        return data

    async def add(self, mode: str = "inplace", old: str = "", new: str = "") -> None:
        if new:
            (self.music / new).mkdir(exist_ok=True)
        await self.ask(
            "/api/libraries",
            {
                "folder": str(self.music / old),
                "mode": mode,
                "copy_to": str(self.music / new) if new else None,
                "players": ["lyrion"],
                "load": "load",
            },
        )
        await self.idle()

    async def idle(self) -> None:
        for _ in range(1200):
            if not self.jobs.runnable():
                await asyncio.sleep(0.06)
                if not self.jobs.runnable():
                    return
            await asyncio.sleep(0.03)
        raise TimeoutError

    @property
    def jobs(self) -> jobs.Jobs:
        return self.client.app[JOBS_KEY]

    def last(self, kind: str = "apply") -> int:
        return max(int(j["id"]) for j in self.jobs.all() if j["kind"] == kind)

    async def write(self, library: int, *folders: str, **body: Any) -> int:
        """An edit written at once; with rename or place, that."""
        given = {"folders": list(folders), "album": {}, **body}
        if "rename" not in body:
            given["write"] = True
        await self.ask(f"{library}/edit", given)
        await self.idle()
        return self.last()

    async def use(self, *folders: str) -> int:
        await self.ask("1/match", {"folders": list(folders)})
        await self.idle()
        rows = (await self.ask("1/matches"))["rows"]
        ids = [r["proposal"] for r in rows if r["folder"] in folders]
        await self.ask("1/use", {"proposals": ids})
        await self.idle()
        return self.last()

    async def undo(self, job: int, folder: str | None = None) -> dict[str, Any]:
        """What each album of it came to, once it has ended."""
        given = {} if folder is None else {"folder": folder}
        data = await self.ask(f"/api/jobs/{job}/undo", given)
        await self.idle()
        return self.came(data["job"]["id"])

    def came(self, job: int) -> dict[str, Any]:
        return {u["subject"]: u["result"] or u["error"] for u in self.jobs.results(job)}

    async def changes(self, library: int, folder: str) -> list[dict[str, Any]]:
        answer = await self.client.get(
            f"/api/libraries/{library}/album/changes", params={"folder": folder}
        )
        assert answer.status == 200
        changes: list[dict[str, Any]] = (await answer.json())["changes"]
        return changes

    def states(self, library: int) -> dict[str, str]:
        return self.client.app[APPLY_KEY].proposals.states(library)

    def index(self, library: int) -> list[str]:
        return self.client.app[SERVICE_KEY].libraries.folders(library)


@pytest.fixture
def curator(aiohttp_client: ClientMaker, tmp_path: Path) -> Curator:
    return Curator(aiohttp_client, tmp_path)


UNDONE = {"state": "undone", "left": []}


# ── A copy (decision 0092) ───────────────────────────────────────────────────────


async def test_undo_never_deletes_the_only_copy(curator: Curator) -> None:
    old, new = curator.music / "old", curator.music / "new"
    album(old / "Band" / "tide", "Tide")
    album(old / "Band" / "ebb", "Ebb")
    await curator.up()
    await curator.add("copy", "old", "new")
    # With an edit by hand: it was called that, and the question said nothing of a copy.
    job = await curator.write(1, "Band/tide", "Band/ebb", album={"genre": "Folk"})
    [change] = await curator.changes(2, "Band/tide")
    assert (change["what"], change["wrote"], change["folder"]) == ("copy", ["copy"], "Band/tide")
    assert change["copy"] == {"files": 2, "from": str(old / "Band" / "tide")}
    # Listed for the album it was copied from too.
    assert [c["job"] for c in await curator.changes(1, "Band/tide")] == [job]
    before = snapshot(new)
    (old / "Band" / "tide").rename(curator.base / "aside")
    status, answer = await curator.asked(f"/api/jobs/{job}/undo", {"folder": "Band/tide"})
    assert (status, answer["error"]) == (409, "original")
    why = (
        f"its original isn’t in {old / 'Band' / 'tide'} any more, so this copy is the only one. "
        "It stays."
    )
    assert answer["message"] == why
    # Of all of them, those whose original is there go.
    assert await curator.undo(job) == {
        "Band/ebb": UNDONE,
        "Band/tide": {"state": "not undone", "left": [why]},
    }
    assert snapshot(new) == {k: v for k, v in before.items() if "/tide/" in k}
    assert [c["job"] for c in await curator.changes(2, "Band/tide")] == [job]
    old.rename(curator.base / "unmounted")
    status, answer = await curator.asked(f"/api/jobs/{job}/undo", {"folder": "Band/tide"})
    assert (status, answer["message"]) == (
        409,
        f"{old} isn’t there now, so the curator can’t tell whether the original is still in it. "
        "The copy stays.",
    )
    (curator.base / "unmounted").rename(old)
    (curator.base / "aside").rename(old / "Band" / "tide")
    assert await curator.undo(job, "Band/tide") == {"Band/tide": UNDONE}
    assert snapshot(new) == {} and curator.index(2) == []


async def test_a_copied_album_of_disc_folders_is_known_as_a_whole(curator: Curator) -> None:
    old, new = curator.music / "old", curator.music / "new"
    for disc in (1, 2):
        album(old / "Band/Set" / f"CD{disc}", "Set", disc=disc)
        (old / "Band/Set" / f"CD{disc}" / "cover.jpg").write_bytes(picture(40 + disc))
    (old / "Band/Set/log.txt").write_text("rip")
    await curator.up()
    await curator.add("copy", "old", "new")
    copy = await curator.write(1, "Band/Set", album={"genre": "Folk"})
    result = curator.came(copy)["Band/Set"]
    assert (result["state"], result["to"]) == ("applied", "Band/Set")
    assert set(snapshot(new)) == set(snapshot(old))
    assert [c["what"] for c in await curator.changes(2, "Band/Set")] == ["copy"]
    assert curator.states(2) == {"Band/Set": "applied"}
    before = snapshot(new)
    rename = await curator.write(2, "Band/Set", rename=True)
    assert "Band/2001 - Set/1-01 Song 1.flac" in snapshot(new)
    # The rename first; and then the copy is found where it was put.
    status, answer = await curator.asked(f"/api/jobs/{copy}/undo", {"folder": "Band/Set"})
    assert (status, answer["error"]) == (409, "later")
    assert await curator.undo(rename) == {"Band/Set": UNDONE}
    assert snapshot(new) == before
    assert await curator.undo(copy) == {"Band/Set": UNDONE}
    assert snapshot(new) == {} and curator.states(2) == {}


async def test_a_copy_that_isnt_found_is_said_to_be_gone(curator: Curator) -> None:
    old, new = curator.music / "old", curator.music / "new"
    album(old / "tide", "Tide")
    album(old / "ebb", "Ebb")
    await curator.up()
    await curator.add("copy", "old", "new")
    job = await curator.write(1, "tide", "ebb", album={"genre": "Folk"})
    shutil.rmtree(new / "tide")
    assert await curator.undo(job, "tide") == {
        "tide": {
            "state": "not undone",
            "left": ["its copy isn’t in tide any more: it was deleted or moved since."],
        }
    }
    assert await curator.changes(1, "tide") == []
    assert curator.index(2) == ["ebb"]


# ── A fault of the disk ──────────────────────────────────────────────────────────


async def test_undo_all_while_the_folder_is_away_waits_for_it(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs, "LOOK_AGAIN", 0.2)
    for name in ("Tide", "Ebb", "Neap"):
        album(curator.music / "lib" / name, name)
    await curator.up()
    await curator.add(old="lib")
    before = snapshot(curator.music)
    job = await curator.write(1, "Tide", "Ebb", "Neap", album={"genre": "Folk"})
    (curator.music / "lib").rename(curator.base / "away")
    going = asyncio.create_task(curator.undo(job))
    scheduler = curator.client.app[SCHEDULER_KEY]
    async with asyncio.timeout(20):
        while not scheduler.away:
            await asyncio.sleep(0.05)
    assert "isn’t there" in next(iter(scheduler.away.values())) and not going.done()
    (curator.base / "away").rename(curator.music / "lib")
    assert await going == dict.fromkeys(("Tide", "Ebb", "Neap"), UNDONE)
    assert snapshot(curator.music) == before


async def test_an_undo_a_fault_stopped_half_way_stays_offered(curator: Curator) -> None:
    lib = curator.music / "lib"
    album(lib / "tide", "Tide")
    await curator.up()
    await curator.add(old="lib")
    before = snapshot(lib)
    job = await curator.write(1, "tide", rename=True)
    renamed = lib / "Band/2001 - Tide"
    edit = await curator.write(1, "Band/2001 - Tide", album={"genre": "Folk"})
    assert await curator.undo(edit) == {"Band/2001 - Tide": UNDONE}
    # Its old name can't be given: the folder above can't be written to.
    lib.chmod(0o555)
    came = (await curator.undo(job))["tide"]
    assert came["state"] == "partly undone"
    assert came["left"] == [
        "01 Song 1.flac and 02 Song 2.flac (2 files) couldn’t be put back: the curator may "
        "not write there. Undo tries them again."
    ]
    [change] = await curator.changes(1, "Band/2001 - Tide")
    assert change["tried"]["why"] == "the curator may not write there" and change["tried"]["when"]
    assert curator.states(1) == {"Band/2001 - Tide": "applied"} and renamed.is_dir()
    lib.chmod(0o755)
    assert await curator.undo(job) == {"tide": UNDONE}
    assert snapshot(lib) == before and curator.index(1) == ["tide"]


# ── What came later ──────────────────────────────────────────────────────────────


async def test_an_album_written_to_while_an_undo_of_all_runs_stays(curator: Curator) -> None:
    names = ["Ebb", "Neap", "Tide"]
    for name in names:
        album(curator.music / "old" / name, name)
    await curator.up(undo="slow_undo")
    await curator.add("move", "old", "new")
    before = snapshot(curator.music / "old")
    await curator.ask("1/move", {})
    await curator.idle()
    move = curator.last()
    began = (await curator.ask(f"/api/jobs/{move}/undo", {}))["job"]["id"]
    # The last written goes first: the first is written to before its turn comes.
    await curator.ask(
        "2/edit", {"folders": ["Band/2001 - Ebb"], "album": {"genre": "Folk"}, "write": True}
    )
    await curator.idle()
    edit = curator.last()
    came = curator.came(began)
    assert [came[n]["state"] for n in names] == ["not undone", "undone", "undone"]
    assert "changed since then" in came["Ebb"]["left"][0]
    assert await curator.undo(edit) == {"Band/2001 - Ebb": UNDONE}
    assert await curator.undo(move) == {"Ebb": UNDONE}
    assert snapshot(curator.music / "old") == before


async def test_clearing_the_records_leaves_a_running_undo_its_own(curator: Curator) -> None:
    names = ["Ebb", "Neap", "Tide"]
    for name in names:
        album(curator.music / name, name)
    await curator.up(undo="slow_undo")
    await curator.add()
    before = snapshot(curator.music)
    job = await curator.write(1, *names, album={"genre": "Folk"})
    other = await curator.write(1, "Tide", album={"comments": "mine"})
    began = (await curator.ask(f"/api/jobs/{job}/undo", {}))["job"]["id"]
    await curator.ask("/api/undo/clear", {})
    await curator.idle()
    # What was written on top of one of them is needed as well.
    assert curator.came(began) == dict.fromkeys(names, UNDONE)
    assert await curator.undo(other) == {"Tide": UNDONE}
    assert snapshot(curator.music) == before
    # Cleared with none running, nothing is left; and an album without records isn't undone.
    job = await curator.write(1, *names, album={"genre": "Folk"})
    began = (await curator.ask(f"/api/jobs/{job}/undo", {}))["job"]["id"]
    curator.jobs.conn.execute("DELETE FROM undo WHERE folder = 'Ebb'")
    await curator.idle()
    assert curator.came(began)["Ebb"] == {
        "state": "not undone",
        "left": [
            "its undo records were cleared in Settings → Undo meanwhile, so its files stay as "
            "they are."
        ],
    }


async def test_a_folder_taken_apart_and_its_second_album(curator: Curator) -> None:
    for name in ("a1", "a2", "b1", "b2"):
        song(curator.music / "Mixed" / f"{name}.mp3", name, "Old")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    use = await curator.use("Mixed")
    rename = await curator.write(1, "Mixed", rename=True)
    ayr, bute = "Band/2001 - Ayr", "Band/2001 - Bute"
    assert curator.index(1) == [ayr, bute]
    for folder in (ayr, bute):
        assert [c["job"] for c in await curator.changes(1, folder)] == [rename, use]
    edit = await curator.write(1, bute, album={"genre": "Folk"})
    assert [c["job"] for c in await curator.changes(1, ayr)] == [rename, use]
    # The album written to since stays, named; the other goes back.
    status, answer = await curator.asked(f"/api/jobs/{rename}/undo", {"folder": "Mixed"})
    assert status == 202 and [s["folder"] for s in answer["stays"]] == [bute]
    await curator.idle()
    for job in (edit, rename, use):
        assert set(map(str, (await curator.undo(job)).values())) == {str(UNDONE)}
    assert snapshot(curator.music) == before


async def test_a_track_in_another_albums_folder(curator: Curator) -> None:
    for n in (1, 2):
        song(curator.music / "Lacks" / f"{n}.mp3", f"l{n}", "Lacks", n)
    song(curator.music / "Guest" / "y own.mp3", "own", "Guest", mb_albumid="rel-Guest")
    song(curator.music / "Guest" / "z.mp3", "l3", "Lacks", 3, mb_albumid="rel-Guest")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    use = await curator.use("Lacks")
    edit = await curator.write(1, "Guest", album={"genre": "Folk"})
    assert [c["job"] for c in await curator.changes(1, "Guest")] == [edit, use]
    status, answer = await curator.asked(f"/api/jobs/{use}/undo", {"folder": "Lacks"})
    assert (status, answer["error"]) == (409, "later")
    assert await curator.undo(edit) == {"Guest": UNDONE}
    assert await curator.undo(use) == {"Lacks": UNDONE}
    assert snapshot(curator.music) == before


async def test_a_new_album_in_an_old_folder(curator: Curator) -> None:
    album(curator.music / "tide", "Tide")
    await curator.up()
    await curator.add()
    edit = await curator.write(1, "tide", album={"genre": "Folk"})
    rename = await curator.write(1, "tide", rename=True)
    album(curator.music / "tide", "Tide", "mp3")
    await curator.ask("1/scan", {})
    await curator.idle()
    assert await curator.changes(1, "tide") == []
    assert [c["job"] for c in await curator.changes(1, "Band/2001 - Tide")] == [rename, edit]
    # Nor does the first go back into it.
    now = snapshot(curator.music)
    assert await curator.undo(rename) == {
        "tide": {
            "state": "not undone",
            "left": [
                "its old folder, tide, holds another album now: “Tide” by Band. Nothing was put "
                "back. Once that album is somewhere else, Undo works again."
            ],
        }
    }
    assert snapshot(curator.music) == now
    # Deleting the second takes none of the first's records.
    item = {"folder": "tide", "keep": "Band/2001 - Tide", "move": False}
    plan = (await curator.ask("1/duplicates/plan", {"items": [item]}))["items"][0]
    assert plan["written"] is False
    given = {"items": [{**item, "mark": plan["mark"]}], "confirmed": True}
    await curator.ask("1/duplicates/delete", given)
    await curator.idle()
    assert [c["job"] for c in await curator.changes(1, "Band/2001 - Tide")] == [rename, edit]
    assert await curator.undo(rename) == {"tide": UNDONE}
    assert await curator.undo(edit) == {"tide": UNDONE}


async def test_undo_of_a_run_goes_from_the_last_written_to_the_first(curator: Curator) -> None:
    """One album got the folder another had before."""
    album(curator.music / "Band/2001 - Tide", "Neap")
    album(curator.music / "Band/tide remaster", "Tide")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    job = await curator.write(1, "Band/2001 - Tide", "Band/tide remaster", rename=True)
    assert curator.index(1) == ["Band/2001 - Neap", "Band/2001 - Tide"]
    came = await curator.undo(job, "Band/2001 - Tide")
    assert "“Tide” by Band" in came["Band/2001 - Tide"]["left"][0]
    came = await curator.undo(job)
    assert list(came) == ["Band/tide remaster", "Band/2001 - Tide"]
    assert set(map(str, came.values())) == {str(UNDONE)}
    assert snapshot(curator.music) == before
    assert curator.index(1) == ["Band/2001 - Tide", "Band/tide remaster"]


# ── Two on one album ─────────────────────────────────────────────────────────────


async def test_an_action_waits_for_an_undo_of_the_album_by_its_old_name(curator: Curator) -> None:
    album(curator.music / "tide", "Tide")
    await curator.up(undo="slow_undo")
    await curator.add()
    before = snapshot(curator.music)
    first = await curator.write(1, "tide", album={"genre": "Folk"})
    rename = await curator.write(1, "tide", rename=True)
    here = "Band/2001 - Tide"
    began = (await curator.ask(f"/api/jobs/{first}/undo", {}))["job"]["id"]
    scheduler = curator.client.app[SCHEDULER_KEY]
    while not scheduler.on:
        await asyncio.sleep(0.01)
    assert ("1", here) in scheduler.on
    given = {"folders": [here], "album": {"comments": "mine"}, "write": True}
    await curator.ask("1/edit", given)
    while curator.jobs.live_one(began):
        # Not before the other has let go of it.
        assert not [j for j in curator.jobs.all() if j["kind"] == "apply" and j["id"] > began]
        await asyncio.sleep(0.02)
    await curator.idle()
    edit = curator.last()
    assert curator.came(began) == {"tide": UNDONE}
    media = MediaFile(str(curator.music / here / "01 Song 1.flac"))
    assert (media.genre, media.comments) == (None, "mine")
    assert await curator.undo(edit) == {here: UNDONE}
    assert set(map(str, (await curator.undo(rename)).values())) == {str(UNDONE)}
    assert snapshot(curator.music) == before


# ── The tidying, and the cover it has already ────────────────────────────────────


async def cover(curator: Curator, folder: str, data: bytes) -> int:
    answer = await curator.client.post(
        "/api/uploads", data=data, headers={"Content-Type": "image/jpeg"}
    )
    upload = (await answer.json())["upload"]
    await curator.ask("1/album/art/write", {"folder": folder, "upload": upload})
    await curator.idle()
    return curator.last()


async def test_the_records_are_tidied_once_when_an_undo_ends(curator: Curator) -> None:
    names = ["Ebb", "Neap", "Tide"]
    for name in names:
        album(curator.music / name, name)
        (curator.music / name / "cover.jpg").write_bytes(picture(60))
    await curator.up()
    await curator.add()
    await cover(curator, "Tide", picture(80, "red"))
    job = await curator.write(1, *names, album={"genre": "Folk"})
    store = curator.client.app[APPLY_KEY].undo
    tidied, real = [], store.prune

    def prune(*args: Any) -> None:
        tidied.append(1)
        real(*args)

    store.prune = prune  # type: ignore[method-assign, assignment]
    await curator.undo(job)
    for _ in range(100):
        if store.conn.execute("SELECT 1 FROM undo WHERE state = 'undone'").fetchone() is None:
            break
        await asyncio.sleep(0.02)
    assert tidied == [1]
    left = store.conn.execute("SELECT DISTINCT folder, state FROM undo").fetchall()
    assert left == [("Tide", "written")]  # its cover's, which can still be undone
    assert [p.name for p in store.images.iterdir()] == [hashlib.sha256(picture(60)).hexdigest()]


async def test_the_cover_an_album_has_already(curator: Curator) -> None:
    album(curator.music / "tide", "Tide")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    chosen = picture(700, "red")
    first = await cover(curator, "tide", chosen)
    edit = await curator.write(1, "tide", album={"genre": "Folk"})
    await cover(curator, "tide", chosen)
    assert [c["job"] for c in await curator.changes(1, "tide")] == [edit, first]
    assert await curator.undo(edit) == {"tide": UNDONE}
    assert await curator.undo(first) == {"tide": UNDONE}
    assert snapshot(curator.music) == before


# ── What Use leaves for Rename (decisions 0072, 0077, 0078) ──────────────────────


async def rows(curator: Curator) -> dict[str, dict[str, Any]]:
    return {a["folder"]: a for a in (await curator.ask("1/albums"))["albums"]}


async def test_rename_does_what_use_found_whatever_came_between(curator: Curator) -> None:
    for name in ("a1", "b1"):
        song(curator.music / "Mixed" / f"{name}.mp3", name, "Old")
    song(curator.music / "Lacks" / "1.mp3", "l1", "Lacks")
    song(curator.music / "Guest" / "y own.mp3", "own", "Guest", mb_albumid="rel-Guest")
    song(curator.music / "Guest" / "z.mp3", "l2", "Lacks", 2, mb_albumid="rel-Guest")
    song(curator.music / "Extra" / "1.mp3", "e1", "Extra")
    song(curator.music / "Extra" / "memo.mp3", "memo", "Extra", 9)
    await curator.up()
    await curator.add()
    folders = ("Mixed", "Lacks", "Extra")
    use = await curator.use(*folders)
    edit = await curator.write(1, *folders, album={"genre": "Folk"})
    listed = await rows(curator)
    assert (listed["Mixed"]["split"], listed["Lacks"]["strays"]) == (1, 1)
    between = snapshot(curator.music)
    apart = {
        "Band/2001 - Ayr/01 Ayr 1.mp3",
        "Band/2001 - Bute/01 Bute 1.mp3",
        "Band/2001 - Extra/01 Extra 1.mp3",
        "Band/2001 - Lacks/01 Lacks 1.mp3",
        "Band/2001 - Lacks/02 Lacks 2.mp3",
        "Extra/memo.mp3",
        "Guest/y own.mp3",
    }
    for _ in range(2):  # once more, once it is undone
        rename = await curator.write(1, *folders, rename=True)
        assert set(snapshot(curator.music)) == apart
        listed = await rows(curator)
        assert not any(a["split"] or a["strays"] for a in listed.values())
        assert set(map(str, (await curator.undo(rename)).values())) == {str(UNDONE)}
        assert snapshot(curator.music) == between
    listed = await rows(curator)
    assert (listed["Mixed"]["split"], listed["Lacks"]["strays"]) == (1, 1)
    # A file that went since is left out of it.
    (curator.music / "Guest" / "z.mp3").unlink()
    await curator.ask("1/scan", {})
    await curator.idle()
    rename = await curator.write(1, "Lacks", rename=True)
    assert curator.came(rename)["Lacks"]["renamed"] == 1
    # Undone, Use leaves nothing for Rename either.
    for job in (rename, edit, use):
        await curator.undo(job)
    details = [b["detail"] for b in curator.client.app[APPLY_KEY].proposals.briefs(1)]
    assert [d.get("for_rename") for d in details] == [None] * len(details)


async def test_what_use_left_before_it_was_kept(curator: Curator) -> None:
    """Used and edited with release candidate 31: what the album was before the edit says it."""
    for name in ("a1", "b1"):
        song(curator.music / "Mixed" / f"{name}.mp3", name, "Old")
    await curator.up()
    await curator.add()
    await curator.use("Mixed")
    await curator.write(1, "Mixed", album={"genre": "Folk"})
    curator.jobs.conn.execute("UPDATE proposals SET detail = json_remove(detail, '$.for_rename')")
    await curator.write(1, "Mixed", rename=True)
    assert set(snapshot(curator.music)) == {
        "Band/2001 - Ayr/01 Ayr 1.mp3",
        "Band/2001 - Bute/01 Bute 1.mp3",
    }


# ── A library removed right after Cancel (decision 0091) ─────────────────────────


async def test_removing_a_library_waits_for_the_album_a_cancelled_job_is_at(
    curator: Curator,
) -> None:
    album(curator.music / "tide", "Tide", tracks=4)
    await curator.up(apply="slow_apply")
    await curator.add()
    await curator.ask("1/edit", {"folders": ["tide"], "album": {}, "rename": True})
    there = curator.music / "Band/2001 - Tide"
    while not there.is_dir():
        await asyncio.sleep(0.02)
    job = curator.last()
    assert (await curator.asked("1/remove", {}))[1]["error"] == "writing"
    await curator.ask(f"/api/jobs/{job}/cancel", {})
    assert (await curator.ask("1/removal"))["writing"] is None
    await curator.ask("1/remove", {})
    assert sorted(p.name for p in there.iterdir()) == [f"0{n} Song {n}.flac" for n in range(1, 5)]
    assert not (curator.music / "tide").exists()


# ── After the review of the merged code ─────────────────────────────────────────────


@pytest.mark.parametrize("mode", ["move", "copy"])
async def test_a_run_from_before_is_undone_to_its_end(curator: Curator, mode: str) -> None:
    """Release candidate 31 didn't note where the second album of a folder went: it stayed in
    the index, and the library, empty by then, was taken for a disk that went away."""
    for name in ("a1", "a2", "b1", "b2"):
        song(curator.music / "old" / "Mixed" / f"{name}.mp3", name, "Old")
    album(curator.music / "old" / "Alone", "Alone")
    await curator.up()
    await curator.add(mode, "old", "new")
    before = snapshot(curator.music / "old")
    use = await curator.use("Mixed", "Alone")
    assert {"Band/2001 - Ayr", "Band/2001 - Bute"} < set(curator.index(2))
    curator.jobs.conn.execute("UPDATE units SET result = json_remove(result, '$.also')")
    # The folder of two goes first: the other one waited for a disk for good.
    assert await curator.undo(use, "Mixed") == {"Mixed": UNDONE}
    assert len(curator.index(2)) == 1 and curator.states(2).keys() == set(curator.index(2))
    assert await curator.undo(use) == {"Alone": UNDONE}
    assert snapshot(curator.music / "old") == before and snapshot(curator.music / "new") == {}
    assert curator.index(2) == [] and curator.states(2) == {}


async def test_what_is_written_after_clear_was_pressed_is_kept(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What an Undo under way needs is worked out first, which takes seconds with many
    records: an album begun and done meanwhile kept nothing to undo it by."""
    for name in ("Ebb", "Tide"):
        album(curator.music / name, name)
    await curator.up()
    await curator.add()
    before = snapshot(curator.music / "Tide")
    old = await curator.write(1, "Ebb", album={"genre": "Folk"})
    service, gate = curator.client.app[APPLY_KEY], threading.Event()
    real = ApplyService.busy

    def slow(service: ApplyService) -> set[int]:
        needed = real(service)
        assert gate.wait(20)
        return needed

    monkeypatch.setattr(ApplyService, "busy", slow)
    clearing = asyncio.create_task(curator.ask("/api/undo/clear", {}))
    await asyncio.sleep(0.2)
    new = await curator.write(1, "Tide", album={"genre": "Folk"})
    gate.set()
    await clearing
    assert not service.undo.folders(old)
    assert await curator.undo(new) == {"Tide": UNDONE}
    assert snapshot(curator.music / "Tide") == before


async def test_an_original_renamed_after_its_copy_is_found(curator: Curator) -> None:
    """Undone or not, what was written to the original is no change of the copy, nor the other
    way round; and the copy goes only while the original is there, by whatever name."""
    old, new = curator.music / "old", curator.music / "new"
    album(old / "tide", "Tide")
    await curator.up()
    await curator.add("inplace", "old")
    before = snapshot(old)
    edit = await curator.write(1, "tide", album={"genre": "Folk"})
    rename = await curator.write(1, "tide", rename=True)
    new.mkdir()
    await curator.ask("1/mode", {"mode": "copy", "copy_to": str(new)})
    await curator.idle()
    source = next(
        int(x["id"]) for x in (await curator.ask("/api/libraries"))["libraries"] if x["source_for"]
    )
    await curator.ask(f"{source}/move", {})
    await curator.idle()
    copy = curator.last()
    assert snapshot(new)
    assert await curator.undo(rename) == {"tide": UNDONE}
    assert await curator.undo(edit) == {"tide": UNDONE}
    assert snapshot(old) == before
    assert await curator.undo(copy) == {"Band/2001 - Tide": UNDONE}
    assert snapshot(old) == before and snapshot(new) == {}


async def test_the_question_for_a_copy_in_quarantine(curator: Curator) -> None:
    old = curator.music / "old"
    album(old / "tide", "Tide")
    (old / "tide" / "9.mp3").write_bytes(bytes(5000))
    await curator.up()
    await curator.add("copy", "old", "new")
    listed = await curator.ask("1/unreadable")
    await curator.ask("1/quarantine", {"files": listed["files"]})
    await curator.idle()
    [change] = await curator.changes(1, "tide")
    assert change["what"] == "aside"
    assert change["aside"] == {"files": 1, "from": str(old / "tide")}


async def test_undo_of_use_after_an_edit_that_changed_nothing(curator: Curator) -> None:
    """The edit kept no record, and the album waits in Identify again."""
    for name in ("a1", "a2", "b1", "b2"):
        song(curator.music / "Mixed" / f"{name}.mp3", name, "Old")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    use = await curator.use("Mixed")
    assert curator.states(1) == {"Mixed": "applied"}
    await curator.write(1, "Mixed", album={"albumartist": "Band"})
    assert await curator.undo(use) == {"Mixed": UNDONE}
    assert curator.states(1) == {"Mixed": "sure"} and snapshot(curator.music) == before


async def test_what_was_written_while_a_job_was_paused_by_a_full_disk_stays(
    curator: Curator,
) -> None:
    """Paused in the middle of an album, all of it was put back: resumed, it was once more, and
    took what another job had written meanwhile with it."""
    album(curator.music / "tide", "Tide")
    await curator.up(apply="full_apply")
    await curator.add()
    before = snapshot(curator.music)
    (curator.base / "full").touch()
    job = await cover(curator, "tide", picture(700, "red"))
    assert curator.jobs.state(job) == "paused" and snapshot(curator.music) == before
    assert await curator.changes(1, "tide") == []
    (curator.base / "full").unlink()
    edit = await curator.write(1, "tide", album={"genre": "Folk"})
    await curator.ask(f"/api/jobs/{job}/resume", {})
    await curator.idle()
    assert curator.came(job)["tide"]["state"] == "applied"
    for path in (curator.music / "tide").glob("*.flac"):
        media = MediaFile(str(path))
        assert media.genre == "Folk" and media.images
    assert [c["job"] for c in await curator.changes(1, "tide")] == [job, edit]
    assert await curator.undo(edit) == {"tide": UNDONE}
    assert await curator.undo(job) == {"tide": UNDONE}
    assert snapshot(curator.music) == before


async def test_an_album_cut_off_and_written_to_since_stays_as_it_is(curator: Curator) -> None:
    """A job that was stopped in the middle of it isn't put back from under another's."""
    album(curator.music / "tide", "Tide")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    job = await cover(curator, "tide", picture(700, "red"))
    edit = await curator.write(1, "tide", album={"genre": "Folk"})
    after = snapshot(curator.music)
    # As if the service had gone before it was told of the end of the first.
    conn = curator.jobs.conn
    conn.execute("UPDATE units SET state = 'pending', result = NULL WHERE job_id = ?", (job,))
    conn.execute("UPDATE jobs SET state = 'paused' WHERE id = ?", (job,))
    await curator.ask(f"/api/jobs/{job}/resume", {})
    await curator.idle()
    came = curator.came(job)["tide"]
    assert came["state"] == "not applied"
    assert came["reason"].startswith("Another job wrote to it after this one was stopped")
    assert snapshot(curator.music) == after
    assert [c["job"] for c in await curator.changes(1, "tide")] == [edit, job]
    assert await curator.undo(edit) == {"tide": UNDONE}
    assert await curator.undo(job) == {"tide": UNDONE}
    assert snapshot(curator.music) == before


async def test_a_list_in_a_folder_that_a_later_rename_took_along(curator: Curator) -> None:
    """The cue sheets of an album's discs name the files as the first Rename called them; the
    second took the disc folders along. The first undone alone, then the second."""
    for disc in (1, 2):
        where = curator.music / "Band/2001 - Set" / f"CD{disc}"
        album(where, "Set", "mp3", disc=disc, disctotal=2)
        (where / "disc.cue").write_text('FILE "1.mp3" MP3\nFILE "2.mp3" MP3\n')
        (where / "rip.log").write_text(str(disc))
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    first = await curator.write(1, "Band/2001 - Set", rename=True)
    template = {"template": "%album%/%track% %title%"}
    await curator.ask("/api/profiles/1/template", template)
    [known] = curator.index(1)
    second = await curator.write(1, known, rename=True)
    assert "Set" in curator.index(1)
    for job in (first, second):
        assert {r["state"] for r in (await curator.undo(job)).values()} == {"undone"}
    assert snapshot(curator.music) == before


async def test_one_album_of_a_run_whose_folder_another_took_along(curator: Curator) -> None:
    """An MP3 copy lies inside the album's folder, and was the last to leave it: it took the
    rest of it along. The album undone alone, then all of the run."""
    release = {"year": 2001, "mb_albumid": "rel-Tide"}
    where = curator.music / "Nils old" / "Tide"
    for n in (1, 2):
        song(where / f"{n}.flac", f"Song {n}", "Tide (Deluxe)", n, **release)
        song(where / "MP3" / f"{n}.mp3", f"Song {n}", "Tide (Deluxe)", n, **release)
    (where / "all.m3u").write_text("1.flac\n2.flac\n")
    (where / "rip.log").write_text("ripped")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    run = await curator.write(1, "Nils old/Tide", "Nils old/Tide/MP3", rename=True)
    lists = [p for p in curator.music.rglob("all.m3u") if p.parent != where]
    assert lists and lists[0].read_text() != "1.flac\n2.flac\n"
    assert await curator.undo(run, "Nils old/Tide") == {"Nils old/Tide": UNDONE}
    assert await curator.undo(run) == {"Nils old/Tide/MP3": UNDONE}
    assert snapshot(curator.music) == before
    assert sorted(curator.index(1)) == ["Nils old/Tide", "Nils old/Tide/MP3"]


# ── Where an album is once its writes are undone ──────────────────────────────────


def known_as(curator: Curator, folder: str) -> dict[str, Any] | None:
    """An album's proposal, but for what each look at its files or each try changes."""
    found = curator.client.app[APPLY_KEY].proposals.find(1, folder)
    if found is None:
        return None
    own = {k: v for k, v in found["detail"].items() if v and k not in ("seen", "spared")}
    return {**{k: found[k] for k in ("state", "chosen", "candidates")}, "detail": own}


async def places(curator: Curator) -> dict[str, str]:
    return {a["folder"]: a["place"] for a in (await curator.ask("1/albums"))["albums"]}


@pytest.mark.parametrize("how", ["named", "unknown", "found", "used"])
async def test_undone_in_any_order_an_album_is_where_it_was(curator: Curator, how: str) -> None:
    """Whether its files named a release and it was never looked up, they named none, or it was
    looked up here and waits, or was used: with no proposal of its own if it had none. Two
    actions undone one after the other left it in Identify as sure of no release."""
    kinds = ["named", "unknown", "found", "used"]
    orders = list(itertools.permutations(range(4)))[kinds.index(how) :: 5]
    named: dict[str, Any] = {} if how == "named" else {"mb_albumid": None}
    folders = [f"Album {n}" for n in range(len(orders))]
    for folder in folders:
        album(curator.music / folder, folder, **named, comments="ripped")
    await curator.up()
    await curator.add()
    if how in ("found", "used"):
        await curator.ask("1/match", {"folders": folders})
        await curator.idle()
    before, at_first = {f: known_as(curator, f) for f in folders}, await places(curator)
    kept = snapshot(curator.music)
    assert {b and b["state"] for b in before.values()} == {
        "sure" if how in ("found", "used") else None
    }
    used = 0
    if how == "used":
        rows = (await curator.ask("1/matches"))["rows"]
        await curator.ask("1/use", {"proposals": [r["proposal"] for r in rows]})
        await curator.idle()
        used = curator.last()
    writes = [await curator.write(1, *folders, album={"genre": "Folk", "year": 1999})]
    covers = {folder: await cover(curator, folder, picture(80, "red")) for folder in folders}
    writes += [0, await curator.write(1, *folders, rename=True)]
    to = {folder: came["to"] for folder, came in curator.came(writes[2]).items()}
    writes.append(await curator.write(1, *to.values(), album={"genre": "Jazz"}))
    undo = curator.client.app[APPLY_KEY].undo
    for folder, order in zip(folders, orders, strict=True):
        for step in order:
            job = covers[folder] if step == 1 else writes[step]
            [under] = {folder, to[folder]} & set(undo.folders(job))
            came = await curator.undo(job, under)
            # The first write undone under the last, which gave its genre another value: that
            # stays, and is said.
            if came[under] != UNDONE:
                [why] = came[under].pop("said")
                assert step == 0 and came[under] == UNDONE, (order, step, came)
                assert "a later change gave" in why, (order, step, came)
            assert list(came) == [under], (order, step)
        if used:
            assert (known_as(curator, folder) or {}).get("state") == "applied", order
            assert await curator.undo(used, folder) == {folder: UNDONE}, order
        assert known_as(curator, folder) == before[folder], order
    assert await places(curator) == at_first and snapshot(curator.music) == kept


# ── The artist's files, which several albums share ────────────────────────────────


@pytest.mark.parametrize("first", ["Ebb", "Tide"])
async def test_what_another_album_took_along_stands_in_no_ones_way(
    curator: Curator, first: str
) -> None:
    """The artist's picture came into the library with one album, and to the folder's new name
    with the other: the copy of the first couldn't be undone, for a write that its Changes didn't
    list."""
    old, new = curator.music / "old", curator.music / "new"
    for title in ("Ebb", "Tide"):
        album(old / "Band" / title, title)
    (old / "Band" / "artist.jpg").write_bytes(b"the band")
    await curator.up()
    await curator.add("copy", "old", "new")
    await curator.write(1, "Band/Ebb", "Band/Tide", album={"genre": "Folk"})
    given = {"albumartist": "The Band"}
    await curator.write(2, "Band/Ebb", "Band/Tide", album=given)
    await curator.write(2, "Band/Ebb", "Band/Tide", rename=True)
    assert (new / "The Band" / "artist.jpg").is_file() and not (new / "Band").exists()
    for title in (first, "Tide" if first == "Ebb" else "Ebb"):
        for left in (3, 2, 1):
            [at] = [f for f in curator.index(2) if f.endswith(title)]
            changes = await curator.changes(2, at)
            assert len(changes) == left
            [came] = (await curator.undo(changes[0]["job"], changes[0]["folder"])).values()
            assert came == UNDONE
            held = [p.read_bytes() for p in new.rglob("artist.jpg")]
            assert held == [b"the band"] or not curator.index(2)
    assert list(new.iterdir()) == [] and (old / "Band" / "artist.jpg").is_file()
    assert curator.client.app[APPLY_KEY].undo.space()["albums"] == 0


async def test_a_copied_picture_goes_with_the_album_a_rename_brought_there(
    curator: Curator,
) -> None:
    """Undone, the copy it had come with left it behind for the album there by another name,
    and no Undo ever took it away."""
    old, new = curator.music / "old", curator.music / "new"
    album(old / "Else" / "Ebb", "Ebb", albumartist="Someone")
    album(old / "Band" / "Tide", "Tide")
    (old / "Band" / "artist.jpg").write_bytes(b"the band")
    await curator.up()
    await curator.add("copy", "old", "new")
    jobs = [await curator.write(1, "Else/Ebb", album={"genre": "Folk"})]
    jobs.append(await curator.write(2, "Else/Ebb", album={"albumartist": "Band"}))
    jobs.append(await curator.write(2, "Else/Ebb", rename=True))
    jobs.append(await curator.write(1, "Band/Tide", album={"genre": "Folk"}))
    [renamed] = [f for f in curator.index(2) if "Ebb" in f]
    assert await curator.undo(jobs[3]) == {"Band/Tide": UNDONE}
    assert (new / "Band" / "artist.jpg").is_file()
    jobs[3] = await curator.write(2, renamed, album={"genre": "Jazz"})
    # Under a later one it stays with what is there; and is no copy of that album's.
    assert [c["what"] for c in await curator.changes(2, renamed)][:2] == ["edit", "rename"]
    for job in (jobs[2], jobs[3], jobs[1], jobs[0]):
        assert set(map(str, (await curator.undo(job)).values())) == {str(UNDONE)}
    assert list(new.iterdir()) == [] and (old / "Band" / "artist.jpg").is_file()


async def test_the_artists_picture_goes_back_though_the_album_that_took_it_was_deleted(
    curator: Curator,
) -> None:
    """The copy deleted in Duplicates was the last to leave the artist's old folder: Undo of the
    others left the picture behind, and an empty folder."""
    old = curator.music / "Bands"
    for name, kind in (("A tide", "flac"), ("Z tide", "mp3")):
        album(old / name, "Tide", kind)
    (old / "artist.jpg").write_bytes(b"the band")
    (old / "extrafanart").mkdir()
    (old / "extrafanart" / "1.jpg").write_bytes(b"live")
    old.chmod(0o750)
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    rename = await curator.write(1, "Bands/A tide", "Bands/Z tide", rename=True)
    assert not old.exists() and (curator.music / "Band" / "artist.jpg").is_file()
    [mp3] = [p.parent for p in curator.music.rglob("*.mp3") if p.stem.startswith("01")]
    [flac] = [p.parent for p in curator.music.rglob("*.flac") if p.stem.startswith("01")]
    folder, keep = (p.relative_to(curator.music).as_posix() for p in (mp3, flac))
    item = {"folder": folder, "keep": keep, "move": False}
    planned = await curator.ask("1/duplicates/plan", {"items": [item]})
    item["mark"] = planned["items"][0]["mark"]
    await curator.ask("1/duplicates/delete", {"items": [item], "confirmed": True})
    await curator.idle()
    assert not mp3.exists() and (curator.music / "Band" / "artist.jpg").is_file()
    assert set(map(str, (await curator.undo(rename)).values())) == {str(UNDONE)}
    assert snapshot(curator.music) == {k: v for k, v in before.items() if "/Z tide/" not in k}
    assert old.stat().st_mode & 0o777 == 0o750 and [p.name for p in curator.music.iterdir()] == [
        "Bands"
    ]


async def test_an_album_goes_back_once_another_is_in_its_folder(curator: Curator) -> None:
    """Two that look at one folder at the same moment take turns: the album came back into the
    folder as another was on its way there, and they were one."""
    album(curator.music / "Band" / "2001 - Tide", "Tide")
    album(curator.music / "misc" / "y", "Tide", "mp3", tracks=3)
    await curator.up(apply="slow_apply")
    await curator.add()
    await curator.write(1, "Band/2001 - Tide", album={"album": "Ebb"})
    rename = await curator.write(1, "Band/2001 - Tide", rename=True)
    await curator.ask("1/edit", {"folders": ["misc/y"], "album": {}, "rename": True})
    there = curator.music / "Band" / "2001 - Tide"
    for _ in range(400):
        if there.is_dir() and any(there.iterdir()):
            break
        await asyncio.sleep(0.02)
    came = await curator.undo(rename)
    assert came == {
        "Band/2001 - Tide": {
            "state": "not undone",
            "left": [
                "its old folder, Band/2001 - Tide, holds another album now: “Tide” by Band. "
                "Nothing was put back. Once that album is somewhere else, Undo works again."
            ],
        }
    }
    assert sorted(p.suffix for p in there.iterdir()) == [".mp3"] * 3


async def test_what_keeps_a_later_cover_from_going_along_is_passing(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The disk failed as the cover went after its album: the album was put back, the job said
    a fault of the program, and the cover was left alone in the folder."""
    album(curator.music / "tide", "Tide")
    await curator.up(undo="stumbling_undo")
    await curator.add()
    before = snapshot(curator.music)
    rename = await curator.write(1, "tide", rename=True)
    [now] = curator.index(1)
    chosen = await cover(curator, now, picture(80, "red"))
    (curator.base / "stumbles").touch()
    [came] = (await curator.undo(rename)).values()
    assert came == {
        "state": "partly undone",
        "left": [
            "1 file couldn’t be put back: the disk gave an error (Input/output error). Undo tries "
            "it again."
        ],
    }
    (curator.base / "stumbles").unlink()
    assert await curator.undo(rename) == {"tide": UNDONE}
    assert await curator.undo(chosen) == {"tide": UNDONE}
    assert snapshot(curator.music) == before and curator.index(1) == ["tide"]


async def test_what_changes_nothing_leaves_an_album_as_it_was(curator: Curator) -> None:
    """The cover it has already: there is nothing to undo, and it stayed one that was written."""
    data = picture(80, "red")
    album(curator.music / "tide", "Tide")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    answer = await curator.client.post(
        "/api/uploads", data=data, headers={"Content-Type": "image/jpeg"}
    )
    upload = (await answer.json())["upload"]
    first = await curator.write(1, "tide", cover={"upload": upload})
    stood = known_as(curator, "tide")
    again = await curator.write(1, "tide", cover={"upload": upload})
    assert again > first and known_as(curator, "tide") == stood
    assert [c["job"] for c in await curator.changes(1, "tide")] == [first]
    assert await curator.undo(first) == {"tide": UNDONE}
    assert known_as(curator, "tide") is None and snapshot(curator.music) == before


def state(jobs: Any, number: int) -> str:
    job = jobs.get(number)
    assert job is not None
    return str(job["state"])


# ── An Undo waits for work on its own album only ─────────────────────────────────


async def test_an_undo_doesnt_wait_for_the_rename_of_another_album(curator: Curator) -> None:
    album(curator.music / "ebb", "Ebb")
    album(curator.music / "neap", "Neap", tracks=4)
    await curator.up(apply="slow_apply")
    await curator.add()
    await curator.ask("1/edit", {"folders": ["ebb"], "album": {"genre": "Folk"}})
    await curator.idle()
    await curator.ask("1/apply", {})
    await curator.idle()
    first = curator.last()
    # Another album's names, written from the preview, which takes a while: on the same queue.
    await curator.ask("1/edit", {"folders": ["neap"], "album": {"genre": "Folk"}, "rename": True})
    await curator.idle()
    await curator.ask("1/apply", {})
    jobs = curator.jobs
    slow = curator.last()
    while state(jobs, slow) != "running":
        await asyncio.sleep(0.02)
    assert (jobs.get(first) or {})["library"] == (jobs.get(slow) or {})["library"] == "1"
    began = (await curator.ask(f"/api/jobs/{first}/undo", {}))["job"]["id"]
    for _ in range(100):
        if state(jobs, began) == "finished":
            break
        await asyncio.sleep(0.05)
    # Back while the other album is still being renamed.
    assert state(jobs, began) == "finished" and state(jobs, slow) == "running"
    await curator.idle()


async def test_an_undo_says_what_it_waits_for(curator: Curator) -> None:
    album(curator.music / "ebb", "Ebb", tracks=4)
    await curator.up(apply="slow_apply")
    await curator.add()
    await curator.ask("1/edit", {"folders": ["ebb"], "album": {"genre": "Folk"}})
    await curator.idle()
    await curator.ask("1/apply", {})
    await curator.idle()
    first = curator.last()
    # The same album's names are being written: the Undo goes on once that has ended.
    await curator.ask("1/edit", {"folders": ["ebb"], "album": {"genre": "Rock"}, "rename": True})
    await curator.idle()
    await curator.ask("1/apply", {})
    slow = curator.last()
    while state(curator.jobs, slow) != "running":
        await asyncio.sleep(0.02)
    answer = await curator.ask(f"/api/jobs/{first}/undo", {})
    assert answer["job"]["params"]["waits"] == ["write edits and new names to 1 album"]
    await curator.idle()
