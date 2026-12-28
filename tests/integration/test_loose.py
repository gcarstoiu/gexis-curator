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
from gexis_curator.apply import APPLY_KEY
from gexis_curator.config import Config
from gexis_curator.damage import Marks
from gexis_curator.db import SCHEMA
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"
SUMMARY = {"albums": 3, "known": 5, "files": 6, "whole": 1, "unsure": 0}
# The album each song but the last is from, as the stand-in names them.
FROM = ("Whole", "Whole", "Whole", "Album 3", "Album 4")
# What the row says once all but the one no one knew went.
LEFT = {"albums": 0, "known": 0, "files": 1, "whole": 0, "unsure": 0, "went": 5, "stayed": 0}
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

    fakes = {"match": "match", "songs": "songs", "song": "song", "song-tags": "song_tags"}
    kinds = {**jobs.KINDS, **{k: f"kinds_for_tests:fake_{v}" for k, v in fakes.items()}}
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
    assert (found["place"], found["loose"]) == ("identify", LEFT)
    refused = await client.post(f"/api/proposals/{found['proposal']}/sort", json={})
    assert (refused.status, (await refused.json())["error"]) == (409, "nothing")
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
    # The album is left among the single tracks.
    ways = {f"{n}.mp3": {"way": "artist", "album": of} for n, of in enumerate(FROM)}
    other = {**ways, "3.mp3": {"way": "together", "album": "Album 3"}}
    status, answer = await sort_out(client, albums=[], singles=other)
    assert (status, answer["error"]) == (409, "way")
    status, answer = await sort_out(client, albums=[], singles=ways)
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
    assert (said["name"], said["way"], said["ask"], said["unknown"], said["lands"]) == (
        "Many",
        "together",
        True,
        ["5.mp3"],
        None,
    )
    assert said["limits"] == {"files": 3, "share": 0.5, "sure": 80}
    third = next(song for song in said["songs"] if song["file"] == "3.mp3")
    assert third == {
        "file": "3.mp3",
        "title": "Track 3",
        "artist": "Artist 3",
        "year": 2003,
        "how": "sound",
        "score": 97,
        "unsure": False,
        "of": "Album 3",
        "own": None,
        "to": {
            "albums": "Artist 3/2003 - Album 3/07 Track 3.mp3",
            "artist": "Artist 3/Loose tracks/Track 3.mp3",
        },
        "twice": {"albums": False, "artist": False},
    }
    [edition] = said["albums"]["Whole"]["editions"]
    assert (edition["release"], edition["tracks"], edition["files"]) == (
        "release-Whole",
        4,
        ["0.mp3", "1.mp3", "2.mp3"],
    )
    # A name taken where a track would go: that one stays as it is, and the rest are written.
    body = {"way": "artist"}
    answer = await client.post(f"/api/proposals/{found['proposal']}/sort", json=body)
    assert answer.status == 202
    await idle(client)
    music = held(tmp_path / "music")
    assert music["Many/3.mp3"][:2] == ("Song 3", "Album 3")
    assert music["Artist 4/Loose tracks/Track 4.mp3"][:2] == ("Track 4", "Loose tracks")
    # The row says which stayed for its name; it can be sorted out another way next.
    left = {"albums": 1, "known": 1, "files": 2, "whole": 0, "unsure": 0, "went": 4, "stayed": 1}
    assert (await row(client))["loose"] == left
    said = await (await client.get(f"/api/proposals/{found['proposal']}/sort")).json()
    assert [song["file"] for song in said["songs"]] == ["3.mp3"]
    answer = await client.post(f"/api/proposals/{found['proposal']}/sort", json={"way": "albums"})
    assert answer.status == 202
    await idle(client)
    music = held(tmp_path / "music")
    assert music["Artist 3/2003 - Album 3/07 Track 3.mp3"][0] == "Track 3"
    assert (await row(client))["loose"] == LEFT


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
    row = (await there(source))["Many"]
    # The one no one knew is still to be sorted out, where it was.
    assert (row["state"], row["place"], row["loose"], row["copied"]) == (
        "review",
        "identify",
        LEFT,
        None,
    )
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


class Away:
    """The folder in one that music is copied or moved from, and what is asked of it."""

    def __init__(self, client: Client, tmp_path: Path) -> None:
        self.client = client
        self.old, self.new = tmp_path / "music" / "old", tmp_path / "music" / "new"
        self.home = self.source = 0
        self.before = {p.name: p.read_bytes() for p in (self.old / "Many").iterdir()}

    async def identified(self) -> None:
        libraries = (await (await self.client.get("/api/libraries")).json())["libraries"]
        self.home = next(lib for lib in libraries if not lib["source_for"])["id"]
        self.source = next(lib for lib in libraries if lib["source_for"])["id"]
        await self.client.post(f"/api/libraries/{self.source}/match", json={"folders": ["Many"]})
        await idle(self.client)

    async def row(self) -> dict[str, Any]:
        listed = await self.client.get(f"/api/libraries/{self.source}/matches")
        return next(r for r in (await listed.json())["rows"] if r["folder"] == "Many")

    async def sheet(self) -> dict[str, Any]:
        answer = await self.client.get(f"/api/proposals/{(await self.row())['proposal']}/sort")
        assert answer.status == 200, await answer.text()
        return dict(await answer.json())

    async def ask(self, what: str = "", **body: Any) -> tuple[int, dict[str, Any]]:
        at = f"/api/proposals/{(await self.row())['proposal']}/sort{what}"
        answer = await self.client.post(at, json=body)
        out = (answer.status, dict(await answer.json()))
        await idle(self.client)
        return out

    async def undo(self, job: int) -> None:
        answer = await self.client.post(f"/api/jobs/{job}/undo", json={})
        assert answer.status == 202, await answer.text()
        await idle(self.client)

    async def shelf(self) -> dict[str, dict[str, Any]]:
        """What Library shows."""
        listed = await self.client.get(f"/api/libraries/{self.home}/albums")
        return {a["folder"]: a for a in (await listed.json())["albums"]}


def single(way: str, *songs: int) -> dict[str, dict[str, str]]:
    return {f"{n}.mp3": {"way": way, "album": FROM[n]} for n in songs}


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_an_album_waits_until_its_edition_is_chosen(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    client = await started(aiohttp_client, tmp_path, mode, "music/old")
    (tmp_path / "music" / "editions").touch()
    away = Away(client, tmp_path)
    await away.identified()
    said = await away.sheet()
    editions = said["albums"]["Whole"]["editions"]
    assert [(e["release"], e["tracks"], e["says"]) for e in editions] == [
        ("release-Whole", 4, ""),
        ("release-Longer", 6, "longer"),
    ]
    # The two single songs go first, kept together; the album's three wait.
    status, first = await away.ask()
    assert status == 202, first
    assert set(held(away.new)) == {"Many/3.mp3", "Many/4.mp3"}
    row = await away.row()
    left = {"albums": 1, "known": 3, "files": 4, "whole": 1, "unsure": 0, "went": 2, "stayed": 0}
    assert (row["state"], row["copied"], row["loose"]) == ("review", None, left)
    said = await away.sheet()
    assert ([s["file"] for s in said["songs"]], said["went"]) == ([f"{n}.mp3" for n in range(3)], 2)
    # Its tags weren't asked for yet: while MusicBrainz can't be asked, nothing is written.
    longer = [{"release": "release-Longer", "files": ["0.mp3", "1.mp3"]}]
    choice: dict[str, Any] = {
        "albums": longer,
        "singles": single("together", 2),
        "along": ["5.mp3"],
    }
    (tmp_path / "music" / "busy").touch()
    status, answer = await away.ask(**choice)
    assert (status, answer["error"]) == (502, "failed")
    assert len(held(away.new)) == 2
    (tmp_path / "music" / "busy").unlink()
    status, second = await away.ask(**choice)
    assert status == 202, second
    there = held(away.new)
    assert there["Duo/2001 - Whole/01 Track 0.mp3"][5] == "release-Longer"
    # The collection has all of its songs, numbered on, and each says where it is from.
    assert {f: v[:4] for f, v in there.items() if f.startswith("Many/")} == {
        "Many/2.mp3": ("Track 2", "Many", "Various Artists", 3),
        "Many/3.mp3": ("Track 3", "Many", "Various Artists", 1),
        "Many/4.mp3": ("Track 4", "Many", "Various Artists", 2),
        "Many/5.mp3": ("Song 5", "Album 5", None, None),
    }
    one = await client.get(f"/api/libraries/{away.home}/album?folder=Many")
    assert {f["name"]: f.get("of") for f in (await one.json())["files"]} == {
        "2.mp3": ["Whole", 2001],
        "3.mp3": ["Album 3", 2003],
        "4.mp3": ["Album 4", 2004],
        "5.mp3": None,
    }
    shelf = await away.shelf()
    assert {f: (a["place"], a["loose"], a["files"]) for f, a in shelf.items()} == {
        "Many": ("library", True, 4),
        "Duo/2001 - Whole": ("library", False, 2),
    }
    if mode == "copy":
        # Nothing is left to do with the folder.
        row = await away.row()
        assert (row["state"], row["copied"], row["goes"]) == ("applied", "Many", None)
    # The second go is undone alone; then the first.
    await away.undo(second["job"]["id"])
    assert set(held(away.new)) == {"Many/3.mp3", "Many/4.mp3"}
    assert (await away.shelf())["Many"]["files"] == 2
    row = await away.row()
    assert (row["state"], row["copied"], row["loose"]) == ("review", None, left)
    await away.undo(first["job"]["id"])
    assert held(away.new) == {}
    assert {p.name: p.read_bytes() for p in (away.old / "Many").iterdir()} == away.before
    row = await away.row()
    assert (row["state"], row["loose"]) == ("review", SUMMARY)
    assert await away.shelf() == {}


async def test_undoing_the_first_go_leaves_the_second_where_it_went(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path, "copy", "music/old")
    away = Away(client, tmp_path)
    await away.identified()
    status, first = await away.ask(albums=[], singles=single("albums", 3))
    assert status == 202, first
    status, second = await away.ask(albums=[], singles=single("artist", 4))
    assert status == 202, second
    await away.undo(first["job"]["id"])
    assert set(held(away.new)) == {"Artist 4/Loose tracks/Track 4.mp3"}
    left = {"albums": 2, "known": 4, "files": 5, "whole": 1, "unsure": 0, "went": 1, "stayed": 0}
    assert (await away.row())["loose"] == left
    # Looked at again, the one that went isn't offered once more.
    await away.identified()
    assert (await away.row())["loose"] == left
    assert "4.mp3" not in {s["file"] for s in (await away.sheet())["songs"]}
    # What is left can stay where it is for good.
    status, answer = await away.ask("/rest")
    assert (status, answer) == (200, {"left": 5})
    row = await away.row()
    assert (row["state"], row["copied"]) == ("applied", "Artist 4/Loose tracks")
    await away.undo(second["job"]["id"])
    assert held(away.new) == {}
    assert (await away.row())["loose"] == SUMMARY


async def test_an_unsure_song_waits_for_a_tick(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    client = await started(aiohttp_client, tmp_path)
    (tmp_path / "unsure").touch()
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    found = await row(client)
    assert found["loose"] == {**SUMMARY, "unsure": 1}
    sort = f"/api/proposals/{found['proposal']}/sort"

    async def unsure() -> list[str]:
        said = await (await client.get(sort)).json()
        return [s["file"] for s in said["songs"] if s["unsure"]]

    assert await unsure() == ["4.mp3"]
    # The profile says from what score on a song is sure, with nothing looked up again.
    profile = (await (await client.get("/api/profiles")).json())["profiles"][0]
    assert profile["loose"] == {"files": 3, "share": 0.5, "sure": 80}
    limits = f"/api/profiles/{profile['id']}/loose"
    kept = await (await client.post(limits, json={"sure": 60})).json()
    assert kept["profile"]["loose"] == {"files": 3, "share": 0.5, "sure": 60}
    assert await unsure() == []
    for bad in ({"sure": 81}, {"files": 1}, {"share": 0.4}, {"files": True}):
        assert (await client.post(limits, json=bad)).status == 422
    assert (await client.post("/api/profiles/99/loose", json={"sure": 80})).status == 404
    assert (await client.post(limits, json={"sure": 80})).status == 200
    # Without a tick it stays, with its tags as they are.
    assert (await client.post(sort, json={"way": "albums"})).status == 202
    await idle(client)
    assert held(tmp_path / "music")["Many/4.mp3"][:2] == ("Song 4", "Album 4")
    left = {"albums": 1, "known": 1, "files": 2, "whole": 0, "unsure": 1, "went": 4, "stayed": 0}
    assert (await row(client))["loose"] == left
    # Ticked, it goes.
    ticked = {"albums": [], "singles": single("albums", 4)}
    assert (await client.post(sort, json=ticked)).status == 202
    await idle(client)
    assert "Artist 4/2004 - Album 4/07 Track 4.mp3" in held(tmp_path / "music")


async def test_a_song_no_one_recognised_is_found_by_hand(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path, "copy", "music/old")
    away = Away(client, tmp_path)
    await away.identified()
    assert (await away.ask("/songs", file="5.mp3", title=" ", artist="Artist 5"))[0] == 422
    assert (await away.ask("/songs", file="5.mp3", title="Nothing", artist=""))[1] == {"songs": []}
    _, answer = await away.ask("/songs", file="5.mp3", title="Song 5", artist="Artist 5")
    [song] = answer["songs"]
    assert (song["title"], song["album"], song["year"]) == ("Track 5", "Album 5", 2005)
    # Only one no one recognised is named by hand.
    refused = await away.ask("/song", file="3.mp3", recording=song["recording"])
    assert (refused[0], refused[1]["error"]) == (409, "file")
    status, said = await away.ask("/song", file="5.mp3", recording=song["recording"])
    assert (status, said["unknown"]) == (200, [])
    mine = next(s for s in said["songs"] if s["file"] == "5.mp3")
    assert (mine["how"], mine["unsure"], mine["of"]) == ("found", False, "Album 5")
    assert (await away.row())["loose"] == {**SUMMARY, "albums": 4, "known": 6}
    # Taken back; one on no album can't be filed.
    status, said = await away.ask("/song", file="5.mp3", recording=None)
    assert (status, said["unknown"]) == (200, ["5.mp3"])
    nowhere = "00000009-0000-4000-8000-000000000000"
    refused = await away.ask("/song", file="5.mp3", recording=nowhere)
    assert (refused[0], refused[1]["error"]) == (409, "nothing")
    await away.ask("/song", file="5.mp3", recording=song["recording"])
    status, answer = await away.ask(way="albums")
    assert status == 202, answer
    assert held(away.new)["Artist 5/2005 - Album 5/07 Track 5.mp3"][0] == "Track 5"
    assert (await away.row())["copied"]


async def test_songs_are_taken_along_as_they_are(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path, "copy", "music/old")
    away = Away(client, tmp_path)
    await away.identified()
    whole = [{"release": "release-Whole", "files": ["0.mp3", "1.mp3", "2.mp3"]}]
    status, answer = await away.ask(albums=whole, singles=single("artist", 3, 4), along=["5.mp3"])
    assert status == 202, answer
    assert (away.new / "Many" / "5.mp3").read_bytes() == away.before["5.mp3"]
    # It lies in Library with its tags as they are, and isn't to be identified there again.
    shelf = await away.shelf()
    assert (shelf["Many"]["place"], shelf["Many"]["loose"]) == ("library", True)
    assert (await away.row())["copied"]
    await away.undo(answer["job"]["id"])
    assert (held(away.new), await away.shelf()) == ({}, {})


async def test_what_the_screen_sends_is_checked(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    whole = {"release": "release-Whole", "files": ["0.mp3"]}
    wrong: list[tuple[dict[str, Any], int]] = [
        # A release that isn't one of its albums', a file not on it, and none.
        ({"albums": [{"release": "release-x", "files": ["0.mp3"]}]}, 409),
        ({"albums": [{**whole, "files": ["3.mp3"]}]}, 409),
        ({"albums": [{**whole, "files": []}]}, 409),
        # A song under an album it isn't from, one that isn't there, one that goes twice.
        ({"albums": [], "singles": {"3.mp3": {"way": "albums", "album": "Whole"}}}, 409),
        ({"albums": [], "singles": {"9.mp3": {"way": "albums", "album": "Whole"}}}, 409),
        ({"albums": [whole], "singles": single("albums", 0)}, 422),
        ({"albums": [], "singles": {"3.mp3": {"way": "x", "album": "Album 3"}}}, 422),
        # A song that was recognised isn't taken along; in its own folder, none is.
        ({"albums": [], "along": ["3.mp3"]}, 409),
        ({"albums": [], "along": ["5.mp3"]}, 422),
        ({"albums": []}, 409),
        ({"albums": [whole], "name": "x" * 201}, 422),
    ]
    for body, expected in wrong:
        status, answer = await sort_out(client, **body)
        assert status == expected, (body, answer)
    assert len(held(tmp_path / "music" / "Many")) == 6


async def test_damaged_songs_that_are_set_aside_stay(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path, "copy", "music/old")
    away = Away(client, tmp_path)
    await away.identified()
    service = client.app[APPLY_KEY]
    service.marks = lambda _library: Marks(frozenset({"Many"}))
    refused = await away.ask()
    assert (refused[0], refused[1]["error"]) == (409, "damaged")
    service.marks = lambda _library: Marks(files={"Many": frozenset({"3.mp3"})})
    said = await away.sheet()
    assert ("3.mp3" in {s["file"] for s in said["songs"]}, said["aside"]) == (False, 1)
    status, answer = await away.ask(albums=[], singles=single("albums", 3))
    assert (status, answer["error"]) == (409, "choice")
    whole = [{"release": "release-Whole", "files": ["0.mp3", "1.mp3", "2.mp3"]}]
    status, answer = await away.ask(albums=whole, singles=single("albums", 4), along=["5.mp3"])
    assert status == 202, answer
    assert len(held(away.new)) == 5
    # Nothing else is left: the folder is done with, as an album whose damaged tracks stay is.
    assert (await away.row())["copied"]


async def test_what_an_earlier_version_found_is_looked_at_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    assert await matched_again(client) == 0
    of = client.app[MATCH_KEY].proposals
    number = (await row(client))["proposal"]
    before = {"groups": [], "changes": [], "unknown": ["5.mp3"]}
    of.keep_found(number, before)
    detail = {**of.get(number)["detail"], "loose": {"albums": None, "left": 1, "stayed": 0}}  # type: ignore[index]
    of.set_state(number, "review", detail)
    for statement in SCHEMA[38]:
        of.conn.execute(statement)
    assert (await row(client))["loose"] == {"again": True}
    refused = await client.post(f"/api/proposals/{number}/sort", json={})
    assert (refused.status, (await refused.json())["error"]) == (409, "sorted")
    assert await matched_again(client) == 1
    assert (await row(client))["loose"] == SUMMARY
    # One the user said is one album isn't loose tracks any more.
    hint = {"folder": "Many", "hint": "whole", "on": True}
    assert (await client.post("/api/libraries/1/hints", json=hint)).status == 200
    for statement in SCHEMA[38]:
        of.conn.execute(statement)
    assert of.get(number)["detail"]["loose"] == SUMMARY  # type: ignore[index]
