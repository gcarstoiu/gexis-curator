# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder of loose tracks sorted out in several goes (decision 0128): each is undone by itself,
and what is left is offered next, whatever comes in between."""

import asyncio
import shutil
from pathlib import Path
from typing import Any

import pytest
from kinds_for_tests import DISCS, _sorted
from loose_for_tests import (
    FROM,
    LEFT,
    SILENCE,
    Away,
    ClientMaker,
    held,
    idle,
    row,
    single,
    started,
)

from gexis_curator import apply, finding, sorting
from gexis_curator.apply import APPLY_KEY
from gexis_curator.damage import Marks
from gexis_curator.jobs import SCHEDULER_KEY

MODES = pytest.mark.parametrize("mode", ["copy", "move"])
WHOLE = [{"release": "release-Whole", "files": ["0.mp3", "1.mp3", "2.mp3"]}]
SONG_5 = "00000005-0000-4000-8000-000000000000"


async def begun(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str, folder: str = "Many"
) -> Away:
    client = await started(aiohttp_client, tmp_path, mode, "music/old", folder)
    away = Away(client, tmp_path, folder)
    await away.identified()
    return away


async def went(away: Away, **body: Any) -> int:
    """A go, by its job."""
    status, answer = await away.ask(**{"albums": [], **body})
    assert status == 202, answer
    return int(answer["job"]["id"])


async def left(away: Away) -> tuple[str, list[str]]:
    """What the row's state is, and the songs still offered."""
    state = (await away.row())["state"]
    offered = [s["file"] for s in (await away.sheet())["songs"]] if state == "review" else []
    return state, offered


@MODES
async def test_undoing_one_go_leaves_the_others_collection(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away = await begun(aiohttp_client, tmp_path, mode)
    first = await went(away, singles=single("albums", 3))
    await went(away, singles=single("together", 4))
    await away.undo(first)
    shelf = await away.shelf()
    assert {f: (a["place"], a["loose"]) for f, a in shelf.items()} == {"Many": ("library", True)}
    assert await left(away) == ("review", ["0.mp3", "1.mp3", "2.mp3", "3.mp3"])


@MODES
async def test_an_album_of_the_library_with_the_folders_name_stays_what_it_is(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away = await begun(aiohttp_client, tmp_path, mode)
    (away.new / "Many").mkdir()
    shutil.copyfile(SILENCE, away.new / "Many" / "own.mp3")
    await away.client.post(f"/api/libraries/{away.home}/scan", json={})
    await idle(away.client)
    service = away.client.app[APPLY_KEY]
    seen = {"seen": service.libraries.signature(away.home, "Many")}
    release: dict[str, Any] = {"release": "mine", "cover": None, "changes": []}
    service.proposals.keep(away.home, "Many", "applied", [], release, seen, None)

    def its() -> Any:
        found = service.proposals.find(away.home, "Many") or {}
        return found.get("state"), (found.get("chosen") or {}).get("release")

    first = await went(away, singles=single("albums", 3))
    await away.undo(first)
    assert its() == ("applied", "mine")
    # Nor when songs come to lie among its own.
    second = await went(away, singles=single("together", 4))
    assert its() == ("applied", "mine")
    await away.undo(second)
    assert its() == ("applied", "mine")
    assert set(held(away.new)) == {"Many/own.mp3"}


@MODES
async def test_disc_folders_make_one_collection(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away = await begun(aiohttp_client, tmp_path, mode, "Discs")

    def ways(way: str, *songs: int) -> dict[str, Any]:
        return {DISCS[n]: {"way": way, "album": FROM[n]} for n in songs}

    first = await went(away, singles=ways("together", 0, 3))
    second = await went(away, singles=ways("together", 1, 4), along=[DISCS[5]])
    there = held(away.new)
    # Numbered on through both goes.
    assert {f: v[3] for f, v in there.items()} == {
        "Discs/CD1/0.mp3": 1,
        "Discs/CD2/3.mp3": 2,
        "Discs/CD1/4.mp3": 3,
        "Discs/CD2/1.mp3": 4,
        "Discs/CD2/5.mp3": None,
    }
    shelf = await away.shelf()
    assert {f: (a["place"], a["loose"], a["files"]) for f, a in shelf.items()} == {
        "Discs": ("library", True, 5)
    }
    plan = await away.client.get(f"/api/libraries/{away.home}/match/plan")
    assert (await plan.json())["albums"] == 0
    await away.undo(second)
    assert (await away.shelf())["Discs"]["files"] == 2
    await away.undo(first)
    assert (held(away.new), await away.shelf(), away.files()) == ({}, {}, away.before)


@MODES
async def test_songs_only_taken_along_out_of_disc_folders(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away = await begun(aiohttp_client, tmp_path, mode, "Discs")
    number = (await away.row())["proposal"]
    of = away.client.app[APPLY_KEY].proposals
    of.keep_found(number, sorting._forgotten(of.found(number) or {}, DISCS[4]))
    job = await went(away, along=[DISCS[4], DISCS[5]])
    shelf = await away.shelf()
    assert {f: (a["place"], a["loose"], a["files"]) for f, a in shelf.items()} == {
        "Discs": ("library", True, 2)
    }
    await away.undo(job)
    assert (await away.shelf(), away.files()) == ({}, away.before)


@MODES
async def test_a_song_found_damaged_meanwhile_is_still_to_do(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    away = await begun(aiohttp_client, tmp_path, mode)
    service = away.client.app[APPLY_KEY]
    queue = apply.queue_apply

    def queued(*args: Any, **more: Any) -> int:
        service.marks = lambda _library: Marks(files={"Many": frozenset({"3.mp3"})})
        return queue(*args, **more)

    monkeypatch.setattr(sorting, "queue_apply", queued)
    await went(away, singles=single("albums", 3, 4))
    assert set(held(away.new)) == {"Artist 4/2004 - Album 4/07 Track 4.mp3"}
    assert await left(away) == ("review", ["0.mp3", "1.mp3", "2.mp3"])
    # The user has it go all the same: it is offered again.
    service.marks = lambda _library: Marks()
    assert await left(away) == ("review", ["0.mp3", "1.mp3", "2.mp3", "3.mp3"])


async def test_an_undo_and_the_next_go_at_once(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    first = await went(away, singles=single("albums", 3))
    undo = await away.client.post(f"/api/jobs/{first}/undo", json={})
    assert undo.status == 202
    await went(away, singles=single("artist", 4))
    assert set(held(away.new)) == {"Artist 4/Loose tracks/Track 4.mp3"}
    assert await left(away) == ("review", ["0.mp3", "1.mp3", "2.mp3", "3.mp3"])


async def test_a_song_put_back_after_the_folder_was_looked_at_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path, "move")
    first = await went(away, singles=single("albums", 3))
    await away.identified()
    # As it is found without the one that went.
    of, number = away.client.app[APPLY_KEY].proposals, (await away.row())["proposal"]
    each = sorting._forgotten(of.found(number) or {}, "3.mp3")
    of.keep_found(number, {**each, "unknown": ["5.mp3"]})
    await went(away, singles=single("albums", 4))
    await away.undo(first)
    assert "Many/3.mp3" in away.files()
    # The row says that a file came, and the next match takes the folder.
    assert (await away.row())["changed"] == 1
    plan = await away.client.get(f"/api/libraries/{away.source}/match/plan")
    assert (await plan.json())["albums"] == 1


@pytest.mark.parametrize("mode", ["inplace", "copy", "move"])
async def test_a_go_asked_for_by_an_earlier_version(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It waited as the curator was updated: what was found for the folder is as it was then."""
    if mode == "inplace":
        client = await started(aiohttp_client, tmp_path)
        away = Away(client, tmp_path)
        away.home = away.source = 1
        await client.post("/api/libraries/1/match", json={})
        await idle(client)
    else:
        away = await begun(aiohttp_client, tmp_path, mode)
    music = tmp_path / "music"
    before = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    of = away.client.app[APPLY_KEY].proposals
    queue = apply.queue_apply

    def queued(service: Any, library: Any, chosen: Any, **more: Any) -> int:
        job = queue(service, library, chosen, **more)
        changes = chosen[0]["chosen"]["changes"]
        of.keep_found(chosen[0]["id"], {"groups": [], "changes": changes, "unknown": ["5.mp3"]})
        return job

    monkeypatch.setattr(sorting, "queue_apply", queued)
    job = await went(away, singles=single("albums", 3, 4), albums=WHOLE)
    found = await away.row()
    if mode == "copy":
        assert (found["state"], bool(found["copied"])) == ("applied", True)
    else:
        assert (found["state"], found["loose"]) == ("review", {"again": True})
    await away.undo(job)
    now = {p.relative_to(music).as_posix(): p.read_bytes() for p in music.rglob("*.mp3")}
    assert now == before
    assert (await away.row())["loose"] == {"again": True}


async def test_a_folder_copied_whole_isn_t_offered_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    await went(away, albums=WHOLE, singles=single("albums", 3, 4), along=["5.mp3"])
    assert (await away.row())["copied"]
    await away.identified()
    found = await away.row()
    assert (found["state"], bool(found["copied"]), found["goes"]) == ("applied", True, None)


async def test_what_the_user_leaves_is_no_reason_to_ask_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    await went(away, albums=WHOLE, singles=single("albums", 3), along=["5.mp3"], stay=["4.mp3"])
    assert (await away.row())["copied"]
    # Identified again, that one is there to be sorted out.
    await away.identified()
    assert await left(away) == ("review", ["4.mp3"])


async def test_another_file_of_a_song_that_went_stays(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    of, number = away.client.app[APPLY_KEY].proposals, (await away.row())["proposal"]
    each = of.found(number) or {}
    each["files"]["4.mp3"] = {**each["files"]["3.mp3"]}
    each["albums"]["Album 3"]["releases"]["release-Album 3"]["files"].append("4.mp3")
    each["changes"]["release-Album 3"].append(
        {**each["changes"]["release-Album 3"][0], "file": "4.mp3"}
    )
    of.keep_found(number, each)
    assert [s["song"] for s in (await away.sheet())["songs"]] == [0, 1, 2, 3, 3]
    await went(away, singles=single("albums", 3))
    said = await away.sheet()
    assert ([s["file"] for s in said["songs"]], said["same"]) == (["0.mp3", "1.mp3", "2.mp3"], 1)
    await went(away, albums=WHOLE, along=["5.mp3"])
    assert (await away.row())["copied"]


@MODES
async def test_a_collection_keeps_the_name_it_got_first(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away = await begun(aiohttp_client, tmp_path, mode)
    await went(away, singles=single("together", 3), name="First name")
    said = await away.sheet()
    assert (said["name"], said["joins"]) == ("First name", True)
    await went(away, singles=single("together", 4), name="Second name")
    assert {v[1] for v in held(away.new).values()} == {"First name"}


async def test_the_rest_is_left_after_another_go_was_undone(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    first = await went(away, singles=single("albums", 3))
    second = await went(away, singles=single("artist", 4))
    await away.undo(second)
    assert (await away.ask("/rest"))[0] == 200
    # It says where the go that stands went.
    assert (await away.row())["copied"] == "Artist 3/2003 - Album 3"
    # With none standing there is nothing to end.
    await away.undo(first)
    assert (await away.ask("/rest"))[0] == 409


async def test_kept_together_in_place_what_waits_is_still_to_do(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    (tmp_path / "editions").touch()
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    before = held(tmp_path / "music")
    sort = f"/api/proposals/{(await row(client))['proposal']}/sort"
    first = await client.post(sort, json={})
    assert first.status == 202
    await idle(client)
    # The two single songs are in the collection; the album waits for its edition.
    found = await row(client)
    assert (found["state"], found["place"], found["loose"]["went"]) == ("review", "identify", 2)
    said = await (await client.get(sort)).json()
    assert ([s["file"] for s in said["songs"]], said["joins"], said["ends"]) == (
        ["0.mp3", "1.mp3", "2.mp3"],
        True,
        True,
    )
    whole = [{"release": "release-Whole", "files": ["0.mp3", "1.mp3"]}]
    second = await client.post(sort, json={"albums": whole, "singles": single("together", 2)})
    assert second.status == 202
    await idle(client)
    # The one no one knows lies in the collection's folder, and is no reason to wait.
    now = held(tmp_path / "music")
    assert {f: (v[1], v[3]) for f, v in now.items() if f.startswith("Many/")} == {
        "Many/2.mp3": ("Many", 3),
        "Many/3.mp3": ("Many", 1),
        "Many/4.mp3": ("Many", 2),
        "Many/5.mp3": ("Album 5", None),
    }
    listed = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    assert {a["folder"]: (a["place"], a["loose"]) for a in listed} == {
        "Many": ("library", True),
        "Duo/2001 - Whole": ("library", False),
    }
    one = await (await client.get("/api/libraries/1/album?folder=Many")).json()
    assert {f["name"] for f in one["files"] if f.get("of")} == {"2.mp3", "3.mp3", "4.mp3"}
    for go in (second, first):
        job = (await go.json())["job"]["id"]
        assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
        await idle(client)
    assert held(tmp_path / "music") == before
    assert (await row(client))["state"] == "review"


async def test_the_rest_can_stay_in_a_collection_made_in_place(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, tmp_path)
    (tmp_path / "editions").touch()
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    sort = f"/api/proposals/{(await row(client))['proposal']}/sort"
    assert (await client.post(f"{sort}/rest", json={})).status == 409
    await client.post(sort, json={})
    await idle(client)
    # Looked at again meanwhile, those that went aren't offered once more.
    await client.post("/api/libraries/1/match", json={"folders": ["Many"]})
    await idle(client)
    assert (await row(client))["loose"]["went"] == 2
    left = await client.post(f"{sort}/rest", json={})
    assert left.status == 200
    listed = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    assert {a["folder"]: (a["place"], a["loose"]) for a in listed} == {"Many": ("library", True)}


async def test_two_songs_named_at_once_are_both_kept(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    of, number = away.client.app[APPLY_KEY].proposals, (await away.row())["proposal"]
    of.keep_found(number, sorting._forgotten(of.found(number) or {}, "4.mp3"))
    gate = asyncio.Event()

    async def look_up(_request: Any, _library: Any, _folder: Any, _kind: str, more: Any) -> Any:
        song = int(more["file"][0])
        if song == 4:
            await gate.wait()
        return _sorted({}, song)

    monkeypatch.setattr(sorting, "look_up", look_up)
    at = f"/api/proposals/{number}/sort/song"
    slow = asyncio.create_task(away.client.post(at, json={"file": "4.mp3", "recording": SONG_5}))
    await asyncio.sleep(0.1)
    quick = await away.client.post(at, json={"file": "5.mp3", "recording": SONG_5})
    assert (await quick.json())["unknown"] == ["4.mp3"]
    gate.set()
    assert (await (await slow).json())["unknown"] == []
    # What came of a look-up isn't kept once the folder is something else.
    gate.clear()
    slow = asyncio.create_task(away.client.post(at, json={"file": "4.mp3", "recording": SONG_5}))
    await asyncio.sleep(0.1)
    await went(away, singles=single("albums", 3))
    gate.set()
    assert (await slow).status == 409
    assert await left(away) == ("review", ["0.mp3", "1.mp3", "2.mp3", "4.mp3", "5.mp3"])


async def test_editions_that_came_are_kept_for_the_next_try(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    of, number = away.client.app[APPLY_KEY].proposals, (await away.row())["proposal"]
    of.keep_found(number, {**(of.found(number) or {}), "changes": {}})
    monkeypatch.setattr(sorting, "AT_ONCE", 1)
    asked: list[list[str]] = []
    look_up = finding.look_up

    async def some(request: Any, library: Any, folder: Any, kind: str, more: Any) -> Any:
        asked.append(list(more["wanted"]))
        if len(asked) == 3:
            (tmp_path / "music" / "busy").touch()
        return await look_up(request, library, folder, kind, more)

    monkeypatch.setattr(sorting, "look_up", some)
    body: dict[str, Any] = {"albums": WHOLE, "singles": single("albums", 3, 4)}
    assert (await away.ask(**body))[0] == 502
    (tmp_path / "music" / "busy").unlink()
    asked.clear()
    assert (await away.ask(**body))[0] == 202
    assert asked == [["release-Album 4"]]
    assert away.client.app[SCHEDULER_KEY] is not None
    assert (await away.row())["loose"] == LEFT
