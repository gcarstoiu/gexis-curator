# SPDX-License-Identifier: GPL-3.0-or-later
"""Every album asked for of a mixed folder is copied, or says why not: what came of each group is
told by group and not by folder, and where the music goes is one folder for each album. Real
workers, a made-up MusicBrainz over HTTP (albums_for_tests)."""

import json
from collections.abc import Callable
from typing import Any

from albums_for_tests import (
    MB,
    Song,
    album,
    begin,
    ident,
    idle,
    in_library,
    job_says,
    press_all,
    rows,
    singles,
    tree,
)
from loose_for_tests import Away
from mediafile import MediaFile
from test_loose_rows_meanwhile import Held

from gexis_curator.apply import APPLY_KEY
from gexis_curator.damage import DAMAGE_KEY

FIRST = ("a", "First Light", "Ann Example", "2001", [f"Light {n}" for n in range(1, 5)])
WINDS = [f"Wind {n}" for n in range(1, 5)]


def two(mb: MB) -> list[Song]:
    """Two whole albums, and three single songs."""
    files = album(mb, *FIRST)
    return files + album(mb, "b", "Second Wind", "Bob Sample", "2005", WINDS) + singles(mb)


async def came_of(away: Away) -> dict[str, dict[str, Any]]:
    """What the folder's row says came of each group, by its title."""
    loose = (await away.row())["loose"]
    return {c["title"] or c["kind"]: c for c in loose["came"]}


async def faults(away: Away) -> dict[str, str]:
    found = away.client.app[APPLY_KEY].proposals.get((await away.row())["proposal"])
    assert found is not None
    return dict(found["detail"].get("faults") or {})


async def as_before(away: Away) -> None:
    """The folder as release candidate 37 identified it: the tracks of no release but those its
    songs were matched to were read, and what is written is looked up as it is."""
    service = away.client.app[APPLY_KEY]
    number = (await away.row())["proposal"]
    each = service.proposals.found(number)
    assert each is not None
    first = {a["first"] for a in each["albums"].values()}
    kept = {k: v for k, v in each.items() if k not in ("lists", "called")}
    kept["changes"] = {r: cs for r, cs in each["changes"].items() if r in first}
    service.proposals.keep_found(number, kept)
    service.book.refresh(number)


async def pressed(away: Away, folder: str | None = None) -> tuple[int, dict[str, Any]]:
    _n, status, said = await press_all(away, folder)
    assert status == 202, said
    return said["job"]["id"], said


async def test_each_group_is_told_by_what_went_of_it(aiohttp_client: Any, tmp_path: Any) -> None:
    mb = MB()
    away, _server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)})
    row = await away.row()
    with Held(away):
        n, status, said = await press_all(away)
        row = await away.row()
        job = said["job"]["id"]
    assert (n, status) == (2, 202)
    # While the job is still to write them, the row says which albums are on their way.
    assert {(g["title"], g["files"], g["job"]) for g in row["loose"]["going"]} == {
        ("First Light", 4, job),
        ("Second Wind", 4, job),
    }
    await idle(away.client)
    came = await came_of(away)
    assert {k: (c["asked"], c["went"], c["why"]) for k, c in came.items()} == {
        "First Light": (4, 4, None),
        "Second Wind": (4, 4, None),
    }
    assert came["First Light"]["to"] == "Ann Example/2001 - First Light"
    assert came["Second Wind"]["to"] == "Bob Sample/2005 - Second Wind"
    after = (await away.row())["loose"]
    assert after["going"] == []
    says = await job_says(away, job)
    assert says["units"][0]["written"] == 8
    result = away.client.app[APPLY_KEY].jobs.result(job, "Mixed")
    assert [(g["key"], g["asked"], g["went"]) for g in result["groups"]] == [
        (ident("g-a"), 4, 4),
        (ident("g-b"), 4, 4),
    ]


async def test_files_whose_names_are_taken_say_where(aiohttp_client: Any, tmp_path: Any) -> None:
    """Two tracks of the album are in the library already, as files of the same release."""
    mb = MB()
    songs = [(n, f"Wind {n}") for n in (1, 2)]
    there = in_library("Second Wind", "Bob Sample", "2005", songs, ("r-b", None, "g-b"))
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)}, there=there)
    await pressed(away)
    await idle(away.client)
    came = await came_of(away)
    wind = came["Second Wind"]
    assert (wind["asked"], wind["went"]) == (4, 2)
    assert wind["why"] == (
        "2 files stayed: files of these names are in Bob Sample/2005 - Second Wind already."
    )
    assert came["First Light"]["why"] is None
    # And the folder keeps it, for the group where it still is.
    assert (await faults(away)) == {ident("g-b"): wind["why"]}
    await server.close()


async def test_files_found_damaged_meanwhile_say_so(aiohttp_client: Any, tmp_path: Any) -> None:
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)})
    libraries = away.client.app[APPLY_KEY].libraries
    away.client.app[DAMAGE_KEY].choose_level(away.source, 2, "tracks")
    with Held(away):
        await press_all(away)
        wrong = json.dumps({"kind": "damaged", "grade": 2, "why": "x"})
        libraries.conn.execute(
            "UPDATE files SET wrong = ?, played = '2026-12-29'"
            " WHERE library_id = ? AND name LIKE 'b%'",
            (wrong, away.source),
        )
        libraries.touched(away.source, shape=False)
    await idle(away.client)
    came = await came_of(away)
    assert (came["First Light"]["went"], came["First Light"]["why"]) == (4, None)
    assert (came["Second Wind"]["went"], came["Second Wind"]["why"]) == (
        0,
        "4 files are damaged, and stayed.",
    )
    assert len(tree(away.new)) == 4
    await server.close()


async def test_single_songs_are_a_group_of_their_own(aiohttp_client: Any, tmp_path: Any) -> None:
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)})
    status, said = await away.ask(songs=["s1.mp3", "s2.mp3"], way="albums")
    assert status == 202, said
    came = (await away.row())["loose"]["came"]
    assert [(c["key"], c["kind"], c["title"], c["asked"], c["went"]) for c in came] == [
        ("loose", "songs", None, 2, 2)
    ]
    await server.close()


async def test_an_undo_takes_back_what_came_of_a_job(aiohttp_client: Any, tmp_path: Any) -> None:
    mb = MB()
    there = in_library("Second Wind", "Bob Sample", "2005", [(1, "Wind 1")], ("r-b", None, "g-b"))
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)}, there=there)
    job, _ = await pressed(away)
    await idle(away.client)
    assert (await came_of(away))["Second Wind"]["went"] == 3
    assert await faults(away)
    await away.undo(job)
    row = (await away.row())["loose"]
    assert row["came"] == []
    assert not await faults(away)
    assert [p["whole"] for p in row["piles"]] == [True, True]
    await server.close()


async def test_a_job_that_wrote_none_says_why_for_each(aiohttp_client: Any, tmp_path: Any) -> None:
    """Everything it was to write is there already: no group is left without a word."""
    mb = MB()
    full = [(n, f"Light {n}") for n in range(1, 5)]
    there: Callable[[Any], None] = in_library(
        "First Light", "Ann Example", "2001", full, ("r-a", None, "g-a")
    )
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)}, there=there)
    status, said = await away.ask(rows=[{"key": ident("g-a")}])
    assert status == 202, said
    came = await came_of(away)
    assert (came["First Light"]["asked"], came["First Light"]["went"]) == (4, 0)
    assert "4 files stayed" in came["First Light"]["why"]
    await server.close()


def harbour(mb: MB, same: bool) -> list[Song]:
    """An album, and a single of its title and year: their folders are asked for by one name."""
    files = album(mb, "a", "Harbour", "Ann Example", "2001", ["Harbour", "Ropes", "Salt", "Gulls"])
    other = (
        ["Harbour", "Ropes", "Salt", "Gulls"] if same else ["Harbour (edit)", "Tar", "Pier", "Fog"]
    )
    more = album(mb, "b", "Harbour", "Ann Example", "2001", other, kind="EP")
    for f in more:
        f.album = "Harbour EP"
    return files + more + singles(mb)


async def test_two_albums_whose_names_ask_for_one_folder_get_one_each(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    for same in (False, True):
        base = tmp_path / str(same)
        base.mkdir()
        mb = MB()
        away, server = await begin(aiohttp_client, base, mb, {"Mixed": harbour(mb, same)})
        await pressed(away)
        await idle(away.client)
        came = (await away.row())["loose"]["came"]
        assert [(c["asked"], c["went"], c["why"]) for c in came] == [(4, 4, None)] * 2
        folders = sorted({p.split("  ")[0].rsplit("/", 1)[0] for p in tree(away.new)})
        assert folders == ["Ann Example/2001 - Harbour", "Ann Example/2001 - Harbour (2)"]
        assert sorted(c["to"] for c in came) == folders
        assert len(tree(away.new)) == 8
        await server.close()


async def test_an_album_goes_beside_another_release_the_library_has_under_its_name(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    files = album(mb, *FIRST) + album(
        mb, "b", "Harbour", "Bob Sample", "2005", ["Harbour", "Ropes", "Salt", "Gulls"]
    )
    other = [(1, "Harbour"), (2, "Mist"), (3, "Fog"), (4, "Rain")]
    there = in_library("Harbour", "Bob Sample", "2005", other, ("r-z", "z", "g-z"))
    away, server = await begin(
        aiohttp_client, tmp_path, mb, {"Mixed": files + singles(mb)}, there=there
    )
    await pressed(away)
    await idle(away.client)
    came = await came_of(away)
    assert (came["Harbour"]["went"], came["Harbour"]["to"]) == (4, "Bob Sample/2005 - Harbour (2)")
    shelf = sorted(tree(away.new))
    # What was there is as it was, and nothing of the album is among it.
    assert [t for t in shelf if t.startswith("Bob Sample/2005 - Harbour/")] == [
        "Bob Sample/2005 - Harbour/01 Harbour.mp3  [Harbour | Harbour]",
        "Bob Sample/2005 - Harbour/02 Mist.mp3  [Harbour | Mist]",
        "Bob Sample/2005 - Harbour/03 Fog.mp3  [Harbour | Fog]",
        "Bob Sample/2005 - Harbour/04 Rain.mp3  [Harbour | Rain]",
    ]
    assert len([t for t in shelf if "Harbour (2)/" in t]) == 4
    await server.close()


async def test_an_album_of_a_name_the_library_has_without_a_release_stays(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    """Files that name no release may be another album of the name, or this one: it isn't mixed
    in, and it says so. In another case, too."""
    for folder in (None, "bob sample/2005 - second wind"):
        base = tmp_path / str(bool(folder))
        base.mkdir()
        mb = MB()
        winds = [(n, f"Wind {n}") for n in range(1, 5)]
        there = in_library("Second Wind", "Bob Sample", "2005", winds, folder=folder)
        away, server = await begin(aiohttp_client, base, mb, {"Mixed": two(mb)}, there=there)
        await pressed(away)
        await idle(away.client)
        came = await came_of(away)
        assert came["First Light"]["went"] == 4
        assert (came["Second Wind"]["asked"], came["Second Wind"]["went"]) == (4, 0)
        assert came["Second Wind"]["why"] == (
            "Bob Sample/2005 - Second Wind is in the library already, "
            "and isn’t known to be another album."
        )
        # Nothing of it was written: the other album's files are the only ones there.
        assert len(tree(away.new)) == 8
        assert len([t for t in tree(away.new) if "Second Wind" in t]) == 4
        await server.close()


async def test_an_undo_puts_back_albums_that_went_to_folders_beside_each_other(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": harbour(mb, True)})
    before = away.on_disk()
    job, _ = await pressed(away)
    await idle(away.client)
    assert len(tree(away.new)) == 8
    await away.undo(job)
    assert tree(away.new) == []
    assert not list(away.new.rglob("*"))
    row = (await away.row())["loose"]
    assert row["came"] == [] and row["going"] == []
    assert [(p["has"], p["of"], p["whole"]) for p in row["piles"]] == [(4, 4, True)] * 2
    assert away.on_disk() == before
    await server.close()


async def test_moved_albums_each_go_to_a_folder_of_their_own(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    away, server = await begin(
        aiohttp_client, tmp_path, mb, {"Mixed": harbour(mb, True)}, mode="move"
    )
    job, _ = await pressed(away)
    await idle(away.client)
    came = (await away.row())["loose"]["came"]
    assert sorted(c["to"] for c in came) == [
        "Ann Example/2001 - Harbour",
        "Ann Example/2001 - Harbour (2)",
    ]
    assert len(tree(away.new)) == 8
    # Moved: what is left of the folder is the three single songs.
    assert sorted(p.name for p in (away.old / "Mixed").glob("*.mp3")) == [
        "s1.mp3",
        "s2.mp3",
        "s3.mp3",
    ]
    await away.undo(job)
    assert tree(away.new) == []
    assert len(list((away.old / "Mixed").glob("*.mp3"))) == 11
    await server.close()


def merged(mb: MB, all_of_them: bool, bonus: bool = False) -> list[Song]:
    """Second Wind on a release whose recordings are the merged ones: none of its files is on a
    track of it by what it was heard as, nor by a title (the files call them Track 01 ...)."""
    files = album(mb, *FIRST)
    first = [(f"b{n}", t) for n, t in enumerate(WINDS, 1)]
    longer = [("b5", "Bonus"), ("b7", "Extra")] if bonus else [("b5", "Bonus")]
    mb.add("r-b1", "g-b", "Second Wind", "Bob Sample", "2005", [*first, *longer])
    ids = {f"b{n}": f"new-b{n}" for n in range(1, 5 if all_of_them else 3)}
    mb.add(
        "r-b2",
        "g-b",
        "Second Wind",
        "Bob Sample",
        "2008",
        [*first, *([("b6", "More")] if bonus else [])],
        listed_as=ids,
    )
    files += [
        Song(f"b{n}.mp3", f"b{n}", f"Track {n:02d}", "Second Wind", "Bob Sample")
        for n in range(1, 5)
    ]
    return files + singles(mb)


async def test_a_group_whose_files_turn_out_to_be_on_no_track_isnt_written_at_all(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    text = "Not all of its files are on the release after all. Open it to see which."
    for all_of_them in (True, False):
        base = tmp_path / str(all_of_them)
        base.mkdir()
        mb = MB()
        away, server = await begin(aiohttp_client, base, mb, {"Mixed": merged(mb, all_of_them)})
        await as_before(away)
        await pressed(away)
        await idle(away.client)
        came = await came_of(away)
        assert came["First Light"]["went"] == 4
        assert (came["Second Wind"]["asked"], came["Second Wind"]["went"]) == (4, 0)
        assert came["Second Wind"]["why"] == text
        assert not [t for t in tree(away.new) if "Second Wind" in t]
        assert (await faults(away))[ident("g-b")] == text
        await server.close()


async def test_files_that_fit_no_track_of_a_group_not_whole_stay_and_say_so(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": merged(mb, False, True)})
    await as_before(away)
    status, said = await away.ask(rows=[{"key": ident("g-b")}])
    assert status == 202, said
    wind = (await came_of(away))["Second Wind"]
    assert wind["asked"] == 4
    assert wind["went"] == 2
    assert wind["why"] == "2 files are on no track of the release, and stayed."
    await server.close()


async def test_two_files_heard_as_one_recording_each_get_a_track(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    """AcoustID gives a file two recordings, both on the album; the release written has them in
    another order than the one the songs were matched to."""
    for opened in (False, True):
        base = tmp_path / str(opened)
        base.mkdir()
        mb = MB()
        files = album(mb, *FIRST)
        t = {f"b{n}": f"Wind {n}" for n in range(1, 5)}
        mb.add(
            "r-b1",
            "g-b",
            "Second Wind",
            "Bob Sample",
            "2005",
            [(k, t[k]) for k in ("b1", "b2", "b3", "b4")] + [("b5", "Bonus")],
        )
        mb.add(
            "r-b2",
            "g-b",
            "Second Wind",
            "Bob Sample",
            "2008",
            [(k, t[k]) for k in ("b4", "b2", "b3", "b1")],
        )
        files += [
            Song(f"b{n}.mp3", f"b{n}", f"Wind {n}", "Second Wind", "Bob Sample")
            for n in range(1, 5)
        ]
        away, server = await begin(aiohttp_client, base, mb, {"Mixed": files + singles(mb)})
        store, number = away.client.app[APPLY_KEY].proposals, (await away.row())["proposal"]
        each = store.found(number)
        assert each is not None
        each["files"]["b1.mp3"]["recordings"] = [ident("b1"), ident("b4")]
        store.keep_found(number, each)
        await as_before(away)
        away.client.app[APPLY_KEY].book.refresh(number)
        if opened:
            await away.open(ident("g-b"))
        status, said = await away.ask(rows=[{"key": ident("g-b")}])
        assert status == 202, said
        came = (await came_of(away))["Second Wind"]
        assert (came["asked"], came["went"], came["why"]) == (4, 4, None)
        titles = sorted(t.split("[")[1] for t in tree(away.new) if "Second Wind" in t)
        assert titles == [f"Second Wind | Wind {n}]" for n in range(1, 5)]
        await server.close()


async def test_copy_all_takes_an_album_complete_in_two_folders_from_one_only(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    first = album(mb, *FIRST)
    b = album(mb, "b", "Second Wind", "Bob Sample", "2005", WINDS)
    c = album(mb, "c", "Third Rail", "Cy Test", "2007", [f"Rail {n}" for n in range(1, 5)])
    s = singles(mb)
    away, server = await begin(
        aiohttp_client, tmp_path, mb, {"One": first + b + s, "Two": first + c + s}
    )
    store = away.client.app[APPLY_KEY].proposals
    with Held(away):
        answer = await away.client.post(
            f"/api/libraries/{away.source}/sort", json={"what": "albums"}
        )
        assert answer.status == 202, await answer.text()
        by_folder = {r["folder"]: r for r in await rows(away)}
    faulty = {
        f: (store.get(r["proposal"]) or {})["detail"].get("faults") or {}
        for f, r in by_folder.items()
    }
    # One of them keeps its album, the other is told where it goes from; its other album goes.
    [(other, said)] = [(f, v) for f, v in faulty.items() if v]
    one = "One" if other == "Two" else "Two"
    assert said == {ident("g-a"): f"The same album goes from {one}."}
    assert {g["title"] for g in by_folder[other]["loose"]["going"]} == {
        "Second Wind" if other == "One" else "Third Rail"
    }
    await idle(away.client)
    titles = sorted(t.split("[")[1] for t in tree(away.new))
    assert len(titles) == 12 and titles.count("First Light | Light 1]") == 1
    await server.close()


async def test_the_tracks_a_look_up_read_are_kept_with_what_was_found(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": merged(mb, True)})
    await as_before(away)
    await pressed(away)
    await idle(away.client)
    each = away.client.app[APPLY_KEY].proposals.found((await away.row())["proposal"]) or {}
    # The release asked about, which no one had read before.
    lists = each["lists"]
    assert set(lists) == {ident("r-b2")}
    assert [(t["disc"], t["track"], t["title"]) for t in lists[ident("r-b2")]] == [
        (1, n, f"Wind {n}") for n in range(1, 5)
    ]
    assert set(lists[ident("r-b2")][0]) == {
        "disc",
        "track",
        "title",
        "artist",
        "recording",
        "length",
    }
    await server.close()


async def jobs_said(away: Away, job: int) -> dict[str, Any]:
    listed = (await (await away.client.get("/api/jobs")).json())["jobs"]
    return next(j for j in listed if j["id"] == job)


async def test_a_job_counts_the_albums_it_was_asked_for_and_not_the_folders(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    songs = [(n, f"Wind {n}") for n in (1, 2)]
    there = in_library("Second Wind", "Bob Sample", "2005", songs, ("r-b", None, "g-b"))
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)}, there=there)
    job, _ = await pressed(away)
    await idle(away.client)
    said = await jobs_said(away, job)
    # Two albums asked for, one of them in part; the folder is one unit.
    assert said["name"] == {"act": "Copy", "what": "2 albums into the library"}
    assert said["came"] == {"albums": 2, "part": 1, "not": 0, "songs": 0}
    assert said["outcomes"] == {"applied": 1}
    answer = await (await away.client.get(f"/api/jobs/{job}/came")).json()
    assert (answer["written"], answer["part"], answer["failed"]) == (2, 1, 0)
    [why] = answer["whys"]
    assert (why["kind"], why["n"], why["names"]) == ("part", 1, ["Second Wind"])
    assert why["why"].startswith("2 files stayed: files of these names are in ")
    await server.close()


async def test_albums_none_of_which_went_are_counted_apart(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    full = [(n, f"Light {n}") for n in range(1, 5)]
    there = in_library("First Light", "Ann Example", "2001", full, ("r-a", None, "g-a"))
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)}, there=there)
    job, _ = await pressed(away)
    await idle(away.client)
    said = await jobs_said(away, job)
    assert said["came"] == {"albums": 1, "part": 0, "not": 1, "songs": 0}
    answer = await (await away.client.get(f"/api/jobs/{job}/came")).json()
    assert (answer["written"], answer["failed"]) == (1, 1)
    assert [(w["kind"], w["names"]) for w in answer["whys"]] == [("none", ["First Light"])]
    await server.close()


async def test_single_songs_are_counted_as_songs_and_a_job_of_an_earlier_version_as_before(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)})
    status, said = await away.ask(songs=["s1.mp3", "s2.mp3"], way="albums")
    assert status == 202, said
    job = said["job"]["id"]
    assert (await jobs_said(away, job))["came"] == {"albums": 0, "part": 0, "not": 0, "songs": 2}
    # What an earlier version kept has no groups: it is said by folder, as it was.
    conn = away.client.app[APPLY_KEY].jobs.conn
    conn.execute(
        "UPDATE units SET result = json_remove(result, '$.groups') WHERE job_id = ?", (job,)
    )
    away.client.app[APPLY_KEY].jobs._ended.clear()
    assert "came" not in await jobs_said(away, job)
    answer = await (await away.client.get(f"/api/jobs/{job}/came")).json()
    assert (answer["written"], "part" in answer) == (1, False)
    await server.close()


async def test_an_album_suggested_as_another_release_than_its_songs_were_matched_to(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    """Its tracks, and what it changes, are read while identifying: a copy needs nothing more, and
    the files called as its tracks go with it."""
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": merged(mb, True)})
    asked = len(mb.asked)
    await pressed(away)
    await idle(away.client)
    came = await came_of(away)
    assert [(c["asked"], c["went"], c["why"]) for c in came.values()] == [(4, 4, None)] * 2
    assert sorted(t.split("[")[1] for t in tree(away.new) if "Second Wind" in t) == [
        f"Second Wind | Wind {n}]" for n in range(1, 5)
    ]
    assert len(mb.asked) == asked
    await server.close()


async def test_an_undo_of_one_album_leaves_what_came_of_the_others(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)})
    job, _ = await pressed(away)
    await idle(away.client)
    before = await came_of(away)
    of = {"library": away.home, "folder": before["First Light"]["to"]}
    asked = await away.client.post(f"/api/jobs/{job}/undo", json={"folder": "Mixed", "album": of})
    assert asked.status == 202, await asked.text()
    await idle(away.client)
    after = await came_of(away)
    assert after == {"Second Wind": before["Second Wind"]}
    assert {p["title"] for p in (await away.row())["loose"]["piles"]} == {"First Light"}
    assert {t.split("[")[1].split(" | ")[0] for t in tree(away.new)} == {"Second Wind"}
    # What is left of the job goes back as one, as its message and Jobs have it.
    await away.undo(job)
    assert (await came_of(away), tree(away.new)) == ({}, [])
    await server.close()


async def same_album_from_two_folders(
    aiohttp_client: Any, tmp_path: Any, order: tuple[str, str], mode: str
) -> tuple[Any, Any]:
    """One album, in the files of two mixed folders, the second in another format by its names,
    both asked for before either is written."""
    mb = MB()
    first = album(mb, *FIRST)
    b = album(mb, "b", "Second Wind", "Bob Sample", "2005", WINDS)
    c = album(mb, "c", "Third Rail", "Cy Test", "2007", [f"Rail {n}" for n in range(1, 5)])
    s = singles(mb)
    again = [
        Song(s.name.replace(".mp3", ".flac"), s.rec, s.title, s.album, s.artist) for s in first
    ]
    away, server = await begin(
        aiohttp_client, tmp_path, mb, {"One": first + b + s, "Two": again + c + s}, mode
    )
    found = {r["folder"]: r for r in await rows(away)}
    with Held(away):
        for folder in order:
            row = found[folder]
            whole = [p for p in row["loose"]["piles"] if p["whole"] and p["title"] == "First Light"]
            body = {"rows": [{"key": p["key"], "mark": p["mark"]} for p in whole]}
            answer = await away.client.post(f"/api/proposals/{row['proposal']}/sort", json=body)
            assert answer.status == 202, await answer.text()
    await idle(away.client)
    return away, server


async def test_the_same_album_from_two_folders_goes_in_once(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    for n, (order, mode) in enumerate(
        [(("One", "Two"), "copy"), (("Two", "One"), "copy"), (("One", "Two"), "move")]
    ):
        base = tmp_path / str(n)
        base.mkdir()
        away, server = await same_album_from_two_folders(aiohttp_client, base, order, mode)
        shelf = sorted(p.relative_to(away.new).as_posix() for p in away.new.rglob("*.*"))
        light = [t for t in shelf if t.startswith("Ann Example/2001 - First Light/")]
        # Four tracks, each once, whatever the format of the files it came from.
        assert len(light) == 4, light
        assert len({t.split("/")[-1][:2] for t in light}) == 4
        await server.close()


async def test_a_track_is_not_written_where_the_library_has_it_by_another_name(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    """Two tracks of the album are there under other names; the others go in."""
    mb = MB()
    songs = [(1, "Opening"), (2, "Middle")]
    there = in_library("First Light", "Ann Example", "2001", songs, ("r-a", None, "g-a"))
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)}, there=there)
    await pressed(away)
    await idle(away.client)
    came = await came_of(away)
    light = came["First Light"]
    assert (light["asked"], light["went"]) == (4, 2)
    assert light["why"] == (
        "2 files stayed: these tracks are in Ann Example/2001 - First Light already."
    )
    shelf = sorted(t.split("  ")[0] for t in tree(away.new) if "First Light/" in t)
    assert shelf == [
        "Ann Example/2001 - First Light/01 Opening.mp3",
        "Ann Example/2001 - First Light/02 Middle.mp3",
        "Ann Example/2001 - First Light/03 Light 3.mp3",
        "Ann Example/2001 - First Light/04 Light 4.mp3",
    ]
    await server.close()


async def test_single_songs_go_beside_another_release_the_library_has_under_its_name(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    """Songs that go each into an album of its own are told apart as albums are."""
    mb = MB()
    other = [(1, "Elsewhere"), (2, "Mist")]
    there = in_library("Other 1", "Artist 1", "2010", other, ("r-z", "z", "g-z"))
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)}, there=there)
    status, said = await away.ask(songs=["s1.mp3", "s2.mp3"], way="albums")
    assert status == 202, said
    await idle(away.client)
    shelf = sorted(t.split("  ")[0] for t in tree(away.new))
    assert [t for t in shelf if ("Other 1" in t and "Elsewhere" in t) or "Mist" in t] == [
        "Artist 1/2010 - Other 1/01 Elsewhere.mp3",
        "Artist 1/2010 - Other 1/02 Mist.mp3",
    ]
    assert any(t.startswith("Artist 1/2010 - Other 1 (2)/") for t in shelf), shelf
    await server.close()


async def test_a_song_of_the_release_the_library_has_joins_it_track_by_track(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    there = in_library("Other 1", "Artist 1", "2010", [(1, "Song 1")], ("r-s1", "s1", "g-s1"))
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)}, there=there)
    status, said = await away.ask(songs=["s1.mp3", "s2.mp3"], way="albums")
    assert status == 202, said
    await idle(away.client)
    shelf = sorted(t.split("  ")[0] for t in tree(away.new))
    assert [t for t in shelf if "Other 1/" in t] == ["Artist 1/2010 - Other 1/01 Song 1.mp3"]
    await server.close()


async def test_one_song_in_two_formats_is_one_song_in_a_shared_folder(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    first = two(mb)
    again = [
        Song(s.name.replace(".mp3", ".flac"), s.rec, s.title, s.album, s.artist) for s in first
    ]
    away, server = await begin(aiohttp_client, tmp_path, mb, {"One": first, "Two": again})
    found = {r["folder"]: r for r in await rows(away)}
    with Held(away):
        for folder, ending in (("One", "mp3"), ("Two", "flac")):
            body = {"songs": [f"s{n}.{ending}" for n in (1, 2)], "way": "artist"}
            answer = await away.client.post(
                f"/api/proposals/{found[folder]['proposal']}/sort", json=body
            )
            assert answer.status == 202, await answer.text()
    await idle(away.client)
    written = [
        MediaFile(str(p)).title
        for p in away.new.rglob("*")
        if p.is_file() and p.suffix in (".mp3", ".flac")
    ]
    assert sorted(t for t in written if t in ("Song 1", "Song 2")) == ["Song 1", "Song 2"]
    await server.close()


async def test_two_songs_of_one_title_by_two_artists_are_two_in_a_collection(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    songs = []
    for n, who in ((1, "Ann Example"), (2, "Cy Test")):
        mb.add(f"r-h{n}", f"g-h{n}", f"Away {n}", who, "2010", [(f"h{n}", "Home")])
        songs.append(Song(f"home {n}.mp3", f"h{n}", "Home", f"Away {n}", who))
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb) + songs})
    names = [s.name for s in songs]
    status, said = await away.ask(songs=names, way="together")
    assert status == 202, said
    await idle(away.client)
    came = (await came_of(away))["songs"]
    assert (came["asked"], came["went"], came["why"]) == (2, 2, None)
    assert {p.name for p in away.new.rglob("home *.mp3")} == set(names)
    await server.close()


async def test_a_file_that_is_gone_stops_its_own_group_only(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)})
    with Held(away):
        await press_all(away)
        gone = sorted((away.old / "Mixed").glob("b*"))[0]
        gone.unlink()
    await idle(away.client)
    came = await came_of(away)
    assert (came["First Light"]["went"], came["First Light"]["why"]) == (4, None)
    assert (came["Second Wind"]["went"], came["Second Wind"]["why"]) == (
        0,
        f"{gone.name} is gone since the folder was identified.",
    )
    assert len(tree(away.new)) == 4
    await server.close()


async def test_a_deleted_file_isnt_counted_after_identifying_again(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)})
    assert (await away.row())["files"] == 11
    sorted((away.old / "Mixed").glob("b*"))[0].unlink()
    await away.client.post(f"/api/libraries/{away.source}/scan", json={})
    await idle(away.client)
    # Nor before that, once the folder was read again.
    piles = {p["title"]: p["has"] for p in (await away.row())["loose"]["piles"]}
    assert piles == {"First Light": 4, "Second Wind": 3}
    await away.client.post(f"/api/libraries/{away.source}/match", json={"folders": ["Mixed"]})
    await idle(away.client)
    row = await away.row()
    piles = {p["title"]: (p["has"], p["files"]) for p in row["loose"]["piles"]}
    assert (row["files"], piles["Second Wind"]) == (10, (3, 3))
    await server.close()


async def test_why_a_twin_stays_holds_only_while_the_other_goes(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    first = album(mb, *FIRST)
    b = album(mb, "b", "Second Wind", "Bob Sample", "2005", WINDS)
    c = album(mb, "c", "Third Rail", "Cy Test", "2007", [f"Rail {n}" for n in range(1, 5)])
    s = singles(mb)
    away, server = await begin(
        aiohttp_client, tmp_path, mb, {"One": first + b + s, "Two": first + c + s}
    )

    def said(shown: list[dict[str, Any]]) -> dict[str, str]:
        return {
            f"{r['folder']}/{p['title']}": p["fault"]
            for r in shown
            for p in (r["loose"] or {}).get("piles") or []
            if p["fault"]
        }

    with Held(away):
        answer = await away.client.post(
            f"/api/libraries/{away.source}/sort", json={"what": "albums"}
        )
        assert answer.status == 202, await answer.text()
        job = (await answer.json())["job"]["id"]
        # While it is on its way, the other folder says where the same album goes from.
        [(where, why)] = said(await rows(away)).items()
    assert (where.endswith("/First Light"), why.startswith("The same album goes from ")) == (
        True,
        True,
    )
    await idle(away.client)
    assert said(await rows(away)) == {}
    # Put back, it goes from no folder any more: the album is there again, and says nothing.
    await away.undo(job)
    after = await rows(away)
    assert any(p["title"] == "First Light" for r in after for p in r["loose"]["piles"])
    assert said(after) == {}
    await server.close()


async def test_an_album_copied_in_part_is_offered_the_tracks_it_misses(
    aiohttp_client: Any, tmp_path: Any
) -> None:
    mb = MB()
    first = album(mb, *FIRST)
    b = album(mb, "b", "Second Wind", "Bob Sample", "2005", WINDS)
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": first[:3] + b + singles(mb)})
    status, said = await away.ask(rows=[{"key": ident("g-a")}])
    assert status == 202, said
    await idle(away.client)
    service = away.client.app[APPLY_KEY]
    kept = service.proposals.find(away.home, "Ann Example/2001 - First Light")
    assert kept is not None
    [shown] = kept["candidates"]
    assert shown["missing_tracks"] == 1
    assert [(t["disc"], t["track"], t["title"]) for t in shown["missing"]] == [(1, 4, "Light 4")]
    assert shown["missing"][0]["recording"] == ident("a4")
    assert shown["missing"][0]["length"] is not None
    # So that what Library says it lacks finds them, and the song that turns up goes into it.
    library = service.libraries.found(away.source)
    assert library is not None
    lacking = service.book._there(library, True).lacking
    assert [(a["to"], [t["title"] for t in a["missing"]]) for a in lacking] == [
        ("Ann Example/2001 - First Light", ["Light 4"])
    ]
    await server.close()
