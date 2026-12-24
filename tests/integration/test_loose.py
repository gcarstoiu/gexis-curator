# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder of single tracks from many albums (decision 0097)."""

import asyncio
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"
PASSWORD = "a fairly long test passphrase"


async def started(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    folder = tmp_path / "music" / "Many"
    folder.mkdir(parents=True)
    for n in range(4):
        shutil.copyfile(SILENCE, folder / f"{n}.mp3")
        media = MediaFile(str(folder / f"{n}.mp3"))
        media.title, media.album, media.artist = f"Song {n}", f"Album {n}", f"Artist {n}"
        media.save()
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "music",))

    async def fine(_password: str) -> bool:
        return False

    kinds = {**jobs.KINDS, "match": "kinds_for_tests:fake_match"}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=fine, kinds=kinds)
    )
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    body = {"folder": str(tmp_path / "music"), "mode": "inplace", "players": ["lyrion"]}
    await client.post("/api/libraries", json={**body, "load": "load"})
    await idle(client)
    return client


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def row(client: Client) -> dict[str, Any]:
    rows = (await (await client.get("/api/libraries/1/matches")).json())["rows"]
    return next(r for r in rows if r["folder"] == "Many")


async def test_no_release_is_written_over_loose_tracks(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    before = {p.name: p.read_bytes() for p in (tmp_path / "music" / "Many").iterdir()}
    assert (await client.post("/api/libraries/1/match", json={})).status == 202
    await idle(client)
    found = await row(client)
    assert (found["state"], found["place"], found["loose"]) == (
        "review",
        "identify",
        {"albums": 57},
    )
    far = {"release": "far"}
    asked: list[tuple[dict[str, str], str]] = [(far, "use"), (far, "pick"), ({}, "use")]
    for body, how in asked:
        refused = await client.post(f"/api/proposals/{found['proposal']}/{how}", json=body)
        assert (refused.status, (await refused.json())["error"]) == (409, "loose")
    assert {p.name: p.read_bytes() for p in (tmp_path / "music" / "Many").iterdir()} == before
    # The user says it is one album: it is matched as one, and its releases are offered.
    hint = {"folder": "Many", "hint": "whole", "on": True}
    assert (await client.post("/api/libraries/1/hints", json=hint)).status == 200
    assert (await row(client))["loose"] is None
    assert (await client.post("/api/libraries/1/match", json={"folders": ["Many"]})).status == 202
    await idle(client)
    found = await row(client)
    assert (found["loose"], found["release"]["release"]) == (None, "far")
