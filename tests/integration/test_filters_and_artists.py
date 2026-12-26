# SPDX-License-Identifier: GPL-3.0-or-later
"""The Library's filters and artist pages over HTTP (decision 0053): what the album list
carries for the filters, files read again once, saved filters, an artist's discography from
a stand-in MusicBrainz, and the picture already in an artist's folder."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from audio_for_tests import make

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.artists import ARTISTS_KEY
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
ServerMaker = Callable[[web.Application], Awaitable[TestServer]]
BAND = "a" + "1" * 7 + "-0000-0000-0000-000000000000"
GROUP = "d" + "4" * 7 + "-0000-0000-0000-000000000000"
SYNCED = "[00:00.10] la la\n[00:00.60] la la la"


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
    extras: tuple[tuple[str, dict[str, Any]], ...] = (
        ("01.mp3", {"lyrics": SYNCED, "bpm": 120}),
        ("02.mp3", {}),
    )
    for name, extra in extras:
        make(
            music / "Band" / "2001 - One" / name,
            title="t",
            album="One",
            albumartist="Band",
            artist="Band",
            mb_albumartistid=BAND,
            mb_releasegroupid=GROUP,
            **extra,
        )
    make(music / "Band" / "2003 - Two" / "01.flac", title="t", album="Two", artist="Guest")
    (music / "Band" / "folder.jpg").write_bytes(b"\xff\xd8 picture")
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
    await idle(client)
    return client


async def albums(client: Client) -> dict[str, dict[str, Any]]:
    data = await (await client.get("/api/libraries/1/albums")).json()
    return {a["folder"]: a for a in data["albums"]}


async def test_the_album_list_carries_what_the_filters_read(client: Client) -> None:
    found = await albums(client)
    one, two = found["Band/2001 - One"], found["Band/2003 - Two"]
    assert one["read"] and one["lyrics"] == {"synced": 1, "plain": 0}
    assert one["bpm"] == 1 and one["key"] == 0 and one["mood"] == 0
    assert one["quality"] == "lossy" and two["quality"] == "lossless"
    assert one["albumartist"] == "Band" and one["mbartist"] == BAND
    assert one["releasegroup"] == GROUP and two["artists"] == ["Guest"]
    assert one["looked"] is None and one["analysed"] is None and one["written"] is None


async def stale(client: Client) -> int:
    listed = await (await client.get("/api/libraries")).json()
    return int(listed["libraries"][0]["counts"]["stale"])


async def test_files_read_before_are_read_once_more(client: Client) -> None:
    conn = client.app[MATCH_KEY].libraries.conn
    conn.execute("UPDATE files SET extra = NULL, read_v = 1")
    conn.execute("UPDATE folders SET named = NULL")
    client.app[MATCH_KEY].libraries.touched(1)  # as whatever changes the index does
    assert not (await albums(client))["Band/2001 - One"]["read"]
    # The check's sheet says how many files it reads once more.
    readable = conn.execute("SELECT COUNT(*) FROM files WHERE error IS NULL").fetchone()[0]
    assert await stale(client) == readable > 0
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert all(a["read"] for a in (await albums(client)).values())
    assert await stale(client) == 0
    # Read once: the next check reads nothing.
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert conn.execute("SELECT COUNT(*) FROM files WHERE read_v < 2").fetchone()[0] == 0


async def test_saved_filters(client: Client) -> None:
    assert (await (await client.get("/api/filters")).json()) == {"filters": []}
    kept = [{"name": " No lyrics ", "conds": [{"field": "lyrics", "values": ["none"]}]}]
    answer = await client.post("/api/filters", json={"filters": kept})
    assert answer.status == 200
    assert (await (await client.get("/api/filters")).json())["filters"][0]["name"] == "No lyrics"
    twice = [kept[0], {"name": "no lyrics", "conds": kept[0]["conds"]}]
    assert (await client.post("/api/filters", json={"filters": twice})).status == 400
    for bad in ([{"name": "x", "conds": []}], [{"name": "", "conds": kept[0]["conds"]}], ["x"]):
        assert (await client.post("/api/filters", json={"filters": bad})).status == 400


async def test_a_saved_filter_leaves_the_others(client: Client) -> None:
    """The service changes its own list: a page that read it before another device saved a
    filter, or that couldn't read it, took the others away."""

    async def ask(what: str, body: dict[str, Any]) -> tuple[int, list[str]]:
        answer = await client.post(f"/api/filters/{what}", json=body)
        found = await answer.json()
        return answer.status, [f["name"] for f in found.get("filters", [])]

    conds = [{"field": "lyrics", "values": ["none"]}]
    assert await ask("save", {"name": "On the phone", "conds": conds}) == (200, ["On the phone"])
    assert (await ask("save", {"name": " Here ", "conds": conds}))[1] == ["On the phone", "Here"]
    # A name taken meanwhile: refused, with the list as it is.
    assert await ask("save", {"name": "here", "conds": conds}) == (409, ["On the phone", "Here"])
    assert await ask("rename", {"name": "Here", "to": "on the phone"}) == (
        409,
        ["On the phone", "Here"],
    )
    assert await ask("rename", {"name": "Here", "to": "HERE"}) == (200, ["On the phone", "HERE"])
    assert await ask("rename", {"name": "Gone", "to": "Back"}) == (404, ["On the phone", "HERE"])
    kept = (await (await client.get("/api/filters")).json())["filters"]
    assert kept[1] == {"name": "HERE", "conds": conds}
    assert (await ask("save", {"name": "", "conds": conds}))[0] == 400
    assert (await ask("save", {"name": "Empty", "conds": []}))[0] == 400
    assert await ask("delete", {"name": "On the phone"}) == (200, ["HERE"])
    # Deleted elsewhere already: it is as asked.
    assert await ask("delete", {"name": "On the phone"}) == (200, ["HERE"])
    # A page open since before the update still sends its whole list.
    old = await client.post(
        "/api/filters", json={"filters": [*kept, {"name": "Old", "conds": conds}]}
    )
    assert [f["name"] for f in (await old.json())["filters"]] == ["On the phone", "HERE", "Old"]


async def test_an_artists_discography(client: Client, aiohttp_server: ServerMaker) -> None:
    asked: list[dict[str, str]] = []

    async def release_groups(request: web.Request) -> web.Response:
        asked.append(dict(request.query))
        offset = int(request.query["offset"])
        groups: list[dict[str, Any]] = [
            {"id": f"g{offset + i}", "title": f"Record {offset + i}", "primary-type": "Album"}
            for i in range(100 if offset == 0 else 20)
        ]
        groups[0].update({"first-release-date": "1999-05-01", "secondary-types": ["Live"]})
        return web.json_response({"release-group-count": 120, "release-groups": groups})

    fake = web.Application()
    fake.router.add_get("/ws/2/release-group", release_groups)
    server = await aiohttp_server(fake)
    client.app[ARTISTS_KEY].server = lambda: {"host": f"127.0.0.1:{server.port}", "https": False}
    answer = await client.get("/api/libraries/1/artists/discography", params={"mbid": BAND})
    found = await answer.json()
    assert answer.status == 200 and found["total"] == 120 and len(found["groups"]) == 120
    assert found["groups"][0] == {
        "id": "g0",
        "title": "Record 0",
        "year": "1999",
        "type": "Album",
        "secondary": ["Live"],
    }
    assert asked[0]["artist"] == BAND and asked[0]["release-group-status"] == "website-default"
    # Kept for an hour: asked again, MusicBrainz isn't.
    await client.get("/api/libraries/1/artists/discography", params={"mbid": BAND})
    assert len(asked) == 2
    bad = await client.get("/api/libraries/1/artists/discography", params={"mbid": "x"})
    assert bad.status == 404


async def test_the_picture_in_an_artists_folder(client: Client) -> None:
    url = "/api/libraries/1/artists/folder-picture"
    found = await client.get(url, params={"folder": "Band"})
    assert found.status == 200 and await found.read() == b"\xff\xd8 picture"
    for folder in ("Band/2001 - One", "..", "../music/Band", ""):
        assert (await client.get(url, params={"folder": folder})).status == 404


async def test_release_types_on_artist_pages(client: Client, aiohttp_server: ServerMaker) -> None:
    # The library's profile holds them (decision 0070).
    url = "/api/artists/release-types?profile=1"
    chosen = {"types": ["Album", "EP"], "extras": ["Live", "Compilation"], "unofficial": False}
    assert await (await client.get(url)).json() == chosen
    for bad in (
        {"types": ["Album"], "extras": [], "unofficial": "yes"},
        {"types": ["Albums"], "extras": [], "unofficial": False},
        {"types": [], "extras": ["Bootleg"], "unofficial": False},
    ):
        assert (await client.post(url, json=bad)).status == 400
    mine = {"types": ["Single", "Album"], "extras": ["Audio drama"], "unofficial": True}
    answer = await client.post(url, json=mine)
    kept = {"types": ["Album", "Single"], "extras": ["Audio drama"], "unofficial": True}
    assert answer.status == 200 and await answer.json() == kept
    assert await (await client.get(url)).json() == kept

    # Unofficial releases too: MusicBrainz is asked for every release group.
    asked: list[dict[str, str]] = []

    async def release_groups(request: web.Request) -> web.Response:
        asked.append(dict(request.query))
        return web.json_response({"release-group-count": 0, "release-groups": []})

    fake = web.Application()
    fake.router.add_get("/ws/2/release-group", release_groups)
    server = await aiohttp_server(fake)
    client.app[ARTISTS_KEY].server = lambda: {"host": f"127.0.0.1:{server.port}", "https": False}
    await client.get("/api/libraries/1/artists/discography", params={"mbid": BAND})
    assert asked[-1]["release-group-status"] == "all"
    # Turned off again: asked anew, not answered from what "all" gave.
    await client.post(url, json={**kept, "unofficial": False})
    await client.get("/api/libraries/1/artists/discography", params={"mbid": BAND})
    assert len(asked) == 2 and asked[-1]["release-group-status"] == "website-default"
