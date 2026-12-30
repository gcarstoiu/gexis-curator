# SPDX-License-Identifier: GPL-3.0-or-later
"""The groups of a mixed folder's files (decisions 0129 and 0130)."""

import random
from typing import Any

from test_loose_tracks import HITS, compiled, edition, looked_at, release

from gexis_curator.choosing import there
from gexis_curator.loose import Limits
from gexis_curator.piles import (
    ALBUM,
    ASK,
    OWN,
    Pile,
    Piles,
    could_be,
    piled,
    rows_of,
    said_since,
    summed,
    their_own,
)


def rows(found: dict[str, Any], **more: Any) -> Piles:
    asked = {"says": {}, "shelf": {}, "sound": {}, **more}
    names = asked.pop("names", there(found))
    return piled(found, asked.pop("limits", Limits()), names, **asked)


def said(piles: Piles) -> list[tuple[str, str, int]]:
    return [(p.key, p.kind, len(p.files)) for p in piles.rows]


def album(of: int, there_are: int, key: str = "g-one") -> dict[str, Any]:
    """So many songs of an album of its own."""
    one = {**edition("r-one", of, "2003")}
    one["release-group"] = {**one["release-group"], "id": key}
    on = {f"rec{n}": [one] for n in range(there_are)}
    return looked_at({f"{n:02}.mp3": {"recordings": [f"rec{n}"]} for n in range(there_are)}, on)


def also(found: dict[str, Any], name: str, *recordings: str) -> None:
    """Another file, by its recordings, on the album all are on."""
    [key] = found["albums"]
    found["files"][name] = {**next(iter(found["files"].values())), "recordings": list(recordings)}
    for row in found["albums"][key]["releases"].values():
        row["files"].append(name)


def test_an_album_has_never_more_songs_than_tracks() -> None:
    """22 of 18 (findings on rc.35): second files of four songs, for which AcoustID named
    another recording as well, or one before the other."""
    found = album(18, 18)
    for n in (0, 1):
        also(found, f"{n:02} (1).flac", f"rec{n}", f"other{n}")
        also(found, f"{n + 2:02} (1).flac", f"other{n + 2}", f"rec{n + 2}")
    [pile] = rows(found).rows
    assert (len(pile.files), len(pile.twice), len(pile.songs)) == (18, 4, 18)
    [row] = summed(found, rows(found))["piles"]
    assert (row["has"], row["of"], row["files"], row["twice"]) == (18, 18, 22, 4)
    # Every track is there, and what is left over is a second file: nothing to ask.
    assert row["whole"]
    assert could_be(found, pile, [], {})[0]["has"] == 22


def test_of_two_files_of_a_song_the_better_goes() -> None:
    found = album(4, 4)
    also(found, "00 (1).flac", "rec0")
    also(found, "a longer name.mp3", "rec1")
    also(found, "3.mp3", "rec3")
    lossless, lossy = (True, 16, 44100, 900), (True, 0, 44100, 320)
    sound = dict.fromkeys(found["files"], lossy) | {
        "00 (1).flac": lossless,
        # Better, but it doesn't play.
        "a longer name.mp3": (False, 24, 96000, 900),
    }
    [pile] = rows(found, sound=sound).rows
    assert pile.files == ["00 (1).flac", "01.mp3", "02.mp3", "3.mp3"]
    assert pile.twice == {"00.mp3": "00 (1).flac", "a longer name.mp3": "01.mp3", "03.mp3": "3.mp3"}


def test_two_tracks_with_one_recording_in_common_are_two_songs() -> None:
    """The release says which track each file is: a live take that AcoustID also gives for the
    studio's song isn't a second file of it."""
    found = album(4, 2)
    also(found, "live.mp3", "rec1", "live")
    changes = [(1, "00.mp3"), (2, "01.mp3"), (4, "live.mp3")]
    found["changes"]["r-one"] = [{"file": f, "names": {"disc": 1, "track": n}} for n, f in changes]
    [pile] = rows(found).rows
    assert (len(pile.files), pile.twice) == (3, {})
    # And two on one track are one song, whatever they were heard as.
    also(found, "again.mp3", "something else")
    found["changes"]["r-one"].append({"file": "again.mp3", "names": {"disc": 1, "track": 4}})
    [pile] = rows(found).rows
    assert (len(pile.files), pile.twice) == (3, {"again.mp3": "live.mp3"})


def test_less_than_half_of_an_album_is_asked_about() -> None:
    assert said(rows(album(12, 6))) == [("g-one", ALBUM, 6)]
    assert said(rows(album(12, 5))) == [("g-one", ASK, 5)]
    assert said(rows(album(12, 5), limits=Limits(share=0.25))) == [("g-one", ALBUM, 5)]
    few = rows(album(12, 2))
    assert (few.rows, list(few.ready), few.to_do) == ([], ["00.mp3", "01.mp3"], 1)
    # What the user says is no album is none.
    apart = rows(album(12, 6), says={"loose": ["g-one"]})
    assert (apart.rows, len(apart.ready)) == ([], 6)


def test_a_compilation_is_asked_about_unless_its_songs_name_it() -> None:
    assert said(rows(compiled(5))) == [("g-hits", ASK, 5)]
    assert said(rows(compiled(5, album="Best of"))) == [("g-hits", ALBUM, 5)]
    # Its songs are from their own albums, the user says; or their tags do.
    none = rows(compiled(5), says={"loose": ["g-hits"]})
    assert (none.rows, none.ready["3.mp3"]) == ([], "g3")
    named = compiled(5)
    named["files"]["2.mp3"]["said"] = True
    assert (rows(named).rows, len(rows(named).ready)) == ([], 5)


def test_what_the_library_has_is_not_to_do() -> None:
    found = album(12, 8)
    # The library has five songs of the album: three more of it are asked about.
    shelf = {f"rec{n}": {"g-one"} for n in range(5)}
    piles = rows(found, shelf=shelf)
    assert (said(piles), len(piles.already)) == ([("g-one", ASK, 3)], 5)
    # All of them: nothing.
    piles = rows(found, shelf={f"rec{n}": {"g-one"} for n in range(8)})
    assert (piles.rows, piles.to_do, len(piles.already)) == ([], 0, 8)
    # On a compilation there, a song is no less of this album; a single one is there.
    others = {f"rec{n}": {"g-hits"} for n in range(8)}
    assert said(rows(found, shelf=others)) == [("g-one", ALBUM, 8)]
    assert rows(album(12, 2), shelf=others).already == ["00.mp3", "01.mp3"]


def test_tracks_an_album_in_library_misses_are_a_row_of_theirs() -> None:
    found = album(12, 8)
    shelf = {f"rec{n}": {"g-one"} for n in range(6)}
    missing = [{"recording": "rec7", "track": 8, "disc": 1}]
    lacks = [{"folder": "Duo/One", "release": "r-one", "title": "One", "missing": missing}]
    piles = rows(found, shelf=shelf, lacking=lacks)
    assert said(piles) == [("home:Duo/One", "home", 1)]
    # The other one is on no track of what the library has.
    assert list(piles.ready) == ["06.mp3"]


def test_what_an_album_lacks_is_the_users_to_change_too() -> None:
    found = album(12, 1)
    lacks = {"folder": "Duo/One", "release": "elsewhere", "title": "One", "artist": "Duo"}
    lacks["missing"] = [{"recording": "rec0", "track": 1, "disc": 1}]  # type: ignore[assignment]
    # A single song, the user says: it isn't offered to that album again.
    piles = rows(found, lacking=[lacks], says={"single": ["00.mp3"]})
    assert (piles.rows, list(piles.ready)) == ([], ["00.mp3"])
    # From its own album; and another file for that album meanwhile is a group of its own.
    also(found, "more.mp3", "rec5")
    lacks["missing"].append({"recording": "rec5", "track": 6, "disc": 1})  # type: ignore[attr-defined]
    claim = {"files": ["00.mp3"], "album": OWN, "home": {"title": "One"}}
    piles = rows(found, lacking=[lacks], says={"groups": {"home:Duo/One": claim}})
    assert [(p.key, p.kind) for p in piles.rows] == [
        ("home:Duo/One", OWN),
        ("home:Duo/One:more", "home"),
    ]
    assert summed(found, piles)["piles"][0]["title"] == "One"


def test_the_better_file_of_a_missing_track_goes_and_the_other_stays() -> None:
    found = album(12, 1)
    also(found, "00 (1).mp3", "rec0")
    good, bad = (True, 16, 44100, 900), (False, 0, 44100, 64)
    # Whether the album's release is the folder's own or another.
    for release_of_it in ("r-one", "elsewhere"):
        lacks = {"folder": "Duo/One", "release": release_of_it, "title": "One"}
        lacks["missing"] = [{"recording": "rec0", "track": 1, "disc": 1}]  # type: ignore[assignment]
        for best, other in (("00.mp3", "00 (1).mp3"), ("00 (1).mp3", "00.mp3")):
            of = rows(found, lacking=[lacks], sound={best: good, other: bad})
            assert (said(of), of.rows[0].files) == ([("home:Duo/One", "home", 1)], [best])
            assert (of.rows[0].twice, of.ready) == ({other: best}, {})


def test_another_file_of_a_song_that_went_elsewhere_is_still_the_albums() -> None:
    """Of an album's song, a second file named after a compilation went as a single track."""
    one = [release("r-one", "g-one", "One", tracks=4)]
    hits = release("r-hits", "g-hits", "Hits", second=("Compilation",), tracks=20)
    on = {f"rec{n}": [*one, *([hits] if n == 0 else [])] for n in range(4)}
    files = {f"{n}.mp3": {"recordings": [f"rec{n}"], "album": "One"} for n in range(4)}
    files["again.mp3"] = {"recordings": ["rec0"], "album": "Hits"}
    found = looked_at(files, on)
    own = [f"{n}.mp3" for n in range(4)]
    after = rows(found, names=own, done={"again.mp3": ""})
    assert (said(after), after.twice) == ([("g-one", ALBUM, 4)], {})
    # Gone as part of that album, the song is there.
    after = rows(found, names=own, done={"again.mp3": "g-one"})
    assert (said(after), after.twice) == ([("g-one", ALBUM, 3)], {"0.mp3": "again.mp3"})


def test_a_song_that_fits_no_track_is_to_look_at() -> None:
    """Its release has its recording, and yet none of its tracks is it: it can't go as that."""
    found = album(12, 4)
    changes = [{"file": f"{n:02}.mp3", "names": {"disc": 1, "track": n + 1}} for n in range(3)]
    found |= {"changes": {"r-one": changes}, "none": {"r-one": ["03.mp3"]}}
    # The rest of the album went.
    alone = rows(found, names=["03.mp3"], done=dict.fromkeys(["00.mp3", "01.mp3", "02.mp3"], ""))
    assert (alone.look, alone.stray, alone.ready, alone.rows) == (["03.mp3"], ["03.mp3"], {}, [])


def test_what_went_takes_its_second_files_with_it() -> None:
    found = album(12, 8)
    also(found, "00 (1).mp3", "rec0", "more")
    left = [n for n in there(found) if n != "00.mp3"]
    piles = rows(found, names=left, done={"00.mp3": None})
    assert (said(piles), piles.twice) == ([("g-one", ALBUM, 7)], {"00 (1).mp3": "00.mp3"})


def test_what_the_user_says_of_a_file() -> None:
    found = compiled(3)
    found["files"]["0.mp3"]["score"] = found["files"]["1.mp3"]["score"] = 0.6
    found["unknown"] = ["x.mp3", "y.mp3"]
    piles = rows(found)
    assert (list(piles.ready), piles.look) == (["2.mp3"], ["0.mp3", "1.mp3", "x.mp3", "y.mp3"])
    says = {"right": ["0.mp3"], "asis": ["1.mp3", "x.mp3"], "left": ["y.mp3"]}
    piles = rows(found, says=says)
    assert (sorted(piles.ready), piles.asis, piles.look, piles.left) == (
        ["0.mp3", "2.mp3"],
        ["1.mp3", "x.mp3"],
        [],
        ["y.mp3"],
    )
    assert said(rows(found, says={"together": True})) == [("kept", "kept", 5)]


def two_versions(songs: int = 5) -> dict[str, Any]:
    """An album of four tracks, and of six; so many of these are there."""
    first = edition("r-first", 4, "2003")
    longer = edition("r-longer", 6, "2004", disambiguation="longer")
    on = {f"rec{n}": [longer, *([first] if n < 4 else [])] for n in range(songs)}
    return looked_at({f"{n}.mp3": {"recordings": [f"rec{n}"]} for n in range(songs)}, on)


def test_the_release_with_the_most_of_them_is_suggested() -> None:
    [pile] = rows(two_versions()).rows
    assert (pile.release, len(pile.files), pile.rest) == ("r-longer", 5, [])
    # As the other, one of them is on none of its tracks, and is said to be.
    claim = {"files": [f"{n}.mp3" for n in range(5)], "release": "r-first"}
    [pile] = rows(two_versions(), says={"groups": {"g-one": claim}}).rows
    assert (pile.release, len(pile.files), pile.rest) == ("r-first", 4, ["4.mp3"])
    assert not pile.whole(two_versions())
    # Gone as that, the fifth is a single song.
    went = dict.fromkeys(claim["files"][:4], "g-one")
    after = rows(two_versions(), names=["4.mp3"], done=went, after=["4.mp3"])
    assert (after.rows, list(after.ready)) == ([], ["4.mp3"])


def test_what_the_user_changed_keeps_its_files() -> None:
    """Whatever else is found or copied meanwhile; and no file is in two groups."""
    found = compiled(5)
    mine = ["0.mp3", "1.mp3", "2.mp3", "3.mp3", "4.mp3"]
    [pile] = rows(found).rows
    assert could_be(found, pile, [], {})[0]["album"] == "g-hits"
    assert their_own(found, pile) == {"songs": 5, "albums": 5}
    # Each from its own album: they stay one group until they go.
    says: dict[str, Any] = {"groups": {"g-hits": {"files": mine, "album": OWN}}}
    [pile] = rows(found, says=says).rows
    assert (pile.kind, pile.own["3.mp3"], len(pile.files)) == (OWN, "g3", 5)
    kept = summed(found, rows(found, says=says))["piles"][0]
    assert (kept["kind"], kept["has"], kept["of"], kept["whole"]) == (OWN, 5, 5, False)
    # One that is on no other album is that compilation's still.
    alone = compiled(5)
    alone["albums"]["g3"]["second"] = True
    assert rows(alone, says=says).rows[0].own["3.mp3"] == "g-hits"
    # What the library has of them is there; one no one is sure of is asked about.
    found["files"]["1.mp3"]["score"] = 0.6
    piles = rows(found, says=says, shelf={"rec0": {"x"}})
    assert (piles.already, piles.look, piles.rows[0].files) == (["0.mp3"], ["1.mp3"], mine[2:])
    # Single songs, the user says: of no group, and from their own albums.
    piles = rows(compiled(5), says={"single": mine})
    assert (piles.rows, piles.ready["3.mp3"]) == ([], "g3")


def test_every_file_is_in_one_place_whatever_a_folder_holds() -> None:
    """Folders made up at random, with choices made at random: each file is in one place, no
    album has more songs than tracks, and what is done with isn't to do."""
    draw = random.Random(129)
    songs = [f"rec{n}" for n in range(14)]
    for _ in range(300):
        on: dict[str, list[dict[str, Any]]] = {song: [] for song in songs}
        for k in range(draw.randint(1, 5)):
            second = draw.choice([(), (), ("Compilation",)])
            its = draw.sample(songs, draw.randint(1, 12))
            tracks = len(its) + draw.randint(0, 6)
            for song in its:
                on[song].append(release(f"r{k}", f"g{k}", f"T{k}", second=second, tracks=tracks))
        files = {
            f"{n}.mp3": {
                "recordings": draw.sample(sorted(on), draw.randint(1, 2)),
                "album": draw.choice([None, "T0", "T1"]),
            }
            for n in range(draw.randint(3, 20))
        }
        found = looked_at(files, on)
        for song in found["files"].values():
            song["score"] = draw.choice([0.6, 0.97, 0.97])
        found["unknown"] = ["x.mp3"]
        every = there(found)
        known = sorted(found["files"])
        done = draw.sample(known, min(draw.randint(0, 2), len(known)))
        names = [n for n in every if n not in done]
        kinds = {"right": 3, "asis": 2, "left": 2}
        says: dict[str, Any] = {k: draw.sample(names, min(n, len(names))) for k, n in kinds.items()}
        says["loose"] = draw.sample(sorted(found["albums"]), min(1, len(found["albums"])))
        says["single"] = draw.sample(names, min(1, len(names)))
        some = draw.sample(names, min(6, len(names)))
        album = draw.choice([*sorted(found["albums"]), None, OWN])
        mine: dict[str, Any] = {"files": some, "album": album}
        says["groups"] = {draw.choice(sorted(found["albums"])): mine} if found["albums"] else {}
        shelf = {r: {draw.choice(["g0", "g1", ""])} for r in draw.sample(sorted(on), 3)}
        piles = rows(found, names=names, says=says, shelf=shelf, done=dict.fromkeys(done))
        of_rows = [n for p in piles.rows for n in p.names]
        others = [*piles.ready, *piles.asis, *piles.look, *piles.twice, *piles.already]
        assert sorted([*of_rows, *others, *piles.left]) == sorted(names)
        for pile in piles.rows:
            if pile.kind == OWN:
                assert set(pile.own) == set(pile.files)
                continue
            row = found["albums"][pile.of]["releases"][pile.release]
            assert len(pile.files) <= row["tracks"]
            assert pile.files or pile.key in says["groups"]
            assert set(pile.files) <= set(row["files"])
        kept = summed(found, piles)
        assert rows_of(kept) == piles.to_do
        assert all(0 <= p["has"] <= p["of"] for p in kept["piles"])


def test_what_stayed_as_music_was_moved_is_single_for_good() -> None:
    """A folder music is moved from doesn't say what went once it is identified again."""
    detail = {
        "says": {"single": ["a"], "way": "artist"},
        "done": {"x": 4, "y": 5},
        "after": {"4": {"rest": ["b"], "twice": {"c": "x"}}, "5": {"rest": ["d"], "twice": {}}},
    }
    assert said_since(detail, {}) == {"says": {"single": ["a", "b", "c", "d"], "way": "artist"}}
    assert said_since(detail, {"y": 5}) == {
        "says": {"single": ["a", "b", "c"], "way": "artist"},
        "after": {"5": {"rest": ["d"], "twice": {}}},
    }
    assert said_since({}, {}) == {}


def test_a_row_of_nothing_is_none() -> None:
    assert isinstance(rows(album(4, 4)).row("g-one"), Pile)
    assert rows(album(4, 4)).row("g-two") is None
    assert HITS["id"] == "r-hits"
