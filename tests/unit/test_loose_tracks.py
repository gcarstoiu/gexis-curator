# SPDX-License-Identifier: GPL-3.0-or-later
"""Which album each loose track goes with, and what each way writes (decision 0097)."""

from types import SimpleNamespace
from typing import Any

import pytest

from gexis_curator.arranging import arranged, homes_of, settled
from gexis_curator.choosing import (
    Choices,
    by_default,
    compilations,
    editions,
    there,
    unsure,
)
from gexis_curator.loose import (
    VARIOUS_ID,
    Asked,
    Limits,
    assigned,
    changed,
    groups_of,
    plain,
    plainest,
    sorted_out,
)

TEMPLATE = "%albumartist%/%year% - %album%/%track% %title%"


def release(
    rid: str,
    group: str,
    title: str,
    kind: str = "Album",
    second: tuple[str, ...] = (),
    date: str = "2000",
    tracks: int = 10,
    status: str = "Official",
) -> dict[str, Any]:
    return {
        "id": rid,
        "status": status,
        "date": date,
        "media": [{"track-count": tracks}],
        "release-group": {
            "id": group,
            "title": title,
            "primary-type": kind,
            "secondary-types": list(second),
            "first-release-date": date,
        },
    }


ALBUM = release("r-album", "g-album", "Home", date="1976-10-11")
SINGLE = release("r-single", "g-single", "Home", "Single", date="1976-08-15", tracks=2)
HITS = release("r-hits", "g-hits", "Best of", second=("Compilation",), date="1975")
LIVE = release("r-live", "g-live", "On stage", second=("Live",), date="1974")
BOOTLEG = release("r-boot", "g-boot", "Tapes", date="1970", status="Bootleg")


def held(on: dict[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    return {recording: groups_of(releases) for recording, releases in on.items()}


def chosen(files: dict[str, dict[str, Any]], on: dict[str, list[dict[str, Any]]]) -> dict[str, str]:
    """The release of the album each file is taken to be from."""
    placed, albums = assigned(files, held(on))
    return {f: albums[at["of"]]["first"] for f, at in placed.items()}


def test_a_track_is_from_the_album_it_is_best_known_from() -> None:
    groups = groups_of([HITS, LIVE, BOOTLEG, SINGLE, ALBUM])
    order = [g["group"] for g in sorted(groups.values(), key=plainest)]
    assert order[0] == "g-album"
    assert order[-1] == "g-boot"


def test_the_album_its_tag_names_comes_first_when_the_track_is_on_it() -> None:
    on = {"rec": [ALBUM, HITS]}
    for tag, expected in (
        ("Best Of", "r-hits"),
        ("best of (Deluxe Edition)", "r-hits"),
        ("Another album", "r-album"),
        (None, "r-album"),
    ):
        assert chosen({"a.mp3": {"recordings": ["rec"], "album": tag}}, on) == {"a.mp3": expected}


def test_what_it_was_sorted_out_as_before_stays() -> None:
    files = {"a.mp3": {"recordings": ["rec"], "album": "Downloads", "release": "r-hits"}}
    assert chosen(files, {"rec": [ALBUM, HITS]}) == {"a.mp3": "r-hits"}


def looked_at(
    files: dict[str, dict[str, Any]], on: dict[str, list[dict[str, Any]]], least: int = 3
) -> dict[str, Any]:
    """What loose.sorted_out keeps of these files, without the changes."""
    placed, albums = assigned(files, held(on), least)
    about = {"how": "sound", "score": 0.97, "agrees": False, "tagged": None}
    return {
        "files": {f: {**about, **files[f], **at} for f, at in placed.items()},
        "albums": albums,
        "changes": {},
        "unknown": sorted(files.keys() - placed.keys()),
    }


def compiled(songs: int, **more: Any) -> dict[str, Any]:
    """So many songs of a ten-track compilation, each also on an album of its own."""
    on = {
        f"rec{n}": [release(f"r{n}", f"g{n}", f"Own {n}", date="1960"), HITS] for n in range(songs)
    }
    return looked_at(
        {f"{n}.mp3": {"recordings": [f"rec{n}"], "album": None, **more} for n in range(songs)}, on
    )


def test_a_compilation_half_of_which_is_there_is_offered_with_their_own_albums() -> None:
    found = compiled(5)
    assert {f["of"] for f in found["files"].values()} == {f"g{n}" for n in range(5)}
    five = [f"{n}.mp3" for n in range(5)]
    assert compilations(found, Limits(), five) == [{"album": "g-hits", "files": five, "own": False}]
    assert by_default(found, Limits(), five, "together") == Choices([("r-hits", five)], {}, [], {})
    # Four of them are less than half of it: each goes with its own, unless less is asked for.
    four = five[:4]
    assert compilations(found, Limits(), four) == []
    singles = by_default(found, Limits(), four, "albums").singles
    assert singles == {f"{n}.mp3": ("albums", f"g{n}") for n in range(4)}
    assert compilations(found, Limits(share=0.25), four)[0]["files"] == four
    # And from as many songs on as the profile says.
    assert compilations(found, Limits(files=6), five) == []


def test_songs_whose_tags_name_their_own_album_are_left_to_it() -> None:
    found = compiled(5)
    found["files"]["2.mp3"]["said"] = True
    [offered] = compilations(found, Limits(), there(found))
    assert offered["own"] is True
    assert by_default(found, Limits(), there(found), "together").albums == []


def test_a_compilation_its_songs_name_is_offered_however_much_is_there() -> None:
    found = compiled(3, album="Best of")
    assert {(f["of"], f["own"], f["said"]) for f in found["files"].values()} == {
        ("g-hits", f"g{n}", True) for n in range(3)
    }
    [offered] = compilations(found, Limits(), there(found))
    assert (offered["album"], offered["own"]) == ("g-hits", False)
    # Less than half of it: not made an album of its own until the user ticks it.
    plan = by_default(found, Limits(), there(found), "together")
    assert (plan.albums, set(plan.singles.values())) == ([], {("together", "g-hits")})


def test_no_song_is_under_two_compilations() -> None:
    more = release("r-more", "g-more", "More hits", second=("Compilation",), tracks=6)
    on = {
        f"rec{n}": [release(f"r{n}", f"g{n}", f"Own {n}"), HITS, *([more] if n < 4 else [])]
        for n in range(6)
    }
    files = {f"{n}.mp3": {"recordings": [f"rec{n}"], "album": None} for n in range(6)}
    found = looked_at(files, on)
    # The larger one has them; what is left of the other is nothing.
    assert [c["album"] for c in compilations(found, Limits(), list(files))] == ["g-hits"]


def test_an_album_by_various_artists_counts_as_a_compilation() -> None:
    credit = [{"name": "Various Artists", "artist": {"id": VARIOUS_ID}}]
    sampler = {**release("r-va", "g-va", "Sampler", date="1970"), "artist-credit": credit}
    assert chosen({"a.mp3": {"recordings": ["rec"]}}, {"rec": [sampler, ALBUM]}) == {
        "a.mp3": "r-album"
    }


def test_of_a_songs_albums_the_one_the_most_of_the_folder_is_on() -> None:
    """Four songs of an album, each also on an earlier one of its own: no compilation is in it."""
    whole = release("r-whole", "g-whole", "Whole", date="1990", tracks=12)
    on = {f"rec{n}": [release(f"r{n}", f"g{n}", f"Own {n}", date="1980"), whole] for n in range(4)}
    files = {f"{n}.mp3": {"recordings": [f"rec{n}"], "album": None} for n in range(4)}
    assert set(chosen(files, on).values()) == {"r-whole"}
    del files["3.mp3"], files["2.mp3"]
    assert chosen(files, on) == {"0.mp3": "r0", "1.mp3": "r1"}


def edition(rid: str, tracks: int, date: str, **more: Any) -> dict[str, Any]:
    return {**release(rid, "g-one", "One", date=date, tracks=tracks), **more}


def test_an_album_of_several_editions_waits_until_one_is_chosen() -> None:
    first = edition("r-first", 12, "2003", country="XE", disambiguation="")
    deluxe = edition("r-deluxe", 18, "2013", disambiguation="deluxe edition")
    single = edition("r-taster", 4, "2002")
    promo = edition("r-promo", 12, "2003", status="Promotion")
    on = {f"rec{n}": [deluxe, first, promo] + ([single] if n < 2 else []) for n in range(10)}
    files = {f"{n:02}.mp3": {"recordings": [f"rec{n}"], "album": "One"} for n in range(10)}
    found = looked_at(files, on)
    names = list(files)
    # The one the songs are the most of first; one that lacks most of them isn't offered, nor
    # one that isn't official beside those that are.
    assert editions(found, "g-one", names) == ["r-first", "r-deluxe"]
    row = found["albums"]["g-one"]["releases"]["r-deluxe"]
    assert (row["tracks"], row["says"], len(row["files"])) == (18, "deluxe edition", 10)
    plan = by_default(found, Limits(), names, "together")
    assert plan == Choices([], {}, [], {"g-one": names})
    # Of two alike, the one music files are made from.
    found["albums"]["g-one"]["releases"]["r-cd"] = {
        **found["albums"]["g-one"]["releases"]["r-first"],
        "date": "2005",
        "media": "CD",
    }
    assert editions(found, "g-one", names) == ["r-cd", "r-first", "r-deluxe"]
    # What the songs' own tags name comes before anything else.
    for song in found["files"].values():
        song["tagged"] = "r-deluxe"
    assert editions(found, "g-one", names)[0] == "r-deluxe"


def test_a_song_not_on_the_edition_goes_with_the_single_ones() -> None:
    only = edition("r-first", 4, "2003")
    on = {f"rec{n}": [only] if n < 3 else [release("r-b", "g-b", "B")] for n in range(4)}
    files = {f"{n}.mp3": {"recordings": [f"rec{n}"], "album": None} for n in range(4)}
    plan = by_default(looked_at(files, on), Limits(), list(files), "artist")
    assert plan.albums == [("r-first", ["0.mp3", "1.mp3", "2.mp3"])]
    assert plan.singles == {"3.mp3": ("artist", "g-b")}


@pytest.mark.parametrize(
    ("how", "score", "agrees", "expected"),
    [
        ("sound", 0.79, False, True),
        ("sound", 0.8, False, False),
        # Shown as 80%, so it is.
        ("sound", 0.796, False, False),
        # Its own tags name the same song.
        ("sound", 0.55, True, False),
        # Heard by an earlier version, or not at all.
        ("sound", None, False, False),
        ("tags", None, True, False),
        ("found", None, False, False),
    ],
)
def test_a_song_is_unsure_by_its_sound_alone(
    how: str, score: float | None, agrees: bool, expected: bool
) -> None:
    assert unsure({"how": how, "score": score, "agrees": agrees}, Limits()) is expected


def test_a_second_file_of_a_song_makes_no_album_fuller() -> None:
    found = compiled(5)
    # 3 and 4 are the same songs as 0 and 1.
    for n in (3, 4):
        found["files"][f"{n}.mp3"]["recordings"] = [f"rec{n - 3}"]
    assert compilations(found, Limits(), there(found)) == []
    assert compilations(found, Limits(share=0.25), there(found))[0]["files"] == there(found)


def test_what_is_unsure_stays_and_counts_for_no_album() -> None:
    found = compiled(5)
    for name in ("0.mp3", "1.mp3", "2.mp3"):
        found["files"][name]["score"] = 0.6
    plan = by_default(found, Limits(), there(found), "together")
    assert (plan.albums, set(plan.singles)) == ([], {"3.mp3", "4.mp3"})


def test_a_recording_on_nothing_is_not_placed() -> None:
    assert assigned({"a.mp3": {"recordings": ["gone"], "album": "x"}}, {"gone": {}}) == ({}, {})
    assert assigned({"a.mp3": {"recordings": [], "album": "x"}}, {}) == ({}, {})


def test_titles_compare_without_accents_case_or_signs() -> None:
    assert plain("Déjà Vu!") == plain("deja vu")
    assert plain("東京 (1)") == "東京1"


class Answer:
    def __init__(self, status: int, data: Any) -> None:
        self.status_code, self.data = status, data

    def json(self) -> Any:
        return self.data


class Session:
    """MusicBrainz's answers, in turn, and what was asked."""

    def __init__(self, *answers: Answer) -> None:
        self.answers, self.asked = list(answers), []  # type: tuple[list[Answer], list[Any]]

    def get(self, url: str, params: dict[str, Any], timeout: int) -> Answer:
        self.asked.append((url, params))
        return self.answers.pop(0)


def test_a_busy_service_is_asked_again_and_then_fails_the_folder() -> None:
    busy = Answer(503, {})
    session = Session(busy, busy, Answer(200, {"releases": [ALBUM], "release-count": 1}))
    assert set(Asked("https://mb/", session, RuntimeError).albums("rec")) == {"g-album"}
    assert len(session.asked) == 3
    with pytest.raises(RuntimeError, match="HTTP 503"):
        Asked("https://mb/", Session(*[busy] * 4), RuntimeError).albums("rec")
    # A recording that is gone is on no album; that is no failure.
    assert Asked("https://mb/", Session(Answer(404, {})), RuntimeError).albums("rec") == {}


def test_every_page_of_a_much_released_recording_is_read() -> None:
    pages = [
        Answer(200, {"releases": [HITS] * 100, "release-count": 101}),
        Answer(200, {"releases": [ALBUM], "release-count": 101}),
    ]
    session = Session(*pages)
    assert set(Asked("https://mb/", session, RuntimeError).albums("rec")) == {"g-hits", "g-album"}
    assert [p["offset"] for _, p in session.asked] == [0, 100]


def test_a_track_is_found_by_its_tags_only_when_they_agree() -> None:
    def said(title: str, artist: str, score: int = 100) -> dict[str, Any]:
        credit = [{"name": artist, "joinphrase": ""}]
        return {"id": title, "title": title, "score": score, "artist-credit": credit}

    tags = {"title": 'Say "Hi"', "artist": "Duo"}
    recordings = [said("Say Hi", "Duo"), said("Say Hi (live)", "Duo"), said("Say Hi", "Trio")]
    session = Session(Answer(200, {"recordings": recordings}))
    assert Asked("https://mb/", session, RuntimeError).by_tags(tags) == ["Say Hi"]
    assert session.asked[0][1]["query"] == r'recording:"Say \"Hi\"" AND artist:"Duo"'
    # Not found by a search for recordings: on the album its tag names.
    track = {"title": "Say Hi", "recording": {"id": "rec-7"}}
    found = Session(
        Answer(200, {"recordings": []}),
        Answer(200, {"releases": [{"id": "r-1", "score": 100}]}),
        Answer(200, {"media": [{"tracks": [track]}]}),
    )
    asked = Asked("https://mb/", found, RuntimeError)
    assert asked.by_tags({**tags, "album": "Greetings"}) == ["rec-7"]
    # Without a title or an artist, nothing is asked.
    assert Asked("https://mb/", Session(), RuntimeError).by_tags({"title": "x"}) == []


def change(file: str, album: str, artist: str, year: int, **own: Any) -> dict[str, Any]:
    new = {"title": file[:-4].title(), "artist": artist, "album": album, "year": year}
    tags = [{"field": f, "from": None, "to": to} for f, to in new.items()]
    tags += [
        {"field": "mb_albumid", "from": None, "to": f"r-{album}"},
        {"field": "label", "from": None, "to": "A label"},
        {"field": "mb_albumartistid", "from": None, "to": f"id-{artist}"},
    ]
    names = {**new, "albumartist": artist, "track": 3, "tracktotal": 12}
    return {"file": file, "tags": tags, "path": None, "names": names, "own": own}


def known(*changes: dict[str, Any], tracks: int = 10) -> dict[str, Any]:
    """What was found for a folder, each song from the album its change names."""
    out: dict[str, Any] = {"files": {}, "albums": {}, "changes": {}, "unknown": []}
    for change in changes:
        names, file = change["names"], change["file"]
        key, rid = f"g-{names['album']}", f"r-{names['album']}"
        out["files"][file] = {
            "recordings": change.get("recordings") or [],
            "how": "sound",
            "score": 0.95,
            "agrees": True,
            "tagged": None,
            "of": key,
            "said": False,
        }
        about = {"title": names["album"], "artist": names["albumartist"], "year": names["year"]}
        row = {"tracks": tracks, "date": "1990", "country": "", "media": "CD", "says": ""}
        album = out["albums"].setdefault(
            key,
            {
                **about,
                "kinds": [],
                "second": False,
                "first": rid,
                "releases": {rid: {**row, "files": []}},
            },
        )
        album["releases"][rid]["files"].append(file)
        out["changes"].setdefault(rid, []).append(change)
    return out


def plan_of(
    found: dict[str, Any],
    way: str,
    homes: Any = (),
    each: dict[str, str] | None = None,
    along: Any = (),
    last: int = 0,
) -> dict[str, Any]:
    """What is written with what is chosen by default, but the songs that go another way."""
    plan = by_default(found, Limits(), there(found), way)
    singles = {f: ((each or {}).get(f, w), key) for f, (w, key) in plan.singles.items()}
    chosen = Choices(plan.albums, singles, list(along), {})
    return arranged(found, chosen, "Downloads", "in/Downloads", TEMPLATE, {}, False, homes, last)


ONE, TWO, TEN = (
    change("2 dawn.mp3", "Early", "Ann", 1990),
    change("10 dusk.mp3", "Late", "Ben", 1991),
    change("1 noon.flac", "Middle", "Ann", 1992),
)
FOUND = known(ONE, TWO, TEN)


def tags_of(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["file"]: {t["field"]: t["to"] for t in c["tags"]} for c in plan["changes"]}


def test_kept_together_each_is_numbered_in_the_order_of_the_files() -> None:
    plan = plan_of(FOUND, "together")
    tags = tags_of(plan)
    assert {f: t["track"] for f, t in tags.items()} == {
        "1 noon.flac": 1,
        "2 dawn.mp3": 2,
        "10 dusk.mp3": 3,
    }
    assert all(c["path"] is None for c in plan["changes"])
    dawn = tags["2 dawn.mp3"]
    assert (dawn["album"], dawn["albumartist"], dawn["comp"]) == (
        "Downloads",
        "Various Artists",
        True,
    )
    # Its own title, artist and year stay; what names a release isn't written.
    assert (dawn["title"], dawn["artist"], dawn["year"]) == ("2 Dawn", "Ann", 1990)
    assert not {"mb_albumid", "label"} & set(dawn)
    assert plan["loose"]["of"]["2 dawn.mp3"] == ["Early", 1990, "r-Early"]
    # Numbered on from those that went to the collection before.
    later = tags_of(plan_of(FOUND, "together", last=24))
    assert {f: t["track"] for f, t in later.items()}["1 noon.flac"] == 25


def test_a_track_added_to_a_collection_changes_no_other() -> None:
    mine = {
        "album": "Downloads",
        "albumartist": "Various Artists",
        "albumartists": ["Various Artists"],
        "albumartist_sort": "Various Artists",
        "albumtype": "compilation",
        "albumtypes": ["compilation"],
        "comp": True,
        "mb_albumartistid": VARIOUS_ID,
        "mb_albumartistids": [VARIOUS_ID],
    }
    there = [
        {**ONE, "tags": [], "own": {**mine, "track": 1}},
        {**TWO, "tags": [], "own": {**mine, "track": 2}},
    ]
    before = plan_of(known(ONE, TWO), "together")
    args: Any = (Limits(), "Downloads", TEMPLATE, {}, False)
    alone = known(*there)
    # One of them was put into it though its sound was hardly known.
    alone["files"]["2 dawn.mp3"].update(score=0.6, agrees=False)
    assert settled(alone, before, *args)
    more = known(*there, TEN)
    assert not settled(more, before, *args)
    # One found that is unsure is no reason to ask again.
    more["files"]["1 noon.flac"].update(score=0.6, agrees=False)
    assert settled(more, before, *args)
    plan = plan_of(known(*there, TEN), "together")
    assert {f: t.get("track") for f, t in tags_of(plan).items() if t} == {"1 noon.flac": 3}


def test_each_in_its_own_album_and_by_artist() -> None:
    plan = plan_of(FOUND, "albums")
    assert {c["file"]: c["path"]["to"] for c in plan["changes"]} == {
        "2 dawn.mp3": "Ann/1990 - Early/03 2 Dawn.mp3",
        "10 dusk.mp3": "Ben/1991 - Late/03 10 Dusk.mp3",
        "1 noon.flac": "Ann/1992 - Middle/03 1 Noon.flac",
    }
    assert tags_of(plan)["2 dawn.mp3"]["mb_albumid"] == "r-Early"
    plan = plan_of(FOUND, "artist")
    assert {c["file"]: c["path"]["to"] for c in plan["changes"]} == {
        "2 dawn.mp3": "Ann/Loose tracks/2 Dawn.mp3",
        "10 dusk.mp3": "Ben/Loose tracks/10 Dusk.mp3",
        "1 noon.flac": "Ann/Loose tracks/1 Noon.flac",
    }
    assert [(p["to"], len(p["files"])) for p in plan["loose"]["parts"]] == [
        ("Ann/Loose tracks", 2),
        ("Ben/Loose tracks", 1),
    ]
    dawn = tags_of(plan)["2 dawn.mp3"]
    assert (dawn["album"], dawn["albumartist"], dawn["mb_albumartistid"]) == (
        "Loose tracks",
        "Ann",
        "id-Ann",
    )
    assert "mb_albumid" not in dawn


def test_one_song_can_go_another_way_than_the_others() -> None:
    each = {"2 dawn.mp3": "albums", "10 dusk.mp3": "artist"}
    plan = plan_of(FOUND, "together", each=each)
    assert [(p["kind"], p["files"]) for p in plan["loose"]["parts"]] == [
        ("single", ["2 dawn.mp3"]),
        ("together", ["1 noon.flac"]),
        ("artist", ["10 dusk.mp3"]),
    ]
    assert tags_of(plan)["1 noon.flac"]["track"] == 1


def test_songs_taken_along_keep_their_tags_and_their_names() -> None:
    found = {**FOUND, "unknown": ["REC_1.mp3"]}
    plan = plan_of(found, "together", along=["REC_1.mp3"])
    [part] = plan["loose"]["parts"]
    assert (part["kind"], part["files"][-1]) == ("together", "REC_1.mp3")
    [mine] = [c for c in plan["changes"] if c["file"] == "REC_1.mp3"]
    assert (mine["tags"], mine["path"]) == ([], None)
    assert "REC_1.mp3" not in plan["loose"]["of"]
    # Without a collection they go into a folder named as theirs is now.
    plan = plan_of(found, "albums", along=["REC_1.mp3"])
    assert plan["loose"]["parts"][-1] == {
        "kind": "along",
        "release": None,
        "files": ["REC_1.mp3"],
        "to": "in/Downloads",
    }


def test_a_track_of_a_compilation_is_filed_under_its_own_artist() -> None:
    theirs = change("song.mp3", "Hits", "Cal", 1980)
    theirs["names"]["albumartist"] = "Various Artists"
    plan = plan_of(known(theirs), "artist")
    assert plan["changes"][0]["path"]["to"] == "Cal/Loose tracks/Song.mp3"


def test_the_second_of_two_files_of_one_track_stays() -> None:
    again = {**ONE, "file": "dawn copy.mp3"}
    plan = plan_of(known(ONE, again), "albums")
    assert [c["file"] for c in plan["changes"]] == ["2 dawn.mp3"]
    assert plan["loose"]["copies"] == ["dawn copy.mp3"]


def three() -> list[dict[str, Any]]:
    """Three songs of an album of four."""
    out = [
        {**change(f"{n}.mp3", "Whole", "Duo", 2001), "recordings": [f"rec-{n}"]} for n in range(3)
    ]
    for n, each in enumerate(out):
        each["names"]["track"] = n + 1
    return out


def test_an_album_half_of_which_is_there_is_apart_unless_the_user_says_otherwise() -> None:
    found = known(*three(), ONE, tracks=6)
    kinds = [(p["kind"], len(p["files"])) for p in plan_of(found, "together")["loose"]["parts"]]
    assert kinds == [("album", 3), ("together", 1)]
    singles = {f: ("together", s["of"]) for f, s in found["files"].items()}
    plan = arranged(found, Choices([], singles, [], {}), "D", "D", TEMPLATE, {}, False)
    assert [(p["kind"], len(p["files"])) for p in plan["loose"]["parts"]] == [("together", 4)]


def album_lacking(folder: str, *recordings: str, **more: Any) -> dict[str, Any]:
    missing = [{"track": n + 4, "disc": 1, "recording": r} for n, r in enumerate(recordings)]
    said = {"release": f"in-{folder}", "title": folder, "artist": "Ann", "year": 1985, "discs": 1}
    return {"folder": folder, "to": folder, **said, "missing": missing, **more}


def test_a_track_an_album_in_library_misses_goes_there() -> None:
    each = [{**c, "recordings": [f"rec-{c['file'][0]}"]} for c in (ONE, TWO)]
    found = known(*each, {**each[0], "file": "3 dawn again.mp3"})
    [home] = homes_of(found, there(found), [album_lacking("Ann/First", "rec-2", "rec-none")])
    # One file for the track it misses; the other file of it is left with the rest.
    assert home["tracks"] == [{"file": "2 dawn.mp3", "track": 4, "disc": 1}]
    plan = plan_of(found, "together", [home])
    first = plan["changes"][0]
    assert first["path"]["to"] == "Ann/First/04 2 Dawn.mp3"
    assert first["home"] == {"release": "in-Ann/First", "track": 4, "disc": 1}
    # Only what is the track's own: the album's tags come from the tracks beside it.
    assert {t["field"] for t in first["tags"]} == {"title", "artist"}
    assert [(p["kind"], p["files"]) for p in plan["loose"]["parts"]] == [
        ("home", ["2 dawn.mp3"]),
        ("together", ["3 dawn again.mp3", "10 dusk.mp3"]),
    ]
    # One that isn't for them to have, as it is unsure, isn't given to them.
    assert homes_of(found, ["10 dusk.mp3"], [album_lacking("Ann/First", "rec-2")]) == []


def test_two_albums_missing_one_track_don_t_both_get_it() -> None:
    found = known({**ONE, "recordings": ["rec", "other"]})
    lacking = [album_lacking("A", "rec"), album_lacking("B", "rec")]
    assert [h["folder"] for h in homes_of(found, there(found), lacking)] == ["A"]


class Match:
    """A release as beets reads it: a track for each of its recordings."""

    def __init__(self, tracks: dict[str, str]) -> None:
        self.mapping: dict[int, Any] = {}
        self.extra_tracks = [
            SimpleNamespace(track_id=r, title=n, artist="Duo", medium=1, medium_index=at, index=at)
            for at, (r, n) in enumerate(tracks.items(), 1)
        ]


def found_by(
    items: list[dict[str, Any]], heard: dict[str, list[str]], scores: dict[str, float], known: Any
) -> dict[str, Any]:
    """These files looked at: HITS has rec-1 and rec-2, ALBUM has rec-1 alone."""
    on = {"rec-1": [ALBUM, HITS], "rec-2": [HITS]}
    ask: Any = type("Ask", (), {"albums": lambda _s, r: groups_of(on.get(r, []))})()
    ask.by_tags = lambda item: ["rec-2"] if item.get("title") == "Two" else []
    names = {"rec-1": "One", "rec-2": "Two"}
    by_id = {id(item): item for item in items}

    class Item(dict[str, Any]):
        __hash__ = object.__hash__  # type: ignore[assignment]

    made = [Item(by_id[key]) for key in by_id]

    def lookup(_some: Any, release: str) -> Match:
        return Match(names if release == "r-hits" else {"rec-1": "One"})

    def propose(match: Match) -> dict[str, Any]:
        changes = []
        for item, track in match.mapping.items():
            said: Any = item
            about = {"title": track.title, "artist": "Duo", "year": 1976}
            changes.append({"file": said["name"], "tags": [], "names": about})
            # As beets does: the file has the release's tags in memory from then on.
            said.update(about, album="Changed")
        return {"changes": changes}

    return sorted_out(
        made, heard, ask, lookup, propose, lambda i: i["name"], None, scores, 3, known
    )


def test_each_file_is_kept_with_how_it_was_recognised() -> None:
    items = [
        {"name": "a.mp3", "title": "one!", "artist": "duo", "album": "Mine"},
        {"name": "b.mp3", "title": "Something", "artist": "Duo"},
        {"name": "c.mp3", "title": "Two", "artist": "Duo"},
        {"name": "d.mp3"},
        {"name": "e.mp3", "mb_trackid": "rec-gone"},
    ]
    heard = {"a.mp3": ["rec-1"], "b.mp3": ["rec-1"]}
    found = found_by(items, heard, {"a.mp3": 0.61, "b.mp3": 0.62}, ())
    said = {f: (s["how"], s["score"], s["agrees"]) for f, s in found["files"].items()}
    assert said == {
        # The tags as they were before, not as the release has them.
        "a.mp3": ("sound", 0.61, True),
        "b.mp3": ("sound", 0.62, False),
        "c.mp3": ("tags", None, True),
    }
    assert found["unknown"] == ["d.mp3", "e.mp3"]
    [mine, _] = found["changes"]["r-album"]
    assert (mine["own"]["album"], mine["recordings"]) == ("Mine", ["rec-1"])
    assert found["files"]["c.mp3"]["of"] == "g-hits"


def test_an_album_others_of_the_folder_are_on_is_kept_for_one_song() -> None:
    """A song found by hand counts for a compilation offered already."""
    one = [{"name": "a.mp3"}]
    assert set(found_by(one, {"a.mp3": ["rec-1"]}, {}, ())["albums"]) == {"g-album"}
    both = found_by(one, {"a.mp3": ["rec-1"]}, {}, ["g-hits"])["albums"]
    assert both["g-hits"]["releases"]["r-hits"]["files"] == ["a.mp3"]


def test_a_file_is_the_track_the_user_said() -> None:
    """Whatever it was heard as, also where no one knew it; the others by what they are."""

    class Item(dict[str, Any]):
        __hash__ = object.__hash__  # type: ignore[assignment]

    named = {"a.mp3": "rec-1", "b.mp3": "rec-2", "c.mp3": ""}
    items = {n: Item(name=n) for n in named}
    files = {n: {"recordings": [r] if r else []} for n, r in named.items()}
    tracks = {"rec-1": "One", "rec-2": "Two", "rec-3": "Three"}

    def propose(match: Any) -> dict[str, Any]:
        its = match.mapping.items()
        return {"changes": [{"file": item["name"], "names": t.medium_index} for item, t in its]}

    def at(**pairs: list[int]) -> dict[str, int]:
        said = {f"{n}.mp3": spot for n, spot in pairs.items()}
        made = changed(items, files, "r", lambda *_: Match(tracks), propose, said or None)
        return {c["file"]: c["names"] for c in made}

    assert at() == {"a.mp3": 1, "b.mp3": 2}
    assert at(a=[1, 2], b=[1, 1], c=[1, 3]) == {"a.mp3": 2, "b.mp3": 1, "c.mp3": 3}
    # A track the release hasn't: that file is none of it.
    assert at(a=[1, 1], c=[2, 1]) == {"a.mp3": 1, "b.mp3": 2}


def of_one_name() -> tuple[dict[str, Any], dict[str, Any]]:
    """A song of one album and one of another that ask for one name in one folder."""
    one = change("a.mp3", "Harbour", "Ann", 1990)
    other = {**change("b.mp3", "Harbour", "Ann", 1990), "names": dict(one["names"])}
    found = known(one)
    found["changes"]["r-Other"] = [other]
    return found, other


def test_two_albums_that_ask_for_one_folder_each_keep_their_songs_of_one_name() -> None:
    found, _ = of_one_name()
    choices = Choices([("r-Harbour", ["a.mp3"]), ("r-Other", ["b.mp3"])], {}, [], {})
    plan = arranged(found, choices, "D", "in/D", TEMPLATE, {}, False)
    # Each goes to the folder it gets as it is written (applying._each_album_a_folder).
    assert [c["path"]["to"] for c in plan["changes"]] == ["Ann/1990 - Harbour/03 A.mp3"] * 2
    assert plan["loose"]["copies"] == []
    assert [p["files"] for p in plan["loose"]["parts"]] == [["a.mp3"], ["b.mp3"]]


def test_the_second_of_a_name_in_one_album_or_with_a_single_song_stays() -> None:
    found, other = of_one_name()
    # Two files of one album that are the one song.
    found["changes"]["r-Harbour"].append({**other, "file": "c.mp3"})
    both = Choices([("r-Harbour", ["a.mp3", "c.mp3"])], {}, [], {})
    plan = arranged(found, both, "D", "in/D", TEMPLATE, {}, False)
    assert (plan["loose"]["copies"], [c["file"] for c in plan["changes"]]) == (["c.mp3"], ["a.mp3"])
    # A single song of the name as an album's.
    single = Choices([("r-Harbour", ["a.mp3"])], {"b.mp3": ("albums", "g-Harbour")}, [], {})
    found["files"]["b.mp3"] = {**found["files"]["a.mp3"], "tagged": "r-Other"}
    row = found["albums"]["g-Harbour"]["releases"]["r-Harbour"]
    found["albums"]["g-Harbour"]["releases"]["r-Harbour"]["official"] = True
    found["albums"]["g-Harbour"]["releases"]["r-Other"] = {
        **row,
        "official": True,
        "files": ["b.mp3"],
    }
    plan = arranged(found, single, "D", "in/D", TEMPLATE, {}, False)
    assert plan["loose"]["copies"] == ["b.mp3"]


def match_of(*tracks: tuple[str, str]) -> Any:
    """A release's tracks, as beets has them: recording and title of each."""
    made = [SimpleNamespace(track_id=r, title=t) for r, t in tracks]
    return SimpleNamespace(mapping={}, extra_tracks=made)


def files_of(**songs: tuple[str, list[str]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Files by name, each with its title and the recordings it was heard as."""
    items = {n: {"title": t} for n, (t, _) in songs.items()}
    return items, {n: {"recordings": r} for n, (_, r) in songs.items()}


def test_each_file_gets_a_track_of_its_own_while_one_is_free() -> None:
    from gexis_curator.loose import _paired

    # One file heard as two recordings that are on the release, the studio's and a live one: the
    # other file has the second only. Each is on the track its name says.
    match = match_of(
        ("r-live", "Wind 4"), ("r-b2", "Wind 2"), ("r-b3", "Wind 3"), ("r-b1", "Wind 1")
    )
    items, files = files_of(
        **{"b1.mp3": ("Wind 1", ["r-b1", "r-live"]), "b4.mp3": ("Wind 4", ["r-live"])}
    )
    got = _paired(match, ["b1.mp3", "b4.mp3"], items, files)
    assert {n: t.title for n, t in got.items()} == {"b1.mp3": "Wind 1", "b4.mp3": "Wind 4"}
    # Two files that are one song only share a track.
    items, files = files_of(**{"a.mp3": ("Wind 2", ["r-b2"]), "b.mp3": ("Wind 2", ["r-b2"])})
    got = _paired(match, ["a.mp3", "b.mp3"], items, files)
    assert {n: t.track_id for n, t in got.items()} == {"a.mp3": "r-b2", "b.mp3": "r-b2"}


def test_a_recording_that_was_merged_is_known_by_its_title_and_a_stranger_by_nothing() -> None:
    from gexis_curator.loose import _paired

    match = match_of(("r-1", "One"), ("r-2", "Two"))
    items, files = files_of(**{"x.mp3": ("two", ["gone"]), "y.mp3": ("Other", ["nothing"])})
    got = _paired(match, ["x.mp3", "y.mp3"], items, files)
    assert {n: t.track_id for n, t in got.items()} == {"x.mp3": "r-2"}
