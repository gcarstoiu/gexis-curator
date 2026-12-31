# SPDX-License-Identifier: GPL-3.0-or-later
"""Releases in more than one folder, and deleting a copy from the disk (decision 0087), over
HTTP with the real workers, on real files in temporary folders."""

import asyncio
import json
import os
import shutil
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from copies_for_tests import candidate, make, picture, tree
from mediafile import MediaFile

from gexis_curator import deleting, jobs, scan
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.apply import APPLY_KEY
from gexis_curator.config import Config
from gexis_curator.deleting import delete_copy
from gexis_curator.duplicates import DUPLICATES_KEY, NOT_OFFERED, _still, delete_hooks
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.library import SERVICE_KEY
from gexis_curator.proposals import MATCH_KEY, MatchService

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
PASSWORD = "a fairly long test passphrase"
FLAC = "Kite Season/2012 - Paper Lanterns"
MP3 = "Kite Season/Paper Lanterns [MP3]"
IN = "incoming/Paper Lanterns"


async def never_breached(_password: str) -> bool:
    return False


@dataclass
class Slots:
    """A worker's line to the service, kept here: what it said of how far it got."""

    said: list[str] = field(default_factory=list)
    end_at: str = ""

    def call(self, name: str, payload: Any) -> None:
        assert name == "deleting.note"
        self.said.append(payload["phase"])
        if payload["phase"] == self.end_at:
            raise KeyboardInterrupt  # the process ends here


@dataclass
class Library:
    start: Callable[..., Awaitable[Client]]
    root: Path
    client: Client

    @property
    def music(self) -> Path:
        return self.root / "music"

    async def check(self) -> None:
        assert (await self.client.post("/api/libraries/1/scan", json={})).status == 202
        await self.idle()

    async def idle(self) -> None:
        for _ in range(1200):
            if not self.client.app[JOBS_KEY].runnable():
                self.client.app[SCHEDULER_KEY].poke()
                await asyncio.sleep(0.15)
                if not self.client.app[JOBS_KEY].runnable():
                    return
            await asyncio.sleep(0.05)
        raise TimeoutError

    def identified(
        self, folder: str, state: str = "sure", detail: dict[str, Any] | None = None, **made: Any
    ) -> None:
        """What a match found for a folder in Identify."""
        found = candidate("rel-a", **made)
        changes = [{"file": f["file"], "tags": [], "path": None} for f in found["files"]]
        chosen = {"release": "rel-a", "changes": changes, "cover": None}
        match = self.client.app[MATCH_KEY]
        seen = match.libraries.signature(1, folder)
        match.proposals.keep(
            1, folder, state, [found], chosen, {**(detail or {}), "seen": seen}, None
        )

    async def shown(self, detail: bool = True) -> dict[str, Any]:
        query = {"detail": "1"} if detail else {}
        answer = await self.client.get("/api/libraries/1/duplicates", params=query)
        assert answer.status == 200
        return dict(await answer.json())

    async def plan(self, folder: str, keep: str, move: bool = True) -> dict[str, Any]:
        body = {"items": [{"folder": folder, "keep": keep, "move": move}]}
        answer = await self.client.post("/api/libraries/1/duplicates/plan", json=body)
        assert answer.status == 200, await answer.text()
        return dict((await answer.json())["items"][0])

    async def ask(
        self, folder: str, keep: str, move: bool = True, mark: str | None = None, sure: Any = True
    ) -> tuple[int, dict[str, Any]]:
        mark = mark if mark is not None else (await self.plan(folder, keep, move)).get("mark", "")
        item = {"folder": folder, "keep": keep, "move": move, "mark": mark}
        body = {"items": [item], "confirmed": sure}
        answer = await self.client.post("/api/libraries/1/duplicates/delete", json=body)
        return answer.status, dict(await answer.json())

    async def came(self, job: int) -> list[dict[str, Any]]:
        answer = await self.client.get(f"/api/libraries/1/duplicates/deleted/{job}")
        return list((await answer.json())["copies"])

    async def delete(self, folder: str, keep: str, move: bool = True) -> dict[str, Any]:
        status, said = await self.ask(folder, keep, move)
        assert status == 202, said
        await self.idle()
        return dict((await self.came(said["job"]["id"]))[0]["result"])

    def worker(self, folder: str, keep: str, move: bool = True) -> dict[str, Any]:
        """What a worker is given for a copy, planned from the disk as it is now."""
        service = self.client.app[DUPLICATES_KEY]
        library = service.libraries.get(1)
        assert library is not None
        plan, _ = service.plan(library, folder, keep, move)
        return {"root": library["folder"], "row": 1, "phase": "", "plan": plan}

    def rows(self, table: str, folder: str) -> int:
        conn = self.client.app[SERVICE_KEY].libraries.conn
        query = f"SELECT COUNT(*) FROM {table} WHERE library_id = 1 AND folder = ?"
        return int(conn.execute(query, (folder,)).fetchone()[0])


@pytest.fixture
async def library(aiohttp_client: ClientMaker, tmp_path: Path) -> AsyncIterator[Library]:
    """Two copies of a release in Library, the FLAC one better, and another album."""
    music = tmp_path / "music"
    make(music / FLAC, "rel-a", cover=600)
    make(music / MP3, "rel-a", kind="mp3", cover=300)
    make(music / "Tin Roof/Harbour Lights", "rel-b", album="Harbour Lights")
    (tmp_path / "config").mkdir()

    async def start(kinds: dict[str, str] | None = None) -> Client:
        config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
        client = await aiohttp_client(
            create_app(
                config,
                cost=Scrypt(n=2**10),
                breach_check=never_breached,
                kinds={**jobs.KINDS, **(kinds or {})},
            )
        )
        await client.post("/api/login", json={"password": PASSWORD})
        return client

    client = await start()
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    assert (await client.post("/api/libraries", json={**body, "load": "load"})).status == 201
    made = Library(start, tmp_path, client)
    await made.idle()
    yield made


def folders(shown: dict[str, Any]) -> list[tuple[str, str | None]]:
    return [(c["folder"], c["instead"]) for r in shown["releases"] for c in r["copies"]]


# ── What counts ──────────────────────────────────────────────────────────────


async def test_two_copies_in_library_the_better_one_kept(library: Library) -> None:
    shown = await library.shown()
    assert shown["offered"] is True
    [release] = shown["releases"]
    assert (release["title"], release["artist"], release["year"], release["tracks"]) == (
        "Paper Lanterns",
        "Kite Season",
        2012,
        3,
    )
    assert folders(shown) == [(FLAC, None), (MP3, FLAC)]
    best, other = release["copies"]
    assert (best["lossless"], other["lossless"], other["why"]) == (True, False, "")
    assert (best["disk"]["files"], best["disk"]["cover"], other["disk"]["cover"]) == (4, 600, 300)
    lost = other["against"][FLAC]
    assert (lost["tracks"], lost["extras"], lost["cover"]) == (0, [], None)
    # The other way, the cover is the larger one, and moves without a file left behind.
    assert best["against"][MP3]["cover"] == {"px": 600, "kept": 300}


async def test_every_track_comes_before_the_format(library: Library) -> None:
    """The copy with every track is kept, even where the other is lossless."""
    (library.music / FLAC / "02 Song 2.flac").unlink()
    await library.check()
    shown = await library.shown()
    assert folders(shown) == [(MP3, None), (FLAC, MP3)]
    assert shown["releases"][0]["copies"][1]["missing"] == [[1, 2]]
    assert shown["releases"][0]["copies"][0]["against"][FLAC]["tracks"] == 1


def silenced(library: Library, *paths: str, **more: Any) -> None:
    """What a check or a health check found of files: that they stop early."""
    libraries = library.client.app[SERVICE_KEY].libraries
    wrong = {"kind": "short", "why": "Stops early: 0:20 of 1:00 are there.", **more}
    for path in paths:
        folder, _, name = path.rpartition("/")
        done = libraries.conn.execute(
            "UPDATE files SET wrong = ? WHERE folder = ? AND name = ?",
            (json.dumps(wrong), folder, name),
        )
        assert done.rowcount == 1
    libraries.touched(1)


async def test_a_track_known_not_to_play_is_none(library: Library) -> None:
    """The better-looking copy has a track that breaks off: the whole one is kept."""
    silenced(library, f"{FLAC}/02 Song 2.flac", left=True)
    shown = await library.shown()
    assert folders(shown) == [(MP3, None), (FLAC, MP3)]
    best, other = shown["releases"][0]["copies"]
    assert (best["tracks"], best["silent"], best["missing"]) == (3, [], [])
    assert (other["tracks"], other["silent"], other["missing"]) == (2, ["02 Song 2.flac"], [])
    assert (best["against"][FLAC]["tracks"], other["against"][MP3]["tracks"]) == (1, 0)
    # Kept all the same, it is said before the whole one goes.
    plan = await library.plan(MP3, FLAC)
    assert (plan["silent"], plan["keep_silent"], plan["lost"]["tracks"]) == (
        [],
        ["02 Song 2.flac"],
        1,
    )
    assert (await library.plan(FLAC, MP3))["silent"] == ["02 Song 2.flac"]
    # No track of it plays: it is a copy still, and the one to go.
    silenced(library, *(f"{FLAC}/0{n} Song {n}.flac" for n in (1, 2, 3)))
    assert folders(await library.shown()) == [(MP3, None), (FLAC, MP3)]


@pytest.mark.parametrize("more", [{"kind": "checksum"}, {"plays": True}, {"unheard": True}])
async def test_what_plays_or_isnt_known_counts_as_ever(
    library: Library, more: dict[str, Any]
) -> None:
    silenced(library, f"{FLAC}/02 Song 2.flac", **more)
    assert folders(await library.shown()) == [(FLAC, None), (MP3, FLAC)]


async def test_a_track_found_not_to_play_since_it_was_shown(library: Library) -> None:
    """Between the look and the word, or while the job waits: nothing is deleted."""
    mark = (await library.plan(MP3, FLAC))["mark"]
    silenced(library, f"{FLAC}/02 Song 2.flac")
    status, said = await library.ask(MP3, FLAC, mark=mark)
    assert (status, said["error"]) == (409, "changed")
    params = library.worker(MP3, FLAC)
    assert params["plan"]["keep_silent"] == ["02 Song 2.flac"]
    service = library.client.app[DUPLICATES_KEY]
    home = service.libraries.get(1)
    assert home is not None and _still(service, home, params["plan"]) == ""
    silenced(library, f"{FLAC}/03 Song 3.flac")
    assert "found since it was shown" in _still(service, home, params["plan"])
    # A plan made before that was known of says nothing of it.
    del params["plan"]["keep_silent"]
    assert _still(service, home, params["plan"]) == ""


DISK = {"kind": "disk", "why": "The disk gave an error while it was played (Input/output error)."}


@pytest.mark.parametrize("failed", [FLAC, MP3])
async def test_a_disk_that_failed_tells_nothing_of_a_copy(library: Library, failed: str) -> None:
    """Neither it nor the other is suggested to go, and which file it was is said, until it is
    looked at again."""
    name = "02 Song 2" + (".flac" if failed == FLAC else ".mp3")
    silenced(library, f"{failed}/{name}", **DISK)
    shown = await library.shown()
    assert folders(shown) == [(FLAC, None), (MP3, None)]
    copies = {c["folder"]: c for c in shown["releases"][0]["copies"]}
    assert [c["among"] for c in copies.values()] == [None, None]
    assert (copies[failed]["unsure"], copies[failed]["silent"], copies[failed]["tracks"]) == (
        [name],
        [],
        3,
    )
    assert copies[MP3 if failed == FLAC else FLAC]["unsure"] == []
    # The user's own word goes for it, said before; not where it is found only then.
    other = MP3 if failed == FLAC else FLAC
    plan = await library.plan(other, failed)
    assert (plan["unsure"], plan["keep_unsure"], plan["keep_silent"]) == ([], [name], [])
    assert (await library.plan(failed, other))["unsure"] == [name]
    params = library.worker(other, failed)
    service = library.client.app[DUPLICATES_KEY]
    home = service.libraries.get(1)
    assert home is not None and _still(service, home, params["plan"]) == ""
    silenced(library, f"{failed}/{name.replace('2', '3')}", **DISK)
    assert "found since it was shown" in _still(service, home, params["plan"])


async def test_a_file_that_may_not_be_opened_tells_nothing_of_a_copy(library: Library) -> None:
    make(library.music / "Kite Season/Lanterns [MP3]", "rel-a", kind="mp3")
    path = library.music / FLAC / "02 Song 2.flac"
    os.utime(path, (1, 1))
    path.chmod(0)
    await library.check()
    shown = await library.shown()
    # Which of the two others is to go is as clear as without it.
    assert folders(shown) == [
        ("Kite Season/Lanterns [MP3]", None),
        (MP3, "Kite Season/Lanterns [MP3]"),
        (FLAC, None),
    ]
    assert [c["unsure"] for c in shown["releases"][0]["copies"]] == [[], [], ["02 Song 2.flac"]]
    path.chmod(0o644)
    await library.check()
    assert folders(await library.shown())[0] == (FLAC, None)
    assert [to for _, to in folders(await library.shown())] == [None, FLAC, FLAC]


async def test_the_history_is_read_once_for_all_copies(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(library.music / "Third", "rel-a", kind="mp3")
    await library.check()
    edit = {"folders": ["Third"], "album": {"genre": "Folk"}, "write": True}
    assert (await library.client.post("/api/libraries/1/edit", json=edit)).status == 202
    await library.idle()
    asked: list[list[str]] = []
    service = library.client.app[DUPLICATES_KEY]
    real = service._writes

    def writes(number: int, folders: Any) -> Any:
        asked.append(sorted(folders))
        return real(number, folders)

    monkeypatch.setattr(service, "_writes", writes)
    items = [{"folder": f, "keep": FLAC, "move": False} for f in (MP3, "Third")]
    answer = await library.client.post("/api/libraries/1/duplicates/plan", json={"items": items})
    plans = (await answer.json())["items"]
    assert [(p["folder"], p.get("written")) for p in plans] == [(MP3, False), ("Third", True)]
    assert asked == [[MP3, "Third"]]
    # Written by a watched folder's library, too: by where the files are.
    watched = service.libraries.add(library.root / "new", "move", library.music, ["lyrion"])
    service.undo.conn.execute(
        "UPDATE undo SET library_id = ?, path_after = ?", (watched, f"{library.music}/{MP3}/1")
    )
    home = service.libraries.get(1)
    assert home is not None
    assert service.undoable(home, [MP3, "Third", FLAC]) == {MP3}


async def test_what_is_not_a_copy_is_never_listed(library: Library) -> None:
    """Another edition, the discs of one release, two folders each with a track the other
    hasn't, a song also on another album, and a file cut short."""
    for path in sorted((library.music / MP3).iterdir()):
        path.unlink()
    make(library.music / MP3, "rel-a-deluxe", kind="mp3")
    make(library.music / "Discs/One", "rel-c", disc=1, album="Long Way")
    make(library.music / "Discs/Two", "rel-c", disc=2, album="Long Way")
    make(library.music / "Halves/First", "rel-d", (1, 2), album="Halves")
    make(library.music / "Halves/Last", "rel-d", (2, 3), album="Halves")
    await library.check()
    assert (await library.shown())["releases"] == []


async def test_three_copies_keep_one_and_each_disc_beside_the_whole(library: Library) -> None:
    make(library.music / "Third", "rel-a", (1, 2), kind="mp3")
    make(library.music / "Whole", "rel-c", disc=1, album="Long Way")
    for n in (1, 2, 3):
        path = make(library.music / "Whole two", "rel-c", (n,), disc=2, album="Long Way")
        (path / f"{n:02d} Song {n}.flac").rename(library.music / "Whole" / f"2-{n:02d}.flac")
    (library.music / "Whole two").rmdir()
    make(library.music / "Disc two alone", "rel-c", disc=2, album="Long Way")
    await library.check()
    assert folders(await library.shown()) == [
        ("Whole", None),
        ("Disc two alone", "Whole"),
        (FLAC, None),
        (MP3, FLAC),
        ("Third", FLAC),
    ]


async def test_a_folder_in_identify_counts_by_what_it_is_sure_of(library: Library) -> None:
    make(library.music / IN, None)
    make(library.music / "incoming/Asked", None)
    await library.check()
    assert IN not in dict(folders(await library.shown()))
    library.identified("incoming/Asked", "review")
    for state in ("sure", "picked"):
        library.identified(IN, state)
        shown = await library.shown()
        # As good as the one in Library, which is kept; the one still to pick isn't there.
        assert folders(shown) == [(FLAC, None), (IN, FLAC), (MP3, FLAC)]
    assert [(c["place"], c["how"]) for c in shown["releases"][0]["copies"]] == [
        ("library", None),
        ("identify", "picked"),
        ("library", None),
    ]
    # Library's sheet has its two; Identify's row compares its folder with the better one.
    assert [(c["among"], c["beside"]) for c in shown["releases"][0]["copies"]] == [
        (None, None),
        (None, FLAC),
        (FLAC, None),
    ]
    # Its files changed since it was identified: what it is isn't sure any more.
    make(library.music / IN, None, (1, 2, 3, 4))
    await library.check()
    [_, mine, _] = (await library.shown())["releases"][0]["copies"]
    assert "Identify it again" in mine["why"]


async def test_a_track_hidden_before_the_first_is_one_of_the_releases(library: Library) -> None:
    """It has number 0, which isn't "none": a folder that has it is a copy like any other."""
    for folder in (FLAC, MP3, IN):
        kind = "mp3" if folder == MP3 else "flac"
        make(library.music / folder, None if folder == IN else "rel-a", (0,), kind)
    make(library.music / IN, None)
    await library.check()
    library.identified(IN, tracks=(0, 1, 2, 3))
    shown = await library.shown()
    assert folders(shown) == [(FLAC, None), (IN, FLAC), (MP3, FLAC)]
    for copy in shown["releases"][0]["copies"]:
        assert (copy["why"], copy["tracks"], copy["missing"]) == ("", 4, [])
    # Two without a number are no hidden track: what those are copies of isn't known.
    path = library.music / MP3 / "03 Song 3.mp3"
    media = MediaFile(str(path))
    media.track = 0
    media.save()
    await library.check()
    assert folders(await library.shown()) == [(FLAC, None), (IN, FLAC)]


async def test_a_copy_something_works_on_can_t_go(library: Library) -> None:
    proposals = library.client.app[MATCH_KEY].proposals
    chosen: dict[str, Any] = {"release": "rel-a", "changes": [], "cover": None}
    for state, says in (
        ("edited", "being written"),
        ("editing", "being edited"),
        ("applying", "being written"),
    ):
        detail = {"at": "library", "pre_edit": {"state": "applied", "chosen": chosen}}
        proposals.keep(1, MP3, state, [], chosen, detail, None)
        assert says in (await library.plan(MP3, FLAC))["why"]
        shown = await library.shown()
        assert says in shown["releases"][0]["copies"][1]["why"]
        # Nor can the other go in its favour while it is written or edited.
        assert ("why" in await library.plan(FLAC, MP3)) == (state != "edited")
    proposals.forget(proposals.find(1, MP3)["id"])  # type: ignore[index]
    # One of Library's actions holds an album only while it is on it (decision 0107).
    job = library.client.app[JOBS_KEY].add(
        "1:sound", "apply", [MP3], {"library": 1, "find": "sound"}
    )
    library.client.app[JOBS_KEY].set_state(job, "paused")
    assert "why" not in await library.plan(MP3, FLAC)
    assert "why" not in await library.plan(FLAC, MP3)


async def test_music_the_curator_can_t_account_for_keeps_a_copy(library: Library) -> None:
    # Written by Use, so it stays in Library whatever is put beside it.
    written: dict[str, Any] = {"release": "rel-a", "changes": [], "cover": None}
    library.client.app[MATCH_KEY].proposals.keep(1, MP3, "applied", [], written, {}, None)
    make(library.music / MP3, None, (9,), kind="mp3", album="Something else")
    await library.check()
    assert "on no track of the release" in (await library.plan(MP3, FLAC))["why"]
    (library.music / MP3 / "09 Song 9.mp3").unlink()
    (library.music / MP3 / "hidden.tta").write_bytes(b"audio of a kind that isn't read")
    await library.check()
    assert "can’t read" in (await library.plan(MP3, FLAC))["why"]


# ── Deleting ─────────────────────────────────────────────────────────────────


async def test_a_copy_goes_and_only_that_copy(library: Library) -> None:
    before = tree(library.music)
    plan = await library.plan(MP3, FLAC)
    assert (plan["files"], plan["moves"], plan["cover"]) == (4, [], False)
    result = await library.delete(MP3, FLAC)
    assert (result["state"], result["deleted"], result["stays"]) == ("deleted", 4, [])
    assert result["bytes"] == plan["bytes"]
    after = tree(library.music)
    assert after == {k: v for k, v in before.items() if not k.startswith(MP3 + "/")}
    assert not (library.music / MP3).exists() and (library.music / "Kite Season").is_dir()
    # The library was checked, and the release is there once.
    assert MP3 not in library.client.app[SERVICE_KEY].libraries.folders(1)
    kinds = [j["kind"] for j in library.client.app[JOBS_KEY].all()[:3]]
    assert kinds == ["report", "scan", "delete-copies"]
    assert (await library.shown())["releases"] == []


async def test_nothing_goes_without_the_confirmation(library: Library) -> None:
    before = tree(library.music)
    status, said = await library.ask(MP3, FLAC, sure=False)
    assert (status, said["error"]) == (422, "unconfirmed")
    item = {"folder": MP3, "keep": FLAC, "move": True, "mark": "x"}
    url = "/api/libraries/1/duplicates/delete"
    for body in ({"items": [item]}, {"items": [item], "confirmed": "yes"}):
        assert (await library.client.post(url, json=body)).status == 400
    await library.idle()
    assert tree(library.music) == before
    assert not any(j["kind"] == "delete-copies" for j in library.client.app[JOBS_KEY].all())


async def test_the_browser_s_word_is_never_enough(library: Library) -> None:
    """Folders that aren't copies, one that keeps itself, both of a pair, and a copy that
    changed since it was shown."""
    before = tree(library.music)
    other = "Tin Roof/Harbour Lights"
    for folder, keep in ((other, FLAC), ("../outside", FLAC), (MP3, other), ("", FLAC)):
        assert "why" in await library.plan(folder, keep)
        assert (await library.ask(folder, keep, mark="x"))[0] == 409
    url = "/api/libraries/1/duplicates/delete"
    one = {"folder": MP3, "keep": FLAC, "move": True, "mark": "x"}
    two = {"folder": FLAC, "keep": MP3, "move": True, "mark": "x"}
    for items in ([one, two], [one, one], [{**one, "keep": MP3}], [], [{**one, "more": 1}]):
        answer = await library.client.post(url, json={"items": items, "confirmed": True})
        assert answer.status == 422
    mark = (await library.plan(MP3, FLAC))["mark"]
    (library.music / MP3 / "liner-notes.pdf").write_bytes(b"added after it was shown")
    status, said = await library.ask(MP3, FLAC, mark=mark)
    assert (status, said["error"]) == (409, "changed")
    # Whether extras move is part of what was shown.
    mark = (await library.plan(MP3, FLAC))["mark"]
    assert (await library.ask(MP3, FLAC, move=False, mark=mark))[0] == 409
    await library.idle()
    after = tree(library.music)
    assert after.pop(f"{MP3}/liner-notes.pdf") and after == before


async def test_a_file_changed_after_the_job_was_queued_keeps_the_copy(library: Library) -> None:
    """Shown, confirmed, queued behind other work; then a file is added to the copy, or the
    one kept goes. Each is looked at again just before."""
    held = library.client.app[JOBS_KEY].add("1", "scan", [FLAC], {"library": 1, "root": "x"})
    library.client.app[JOBS_KEY].set_state(held, "paused")
    for harm, says in (
        (lambda: (library.music / MP3 / "04 New.mp3").write_bytes(b"new"), "changed since"),
        (lambda: (library.music / FLAC / "01 Song 1.flac").unlink(), "copy kept changed"),
    ):
        mark = (await library.plan(MP3, FLAC))["mark"]
        library.client.app[JOBS_KEY].set_state(held, "queued")
        scheduler = library.client.app[SCHEDULER_KEY]
        harm_now = harm
        queue, scheduler.jobs.runnable = scheduler.jobs.runnable, lambda: []  # type: ignore[method-assign]
        status, said = await library.ask(MP3, FLAC, mark=mark)
        assert status == 202, said
        harm_now()
        before = tree(library.music)
        scheduler.jobs.runnable = queue  # type: ignore[method-assign]
        library.client.app[JOBS_KEY].set_state(held, "cancelled")
        await library.idle()
        [came] = await library.came(said["job"]["id"])
        assert came["result"]["state"] == "refused" and says in came["result"]["reason"]
        assert tree(library.music) == before
        (library.music / MP3 / "04 New.mp3").unlink(missing_ok=True)


async def test_what_only_the_copy_has_moves_first(library: Library) -> None:
    here, kept = library.music / MP3, library.music / FLAC
    (here / "liner-notes.pdf").write_bytes(b"notes")
    (here / "Scans").mkdir()
    (here / "Scans" / "back.jpg").write_bytes(picture(400, "red"))
    (here / "booklet.pdf").write_bytes(b"this copy's booklet")
    (kept / "booklet.pdf").write_bytes(b"another booklet")
    (here / "same.pdf").write_bytes(b"in both, under another name")
    (kept / "Same.pdf").write_bytes(b"in both, under another name")
    (here / "rip.log").write_bytes(b"of this copy's own files")
    (here / "cover.jpg").write_bytes(large := picture(1200, "red"))
    small = (kept / "cover.jpg").read_bytes()
    await library.check()
    plan = await library.plan(MP3, FLAC)
    assert plan["lost"]["extras"] == ["Scans/back.jpg", "booklet.pdf", "liner-notes.pdf"]
    assert plan["lost"]["cover"] == {"px": 1200, "kept": 600}
    assert (plan["files"], plan["aside"]) == (5, ["cover (before).jpg"])
    assert plan["own"] == ["rip.log"]
    before = tree(kept)
    result = await library.delete(MP3, FLAC)
    assert result["state"] == "deleted" and not here.exists()
    assert sorted(result["moved"]) == [
        "Scans/back.jpg",
        "booklet (2).pdf",
        "cover.jpg",
        "liner-notes.pdf",
    ]
    after = tree(kept)
    # Nothing there was replaced: the smaller cover has another name, beside the larger one.
    assert after == {
        **before,
        "cover.jpg": large,
        "cover (before).jpg": small,
        "liner-notes.pdf": b"notes",
        "Scans/back.jpg": picture(400, "red"),
        "booklet (2).pdf": b"this copy's booklet",
    }
    assert (kept / "liner-notes.pdf").stat().st_mode & 0o777 == (
        (kept / "01 Song 1.flac").stat().st_mode & 0o777
    )


async def test_without_the_move_everything_goes(library: Library) -> None:
    (library.music / MP3 / "liner-notes.pdf").write_bytes(b"notes")
    before = tree(library.music / FLAC)
    result = await library.delete(MP3, FLAC, move=False)
    assert (result["deleted"], result["moved"]) == (5, [])
    assert tree(library.music / FLAC) == before and not (library.music / MP3).exists()


async def test_a_larger_cover_inside_the_files_comes_too(library: Library) -> None:
    make(library.music / MP3, "rel-a", kind="mp3", inside=900)
    (library.music / FLAC / "cover.jpg").unlink()
    await library.check()
    result = await library.delete(MP3, FLAC)
    assert result["moved"] == ["cover.jpg"]
    assert (library.music / FLAC / "cover.jpg").read_bytes() == picture(900)


async def test_other_music_inside_the_folder_is_never_touched(library: Library) -> None:
    here = library.music / MP3
    make(here / "Another Album", "rel-x", album="Another")
    (here / "Another Album" / "notes.pdf").write_bytes(b"its own")
    make(here / "deep" / "er", None, album="Unknown")
    (here / "Scans").mkdir()
    (here / "Scans" / "cover.jpg").write_bytes(b"a scan")
    await library.check()
    plan = await library.plan(MP3, FLAC, move=False)
    assert (plan["files"], plan["leave"]) == (5, ["Another Album", "deep"])
    inside = {**tree(here / "Another Album"), **tree(here / "deep")}
    result = await library.delete(MP3, FLAC, move=False)
    assert (result["state"], result["deleted"], result["gone"]) == ("deleted", 5, False)
    assert {p.name for p in here.iterdir()} == {"Another Album", "deep"}
    assert {**tree(here / "Another Album"), **tree(here / "deep")} == inside


async def test_an_album_of_disc_folders_goes_whole(library: Library) -> None:
    box = library.music / "Box"
    for n in (1, 2):
        make(box / f"CD{n}", "rel-c", disc=n, kind="mp3", album="Long Way")
        make(library.music / "Kept", "rel-c", disc=n, album="Long Way")
        for path in (library.music / "Kept").glob("0*.flac"):
            path.rename(path.with_name(f"{n}-{path.name}"))
    (box / "booklet.pdf").write_bytes(b"booklet")
    (box / "CD2" / "inlay.pdf").write_bytes(b"inlay")
    await library.check()
    assert ("Box", "Kept") in folders(await library.shown())
    result = await library.delete("Box", "Kept")
    assert result["state"] == "deleted" and not box.exists()
    assert sorted(result["moved"]) == ["booklet.pdf", "inlay.pdf"]
    assert "Box/CD1" not in library.client.app[SERVICE_KEY].libraries.folders(1)
    assert len(list((library.music / "Kept").glob("*.flac"))) == 6


async def test_a_read_only_file_stays_and_is_named(library: Library) -> None:
    held = library.music / MP3 / "02 Song 2.mp3"
    held.chmod(0o444)
    shown = await library.plan(MP3, FLAC)
    assert (shown["locked"], shown["files"]) == (["02 Song 2.mp3"], 3)
    result = await library.delete(MP3, FLAC)
    assert (result["state"], result["deleted"]) == ("partly deleted", 3)
    assert result["stays"] == [{"file": "02 Song 2.mp3", "why": "it is marked read-only"}]
    assert [p.name for p in (library.music / MP3).iterdir()] == ["02 Song 2.mp3"]
    # What is left is what the library has of it now.
    libraries = library.client.app[SERVICE_KEY].libraries
    assert list(libraries.indexed(1, MP3)) == ["02 Song 2.mp3"]


async def test_a_file_shown_as_staying_stays_though_its_mark_is_gone(library: Library) -> None:
    """The user was told it stays, so it does, whatever happens to its mark meanwhile."""
    held = library.music / MP3 / "02 Song 2.mp3"
    held.chmod(0o444)
    params = library.worker(MP3, FLAC)
    held.chmod(0o644)
    said = await asyncio.to_thread(delete_copy, MP3, params, Slots())  # type: ignore[arg-type]
    assert [s["file"] for s in said["stays"]] == ["02 Song 2.mp3"] and held.exists()


async def test_what_the_curator_kept_for_the_copy_goes_with_it(library: Library) -> None:
    """Its undo records, finds and marks; the kept album's stay, and
    nothing offers an undo of the delete."""
    match = library.client.app[MATCH_KEY]
    for folder in (MP3, FLAC):
        album = match.libraries.album(1, folder)
        assert album is not None
        changes = [
            {
                "file": f["name"],
                "tags": [{"field": "genre", "from": None, "to": "Folk"}],
                "path": {"from": "x", "to": f"{folder} (new)/{f['name']}"},
            }
            for f in album["files"]
        ]
        chosen = {"release": "rel-a", "changes": changes, "cover": None}
        match.proposals.keep(1, folder, "edited", [], chosen, {}, None)
    listed = (await (await library.client.get("/api/libraries/1/proposals")).json())["proposals"]
    ids = [p["id"] for p in listed]
    asked = await library.client.post("/api/libraries/1/apply", json={"proposals": ids})
    wrote = (await asked.json())["job"]["id"]
    await library.idle()
    mine, kept = f"{MP3} (new)", f"{FLAC} (new)"
    conn = match.libraries.conn
    for folder in (mine, kept):
        for table, columns, values in (
            ("sound", "state, result, analysed", ("proposed", "{}", "now")),
            ("lyrics", "state, result, looked", ("proposed", "{}", "now")),
            ("ignored", "name, created", ("x.mp3", "now")),
            ("folder_hints", "hint, created", ("whole", "now")),
            ("kept_copies", "release, created", ("rel-z", "now")),
        ):
            marks = ", ".join("?" * (2 + len(values)))
            conn.execute(
                f"INSERT INTO {table} (library_id, folder, {columns}) VALUES ({marks})",
                (1, folder, *values),
            )
    undo = library.client.app[APPLY_KEY].undo
    assert undo.folders(wrote) == [MP3, FLAC]  # the last written first
    assert (await library.plan(mine, kept))["written"] is True
    result = await library.delete(mine, kept)
    assert result["state"] == "deleted"
    # The write can be undone for the album kept alone, by the name it had then.
    assert undo.folders(wrote) == [FLAC]
    for table in (
        "proposals",
        "sound",
        "lyrics",
        "ignored",
        "folder_hints",
        "kept_copies",
    ):
        assert library.rows(table, mine) == 0, table
        assert library.rows(table, kept) == 1, table
    [job] = [j for j in library.client.app[JOBS_KEY].all() if j["kind"] == "delete-copies"]
    assert job["name"] == {"act": "Delete", "what": "1 folder from disk"}
    assert (await library.client.post(f"/api/jobs/{job['id']}/undo", json={})).status == 404


async def test_the_log_has_counts_and_numbers_only(library: Library) -> None:
    (library.music / MP3 / "02 Song 2.mp3").chmod(0o444)
    (library.music / MP3 / "liner-notes.pdf").write_bytes(b"notes")
    await library.delete(MP3, FLAC)
    entries = (library.root / "config" / "logs").glob("*.jsonl")
    log = "".join(p.read_text(encoding="utf-8") for p in entries)
    assert "confirmed: delete 1 folder from disk" in log
    assert "deleted in part: 1 file couldn’t be deleted" in log
    for name in ("Paper Lanterns", "Kite Season", "02 Song", "liner-notes"):
        assert name not in log


async def test_copies_gone_from_a_watched_folder_s_writes_go_too(library: Library) -> None:
    """An album that came from a watched folder was written by that one's library."""
    service = library.client.app[DUPLICATES_KEY]
    conn = service.libraries.conn
    other = service.libraries.add(library.root / "watched", "move", library.music, ["lyrion"])
    for path in (f"{MP3}/01 Song 1.mp3", f"{FLAC}/01 Song 1.flac"):
        conn.execute(
            "INSERT INTO undo (job_id, library_id, folder, action, path_before, path_after,"
            " detail, images, state, created) VALUES (99, ?, 'came', 'move', '/x', ?, '{}',"
            " '[]', 'written', 'now')",
            (other, str(library.music / path)),
        )
    assert (await library.plan(MP3, FLAC))["written"] is True
    await library.delete(MP3, FLAC)
    left = [str(r[0]) for r in conn.execute("SELECT path_after FROM undo")]
    assert left == [str(library.music / FLAC / "01 Song 1.flac")]


# ── Keep both ────────────────────────────────────────────────────────────────


async def keep(library: Library, on: bool = True) -> int:
    answer = await library.client.post(
        "/api/libraries/1/duplicates/keep", json={"release": "rel-a", "on": on}
    )
    return answer.status


async def test_copies_kept_aren_t_listed_until_a_third_comes(library: Library) -> None:
    assert await keep(library) == 200
    shown = await library.shown()
    assert shown["releases"] == []
    assert [(k["title"], sorted(k["folders"])) for k in shown["kept"]] == [
        ("Paper Lanterns", sorted([FLAC, MP3]))
    ]
    make(library.music / "Third", "rel-a", (1, 2), kind="mp3")
    await library.check()
    assert len(folders(await library.shown())) == 3
    assert await keep(library) == 200 and (await library.shown())["releases"] == []
    # And listed again when the user says so.
    assert await keep(library, on=False) == 200
    assert len(folders(await library.shown())) == 3
    assert (
        await library.client.post(
            "/api/libraries/1/duplicates/keep", json={"release": "rel-b", "on": True}
        )
    ).status == 409


async def test_kept_beside_one_in_library_a_folder_is_no_longer_to_do(library: Library) -> None:
    make(library.music / IN, None)
    make(library.music / "incoming/Other", None, album="Other")
    await library.check()
    library.identified(IN)

    async def rows() -> tuple[int, dict[str, bool]]:
        match = library.client.app[MATCH_KEY]
        todo = match.to_identify(1, match.proposals.counts(1)[1])
        listed = (await (await library.client.get("/api/libraries/1/matches")).json())["rows"]
        return todo, {r["folder"]: r["keeps"] for r in listed if r["place"] == "identify"}

    assert await rows() == (2, {IN: False, "incoming/Other": False})
    await keep(library)
    assert await rows() == (1, {IN: True, "incoming/Other": False})
    await keep(library, on=False)
    assert await rows() == (2, {IN: False, "incoming/Other": False})


async def paired(library: Library, better: str = "incoming/flac") -> MatchService:
    """Two copies in Identify, and none in Library: a FLAC one and an MP3 one."""
    for folder in (FLAC, MP3):
        shutil.rmtree(library.music / folder)
    copies = {better: "flac", "incoming/mp3": "mp3"}
    for folder, kind in copies.items():
        make(library.music / folder, None, kind=kind)
    await library.check()
    match = library.client.app[MATCH_KEY]
    if better not in match.albums(1):  # loaded before such folders were left out
        files = [scan.read_file(p) for p in sorted((library.music / better).iterdir())]
        match.libraries.moved(1, better, better, files, None)
    for folder, kind in copies.items():
        library.identified(folder, kind=kind)
        found = match.proposals.find(1, folder)
        assert found is not None
        for change in found["chosen"]["changes"]:
            change["path"] = {
                "from": "x",
                "to": f"Kite Season/2012 - Paper Lanterns/{change['file']}",
            }
        match.proposals.restore(found["id"], "sure", found["chosen"], found["detail"])
    match.pairs(1)
    assert match.proposals.states(1) == {better: "sure", "incoming/mp3": "left"}
    return match


async def test_two_in_identify_one_can_go_or_both_stay_as_before(library: Library) -> None:
    """Same new folder (0075) leaves one where it is; once its better copy is deleted it
    waits for Use as it did. Kept both, the two go on as before."""
    match = await paired(library)
    shown = await library.shown()
    assert folders(shown) == [("incoming/flac", None), ("incoming/mp3", "incoming/flac")]
    assert [c["pair"]["best"] for c in shown["releases"][0]["copies"]] == [True, False]
    assert [(c["how"], c["among"], c["beside"]) for c in shown["releases"][0]["copies"]] == [
        ("sure", None, None),
        ("sure", "incoming/flac", None),
    ]
    assert await keep(library) == 200
    # The copy left as it is is listed under Kept copies, and isn't to do.
    assert match.to_identify(1, match.proposals.counts(1)[1]) == 1
    assert await keep(library, on=False) == 200
    # The user keeps the MP3: it is ready for Use again, and wasn't written to.
    plan = await library.plan("incoming/flac", "incoming/mp3")
    assert (plan["written"], plan["place"]) == (False, "identify")
    before = tree(library.music / "incoming/mp3")
    result = await library.delete("incoming/flac", "incoming/mp3")
    assert result["state"] == "deleted"
    assert match.proposals.states(1) == {"incoming/mp3": "sure"}
    assert tree(library.music / "incoming/mp3") == before


@pytest.mark.parametrize("better", ["incoming/flac", "#recycle/flac"])
async def test_a_copy_left_for_one_a_check_forgot_waits_for_use_again(
    library: Library, better: str
) -> None:
    """Deleted by another program, or in a recycle bin, which a check leaves out."""
    match = await paired(library, better)
    if better.startswith("incoming"):
        shutil.rmtree(library.music / better)
    await library.check()
    assert match.albums(1) == ["Tin Roof/Harbour Lights", "incoming/mp3"]
    found = match.proposals.find(1, "incoming/mp3")
    assert found is not None and (found["state"], found["detail"].get("pair")) == ("sure", None)
    # Written before, it is no copy either, but where a folder's albums move on once written.
    gone = match.proposals.find(1, better)
    assert gone is not None
    match.proposals.set_state(gone["id"], "applied", gone["detail"])
    match.pairs(1)
    assert match.proposals.states(1)["incoming/mp3"] == "sure"
    match.libraries.conn.execute("UPDATE libraries SET mode = 'move'")
    match.pairs(1)
    assert match.proposals.states(1)["incoming/mp3"] == "left"


# ── Where it isn't offered ───────────────────────────────────────────────────


async def test_libraries_that_don_t_offer_it_say_so(library: Library) -> None:
    libraries = library.client.app[SERVICE_KEY].libraries
    body = {"items": [{"folder": MP3, "keep": FLAC, "move": True}]}

    async def says(reason: str) -> None:
        shown = await library.shown()
        assert (shown["offered"], shown["why"]) == (False, NOT_OFFERED[reason])
        answer = await library.client.post("/api/libraries/1/duplicates/plan", json=body)
        assert (answer.status, (await answer.json())["message"]) == (409, NOT_OFFERED[reason])
        assert (await library.ask(MP3, FLAC, mark="x"))[0] == 409

    (library.root / "clean").mkdir()
    libraries.set_mode(1, "copy", library.root / "clean")
    await says("copy")
    libraries.set_mode(1, "inplace", None)
    libraries.conn.execute("UPDATE libraries SET watched_for = 2 WHERE id = 1")
    await says("watched")
    libraries.conn.execute("UPDATE libraries SET watched_for = NULL WHERE id = 1")
    library.music.chmod(0o555)
    try:
        await says("readonly")
    finally:
        library.music.chmod(0o755)
    assert (await library.shown())["offered"] is True


# ── A stop half-way ──────────────────────────────────────────────────────────


async def test_a_worker_that_dies_half_way_is_told_as_it_is(library: Library) -> None:
    await library.client.close()
    library.client = await library.start({"delete-copies": "copies_for_tests:dies"})
    status, said = await library.ask(MP3, FLAC)
    assert status == 202
    await library.idle()
    [came] = await library.came(said["job"]["id"])
    left = sorted(p.name for p in (library.music / MP3).iterdir())
    assert (came["result"]["state"], came["result"]["deleted"]) == ("partly deleted", 2)
    assert [s["file"] for s in came["result"]["stays"]] == left and len(left) == 2
    # It isn't gone on with by itself: the user looks at what is left, and decides.
    assert library.client.app[JOBS_KEY].get(said["job"]["id"])["units"]["failed"] == 1  # type: ignore[index]


async def test_after_a_restart_only_what_was_shown_goes(library: Library) -> None:
    """The service stops after two files. Meanwhile a file is added to the folder and one
    changes: on its return neither goes, nor anything else of that copy."""
    await library.client.close()
    library.client = await library.start({"delete-copies": "copies_for_tests:hangs"})
    status, said = await library.ask(MP3, FLAC)
    assert status == 202
    for _ in range(400):
        if len(list((library.music / MP3).iterdir())) == 2:
            break
        await asyncio.sleep(0.05)
    await library.client.close()
    there = sorted((library.music / MP3).iterdir())
    assert len(there) == 2
    (library.music / MP3 / "added.pdf").write_bytes(b"never shown")
    library.client = await library.start()
    await library.idle()
    [came] = await library.came(said["job"]["id"])
    assert (
        came["result"]["state"] == "partly deleted" and "changed since" in came["result"]["reason"]
    )
    assert came["result"]["deleted"] == 2
    assert sorted((library.music / MP3).iterdir()) == sorted(
        [*there, library.music / MP3 / "added.pdf"]
    )


async def test_after_a_restart_the_rest_of_the_plan_goes(library: Library) -> None:
    await library.client.close()
    library.client = await library.start({"delete-copies": "copies_for_tests:hangs"})
    (library.music / MP3 / "liner-notes.pdf").write_bytes(b"notes")
    status, said = await library.ask(MP3, FLAC)
    assert status == 202
    for _ in range(400):
        if len(list((library.music / MP3).iterdir())) == 3:
            break
        await asyncio.sleep(0.05)
    await library.client.close()
    library.client = await library.start()
    await library.idle()
    [came] = await library.came(said["job"]["id"])
    assert (came["result"]["state"], came["result"]["deleted"]) == ("deleted", 4)
    assert came["result"]["moved"] == ["liner-notes.pdf"]
    assert (library.music / FLAC / "liner-notes.pdf").read_bytes() == b"notes"
    assert not (library.music / MP3).exists()


async def test_cancelled_the_copy_it_is_on_is_still_told(library: Library) -> None:
    """Cancelled during the first of two, the job finishes that one, and only then says what
    came of them; the library is checked after it, and the second copy is untouched."""
    second = "Kite Season/Paper Lanterns [AAC]"
    make(library.music / second, "rel-a", kind="m4a")
    await library.check()
    await library.client.close()
    library.client = await library.start({"delete-copies": "copies_for_tests:slow"})
    items = [
        {"folder": f, "keep": FLAC, "move": True, "mark": (await library.plan(f, FLAC))["mark"]}
        for f in (MP3, second)
    ]
    answer = await library.client.post(
        "/api/libraries/1/duplicates/delete", json={"items": items, "confirmed": True}
    )
    job = (await answer.json())["job"]["id"]
    said = f"/api/libraries/1/duplicates/deleted/{job}"
    for _ in range(100):
        if library.client.app[SCHEDULER_KEY].current.get(job):
            break
        await asyncio.sleep(0.02)
    assert (await library.client.post(f"/api/jobs/{job}/cancel", json={})).status == 200
    assert (await (await library.client.get(said)).json())["ended"] is False
    for _ in range(100):
        now = await (await library.client.get(said)).json()
        if now["ended"]:
            break
        await asyncio.sleep(0.05)
    assert [(c["folder"], (c["result"] or {}).get("state")) for c in now["copies"]] == [
        (MP3, "deleted"),
        (second, None),
    ]
    assert not (library.music / MP3).exists() and len(tree(library.music / second)) == 3
    await library.idle()
    after = [j["kind"] for j in library.client.app[JOBS_KEY].latest(20) if j["id"] > job]
    assert "scan" in after


async def test_cancelled_and_stopped_it_is_told_as_it_is(library: Library) -> None:
    """Cancelled while it deletes, then the service stops: nothing more is deleted, and the
    copy is told as it is on the disk, not as never begun."""
    await library.client.close()
    library.client = await library.start({"delete-copies": "copies_for_tests:hangs"})
    _, said = await library.ask(MP3, FLAC)
    for _ in range(400):
        if len(list((library.music / MP3).iterdir())) == 2:
            break
        await asyncio.sleep(0.05)
    assert (await library.client.post(f"/api/jobs/{said['job']['id']}/cancel", json={})).ok
    await library.client.close()
    left = tree(library.music / MP3)
    library.client = await library.start()
    await library.idle()
    [came] = await library.came(said["job"]["id"])
    assert (came["result"]["state"], came["result"]["deleted"]) == ("partly deleted", 2)
    assert tree(library.music / MP3) == left and len(left) == 2


async def test_a_stop_just_after_it_ended_changes_nothing_said(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The copy is deleted and the service stops before the rest is put in order: on its
    return what came of it is as it was, never that nothing was deleted."""
    service = library.client.app[DUPLICATES_KEY]

    def stops(*_args: Any) -> None:
        raise RuntimeError("the service stopped")

    with monkeypatch.context() as patched:
        patched.setattr(service, "forget", stops)
        status, said = await library.ask(MP3, FLAC)
        assert status == 202
        await library.idle()
    job = said["job"]["id"]
    [first] = await library.came(job)
    assert first["result"]["state"] == "deleted" and not (library.music / MP3).exists()
    hooks, of = delete_hooks(service), {"id": job, "params": {"library": 1}}
    assert hooks.prepare is not None and hooks.record is not None
    came = delete_copy("", hooks.prepare(of, MP3), Slots())  # type: ignore[arg-type]
    kept = hooks.record(of, MP3, "done", came)
    assert (kept["state"], kept["deleted"]) == ("deleted", 4)
    [again] = await library.came(job)
    assert {k: v for k, v in first["result"].items() if k != "left"} == again["result"]
    assert MP3 not in library.client.app[SERVICE_KEY].libraries.folders(1)


# ── Hostile disks, against the worker itself ─────────────────────────────────


def refused(given: dict[str, Any], says: str, before: Sequence[tuple[Path, Any]]) -> None:
    result = delete_copy("", given, Slots())  # type: ignore[arg-type]
    assert result["state"] == "refused" and says in result["reason"], result
    for folder, was in before:
        assert tree(folder) == was


async def test_the_same_folder_twice_is_never_deleted(library: Library) -> None:
    """One folder reached by two names: a link, a hard link of each file, and, where the
    disk's numbers don't tell, a file made in one that shows in the other."""
    given = library.worker(MP3, FLAC, move=False)
    here, kept = library.music / MP3, library.music / FLAC
    was = [(library.music, tree(library.music))]
    refused({**given, "plan": {**given["plan"], "keep": MP3}}, "same place", was)
    # The copy to delete is a link to the one kept.
    away = library.root / "away"
    here.rename(away)
    here.symlink_to(kept, target_is_directory=True)
    refused(given, "through a link", [(kept, tree(kept)), (away, tree(away))])
    here.unlink()
    # A folder above it is one.
    away.rename(here)
    (library.music / "Kite Season").rename(library.music / "Real")
    (library.music / "Kite Season").symlink_to("Real", target_is_directory=True)
    refused(given, "through a link", [(library.music / "Real", tree(library.music / "Real"))])
    (library.music / "Kite Season").unlink()
    (library.music / "Real").rename(library.music / "Kite Season")
    # The kept copy's files are the very files of this one.
    for path in kept.glob("*.flac"):
        path.unlink()
    for path in here.glob("*.mp3"):
        os.link(path, kept / path.name)
    await library.check()
    given = library.worker(MP3, FLAC, move=False)
    was = [(library.music, tree(library.music))]
    refused(given, "same files on the disk", was)
    # Where the disk's numbers don't tell, as on some network shares, a file made in one
    # folder that shows in the other does; and it doesn't stay.
    copy = deleting._Copy(given, Slots())  # type: ignore[arg-type]
    here_twice = [deleting.open_folder(library.music, MP3) for _ in range(2)]
    try:
        with pytest.raises(deleting.Refused, match="same place"):
            copy._probe(here_twice[0], here_twice[1:])
        copy._probe(here_twice[0], [])
    finally:
        for fd in here_twice:
            os.close(fd)
    assert tree(library.music) == was[0][1]


async def test_links_go_as_links_and_what_they_point_at_stays(library: Library) -> None:
    here = library.music / MP3
    outside = library.root / "outside"
    make(outside / "Precious", "rel-x")
    (outside / "one.pdf").write_bytes(b"precious")
    (here / "folder link").symlink_to(outside / "Precious", target_is_directory=True)
    (here / "one.pdf").symlink_to(outside / "one.pdf")
    (here / "nowhere").symlink_to(library.root / "not there")
    was = tree(outside)
    plan = await library.plan(MP3, FLAC)
    assert (plan["files"], plan["links"], plan["moves"]) == (7, 3, [])
    result = await library.delete(MP3, FLAC)
    assert (result["state"], result["deleted"]) == ("deleted", 7)
    assert not here.exists() and tree(outside) == was


async def test_the_kept_copy_is_read_to_its_end_and_compared(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = library.worker(MP3, FLAC)
    kept = library.music / FLAC
    one = kept / "01 Song 1.flac"
    times = one.stat()

    def again() -> list[tuple[Path, Any]]:
        return [(library.music, tree(library.music))]

    # Another release under the same size and time, as a tagger that keeps them writes.
    media = MediaFile(str(one))
    media.mb_albumid = "rel-z"
    media.save()
    os.utime(one, ns=(times.st_atime_ns, times.st_mtime_ns))
    assert one.stat().st_size == times.st_size
    refused(given, "copy kept changed", again())
    media.mb_albumid = "rel-a"
    media.save()
    refused(given, "copy kept changed", again())  # its time says it was written to
    os.utime(one, ns=(times.st_atime_ns, times.st_mtime_ns))
    # A disk that doesn't give a file back.
    real = os.read

    def failing(fd: int, count: int) -> bytes:
        if os.readlink(f"/proc/self/fd/{fd}") == str(one):
            raise OSError(5, "Input/output error")
        return real(fd, count)

    with monkeypatch.context() as broken:
        broken.setattr(os, "read", failing)
        refused(given, "can’t be read", again())
    # A track gone, then the whole folder.
    one.rename(library.root / "01.flac")
    refused(given, "copy kept changed", again())
    kept.rename(library.root / "kept")
    refused(given, "isn’t there any more", again())
    (library.root / "kept").rename(kept)
    (library.root / "01.flac").rename(one)
    assert delete_copy("", given, Slots())["state"] == "deleted"  # type: ignore[arg-type]


async def test_a_copy_that_changed_isn_t_touched(library: Library) -> None:
    here = library.music / MP3
    one = here / "01 Song 1.mp3"
    given = library.worker(MP3, FLAC)
    (here / "new.txt").write_bytes(b"added")
    refused(given, "changed since", [(library.music, tree(library.music))])
    (here / "new.txt").unlink()
    make(here / "Another", "rel-x")
    refused(given, "changed since", [(library.music, tree(library.music))])
    for path in (here / "Another").iterdir():
        path.unlink()
    (here / "Another").rmdir()
    os.utime(one, ns=(1, 1))
    refused(given, "changed since", [(library.music, tree(library.music))])
    here.rename(library.root / "moved away")
    refused(given, "isn’t there any more", [(library.music, tree(library.music))])


async def test_a_move_that_fails_leaves_both_as_they_were(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    here, kept = library.music / MP3, library.music / FLAC
    (here / "a.pdf").write_bytes(b"first")
    (here / "Scans").mkdir()
    (here / "Scans" / "b.pdf").write_bytes(b"second")
    (here / "cover.jpg").write_bytes(picture(1200, "red"))
    await library.check()
    given = library.worker(MP3, FLAC)
    was = [(library.music, tree(library.music))]
    # A name taken since it was shown is never written over.
    (kept / "a.pdf").write_bytes(b"someone else's")
    with_it = [(library.music, tree(library.music))]
    refused(given, "in the copy kept now", with_it)
    (kept / "a.pdf").unlink()
    # The disk fills up at each step in turn: the copies, the smaller cover's new name, and
    # the larger one's place.
    real, asked = deleting._named, [0]
    for step in range(4):
        asked[0] = 0

        def full(source: Path, target: Path, step: int = step) -> None:
            asked[0] += 1
            if asked[0] == step + 1:
                raise OSError(28, "No space left on device")
            real(source, target)

        monkeypatch.setattr(deleting, "_named", full)
        refused(given, "no space left on device", was)
        assert asked[0] > step
        assert not (kept / "Scans").exists()
    monkeypatch.setattr(deleting, "_named", real)
    assert delete_copy("", given, Slots())["state"] == "deleted"  # type: ignore[arg-type]


async def test_a_crash_between_the_move_and_the_delete(library: Library) -> None:
    """Everything is moved, nothing deleted, and the machine stops. On return the files
    moved are known for what they are, and the rest goes; or, if the copy changed
    meanwhile, or it can't be deleted any more by what the curator knows, what was moved is
    taken out again and nothing is deleted."""
    here, kept = library.music / MP3, library.music / FLAC
    (here / "a.pdf").write_bytes(b"only here")
    (here / "cover.jpg").write_bytes(large := picture(1200, "red"))
    await library.check()
    was_here, was_kept = tree(here), tree(kept)
    for changed in ("known", "added", ""):
        given = library.worker(MP3, FLAC)
        slots = Slots(end_at="deleting")
        with pytest.raises(KeyboardInterrupt):
            delete_copy("", given, slots)  # type: ignore[arg-type]
        assert slots.said == ["moving", "deleting"]
        assert tree(here) == was_here and (kept / "a.pdf").read_bytes() == b"only here"
        given["phase"] = "moving"
        if changed == "known":
            result = delete_copy("", {**given, "refused": "no more."}, Slots())  # type: ignore[arg-type]
            assert result == {"state": "refused", "reason": "no more."}
            assert (tree(here), tree(kept)) == (was_here, was_kept)
            continue
        if changed:
            (here / "b.pdf").write_bytes(b"added")
            result = delete_copy("", given, Slots())  # type: ignore[arg-type]
            assert result["state"] == "refused"
            (here / "b.pdf").unlink()
            assert (tree(here), tree(kept)) == (was_here, was_kept)
            continue
        result = delete_copy("", given, Slots())  # type: ignore[arg-type]
        assert (result["state"], sorted(result["moved"])) == ("deleted", ["a.pdf", "cover.jpg"])
        assert not here.exists()
        assert tree(kept) == {
            **was_kept,
            "a.pdf": b"only here",
            "cover.jpg": large,
            "cover (before).jpg": was_kept["cover.jpg"],
        }


async def test_a_file_whose_moved_copy_isn_t_there_stays(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    here, kept = library.music / MP3, library.music / FLAC
    (here / "a.pdf").write_bytes(b"only here")
    given = library.worker(MP3, FLAC)
    real = deleting._Copy.delete

    def late(copy: Any) -> None:
        (kept / "a.pdf").unlink()  # someone else takes it out again
        real(copy)

    monkeypatch.setattr(deleting._Copy, "delete", late)
    result = delete_copy("", given, Slots())  # type: ignore[arg-type]
    assert result["stays"] == [{"file": "a.pdf", "why": "its copy in the folder kept isn’t there"}]
    assert tree(here) == {"a.pdf": b"only here"}


async def test_the_curator_stops_if_the_kept_copy_goes_meanwhile(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = library.worker(MP3, FLAC)
    real, count = deleting._Copy._gone, [0]

    def gone(copy: Any, one: Any, moved: Any) -> str:
        count[0] += 1
        if count[0] == 2:  # the cover and one track went
            (library.music / FLAC / "03 Song 3.flac").unlink()
        return str(real(copy, one, moved))

    monkeypatch.setattr(deleting._Copy, "_gone", gone)
    result = delete_copy("", given, Slots())  # type: ignore[arg-type]
    assert (result["state"], result["deleted"]) == ("partly deleted", 2)
    assert "so the curator stopped" in result["reason"]
    assert len(list((library.music / MP3).glob("*.mp3"))) == 2


async def test_a_folder_the_curator_may_not_change_is_left_whole(library: Library) -> None:
    here = library.music / MP3
    given = library.worker(MP3, FLAC)
    here.chmod(0o555)
    try:
        refused(given, "isn’t allowed to change its folder", [(library.music, tree(library.music))])
    finally:
        here.chmod(0o755)
