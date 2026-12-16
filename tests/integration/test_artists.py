# SPDX-License-Identifier: GPL-3.0-or-later
"""Artist pictures and biographies over HTTP (Phase 15): which artists are looked up, the
look-up job, what it keeps, and the order of sources; a stand-in for the worker."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from audio_for_tests import make

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.keys import KEYS_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
BAND = "a" + "1" * 7 + "-0000-0000-0000-000000000000"
OTHER = "b" + "2" * 7 + "-0000-0000-0000-000000000000"
SPREAD = "c" + "3" * 7 + "-0000-0000-0000-000000000000"


async def never_breached(_password: str) -> bool:
    return False


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    music = tmp_path / "music"
    for folder, mbid, artist in (
        ("Band/2001 - One", BAND, "Band"),
        ("Band/2003 - Two", BAND, "Band"),
        ("Other/Album", OTHER, "Other"),
        ("Spread/A", SPREAD, "Spread"),
        ("Elsewhere/B", SPREAD, "Spread"),
    ):
        make(
            music / folder / "01.mp3",
            title="t",
            album=folder,
            albumartist=artist,
            mb_albumartistid=mbid,
        )
    # Other already has every file the curator would write.
    for name in ("folder.jpg", "artist.jpg", "artist.nfo"):
        (music / "Other" / name).write_bytes(b"x")
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    kinds = {"artists": "kinds_for_tests:fake_artist"}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=kinds)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return client


async def listed(client: Client) -> dict[str, dict[str, Any]]:
    data = await (await client.get("/api/libraries/1/artists")).json()
    return {a["mbid"]: a for a in data["artists"]}


async def test_artists_their_folders_and_what_is_looked_up(client: Client) -> None:
    every = await listed(client)
    assert {k: (v["name"], v["folder"]) for k, v in every.items()} == {
        BAND: ("Band", "Band"),
        OTHER: ("Other", "Other"),
        SPREAD: ("Spread", None),
    }
    assert every[OTHER]["has"] == ["folder.jpg", "artist.jpg", "artist.nfo"]
    plan = await (await client.get("/api/libraries/1/artists/plan")).json()
    # Only Band: Other has its files already, Spread has no folder of its own.
    assert (plan["artists"], plan["without_folder"], plan["mirror"]) == (1, 1, False)
    # No keys: fanart.tv and TheAudioDB are left out of the order.
    assert plan["order"] == {"picture": ["commons"], "background": [], "biography": ["wikipedia"]}
    started = await client.post("/api/libraries/1/artists/look-up", json={})
    assert started.status == 202
    await idle(client)
    band = (await listed(client))[BAND]
    assert band["state"] == "found" and band["detail"]["picture"]["source"] == "Wikimedia Commons"
    assert band["detail"]["name"] == "Band"
    picture = await client.get(f"/api/artists/{band['id']}/picture")
    assert picture.status == 200 and await picture.read() == b"\xff\xd8\xff\xe0 picture"
    assert (await client.get(f"/api/artists/{band['id']}/background")).status == 404
    # Found once, it isn't looked up again until it is written or removed.
    again = await client.post("/api/libraries/1/artists/look-up", json={})
    assert (again.status, await again.json()) == (409, {"error": "nothing"})


async def test_the_order_of_sources_and_the_keys_reach_the_look_up(client: Client) -> None:
    shown = await (await client.get("/api/sources")).json()
    assert [s["id"] for s in shown["order"]["picture"]] == ["fanart", "theaudiodb", "commons"]
    assert shown["order"]["cover"][0] == {"id": "caa", "on": True}
    order = [
        {"id": "theaudiodb", "on": True},
        {"id": "commons", "on": True},
        {"id": "fanart", "on": False},
    ]
    changed = await client.post("/api/sources", json={"topic": "picture", "sources": order})
    assert (await changed.json())["order"]["picture"] == order
    for bad in (
        {"topic": "lyrics", "sources": order},
        {"topic": "picture", "sources": order[:2]},
        {"topic": "picture", "sources": [*order[:2], {"id": "plex", "on": True}]},
        {"topic": "picture", "sources": [*order[:2], {"id": "fanart", "on": "no"}]},
    ):
        assert (await client.post("/api/sources", json=bad)).status == 422, bad
    client.app[KEYS_KEY].keys.put("fanart", "FANARTKEY")
    client.app[KEYS_KEY].keys.put("theaudiodb", "ADBKEY")
    plan = await (await client.get("/api/libraries/1/artists/plan")).json()
    # fanart.tv is switched off for pictures; TheAudioDB has its key and comes first.
    assert plan["order"]["picture"] == ["theaudiodb", "commons"]
    assert plan["order"]["background"] == ["fanart", "theaudiodb"]
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    [job] = [j for j in client.app[JOBS_KEY].all() if j["kind"] == "artists"]
    [unit] = client.app[JOBS_KEY].results(job["id"])
    assert unit["subject"] == BAND
    # The keys reached the worker, but not the job's record.
    assert "FANARTKEY" not in str(job["params"]) and "FANARTKEY" not in str(unit["result"])
