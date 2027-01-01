# SPDX-License-Identifier: GPL-3.0-or-later
"""A mixed folder, group by group (decisions 0129 and 0130): what each group's files are from is
the user's to change until they go; what went, is there already or was left is to do no longer."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from kinds_for_tests import SOUGHT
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
from gexis_curator.loose_rows import LooseBook
from gexis_curator.proposals import MATCH_KEY, match_hooks
from gexis_curator.sorting import SORT_KEY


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
    assert (brief(await away.row()), await to_do(away)) == (SUMMARY, 1)
    status, answer = await away.ask(rows=[{"key": "Whole"}])
    assert (status, answer["job"]["name"]) == (
        202,
        {"act": "Copy", "what": "1 album into the library"},
    )
    assert "sort" not in answer["job"]["params"]
    assert len(held(away.new)) == 3
    assert brief(await away.row()) == {"rows": [], "ready": 2, "look": 1, "went": 3}
    status, answer = await away.ask(songs=["3.mp3", "4.mp3"], way="albums")
    assert (status, answer["job"]["name"]["what"]) == (202, "2 single songs into the library")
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


def laid_out(group: dict[str, Any]) -> list[str | None]:
    return [t["file"] for t in group["tracks"]]


async def test_a_group_opened_shows_the_files_beside_the_tracks(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    said = await away.open("Whole")
    assert [(c["album"], c["has"]) for c in said["cards"]] == [("Whole", 3)]
    assert (said["own"], said["rest"], said["second"]) == (None, [], 0)
    # The versions by their tracks: two releases of the one with four, and a longer one.
    assert [
        (v["id"], v["on"], v["rest"], [r["release"] for r in v["releases"]])
        for v in said["versions"]
    ] == [
        ("release-Whole", [True] * 3 + [False], 0, ["release-Whole", "release-Again"]),
        ("release-Longer", [True] * 3 + [False] * 3, 0, ["release-Longer"]),
    ]
    assert [(t["track"], t["title"], t["file"]) for t in said["tracks"]] == [
        (1, "Track 0", "0.mp3"),
        (2, "Track 1", "1.mp3"),
        (3, "Track 2", "2.mp3"),
        (4, "Other 4", None),
    ]
    single = await away.open("loose")
    assert (single["way"], [s["file"] for s in single["songs"]]) == ("albums", ["3.mp3", "4.mp3"])
    assert single["songs"][0]["albums"] == [{"album": "Album 3", "title": "Album 3", "year": 2003}]
    assert [(s["file"], s["title"]) for s in single["look"]] == [("5.mp3", None)]
    assert await away.files() == {
        **{f"{n}.mp3": ("album", "Whole") for n in range(3)},
        "3.mp3": ("loose", ""),
        "4.mp3": ("loose", ""),
        "5.mp3": ("look", ""),
    }


async def test_the_list_says_what_an_opened_group_is(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Copy all goes by the list, which may have been read before the group was opened, or its
    tracks were looked up ahead: the same files as the same release are what was asked for."""
    away = await begun(aiohttp_client, tmp_path)
    before = (await away.row())["loose"]["piles"][0]["mark"]
    said = await away.open("Whole")
    [now] = said["loose"]["piles"]
    assert now["mark"] == said["mark"] == (await away.row())["loose"]["piles"][0]["mark"]
    assert now["mark"] != before
    assert (await away.ask(rows=[{"key": "Whole", "mark": before + 1}]))[0] == 409
    assert (await away.ask(rows=[{"key": "Whole", "mark": before}]))[0] == 202


async def test_another_version_and_release_of_it_can_be_chosen(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    longer = await away.choose("Whole", release="release-Longer")
    assert (longer["release"], len(longer["tracks"])) == ("release-Longer", 6)
    assert brief(await away.row())["rows"] == [("Whole", "album", 3, 6)]
    # It was shown as another: what is written is what was seen.
    first = await away.choose("Whole", release="release-Again")
    # The version in view is called by the release that is written, not by its earliest.
    [version] = [v for v in (await away.open("Whole"))["versions"] if v["id"] == first["version"]]
    again = next(r for r in version["releases"] if r["release"] == "release-Again")
    assert (version["date"], version["media"], version["says"]) == (
        again["date"],
        again["media"],
        again["says"],
    )
    assert version["date"] > min(r["date"] for r in version["releases"])
    status, _ = await away.ask(rows=[{"key": "Whole", "mark": longer["mark"]}])
    assert status == 409
    assert (await away.ask(rows=[{"key": "Whole", "mark": first["mark"]}]))[0] == 202
    assert {v[5] for v in held(away.new).values()} == {"release-Again"}


async def test_none_of_them_gives_back_a_file_put_there_from_another_group(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """A file the user put on a track goes back to where it was, when the track is said to have
    none; one of the group's own stays among its rest."""
    away = await begun(aiohttp_client, tmp_path)
    put = await away.choose("Whole", track=3, file="5.mp3")
    assert laid_out(put)[3] == "5.mp3"
    assert "look" not in brief(await away.row())
    back = await away.choose("Whole", track=3, file=None)
    assert (laid_out(back)[3], back["rest"]) == (None, [])
    assert brief(await away.row()) == SUMMARY
    # What the group has of its own stays its own.
    own = await away.choose("Whole", track=2, file=None)
    assert (laid_out(own)[2], own["rest"]) == (None, ["2.mp3"])
    # Put on a track by hand, and the track emptied again: the file is no longer the group's.
    again = await away.choose("Whole", track=2, file="5.mp3")
    assert laid_out(again)[2] == "5.mp3"
    gone = await away.choose("Whole", track=2, file=None)
    assert (laid_out(gone)[2], gone["rest"]) == (None, ["2.mp3"])
    assert brief(await away.row())["look"] == 1


async def test_none_of_them_gives_a_file_of_the_group_back_the_track_it_had(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """A file of the group put on another track by hand goes back where it was when that track
    is said to have none; the track stays empty."""
    away = await begun(aiohttp_client, tmp_path)
    before = laid_out(await away.open("Whole"))
    assert before == ["0.mp3", "1.mp3", "2.mp3", None]
    put = await away.choose("Whole", track=3, file="0.mp3")
    assert laid_out(put) == [None, "1.mp3", "2.mp3", "0.mp3"]
    back = await away.choose("Whole", track=3, file=None)
    assert (laid_out(back), back["rest"]) == (before, [])
    assert brief(await away.row()) == SUMMARY
    # Put on a track that had a file: the two swap, and the track emptied gives the first back.
    await away.choose("Whole", track=1, file="0.mp3")
    assert laid_out(await away.open("Whole")) == ["1.mp3", "0.mp3", "2.mp3", None]
    again = await away.choose("Whole", track=1, file=None)
    assert (laid_out(again), again["rest"]) == (["0.mp3", None, "2.mp3", None], ["1.mp3"])
    # Moved twice, it goes back to the first: where it was found.
    await away.choose("Whole", track=1, file="0.mp3")
    await away.choose("Whole", track=3, file="0.mp3")
    last = await away.choose("Whole", track=3, file=None)
    assert laid_out(last)[0] == "0.mp3"


async def test_a_file_put_on_a_track_is_taken_back_in_one_press(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """On a track that had a file, whose name was kept in place of what had been said."""
    away = await begun(aiohttp_client, tmp_path)
    before = laid_out(await away.choose("Whole", track=2, file="2.mp3"))
    put = await away.choose("Whole", track=2, file="5.mp3")
    assert laid_out(put)[2] == "5.mp3"
    status, _ = await away.ask("/say", back=True)
    assert status == 200
    [whole] = [p for p in (await away.row())["loose"]["piles"] if p["key"] == "Whole"]
    assert (before[2], whole["has"]) == ("2.mp3", 3)
    # Once: there is nothing before that to go back to.
    assert (await away.ask("/say", back=True))[0] == 409


async def test_why_single_songs_stayed_is_said_while_those_songs_are_in_the_list(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    service = away.client.app[APPLY_KEY]
    number = (await away.row())["proposal"]
    found = service.proposals.get(number)
    assert found is not None
    kept = {**found["detail"], "faults": {"loose": "The disk is full."}}
    service.proposals.set_state(number, found["state"], {**kept, "fault_songs": ["3.mp3", "4.mp3"]})
    service.book.refresh(number)
    assert (await away.row())["loose"]["loose"]["fault"] == "The disk is full."
    # Those songs are no longer among the single songs: that is not about those that are.
    assert (await away.ask("/say", files=["3.mp3", "4.mp3"], **{"as": "left"}))[0] == 200
    assert (await away.row())["loose"]["loose"]["fault"] is None


async def test_a_file_can_be_put_on_any_track(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    """Also one of another group, or that no one knew; and back again."""
    away = await begun(aiohttp_client, tmp_path)
    could = (await away.open("Whole", track="3"))["files"]
    # The single songs first, then the group's own.
    assert [(f["file"], f["on"], f["under"]) for f in could] == [
        ("3.mp3", None, ""),
        ("4.mp3", None, ""),
        ("5.mp3", None, ""),
        ("0.mp3", 0, "Whole"),
        ("1.mp3", 1, "Whole"),
        ("2.mp3", 2, "Whole"),
    ]
    said = await away.choose("Whole", track=3, file="5.mp3")
    assert (laid_out(said), said["files"]) == (["0.mp3", "1.mp3", "2.mp3", "5.mp3"], 4)
    now = (await away.row())["loose"]
    assert (now["piles"][0]["whole"], now["loose"]["look"]) == (True, 0)
    # Two swap; and one that is on no track then is said to be left.
    swapped = await away.choose("Whole", track=0, file="1.mp3")
    assert laid_out(swapped) == ["1.mp3", "0.mp3", "2.mp3", "5.mp3"]
    said = await away.choose("Whole", track=2, file="3.mp3")
    assert (laid_out(said)[2], said["rest"]) == ("3.mp3", ["2.mp3"])
    status, answer = await away.ask(rows=[{"key": "Whole", "mark": said["mark"]}])
    assert status == 202
    there = {path: v[3] for path, v in held(away.new).items()}
    assert len(there) == 4
    titles = {MediaFile(str(away.new / path)).title: n for path, n in there.items()}
    assert titles == {"Track 1": 1, "Track 0": 2, "Track 3": 3, "Track 5": 4}
    # What was on no track is a single song now; put back, all is as the user had it.
    assert brief(await away.row()) == {"rows": [], "ready": 2, "went": 4}
    await away.undo(answer["job"]["id"])
    assert laid_out(await away.open("Whole")) == laid_out(said)
    # And as it was found, once nothing is said of it any more; which can be taken back too.
    assert (await away.ask("/say", again=True))[0] == 200
    assert brief(await away.row()) == SUMMARY
    assert (await away.ask("/say", back=True))[0] == 200
    assert laid_out(await away.open("Whole")) == laid_out(said)
    assert (await away.ask("/say", back=True))[0] == 409


async def test_a_groups_files_can_be_from_any_album(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """One none of its songs was found on, looked for by the user."""
    away = await begun(aiohttp_client, tmp_path)
    said = await away.choose("Whole", album=SOUGHT)
    assert [(c["album"], c["title"], c["has"]) for c in said["cards"]] == [
        ("Whole", "Whole", 3),
        (SOUGHT, "Sought", 2),
    ]
    assert (said["chosen"], said["rest"]) == (SOUGHT, ["2.mp3"])
    assert laid_out(said) == [None] * 4 + ["1.mp3", "0.mp3", None, None]
    [pile] = (await away.row())["loose"]["piles"]
    assert (pile["key"], pile["title"], pile["has"], pile["of"]) == ("Whole", "Sought", 2, 8)
    # It holds as the folder is identified again.
    await away.identified()
    assert brief(await away.row())["rows"] == [("Whole", "album", 2, 8)]
    assert (await away.ask(rows=[{"key": "Whole"}]))[0] == 202
    assert {v[5] for v in held(away.new).values()} == {"release-Sought"}
    assert brief(await away.row()) == {"rows": [], "ready": 3, "look": 1, "went": 2}
    shown = [a for a in (await away.shelf()).values() if a["files"] == 2]
    assert len(shown) == 1
    assert (await away.ask("/choose", row="Whole", album="nowhere"))[0] == 409


async def test_a_file_no_one_knew_doesnt_stand_in_the_way(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Put on a track, then another album and back: the folder couldn't be opened any more, and
    no list that has it."""
    away = await begun(aiohttp_client, tmp_path)
    await away.choose("Whole", track=3, file="5.mp3")
    await away.choose("Whole", album=SOUGHT)
    said = await away.choose("Whole", album="Whole")
    assert (laid_out(said)[3], said["files"]) == ("5.mp3", 4)
    # On another track it is on that one alone.
    said = await away.choose("Whole", track=1, file="5.mp3")
    assert laid_out(said) == ["0.mp3", "5.mp3", "2.mp3", "1.mp3"]
    longer = await away.choose("Whole", release="release-Longer")
    assert laid_out(longer).count("5.mp3") <= 1


async def test_a_choice_is_kept_while_another_group_is_written(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    of, number = away.client.app[APPLY_KEY].proposals, (await away.row())["proposal"]
    at = f"/api/proposals/{number}/sort"
    await away.open("Whole")
    asked = await away.client.post(at, json={"songs": ["3.mp3"]})
    assert asked.status == 202
    detail = (of.get(number) or {})["detail"]
    of.set_state(number, "applying", {**detail, "held_by": (await asked.json())["job"]["id"]})
    status, _ = await away.ask("/choose", row="Whole", release="release-Longer")
    assert status == 200


async def test_nothing_is_kept_of_a_choice_that_was_refused(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    (tmp_path / "music" / "busy").touch()
    before = await away.row()
    # An album that isn't known at all is looked up before; one that was found is kept at once.
    unknown = "00000000-0000-4000-8000-000000000001"
    assert (await away.ask("/choose", row="Whole", album=unknown))[0] == 502
    assert (await away.ask("/choose", row="Whole", release="release-Longer"))[0] == 502
    assert (await away.row())["loose"] == before["loose"]


async def test_songs_told_elsewhere_in_another_window_are_shown_first(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    shown = await away.open("loose")
    songs = {"songs": ["3.mp3", "4.mp3"], "way": "albums", "mark": shown["mark"]}
    await away.ask("/say", files=["3.mp3"], to=["artist", "Album 3"])
    assert (await away.ask(**songs))[0] == 409
    songs["mark"] = (await away.open("loose"))["mark"]
    assert (await away.ask(**songs))[0] == 202
    assert "Artist 3/Loose tracks/Track 3.mp3" in held(away.new)


async def test_an_album_that_is_none_is_single_songs(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    status, said = await away.ask("/choose", row="Whole", single=True)
    assert (status, said["loose"]["loose"]["ready"], said["row"]) == (200, 5, None)
    assert brief(await away.row()) == {"rows": [], "ready": 5, "look": 1}
    # Also once the folder is identified again; until it is taken back.
    await away.identified()
    assert brief(await away.row())["rows"] == []
    await away.ask("/say", again=True)
    assert brief(await away.row()) == SUMMARY


async def test_each_song_of_a_group_can_go_to_its_own_album(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    said = await away.choose("Whole", album="own")
    assert (said["kind"], said["way"], len(said["songs"])) == ("own", "albums", 3)
    [pile] = (await away.row())["loose"]["piles"]
    assert (pile["kind"], pile["title"], pile["has"], pile["of"]) == ("own", "Whole", 3, 3)
    # It isn't written as an album, but song by song, each where it is told to go.
    assert (await away.ask(rows=[{"key": "Whole"}]))[0] == 409
    assert (await away.ask("/say", files=["1.mp3"], to=["artist", "Whole"]))[0] == 200
    assert (await away.ask("/say", files=["2.mp3"], to="stay"))[0] == 200
    assert (await away.ask("/say", files=["1.mp3"], to=["albums", "Album 3"]))[0] == 422
    songs = (await away.open("Whole"))["songs"]
    assert [s["to"] for s in songs] == [None, ["artist", "Whole"], "stay"]
    assert (await away.ask(songs=["0.mp3", "1.mp3"], way="albums"))[0] == 202
    assert sorted(held(away.new)) == [
        "Duo/2001 - Whole/01 Track 0.mp3",
        "Duo/Loose tracks/Track 1.mp3",
    ]
    assert brief(await away.row())["rows"] == [("Whole", "own", 1, 1)]
    # And back to the album it was taken for.
    said = await away.choose("Whole", album="Whole")
    assert (said["kind"], said["rest"]) == ("album", [])


async def test_the_second_file_of_a_song_is_listed_beside_it_where_each_goes_to_its_own_album(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """It stays in the folder, and was counted in the group and shown nowhere."""
    away = await begun(aiohttp_client, tmp_path)
    store, number = away.client.app[MATCH_KEY].proposals, (await away.row())["proposal"]
    each = store.found(number)
    assert each is not None
    each["files"]["2.mp3"]["recordings"] = each["files"]["1.mp3"]["recordings"]
    store.keep_found(number, each)
    away.client.app[SORT_KEY].book.refresh(number)
    said = await away.choose("Whole", album="own")
    assert [(s["file"], s["twice"]) for s in said["songs"]] == [
        ("0.mp3", []),
        ("1.mp3", ["2.mp3"]),
    ]
    assert said["files"] == 3


async def test_what_is_asked_of_a_group_is_checked(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    before = await away.open("Whole")
    wrong: list[tuple[dict[str, Any], int]] = [
        ({"row": "none", "single": True}, 409),
        ({"row": "Whole"}, 422),
        ({"row": "Whole", "release": "release-Album 3"}, 409),
        ({"row": "Whole", "track": 9, "file": "0.mp3"}, 409),
        ({"row": "Whole", "track": 1, "file": "9.mp3"}, 409),
        ({"row": "Whole", "album": "not one"}, 422),
        ({"row": "Whole", "album": "home"}, 409),
        ({"row": "Whole", "track": True, "file": None}, 422),
        ({"row": "Whole", "track": 1, "file": []}, 422),
    ]
    for body, expected in wrong:
        status, answer = await away.ask("/choose", **body)
        assert status == expected, (body, answer)
    assert await away.open("Whole") == before
    # MusicBrainz is busy: it says so, and nothing is changed.
    (tmp_path / "music" / "busy").touch()
    status, answer = await away.ask("/choose", row="Whole", album=SOUGHT)
    assert (status, "HTTP 503" in answer["message"]) == (502, True)
    assert await away.open("Whole") == before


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
    assert answer["job"]["name"]["what"].startswith("1 collection of 6 songs")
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


async def _in_place(aiohttp_client: ClientMaker, tmp_path: Path) -> Away:
    away = Away(await started(aiohttp_client, tmp_path), tmp_path)
    away.home = away.source = 1
    away.new = tmp_path / "music"
    await away.client.post("/api/libraries/1/match", json={"folders": ["Many"]})
    await idle(away.client)
    return away


async def test_files_not_recognised_are_kept_with_the_folder_in_place_and_counted(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await _in_place(aiohttp_client, tmp_path)
    assert (await away.ask("/say", together=True))[0] == 200
    status, answer = await away.ask(rows=[{"key": "kept"}])
    assert (status, answer["kept"]) == (202, {"tagged": 5, "as_is": 1})
    await idle(away.client)
    row = await away.row()
    # Of a folder done with nothing stays on its way.
    assert (row["loose"].get("on", 0), row["loose"]["going"]) == (0, [])


async def test_a_folder_with_only_files_not_recognised_is_kept_without_a_job(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await _in_place(aiohttp_client, tmp_path)
    left = [f"{n}.mp3" for n in range(5)]
    assert (await away.ask("/say", files=left, **{"as": "left"}))[0] == 200
    assert (await away.ask("/say", together=True))[0] == 200
    jobs = away.client.app[JOBS_KEY]
    before = len(jobs.all())
    status, answer = await away.ask(rows=[{"key": "kept"}])
    assert (status, answer["job"], answer["kept"]) == (200, None, {"tagged": 0, "as_is": 1})
    shelf = await away.shelf()
    assert (shelf["Many"]["place"], shelf["Many"]["loose"]) == ("library", True)
    row = await away.row()
    assert row["state"] == "applied" and not row["loose"].get("on")
    assert len(jobs.all()) == before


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
    """The albums of which every track is there; of any other the user sees first what is not."""
    away = await begun(aiohttp_client, tmp_path)
    at = f"/api/libraries/{away.source}/sort"
    assert (await away.client.post(at, json={"what": "x"})).status == 422
    assert (await away.client.post(at, json={"what": "albums"})).status == 409
    await away.choose("Whole", track=3, file="5.mp3")
    asked = await away.client.post(at, json={"what": "albums"})
    assert (asked.status, (await asked.json())["job"]["name"]["what"]) == (
        202,
        "1 album into the library",
    )
    await idle(away.client)
    assert (await away.client.post(at, json={"what": "albums"})).status == 409
    # One told to stay does.
    await away.ask("/say", files=["4.mp3"], to="stay")
    assert (await away.client.post(at, json={"what": "songs"})).status == 202
    await idle(away.client)
    assert brief(await away.row()) == {"rows": [], "ready": 1, "went": 5}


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
    of.keep_found(number, {**each, "changes": known})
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
        ({"rows": [{"key": "Whole", "mark": 1}]}, 409),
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
        ({"way": "x"}, 422),
        ({"files": ["3.mp3"], "to": ["albums"]}, 422),
        ({"files": ["3.mp3"], "to": ["albums", []]}, 422),
        ({"files": [[1]], "as": "left"}, 422),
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
    old: dict[str, Any] = {"albums": 3, "known": 5, "files": 6, "whole": 1, "unsure": 0}
    of.set_state(number, "review", {**found["detail"], "loose": old})
    assert brief(await away.row()) == SUMMARY
    # Release candidate 36 had rows, which said less of an album.
    now = (of.get(number) or {})["detail"]
    old = {**now["loose"], "by": now["loose"]["by"][1:], "piles": [{"key": "Whole"}]}
    of.set_state(number, "review", {**now, "loose": old})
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


async def test_a_mixed_folder_found_damaged_says_what_went_before(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path)
    assert (await away.ask(rows=[{"key": "Whole"}]))[0] == 202
    libraries = away.client.app[APPLY_KEY].libraries
    libraries.conn.execute(
        "UPDATE files SET wrong = ?, read_v = 99 WHERE library_id = ? AND name = '5.mp3'",
        ('{"kind": "damaged", "grade": 3}', away.source),
    )
    libraries.touched(away.source)
    answer = await away.client.get(f"/api/libraries/{away.source}/damage")
    [row] = (await answer.json())["rows"]
    assert (row["folder"], row["how"], row["went"]) == ("Many", "waits", 3)


async def test_an_album_in_library_that_lacks_tracks_changes_the_rows_of_a_folder_with_its_songs(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: Any
) -> None:
    """The library has a release of an album the folder holds songs of, and lacks tracks of it
    that the folder doesn't have either. Such songs are single songs; as the album comes, goes or
    is another, the rows are worked out again. They said 9 songs where the folder's screen
    listed 5."""
    away = await begun(aiohttp_client, tmp_path)
    book = away.client.app[SORT_KEY].book
    lacking: list[dict[str, Any]] = []
    monkeypatch.setattr(LooseBook, "_lacking", lambda *_: list(lacking))

    async def told() -> dict[str, Any]:
        # Something else came into the library: it is read again.
        other = away.new / "Other" / f"{len(list(away.new.rglob('*.mp3')))}.mp3"
        other.parent.mkdir(exist_ok=True)
        shutil.copyfile(away.old / "Many" / "5.mp3", other)
        await away.client.post(f"/api/libraries/{away.home}/scan", json={})
        await idle(away.client)
        said = brief(await away.row())
        songs = await away.open("loose")
        listed = len(songs["songs"]) + len(songs["look"])
        assert listed == said.get("ready", 0) + said.get("look", 0)
        return said

    assert await told() == SUMMARY
    album = {"title": "Whole", "artist": "Artist", "year": 2001, "tracks": 4, "discs": 1}
    elsewhere = [{"recording": "in no file of the folder", "track": 4, "disc": 1}]
    lacking[:] = [
        {**album, "folder": "A/Whole", "to": "A/Whole", "release": "release-Whole"}
        | {"missing": elsewhere}
    ]
    assert await told() == {"rows": [], "ready": 5, "look": 1}
    # An album of the library that has nothing to do with the folder changes nothing.
    number = (await away.row())["proposal"]
    was = book.proposals.get(number)
    lacking.append({**lacking[0], "folder": "B", "to": "B", "release": "another"})
    assert await told() == {"rows": [], "ready": 5, "look": 1}
    now = book.proposals.get(number)
    assert was is not None and now is not None and was["detail"]["loose"] == now["detail"]["loose"]
    lacking.clear()
    assert await told() == SUMMARY


async def test_a_row_that_was_not_worked_out_as_the_curator_stopped_is_after_it_starts(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: Any
) -> None:
    """What is said of a folder, and the versions read of an album, are kept first and its rows
    worked out after: stopped in between, the curator started with rows as they were before, and
    nothing told it so."""
    away = await begun(aiohttp_client, tmp_path)
    book = away.client.app[SORT_KEY].book
    number = (await away.row())["proposal"]
    library = book.libraries.found(away.source)
    assert library is not None

    def kept() -> Any:
        found = book.proposals.get(number)
        assert found is not None
        return found["detail"]["loose"], book.summed(found, fresh=True)

    def begins() -> None:
        """What a start leaves: nothing that was only in memory."""
        book._heard.clear()
        book._folders.clear()
        book._shelves.clear()
        book.keep_up(library)

    assert book.stale(library) == []
    with monkeypatch.context() as stopped:
        stopped.setattr(LooseBook, "refresh", lambda *_, **__: {})
        await away.ask("/say", files=["4.mp3"], to="stay")
        assert (await away.ask("/say", row="Whole", **{"as": "left"}))[0] == 200
        row, now = kept()
        assert (row["left"], now["left"]) == (0, 3) and book.stale(library) == [number]
    begins()
    row, now = kept()
    assert row == now and row["left"] == 3 and book.stale(library) == []
    with monkeypatch.context() as stopped:
        stopped.setattr(LooseBook, "refresh", lambda *_, **__: {})
        each = book.proposals.found(number)
        assert each is not None
        book.proposals.keep_found(number, {**each, "versions": {}})
        book._heard.clear()
        assert book.stale(library) == [number]
    begins()
    row, now = kept()
    assert row == now and book.stale(library) == []
