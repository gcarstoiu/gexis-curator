# SPDX-License-Identifier: GPL-3.0-or-later
"""A library removed from the curator (decision 0091): everything kept of it goes, and not
one of its files is touched."""

import asyncio
import hashlib
import shutil
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import jobs, removing
from gexis_curator.access import Scrypt
from gexis_curator.app import CONFIG_KEY, JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.keys import KEYS_KEY
from gexis_curator.library import SERVICE_KEY
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"
PASSWORD = "a fairly long test passphrase"


async def never_breached(_password: str) -> bool:
    return False


async def started(
    aiohttp_client: ClientMaker, tmp_path: Path, kinds: dict[str, str] | None = None
) -> Client:
    """Two libraries of two albums each, and a watched folder for the first."""
    for name in ("music/Named", "music/Plain", "vinyl/One", "vinyl/Two", "incoming/New"):
        folder = tmp_path / "share" / name
        folder.mkdir(parents=True)
        shutil.copyfile(SILENCE, folder / "01.mp3")
        media = MediaFile(str(folder / "01.mp3"))
        media.title, media.album = "tmp", folder.name
        media.mb_albumid = "rel-1" if folder.name == "Named" else None
        media.save()
        (folder / "notes.txt").write_text("mine")
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "share",))
    client = await aiohttp_client(
        create_app(
            config,
            cost=Scrypt(n=2**10),
            breach_check=never_breached,
            kinds={**jobs.KINDS, "match": "kinds_for_tests:fake_match", **(kinds or {})},
        )
    )
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    for name in ("music", "vinyl"):
        body = {
            "folder": str(tmp_path / "share" / name),
            "mode": "inplace",
            "players": ["lyrion"],
            "load": "load",
        }
        assert (await client.post("/api/libraries", json=body)).status == 201
    await idle(client)
    return client


async def idle(client: Client) -> None:
    for _ in range(600):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def cleared(client: Client) -> None:
    """What was kept of the libraries removed is gone too."""
    for _ in range(600):
        if not client.app[SERVICE_KEY].libraries.leaving:
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def snapshot(folder: Path) -> dict[str, tuple[str, int]]:
    return {
        p.relative_to(folder).as_posix(): (
            hashlib.sha256(p.read_bytes()).hexdigest(),
            p.stat().st_mtime_ns,
        )
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def rows_of(client: Client, library: int) -> dict[str, int]:
    """Every row any table still holds for a library, and its jobs."""
    conn = client.app[JOBS_KEY].conn
    found = {}
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        columns = [c[1] for c in conn.execute(f"PRAGMA table_info({table})")]
        if "library_id" in columns:
            query = f"SELECT COUNT(*) FROM {table} WHERE library_id = ?"
            found[table] = conn.execute(query, (library,)).fetchone()[0]
    found["jobs"] = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE library = ? OR library LIKE ?",
        (str(library), f"{library}:%"),
    ).fetchone()[0]
    found["units"] = conn.execute(
        "SELECT COUNT(*) FROM units WHERE job_id NOT IN (SELECT id FROM jobs)"
    ).fetchone()[0]
    return {k: v for k, v in found.items() if v}


async def libraries(client: Client) -> list[tuple[int, str]]:
    shown = (await (await client.get("/api/libraries")).json())["libraries"]
    return [(lib["id"], lib["name"]) for lib in shown]


async def test_everything_kept_of_a_library_goes_and_no_file_is_touched(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    share = tmp_path / "share"
    # Something written that could be undone, and a watched folder.
    for title in ("Plain too", "Plainer"):  # one album, written twice
        edit = {"folders": ["Plain"], "album": {"album": title}, "write": True}
        assert (await client.post("/api/libraries/1/edit", json=edit)).status == 202
        await idle(client)
    watch = {"folder": str(share / "incoming"), "every": 60}
    assert (await client.post("/api/libraries/1/watch", json=watch)).status == 200
    await idle(client)
    assert [n for n, _ in await libraries(client)] == [1, 2, 3]
    what = await (await client.get("/api/libraries/1/removal")).json()
    assert (what["undo"], what["watched"], what["writing"]) == (
        1,
        str(share / "incoming"),
        None,
    )
    assert what["folders"] >= 2
    before, others = snapshot(share), rows_of(client, 2)
    # A watched folder is turned off in its library's settings, not removed.
    assert (await client.post("/api/libraries/3/remove", json={})).status == 409
    gone = await client.post("/api/libraries/1/remove", json={})
    assert gone.status == 200
    assert (await gone.json())["profile"] == {"id": 1, "name": "Music"}
    assert await libraries(client) == [(2, "Vinyl")]
    await cleared(client)
    assert rows_of(client, 1) == {} == rows_of(client, 3)
    assert rows_of(client, 2) == others
    assert snapshot(share) == before
    assert not [p for p in (tmp_path / "config" / "undo-images").iterdir()]
    assert (await client.get("/api/libraries/1/removal")).status == 404
    # Its profile stays; its folder can be a library again, under a number of its own.
    profiles = (await (await client.get("/api/profiles")).json())["profiles"]
    assert sorted(p["name"] for p in profiles) == ["Music", "Vinyl"]
    body = {"folder": str(share / "music"), "mode": "inplace", "profile": 1, "load": "load"}
    again = await (await client.post("/api/libraries", json=body)).json()
    assert again["library"]["id"] == 4
    await idle(client)
    albums = (await (await client.get("/api/libraries/4/albums")).json())["albums"]
    assert {a["title"]: (a["state"], a["place"]) for a in albums} == {
        "Named": (None, "library"),
        "Plainer": (None, "identify"),
    }


async def test_what_only_looks_things_up_stops_and_its_worker_with_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path, {"match": "kinds_for_tests:slow_match"})
    assert (await client.post("/api/libraries/1/match", json={})).status == 202
    scheduler = client.app[SCHEDULER_KEY]
    for _ in range(100):
        if any(scheduler.current.values()):
            break
        await asyncio.sleep(0.05)
    assert "1" in scheduler.running
    what = await (await client.get("/api/libraries/1/removal")).json()
    assert (what["jobs"], what["writing"]) == (1, None)
    async with asyncio.timeout(15):  # the look-up itself takes a minute
        assert (await client.post("/api/libraries/1/remove", json={})).status == 200
        await cleared(client)
    assert "1" not in scheduler.running and "1" not in scheduler.workers
    assert rows_of(client, 1) == {} and await libraries(client) == [(2, "Vinyl")]
    # The other library goes on working.
    assert (await client.post("/api/libraries/2/scan", json={})).status == 202
    await idle(client)
    assert client.app[JOBS_KEY].all()[0]["state"] == "finished"


async def test_one_removed_while_it_loads_leaves_nothing_behind(
    aiohttp_client: ClientMaker, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Two parts of the curator stopped its workers, and the second closed what the first had:
    "Bad file descriptor", and its records stayed until the next start."""
    client = await started(aiohttp_client, tmp_path, {"scan": "kinds_for_tests:slow_read"})
    for n in range(40):
        shutil.copytree(tmp_path / "share/music/Plain", tmp_path / f"share/more/A{n}")
    body = {"folder": str(tmp_path / "share/more"), "mode": "inplace", "players": ["lyrion"]}
    scheduler = client.app[SCHEDULER_KEY]
    for turn in range(3):
        made = await client.post("/api/libraries", json={**body, "load": "load"})
        assert made.status == 201
        number = (await made.json())["library"]["id"]
        for _ in range(300):
            await asyncio.sleep(0.02)
            if len(scheduler.current.get(max(scheduler.current, default=0), [])) >= 3:
                break
        await asyncio.sleep(0.03 * turn)
        assert (await client.post(f"/api/libraries/{number}/remove", json={})).status == 200
        async with asyncio.timeout(10):
            await cleared(client)
        assert rows_of(client, number) == {}
    assert "couldn't be cleared" not in caplog.text


async def test_clearing_that_fails_is_tried_again(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await started(aiohttp_client, tmp_path)
    monkeypatch.setattr(removing, "RETRY", 0.1)
    real, left = removing.Removals._emptied, [2]

    def emptied(self: removing.Removals, all_of: removing.Going) -> int:
        if left[0]:
            left[0] -= 1
            raise OSError(9, "Bad file descriptor")
        return real(self, all_of)

    monkeypatch.setattr(removing.Removals, "_emptied", emptied)
    assert (await client.post("/api/libraries/1/remove", json={})).status == 200
    async with asyncio.timeout(10):
        await cleared(client)
    assert left == [0] and rows_of(client, 1) == {}


async def test_a_write_under_way_ends_first(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    client = await started(aiohttp_client, tmp_path, {"apply": "kinds_for_tests:slow_apply"})
    chosen: dict[str, Any] = {"release": None, "changes": [], "cover": None}
    client.app[MATCH_KEY].proposals.keep(1, "Plain", "edited", [], chosen, {}, None)
    assert (await client.post("/api/libraries/1/apply", json={})).status == 202
    for _ in range(100):
        if any(client.app[SCHEDULER_KEY].current.values()):
            break
        await asyncio.sleep(0.02)
    what = await (await client.get("/api/libraries/1/removal")).json()
    assert what["writing"]
    refused = await client.post("/api/libraries/1/remove", json={})
    assert (refused.status, (await refused.json())["error"]) == (409, "writing")
    assert len(await libraries(client)) == 2
    await idle(client)
    assert (await client.post("/api/libraries/1/remove", json={})).status == 200


async def test_the_last_library_can_go_and_first_start_makes_another(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    for library in (1, 2):
        assert (await client.post(f"/api/libraries/{library}/remove", json={})).status == 200
    assert await libraries(client) == []
    body = {
        "folder": str(tmp_path / "share" / "music"),
        "mode": "inplace",
        "copy_to": None,
        "players": ["lyrion"],
    }
    made = await (await client.post("/api/libraries", json=body)).json()
    assert (made["library"]["id"], made["library"]["profile"]["name"]) == (3, "Music (2)")


async def test_a_library_is_gone_at_once_and_its_rows_go_after(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Removing answers before a large library's records are gone (decision 0093): no page
    meets half of it, and its folder, name and profile are free already."""
    client = await started(aiohttp_client, tmp_path)
    app = client.app
    real, go_on = removing.Removals._emptied, threading.Event()

    def held_up(self: removing.Removals, all_of: removing.Going) -> int:
        go_on.wait(30)
        return real(self, all_of)

    monkeypatch.setattr(removing.Removals, "_emptied", held_up)
    try:
        async with asyncio.timeout(5):
            assert (await client.post("/api/libraries/1/remove", json={})).status == 200
        assert app[SERVICE_KEY].libraries.leaving == {1} and rows_of(client, 1)["files"] == 2
        assert await libraries(client) == [(2, "Vinyl")]
        for path in ("albums", "matches", "report", "removal"):
            assert (await client.get(f"/api/libraries/1/{path}")).status == 404
        jobs_shown = (await (await client.get("/api/jobs")).json())["jobs"]
        assert {j["library"] for j in jobs_shown} == {"2"}
        profiles = (await (await client.get("/api/profiles")).json())["profiles"]
        assert {p["name"]: p["libraries"] for p in profiles}["Music"] == []
        body = {"folder": str(tmp_path / "share" / "music"), "mode": "inplace", "profile": 1}
        made = await (await client.post("/api/libraries", json=body)).json()
        assert (made["library"]["id"], made["library"]["name"]) == (3, "Music")
    finally:
        go_on.set()
    await cleared(client)
    assert rows_of(client, 1) == {}
    assert await libraries(client) == [(2, "Vinyl"), (3, "Music")]


async def test_a_restart_carries_on_clearing_a_removed_library(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await started(aiohttp_client, tmp_path)

    def fails(_self: removing.Removals, _all_of: removing.Going) -> int:
        raise OSError("the disk is full")

    with monkeypatch.context() as patched:
        patched.setattr(removing.Removals, "_emptied", fails)
        assert (await client.post("/api/libraries/1/remove", json={})).status == 200
        await asyncio.sleep(0.2)
    assert rows_of(client, 1)["files"] == 2
    config = client.app[CONFIG_KEY]
    await client.close()
    again = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    await again.post("/api/login", json={"password": PASSWORD})
    assert await libraries(again) == [(2, "Vinyl")]
    await cleared(again)
    assert rows_of(again, 1) == {}


async def test_stops_in_the_middle_of_clearing_harm_nothing(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The database was closed under the thread that clears a removed library's records: the
    whole service crashed as it stopped, once in some stops."""
    client = await started(aiohttp_client, tmp_path)
    conn, many = client.app[JOBS_KEY].conn, 30_000
    row = conn.execute("SELECT size, mtime_ns, tags, images, front, read_at FROM files").fetchone()
    conn.executemany(
        "INSERT INTO files (library_id, folder, name, size, mtime_ns, tags, images, front, read_at)"
        " VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(f"F{n // 10}", f"{n}.mp3", *row) for n in range(many)],
    )
    assert (await client.post("/api/libraries/1/remove", json={})).status == 200
    config, left, in_the_middle = client.app[CONFIG_KEY], many + 2, 0
    files = "SELECT COUNT(*) FROM files WHERE library_id = 1"
    for turn in range(40):
        # Stopped as soon as some of them went, and at other moments too.
        going = client.app[JOBS_KEY].conn
        async with asyncio.timeout(60):
            while turn % 2 and left and going.execute(files).fetchone()[0] >= left:
                await asyncio.sleep(0.002)
        await asyncio.sleep(0.002 * (turn % 7))
        removals = client.app[removing.REMOVALS_KEY]
        await client.close()
        assert not removals.clearing.locked()
        client = await aiohttp_client(
            create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
        )
        before, left = left, rows_of(client, 1).get("files", 0)
        assert left <= before
        in_the_middle += 0 < left < before
    assert in_the_middle >= 3, in_the_middle
    # Taken up at each start, it comes to its end.
    await client.post("/api/login", json={"password": PASSWORD})
    await cleared(client)
    assert rows_of(client, 1) == {} and await libraries(client) == [(2, "Vinyl")]


async def test_keys_and_settings_stay_when_the_last_library_goes(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """George's rc.25 finding: the AcoustID key seemed gone with the last library."""
    client = await started(aiohttp_client, tmp_path)
    client.app[KEYS_KEY].keys.put("acoustid", "made-up-key-1234")
    shown = await (await client.get("/api/libraries")).json()
    assert shown["first"] is False
    for library in (1, 2):
        assert (await client.post(f"/api/libraries/{library}/remove", json={})).status == 200
    await cleared(client)
    keys = await (await client.get("/api/keys")).json()
    assert keys["acoustid"] == {"set": True, "end": "1234"}
    # The screens tell a curator whose libraries were removed from one never set up.
    shown = await (await client.get("/api/libraries")).json()
    assert (shown["libraries"], shown["first"]) == ([], False)
    assert len((await (await client.get("/api/profiles")).json())["profiles"]) == 2


async def test_a_profile_in_use_is_removed_by_giving_its_libraries_another(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    for body, error in (({}, "used"), ({"instead": 1}, "used"), ({"instead": 9}, "used")):
        refused = await client.post("/api/profiles/1/remove", json=body)
        assert (refused.status, (await refused.json())["error"]) == (409, error)
    done = await client.post("/api/profiles/1/remove", json={"instead": 2})
    assert done.status == 200
    shown = (await (await client.get("/api/libraries")).json())["libraries"]
    assert [lib["profile"]["name"] for lib in shown] == ["Vinyl", "Vinyl"]
    # The last one stays, and says why.
    last = await client.post("/api/profiles/2/remove", json={})
    assert (last.status, (await last.json())["error"]) == (409, "last")
