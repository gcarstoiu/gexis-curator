# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder of single tracks from many albums (decision 0097)."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from loose_for_tests import (
    LEFT,
    SILENCE,
    SUMMARY,
    Away,
    Client,
    ClientMaker,
    brief,
    held,
    idle,
    row,
    single,
    started,
    wrote,
)
from mediafile import MediaFile

from gexis_curator.apply import APPLY_KEY
from gexis_curator.damage import Marks
from gexis_curator.db import SCHEMA
from gexis_curator.proposals import MATCH_KEY


async def test_no_release_is_written_over_loose_tracks(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    before = {p.name: p.read_bytes() for p in (tmp_path / "music" / "Many").iterdir()}
    assert (await client.post("/api/libraries/1/match", json={})).status == 202
    await idle(client)
    found = await row(client)
    assert (found["state"], found["place"], brief(found)) == ("review", "identify", SUMMARY)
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
RELEASE = [["release-Whole", ["0.mp3", "1.mp3", "2.mp3"]]]
UNKNOWN = {"Many/5.mp3": ("Song 5", "Album 5", None, None, False, None)}


async def sort_out(client: Client, way: str = "together") -> tuple[int, dict[str, Any]]:
    """Identified, and every row written, the single songs this way."""
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    found = await row(client)
    at = f"/api/proposals/{found['proposal']}/sort"
    songs = await (await client.get(at, params={"row": "loose"})).json()
    body = {
        "rows": [{"key": p["key"]} for p in found["loose"]["piles"]],
        "songs": [s["file"] for s in songs["songs"]],
        "way": way,
    }
    answer = await client.post(at, json=body)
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
    assert (found["state"], found["place"], brief(found)) == ("review", "identify", SUMMARY)
    assert await albums(client) == {}


async def test_loose_tracks_kept_together_are_one_collection(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    music = tmp_path / "music"
    before = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    status, answer = await sort_out(client)
    assert status == 202, answer
    assert answer["job"]["name"] == {"act": "Write tags to", "what": "1 album and 2 single songs"}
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
    [later, _] = await changes(client, "Artist 3/2003 - Album 3")
    undo = {"folder": later["folder"]}
    assert (await client.post(f"/api/jobs/{later['job']}/undo", json=undo)).status == 202
    await idle(client)
    # What no one knew stays in Identify, and says so.
    found = await row(client)
    assert (found["place"], brief(found)) == ("identify", LEFT)
    # An album of one track isn't taken for one not identified yet.
    assert await matched_again(client) == 0
    # One written to since stays, and is named; the others go back.
    assert (await client.post("/api/libraries/1/edit", json=body)).status == 202
    await idle(client)
    some = await client.post(f"/api/jobs/{answer['job']['id']}/undo", json={})
    assert some.status == 202
    assert [s["folder"] for s in (await some.json())["stays"]] == ["Artist 3/2003 - Album 3"]
    await idle(client)
    assert {p.split("/")[0] for p in held(music)} == {"Artist 3", "Many"}
    [later, _] = await changes(client, "Artist 3/2003 - Album 3")
    assert (await client.post(f"/api/jobs/{later['job']}/undo", json=undo)).status == 202
    await idle(client)
    await undone(client, tmp_path, before, answer["job"]["id"])


async def test_loose_tracks_by_artist_with_the_library_deciding(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    music = tmp_path / "music"
    before = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    library = (await (await client.get("/api/libraries")).json())["libraries"][0]
    assert library["loose"] == "albums"
    kept = await (await client.post("/api/libraries/1/loose", json={"way": "artist"})).json()
    assert kept["library"]["loose"] == "artist"
    assert (await client.post("/api/libraries/1/loose", json={"way": "x"})).status == 422
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    # The album is none, the user says: its songs go with the others, the library's way.
    sort = f"/api/proposals/{(await row(client))['proposal']}/sort"
    none = await client.post(f"{sort}/choose", json={"row": "Whole", "single": True})
    assert (none.status, (await none.json())["loose"]["piles"]) == (200, [])
    answered = await client.post(sort, json={"songs": [f"{n}.mp3" for n in range(5)]})
    answer = await answered.json()
    assert answered.status == 202, answer
    await idle(client)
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
    await client.post(f"{sort}/say", json={"again": True})
    await undone(client, tmp_path, before, answer["job"]["id"])


async def test_a_song_whose_name_is_taken_stays(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    taken = tmp_path / "music" / "Artist 3" / "Loose tracks" / "Track 3.mp3"
    taken.parent.mkdir(parents=True)
    shutil.copyfile(SILENCE, taken)
    await client.post("/api/libraries/1/match", json={"folders": ["Many"]})
    await idle(client)
    found = await row(client)
    at = f"/api/proposals/{found['proposal']}/sort"
    # A name taken where a track would go: that one stays as it is, and the other is written.
    answer = await client.post(at, json={"songs": ["3.mp3", "4.mp3"], "way": "artist"})
    assert answer.status == 202
    await idle(client)
    music = held(tmp_path / "music")
    assert music["Many/3.mp3"][:2] == ("Song 3", "Album 3")
    assert music["Artist 4/Loose tracks/Track 4.mp3"][:2] == ("Track 4", "Loose tracks")
    # The row says that one stayed for its name; it can go another way next.
    assert brief(await row(client)) == {**SUMMARY, "ready": 1, "went": 1, "taken": 1}
    answer = await client.post(at, json={"songs": ["3.mp3"], "way": "albums"})
    assert answer.status == 202
    await idle(client)
    music = held(tmp_path / "music")
    assert music["Artist 3/2003 - Album 3/07 Track 3.mp3"][0] == "Track 3"
    assert brief(await row(client)) == {"rows": SUMMARY["rows"], "look": 1, "went": 2}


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
    body = {"rows": [{"key": "Whole"}], "songs": ["3.mp3", "4.mp3"], "way": way}
    answer = await client.post(f"/api/proposals/{found['proposal']}/sort", json=body)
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
    assert (row["state"], row["place"], brief(row), row["copied"]) == (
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
    assert (row["state"], row["place"], brief(row)) == ("review", "identify", SUMMARY)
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
    piles = found["loose"]["piles"]
    assert [(p["key"], p["kind"], p["title"], p["artist"]) for p in piles] == [
        ("Whole", "album", "Whole", "Duo"),
        ("home:Lacks", "home", "Lacks", "Pair"),
    ]
    home = await (await client.get(sort, params={"row": "home:Lacks"})).json()
    assert [(t["file"], t["track"], t["title"], t["twice"]) for t in home["tracks"]] == [
        ("3.mp3", 2, "Track 3", [])
    ]
    rows = [{"key": p["key"]} for p in piles]
    answer = await client.post(sort, json={"rows": rows, "songs": ["4.mp3"], "way": "together"})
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
    assert "home:Lacks" not in {p["key"] for p in (await row(client))["loose"]["piles"]}
    job = (await answer.json())["job"]["id"]
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    now = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    assert now == before
    assert (await albums(client))["Lacks"]["files"] == 1
    assert await matched_again(client) == 0


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_what_goes_later_joins_what_went(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    client = await started(aiohttp_client, tmp_path, mode, "music/old")
    (tmp_path / "music" / "editions").touch()
    away = Away(client, tmp_path)
    await away.identified()
    # The two single songs go first, kept together.
    first = await away.went(singles=single("together", 3, 4))
    assert set(held(away.new)) == {"Many/3.mp3", "Many/4.mp3"}
    row = await away.row()
    left = {"rows": SUMMARY["rows"], "look": 1, "went": 2}
    assert (row["state"], row["copied"], brief(row)) == ("review", None, left)
    # The tags of its other edition weren't asked for yet: while MusicBrainz can't be asked,
    # nothing is written.
    choice: dict[str, Any] = {
        "albums": [["release-Longer", ["0.mp3", "1.mp3"]]],
        "singles": single("together", 2),
        "along": ["5.mp3"],
    }
    (tmp_path / "music" / "busy").touch()
    await wrote(client, row["proposal"], **choice)
    [whole] = (await away.row())["loose"]["piles"]
    assert (whole["fault"], len(held(away.new))) == ("MusicBrainz answered HTTP 503", 2)
    (tmp_path / "music" / "busy").unlink()
    second = await away.went(**choice)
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
    await away.undo(second)
    assert set(held(away.new)) == {"Many/3.mp3", "Many/4.mp3"}
    assert (await away.shelf())["Many"]["files"] == 2
    row = await away.row()
    assert (row["state"], row["copied"], brief(row)) == ("review", None, left)
    await away.undo(first)
    assert held(away.new) == {}
    assert away.on_disk() == away.before
    row = await away.row()
    assert (row["state"], brief(row)) == ("review", SUMMARY)
    assert await away.shelf() == {}


async def test_undoing_the_first_go_leaves_the_second_where_it_went(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path, "copy", "music/old")
    away = Away(client, tmp_path)
    await away.identified()
    first = await away.went(singles=single("albums", 3))
    second = await away.went(singles=single("artist", 4))
    await away.undo(first)
    assert set(held(away.new)) == {"Artist 4/Loose tracks/Track 4.mp3"}
    left = {**SUMMARY, "ready": 1, "went": 1}
    assert brief(await away.row()) == left
    # Looked at again, the one that went isn't offered once more.
    await away.identified()
    assert brief(await away.row()) == left
    assert (await away.files())["4.mp3"][0] == "went"
    await away.undo(second)
    assert held(away.new) == {}
    assert brief(await away.row()) == SUMMARY


async def test_an_unsure_song_waits_for_a_yes(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    client = await started(aiohttp_client, tmp_path)
    (tmp_path / "unsure").touch()
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    asks = {**SUMMARY, "ready": 1, "look": 2}
    assert brief(await row(client)) == asks
    sort = f"/api/proposals/{(await row(client))['proposal']}/sort"
    said = await (await client.get(sort, params={"row": "loose"})).json()
    assert [(s["file"], s["title"], s["score"]) for s in said["look"]] == [
        ("4.mp3", "Track 4", 61),
        ("5.mp3", None, None),
    ]
    # The profile says from what score on a song is sure, with nothing looked up again.
    profile = (await (await client.get("/api/profiles")).json())["profiles"][0]
    assert profile["loose"] == {"files": 3, "share": 0.5, "sure": 80}
    limits = f"/api/profiles/{profile['id']}/loose"
    kept = await (await client.post(limits, json={"sure": 60})).json()
    assert kept["profile"]["loose"] == {"files": 3, "share": 0.5, "sure": 60}
    assert brief(await row(client)) == SUMMARY
    for bad in ({"sure": 81}, {"files": 1}, {"share": 0.4}, {"files": True}):
        assert (await client.post(limits, json=bad)).status == 422
    assert (await client.post("/api/profiles/99/loose", json={"sure": 80})).status == 404
    assert (await client.post(limits, json={"sure": 80})).status == 200
    assert brief(await row(client)) == asks
    # It isn't written until the user says it is right.
    assert (await client.post(sort, json={"songs": ["4.mp3"]})).status == 409
    yes = {"files": ["4.mp3"], "as": "right"}
    assert (await client.post(f"{sort}/say", json=yes)).status == 200
    assert (await client.post(sort, json={"songs": ["4.mp3"]})).status == 202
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
    # One that was recognised isn't named by hand.
    refused = await away.ask("/song", file="3.mp3", recording=song["recording"])
    assert (refused[0], refused[1]["error"]) == (409, "file")
    status, said = await away.ask("/song", file="5.mp3", recording=song["recording"])
    assert (status, said["loose"]["loose"]["look"]) == (200, 0)
    mine = next(s for s in (await away.open("loose"))["songs"] if s["file"] == "5.mp3")
    assert (mine["title"], mine["album"], mine["found"]) == ("Track 5", "Album 5", True)
    assert brief(await away.row()) == {"rows": SUMMARY["rows"], "ready": 3}
    # Taken back; one on no album can't be filed.
    status, said = await away.ask("/song", file="5.mp3", recording=None)
    assert (status, brief(await away.row())) == (200, SUMMARY)
    nowhere = "00000009-0000-4000-8000-000000000000"
    refused = await away.ask("/song", file="5.mp3", recording=nowhere)
    assert (refused[0], refused[1]["error"]) == (409, "nothing")
    await away.ask("/song", file="5.mp3", recording=song["recording"])
    status, answer = await away.ask(rows=[{"key": "Whole"}], songs=["3.mp3", "4.mp3", "5.mp3"])
    assert status == 202, answer
    assert held(away.new)["Artist 5/2005 - Album 5/07 Track 5.mp3"][0] == "Track 5"
    assert (await away.row())["copied"]


async def test_songs_are_taken_along_as_they_are(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path, "copy", "music/old")
    away = Away(client, tmp_path)
    await away.identified()
    job = await away.went(albums=RELEASE, singles=single("artist", 3, 4), along=["5.mp3"])
    assert (away.new / "Many" / "5.mp3").read_bytes() == away.before["Many/5.mp3"]
    # It lies in Library with its tags as they are, and isn't to be identified there again.
    shelf = await away.shelf()
    assert (shelf["Many"]["place"], shelf["Many"]["loose"]) == ("library", True)
    assert (await away.row())["copied"]
    await away.undo(job)
    assert (held(away.new), await away.shelf()) == ({}, {})


async def test_damaged_songs_that_are_set_aside_stay(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path, "copy", "music/old")
    away = Away(client, tmp_path)
    await away.identified()
    service, book = client.app[APPLY_KEY], client.app[APPLY_KEY].book
    service.marks = book.marks = lambda _library: Marks(frozenset({"Many"}))
    refused = await away.ask(rows=[{"key": "Whole"}])
    assert (refused[0], refused[1]["error"]) == (409, "damaged")
    service.marks = book.marks = lambda _library: Marks(files={"Many": frozenset({"3.mp3"})})
    book.refresh((await away.row())["proposal"])
    assert brief(await away.row()) == {**SUMMARY, "ready": 1, "aside": 1}
    assert (await away.files())["3.mp3"][0] == "aside"
    assert (await away.ask(songs=["3.mp3"]))[0] == 409
    await away.went(albums=RELEASE, singles=single("albums", 4), along=["5.mp3"])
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
    refused = await client.post(f"/api/proposals/{number}/sort", json={"rows": [{"key": "Whole"}]})
    assert (refused.status, (await refused.json())["error"]) == (409, "sorted")
    assert await matched_again(client) == 1
    assert brief(await row(client)) == SUMMARY
    # One the user said is one album isn't loose tracks any more.
    hint = {"folder": "Many", "hint": "whole", "on": True}
    assert (await client.post("/api/libraries/1/hints", json=hint)).status == 200
    for statement in SCHEMA[38]:
        of.conn.execute(statement)
    assert "piles" in of.get(number)["detail"]["loose"]  # type: ignore[index]


async def test_the_user_can_say_an_ordinary_folder_holds_several_albums(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path, folder="Plain")

    async def plain() -> dict[str, Any]:
        rows = (await (await client.get("/api/libraries/1/matches")).json())["rows"]
        return next(r for r in rows if r["folder"] == "Plain")

    async def hint(name: str, on: bool) -> int:
        body = {"folder": "Plain", "hint": name, "on": on}
        return (await client.post("/api/libraries/1/hints", json=body)).status

    async def match() -> None:
        assert (
            await client.post("/api/libraries/1/match", json={"folders": ["Plain"]})
        ).status == 202
        await idle(client)

    await match()
    assert (await plain())["loose"] is None
    # It holds several albums: its songs are identified one by one.
    assert await hint("several", True) == 200
    await match()
    assert (await plain())["loose"]
    # One album after all: it is matched as one again, and that stays said.
    assert await hint("whole", True) == 200
    await match()
    assert (await plain())["loose"] is None
    # And several again takes that back.
    assert await hint("several", True) == 200
    await match()
    assert (await plain())["loose"]
    assert await hint("several", False) == 200
    await match()
    assert (await plain())["loose"] is None
