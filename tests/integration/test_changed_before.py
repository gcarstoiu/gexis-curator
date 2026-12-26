# SPDX-License-Identifier: GPL-3.0-or-later
"""Folders whose files changed after they were identified, and before the curator noted that:
found once, at the first start that can, in what the version before kept."""

import json
import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from audio_for_tests import make
from test_by_hand import Curator, never_breached

from gexis_curator import changed_before
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY
from gexis_curator.settings import Settings

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
KINDS = {"match": "kinds_for_tests:gated_match", "pick": "kinds_for_tests:busy_pick"}
BEFORE, THEN, SINCE = (f"2026-12-26T0{hour}:00:00+00:00" for hour in (1, 2, 3))
ALBUMS = ("Amber", "Birch", "Cedar", "Dune", "Hard", "Quiet", "Tide/CD1", "Tide/CD2", "Zinc")


@pytest.fixture
async def curator(aiohttp_client: ClientMaker, tmp_path: Path) -> Curator:
    """Every album identified at THEN, each of its two files read at BEFORE that."""
    music = tmp_path / "music"
    for album in ALBUMS:
        for n in (1, 2):
            make(music / album / f"{n:02d}.mp3", title=f"Song {n}", album=album)
    (tmp_path / "config").mkdir()
    (tmp_path / "gate").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=KINDS)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    made = Curator(client, music)
    await made.scan()
    await made.match(*(a for a in ALBUMS if "/" not in a), "Tide")
    await made.idle()
    conn = client.app[JOBS_KEY].conn
    conn.execute("UPDATE files SET read_at = ?", (BEFORE,))
    conn.execute("UPDATE units SET finished = ?", (THEN,))
    return made


def conn_of(curator: Curator) -> sqlite3.Connection:
    return curator.client.app[JOBS_KEY].conn


async def changes(curator: Curator) -> None:
    """A check finds what changed on the disk, as the version before did: noting nothing."""
    curator.client.app[MATCH_KEY].libraries.noticed = lambda *_: None
    fresh = "SELECT folder, name, size, mtime_ns FROM files"
    had = set(conn_of(curator).execute(fresh))
    await curator.scan()
    for folder, name, *_ in set(conn_of(curator).execute(fresh)) - had:
        read(curator, folder, name)


def read(curator: Curator, folder: str, name: str | None = None) -> None:
    """One file's row, or every one of a folder's, as written since the album was identified."""
    conn_of(curator).execute(
        "UPDATE files SET read_at = ? WHERE folder = ? AND name = IFNULL(?, name)",
        (SINCE, folder, name),
    )


def wrote(curator: Curator, kind: str, folder: str, **result: Any) -> None:
    """A job of the version before that wrote to an album since."""
    jobs = curator.client.app[JOBS_KEY]
    job = jobs.add("1:you", kind, [folder], {"library": 1})
    conn_of(curator).execute(
        "UPDATE units SET state = 'done', finished = ?, result = ? WHERE job_id = ?",
        (SINCE, json.dumps({"state": "applied", **result}), job),
    )
    jobs.set_state(job, "finished")


async def start(curator: Curator) -> dict[str, tuple[int, bool]]:
    """What the first start with this finds: each row's number, and whether it is known."""
    settings = Settings(conn_of(curator))
    conn_of(curator).execute("DELETE FROM settings WHERE key = ?", (changed_before.KEY,))
    await changed_before.once(curator.client.app)
    assert settings.get(changed_before.KEY) is True
    return await said(curator)


async def said(curator: Curator) -> dict[str, tuple[int, bool]]:
    rows = await curator.rows()
    return {f: (r["changed"], r["changed_all"]) for f, r in rows.items() if r["changed"]}


async def test_what_changed_before_is_found_with_its_files(curator: Curator) -> None:
    make(curator.music / "Amber" / "03.mp3", title="A third", album="Amber")
    (curator.music / "Hard" / "01.mp3").touch()
    make(curator.music / "Tide" / "CD2" / "03.mp3", title="A third", album="Tide")
    (curator.music / "Zinc" / "02.mp3").unlink()  # gone, which alone is no change of its files
    await changes(curator)
    assert await said(curator) == {}
    assert await start(curator) == {"Amber": (1, False), "Hard": (1, False), "Tide": (1, False)}
    assert curator.kept("Tide")["detail"]["changed"] == ["CD2/03.mp3"]
    # Use all leaves it out, and identified again it is as any other.
    amber = curator.kept("Amber")["id"]
    status, answer = await curator.ask("/api/libraries/1/use", {"proposals": [amber]})
    assert (status, answer["error"]) == (409, "changed")
    await curator.match("Amber")
    await curator.idle()
    assert "Amber" not in await said(curator)


async def test_a_folder_read_again_whole_says_no_number(curator: Curator) -> None:
    """An update that read every file once more, or a program that wrote to them all: how many
    changed can't be told, but for a file its release was never set against."""
    for folder in ("Amber", "Birch"):
        (curator.music / folder / "01.mp3").touch()
    make(curator.music / "Cedar" / "03.mp3", title="A third", album="Cedar")
    (curator.music / "Dune" / "02.mp3").unlink()
    await changes(curator)
    store = curator.client.app[MATCH_KEY].proposals
    for folder in ("Birch", "Cedar", "Dune", "Hard"):
        read(curator, folder)
        found = curator.kept(folder)
        on = [{"file": f"{n:02d}.mp3", "track": n} for n in (1, 2)]
        candidates = [{**c, "files": on, "extra_files": []} for c in found["candidates"]]
        store.keep(
            1,
            folder,
            found["state"],
            candidates,
            found["chosen"],
            found["detail"],
            store.job_of(found["id"]),
        )
    # Dune only lost a file, and Hard is as it was, though both were read again.
    assert await start(curator) == {"Amber": (1, False), "Birch": (2, True), "Cedar": (1, False)}


async def test_what_the_curator_wrote_itself_is_no_change(curator: Curator) -> None:
    """The version before didn't always note its own writing as such: a track of another album
    written in this folder, a cover in an album of disc folders, an Undo of an album identified
    again since. And one that couldn't be written had its files put back."""
    for folder in ("Amber", "Birch", "Cedar", "Quiet", "Tide/CD1", "Zinc"):
        (curator.music / folder / "01.mp3").touch()
    await changes(curator)
    wrote(curator, "apply", "Amber", to="Amber", cover_only=True)
    wrote(curator, "undo", "Birch", state="undone")
    wrote(curator, "apply", "Old name", **{"from": "Old name", "to": "Cedar"})
    wrote(curator, "apply", "North", to="North", read=["North", "Quiet"])
    wrote(curator, "apply", "Tide", to="Tide", cover_only=True)
    zinc = curator.kept("Zinc")
    curator.client.app[MATCH_KEY].proposals.set_state(
        zinc["id"], "sure", {**zinc["detail"], "apply_error": "The disk is full."}
    )
    assert await start(curator) == {}
    # What it wrote before it was identified counts for nothing.
    conn_of(curator).execute(
        "UPDATE units SET finished = ? WHERE job_id IN (SELECT id FROM jobs WHERE kind = 'undo')",
        (BEFORE,),
    )
    assert await start(curator) == {"Birch": (1, False)}


async def test_it_is_looked_for_once_only_and_all_or_nothing(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    for folder in ("Amber", "Birch"):
        (curator.music / folder / "01.mp3").touch()
    await changes(curator)
    app, settings = curator.client.app, Settings(conn_of(curator))
    assert settings.get(changed_before.KEY) is True  # by the start of a new curator already
    conn_of(curator).execute("DELETE FROM settings WHERE key = ?", (changed_before.KEY,))
    real = changed_before._mark
    marked: list[Any] = []

    def cut_short(*given: Any) -> None:
        if marked:
            raise RuntimeError("killed half way")
        real(*given)
        marked.append(given)

    monkeypatch.setattr(changed_before, "_mark", cut_short)
    with pytest.raises(RuntimeError):
        await changed_before.once(app)
    assert (await said(curator), settings.get(changed_before.KEY)) == ({}, None)
    monkeypatch.setattr(changed_before, "_mark", real)
    await changed_before.once(app)
    assert await said(curator) == {"Amber": (1, False), "Birch": (1, False)}
    # Never again, and nothing of it is read at a later start.
    app[MATCH_KEY].proposals.mark(1, {"Amber": [], "Birch": []}, "changed")
    monkeypatch.setattr(changed_before, "find", lambda *_: pytest.fail("looked again"))
    await changed_before.once(app)
    assert await said(curator) == {}


async def test_a_folder_identified_meanwhile_isnt_marked(curator: Curator) -> None:
    (curator.music / "Amber" / "01.mp3").touch()
    await changes(curator)
    app = curator.client.app
    found = changed_before.find(app[MATCH_KEY])
    assert [one.folder for one in found] == ["Amber"]
    await curator.match("Amber")
    await curator.idle()
    changed_before.keep(app[MATCH_KEY], Settings(conn_of(curator)), found)
    assert await said(curator) == {}
