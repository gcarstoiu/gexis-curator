# SPDX-License-Identifier: GPL-3.0-or-later
"""Artist pictures and biographies over HTTP (Phase 15): which artists are looked up, the
look-up job, what it keeps, and the order of sources; a stand-in for the worker."""

import asyncio
import hashlib
import io
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered
from audio_for_tests import make
from PIL import Image

from gexis_curator import tidying
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.art import ART_KEY
from gexis_curator.artists import (
    ARTISTS_KEY,
    artist_files,
    artist_hooks,
    file_hooks,
    keep_own,
    keep_picture,
    wanted_of,
)
from gexis_curator.config import Config
from gexis_curator.covers import COVERS_KEY
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.keys import KEYS_KEY
from gexis_curator.library import SERVICE_KEY as LIBRARY_KEY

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
        ("One/A", SPREAD, "Spread"),
        ("Two/B", SPREAD, "Spread"),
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
    # Other has its files already; Spread is looked up though it has no folder of its own.
    assert (plan["artists"], plan["without_folder"], plan["mirror"]) == (2, 1, False)
    # No keys: fanart.tv and TheAudioDB are left out of the order.
    assert plan["order"] == {"picture": ["commons"], "background": [], "biography": ["wikipedia"]}
    started = await client.post("/api/libraries/1/artists/look-up", json={})
    assert started.status == 202
    await idle(client)
    band = (await listed(client))[BAND]
    assert band["state"] == "written" and band["detail"]["picture"]["source"] == "Wikimedia Commons"
    assert band["detail"]["name"] == "Band"
    picture = await client.get(f"/api/artists/{band['id']}/picture")
    assert picture.status == 200 and await picture.read() == b"\xff\xd8\xff\xe0 picture"
    assert (await client.get(f"/api/artists/{band['id']}/background")).status == 404
    # Looked up once, it isn't again, but for one nothing was found for.
    again = await client.post("/api/libraries/1/artists/look-up", json={"artists": [BAND]})
    assert again.status == 202  # asked for by name, as Try again does
    await idle(client)
    plan = await (await client.get("/api/libraries/1/artists/plan")).json()
    assert plan["artists"] == 1  # Spread, which nothing was found for


async def test_an_artist_look_up_refused_says_why(client: Client) -> None:
    """Look up on chosen albums whose artists can't be looked up says which condition
    failed, counted (decision 0061): never "the albums may be busy"."""
    # A folder whose album has no MusicBrainz artist, beside one of an artist being written.
    band = (await listed(client))[BAND]
    assert band["folder"] == "Band"
    store = client.app[ARTISTS_KEY].artists
    store.keep(1, BAND, "writing", {"name": "Band"})
    both = await client.post(
        "/api/libraries/1/artists/look-up", json={"folders": ["Band/2001 - One", "Loose/Album"]}
    )
    assert (both.status, (await both.json())["message"]) == (
        409,
        "1 album has no MusicBrainz artist yet: identify it first; "
        "1 artist is being written now: see Jobs.",
    )


async def test_the_order_of_sources_and_the_keys_reach_the_look_up(client: Client) -> None:
    # The library's profile holds the order (decision 0070).
    shown = await (await client.get("/api/sources?profile=1")).json()
    assert [s["id"] for s in shown["order"]["picture"]] == ["fanart", "theaudiodb", "commons"]
    assert shown["order"]["cover"][0] == {"id": "caa", "on": True}
    order = [
        {"id": "theaudiodb", "on": True},
        {"id": "commons", "on": True},
        {"id": "fanart", "on": False},
    ]
    changed = await client.post(
        "/api/sources?profile=1", json={"topic": "picture", "sources": order}
    )
    assert (await answered(changed))["order"]["picture"] == order
    for bad in (
        {"topic": "lyrics", "sources": order},
        {"topic": "picture", "sources": order[:2]},
        {"topic": "picture", "sources": [*order[:2], {"id": "plex", "on": True}]},
        {"topic": "picture", "sources": [*order[:2], {"id": "fanart", "on": "no"}]},
    ):
        assert (await client.post("/api/sources?profile=1", json=bad)).status == 422, bad
    client.app[KEYS_KEY].keys.put("fanart", "FANARTKEY")
    client.app[KEYS_KEY].keys.put("theaudiodb", "ADBKEY")
    plan = await (await client.get("/api/libraries/1/artists/plan")).json()
    # fanart.tv is switched off for pictures; TheAudioDB has its key and comes first.
    assert plan["order"]["picture"] == ["theaudiodb", "commons"]
    assert plan["order"]["background"] == ["fanart", "theaudiodb"]
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    [job] = [j for j in client.app[JOBS_KEY].all() if j["kind"] == "artists"]
    unit, spread = client.app[JOBS_KEY].results(job["id"])
    assert (unit["subject"], unit["result"]["state"]) == (BAND, "written")
    assert (spread["subject"], spread["result"]["state"]) == (SPREAD, "nothing")
    # The keys reached the worker, but not the job's record.
    assert "FANARTKEY" not in str(job["params"]) and "FANARTKEY" not in str(unit["result"])


async def test_found_artists_are_written_never_over_a_file_and_put_back(
    client: Client, tmp_path: Path
) -> None:
    band = tmp_path / "music" / "Band"
    (band / "artist.jpg").write_bytes(b"the user's own")
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    after = (await listed(client))[BAND]
    assert after["state"] == "written"
    assert [f["name"] for f in after["detail"]["written"]] == ["artist.nfo"]
    # No second picture beside the user's: a player might show the one or the other.
    assert after["detail"]["skipped"] == ["folder.jpg", "artist.jpg"]
    assert (band / "artist.jpg").read_bytes() == b"the user's own"
    info = (band / "artist.nfo").read_text()
    assert (
        "<name>Band</name>" in info and f"<musicBrainzArtistID>{BAND}</musicBrainzArtistID>" in info
    )
    assert "<formed>2001</formed>" in info and "made up &amp; &lt;tested&gt;." in info
    assert "Biography: Wikipedia, https://en.wikipedia.org/wiki/Band, CC BY-SA 4.0" in info
    assert "Picture:" not in info
    # Put back: a file changed since is kept.
    (band / "artist.nfo").write_text("edited by the user")
    back = await client.post("/api/libraries/1/artists/put-back", json={})
    assert back.status == 202
    await idle(client)
    assert (band / "artist.nfo").read_text() == "edited by the user"
    assert (band / "artist.jpg").read_bytes() == b"the user's own"
    again = (await listed(client))[BAND]
    # Nothing found waits to be written again (decision 0082): looked up again next time.
    assert again["state"] == "undone" and again["detail"]["changed_since"] == ["artist.nfo"]
    assert again["detail"]["waiting"] == []
    plan = await (await client.get("/api/libraries/1/artists/plan")).json()
    assert plan["artists"] == 2


async def test_an_artist_without_a_folder_is_kept_in_the_curator(client: Client) -> None:
    """Decision 0107: every artist is looked up. One without a folder of its own keeps what
    was found in the curator, says so, and is looked up again once it has one."""
    service = client.app[ARTISTS_KEY]
    hooks = artist_hooks(service)
    assert hooks.record is not None and hooks.then is not None
    job = {"id": 9, "kind": "artists", "params": {"library": 1, "names": {SPREAD: "Spread"}}}
    bio = {"text": "Made up.", "source": "Wikipedia", "page": "", "licence": ""}
    came = hooks.record(job, SPREAD, "done", {"state": "found", "facts": {}, "bio": bio})
    assert came["state"] == "kept" and "without its name" in came["reason"]
    assert hooks.then(job, SPREAD, came) == []
    spread = (await listed(client))[SPREAD]
    assert (spread["state"], spread["detail"]["waiting"]) == ("kept", [])
    library = service.libraries.get(1)
    assert library is not None
    assert SPREAD not in [a["mbid"] for a in service.wanted(library)]
    every = service.listed(library)
    for artist in every:
        artist["folder"] = artist["folder"] or "Spread"
    assert SPREAD in [a["mbid"] for a in wanted_of(every)]


async def test_what_was_found_before_is_written_at_the_next_start(
    client: Client, tmp_path: Path
) -> None:
    """A version before 0107 left artists' finds waiting for a second go-ahead."""
    from gexis_curator.artists import adopt

    service = client.app[ARTISTS_KEY]
    bio = {"text": "Made up.", "source": "Wikipedia", "page": "", "licence": ""}
    service.artists.keep(1, BAND, "found", {"facts": {"name": "Band"}, "bio": bio})
    service.artists.keep(1, SPREAD, "found", {"facts": {}, "bio": bio, "waiting": []})
    adopt(service)
    client.app[SCHEDULER_KEY].poke()
    await idle(client)
    assert "Made up." in (tmp_path / "music" / "Band" / "artist.nfo").read_text()
    states = {k: a["state"] for k, a in (await listed(client)).items()}
    assert states == {BAND: "written", OTHER: None, SPREAD: "kept"}


async def test_a_stop_just_after_writing_leaves_no_file_that_looks_like_the_users(
    client: Client, tmp_path: Path
) -> None:
    """The worker wrote an artist's files and the service stopped before it was told: at the
    next start they are still the curator's, to be put back; the user's own never are."""
    band = tmp_path / "music" / "Band"
    service = client.app[ARTISTS_KEY]
    (band / "folder.jpg").write_bytes(b"the user's own")
    bio = {"text": "Made up.", "source": "Wikipedia", "page": "", "licence": ""}
    service.artists.keep(1, BAND, "writing", {"facts": {"name": "Band"}, "bio": bio})
    number = service.artists.all(1)[BAND]["id"]
    hooks = file_hooks(service)
    assert hooks.prepare is not None and hooks.record is not None
    job: dict[str, Any] = {
        "id": 9,
        "library": "1:artists",
        "kind": "artist-files",
        "params": {"library": 1, "action": "write", "topics": ["bio"]},
    }
    params = {**job["params"], **hooks.prepare(job, str(number))}
    artist_files(str(number), params, None)  # type: ignore[arg-type]
    assert (band / "artist.nfo").is_file()
    # Not told. The artist is looked up again at the next start, and what was found written.
    look_up = artist_hooks(service)
    assert look_up.record is not None
    ask = {**job, "kind": "artists", "params": {"library": 1}}
    found = {"state": "found", "facts": {"name": "Band"}, "bio": bio}
    assert look_up.record(ask, BAND, "done", found)["state"] == "found"
    params = {**job["params"], **hooks.prepare(job, str(number))}
    done = artist_files(str(number), params, None)  # type: ignore[arg-type]
    hooks.record(job, str(number), "done", done)
    assert [w["name"] for w in done["written"]] == ["artist.nfo"]
    detail = service.artists.all(1)[BAND]["detail"]
    assert "meant" not in detail and detail["written_in"] == "Band"
    await client.post("/api/libraries/1/artists/put-back", json={})
    await idle(client)
    assert not (band / "artist.nfo").exists()
    assert (band / "folder.jpg").read_bytes() == b"the user's own"


def drawn(shade: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (600, 600), (shade, 20, 90)).save(out, "JPEG")
    return out.getvalue()


async def uploaded(client: Client, mbid: str, data: bytes, more: str = "") -> dict[str, Any]:
    sent = await client.post(
        f"/api/libraries/1/artists/art/upload?mbid={mbid}&topic=picture{more}",
        data=data,
        headers={"Content-Type": "image/jpeg"},
    )
    assert sent.status == 202
    await idle(client)
    return dict(await sent.json())


async def test_a_look_up_leaves_what_an_artist_has(client: Client, tmp_path: Path) -> None:
    """A picture chosen by hand for an artist without a folder of its own, then Artist pictures
    for one of its albums; and a look-up that fails."""
    service = client.app[ARTISTS_KEY]
    await uploaded(client, SPREAD, drawn(10))
    chosen = service.artists.all(1)[SPREAD]["detail"]["picture"]
    [folder, *_] = (await listed(client))[SPREAD]["albums"]
    # Its sources have nothing for it.
    await client.post("/api/libraries/1/artists/look-up", json={"folders": [folder]})
    await idle(client)
    spread = service.artists.all(1)[SPREAD]
    assert (spread["state"], spread["detail"]["picture"]) == ("kept", chosen)
    assert spread["detail"]["facts"] == {"name": "Other"}

    hooks = artist_hooks(service)
    assert hooks.record is not None
    job = {"id": 9, "kind": "artists", "params": {"library": 1, "names": {SPREAD: "Spread"}}}
    bio = {"text": "Made up.", "source": "Wikipedia", "page": "", "licence": ""}
    theirs = {"staged": "b" * 64 + ".jpg", "source": "fanart.tv"}
    answer = {"state": "found", "facts": {}, "picture": theirs, "bio": bio, "bios": [bio]}
    hooks.record(job, SPREAD, "done", answer)
    spread = service.artists.all(1)[SPREAD]
    assert (spread["detail"]["picture"], spread["detail"]["bio"]) == (chosen, bio)

    # Another biography chosen stays too, and is still among those to choose from.
    other = {**bio, "text": "Another life.", "source": "TheAudioDB"}
    service.artists.set(spread["id"], "kept", {**spread["detail"], "bio": other})
    hooks.record(job, SPREAD, "done", answer)
    before = service.artists.all(1)[SPREAD]
    assert before["detail"]["bio"] == other and before["detail"]["bios"] == [bio, other]
    hooks.record(job, SPREAD, "failed", "musicbrainz.org couldn't be reached")
    after = service.artists.all(1)[SPREAD]
    assert after["detail"].pop("error") and after["state"] == before["state"]
    assert after["detail"] == before["detail"]


async def test_a_picture_kept_is_written_once_the_artist_has_a_folder(
    client: Client, tmp_path: Path
) -> None:
    await uploaded(client, SPREAD, drawn(10))
    where = tmp_path / "music" / "Spread"
    album: dict[str, Any] = {"title": "t", "album": "New", "albumartist": "Spread"}
    make(where / "New" / "01.mp3", **album, mb_albumartistid=SPREAD)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert not (where / "folder.jpg").exists()
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    assert (where / "folder.jpg").read_bytes() == drawn(10)
    detail = client.app[ARTISTS_KEY].artists.all(1)[SPREAD]["detail"]
    assert detail["picture"]["source"] == "Uploaded" and detail["waiting"] == []


def files_in(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.iterdir() if p.is_file()}


async def own_there(client: Client) -> list[str]:
    where = {"mbid": BAND, "topic": "picture"}
    found = await client.get("/api/libraries/1/artists/art/sources", params=where)
    return list((await found.json())["own"])


@pytest.mark.parametrize("names", [("Folder.jpg",), ("folder.png", "artist.JPEG"), ("folder.jpg",)])
async def test_the_users_own_pictures_stay_unless_said_otherwise(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, names: tuple[str, ...]
) -> None:
    band = tmp_path / "music" / "Band"
    for n, name in enumerate(names):
        (band / name).write_bytes(b"the user's own " + bytes([n]))
        os.utime(band / name, ns=(10**18 + n, 10**18 + n))
    before = files_in(band)
    # A look-up writes no second picture beside them, whatever their capitals or format.
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    assert set(files_in(band)) == {*names, "artist.nfo"}
    has = (await listed(client))[BAND]["has"]
    assert "folder.jpg" in has or "artist.jpg" in has
    assert await own_there(client) == list(names)

    # One chosen by hand is kept in the curator, and said not to be written.
    said = await uploaded(client, BAND, drawn(10))
    assert (said["job"], said["own"]) == (None, list(names))
    after = client.app[ARTISTS_KEY].artists.all(1)[BAND]
    assert after["state"] == "written" and after["detail"]["picture"]["source"] == "Uploaded"
    assert {k: v for k, v in files_in(band).items() if k != "artist.nfo"} == before

    # In their place, as the user says; and another one after it.
    said = await uploaded(client, BAND, drawn(20), "&replace=1")
    assert said["job"] is not None and said["own"] == []
    assert set(files_in(band)) == {"folder.jpg", "artist.jpg", "artist.nfo"}
    assert files_in(band)["folder.jpg"][0] == files_in(band)["artist.jpg"][0] == drawn(20)
    assert await own_there(client) == []
    await uploaded(client, BAND, drawn(30))
    assert files_in(band)["folder.jpg"][0] == drawn(30)
    # What was given away for it isn't what no one has any more.
    monkeypatch.setattr(tidying, "YOUNG", -60.0)
    await tidying.once(client.app)
    assert len(list(client.app[ARTISTS_KEY].staging.glob("*.own"))) == len(names)

    # Put back brings each back as it was, to the byte, its time too.
    number = client.app[ARTISTS_KEY].artists.all(1)[BAND]["id"]
    await client.post("/api/libraries/1/artists/put-back", json={"artists": [number]})
    await idle(client)
    assert files_in(band) == before
    assert client.app[ARTISTS_KEY].artists.all(1)[BAND]["detail"]["replaced"] == []
    assert not list(client.app[ARTISTS_KEY].staging.glob("*.own"))


async def test_the_users_own_picture_is_never_lost_where_writing_fails(
    client: Client, tmp_path: Path
) -> None:
    band, service = tmp_path / "music" / "Band", client.app[ARTISTS_KEY]
    (band / "folder.jpg").write_bytes(b"the user's own")
    staging = service.staging
    given = keep_own(tmp_path / "music", "Band", ["folder.jpg"], staging)
    chosen = keep_picture(staging, drawn(10))
    params: dict[str, Any] = {
        "root": str(tmp_path / "music"),
        "folder": "Band",
        "action": "write",
        "staging": str(staging),
        "picture": chosen,
        "replaced": given,
    }
    with pytest.MonkeyPatch.context() as patched:

        def full(*_: Any) -> None:
            raise OSError(28, "No space left on device")

        patched.setattr("gexis_curator.artists._new_file", full)
        with pytest.raises(OSError, match="No space"):
            artist_files("1", params, None)  # type: ignore[arg-type]
    assert files_in(band)["folder.jpg"][0] == b"the user's own" and len(files_in(band)) == 1
    # Changed since it was kept, it is the user's anew, and stays.
    (band / "folder.jpg").write_bytes(b"another of the user's")
    done = artist_files("1", params, None)  # type: ignore[arg-type]
    assert (done["state"], done["written"]) == ("kept", [])
    assert files_in(band)["folder.jpg"][0] == b"another of the user's"
    # Put back never over a file that has the name by now; the one kept stays kept.
    back = {**params, "action": "remove", "folders": ["Band"], "written": []}
    done = artist_files("1", back, None)  # type: ignore[arg-type]
    assert done["replaced"] == given
    assert files_in(band)["folder.jpg"][0] == b"another of the user's"


async def test_picture_and_biography_are_saved_in_one_go(client: Client, tmp_path: Path) -> None:
    band = tmp_path / "music" / "Band"
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    assert "Picture: A, CC0" in (band / "artist.nfo").read_text()
    said = await uploaded(client, BAND, drawn(10), "&bio=TheAudioDB")
    assert said["job"]["params"]["topics"] == ["picture", "bio"]
    text = (band / "artist.nfo").read_text()
    assert (band / "artist.jpg").read_bytes() == drawn(10) and "Another made-up life." in text
    # The file credits the picture that is there now, whichever was changed.
    assert "Picture: Uploaded" in text
    # The same for one of those found, as the sheet's Save sends it.
    client.app[ART_KEY].keep("c" * 32, drawn(20))
    both = {"mbid": BAND, "topic": "picture", "id": "c" * 32, "bio": "Wikipedia"}
    saved = await client.post("/api/libraries/1/artists/art/choose", json=both)
    assert (await saved.json())["job"]["params"]["topics"] == ["picture", "bio"]
    await idle(client)
    assert (band / "artist.jpg").read_bytes() == drawn(20)
    text = (band / "artist.nfo").read_text()
    assert "CC0" not in text and "made up &amp;" in text
    # Not one the user changed.
    (band / "artist.nfo").write_text("the user's by now")
    await uploaded(client, BAND, drawn(30))
    assert (band / "artist.nfo").read_text() == "the user's by now"
    assert (band / "artist.jpg").read_bytes() == drawn(30)
    missing = await client.post(
        f"/api/libraries/1/artists/art/upload?mbid={BAND}&topic=picture&bio=Nowhere",
        data=drawn(40),
        headers={"Content-Type": "image/jpeg"},
    )
    assert missing.status == 404


async def test_beside_loose_tracks_only_artist_jpg_is_written(
    client: Client, tmp_path: Path
) -> None:
    """Loose tracks in the artist's folder: a folder.jpg would be their album's cover."""
    band = tmp_path / "music" / "Band"
    service = client.app[ARTISTS_KEY]
    # A version before this one wrote it there.
    make(band / "loose.mp3", title="loose")
    (band / "folder.jpg").write_bytes(b"written before")
    before = {"name": "folder.jpg", "sha256": hashlib.sha256(b"written before").hexdigest()}
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    row = (await listed(client))[BAND]
    assert row["folder"] == "Band" and row["tracks"]
    detail = {"facts": {}, "written": [before], "written_in": "Band"}
    service.artists.keep(1, BAND, "written", detail)
    await uploaded(client, BAND, drawn(10))
    assert set(files_in(band)) == {"loose.mp3", "artist.jpg"}
    assert [w["name"] for w in service.artists.all(1)[BAND]["detail"]["written"]] == ["artist.jpg"]
    await client.post("/api/libraries/1/artists/put-back", json={})
    await idle(client)
    assert set(files_in(band)) == {"loose.mp3"}


async def test_files_left_in_a_former_folder_are_put_back_too(
    client: Client, tmp_path: Path
) -> None:
    music = tmp_path / "music"
    await uploaded(client, BAND, drawn(10))
    for name in ("2001 - One", "2003 - Two"):
        (music / "The Band").mkdir(exist_ok=True)
        (music / "Band" / name).rename(music / "The Band" / name)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert (await listed(client))[BAND]["folder"] == "The Band"
    await uploaded(client, BAND, drawn(20))
    assert (music / "Band" / "folder.jpg").read_bytes() == drawn(10)
    assert (music / "The Band" / "folder.jpg").read_bytes() == drawn(20)
    await client.post("/api/libraries/1/artists/put-back", json={})
    await idle(client)
    assert not (music / "Band").exists() and files_in(music / "The Band") == {}


async def one(client: Client, mbid: str) -> dict[str, Any]:
    found = await client.get("/api/libraries/1/artists/one", params={"mbid": mbid})
    assert found.status == 200
    return dict((await found.json())["artist"])


async def test_the_list_leaves_the_biographies_to_the_artists_own_page(client: Client) -> None:
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    row = (await listed(client))[BAND]
    assert "bios" not in row["detail"] and "text" not in row["detail"]["bio"]
    assert row["detail"]["bio"]["source"] == "Wikipedia" and row["detail"]["picture"]["staged"]
    whole = await one(client, BAND)
    assert [b["text"] for b in whole["detail"]["bios"]] == [
        "Band are made up & <tested>.",
        "Another made-up life.",
    ]
    assert whole["detail"]["bio"]["text"] and whole["own"] == []
    assert whole.pop("first") == {"name": "folder.jpg", "own": False}
    del whole["own"], whole["detail"]["bios"], whole["detail"]["bio"]["text"]
    assert whole == row
    missing = await client.get("/api/libraries/1/artists/one", params={"mbid": "a" + SPREAD[1:]})
    assert missing.status == 404


async def test_the_artists_view_gets_small_pictures(client: Client, tmp_path: Path) -> None:
    band, large = tmp_path / "music" / "Band", io.BytesIO()
    Image.new("RGB", (1600, 1200), (200, 20, 90)).save(large, "PNG")
    where = "/api/libraries/1/artists/folder-picture?folder=Band"
    assert (await client.get(where)).status == 404
    (band / "artist.jpg").write_bytes(drawn(60))
    (band / "Folder.PNG").write_bytes(large.getvalue())
    got = await client.get(where)
    assert got.headers["Content-Type"] == "image/png" and await got.read() == large.getvalue()

    async def small(url: str) -> tuple[tuple[int, int], int]:
        answer = await client.get(url + "&size=small")
        assert answer.status == 200
        with Image.open(io.BytesIO(await answer.read())) as image:
            pixel = image.convert("RGB").getpixel((5, 5))
            assert isinstance(pixel, tuple)
            return image.size, round(pixel[0] / 10) * 10

    assert await small(where) == ((360, 360), 200)
    # Shown before, it needs no disk.
    (band / "Folder.PNG").rename(tmp_path / "away.png")
    assert await small(where) == ((360, 360), 200)
    await uploaded(client, SPREAD, drawn(40))
    spread = (await listed(client))[SPREAD]
    url = f"/api/artists/{spread['id']}/picture?v=1"
    assert await small(url) == ((360, 360), 40)
    # Another picture chosen: another small one, in place of the former.
    await uploaded(client, SPREAD, drawn(80))
    assert await small(url) == ((360, 360), 80)
    assert await (await client.get(url)).read() == drawn(80)
    kept = client.app[COVERS_KEY].folder
    assert len(list(kept.iterdir())) == 2
    await tidying.once(client.app)
    assert await small(url) == ((360, 360), 80)


async def test_a_stop_half_way_through_replacing_loses_neither_picture(
    client: Client, tmp_path: Path
) -> None:
    """The user's own was out of the way and the new one written as the service stopped: done
    once more, the new one is the curator's, and Put back brings the user's own."""
    band, service = tmp_path / "music" / "Band", client.app[ARTISTS_KEY]
    (band / "folder.jpg").write_bytes(b"the user's own")
    given = keep_own(tmp_path / "music", "Band", ["folder.jpg"], service.staging)
    picture = {"staged": keep_picture(service.staging, drawn(10)), "source": "Uploaded"}
    detail = {"name": "Band", "picture": picture, "by_hand": ["picture"], "replaced": given}
    service.artists.keep(1, BAND, "writing", detail)
    number = service.artists.all(1)[BAND]["id"]
    hooks = file_hooks(service)
    assert hooks.prepare is not None and hooks.record is not None
    job: dict[str, Any] = {
        "id": 9,
        "library": "1:you",
        "kind": "artist-files",
        "params": {"library": 1, "action": "write", "topics": ["picture"], "replace": True},
    }
    params = {**job["params"], **hooks.prepare(job, str(number))}
    (band / "folder.jpg").rename(band / ".own-folder.jpg.curator-new")
    (band / "folder.jpg").write_bytes(drawn(10))
    # Not told: at the next start the unit is done once more.
    params = {**job["params"], **hooks.prepare(job, str(number))}
    done = artist_files(str(number), params, None)  # type: ignore[arg-type]
    assert [w["name"] for w in done["written"]] == ["folder.jpg", "artist.jpg"]
    assert set(files_in(band)) == {"folder.jpg", "artist.jpg"}
    hooks.record(job, str(number), "done", done)
    assert service.artists.all(1)[BAND]["detail"]["replaced"] == given
    await client.post("/api/libraries/1/artists/put-back", json={})
    await idle(client)
    assert {k: v[0] for k, v in files_in(band).items()} == {"folder.jpg": b"the user's own"}


@pytest.mark.parametrize(
    ("theirs", "first", "whose"),
    [("artist.jpg", "folder.jpg", False), ("folder.jpg", "folder.jpg", True)],
)
async def test_the_curators_picture_beside_the_users_own(
    client: Client, tmp_path: Path, theirs: str, first: str, whose: bool
) -> None:
    """As a version before left it for whoever had one of the two: which one players look for
    first, and whose it is; and nothing there is written unless the user says so."""
    band, service = tmp_path / "music" / "Band", client.app[ARTISTS_KEY]
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    (band / theirs).write_bytes(b"the user's own")
    row = service.artists.all(1)[BAND]
    written = [w for w in row["detail"]["written"] if w["name"] != theirs]
    service.artists.set(row["id"], "written", {**row["detail"], "written": written})
    said = {"name": first, "own": whose}
    page = await one(client, BAND)
    assert (page["own"], page["first"]) == ([theirs], said)
    where = {"mbid": BAND, "topic": "picture"}
    sheet = await (await client.get("/api/libraries/1/artists/art/sources", params=where)).json()
    assert (sheet["own"], sheet["first"]) == ([theirs], said)
    before = files_in(band)
    kept = await uploaded(client, BAND, drawn(10))
    assert (kept["job"], kept["own"]) == (None, [theirs])
    assert files_in(band) == before
    assert service.artists.all(1)[BAND]["state"] == "written"
    await uploaded(client, BAND, drawn(20), "&replace=1")
    assert files_in(band)["folder.jpg"][0] == files_in(band)["artist.jpg"][0] == drawn(20)
    assert "Picture: Uploaded" in (band / "artist.nfo").read_text()
    page = await one(client, BAND)
    assert (page["own"], page["first"]) == ([], {"name": "folder.jpg", "own": False})
    await client.post("/api/libraries/1/artists/put-back", json={"artists": [row["id"]]})
    await idle(client)
    assert {k: v[0] for k, v in files_in(band).items()} == {theirs: b"the user's own"}


async def test_the_users_own_is_kept_until_put_back(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """However old it is, and though no record names it, as after the library was removed or
    an older database put back: it is the only one there is."""
    band, service = tmp_path / "music" / "Band", client.app[ARTISTS_KEY]
    monkeypatch.setattr(tidying, "YOUNG", -60.0)
    (band / "folder.jpg").write_bytes(b"the user's own")
    going = await (await client.get("/api/libraries/1/removal")).json()
    assert going["replaced"] == []
    await uploaded(client, BAND, drawn(10), "&replace=1")
    [own] = service.staging.glob("*.own")
    going = await (await client.get("/api/libraries/1/removal")).json()
    assert going["replaced"] == ["Band"]
    # A record of before it was replaced.
    row = service.artists.all(1)[BAND]
    service.artists.set(row["id"], "written", {"name": "Band"})
    await tidying.once(client.app)
    assert own.read_bytes() == b"the user's own"
    service.artists.set(row["id"], "written", row["detail"])
    # Another artist's, whose own was the same picture.
    entry = {**row["detail"]["replaced"][0], "folder": "Other"}
    service.artists.keep(1, OTHER, "written", {"name": "Other", "replaced": [entry]})
    await client.post("/api/libraries/1/artists/put-back", json={"artists": [row["id"]]})
    await idle(client)
    assert (band / "folder.jpg").read_bytes() == own.read_bytes() == b"the user's own"
    service.artists.forget(service.artists.all(1)[OTHER]["id"])
    # The library removed: it stays.
    await uploaded(client, BAND, drawn(10), "&replace=1")
    assert (await client.post("/api/libraries/1/remove", json={})).status == 200
    for _ in range(200):
        if not client.app[LIBRARY_KEY].libraries.leaving:
            break
        await asyncio.sleep(0.05)
    await tidying.once(client.app)
    assert [p.read_bytes() for p in service.staging.iterdir()] == [b"the user's own"]


async def test_own_pictures_replaced_in_two_folders_both_come_back(
    client: Client, tmp_path: Path
) -> None:
    """The artist's folder is another one by the time a second picture is chosen; and one that
    couldn't come back is still to be put back."""
    music, service = tmp_path / "music", client.app[ARTISTS_KEY]
    band, other = music / "Band", music / "The Band"
    (band / "folder.jpg").write_bytes(b"the first of the user's")
    await uploaded(client, BAND, drawn(10), "&replace=1")
    for n in range(3):
        album: dict[str, Any] = {"title": "t", "album": f"More {n}", "albumartist": "The Band"}
        make(other / f"More {n}" / "01.mp3", **album, mb_albumartistid=BAND)
    (other / "folder.jpg").write_bytes(b"the second of the user's")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert (await listed(client))[BAND]["folder"] == "The Band"
    # Not said for this one: it stays, though the other gave way.
    said = await uploaded(client, BAND, drawn(20))
    assert said["own"] == ["folder.jpg"]
    await uploaded(client, BAND, drawn(20), "&replace=1")
    replaced = service.artists.all(1)[BAND]["detail"]["replaced"]
    assert [(f["folder"], f["name"]) for f in replaced] == [
        ("Band", "folder.jpg"),
        ("The Band", "folder.jpg"),
    ]
    (band / "folder.jpg").write_bytes(b"something else by now")
    number = service.artists.all(1)[BAND]["id"]
    await client.post("/api/libraries/1/artists/put-back", json={"artists": [number]})
    await idle(client)
    assert files_in(other)["folder.jpg"][0] == b"the second of the user's"
    assert files_in(band)["folder.jpg"][0] == b"something else by now"
    left = service.artists.all(1)[BAND]["detail"]["replaced"]
    assert [f["folder"] for f in left] == ["Band"] and len(list(service.staging.glob("*.own"))) == 1
    (band / "folder.jpg").unlink()
    again = await client.post("/api/libraries/1/artists/put-back", json={"artists": [number]})
    assert again.status == 202
    await idle(client)
    assert files_in(band)["folder.jpg"][0] == b"the first of the user's"
    assert not list(service.staging.glob("*.own"))


async def test_put_back_of_a_run_takes_back_only_what_that_run_wrote(
    client: Client, tmp_path: Path
) -> None:
    """A picture chosen by hand stays when the sheet of a later Artist pictures run puts its
    files back; so do files of another run."""
    band = tmp_path / "music" / "Band"
    await uploaded(client, BAND, drawn(10))
    mine = (band / "artist.jpg").read_bytes()
    assert mine == drawn(10)
    started = await client.post("/api/libraries/1/artists/look-up", json={})
    run = (await started.json())["job"]["id"]
    await idle(client)
    assert (band / "artist.nfo").is_file()
    number = (await listed(client))[BAND]["id"]
    back = await client.post(
        "/api/libraries/1/artists/put-back", json={"artists": [number], "run": run}
    )
    assert back.status == 202
    await idle(client)
    assert not (band / "artist.nfo").exists()
    assert (band / "artist.jpg").read_bytes() == mine
    # Nothing is left of that run to put back: another press says so, and the picture stays.
    again = await client.post(
        "/api/libraries/1/artists/put-back", json={"artists": [number], "run": run}
    )
    assert again.status == 409
    assert (band / "artist.jpg").read_bytes() == mine


async def test_put_back_of_a_run_brings_back_what_it_replaced(
    client: Client, tmp_path: Path
) -> None:
    """A later choice replaced the curator's own picture and biography file: putting that run
    back gives them back as they were, not nothing."""
    band = tmp_path / "music" / "Band"
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    picture, text = (band / "artist.jpg").read_bytes(), (band / "artist.nfo").read_text()
    said = await uploaded(client, BAND, drawn(10), "&bio=TheAudioDB")
    assert (band / "artist.jpg").read_bytes() == drawn(10)
    number = (await listed(client))[BAND]["id"]
    back = await client.post(
        "/api/libraries/1/artists/put-back",
        json={"artists": [number], "run": said["job"]["id"]},
    )
    assert back.status == 202
    await idle(client)
    assert (band / "artist.jpg").read_bytes() == picture
    assert (band / "artist.nfo").read_text() == text


async def test_put_back_of_a_run_of_an_earlier_version_leaves_what_was_chosen(
    client: Client, tmp_path: Path
) -> None:
    """A run that kept no record of its own (an earlier version): only files written within
    its time, and never one chosen by hand."""
    band = tmp_path / "music" / "Band"
    await uploaded(client, BAND, drawn(10))
    await asyncio.sleep(2.2)
    started = await client.post("/api/libraries/1/artists/look-up", json={})
    run = (await started.json())["job"]["id"]
    await idle(client)
    service = client.app[ARTISTS_KEY]
    found = service.artists.all(1)[BAND]
    service.artists.set(
        found["id"], found["state"], {k: v for k, v in found["detail"].items() if k != "runs"}
    )
    back = await client.post(
        "/api/libraries/1/artists/put-back", json={"artists": [found["id"]], "run": run}
    )
    assert back.status == 202
    await idle(client)
    assert not (band / "artist.nfo").exists()
    assert (band / "artist.jpg").read_bytes() == drawn(10)
