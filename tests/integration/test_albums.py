# SPDX-License-Identifier: GPL-3.0-or-later
"""The Albums page's endpoints, over a library read by a real scan (Phase 12)."""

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

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]


async def never_breached(_password: str) -> bool:
    return False


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    music = tmp_path / "music"
    for n, title in enumerate(("Star", "Moon"), start=1):
        make(
            music / "Galaxy Sleep" / f"0{n} {title.lower()}.mp3",
            title=title,
            artist="Example Duo",
            album="Galaxy Sleep",
            track=n,
            year=2018,
            genre="Folk",
        )
    make(music / "Covered" / "01.flac", cover=True, title="One", album="Covered", mb_albumid="abc")
    (music / "Covered" / "folder.jpg").write_bytes(b"\xff\xd8 a cover file")
    make(music / "Embedded" / "01.mp3", cover=True, title="Two", album="Embedded")
    make(music / "Untagged" / "track.mp3")
    (music / "Untagged" / "broken.mp3").write_bytes(b"not audio at all")
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    await client.post("/api/libraries/1/scan", json={})
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            break
        await asyncio.sleep(0.05)
    return client


async def get(client: Client, path: str, **query: str) -> tuple[int, Any]:
    response = await client.get(path, params=query)
    return response.status, await response.json()


async def test_every_album_as_the_page_lists_it(client: Client) -> None:
    status, data = await get(client, "/api/libraries/1/albums")
    assert status == 200
    albums = {a["folder"]: a for a in data["albums"]}
    assert sorted(albums) == ["Covered", "Embedded", "Galaxy Sleep", "Untagged"]
    galaxy = albums["Galaxy Sleep"]
    assert (galaxy["title"], galaxy["artist"], galaxy["year"], galaxy["genre"]) == (
        "Galaxy Sleep",
        "Example Duo",
        2018,
        "Folk",
    )
    assert (galaxy["files"], galaxy["matched"], galaxy["embedded"], galaxy["state"]) == (
        2,
        False,
        0,
        None,
    )
    assert galaxy["added"] is not None
    assert (albums["Covered"]["matched"], albums["Covered"]["cover_file"]) == (True, "folder.jpg")
    assert (albums["Embedded"]["embedded"], albums["Embedded"]["cover_file"]) == (1, None)
    assert albums["Untagged"]["unreadable"] == 1
    assert (await get(client, "/api/libraries/9/albums"))[0] == 404


async def test_a_search_finds_track_titles_and_file_names(client: Client) -> None:
    found = (await get(client, "/api/libraries/1/albums/search", q="MOON"))[1]["found"]
    assert found == {"Galaxy Sleep": "Track 2: Moon"}
    found = (await get(client, "/api/libraries/1/albums/search", q="broken"))[1]["found"]
    assert found == {"Untagged": "File: broken.mp3"}
    assert (await get(client, "/api/libraries/1/albums/search", q="m"))[1]["found"] == {}


async def test_one_album_with_its_tracks(client: Client) -> None:
    status, album = await get(client, "/api/libraries/1/album", folder="Galaxy Sleep")
    assert status == 200
    assert [(f["name"], f["tags"]["title"], f["tags"]["track"]) for f in album["files"]] == [
        ("01 star.mp3", "Star", 1),
        ("02 moon.mp3", "Moon", 2),
    ]
    assert album["proposal"] is None
    assert (await get(client, "/api/libraries/1/album", folder="Nowhere"))[0] == 404


async def test_covers_from_the_folder_or_the_files(client: Client) -> None:
    folder = await client.get("/api/libraries/1/album/cover", params={"folder": "Covered"})
    assert (folder.status, await folder.read()) == (200, b"\xff\xd8 a cover file")
    embedded = await client.get("/api/libraries/1/album/cover", params={"folder": "Embedded"})
    assert embedded.status == 200
    assert (await embedded.read()).startswith(b"\x89PNG")
    assert embedded.content_type == "image/png"
    for folder in ("Galaxy Sleep", "../..", "Nowhere"):
        response = await client.get("/api/libraries/1/album/cover", params={"folder": folder})
        assert response.status == 404
