# SPDX-License-Identifier: GPL-3.0-or-later
"""Lyrics from a stand-in LRCLIB, through the preview and apply, with the real workers
(Phase 17; decision 0049; Finding 013)."""

import asyncio
import os
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from answers_for_tests import in_library
from mediafile import MediaFile

from gexis_curator import fresh, lyrics, one_go
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, ONE_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY, Hooks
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
        # Other answers, by the title.
        self.now: dict[str, dict[str, object]] = {}

    async def get(self, request: web.Request) -> web.Response:
        query = dict(request.query)
        self.asked.append(query)
        title = query.get("track_name")
        if title in self.now:
            return web.json_response({"id": 9, **self.now[title]})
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


async def test_found_lyrics_are_written_at_once(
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
    assert found is not None and found["state"] == "applied" and found["chosen"]["lyrics"]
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
    album = tmp_path / "music" / "Album"
    assert MediaFile(str(album / "01 Sung.flac")).lyrics == SYNCED
    assert (album / "01 Sung.lrc").read_text() == SYNCED + "\n"
    assert (album / "02 Spoken.txt").read_text() == "words\n"
    assert not (album / "03 Hummed.lrc").exists()
    assert (await (await client.get("/api/libraries/1/lyrics")).json())["albums"] == 0


@pytest.mark.parametrize(
    "above", ["[ar:Band]\n[ti:Sung]\n[offset:0]\n", "Sung - Band\n\n", "Title: Sung\n", "# mine\n"]
)
async def test_the_users_own_synced_lyrics_are_never_replaced(
    setup: tuple[Client, Lrclib], tmp_path: Path, above: str
) -> None:
    """With other lines above them in the tag, or in the file beside the track."""
    client, lrclib = setup
    album = tmp_path / "music" / "Album"
    own = above + "[00:00.10] my own words\n[00:00.60] checked by hand"
    sung, spoken = album / "01 Sung.flac", album / "02 Spoken.mp3"
    media = MediaFile(str(sung))
    media.lyrics = own
    media.save()
    beside = b"\xef\xbb\xbf" + own.encode() + b"\n"
    spoken.with_suffix(".lrc").write_bytes(beside)
    os.utime(spoken)  # read again, with the file now beside it
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    before = {p.name: p.read_bytes() for p in (sung, spoken)}
    [row] = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    assert row["lyrics"] == {"synced": 3, "plain": 0}
    await client.post("/api/lyrics?profile=1", json={"on": True})
    await client.post("/api/libraries/1/lyrics", json={})
    await idle(client)
    assert {q["track_name"] for q in lrclib.asked} == {"Hummed"}
    assert {p.name: p.read_bytes() for p in (sung, spoken)} == before
    assert spoken.with_suffix(".lrc").read_bytes() == beside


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
    assert found is not None and found["state"] == "applied"
    # With several albums, "now" is ignored: they go to the library's own look-up.
    several = await client.post(
        "/api/libraries/1/lyrics", json={"folders": ["Album", "Album"], "now": True}
    )
    assert (await several.json())["job"]["library"] == "1:lyrics"
    await idle(client)


async def test_lyrics_undone_are_looked_up_again(
    setup: tuple[Client, Lrclib], tmp_path: Path
) -> None:
    """rc.20 findings: lyrics written and undone count as not looked up, in the album list
    and in the library's facts, and the next run asks for them again."""
    client, lrclib = setup
    await client.post("/api/lyrics?profile=1", json={"on": True})
    started = await client.post("/api/libraries/1/lyrics", json={})
    job = (await started.json())["job"]["id"]
    await idle(client)
    [album] = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    assert album["words"]["waiting"] == 0 and album["words"]["notlooked"] == 0
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    assert client.app[MATCH_KEY].proposals.find(1, "Album") is None
    assert (await (await client.get("/api/libraries/1/lyrics")).json())["albums"] == 1
    [album] = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    assert album["words"]["waiting"] == 0 and album["words"]["notlooked"] == 2
    in_library(client)
    facts = await (await client.get("/api/libraries/1/facts")).json()
    assert facts["lyrics"]["waiting"] == 0 and facts["lyrics"]["notlooked"] >= 2
    asked = len(lrclib.asked)
    assert (await client.post("/api/libraries/1/lyrics", json={})).status == 202
    await idle(client)
    assert len(lrclib.asked) > asked
    found = client.app[MATCH_KEY].proposals.find(1, "Album")
    assert found is not None and found["state"] == "applied" and found["chosen"]["lyrics"]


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


OTHER = "[00:00.20] lo lo\n[00:00.70] lo lo lo"


async def refreshed(client: Client, store: fresh.Store, mine: bool = False) -> dict[str, Any]:
    """The album's lyrics refreshed: the job, and what it said of the album."""
    hooks = lyrics.lyrics_hooks(client.app[lyrics.LYRICS_KEY], client.app[ONE_KEY], store)
    cast("dict[str, Hooks]", client.app[SCHEDULER_KEY].hooks)["lyrics"] = hooks
    params = {"refresh": {"group": "g", "mine": mine}}
    job = one_go.start(client.app[JOBS_KEY], 1, "lyrics", ["Album"], params)
    client.app[SCHEDULER_KEY].poke()
    await idle(client)
    return {"job": job, **store.of(job)["Album"]}


def held(album: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(album.iterdir())}


async def undone(client: Client, job: int) -> None:
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)


def says(rows: list[tuple[str, str, str]], n: int) -> dict[str, Any]:
    made = [{"field": f, "was": was, "to": to} for f, was, to in rows]
    of = {"topic": "lyrics", "source": "LRCLIB", "before": None, "after": None}
    return {**of, "rows": made, "n": n}


async def test_a_refresh_replaces_synced_and_plain_lyrics_and_is_undone(
    setup: tuple[Client, Lrclib], tmp_path: Path
) -> None:
    client, lrclib = setup
    store, album = fresh.Store(tmp_path / "fresh"), tmp_path / "music" / "Album"
    await client.post("/api/lyrics?profile=1", json={"on": True})
    first = (await (await client.post("/api/libraries/1/lyrics", json={})).json())["job"]["id"]
    await idle(client)
    # The user's own .lrc, as another program wrote it, and one it keeps by the whole name.
    kept = album / "04 Kept.lrc"
    kept.write_bytes(b"\xef\xbb\xbf[ar:Band]\r\n" + SYNCED.replace("\n", "\r\n").encode())
    (album / "04 Kept.m4a.lrc").write_text(SYNCED)
    before = held(album)
    # Nothing new: every track is asked about, and nothing is written.
    lrclib.asked.clear()
    lrclib.now["Kept"] = {"syncedLyrics": SYNCED.replace("] ", "]  ") + "\n\n"}
    came = await refreshed(client, store)
    assert {q["track_name"] for q in lrclib.asked} == {"Sung", "Spoken", "Hummed", "Kept"}
    assert came["changes"] == [] and came["same"] == {"lyrics": 4} and held(album) == before
    # Synced for the plain one, others for the synced ones; plain never over synced.
    lrclib.now |= {"Kept": {"syncedLyrics": OTHER}, "Spoken": {"syncedLyrics": OTHER}}
    lrclib.now["Sung"] = {"plainLyrics": "la la"}
    came = await refreshed(client, store)
    rows = [("Spoken", "Plain lyrics", "Synced lyrics")]
    rows += [("Kept", "Synced lyrics", "Other synced lyrics")]
    assert came["changes"] == [says(rows, 2)] and came["same"] == {"lyrics": 2}
    for name in ("02 Spoken.mp3", "04 Kept.m4a"):
        assert MediaFile(str(album / name)).lyrics == OTHER
        assert (album / name).with_suffix(".lrc").read_text() == OTHER + "\n"
    assert (album / "04 Kept.m4a.lrc").read_text() == OTHER + "\n"
    assert not (album / "02 Spoken.txt").exists()
    assert (album / "01 Sung.flac").read_bytes() == before["01 Sung.flac"]
    # The look-up before it undone from under it, then the refresh: each gives back its own.
    after = held(album)
    await undone(client, came["job"])
    assert held(album) == before
    came = await refreshed(client, store)
    assert held(album) == after
    await undone(client, first)
    assert not (album / "01 Sung.lrc").exists()
    assert (album / "02 Spoken.lrc").read_text() == OTHER + "\n"
    await undone(client, came["job"])
    assert set(held(album)) == set(before) - {"01 Sung.lrc", "02 Spoken.txt"}
    assert (album / "04 Kept.lrc").read_bytes() == before["04 Kept.lrc"]
    assert MediaFile(str(album / "02 Spoken.mp3")).lyrics is None


async def test_a_refresh_replaces_plain_lyrics_by_other_plain_ones(
    setup: tuple[Client, Lrclib], tmp_path: Path
) -> None:
    client, lrclib = setup
    store, album = fresh.Store(tmp_path / "fresh"), tmp_path / "music" / "Album"
    (album / "02 Spoken.txt").write_bytes(b"old\r\nwords\r\n\r\n")
    before = held(album)
    lrclib.now = {"Sung": {}, "Spoken": {"plainLyrics": "old\nwords"}}
    assert (await refreshed(client, store))["changes"] == [] and held(album) == before
    lrclib.now["Spoken"] = {"plainLyrics": "new\nwords"}
    came = await refreshed(client, store)
    assert came["changes"] == [says([("Spoken", "Plain lyrics", "Other plain lyrics")], 1)]
    assert MediaFile(str(album / "02 Spoken.mp3")).lyrics == "new\nwords"
    assert (album / "02 Spoken.txt").read_text() == "new\nwords\n"
    await undone(client, came["job"])
    assert held(album) == before


async def test_a_refresh_leaves_what_lrclib_has_nothing_for(
    setup: tuple[Client, Lrclib], tmp_path: Path
) -> None:
    client, lrclib = setup
    store, album = fresh.Store(tmp_path / "fresh"), tmp_path / "music" / "Album"
    media = MediaFile(str(album / "02 Spoken.mp3"))
    media.lyrics = "my words"
    media.save()
    lrclib.now |= {t: {} for t in ("Sung", "Spoken")} | {"Kept": {"instrumental": True}}
    before = held(album)
    came = await refreshed(client, store)
    assert came["changes"] == [] and came["kept"] == [] and came["same"] == {"lyrics": 4}
    assert held(album) == before


async def test_lyrics_typed_by_hand_stay_in_a_refresh_unless_they_are_to_go(
    setup: tuple[Client, Lrclib], tmp_path: Path
) -> None:
    client, lrclib = setup
    store, album = fresh.Store(tmp_path / "fresh"), tmp_path / "music" / "Album"
    tracks = {"02 Spoken.mp3": {"lyrics": "typed by me"}}
    body = {"folders": ["Album"], "album": {}, "tracks": tracks, "write": True}
    assert (await client.post("/api/libraries/1/edit", json=body)).status == 202
    await idle(client)
    before = held(album)
    assert before["02 Spoken.txt"] == b"typed by me\n"
    lrclib.now["Spoken"] = {"syncedLyrics": OTHER}
    came = await refreshed(client, store)
    # The track without any gets them all the same.
    assert came["changes"] == [says([("Sung", "No lyrics", "Synced lyrics")], 1)]
    assert came["kept"] == [says([("Spoken", "Plain lyrics", "Synced lyrics")], 1)]
    assert came["same"] == {"lyrics": 2}
    assert held(album)["02 Spoken.mp3"] == before["02 Spoken.mp3"]
    assert MediaFile(str(album / "01 Sung.flac")).lyrics == SYNCED
    came = await refreshed(client, store, mine=True)
    assert came["kept"] == [] and came["changes"][0]["n"] == 1
    assert MediaFile(str(album / "02 Spoken.mp3")).lyrics == OTHER
    assert not (album / "02 Spoken.txt").exists()
    await undone(client, came["job"])
    assert held(album)["02 Spoken.mp3"] == before["02 Spoken.mp3"]
    assert (album / "02 Spoken.txt").read_bytes() == b"typed by me\n"


async def test_a_refresh_taken_up_again_still_says_what_it_found(
    setup: tuple[Client, Lrclib], tmp_path: Path
) -> None:
    client, _lrclib = setup
    service, store = client.app[lyrics.LYRICS_KEY], fresh.Store(tmp_path / "fresh")
    hooks = lyrics.lyrics_hooks(service, client.app[ONE_KEY], store)
    assert hooks.record is not None and hooks.again is not None
    job = {"id": 7, "params": {"library": 1, "refresh": {"group": "g"}}}
    change: dict[str, Any] = {"file": "01 Sung.flac", "tags": [{}], "path": None}
    edit = {"state": "edited", "changes": [change]}
    for n, token in ((1, "changed meanwhile"), (2, "")):
        said = fresh.came([fresh.entry("lyrics", n=n)])
        detail = {"state": "looked", "tracks": {}, "edit": edit, "token": token, "fresh": said}
        came = hooks.record(job, "Album", "done", detail)
        assert came["state"] == ("waiting" if n == 1 else "proposed")
        assert store.of(7)["Album"]["changes"][0]["n"] == n
        assert hooks.again(job, "Album") is (n == 1)


async def test_a_refresh_undone_isnt_offered_again(
    setup: tuple[Client, Lrclib], tmp_path: Path
) -> None:
    client, lrclib = setup
    store, album = fresh.Store(tmp_path / "fresh"), tmp_path / "music" / "Album"
    await client.post("/api/lyrics?profile=1", json={"on": True})
    await client.post("/api/libraries/1/lyrics", json={})
    await idle(client)
    before = held(album)
    lrclib.now["Spoken"] = {"syncedLyrics": OTHER}
    await undone(client, (await refreshed(client, store))["job"])
    assert held(album) == before
    assert (await (await client.get("/api/libraries/1/lyrics")).json())["albums"] == 0
    await client.post("/api/libraries/1/lyrics", json={})
    await idle(client)
    assert held(album) == before


async def test_a_refresh_leaves_notes_and_fuller_lyrics(
    setup: tuple[Client, Lrclib], tmp_path: Path
) -> None:
    """A .txt that is no lyrics; lyrics of more than twice the lines, as with a translation; and
    the same ones with their times written another way."""
    client, lrclib = setup
    store, album = fresh.Store(tmp_path / "fresh"), tmp_path / "music" / "Album"
    notes = b"Recorded in a hall in Lisbon, 3 May 1998.\r\n"
    for name in ("02 Spoken.txt", "04 Kept.txt"):
        (album / name).write_bytes(notes)
    lines = [f"[00:00.{n}0] line {n}\nand its translation\n" for n in range(1, 6)]
    full = "".join(lines).encode()
    (album / "01 Sung.lrc").write_bytes(full)
    lrclib.now |= {"Kept": {"syncedLyrics": OTHER}}
    came = await refreshed(client, store)
    assert (album / "04 Kept.lrc").read_text() == OTHER + "\n"
    assert MediaFile(str(album / "02 Spoken.mp3")).lyrics == "words"
    assert (album / "02 Spoken.txt").read_bytes() == (album / "04 Kept.txt").read_bytes() == notes
    assert (album / "01 Sung.lrc").read_bytes() == full
    assert came["changes"][0]["n"] == 2
    # Asked again, nothing is new, however the times are written.
    lrclib.now["Kept"] = {"syncedLyrics": OTHER.replace("[00:", "[0:").replace("0]", "]")}
    came = await refreshed(client, store)
    assert came["changes"] == [] and came["same"] == {"lyrics": 4}
