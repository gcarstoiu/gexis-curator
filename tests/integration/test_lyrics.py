# SPDX-License-Identifier: GPL-3.0-or-later
"""Lyrics from a stand-in LRCLIB, through the preview and apply, with the real workers
(Phase 17; decision 0049; Finding 013)."""

import asyncio
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from mediafile import MediaFile

from gexis_curator import lyrics
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.lyrics import LYRICS_KEY
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
ServerMaker = Callable[[web.Application], Awaitable[TestServer]]
AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
SYNCED = "[00:00.10] la la\n[00:00.60] la la la"


async def never_breached(_password: str) -> bool:
    return False


class Lrclib:
    """Answers /api/get as LRCLIB does: synced for one title, plain for another, instrumental
    for a third, 404 otherwise; it keeps what it was asked."""

    def __init__(self) -> None:
        self.asked: list[dict[str, str]] = []

    async def get(self, request: web.Request) -> web.Response:
        query = dict(request.query)
        self.asked.append(query)
        title = query.get("track_name")
        if title == "Sung":
            return web.json_response({"id": 1, "syncedLyrics": SYNCED, "plainLyrics": "la la"})
        if title == "Spoken" and "album_name" not in query:
            return web.json_response({"id": 2, "syncedLyrics": None, "plainLyrics": "words"})
        if title == "Hummed":
            return web.json_response({"id": 3, "instrumental": True})
        return web.json_response({"code": 404, "name": "TrackNotFound"}, status=404)


@pytest.fixture
async def setup(
    aiohttp_client: ClientMaker, aiohttp_server: ServerMaker, tmp_path: Path
) -> tuple[Client, Lrclib]:
    lrclib = Lrclib()
    fake = web.Application()
    fake.router.add_get("/api/get", lrclib.get)
    server = await aiohttp_server(fake)
    music = tmp_path / "music"
    (music / "Album").mkdir(parents=True)
    for number, (title, source) in enumerate(
        (
            ("Sung", "silence.flac"),
            ("Spoken", "silence.mp3"),
            ("Hummed", "silence.ogg"),
            ("Kept", "silence.m4a"),
        ),
        1,
    ):
        name = f"0{number} {title}{Path(source).suffix}"
        shutil.copyfile(AUDIO / source, music / "Album" / name)
        media = MediaFile(str(music / "Album" / name))
        media.title, media.artist, media.album, media.track = title, "Band", "Album", number
        if title == "Kept":
            media.lyrics = SYNCED
        media.save()
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    client = await aiohttp_client(
        create_app(
            config,
            cost=Scrypt(n=2**10),
            breach_check=never_breached,
            lyrics_api=str(server.make_url("/api/")),
        )
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    assert (await client.post("/api/libraries", json=body)).status == 201
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return client, lrclib


async def idle(client: Client) -> None:
    for _ in range(600):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def test_lyrics_are_off_until_turned_on(setup: tuple[Client, Lrclib]) -> None:
    client, lrclib = setup
    shown = await (await client.get("/api/libraries/1/lyrics")).json()
    assert shown == {"on": False, "albums": 0, "tracks": 0, "job": None}
    assert (await client.post("/api/libraries/1/lyrics", json={})).status == 409
    assert not lrclib.asked


async def test_found_lyrics_wait_in_the_preview_then_are_written(
    setup: tuple[Client, Lrclib], tmp_path: Path
) -> None:
    client, lrclib = setup
    assert (await (await client.post("/api/lyrics?profile=1", json={"on": True})).json()) == {
        "on": True
    }
    shown = await (await client.get("/api/libraries/1/lyrics")).json()
    assert shown["albums"] == 1 and shown["tracks"] == 4
    assert (await client.post("/api/libraries/1/lyrics", json={})).status == 202
    await idle(client)
    # The track with synced lyrics already isn't asked for; the album is asked first.
    titles = [q["track_name"] for q in lrclib.asked]
    assert "Kept" not in titles and lrclib.asked[0]["album_name"] == "Album"
    found = client.app[MATCH_KEY].proposals.find(1, "Album")
    assert found is not None and found["state"] == "edited" and found["chosen"]["lyrics"]
    changes = {c["file"]: c for c in found["chosen"]["changes"]}
    assert changes["01 Sung.flac"]["sidecars"] == [{"ext": ".lrc", "text": SYNCED + "\n"}]
    assert changes["02 Spoken.mp3"]["sidecars"] == [{"ext": ".txt", "text": "words\n"}]
    looked = await (
        await client.get("/api/libraries/1/lyrics/album", params={"folder": "Album"})
    ).json()
    states = {name: t["state"] for name, t in looked["lyrics"]["tracks"].items()}
    assert states == {
        "01 Sung.flac": "synced",
        "02 Spoken.mp3": "plain",
        "03 Hummed.ogg": "instrumental",
        "04 Kept.m4a": "kept",
    }
    assert (await client.post(f"/api/proposals/{found['id']}/apply", json={})).status == 202
    await idle(client)
    album = tmp_path / "music" / "Album"
    assert MediaFile(str(album / "01 Sung.flac")).lyrics == SYNCED
    assert (album / "01 Sung.lrc").read_text() == SYNCED + "\n"
    assert (album / "02 Spoken.txt").read_text() == "words\n"
    assert not (album / "03 Hummed.lrc").exists()
    assert (await (await client.get("/api/libraries/1/lyrics")).json())["albums"] == 0


async def test_lyrics_kept_while_the_album_was_busy_are_proposed_by_themselves(
    setup: tuple[Client, Lrclib],
) -> None:
    """George's diagnostics, 18 December 2026: lyrics found while their album was busy
    waited for a look-up started by hand. Now, once nothing else works on the library, a
    run of their own looks them up again (the album may have changed under the first) and
    proposes them."""
    client, lrclib = setup
    await client.post("/api/lyrics?profile=1", json={"on": True})
    assert (await client.post("/api/libraries/1/lyrics", json={})).status == 202
    await idle(client)
    proposals = client.app[MATCH_KEY].proposals
    found = proposals.find(1, "Album")
    assert found is not None
    # As a look-up that ended while the album was being written leaves it.
    proposals.forget(found["id"])
    store = client.app[LYRICS_KEY].lyrics
    kept = store.get(1, "Album")
    assert kept is not None
    store.keep(1, "Album", "waiting", kept["tracks"])
    asked = len(lrclib.asked)
    jobs = client.app[JOBS_KEY]
    first = jobs.newest("1:lyrics")
    await client.post("/api/libraries/1/scan", json={})
    for _ in range(200):
        held = [j for j in jobs.all() if j["params"].get("held")]
        if held and held[0]["state"] == "finished" and not jobs.runnable():
            break
        await asyncio.sleep(0.05)
    assert [(j["kind"], j["params"].get("group"), j["outcomes"]) for j in held] == [
        ("lyrics", first, {"proposed": 1})
    ]
    again = proposals.find(1, "Album")
    assert again is not None and again["state"] == "edited" and again["chosen"]["lyrics"]
    assert len(lrclib.asked) > asked
    # Nothing waits now: the next job's end starts no other.
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await asyncio.sleep(0.2)
    assert len([j for j in jobs.all() if j["params"].get("held")]) == 1


async def test_chosen_albums_are_looked_up_again(setup: tuple[Client, Lrclib]) -> None:
    client, lrclib = setup
    await client.post("/api/lyrics?profile=1", json={"on": True})
    assert (await client.post("/api/libraries/1/lyrics", json={})).status == 202
    await idle(client)
    asked = len(lrclib.asked)
    assert (await (await client.get("/api/libraries/1/lyrics")).json())["albums"] == 0
    again = await client.post("/api/libraries/1/lyrics", json={"folders": ["Album"]})
    assert again.status == 202 and (await again.json())["albums"] == 1
    await idle(client)
    assert len(lrclib.asked) > asked


async def test_albums_that_cant_be_looked_up_again_say_why(setup: tuple[Client, Lrclib]) -> None:
    """Looking up chosen albums' lyrics again refuses an album waiting in Review, and says so
    (decision 0061); with lyrics off, it says where to turn them on."""
    client, _ = setup
    off = await client.post("/api/libraries/1/lyrics", json={"folders": ["Album"]})
    assert (off.status, (await off.json())["message"]) == (
        409,
        "lyrics from LRCLIB are turned off for this library. Turn them on in its profile, "
        "in Settings → Profiles.",
    )
    await client.post("/api/lyrics?profile=1", json={"on": True})
    client.app[MATCH_KEY].proposals.keep(1, "Album", "review", [], None, {}, None)
    refused = await client.post("/api/libraries/1/lyrics", json={"folders": ["Album"]})
    assert (refused.status, (await refused.json())["message"]) == (
        422,
        "1 album waits in Identify: pick a release there, or skip, first.",
    )


async def test_one_album_asked_for_now_is_looked_up_on_its_own(
    setup: tuple[Client, Lrclib],
) -> None:
    """Decision 0079: one album's Find lyrics… in its panel runs on the user's queue, not
    appended to a look-up of the library under way."""
    client, _lrclib = setup
    await client.post("/api/lyrics?profile=1", json={"on": True})
    asked = await client.post("/api/libraries/1/lyrics", json={"folders": ["Album"], "now": True})
    assert asked.status == 202
    job = (await asked.json())["job"]
    assert job["library"] == "1:you" and job["params"]["now"] is True
    await idle(client)
    found = client.app[MATCH_KEY].proposals.find(1, "Album")
    assert found is not None and found["state"] == "edited"
    # With several albums, "now" is ignored: they go to the library's own look-up.
    several = await client.post(
        "/api/libraries/1/lyrics", json={"folders": ["Album", "Album"], "now": True}
    )
    assert (await several.json())["job"]["library"] == "1:lyrics"
    await idle(client)


async def test_lyrics_discarded_are_looked_up_again(
    setup: tuple[Client, Lrclib], tmp_path: Path
) -> None:
    """rc.20 findings: lyrics proposed and discarded count as not looked up, in the album
    list and in the library's facts, and the next run asks for them again."""
    client, lrclib = setup
    await client.post("/api/lyrics?profile=1", json={"on": True})
    await client.post("/api/libraries/1/lyrics", json={})
    await idle(client)
    found = client.app[MATCH_KEY].proposals.find(1, "Album")
    assert found is not None and found["state"] == "edited"
    [album] = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    assert album["words"]["waiting"] == 2 and album["words"]["notlooked"] == 0
    out = await client.post("/api/libraries/1/unedit", json={"proposals": [found["id"]]})
    assert (await out.json()) == {"discarded": 1}
    assert (await (await client.get("/api/libraries/1/lyrics")).json())["albums"] == 1
    [album] = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    assert album["words"]["waiting"] == 0 and album["words"]["notlooked"] == 2
    facts = await (await client.get("/api/libraries/1/facts")).json()
    assert facts["lyrics"]["waiting"] == 0 and facts["lyrics"]["notlooked"] >= 2
    asked = len(lrclib.asked)
    assert (await client.post("/api/libraries/1/lyrics", json={})).status == 202
    await idle(client)
    assert len(lrclib.asked) > asked
    found = client.app[MATCH_KEY].proposals.find(1, "Album")
    assert found is not None and found["state"] == "edited" and found["chosen"]["lyrics"]


def test_a_look_up_kept_from_before_is_asked_again_once_its_files_lack_it() -> None:
    """Look-ups proposed before rc.20 and since undone or discarded weren't marked: one with
    a track found that has no lyrics in its file, and that nothing waits to write, is
    looked up again."""
    tracks = {"01 a.flac": "synced", "02 b.mp3": "none"}
    summary = {"unlyriced": ["01 a.flac", "02 b.mp3"]}
    assert lyrics.asked_again("proposed", {"state": "applied"}, summary, tracks)
    assert not lyrics.asked_again("proposed", {"state": "edited"}, summary, tracks)
    assert not lyrics.asked_again("proposed", None, {"unlyriced": ["02 b.mp3"]}, tracks)
    assert not lyrics.asked_again("nothing", None, summary, tracks)
