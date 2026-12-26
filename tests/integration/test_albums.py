# SPDX-License-Identifier: GPL-3.0-or-later
"""The Library page's endpoints, over a library read by a real scan (Phase 12)."""

import asyncio
import unicodedata
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import in_library
from audio_for_tests import make

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY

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


async def test_a_search_finds_every_album_with_the_word(client: Client) -> None:
    """It stopped at the first 500 by folder, and the page counted them as all."""
    conn = client.app[MATCH_KEY].libraries.conn
    columns = [c[1] for c in conn.execute("PRAGMA table_info(files)")]
    row = conn.execute(f"SELECT {', '.join(columns)} FROM files WHERE name = '02 moon.mp3'")
    kept = dict(zip(columns, row.fetchone(), strict=True))
    conn.executemany(
        f"INSERT INTO files ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        [tuple({**kept, "folder": f"More {n:03d}"}.values()) for n in range(700)],
    )
    found = (await get(client, "/api/libraries/1/albums/search", q="moon"))[1]["found"]
    assert len(found) == 701 and found["More 699"] == "Track 2: Moon"


@pytest.mark.parametrize("stored", ["NFC", "NFD"])
async def test_a_search_finds_accents_however_they_are_stored_or_typed(
    client: Client, stored: Any
) -> None:
    conn = client.app[MATCH_KEY].libraries.conn
    title = unicodedata.normalize(stored, "Caf\u00e9 S\u00f8nder")
    where = "WHERE name = '02 moon.mp3'"
    conn.execute(f"UPDATE files SET tags = json_set(tags, '$.title', ?) {where}", (title,))
    for typed in ("caf\u00e9", "CAFE\u0301", "cafe", "sonder", "S\u00d8NDER"):
        found = (await get(client, "/api/libraries/1/albums/search", q=typed))[1]["found"]
        assert found == {"Galaxy Sleep": f"Track 2: {title}"}, typed
    assert (await get(client, "/api/libraries/1/albums/search", q="cafes"))[1]["found"] == {}


async def test_one_album_with_its_tracks(client: Client) -> None:
    status, album = await get(client, "/api/libraries/1/album", folder="Galaxy Sleep")
    assert status == 200
    assert [(f["name"], f["tags"]["title"], f["tags"]["track"]) for f in album["files"]] == [
        ("01 star.mp3", "Star", 1),
        ("02 moon.mp3", "Moon", 2),
    ]
    assert album["proposal"] is None
    assert (await get(client, "/api/libraries/1/album", folder="Nowhere"))[0] == 404


async def test_only_lossy_tracks_are_counted_by_bit_rate(client: Client) -> None:
    """Home's two graphs (rc.30 findings): the bits of a lossless track's samples, and the bit
    rate of a lossy one, which counted the lossless too."""
    in_library(client)
    facts = await (await client.get("/api/libraries/1/facts")).json()
    formats = {f["format"]: f["n"] for f in facts["formats"]}
    assert formats["FLAC"] == facts["lossless"] > 0 and formats["MP3"] > 0
    assert sum(b["n"] for b in facts["bitrates"]) == sum(formats.values()) - formats["FLAC"]
    assert sum(d["n"] for d in facts["bitdepths"]) == formats["FLAC"]


async def test_covers_from_the_folder_or_the_files(client: Client) -> None:
    saved = await client.get("/api/libraries/1/album/cover", params={"folder": "Covered"})
    assert (saved.status, await saved.read()) == (200, b"\xff\xd8 a cover file")
    embedded = await client.get("/api/libraries/1/album/cover", params={"folder": "Embedded"})
    assert embedded.status == 200
    assert (await embedded.read()).startswith(b"\x89PNG")
    assert embedded.content_type == "image/png"
    for folder in ("Galaxy Sleep", "../..", "Nowhere"):
        response = await client.get("/api/libraries/1/album/cover", params={"folder": folder})
        assert response.status == 404


async def test_a_proposals_new_cover_through_the_service(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """George, 16 December 2026: the preview showed no covers. The page may load images
    from the curator only, so the service fetches the Cover Art Archive's thumbnail, from
    its hosts alone, once."""
    from gexis_curator import albums
    from gexis_curator.proposals import MATCH_KEY

    asked: list[str] = []

    async def stand_in(_client: Any, url: str) -> tuple[bytes, str] | None:
        asked.append(url)
        return (b"\xff\xd8 thumb", "image/jpeg") if "good" in url else None

    monkeypatch.setattr(albums, "fetch_thumbnail", stand_in)
    albums._thumbnails.clear()
    proposals = client.app[MATCH_KEY].proposals

    def waiting(folder: str, thumbnail: str | None) -> int:
        cover = {"url": "", "thumbnail": thumbnail} if thumbnail is not None else None
        chosen: dict[str, Any] = {"release": "r", "changes": [], "cover": cover}
        proposals.keep(1, folder, "sure", [], chosen, {}, None)
        found = proposals.find(1, folder)
        assert found is not None
        return int(found["id"])

    good = waiting("Galaxy Sleep", "https://coverartarchive.org/release/r/good-250.jpg")
    for _ in range(2):
        response = await client.get(f"/api/proposals/{good}/cover")
        assert (response.status, await response.read()) == (200, b"\xff\xd8 thumb")
    assert len(asked) == 1
    elsewhere = waiting("Covered", "https://example.com/good-250.jpg")
    assert (await client.get(f"/api/proposals/{elsewhere}/cover")).status == 404
    failing = waiting("Embedded", "https://ia800.us.archive.org/bad-250.jpg")
    assert (await client.get(f"/api/proposals/{failing}/cover")).status == 502
    none = waiting("Untagged", None)
    assert (await client.get(f"/api/proposals/{none}/cover")).status == 404
    assert len(asked) == 2
