# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder of loose tracks as rows of Identify (decision 0129): each album among them is a row
of its own, and what went, is there already or was left is to do no longer."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from loose_for_tests import (
    SUMMARY,
    Away,
    ClientMaker,
    begun,
    brief,
    held,
    idle,
    started,
    to_do,
)
from mediafile import MediaFile

from gexis_curator.app import JOBS_KEY
from gexis_curator.apply import APPLY_KEY
from gexis_curator.proposals import MATCH_KEY, match_hooks


def faults(row: dict[str, Any]) -> dict[str, str]:
    """Why rows of the folder weren't written."""
    said = {p["key"]: p["fault"] for p in row["loose"]["piles"]}
    if row["loose"]["loose"]:
        said["loose"] = row["loose"]["loose"]["fault"]
    return {k: why for k, why in said.items() if why}


async def test_each_row_goes_by_itself_until_nothing_is_left(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    assert (brief(await away.row()), await to_do(away)) == (SUMMARY, 2)
    status, answer = await away.ask(rows=[{"key": "Whole"}])
    assert (status, answer["job"]["name"]) == (
        202,
        {"act": "Copy", "what": "1 album into the library"},
    )
    assert "sort" not in answer["job"]["params"]
    assert len(held(away.new)) == 3
    assert brief(await away.row()) == {"rows": [], "ready": 2, "look": 1, "went": 3}
    status, answer = await away.ask(songs=["3.mp3", "4.mp3"], way="albums")
    assert (status, answer["job"]["name"]["what"]) == (202, "2 loose tracks into the library")
    assert (brief(await away.row()), await to_do(away)) == (
        {"rows": [], "look": 1, "went": 5},
        1,
    )
    # The last one is left where it is: the folder is done with, and Identify is empty.
    assert (await away.ask("/say", files=["5.mp3"], **{"as": "left"}))[0] == 200
    assert (await away.row())["copied"] == "Artist 3/2003 - Album 3"
    assert await to_do(away) == 0
    # Taken back, it is to do again.
    assert (await away.ask("/say", files=["5.mp3"], **{"as": None}))[0] == 200
    assert (brief(await away.row())["look"], await to_do(away)) == (1, 1)
    # Along with the tags it has.
    assert (await away.ask("/say", files=["5.mp3"], **{"as": "asis"}))[0] == 200
    assert brief(await away.row())["ready"] == 1
    assert (await away.ask(songs=["5.mp3"]))[0] == 202
    assert (len(held(away.new)), (await away.row())["state"]) == (6, "applied")
    assert away.on_disk() == away.before


async def test_several_rows_are_asked_for_one_after_another(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Without waiting for the first to be written: each is on its way at once, and undone alone."""
    away = await begun(aiohttp_client, tmp_path)
    at = f"/api/proposals/{(await away.row())['proposal']}/sort"
    jobs = []
    for body in ({"rows": [{"key": "Whole"}]}, {"songs": ["3.mp3"]}, {"songs": ["4.mp3"]}):
        answer = await away.client.post(at, json=body)
        assert answer.status == 202, await answer.text()
        jobs.append((await answer.json())["job"]["id"])
        # What is on its way can't be asked for twice, and is listed no longer.
        assert (await away.client.post(at, json=body)).status == 409
    on = (await away.row())["loose"]
    assert (on["piles"], on["loose"]["look"], on["loose"]["ready"]) == ([], 1, 0)
    await idle(away.client)
    assert brief(await away.row()) == {"rows": [], "look": 1, "went": 5}
    await away.undo(jobs[1])
    assert brief(await away.row()) == {"rows": [], "ready": 1, "look": 1, "went": 4}
    await away.undo(jobs[0])
    assert brief(await away.row()) == {**SUMMARY, "ready": 1, "went": 1}
    await away.undo(jobs[2])
    assert (brief(await away.row()), held(away.new)) == (SUMMARY, {})


async def test_a_row_opened_shows_the_files_beside_the_tracks(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    (tmp_path / "music" / "editions").touch()
    await away.identified()
    said = await away.open("Whole")
    assert [(c["release"], c["has"], c["of"]) for c in said["cards"]] == [
        ("release-Whole", 3, 4),
        ("release-Longer", 3, 6),
    ]
    assert [(t["track"], t["title"], t["file"]) for t in said["tracks"]] == [
        (1, "Track 0", "0.mp3"),
        (2, "Track 1", "1.mp3"),
        (3, "Track 2", "2.mp3"),
        (4, "Other 4", None),
    ]
    # Another edition's tracks are asked for, and it is written as that one.
    other = await away.open("Whole", "release-Longer")
    assert (other["release"], len(other["tracks"])) == ("release-Longer", 6)
    single = await away.open("loose")
    assert [s["file"] for s in single["songs"]] == ["3.mp3", "4.mp3"]
    assert single["songs"][0]["to"] == {
        "albums": "Artist 3/2003 - Album 3/07 Track 3.mp3",
        "artist": "Artist 3/Loose tracks/Track 3.mp3",
    }
    assert [(s["file"], s["title"]) for s in single["look"]] == [("5.mp3", None)]
    assert await away.files() == {
        **{f"{n}.mp3": ("album", "Whole") for n in range(3)},
        "3.mp3": ("loose", ""),
        "4.mp3": ("loose", ""),
        "5.mp3": ("look", ""),
    }
    status, _ = await away.ask(rows=[{"key": "Whole", "release": "release-Longer"}])
    assert status == 202
    assert {v[5] for v in held(away.new).values()} == {"release-Longer"}


async def test_an_album_that_is_none_is_loose_tracks(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    status, said = await away.ask("/say", album="Whole")
    assert (status, said["loose"]["loose"]["ready"]) == (200, 5)
    assert brief(await away.row()) == {"rows": [], "ready": 5, "look": 1}
    # Also once the folder is identified again; until it is taken back.
    await away.identified()
    assert brief(await away.row())["rows"] == []
    await away.ask("/say", album="Whole", loose=False)
    assert brief(await away.row()) == SUMMARY


@pytest.mark.parametrize("mode", ["copy", "inplace"])
async def test_a_folder_kept_together_is_one_row(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    if mode == "copy":
        away = await begun(aiohttp_client, tmp_path)
    else:
        away = Away(await started(aiohttp_client, tmp_path), tmp_path)
        away.home = away.source = 1
        away.new = tmp_path / "music"
        await away.client.post("/api/libraries/1/match", json={"folders": ["Many"]})
        await idle(away.client)
    before = held(tmp_path / "music")
    assert (await away.ask("/say", together=True))[0] == 200
    assert brief(await away.row()) == {"rows": [("kept", "kept", 6, 6)]}
    status, answer = await away.ask(rows=[{"key": "kept"}])
    assert status == 202, answer
    there = held(away.new)
    assert {f: v[1] for f, v in there.items() if f != "Many/5.mp3" and "old" not in f} == {
        f"Many/{n}.mp3": "Many" for n in range(5)
    }
    assert "Many/5.mp3" in there
    shelf = await away.shelf()
    assert (shelf["Many"]["place"], shelf["Many"]["loose"]) == ("library", True)
    await away.undo(answer["job"]["id"])
    assert held(tmp_path / "music") == before
    # It is still said to stay together, and can be taken apart.
    assert brief(await away.row())["rows"] == [("kept", "kept", 6, 6)]
    await away.ask("/say", together=False)
    assert brief(await away.row()) == SUMMARY


async def test_what_the_library_has_already_is_not_to_do(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Whichever came first: a song copied from elsewhere later leaves the rows too."""
    away = await begun(aiohttp_client, tmp_path)
    for n, at in ((3, "Mix/1.mp3"), (0, "Duo/Whole/1.mp3"), (1, "Duo/Whole/2.mp3")):
        path = away.new / at
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(away.old / "Many" / f"{n}.mp3", path)
        media = MediaFile(str(path))
        media.mb_trackid, media.mb_albumid = f"recording-{n}", f"of {at}"
        media.mb_releasegroupid = "Whole" if n < 3 else "another"
        media.save()
    await away.client.post(f"/api/libraries/{away.home}/scan", json={})
    await idle(away.client)
    found = await away.row()
    # Of the album one song is left, which is no album: a loose track, as are the others.
    assert brief(found) == {"rows": [], "ready": 2, "look": 1, "already": 3}
    files = await away.files()
    assert {f for f, (kind, _) in files.items() if kind == "already"} == {
        "0.mp3",
        "1.mp3",
        "3.mp3",
    }
    # Gone from the library, they are to do again. Something is left there: an empty folder is
    # taken for one whose disk is away.
    shutil.copyfile(away.old / "Many" / "5.mp3", away.new / "other.mp3")
    shutil.rmtree(away.new / "Duo")
    (away.new / "Mix" / "1.mp3").unlink()
    await away.client.post(f"/api/libraries/{away.home}/scan", json={})
    await idle(away.client)
    assert brief(await away.row()) == SUMMARY


async def test_everything_sure_goes_at_once(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    away = await begun(aiohttp_client, tmp_path)
    at = f"/api/libraries/{away.source}/sort"
    assert (await away.client.post(at, json={"what": "x"})).status == 422
    asked = await away.client.post(at, json={"what": "albums"})
    assert (asked.status, (await asked.json())["job"]["name"]["what"]) == (
        202,
        "1 album into the library",
    )
    await idle(away.client)
    assert (await away.client.post(at, json={"what": "albums"})).status == 409
    assert (await away.client.post(at, json={"what": "songs"})).status == 202
    await idle(away.client)
    assert brief(await away.row()) == {"rows": [], "look": 1, "went": 5}


async def test_songs_kept_together_in_place_come_last(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The folder is one collection from then on: an album still in it would be a part of it."""
    client = await started(aiohttp_client, tmp_path)
    away = Away(client, tmp_path)
    away.home = away.source = 1
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    songs: dict[str, Any] = {"songs": ["3.mp3", "4.mp3"], "way": "together"}
    status, answer = await away.ask(**songs)
    assert (status, answer["error"]) == (409, "edition")
    # What is there is there: it isn't taken along.
    assert (await away.ask("/say", files=["5.mp3"], **{"as": "asis"}))[0] == 422
    assert (await away.ask(rows=[{"key": "Whole"}]))[0] == 202
    status, answer = await away.ask(**songs)
    assert status == 202, answer
    shelf = await away.shelf()
    assert {f: (a["place"], a["loose"], a["files"]) for f, a in shelf.items()} == {
        "Many": ("library", True, 3),
        "Duo/2001 - Whole": ("library", False, 3),
    }


async def test_what_couldnt_be_written_is_listed_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    of, number = away.client.app[APPLY_KEY].proposals, (await away.row())["proposal"]
    each = of.found(number) or {}
    known = {r: cs for r, cs in each["changes"].items() if r != "release-Whole"}
    of.keep_found(number, {**each, "changes": known, "lists": {}})
    (tmp_path / "music" / "busy").touch()
    assert (await away.ask(rows=[{"key": "Whole"}]))[0] == 202
    found = await away.row()
    # Its row says why, and goes on saying it as another is written.
    why = "MusicBrainz answered HTTP 503"
    assert (brief(found), faults(found)) == (SUMMARY, {"Whole": why})
    assert (await away.ask(songs=["3.mp3"]))[0] == 202
    assert faults(await away.row()) == {"Whole": why}
    (tmp_path / "music" / "busy").unlink()
    assert (await away.ask(rows=[{"key": "Whole"}]))[0] == 202
    found = await away.row()
    assert (len(held(away.new)), faults(found)) == (4, {})


async def test_what_the_screen_asks_is_checked(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    away = await begun(aiohttp_client, tmp_path)
    wrong: list[tuple[dict[str, Any], int]] = [
        ({}, 422),
        ({"rows": ["Whole"]}, 422),
        ({"rows": [{"key": "Album 3"}]}, 409),
        ({"rows": [{"key": "Whole", "release": "release-Album 3"}]}, 409),
        # One no one knows, one that is an album's, and one that isn't there.
        ({"songs": ["5.mp3"]}, 409),
        ({"songs": ["0.mp3"]}, 409),
        ({"songs": ["9.mp3"]}, 409),
        ({"songs": ["3.mp3"], "way": "x"}, 422),
    ]
    for body, expected in wrong:
        status, answer = await away.ask(**body)
        assert status == expected, (body, answer)
    for said, expected in (
        ({"album": "none"}, 409),
        ({"files": ["9.mp3"], "as": "left"}, 409),
        ({"files": ["5.mp3"], "as": "x"}, 422),
    ):
        assert (await away.ask("/say", **said))[0] == expected, said
    assert (brief(await away.row()), held(away.new)) == (SUMMARY, {})


async def test_rows_an_earlier_version_kept_none_of_are_worked_out(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Release candidate 35 kept a count of the folder; what it found is enough for the rows."""
    away = await begun(aiohttp_client, tmp_path)
    of, number = away.client.app[MATCH_KEY].proposals, (await away.row())["proposal"]
    found = of.get(number)
    assert found is not None
    old = {"albums": 3, "known": 5, "files": 6, "whole": 1, "unsure": 0}
    of.set_state(number, "review", {**found["detail"], "loose": old})
    of.keep_found(number, {k: v for k, v in (of.found(number) or {}).items() if k != "lists"})
    assert brief(await away.row()) == SUMMARY
    # The tracks of an album's row are asked for as it is opened.
    assert len((await away.open("Whole"))["tracks"]) == 4


async def test_a_row_whose_job_is_cancelled_is_listed_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    at = f"/api/proposals/{(await away.row())['proposal']}/sort"
    jobs = away.client.app[JOBS_KEY]
    # Behind another job of the queue, which is paused.
    first = await away.client.post(at, json={"songs": ["3.mp3"]})
    held_up = (await first.json())["job"]["id"]
    second = await away.client.post(at, json={"rows": [{"key": "Whole"}]})
    waits = (await second.json())["job"]["id"]
    assert jobs.queue_of(held_up) == jobs.queue_of(waits)
    await away.client.post(f"/api/jobs/{waits}/cancel", json={})
    await idle(away.client)
    assert brief(await away.row()) == {**SUMMARY, "ready": 1, "went": 1}
    assert len(held(away.new)) == 1


async def test_a_folder_identified_again_while_a_row_is_on_its_way(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    number = (await away.row())["proposal"]
    service = away.client.app[MATCH_KEY]
    found, each = service.proposals.get(number), service.proposals.found(number)
    assert found is not None
    # Asked for, and its job hasn't begun, as the folder's look ends.
    job = service.jobs.add(f"{away.source}:held", "apply", ["Many"], {"library": away.source})
    asked = {**found["detail"], "asked": {str(job): ["0.mp3", "1.mp3", "2.mp3"]}}
    service.proposals.set_state(number, "review", asked)
    hooks = match_hooks(service)
    assert hooks.record is not None
    seen: dict[str, Any] = {"state": "review", "candidates": [], "loose": {"found": True}}
    seen["sorted"] = each
    hooks.record({"id": 99, "params": {"library": away.source}}, "Many", "done", seen)
    assert brief(await away.row()) == {"rows": [], "ready": 2, "look": 1, "on": 3}
    service.jobs.set_state(job, "cancelled")
    assert brief(await away.row()) == SUMMARY


async def test_a_row_left_out_is_to_do_no_longer(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    assert (await away.ask("/say", row="none", **{"as": "left"}))[0] == 409
    status, answer = await away.ask("/say", row="Whole", **{"as": "left"})
    assert (status, answer["files"]) == (200, ["0.mp3", "1.mp3", "2.mp3"])
    assert brief(await away.row()) == {"rows": [], "ready": 2, "look": 1, "left": 3}
    # So can songs that were recognised; with nothing copied, the folder is done with.
    await away.ask("/say", files=["3.mp3", "4.mp3", "5.mp3"], **{"as": "left"})
    assert (brief(await away.row()), await to_do(away)) == ({"rows": [], "left": 6}, 0)
    await away.ask("/say", files=answer["files"], **{"as": None})
    assert (brief(await away.row()), await to_do(away)) == (
        {"rows": SUMMARY["rows"], "left": 3},
        1,
    )
