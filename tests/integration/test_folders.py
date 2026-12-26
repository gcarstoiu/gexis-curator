# SPDX-License-Identifier: GPL-3.0-or-later
"""Browsing the mounted folders, and libraries inside them (decision 0040)."""

import os
import struct
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered
from audio_for_tests import make

from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.config import Config

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]


async def never_breached(_password: str) -> bool:
    return False


def png(path: Path, width: int, height: int) -> None:
    """Enough of a PNG for its size to be read: the signature and the IHDR chunk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", width, height) + b"\x08\x02"
    )


@pytest.fixture
def mounts(tmp_path: Path) -> dict[str, Path]:
    music, downloads, archive = tmp_path / "music", tmp_path / "downloads", tmp_path / "archive"
    make(music / "Band" / "Album" / "01.mp3", title="One", album="Album", track=1)
    png(music / "Band" / "Album" / "Scans" / "front.png", 1200, 1200)
    png(music / "Band" / "Album" / "Scans" / "booklet.png", 1600, 1200)
    (music / "Band" / "Album" / "Scans" / "notes.txt").write_text("not an image")
    make(downloads / "complete" / "music" / "New" / "01.mp3", title="New", track=1)
    (downloads / "complete" / "podcasts").mkdir(parents=True)
    (downloads / ".Recycle.Bin").mkdir()
    (tmp_path / "outside").mkdir()
    png(tmp_path / "outside" / "secret.png", 600, 600)
    (downloads / "escape").symlink_to(tmp_path / "outside")
    make(archive / "Lossless" / "01.flac", title="Old", track=1)
    return {"music": music, "downloads": downloads, "archive": archive}


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path, mounts: dict[str, Path]) -> Client:
    (tmp_path / "config").mkdir()
    folders = (mounts["music"], mounts["downloads"], mounts["archive"])
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=folders)
    app = create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    client = await aiohttp_client(app)
    password = "a fairly long test passphrase"
    assert (
        await client.post("/api/setup", json={"password": password, "again": password})
    ).status == 200
    return client


async def browse(client: Client, path: str = "", **query: str) -> tuple[int, Any]:
    response = await client.get("/api/browse", params={"path": path, **query})
    return response.status, await answered(response)


async def add(client: Client, folder: Path, **change: Any) -> tuple[int, Any]:
    body = {"folder": str(folder), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    response = await client.post("/api/libraries", json={**body, **change})
    return response.status, await answered(response)


async def test_the_mounted_folders_first(client: Client, mounts: dict[str, Path]) -> None:
    status, shown = await browse(client)
    assert status == 200
    assert shown["path"] is None
    rows = {r["name"]: r for r in shown["folders"]}
    assert list(rows) == [str(mounts["music"]), str(mounts["downloads"]), str(mounts["archive"])]
    # Recycle bins and links aren't counted, as the scan leaves them out.
    assert rows[str(mounts["downloads"])]["folders"] == 1
    assert all(r["why"] == "" for r in rows.values())
    assert (await add(client, mounts["music"]))[0] == 201
    rows = {r["name"]: r for r in (await browse(client))[1]["folders"]}
    assert (rows[str(mounts["music"])]["why"], rows[str(mounts["music"])]["library"]) == (
        "taken",
        "Music",
    )


async def test_opening_a_folder(client: Client, mounts: dict[str, Path]) -> None:
    status, shown = await browse(client, str(mounts["downloads"] / "complete"))
    assert status == 200
    assert [r["name"] for r in shown["folders"]] == ["music", "podcasts"]
    assert shown["folders"][0]["folders"] == 1
    assert [c["name"] for c in shown["crumbs"]] == [str(mounts["downloads"]), "complete"]
    assert shown["here"]["writable"] is True
    assert shown["images"] == []


@pytest.mark.parametrize(
    "where",
    [
        "/etc",
        "relative/path",
        "{downloads}/../outside",
        "{downloads}/escape",
        "{downloads}/.Recycle.Bin",
    ],
)
async def test_nothing_outside_the_mounts(
    client: Client, mounts: dict[str, Path], where: str
) -> None:
    path = where.format(downloads=mounts["downloads"])
    assert (await browse(client, path))[0] == 404
    assert (await add(client, Path(path)))[0] == 422
    image = await client.get("/api/browse/image", params={"path": f"{path}/secret.png"})
    assert image.status == 404


async def test_images_for_a_cover(client: Client, mounts: dict[str, Path]) -> None:
    scans = mounts["music"] / "Band" / "Album" / "Scans"
    status, shown = await browse(client, str(scans), purpose="cover")
    assert status == 200
    assert [(i["name"], i["width"], i["height"]) for i in shown["images"]] == [
        ("booklet.png", 1600, 1200),
        ("front.png", 1200, 1200),
    ]
    assert (await browse(client, str(scans)))[1]["images"] == []
    served = await client.get("/api/browse/image", params={"path": str(scans / "front.png")})
    assert served.status == 200
    assert (await served.read()).startswith(b"\x89PNG")
    text = await client.get("/api/browse/image", params={"path": str(scans / "notes.txt")})
    assert text.status == 404


async def test_a_library_inside_a_mount(client: Client, mounts: dict[str, Path]) -> None:
    status, made = await add(client, mounts["downloads"] / "complete" / "music")
    assert status == 201
    assert (made["library"]["name"], made["library"]["folder"]) == (
        "Music",
        str(mounts["downloads"] / "complete" / "music"),
    )
    # A second folder of the same name gets a number.
    assert (await add(client, mounts["music"]))[1]["library"]["name"] == "Music 2"
    # Never one inside another library, nor one holding another.
    assert await add(client, mounts["music"] / "Band") == (
        409,
        {"error": "inside", "library": "Music 2"},
    )
    assert await add(client, mounts["downloads"]) == (409, {"error": "holds", "library": "Music"})
    shown = (await browse(client, str(mounts["downloads"])))[1]
    complete = next(r for r in shown["folders"] if r["name"] == "complete")
    assert (complete["why"], complete["open"]) == ("holds", "yes")


async def test_where_copies_can_go(client: Client, mounts: dict[str, Path]) -> None:
    os.chmod(mounts["archive"], 0o555)
    try:
        own = mounts["downloads"] / "complete" / "music"
        status, _ = await add(client, mounts["archive"] / "Lossless", mode="copy", copy_to=str(own))
        assert status == 201
        shown = (
            await browse(client, "", purpose="copies", exclude=str(mounts["archive"] / "Lossless"))
        )[1]
        rows = {r["name"]: r for r in shown["folders"]}
        assert rows[str(mounts["archive"])]["why"] == "readonly"
        assert rows[str(mounts["music"])]["why"] == ""
        # Into another library's folder: it says so, as copies follow that library (0023).
        inside = (await browse(client, str(own.parent), purpose="copies"))[1]["folders"]
        assert next(r for r in inside if r["name"] == "music")["why"] == ""
        status, made = await add(
            client, mounts["music"], mode="copy", copy_to=str(mounts["music"] / "Band")
        )
        assert (status, made) == (422, {"error": "copy_to"})
        status, made = await add(
            client, mounts["music"], mode="copy", copy_to=str(mounts["archive"])
        )
        assert (status, made) == (422, {"error": "copy_to"})
    finally:
        os.chmod(mounts["archive"], 0o755)


async def test_changing_where_copies_go(client: Client, mounts: dict[str, Path]) -> None:
    _status, made = await add(client, mounts["music"])
    library = made["library"]["id"]
    target = mounts["downloads"] / "complete" / "podcasts"
    change = await client.post(
        f"/api/libraries/{library}/mode", json={"mode": "copy", "copy_to": str(target)}
    )
    assert change.status == 200
    # The other folder is the library from then on (decision 0092).
    now = (await answered(change))["library"]
    assert (now["folder"], now["name"]) == (str(target), made["library"]["name"])
    own = await client.post(
        f"/api/libraries/{library}/mode",
        json={"mode": "copy", "copy_to": str(mounts["music"] / "Band")},
    )
    assert (own.status, await answered(own)) == (422, {"error": "copy_to"})


async def test_a_read_only_folder_only_builds_a_copy(
    client: Client, mounts: dict[str, Path]
) -> None:
    os.chmod(mounts["archive"], 0o555)
    try:
        assert await add(client, mounts["archive"]) == (422, {"error": "readonly"})
        target = str(mounts["downloads"] / "complete" / "podcasts")
        status, made = await add(client, mounts["archive"], mode="copy", copy_to=target)
        assert status == 201
        back = await client.post(
            f"/api/libraries/{made['source']}/mode",
            json={"mode": "inplace", "copy_to": None},
        )
        assert (back.status, await answered(back)) == (422, {"error": "readonly"})
    finally:
        os.chmod(mounts["archive"], 0o755)
