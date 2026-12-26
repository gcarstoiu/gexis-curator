# SPDX-License-Identifier: GPL-3.0-or-later
"""A picture is shown from a folder only where it really lies in the user's folders: a link
to a file elsewhere, such as the curator's own data, gave that file's content away."""

import asyncio
import io
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from audio_for_tests import make
from PIL import Image

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.library import SERVICE_KEY
from gexis_curator.notify import _Index

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
RED, GREEN, BLUE = (200, 0, 0), (0, 200, 0), (0, 0, 200)


def picture(path: Path, colour: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (300, 300), colour).save(path, "JPEG")


async def never_breached(_password: str) -> bool:
    return False


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    """Three albums: one whose pictures are links to a file outside the folders given to the
    curator, one whose are links to one inside them, and one with pictures of its own."""
    music, scans = tmp_path / "music", tmp_path / "scans"
    picture(tmp_path / "elsewhere.jpg", RED)
    picture(scans / ".kept" / "scan.jpg", GREEN)
    for artist, at in (("Out", tmp_path / "elsewhere.jpg"), ("In", scans / ".kept/scan.jpg")):
        make(music / artist / "One" / "01.mp3", title="One", album="One", artist=artist)
        for name in ("One/cover.jpg", "One/back.jpg", "folder.jpg"):
            (music / artist / name).symlink_to(at)
    make(music / "Own" / "One" / "01.mp3", title="One", album="One", artist="Own")
    for name in ("One/cover.jpg", "One/back.jpg", "folder.jpg"):
        picture(music / "Own" / name, BLUE)
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music, scans))
    (tmp_path / "config").mkdir()
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "players": ["lyrion"], "load": "load"}
    assert (await client.post("/api/libraries", json=body)).status == 201
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return client
        await asyncio.sleep(0.05)
    raise TimeoutError


SHOWN = (
    "/api/libraries/1/album/cover?folder={0}/One",
    "/api/libraries/1/album/cover?size=small&folder={0}/One",
    "/api/libraries/1/artists/folder-picture?folder={0}",
    "/api/libraries/1/album/art/file?folder={0}/One&name=cover.jpg",
    "/api/libraries/1/album/art/file?folder={0}/One&name=back.jpg",
)


@pytest.mark.parametrize("url", SHOWN)
async def test_a_linked_picture_shows_only_from_the_users_folders(client: Client, url: str) -> None:
    for artist, colour in (("In", GREEN), ("Own", BLUE)):
        shown = await client.get(url.format(artist))
        assert shown.status == 200, artist
        there = Image.open(io.BytesIO(await shown.read())).convert("RGB").getpixel((9, 9))
        assert all(abs(a - b) < 9 for a, b in zip(there, colour, strict=True)), artist  # type: ignore[arg-type]
    refused = await client.get(url.format("Out"))
    assert refused.status == 404


async def test_a_linked_picture_from_elsewhere_isnt_offered_or_sent(client: Client) -> None:
    for artist, names in (("Out", []), ("In", ["back.jpg", "cover.jpg"])):
        params = {"folder": f"{artist}/One", "source": "here"}
        offered = await client.get("/api/libraries/1/album/art", params=params)
        found = (await offered.json())["candidates"]
        assert sorted(c["name"] for c in found) == names
    # Nor is it part of a notification's picture.
    service = client.app[SERVICE_KEY]
    library = service.libraries.found(1)
    assert library is not None
    index = _Index(service.libraries, library, service.folders)
    assert index.cover("Out/One") is None
    for artist in ("In", "Own"):
        assert (index.cover(f"{artist}/One") or {})["file"] == "cover.jpg"
