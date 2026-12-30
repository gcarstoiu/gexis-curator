# SPDX-License-Identifier: GPL-3.0-or-later
"""The versions of an album, and which file is which track of one (decision 0130)."""

from typing import Any

from test_loose_tracks import edition, looked_at

from gexis_curator import laid
from gexis_curator.loose import Limits
from gexis_curator.piles import piled


def one(release: str, *titles: str, date: str = "2000", **more: Any) -> dict[str, Any]:
    """A release with these tracks, "Title=recording" where it isn't the title's own."""
    split = [t.partition("=") for t in titles]
    tracks = [
        {"disc": 1, "track": n, "title": t, "artist": "Duo", "recording": r or f"rec-{t.lower()}"}
        for n, (t, _, r) in enumerate(split, start=1)
    ]
    about = {"country": "XE", "media": "CD", "says": "", "official": True}
    return {"release": release, "date": date, **about, **more, "tracks": tracks}


def test_releases_with_the_same_tracks_are_one_version() -> None:
    discs = one("r3", "Dawn", "Noon", "Dusk", date="2009")
    discs["tracks"][2] |= {"disc": 2, "track": 1}
    made = laid.versions(
        [
            one("r2", "Dawn", "Noon!", "Dusk", date="2004"),
            one("r1", "Dawn", "Noon", "Dusk"),
            discs,
            # Of three too, and one of them another song; and one more.
            one("r4", "Dawn", "Noon", "Storm", date="2010"),
            one("r5", "Dawn", "Noon", "Dusk", "Storm", date="2011"),
            # In another alphabet: known by its recordings.
            one("r6", "\u591c\u660e\u3051=rec-dawn", "X=rec-noon", "Y=rec-dusk", date="2012"),
        ]
    )
    assert [(v["id"], [r["release"] for r in v["releases"]]) for v in made] == [
        ("r1", ["r1", "r2", "r3", "r6"]),
        ("r4", ["r4"]),
        ("r5", ["r5"]),
    ]
    first = made[0]
    assert laid.spots(first, "r1") == [[1, 1], [1, 2], [1, 3]]
    assert laid.spots(first, "r3") == [[1, 1], [1, 2], [2, 1]]
    assert first["tracks"][1]["recordings"] == ["rec-noon", "rec-noon!"]
    assert laid.of_release(made, "r5") is made[2]
    # The two of three tracks differ in one.
    assert [laid.only_on(made, v) for v in made] == ["Dusk", "Storm", ""]
    assert laid.of_release(made, "r9") is None


def files(**named: str) -> dict[str, Any]:
    """Files by what each was heard as, a title after "/"."""
    out = {}
    for name, said in named.items():
        recording, _, title = said.partition("/")
        out[f"{name}.mp3"] = {"recordings": [recording] if recording else [], "title": title}
    return {"files": out, "changes": {}, "albums": {}}


VERSION = laid.versions([one("r1", "Dawn", "Noon", "Dusk", "Storm")])[0]


def on(found: dict[str, Any], put: Any = None, sound: Any = None) -> laid.Lay:
    return laid.lay(found, list(found["files"]), VERSION, put or {}, sound or {})


def test_a_file_is_the_track_it_was_heard_as_else_by_its_title() -> None:
    found = files(a="rec-noon", b="other/Dusk", c="else/Rain")
    assert on(found) == laid.Lay([None, "a.mp3", "b.mp3", None], {}, ["c.mp3"])
    # What a look-up said of a file comes first: it was heard as another take as well.
    found = files(a="rec-noon", b="rec-noon")
    found["changes"]["r1"] = [{"file": "a.mp3", "names": {"disc": 1, "track": 4}}]
    assert on(found) == laid.Lay([None, "b.mp3", None, "a.mp3"], {}, [])


def test_of_two_files_of_a_track_the_better_is_on_it() -> None:
    found = files(a="rec-dawn", b="rec-dawn", c="rec-dusk")
    sound = {"a.mp3": (True, 0, 44100, 128), "b.mp3": (True, 16, 44100, 900)}
    laid_out = on(found, sound=sound)
    assert (laid_out.on[0], laid_out.twice, laid_out.rest) == ("b.mp3", {"a.mp3": "b.mp3"}, [])


def test_what_the_user_put_on_a_track_is_on_it() -> None:
    found = files(a="rec-dawn", b="rec-noon", c="/")
    # A file no one knew; and nothing on the track it could have been.
    assert on(found, {"0": "c.mp3"}) == laid.Lay(["c.mp3", "b.mp3", None, None], {}, ["a.mp3"])
    assert on(found, {"0": None}).rest == ["a.mp3", "c.mp3"]
    # A file that is another group's by now, or a track the version hasn't, says nothing.
    assert on(found, {"0": "gone.mp3", "9": "a.mp3"}).on == [None, "b.mp3", None, None]


def test_a_group_is_laid_out_once_its_versions_are_known() -> None:
    """By the version with the most of its files, and of these the one they are the most of; the
    release their tags name goes before both."""
    first, longer = edition("r1", 3, "2003"), edition("r5", 4, "2011")
    on_it = {f"rec-{t}": [first, longer] for t in ("dawn", "noon", "dusk")}
    found = looked_at({f"{t[4:]}.mp3": {"recordings": [t]} for t in on_it}, on_it)
    looked = [
        one("r1", "Dawn", "Noon", "Dusk", date="2003"),
        one("r2", "Dawn", "Noon", "Dusk", date="2001", media='12" Vinyl'),
        one("r5", "Dawn", "Noon", "Dusk", "Storm", date="2011"),
    ]
    album = {"title": "One", "artist": "Duo", "kinds": [], "second": False, "year": 2003}
    found["versions"] = {"g-one": {"album": album, "versions": laid.versions(looked)}}

    def group(**says: Any) -> Any:
        names = sorted(found["files"])
        [pile] = piled(found, Limits(), names, says, {}, {}).rows
        return pile

    pile = group()
    assert (pile.release, pile.whole(found), pile.has(found)) == ("r1", True, 3)
    assert pile.pairs() == {"dawn.mp3": [1, 1], "noon.mp3": [1, 2], "dusk.mp3": [1, 3]}
    found["files"]["dawn.mp3"]["tagged"] = "r5"
    pile = group()
    assert (pile.release, pile.whole(found), pile.tracks(found)) == ("r5", False, 4)
    claim = {"files": sorted(found["files"]), "release": "r2", "puts": {"r2": {"0": None}}}
    pile = group(groups={"g-one": claim})
    assert (pile.release, pile.rest, pile.has(found)) == ("r2", ["dawn.mp3"], 2)


def test_a_club_mix_is_no_dub_mix() -> None:
    """Titles nearly alike are other songs, and each release's own titles are kept."""
    made = laid.versions(
        [
            one("r1", "Song", "Song (Club Mix)"),
            one("r2", "Song", "Song (Dub Mix)", date="2001"),
            one("r3", "Part I", "Part II", date="2002"),
            one("r4", "Part II", "Part I", date="2003"),
            one("r5", "SONG!", "Song (club mix)", date="2004"),
        ]
    )
    assert [[r["release"] for r in v["releases"]] for v in made] == [
        ["r1", "r5"],
        ["r2"],
        ["r3"],
        ["r4"],
    ]
    assert laid.titles(made[0], "r5") == ["SONG!", "Song (club mix)"]
