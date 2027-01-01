# SPDX-License-Identifier: GPL-3.0-or-later
"""The versions of an album, and which file is which track of one (decision 0130)."""

from typing import Any

from test_loose_tracks import edition, looked_at

from gexis_curator import laid
from gexis_curator.loose import Limits
from gexis_curator.named import Album, Names, Own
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


def test_of_two_that_sound_as_good_the_one_recognised_as_the_track_is_on_it() -> None:
    """The one with the shorter name went, though it was called alike and was known as nothing."""
    found = files(a="/Dawn", longer="rec-dawn/Dawn")
    spot = {"names": {"disc": 1, "track": 1}}
    found["changes"]["r1"] = [{"file": "a.mp3", **spot}, {"file": "longer.mp3", **spot}]
    assert (on(found).on[0], on(found).twice) == ("longer.mp3", {"a.mp3": "longer.mp3"})
    # The one that sounds better goes before it all the same.
    sound = {"a.mp3": (True, 16, 44100, 900), "longer.mp3": (True, 0, 44100, 128)}
    assert on(found, sound=sound).on[0] == "a.mp3"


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


def test_the_tracks_identifying_read_stand_in_until_all_versions_are_known() -> None:
    row = {"official": True, "date": "2000", "country": "XE", "media": "CD", "says": ""}
    found: dict[str, Any] = {
        "albums": {"g": {"releases": {"r1": row, "r2": {**row, "date": "2004"}}}},
        "lists": {"r2": one("r2", "Dawn", "Noon")["tracks"], "other": []},
    }
    [version] = laid.known(found, "g") or []
    assert (version["id"], [r["release"] for r in version["releases"]]) == ("r2", ["r2"])
    assert laid.spots(version, "r2") == [[1, 1], [1, 2]]
    assert laid.known(found, "unknown") is None
    assert laid.known({**found, "lists": {}}, "g") is None
    # Once they were looked up, those are all there are.
    found["versions"] = {"g": {"versions": laid.versions([one("r1", "Dawn")])}}
    assert [v["id"] for v in laid.known(found, "g") or []] == ["r1"]


def test_files_called_as_a_track_are_on_it_after_the_other_ways() -> None:
    found = files(a="rec-noon", b="/")
    found["files"]["b.mp3"]["recordings"] = []
    names = Names({f: Own() for f in ["a.mp3", "b.mp3", "03 Dusk.mp3", "04 Storm.mp3", "x.mp3"]})
    over = ["a.mp3", "03 Dusk.mp3", "04 Storm.mp3", "x.mp3"]
    album = Album("One", "Duo")
    made = laid.lay(found, over, VERSION, {}, {}, names, album, "r1")
    assert made.on == [None, "a.mp3", "03 Dusk.mp3", "04 Storm.mp3"]
    assert (made.rest, made.named) == (["x.mp3"], frozenset({"03 Dusk.mp3", "04 Storm.mp3"}))
    # Not on a track the user said something of, nor without the names.
    held = laid.lay(found, over, VERSION, {"2": None}, {}, names, album, "r1")
    assert held.on == [None, "a.mp3", None, "04 Storm.mp3"]
    assert "03 Dusk.mp3" in held.rest
    assert laid.lay(found, over, VERSION, {}, {}).named == frozenset()


def test_the_files_put_by_hand_are_read_by_any_release_of_the_version() -> None:
    made = laid.versions([one("r1", "Dawn", "Noon"), one("r0", "Dawn", "Noon", date="1999")])
    [version] = made
    assert version["id"] == "r0"
    claim = {"puts": {"r1": {"0": "a.mp3"}}}
    assert laid.puts_of(claim, version) == {"0": "a.mp3"}
    assert laid.puts_of({"puts": {"r0": {"1": None}, "r1": {"0": "a.mp3"}}}, version) == {"1": None}
    assert laid.puts_of({"puts": {"other": {"0": "a.mp3"}}}, version) == {}
    assert laid.puts_of({}, version) == {}


def intros() -> tuple[laid.Version, Album]:
    """Dawn, then three tracks called Intro, then Dusk: each Intro has a recording of its own, and
    lasts 100, 150 and 200 seconds."""
    version = laid.versions(
        [one("r1", "Dawn", "Intro=rec-a", "Noon", "Intro=rec-b", "Intro=rec-c", "Dusk")]
    )[0]
    for track, length in zip(
        (version["tracks"][i] for i in (1, 3, 4)), (100.0, 150.0, 200.0), strict=True
    ):
        track["length"] = length
    return version, Album("One", "Duo")


def lay_intros(files: dict[str, Own], heard: dict[str, str] | None = None) -> laid.Lay:
    version, album = intros()
    found: dict[str, Any] = {"files": {}, "changes": {}, "albums": {}}
    for name in files:
        said = (heard or {}).get(name, "")
        found["files"][name] = {"recordings": [said] if said else [], "title": "Intro"}
    return laid.lay(found, sorted(files), version, {}, {}, Names(files), album, "r1")


def test_of_several_tracks_of_one_title_the_number_decides() -> None:
    """Never simply the next free one: the second Intro is the one that is called 4, the third the
    one that is called 5."""
    lay = lay_intros({"04 Intro.mp3": Own(), "05 Intro.mp3": Own(length=199.0)})
    assert lay.on == [None, None, None, "04 Intro.mp3", "05 Intro.mp3", None]
    assert lay.rest == []
    # By the number in its tags where its name has none.
    assert lay_intros({"Intro.mp3": Own(track=5)}).on[4] == "Intro.mp3"
    # A number no track has: by its length.
    lay = lay_intros({"Intro.mp3": Own(length=151.0)})
    assert lay.on == [None, None, None, "Intro.mp3", None, None]
    lay = lay_intros({"09 Intro.mp3": Own(length=101.0)})
    assert lay.on[1] == "09 Intro.mp3"


def test_a_file_of_a_title_several_tracks_have_stays_on_none_where_it_cant_be_told() -> None:
    lay = lay_intros({"Intro.mp3": Own(), "Intro (1).mp3": Own(length=300.0)})
    assert lay.on == [None] * 6
    assert lay.rest == ["Intro (1).mp3", "Intro.mp3"]
    # Called alike by its sound too: the sound is one recording, the track it is on is that.
    lay = lay_intros({"x.mp3": Own()}, {"x.mp3": "rec-b"})
    assert lay.on[3] == "x.mp3"


def test_a_file_whose_own_title_names_a_song_several_tracks_have_is_the_one_its_number_says() -> (
    None
):
    version, album = intros()
    found = {
        "files": {"x.mp3": {"recordings": ["other"], "title": "Rain", "against": "Intro"}},
        "changes": {},
        "albums": {},
    }
    names = Names({"x.mp3": Own(title="Intro", track=4)})
    lay = laid.lay(found, ["x.mp3"], version, {}, {}, names, album, "r1")
    assert lay.on[3] == "x.mp3"
