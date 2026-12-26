# SPDX-License-Identifier: GPL-3.0-or-later
"""What George's log of 24 December 2026 showed (decision 0096): summaries made by several
pages at once, undo's space added up again and again, covers read whole from the music's
disk, and a database that kept the room of what was removed."""

import asyncio
import io
import json
import os
import shutil
import sqlite3
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from PIL import Image

from gexis_curator import db, jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.checks import describe
from gexis_curator.config import Config
from gexis_curator.covers import COVERS_KEY, SIDE
from gexis_curator.db import open_database
from gexis_curator.library import SERVICE_KEY, Libraries
from gexis_curator.undo import UndoStore

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"
PASSWORD = "a fairly long test passphrase"


def filled(conn: sqlite3.Connection, folders: int) -> Libraries:
    """A library whose folders have no summary, as after an update that keeps more in one."""
    libraries = Libraries(conn)
    libraries.add(Path("/music"), "inplace", None, ["lyrion"])
    conn.executemany(
        "INSERT INTO folders (library_id, folder, added) VALUES (1, ?, '')",
        [(f"A/{n}",) for n in range(folders)],
    )
    conn.executemany(
        "INSERT INTO files (library_id, folder, name, size, mtime_ns, format, length, tags,"
        " images, front, read_at, read_v) VALUES (1, ?, '1.mp3', 1, 1, 'MP3', 1, ?, 0, 0, '', 9)",
        [(f"A/{n}", json.dumps({"album": f"Album {n}", "artist": "A"})) for n in range(folders)],
    )
    return libraries


def test_summaries_asked_for_by_several_at_once_are_made_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = open_database(tmp_path / "curator.db")
    libraries = filled(conn, 300)
    made: list[str] = []

    def counting(album: dict[str, Any]) -> dict[str, Any]:
        made.append(album["folder"])
        return describe(album)

    monkeypatch.setattr("gexis_curator.library.describe", counting)
    found: list[dict[str, Any]] = []
    asking = [threading.Thread(target=lambda: found.append(libraries.named(1))) for _ in range(6)]
    for thread in asking:
        thread.start()
    for thread in asking:
        thread.join()
    assert [len(f) for f in found] == [300] * 6 and all(f == found[0] for f in found)
    assert found[0]["A/7"]["title"] == "Album 7"
    assert len(made) == 300
    conn.close()


def test_a_summary_never_replaces_a_newer_one(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "curator.db")
    libraries = filled(conn, 2)
    _found, missing, kept = libraries._summaries(1)
    conn.execute("""UPDATE folders SET named = '{"title": "Newer"}' WHERE folder = 'A/0'""")
    libraries._summed_up(1, missing, kept)
    titles = [json.loads(n)["title"] for (n,) in conn.execute("SELECT named FROM folders")]
    assert titles == ["Newer", "Album 1"]
    conn.close()


def test_undos_space_is_what_its_records_hold(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "curator.db")
    filled(conn, 1)
    store = UndoStore(conn, tmp_path / "images")

    def keep(size: int) -> int:
        record = {"job": 1, "library": 1, "folder": "A/0", "action": "tags", "head": b"x" * size}
        return store.keep(record)

    def held() -> int:
        return int(
            conn.execute(
                "SELECT COALESCE(SUM(LENGTH(detail) + COALESCE(LENGTH(head), 0)), 0) FROM undo"
            ).fetchone()[0]
        )

    assert store.space()["bytes"] == 0
    for size in (1000, 20, 5000):
        keep(size)
        assert store.space()["bytes"] == held() > 0
    middle = keep(700)
    keep(9)
    conn.execute("DELETE FROM undo WHERE id = ?", (middle,))
    assert store.space()["bytes"] == held()
    keep(40)
    conn.execute("DELETE FROM undo WHERE id = 1")
    assert store.space()["bytes"] == held()
    conn.execute("DELETE FROM undo")
    assert store.space()["bytes"] == 0
    conn.close()


def test_a_database_that_is_mostly_empty_is_made_smaller_as_it_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(db, "EMPTY", 1024 * 1024)
    path = tmp_path / "curator.db"
    conn = open_database(path)
    assert conn.opened == ""
    rows = [(f"k{n}", "x" * 4000) for n in range(1000)]
    conn.executemany("INSERT INTO settings VALUES (?, ?)", rows)
    conn.close()
    full = path.stat().st_size
    conn = open_database(path)
    assert conn.opened == "" and path.stat().st_size == full  # nothing of it is empty
    conn.execute("DELETE FROM settings WHERE key != 'k7'")
    conn.close()
    conn = open_database(path)
    assert conn.opened.startswith("The database went from ")
    assert path.stat().st_size < full / 4 and path.stat().st_mode & 0o777 == 0o600
    assert conn.execute("SELECT LENGTH(value) FROM settings").fetchall() == [(4000,)]
    conn.close()


def picture(path: Path, colour: str, side: int = 1400) -> None:
    Image.new("RGB", (side, side), colour).save(path, "JPEG")


async def test_lists_get_small_covers_kept_until_the_picture_changes(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    music = tmp_path / "music"
    for name in ("One", "Two"):
        (music / name).mkdir(parents=True)
        shutil.copyfile(SILENCE, music / name / "01.mp3")
    cover = music / "One" / "cover.jpg"
    picture(cover, "red")
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path,))

    async def fine(_password: str) -> bool:
        return False

    app = create_app(config, cost=Scrypt(n=2**10), breach_check=fine)
    client = await aiohttp_client(app)
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    body = {"folder": str(music), "mode": "inplace", "players": ["lyrion"], "load": "load"}
    assert (await client.post("/api/libraries", json=body)).status == 201
    for _ in range(200):
        if not app[JOBS_KEY].runnable():
            break
        await asyncio.sleep(0.05)
    before = {p: p.stat().st_mtime_ns for p in music.rglob("*")}

    async def colour(folder: str = "One", **more: str) -> tuple[int, tuple[int, int, int]]:
        asked = await client.get(
            "/api/libraries/1/album/cover", params={"folder": folder, "v": "1", **more}
        )
        assert asked.status == 200, await asked.text()
        image = Image.open(io.BytesIO(await asked.read())).convert("RGB")
        red, green, blue = image.resize((1, 1)).getpixel((0, 0))  # type: ignore[misc]
        return image.width, (round(red / 255), round(green / 255), round(blue / 255))

    assert await colour() == (1400, (1, 0, 0))
    assert await colour(size="small") == (SIDE, (1, 0, 0))
    kept = list((tmp_path / "config" / "covers").iterdir())
    assert len(kept) == 1 and kept[0].name.startswith("1-")
    # Another program's cover: the kept one is given once more, and compared behind it.
    picture(cover, "blue")
    os.utime(cover, ns=(1, 1))
    app[COVERS_KEY].looked.clear()
    assert await colour(size="small") == (SIDE, (1, 0, 0))
    await asyncio.gather(*app[COVERS_KEY].tasks)
    assert await colour(size="small") == (SIDE, (0, 0, 1))
    # One the curator wrote, as it reads the folder again: at once, in place of the old one.
    picture(cover, "lime")
    app[SERVICE_KEY].libraries.read_in(1, "One")
    await asyncio.gather(*app[COVERS_KEY].tasks)
    assert await colour(size="small", v="2") == (SIDE, (0, 1, 0))
    assert len(list((tmp_path / "config" / "covers").iterdir())) == 1
    # No cover, one that isn't a picture, and a folder the library doesn't hold.
    for folder, status in (("Two", 404), ("../config", 404), ("Three", 404)):
        asked = await client.get(
            "/api/libraries/1/album/cover", params={"folder": folder, "size": "small"}
        )
        assert asked.status == status
    # One that can't be made small, with none from before: as it is.
    app[COVERS_KEY].forget({1})
    cover.write_bytes(b"not a picture")
    asked = await client.get(
        "/api/libraries/1/album/cover", params={"folder": "One", "v": "3", "size": "small"}
    )
    assert (asked.status, await asked.read()) == (200, b"not a picture")
    assert {p: m for p, m in before.items() if p != cover} == {
        p: p.stat().st_mtime_ns for p in music.rglob("*") if p != cover
    }
    # A library removed takes its covers with it.
    picture(cover, "red")
    await colour(size="small", v="4")
    await client.post("/api/libraries/1/remove", json={})
    for _ in range(200):
        if not app[SERVICE_KEY].libraries.leaving:
            break
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.2)
    assert not list((tmp_path / "config" / "covers").iterdir())


@pytest.mark.parametrize("kind", ["scan", "match"])
async def test_a_long_job_takes_several_folders_at_once(
    aiohttp_client: ClientMaker, tmp_path: Path, kind: str
) -> None:
    """A check (decision 0096) and identifying (0098)."""
    music, many = tmp_path / "music", jobs.MANY + 16
    for n in range(many):
        (music / f"{n:03d}").mkdir(parents=True)
        for track in range(3):
            shutil.copyfile(SILENCE, music / f"{n:03d}" / f"{track}.mp3")
    (tmp_path / "config").mkdir()

    async def fine(_password: str) -> bool:
        return False

    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path,))
    kinds = {**jobs.KINDS, "match": "kinds_for_tests:fake_match"}
    app = create_app(config, cost=Scrypt(n=2**10), breach_check=fine, kinds=kinds)
    client = await aiohttp_client(app)
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    scheduler, most, paused = app[jobs.SCHEDULER_KEY], 0, False
    body = {"folder": str(music), "mode": "inplace", "players": ["lyrion"], "load": "load"}
    assert (await client.post("/api/libraries", json=body)).status == 201
    if kind == "match":
        while app[JOBS_KEY].runnable():
            await asyncio.sleep(0.01)
        answer = await client.post("/api/libraries/1/match", json={})
        number = int((await answer.json())["job"]["id"])
    else:
        number = 1
    for _ in range(2000):
        most = max(most, *(len(c) for c in scheduler.current.values()), 0)
        done = (app[JOBS_KEY].get(number) or {})["units"]["done"]
        if not paused and done >= 5:
            # Paused, those under way end and no other starts; then it carries on.
            paused = True
            assert (await client.post(f"/api/jobs/{number}/pause", json={})).status == 200
            while "1" in scheduler.running:
                await asyncio.sleep(0.01)
            assert set(scheduler.workers) <= {"1"}
            stood = app[JOBS_KEY].get(number)
            assert stood is not None and stood["state"] == "paused"
            assert 5 <= stood["units"]["done"] < many
            assert (await client.post(f"/api/jobs/{number}/resume", json={})).status == 200
        if not app[JOBS_KEY].runnable() and paused:
            break
        await asyncio.sleep(0.005)
    assert most == jobs.ABREAST
    finished = app[JOBS_KEY].get(number)
    assert finished is not None and finished["state"] == "finished"
    assert finished["units"] == {"total": many, "done": many, "failed": 0}
    counts = app[SERVICE_KEY].libraries.all()[0]["counts"]
    assert (counts["albums"], counts["files"]) == (many, many * 3)
    assert not scheduler.workers
