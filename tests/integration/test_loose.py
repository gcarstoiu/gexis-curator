# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder of single tracks from many albums (decision 0097)."""

import asyncio
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"
SUMMARY = {"albums": 3, "known": 5, "files": 6, "whole": 1}
PASSWORD = "a fairly long test passphrase"


async def started(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str = "inplace", at: str = "music"
) -> Client:
    """The folder in a library cleaned where it is, or in one that goes into tmp_path/new."""
    folder = tmp_path / at / "Many"
    folder.mkdir(parents=True)
    for n in range(6):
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
    body = {"folder": str(tmp_path / at), "mode": mode, "players": ["lyrion"]}
    if mode != "inplace":
        (tmp_path / "music" / "new").mkdir()
        body.update(folder=str(tmp_path / "music" / "old"), copy_to=str(tmp_path / "music" / "new"))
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
        SUMMARY,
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


def held(folder: Path) -> dict[str, tuple[Any, ...]]:
    """Every audio file under a folder: its title, album, album artist, number and whether it
    is a collection's."""
    out = {}
    for path in sorted(folder.rglob("*.mp3")):
        m = MediaFile(str(path))
        out[path.relative_to(folder).as_posix()] = (
            m.title,
            m.album,
            m.albumartist,
            m.track,
            bool(m.comp),
            m.mb_albumid,
        )
    return out


WHOLE = {
    f"Duo/2001 - Whole/{n + 1:02d} Track {n}.mp3": (
        f"Track {n}",
        "Whole",
        "Duo",
        n + 1,
        False,
        "release-Whole",
    )
    for n in range(3)
}
UNKNOWN = {"Many/5.mp3": ("Song 5", "Album 5", None, None, False, None)}


async def sort_out(client: Client, **body: Any) -> tuple[int, dict[str, Any]]:
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    found = await row(client)
    answer = await client.post(f"/api/proposals/{found['proposal']}/sort", json=body)
    out = (answer.status, dict(await answer.json()))
    await idle(client)
    return out


async def matched_again(client: Client) -> int:
    """How many folders the next match takes."""
    answer = await (await client.post("/api/libraries/1/match", json={})).json()
    await idle(client)
    return int(answer["job"]["units"]["total"])


async def changes(client: Client, folder: str) -> list[dict[str, Any]]:
    answer = await client.get("/api/libraries/1/album/changes", params={"folder": folder})
    return list((await answer.json())["changes"])


async def albums(client: Client) -> dict[str, dict[str, Any]]:
    listed = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    return {a["folder"]: a for a in listed if a["place"] == "library"}


async def undone(client: Client, tmp_path: Path, before: dict[str, bytes], job: int) -> None:
    """Undo puts every file back as it was, and the folder waits in Identify again."""
    answer = await client.post(f"/api/jobs/{job}/undo", json={})
    assert answer.status == 202, await answer.text()
    await idle(client)
    music = tmp_path / "music"
    now = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    assert now == before
    assert [p.name for p in music.iterdir()] == ["Many"]
    found = await row(client)
    assert (found["state"], found["place"], found["loose"]) == ("review", "identify", SUMMARY)
    assert await albums(client) == {}


async def test_loose_tracks_kept_together_are_one_collection(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    music = tmp_path / "music"
    before = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    status, answer = await sort_out(client)
    assert status == 202, answer
    assert answer["job"]["name"] == {"act": "Sort out the loose tracks of", "what": "1 folder"}
    # The album nearly whole is one of its own; the others stay where they are, one album.
    assert held(music) == {
        **WHOLE,
        "Many/3.mp3": ("Track 3", "Many", "Various Artists", 1, True, None),
        "Many/4.mp3": ("Track 4", "Many", "Various Artists", 2, True, None),
        **UNKNOWN,
    }
    shown = await albums(client)
    assert {f: a["loose"] for f, a in shown.items()} == {"Duo/2001 - Whole": False, "Many": True}
    one = await (await client.get("/api/libraries/1/album?folder=Many")).json()
    assert {f["name"]: f.get("of") for f in one["files"]} == {
        "3.mp3": ["Album 3", 2003],
        "4.mp3": ["Album 4", 2004],
        "5.mp3": None,
    }
    # It keeps its folder and names, and isn't taken for something to identify again.
    renamed = await client.post(
        "/api/libraries/1/edit", json={"folders": ["Many"], "album": {}, "rename": True}
    )
    assert (renamed.status, (await renamed.json())["error"]) == (409, "loose")
    assert await matched_again(client) == 0
    # Identified again with nothing new in it, it stays in Library as it is.
    known = {p.name: p.stat().st_mtime_ns for p in (music / "Many").iterdir()}
    await client.post("/api/libraries/1/match", json={"folders": ["Many"]})
    await idle(client)
    assert (await albums(client))["Many"]["state"] == "applied"
    assert {p.name: p.stat().st_mtime_ns for p in (music / "Many").iterdir()} == known
    await undone(client, tmp_path, before, answer["job"]["id"])


async def test_a_collection_says_that_a_look_up_failed_until_one_goes_well(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)

    async def again() -> None:
        await client.post("/api/libraries/1/match", json={"folders": ["Many"]})
        await idle(client)

    async def said() -> tuple[Any, Any, int]:
        """What Library says of it, what Identify does, and how many it would take again."""
        plan = await (await client.get("/api/libraries/1/match/plan")).json()
        state = (await albums(client)).get("Many", {}).get("state")
        return state, (await row(client))["look_failed"], plan["albums"]

    await again()
    # Failed before it is sorted out: that settles it.
    (tmp_path / "busy").touch()
    await again()
    assert (await row(client))["look_failed"] == "MusicBrainz is busy"
    status, answer = await sort_out(client)
    assert status == 202, answer
    assert await said() == ("applied", None, 0)
    await again()
    assert await said() == ("failed", "MusicBrainz is busy", 1)
    (tmp_path / "busy").unlink()
    await again()
    assert await said() == ("applied", None, 0)


async def test_each_loose_track_goes_to_its_own_album(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    music = tmp_path / "music"
    before = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    status, answer = await sort_out(client, way="albums")
    assert status == 202, answer
    third = ("Track 3", "Album 3", "Artist 3", 7, False, "release-Album 3")
    fourth = ("Track 4", "Album 4", "Artist 4", 7, False, "release-Album 4")
    assert held(music) == {
        **WHOLE,
        "Artist 3/2003 - Album 3/07 Track 3.mp3": third,
        "Artist 4/2004 - Album 4/07 Track 4.mp3": fourth,
        **UNKNOWN,
    }
    assert set(await albums(client)) == {
        "Artist 3/2003 - Album 3",
        "Artist 4/2004 - Album 4",
        "Duo/2001 - Whole",
    }
    # Each album it made names it among its changes, and can undo all of it; once something was
    # written to one of them since, that comes first.
    for folder in ("Artist 3/2003 - Album 3", "Duo/2001 - Whole", "Many"):
        listed = await changes(client, folder)
        assert [(c["job"], c["folder"], c["what"], c["files"]) for c in listed] == [
            (answer["job"]["id"], "Many", "sort", 5)
        ]
    body = {"folders": ["Artist 3/2003 - Album 3"], "album": {"genre": "Folk"}, "write": True}
    assert (await client.post("/api/libraries/1/edit", json=body)).status == 202
    await idle(client)
    refused = await client.post(f"/api/jobs/{answer['job']['id']}/undo", json={})
    assert (refused.status, (await refused.json())["error"]) == (409, "later")
    [later, _] = await changes(client, "Artist 3/2003 - Album 3")
    undo = {"folder": later["folder"]}
    assert (await client.post(f"/api/jobs/{later['job']}/undo", json=undo)).status == 202
    await idle(client)
    # What no one knew stays in Identify, and says so.
    found = await row(client)
    assert (found["place"], found["loose"]) == (
        "identify",
        {"albums": None, "left": 1, "stayed": 0},
    )
    refused = await client.post(f"/api/proposals/{found['proposal']}/sort", json={})
    assert refused.status == 409
    # An album of one track isn't taken for one not identified yet.
    assert await matched_again(client) == 0
    await undone(client, tmp_path, before, answer["job"]["id"])


async def test_loose_tracks_by_artist_with_the_library_deciding(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    music = tmp_path / "music"
    before = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    library = (await (await client.get("/api/libraries")).json())["libraries"][0]
    assert (library["loose"], library["loose_ask"]) == ("together", True)
    body = {"way": "artist", "ask": False}
    kept = await (await client.post("/api/libraries/1/loose", json=body)).json()
    assert (kept["library"]["loose"], kept["library"]["loose_ask"]) == ("artist", False)
    assert (await client.post("/api/libraries/1/loose", json={"way": "x"})).status == 422
    # The library decides: another way isn't taken, and none needs to be named.
    status, answer = await sort_out(client, way="together")
    assert (status, answer["error"]) == (409, "way")
    # The nearly whole album is left among the single tracks.
    status, answer = await sort_out(client, whole=[])
    assert status == 202, answer
    duo = {
        f"Duo/Loose tracks/Track {n}.mp3": (f"Track {n}", "Loose tracks", "Duo", None, False, None)
        for n in range(3)
    }
    assert held(music) == {
        "Artist 3/Loose tracks/Track 3.mp3": (
            "Track 3",
            "Loose tracks",
            "Artist 3",
            None,
            False,
            None,
        ),
        "Artist 4/Loose tracks/Track 4.mp3": (
            "Track 4",
            "Loose tracks",
            "Artist 4",
            None,
            False,
            None,
        ),
        **duo,
        **UNKNOWN,
    }
    shown = await albums(client)
    assert {f: a["loose"] for f, a in shown.items()} == {
        "Artist 3/Loose tracks": True,
        "Artist 4/Loose tracks": True,
        "Duo/Loose tracks": True,
    }
    await undone(client, tmp_path, before, answer["job"]["id"])


async def test_the_sheet_says_where_each_track_goes(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    taken = tmp_path / "music" / "Artist 3" / "Loose tracks" / "Track 3.mp3"
    taken.parent.mkdir(parents=True)
    shutil.copyfile(SILENCE, taken)
    await client.post("/api/libraries/1/match", json={"folders": ["Many"]})
    await idle(client)
    found = await row(client)
    said = await (await client.get(f"/api/proposals/{found['proposal']}/sort")).json()
    assert (said["name"], said["way"], said["ask"], said["unknown"]) == (
        "Many",
        "together",
        True,
        ["5.mp3"],
    )
    to = {w: {m["file"]: m["to"] for m in v["moves"]} for w, v in said["ways"].items()}
    assert to["together"]["3.mp3"] is None
    assert to["albums"]["3.mp3"] == "Artist 3/2003 - Album 3/07 Track 3.mp3"
    assert to["artist"]["3.mp3"] == "Artist 3/Loose tracks/Track 3.mp3"
    # A name taken where a track would go: that one stays as it is, and the rest are written.
    body = {"way": "artist"}
    answer = await client.post(f"/api/proposals/{found['proposal']}/sort", json=body)
    assert answer.status == 202
    await idle(client)
    music = held(tmp_path / "music")
    assert music["Many/3.mp3"][:2] == ("Song 3", "Album 3")
    assert music["Artist 4/Loose tracks/Track 4.mp3"][:2] == ("Track 4", "Loose tracks")
    # The row says which stayed for its name, and which no one knew.
    assert (await row(client))["loose"] == {"albums": None, "left": 2, "stayed": 1}


@pytest.mark.parametrize("mode", ["move", "copy"])
@pytest.mark.parametrize("way", ["together", "albums", "artist"])
async def test_loose_tracks_go_into_the_library_their_folder_is_kept_for(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str, way: str
) -> None:
    client = await started(aiohttp_client, tmp_path, mode, "music/old")
    old, new = tmp_path / "music" / "old", tmp_path / "music" / "new"
    (old / "Many" / "notes.txt").write_text("mine")
    libraries = (await (await client.get("/api/libraries")).json())["libraries"]
    home = next(lib for lib in libraries if not lib["source_for"])["id"]
    source = next(lib for lib in libraries if lib["source_for"])["id"]
    before = {p.name: p.read_bytes() for p in (old / "Many").iterdir()}

    async def there(library: int) -> dict[str, dict[str, Any]]:
        listed = await (await client.get(f"/api/libraries/{library}/matches")).json()
        return {r["folder"]: r for r in listed["rows"]}

    await client.post(f"/api/libraries/{source}/match", json={})
    await idle(client)
    found = (await there(source))["Many"]
    said = await (await client.get(f"/api/proposals/{found['proposal']}/sort")).json()
    assert said["lands"] == mode
    answer = await client.post(f"/api/proposals/{found['proposal']}/sort", json={"way": way})
    assert answer.status == 202
    job = (await answer.json())["job"]["id"]
    await idle(client)
    whole = {f"Duo/2001 - Whole/{n + 1:02d} Track {n}.mp3" for n in range(3)}
    singles = {
        "together": {"Many/3.mp3", "Many/4.mp3"},
        "albums": {
            "Artist 3/2003 - Album 3/07 Track 3.mp3",
            "Artist 4/2004 - Album 4/07 Track 4.mp3",
        },
        "artist": {
            "Artist 3/Loose tracks/Track 3.mp3",
            "Artist 4/Loose tracks/Track 4.mp3",
        },
    }[way]
    assert set(held(new)) == whole | singles
    # The collection's folder takes what else it held; otherwise that stays with the rest.
    assert (new / "Many" / "notes.txt").exists() == (way == "together")
    if mode == "copy":
        assert {p.name: p.read_bytes() for p in (old / "Many").iterdir()} == before
    else:
        assert set(held(old)) == {"Many/5.mp3"}
    listed = (await (await client.get(f"/api/libraries/{home}/albums")).json())["albums"]
    shown = {a["folder"]: (a["place"], a["loose"]) for a in listed}
    folders = {f.rsplit("/", 1)[0] for f in whole | singles}
    assert shown == {f: ("library", way != "albums" and "Whole" not in f) for f in folders}
    row = (await there(source)).get("Many")
    if mode == "copy":
        # Copied, so there is nothing more to do with it here.
        assert row is not None and row["copied"] and row["goes"] is None
    elif way != "together":
        assert row is not None and row["loose"] == {"albums": None, "left": 1, "stayed": 0}
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    assert {p.name: p.read_bytes() for p in (old / "Many").iterdir()} == before
    assert held(new) == {}
    row = (await there(source))["Many"]
    assert (row["state"], row["place"], row["loose"]) == ("review", "identify", SUMMARY)
    assert await there(home) == {}


async def test_a_track_an_album_in_library_misses_goes_to_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    music = tmp_path / "music"
    (music / "Lacks").mkdir()
    shutil.copyfile(SILENCE, music / "Lacks" / "01.mp3")
    media = MediaFile(str(music / "Lacks" / "01.mp3"))
    media.title, media.album, media.year, media.label = "One", "Lacks", 1985, "By hand"
    media.save()
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    rows = (await (await client.get("/api/libraries/1/matches")).json())["rows"]
    lacks = next(r for r in rows if r["folder"] == "Lacks")
    assert (await client.post(f"/api/proposals/{lacks['proposal']}/use", json={})).status == 202
    await idle(client)
    before = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    found = await row(client)
    sort = f"/api/proposals/{found['proposal']}/sort"
    [home] = (await (await client.get(sort)).json())["homes"]
    assert (home["folder"], home["title"], home["artist"]) == ("Lacks", "Lacks", "Pair")
    assert home["tracks"] == [{"file": "3.mp3", "track": 2, "disc": 1}]
    answer = await client.post(sort, json={})
    assert answer.status == 202
    await idle(client)
    # It takes the album's tags as the album has them, the label written by hand among them.
    path = music / "Lacks" / "02 Track 3.mp3"
    media = MediaFile(str(path))
    assert (media.title, media.artist, media.album, media.albumartist) == (
        "Track 3",
        "Artist 3",
        "Lacks",
        "Pair",
    )
    assert (media.track, media.tracktotal, media.year, media.label, media.mb_albumid) == (
        2,
        2,
        1985,
        "By hand",
        "release-Lacks",
    )
    assert set(held(music)) == {
        "Lacks/01.mp3",
        "Lacks/02 Track 3.mp3",
        *WHOLE,
        "Many/4.mp3",
        "Many/5.mp3",
    }
    shown = await albums(client)
    assert (shown["Lacks"]["files"], shown["Lacks"]["loose"]) == (2, False)
    assert await matched_again(client) == 0
    # Whole now, it is offered nothing more.
    assert "Lacks" not in {a["folder"] for a in client.app[MATCH_KEY].lacking(1)}
    job = (await answer.json())["job"]["id"]
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    now = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    assert now == before
    assert (await albums(client))["Lacks"]["files"] == 1
    assert await matched_again(client) == 0
    # Left out, it goes with the single tracks.
    answer = await client.post(sort, json={"homes": []})
    assert answer.status == 202
    await idle(client)
    assert held(music)["Many/3.mp3"][:3] == ("Track 3", "Many", "Various Artists")
