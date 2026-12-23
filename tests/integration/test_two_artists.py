# SPDX-License-Identifier: GPL-3.0-or-later
"""Albums credited to several artists (decision 0080) over HTTP: each artist listed with the
album, looked up by their own MusicBrainz artist, the one shown with the album picked by the
user and written into its folder as artist.jpg and artist.nfo, never over the user's own
file nor while the album waits in Identify, and put back; a biography chosen among those
found."""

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
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
# The stand-in look-up finds a picture and biographies for artists starting with "a".
ROOF = "a1111111-0000-0000-0000-000000000000"
KITE = "a2222222-0000-0000-0000-000000000000"
RELEASE = "r3333333-0000-0000-0000-000000000000"
DUETS = "Tin Roof/2019 - Duets"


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
    make(
        music / "Tin Roof" / "2017 - Alone" / "01.mp3",
        title="t",
        album="Alone",
        albumartist="Tin Roof",
        mb_albumartistid=ROOF,
    )
    for n in (1, 2):
        make(
            music / DUETS / f"0{n}.mp3",
            title=f"t{n}",
            album="Duets",
            albumartist="Tin Roof & Kite Season",
            albumartists=["Tin Roof", "Kite Season"],
            mb_albumartistids=[ROOF, KITE],
            mb_albumid=RELEASE,
        )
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


async def shown(client: Client) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    data = await (await client.get("/api/libraries/1/artists")).json()
    return {a["mbid"]: a for a in data["artists"]}, data["albums"]


async def test_each_artist_is_listed_looked_up_and_shown_as_picked(
    client: Client, tmp_path: Path
) -> None:
    duets = tmp_path / "music" / DUETS
    artists, albums = await shown(client)
    # Filed under the first credited artist (0062), listed under each.
    assert artists[ROOF]["folder"] == "Tin Roof" and artists[ROOF]["shared"] == [DUETS]
    assert artists[KITE]["folder"] is None and artists[KITE]["albums"] == [DUETS]
    assert artists[KITE]["name"] == "Kite Season"
    assert albums[DUETS]["credits"] == [
        {"mbid": ROOF, "name": "Tin Roof"},
        {"mbid": KITE, "name": "Kite Season"},
    ]
    assert albums[DUETS]["shown"] == ROOF and not albums[DUETS]["picked"]

    # Both are looked up; Kite Season, with no folder and no album shown with it, is kept
    # in the curator with nothing waiting to be written.
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    artists, _ = await shown(client)
    assert artists[ROOF]["state"] == "found" and artists[ROOF]["detail"]["waiting"] == [
        "picture",
        "bio",
    ]
    assert artists[KITE]["state"] == "found" and artists[KITE]["detail"]["waiting"] == []
    assert [b["source"] for b in artists[KITE]["detail"]["bios"]] == ["Wikipedia", "TheAudioDB"]

    # Writing Tin Roof writes its folder, and the album shown with it: no folder.jpg there.
    (duets / "folder.jpg").write_bytes(b"the album's own cover")
    written = await client.post(
        "/api/libraries/1/artists/apply", json={"artists": [artists[ROOF]["id"]]}
    )
    assert written.status == 202
    await idle(client)
    assert (tmp_path / "music" / "Tin Roof" / "folder.jpg").is_file()
    assert (duets / "artist.jpg").read_bytes() == b"\xff\xd8\xff\xe0 picture"
    assert (
        f"<musicBrainzArtistID>{ROOF}</musicBrainzArtistID>" in (duets / "artist.nfo").read_text()
    )
    assert (duets / "folder.jpg").read_bytes() == b"the album's own cover"
    _, albums = await shown(client)
    assert {(w["name"], w["mbid"]) for w in albums[DUETS]["written"]} == {
        ("artist.jpg", ROOF),
        ("artist.nfo", ROOF),
    }

    # Kite Season picked: its picture and biography take Tin Roof's place in the album.
    picked = await client.post(
        "/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": KITE}
    )
    assert (await picked.json())["found"] is True
    await idle(client)
    assert (
        f"<musicBrainzArtistID>{KITE}</musicBrainzArtistID>" in (duets / "artist.nfo").read_text()
    )
    artists, albums = await shown(client)
    assert albums[DUETS]["shown"] == KITE and albums[DUETS]["picked"]
    assert {(w["name"], w["mbid"]) for w in albums[DUETS]["written"]} == {
        ("artist.jpg", KITE),
        ("artist.nfo", KITE),
    }
    assert artists[KITE]["shown"] == [DUETS] and artists[ROOF]["shown"] == []

    # Another of its biographies chosen: written again where it was written.
    chose = await client.post(
        "/api/libraries/1/artists/bio", json={"mbid": KITE, "source": "TheAudioDB"}
    )
    assert chose.status == 202
    await idle(client)
    assert "Another made-up life." in (duets / "artist.nfo").read_text()
    missing = await client.post(
        "/api/libraries/1/artists/bio", json={"mbid": KITE, "source": "Nowhere"}
    )
    assert missing.status == 404

    # Put back: what was written for Kite Season into the album goes, the user's own stays.
    back = await client.post(
        "/api/libraries/1/artists/put-back", json={"artists": [artists[KITE]["id"]]}
    )
    assert back.status == 202
    await idle(client)
    assert not (duets / "artist.jpg").exists() and not (duets / "artist.nfo").exists()
    assert (duets / "folder.jpg").read_bytes() == b"the album's own cover"
    _, albums = await shown(client)
    assert albums[DUETS]["written"] == []


async def test_an_album_artist_is_picked_only_among_those_credited(client: Client) -> None:
    other = "a9999999-0000-0000-0000-000000000000"
    refused = await client.post(
        "/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": other}
    )
    assert refused.status == 404
    alone = await client.post(
        "/api/libraries/1/album/artist", json={"folder": "Tin Roof/2017 - Alone", "mbid": ROOF}
    )
    assert alone.status == 404
    # Nothing looked up yet: picked, with nothing to write.
    picked = await client.post(
        "/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": KITE}
    )
    assert await picked.json() == {"job": None, "found": False}


async def test_an_album_waiting_in_identify_is_not_written_into(
    client: Client, tmp_path: Path
) -> None:
    duets = tmp_path / "music" / DUETS
    proposals = client.app[MATCH_KEY].proposals
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    # Identified again, it waits in Identify: Library doesn't act on it (decision 0079).
    proposals.keep(1, DUETS, "review", [], None, {}, None)
    artists, albums = await shown(client)
    assert artists[ROOF]["shown"] == [] and not albums[DUETS]["in_library"]
    await client.post("/api/libraries/1/artists/apply", json={"artists": [artists[ROOF]["id"]]})
    await idle(client)
    assert (tmp_path / "music" / "Tin Roof" / "folder.jpg").is_file()
    assert not (duets / "artist.jpg").exists()
    picked = await client.post(
        "/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": KITE}
    )
    assert await picked.json() == {"job": None, "found": True}

    # Back in Library, it is written; in Identify again, Put back still removes it.
    found = proposals.find(1, DUETS)
    assert found is not None
    proposals.forget(found["id"])
    picked = await client.post(
        "/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": ROOF}
    )
    assert (await picked.json())["job"] is not None
    await idle(client)
    assert (duets / "artist.jpg").is_file()
    proposals.keep(1, DUETS, "review", [], None, {}, None)
    artists, _ = await shown(client)
    assert artists[ROOF]["wrote"] == [DUETS]
    await client.post("/api/libraries/1/artists/put-back", json={"artists": [artists[ROOF]["id"]]})
    await idle(client)
    assert not (duets / "artist.jpg").exists() and not (duets / "artist.nfo").exists()


async def test_the_users_own_file_in_the_album_is_never_replaced(
    client: Client, tmp_path: Path
) -> None:
    duets = tmp_path / "music" / DUETS
    (duets / "artist.jpg").write_bytes(b"the user's own")
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    artists, _ = await shown(client)
    await client.post("/api/libraries/1/artists/apply", json={"artists": [artists[ROOF]["id"]]})
    await idle(client)
    assert (duets / "artist.jpg").read_bytes() == b"the user's own"
    _, albums = await shown(client)
    assert [w["name"] for w in albums[DUETS]["written"]] == ["artist.nfo"]
