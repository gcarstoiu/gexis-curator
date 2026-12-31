# SPDX-License-Identifier: GPL-3.0-or-later
"""The groups of a mixed folder's files (decisions 0129 and 0130)."""

import random
from typing import Any

from test_loose_tracks import HITS, compiled, edition, looked_at, release

from gexis_curator import laid
from gexis_curator.choosing import there
from gexis_curator.loose import Limits
from gexis_curator.named import Names, Own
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
    under,
)


def rows(found: dict[str, Any], **more: Any) -> Piles:
    asked = {"says": {}, "shelf": {}, "sound": {}, **more}
    # "names": the files, or what each is called (named.Names).
    left = there(found) if isinstance(asked.get("names"), Names) else asked.pop("names", None)
    return piled(found, asked.pop("limits", Limits()), left or there(found), **asked)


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


# Files that are tracks by their names alone (named.py) ---------------------------------------


def listed(found: dict[str, Any], release: str, titles: list[str], artist: str = "Duo") -> None:
    """What identifying read of a release's tracks, to put names to."""
    found["lists"] = {
        **found.get("lists", {}),
        release: [
            {
                "disc": 1,
                "track": n,
                "title": title,
                "artist": artist,
                "recording": f"rec{n - 1}",
                "length": 180.0,
            }
            for n, title in enumerate(titles, start=1)
        ],
    }


def called(found: dict[str, Any], *names: str, **own: Own) -> Names:
    """What each file of the folder is called (the others, with the tags given)."""
    every = {n: Own() for n in [*found["files"], *found["unknown"], *names]}
    return Names({**every, **own})


def twelve(there_are: int, *more: str) -> tuple[dict[str, Any], list[str]]:
    """An album of twelve tracks of which the first are recognised, and these others by name."""
    found = album(12, there_are)
    titles = [f"Song {n}" for n in range(12)]
    listed(found, "r-one", titles)
    found["unknown"] = sorted(more)
    return found, titles


def test_files_called_as_the_missing_tracks_join_the_group() -> None:
    others = [f"{n + 1:02} Song {n}.mp3" for n in range(8, 12)]
    found, _ = twelve(8, *others)
    plain_rows = rows(found)
    assert (said(plain_rows), len(plain_rows.look)) == ([("g-one", ALBUM, 8)], 4)
    assert not plain_rows.rows[0].whole(found)
    piles = rows(found, names=called(found))
    [pile] = piles.rows
    assert (pile.kind, pile.whole(found), pile.has(found), pile.release) == (
        ALBUM,
        True,
        12,
        "r-one",
    )
    assert (sorted(pile.named), piles.look, piles.singles) == (sorted(others), [], [])
    [row] = summed(found, piles)["piles"]
    assert (row["named"], row["whole"], row["has"], row["of"]) == (4, True, 12, 12)
    assert (pile.pairs() or {})["09 Song 8.mp3"] == [1, 9]
    # What reads a group's files by what was found of them goes on working for these.
    assert could_be(found, pile, [], {})[0]["has"] >= 8
    assert their_own(found, pile) is None
    assert sorted(under(piles)) == sorted(pile.names)
    # The same by what only their tags say, though the files are called "recording-n".
    found, _ = twelve(8, *[f"recording-{n}.mp3" for n in range(4)])
    tags = {f"recording-{n}.mp3": Own(title=f"Song {n + 8}", track=n + 9) for n in range(4)}
    [pile] = rows(found, names=called(found, **tags)).rows
    assert (pile.whole(found), len(pile.named)) == (True, 4)


def test_what_the_user_said_of_a_file_stays_said() -> None:
    others = [f"{n + 1:02} Song {n}.mp3" for n in range(8, 12)]
    found, _ = twelve(8, *others)
    said_of = {
        "single": [others[0]],
        "asis": [others[1]],
        "right": [others[2]],
        "left": [others[3]],
    }
    for how, file in zip(said_of, others, strict=True):
        piles = rows(found, names=called(found), says={how: [file]})
        [pile] = piles.rows
        assert file not in pile.names, how
        assert not pile.whole(found), how
    piles = rows(found, names=called(found), says={"to": {others[0]: "g-else"}})
    assert others[0] not in piles.rows[0].names
    # Heard unsurely, one joins the album its tags name, and none other.
    unsure = {"recordings": ["x"], "how": "sound", "score": 0.5, "agrees": False, "tagged": None}
    found["files"][others[2]] = {**unsure, "of": "g-one", "said": True}
    found["files"][others[3]] = {**unsure, "of": "g-else", "said": True}
    found["unknown"] = others[:2]
    piles = rows(found, names=called(found, *others), says={})
    assert sorted(piles.rows[0].named) == sorted(others[:3])
    assert others[3] in piles.look


def test_a_title_in_two_groups_goes_to_one() -> None:
    first, _ = twelve(8, "12 Shared.mp3")
    second = album(12, 8, "g-two")
    for each in second["files"].values():
        each["recordings"] = [f"b-{r}" for r in each["recordings"]]
    second["albums"]["g-two"]["releases"] = {
        "r-two": {**next(iter(second["albums"]["g-two"]["releases"].values())), "files": []}
    }
    both = {
        "files": {**first["files"], **{f"b{n}": v for n, v in second["files"].items()}},
        "albums": {**first["albums"], **second["albums"]},
        "changes": {},
        "unknown": ["12 Shared.mp3"],
        "lists": first["lists"],
    }
    for name, each in list(both["files"].items()):
        if name.startswith("b"):
            both["albums"]["g-two"]["releases"]["r-two"]["files"].append(name)
            each["of"] = "g-two"
    titles = [f"Other {n}" for n in range(11)] + ["Shared"]
    listed(both, "r-one", [*(f"Song {n}" for n in range(11)), "Shared"])
    listed(both, "r-two", titles)
    piles = rows(both, names=called(both))
    shared = [p.key for p in piles.rows if "12 Shared.mp3" in p.names]
    assert len(shared) == 1
    assert len([p for p in piles.rows if p.named]) == 1


def test_a_song_of_the_same_title_by_someone_else_stays() -> None:
    found, _ = twelve(8, "Other Artist - Song 8.mp3", "recording-1.mp3")
    own = {"recording-1.mp3": Own(title="Song 9", artist="Other Artist", track=10)}
    piles = rows(found, names=called(found, **own))
    [pile] = piles.rows
    assert (pile.named, sorted(piles.look)) == (
        frozenset(),
        ["Other Artist - Song 8.mp3", "recording-1.mp3"],
    )
    # But called by the artist of the album it is the track.
    found, _ = twelve(8, "Duo - Song 8.mp3")
    [pile] = rows(found, names=called(found)).rows
    assert pile.named == {"Duo - Song 8.mp3"}


def test_a_song_heard_as_a_single_of_its_own_joins_the_album_it_is_called_as() -> None:
    """Its sound is that of another recording, on no album enough of which is there."""
    found, _ = twelve(11)
    other = {**found["files"]["00.mp3"], "recordings": ["rec-single"], "of": "g-single"}
    found["files"]["12 Song 11.mp3"] = {**other, "said": False}
    one = next(iter(found["albums"]["g-one"]["releases"].values()))
    found["albums"]["g-single"] = {
        **found["albums"]["g-one"],
        "title": "Song 11",
        "first": "r-single",
        "releases": {"r-single": {**one, "tracks": 1, "files": ["12 Song 11.mp3"]}},
    }
    [pile] = rows(found, names=called(found)).rows
    assert pile.whole(found) and pile.named == {"12 Song 11.mp3"}
    # Not where its own tags name that single.
    found["files"]["12 Song 11.mp3"]["said"] = True
    piles = rows(found, names=called(found))
    assert (piles.rows[0].named, list(piles.ready)) == (frozenset(), ["12 Song 11.mp3"])


def test_a_second_file_known_by_its_name_is_a_second_copy() -> None:
    two = ["12 Song 11.flac", "12 Song 11.mp3"]
    found, _ = twelve(11, *two)
    tags = {two[0]: Own(length=180.0), two[1]: Own(length=181.0)}
    sound = {two[0]: (True, 16, 44100, 900), two[1]: (True, 0, 44100, 320)}
    piles = rows(found, names=called(found, **tags), sound=sound)
    [pile] = piles.rows
    assert (pile.whole(found), pile.twice, piles.look) == (True, {two[1]: two[0]}, [])
    # The one that sounds better goes, whichever comes first; one much longer is another song.
    turned = {two[0]: sound[two[1]], two[1]: sound[two[0]]}
    piles = rows(found, names=called(found, **tags), sound=turned)
    assert piles.rows[0].twice == {two[0]: two[1]}
    tags[two[1]] = Own(length=300.0)
    piles = rows(found, names=called(found, **tags), sound=sound)
    assert (piles.rows[0].twice, piles.look) == ({}, [two[1]])


def test_what_was_looked_up_for_its_name_is_still_known_by_that() -> None:
    found, _ = twelve(11, "12 Song 11.mp3")
    spot = {"file": "12 Song 11.mp3", "names": {"disc": 1, "track": 12}}
    found["changes"]["r-one"] = [spot]
    found["called"] = {"r-one": ["12 Song 11.mp3"]}
    [pile] = rows(found, names=called(found)).rows
    assert pile.whole(found) and pile.named == {"12 Song 11.mp3"}


def test_an_album_of_two_recognised_files_and_six_named_is_a_group() -> None:
    others = [f"{n + 1:02} Song {n}.mp3" for n in range(2, 8)]
    found, _ = twelve(2, *others)
    assert rows(found).rows == []
    piles = rows(found, names=called(found))
    [pile] = piles.rows
    assert (pile.kind, len(pile.files), len(pile.named)) == (ALBUM, 8, 6)
    assert (piles.singles, piles.to_do) == ([], 1)
    # With one named file the group has three, as many as the profile asks; with four it hasn't.
    found, _ = twelve(2, others[0])
    assert said(rows(found, names=called(found))) == [("g-one", ASK, 3)]
    few = rows(found, names=called(found), limits=Limits(files=4))
    assert (few.rows, sorted(few.ready), few.look) == ([], ["00.mp3", "01.mp3"], [others[0]])


def test_a_file_whose_track_the_library_has_is_already_there() -> None:
    others = [f"{n + 1:02} Song {n}.mp3" for n in range(8, 12)]
    found, _ = twelve(8, *others)
    piles = rows(found, names=called(found), shelf={"rec9": {"g-one"}})
    assert piles.already == [others[1]]
    assert others[1] not in piles.rows[0].names
    assert piles.look == []


def test_an_ask_group_that_is_enough_by_now_is_an_album() -> None:
    others = [f"{n + 1:02} Song {n}.mp3" for n in range(5, 8)]
    found, _ = twelve(5, *others)
    assert said(rows(found)) == [("g-one", ASK, 5)]
    assert said(rows(found, names=called(found))) == [("g-one", ALBUM, 8)]
    # A compilation is asked about all the same.
    found = compiled(5)
    found["unknown"] = ["07 Hit.mp3"]
    listed(found, "r-hits", [f"Hit {n}" for n in range(10)])
    assert said(rows(found, names=called(found))) == [("g-hits", ASK, 5)]


STRAY = "Duo - 12 - Song 11.mp3"


# A file its sound put on another album, though its name says otherwise ------------------------


def with_a_stray(name: str = STRAY, **more: Any) -> dict[str, Any]:
    """An album of twelve tracks of which eight are recognised, and a second album of twelve
    whose twelfth file was put there by its sound, though it is called as the first's last."""
    first, _ = twelve(8)
    second = album(12, 11, "g-two")
    for each in second["files"].values():
        each["recordings"] = [f"b-{r}" for r in each["recordings"]]
    row = {**next(iter(second["albums"]["g-two"]["releases"].values())), "files": []}
    second["albums"]["g-two"]["releases"] = {"r-two": row}
    both = {
        "files": {**first["files"], **{f"b{n}": v for n, v in second["files"].items()}},
        "albums": {**first["albums"], **second["albums"]},
        "changes": {},
        "unknown": [],
        "lists": first["lists"],
    }
    for file, each in list(both["files"].items()):
        if file.startswith("b"):
            row["files"].append(file)
            each["of"] = "g-two"
    both["files"][name] = {
        **next(iter(both["files"].values())),
        "recordings": ["b-rec11"],
        "of": "g-two",
        "said": False,
        "title": "Other 11",
        **more,
    }
    row["files"].append(name)
    listed(both, "r-two", [f"Other {n}" for n in range(12)])
    for track in both["lists"]["r-two"]:
        track["recording"] = f"b-{track['recording']}"
    return both


def test_a_file_its_sound_put_on_another_album_goes_where_its_name_says() -> None:
    found = with_a_stray()
    # As it is: the file is the twelfth track of the second album.
    both = {p.key: p for p in rows(found).rows}
    assert (len(both["g-one"].files), len(both["g-two"].files)) == (8, 12)
    piles = rows(found, names=called(found))
    first, second = (next(p for p in piles.rows if p.key == k) for k in ("g-one", "g-two"))
    assert (first.key, len(first.files), first.named) == ("g-one", 9, frozenset({STRAY}))
    assert (second.key, len(second.files), STRAY in second.names) == ("g-two", 11, False)
    assert (piles.look, piles.singles) == ([], [])
    assert (first.pairs() or {})[STRAY] == [1, 12]


def test_a_file_stays_where_its_sound_put_it_unless_its_name_says_enough() -> None:
    def where(found: dict[str, Any], **own: Own) -> tuple[int, int]:
        both = {p.key: p for p in rows(found, names=called(found, **own)).rows}
        return len(both["g-one"].files), len(both["g-two"].files)

    # Its name holds the title its sound gave it.
    found = with_a_stray()
    found["files"][STRAY]["title"] = "Song 11"
    assert where(found) == (8, 12)
    # Its own tags name the song, the album or the user said where it goes.
    for more in ({"agrees": True}, {"said": True}):
        assert where(with_a_stray(STRAY, **more)) == (8, 12), more
    found = with_a_stray()
    claim = {"groups": {"g-two": {"files": [STRAY], "kind": ALBUM}}}
    piles = rows(found, names=called(found), says=claim)
    assert sorted(len(p.files) for p in piles.rows) == [8, 12]
    for said_of in ("single", "asis", "left", "right"):
        found = with_a_stray()
        piles = rows(found, names=called(found), says={said_of: [STRAY]})
        sizes = sorted(len(p.files) for p in piles.rows)
        # A file said to be a single song, or left, is out of every group; not one found right.
        assert sizes == ([8, 12] if said_of == "right" else [8, 11]), said_of
        inside = any(STRAY in p.names for p in piles.rows)
        assert inside is (said_of == "right")
    # A name that says nothing, or not enough: a number and no more.
    found = with_a_stray("recording-12.mp3")
    own = Own(title="Song 11", track=12, length=180.0)
    assert where(found, **{"recording-12.mp3": own}) == (8, 12)
    found = with_a_stray("12.mp3")
    assert where(found, **{"12.mp3": Own(length=180.0)}) == (8, 12)
    # Another artist's song of the same name.
    found = with_a_stray("Other Artist - Song 11.mp3")
    assert where(found) == (8, 12)


def test_the_same_file_is_never_in_two_groups_by_its_name() -> None:
    found = with_a_stray()
    piles = rows(found, names=called(found))
    every = [n for p in piles.rows for n in p.names]
    assert sorted(every) == sorted(set(every))


# The cards count by names too -------------------------------------------------------------


def test_the_cards_count_the_files_called_as_tracks() -> None:
    others = [f"{n + 1:02} Song {n}.mp3" for n in range(8, 12)]
    found, _ = twelve(8, *others)
    [pile] = rows(found, names=called(found)).rows
    assert len(pile.files) == 12
    assert could_be(found, pile, [], {})[0]["has"] == 12
    # Also where every version of the album was looked up.
    version = laid.known(found, "g-one")
    found["versions"] = {"g-one": {"versions": version, "album": found["albums"]["g-one"]}}
    [pile] = rows(found, names=called(found)).rows
    assert could_be(found, pile, [], {})[0]["has"] == 12
    # Without names it is what it was.
    found["versions"] = {}
    [pile] = rows(found).rows
    assert could_be(found, pile, [], {})[0]["has"] == 8


def test_the_files_for_a_missing_track_come_in_the_order_they_are_likely() -> None:
    from types import SimpleNamespace

    from gexis_curator.sorting import _could_go

    found, _ = twelve(8, "b.mp3", "a.mp3", "09 Song 8.mp3", "zz Song 8 live.mp3")
    says = {"single": ["09 Song 8.mp3"]}
    piles = rows(found, names=called(found), says=says)
    [pile] = piles.rows
    of = SimpleNamespace(each=found, piles=piles, sound={})
    order = [f["file"] for f in _could_go(of, pile, 8)]  # type: ignore[arg-type]
    # What is called as the track first, then the single songs, then the group's own, then
    # the rest.
    assert order[:4] == ["09 Song 8.mp3", "zz Song 8 live.mp3", "a.mp3", "b.mp3"]
    assert order[4:] == sorted(pile.files)


def test_files_on_their_way_are_counted_without_second_copies_that_stay() -> None:
    from types import SimpleNamespace

    from gexis_curator.loose_rows import LooseBook

    detail = {
        "asked": {"7": ["a.mp3", "a.flac"], "8": ["b.mp3"]},
        "after": {"7": {"rest": [], "twice": {"a.flac": "a.mp3"}}, "6": {"twice": {"x": "y"}}},
    }
    me = SimpleNamespace(asked=lambda d: {"7": d["asked"]["7"]})
    assert LooseBook._stay(me, detail) == {"a.flac"}  # type: ignore[arg-type]


def test_the_tracks_a_release_misses_come_in_the_order_of_their_numbers() -> None:
    found = {
        "lists": {
            "r": [
                {"disc": 2, "track": 1, "title": "C", "length": 10.04, "recording": "c"},
                {"disc": 1, "track": 3, "title": "B", "length": None, "recording": "b"},
                {"disc": 1, "track": 1, "title": "A", "length": 5.0, "recording": "a"},
            ]
        }
    }
    missing = laid.missing_of(found, "k", "r", {(1, 1)})
    assert missing is not None
    assert [(m["disc"], m["track"], m["length"]) for m in missing] == [(1, 3, None), (2, 1, 10.0)]
    assert laid.missing_of({"albums": {}}, "k", "r", set()) is None


# A song that is on two albums of the folder -------------------------------------------------


def on_two_albums(
    shared: str, own: dict[str, Own] | None = None, mine: int = 7
) -> tuple[dict[str, Any], Names]:
    """An album of eight songs, and a compilation of seven whose third track is the album's
    second song: the compilation's other songs are there too, and one file that is that song, as
    called (shared)."""
    mine_ = release("r-own", "g-own", "Own", date="1990", tracks=8)
    hits = release("r-hits", "g-hits", "Hits", second=("Compilation",), date="2000", tracks=7)
    songs = {f"{n + 1:02} Song {n}.mp3": f"own{n}" for n in range(8) if n != 1 and n <= mine}
    songs |= {f"Hit {n}.mp3": f"hit{n}" for n in range(6)}
    songs[shared] = "own1"
    on = {f"own{n}": [mine_] for n in range(8)} | {f"hit{n}": [hits] for n in range(6)}
    on["own1"] = [mine_, hits]
    found = looked_at({f: {"recordings": [r], "album": None} for f, r in songs.items()}, on)
    for song in found["files"].values():
        # What its sound said it is.
        song["title"] = {"own1": "Song 1"}.get(song["recordings"][0], song["recordings"][0])
    found["lists"] = {
        "r-own": [
            {
                "disc": 1,
                "track": n + 1,
                "title": f"Song {n}",
                "artist": "Duo",
                "recording": f"own{n}",
                "length": 180.0,
            }
            for n in range(8)
        ],
        "r-hits": [
            {
                "disc": 1,
                "track": n + 1,
                "title": title,
                "artist": "Duo" if title == "Song 1" else "Various",
                "recording": "own1" if title == "Song 1" else f"hit{title[-1]}",
                "length": 180.0,
            }
            for n, title in enumerate(
                ["Hit 0", "Hit 1", "Song 1", "Hit 2", "Hit 3", "Hit 4", "Hit 5"]
            )
        ],
    }
    return found, called(found, **(own or {}))


def where(found: dict[str, Any], names: Names, file: str) -> str | None:
    """The group a file is on a track of."""
    piles = rows(found, names=names)
    return next((p.key for p in piles.rows if file in p.files), None)


def test_a_song_on_two_albums_of_the_folder_goes_to_the_one_its_name_says() -> None:
    called_as = "Duo - 02 - Song 1.mp3"
    found, names = on_two_albums(called_as)
    # As the compilation took it by its sound: the number is the album's, so is the artist.
    assert [(p.key, len(p.files)) for p in rows(found, names=Names({})).rows] == [
        ("g-hits", 7),
        ("g-own", 7),
    ]
    assert where(found, names, called_as) == "g-own"
    piles = rows(found, names=names)
    [own] = [p for p in piles.rows if p.key == "g-own"]
    assert (own.pairs() or {})[called_as] == [1, 2]
    # The compilation keeps what is its own, and nothing is left over there.
    [hits] = [p for p in piles.rows if p.key == "g-hits"]
    assert (len(hits.files), hits.rest, called_as in hits.names) == (6, [], False)


def test_a_song_on_two_albums_stays_on_the_compilation_that_its_name_says() -> None:
    # Its number is the compilation's track, and its album tag names it.
    called_as = "03 Song 1.mp3"
    found, names = on_two_albums(called_as, {called_as: Own(album="Hits")})
    assert where(found, names, called_as) == "g-hits"
    # Its name says nothing to tell them by: as it was.
    found, names = on_two_albums("Song 1.mp3")
    assert where(found, names, "Song 1.mp3") == "g-hits"
    # What the user said of it is said.
    found, names = on_two_albums("Duo - 02 - Song 1.mp3")
    mine = {"groups": {"g-hits": {"files": ["Duo - 02 - Song 1.mp3"], "kind": ASK}}}
    piles = rows(found, names=names, says=mine)
    assert (
        next(p for p in piles.rows if p.key == "g-hits").names.count("Duo - 02 - Song 1.mp3") == 1
    )


def test_a_song_on_two_albums_goes_to_a_small_group_that_it_brings_to_as_many_as_asked() -> None:
    called_as = "Duo - 02 - Song 1.mp3"
    # Two songs of the album are there beside it: with it, three, as many as the profile asks.
    found, names = on_two_albums(called_as, mine=2)
    assert where(found, names, called_as) == "g-own"
    # One song beside it is too few: it stays on the compilation, as it was.
    found, names = on_two_albums(called_as, mine=0)
    assert where(found, names, called_as) == "g-hits"


# A song whose own title names another than its sound did ------------------------------------


def titled_otherwise(against: int) -> dict[str, Any]:
    """An album of nine songs all heard unsurely, of which these have a title of their own that
    names another song."""
    found = album(9, 9)
    for n, each in enumerate(found["files"].values()):
        each.update(score=0.9, against="Another" if n < against else "")
        each["title"] = f"Song {n}"
    return found


def test_a_song_whose_own_title_names_another_is_never_in_a_group_by_its_sound() -> None:
    found = titled_otherwise(2)
    [pile] = rows(found).rows
    # They are heard unsurely, and two of them are called otherwise: those two are to look at.
    assert (len(pile.files), sorted(rows(found).look)) == (7, ["00.mp3", "01.mp3"])
    # Where the user says they are right, they are.
    piles = rows(found, says={"right": ["00.mp3", "01.mp3"]})
    assert (len(piles.rows[0].files), piles.look) == (9, [])


def test_where_a_third_of_an_albums_files_are_called_otherwise_it_is_another_language() -> None:
    """Titles in the tags that are not those MusicBrainz has: no contradiction, as the sound says
    the same of all of them."""
    found = titled_otherwise(3)
    piles = rows(found, limits=Limits(sure=50))
    assert (len(piles.rows[0].files), piles.look) == (9, [])
    # One fewer, and they are the contradiction.
    found = titled_otherwise(2)
    piles = rows(found, limits=Limits(sure=50))
    assert (len(piles.rows[0].files), len(piles.look)) == (7, 2)


def test_no_file_naming_a_release_is_no_release() -> None:
    """Of the releases whose tracks identifying read, none that these files can be from, and a
    file whose tags name no release: what none of them names was taken for the one they are of,
    and the folder could not be worked out at all."""
    found = album(12, 8)
    [releases] = [a["releases"] for a in found["albums"].values()]
    # Another release of it, which has one of the songs: too few for it to be offered.
    releases["r-other"] = {**releases["r-one"], "files": ["00.mp3"], "tracks": 9}
    titles = ["Track 0", *(f"Other {n}" for n in range(8))]
    found["lists"] = {
        "r-other": [
            {
                "disc": 1,
                "track": n + 1,
                "title": t,
                "artist": "A",
                "length": None,
                "recording": f"o{n}" if n else "rec0",
            }
            for n, t in enumerate(titles)
        ]
    }
    assert all(song.get("tagged") is None for song in found["files"].values())
    [pile] = rows(found).rows
    assert (pile.release, pile.key) == ("r-other", "g-one")
