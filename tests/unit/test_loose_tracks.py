# SPDX-License-Identifier: GPL-3.0-or-later
"""Which album each loose track goes with, and what each way writes (decision 0097)."""

from typing import Any

import pytest

from gexis_curator.arranging import arranged, homes_of, settled
from gexis_curator.loose import Asked, assigned, groups_of, plain, plainest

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


def chosen(files: dict[str, dict[str, Any]], on: dict[str, list[dict[str, Any]]]) -> dict[str, str]:
    held = {recording: groups_of(releases) for recording, releases in on.items()}
    return {f: g["release"] for g in assigned(files, held) for f in g["files"]}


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


def test_an_album_most_of_which_is_there_takes_its_tracks() -> None:
    """Five tracks of a ten-track compilation, each also on an album of its own."""
    on = {f"rec{n}": [release(f"r{n}", f"g{n}", f"Own {n}", date="1960"), HITS] for n in range(5)}
    files = {f"{n}.mp3": {"recordings": [f"rec{n}"], "album": None} for n in range(5)}
    assert set(chosen(files, on).values()) == {"r-hits"}
    [group] = assigned(files, {r: groups_of(x) for r, x in on.items()})
    assert (group["whole"], group["tracks"]) == (True, 10)
    # Four of them are less than half of it: each goes with its own.
    del files["4.mp3"]
    assert chosen(files, on) == {f"{n}.mp3": f"r{n}" for n in range(4)}


def test_a_recording_on_nothing_is_not_placed() -> None:
    assert assigned({"a.mp3": {"recordings": ["gone"], "album": "x"}}, {"gone": {}}) == []
    assert assigned({"a.mp3": {"recordings": [], "album": "x"}}, {}) == []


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


def group(*changes: dict[str, Any], whole: bool = False) -> dict[str, Any]:
    names = changes[0]["names"]
    return {
        "release": f"r-{names['album']}",
        "title": names["album"],
        "artist": names["albumartist"],
        "year": names["year"],
        "tracks": 4,
        "files": [c["file"] for c in changes],
        "whole": whole,
    }


ONE, TWO, TEN = (
    change("2 dawn.mp3", "Early", "Ann", 1990),
    change("10 dusk.mp3", "Late", "Ben", 1991),
    change("1 noon.flac", "Middle", "Ann", 1992),
)
FOUND = {"groups": [group(ONE), group(TWO), group(TEN)], "changes": [ONE, TWO, TEN], "unknown": []}


def tags_of(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["file"]: {t["field"]: t["to"] for t in c["tags"]} for c in plan["changes"]}


def test_kept_together_each_is_numbered_in_the_order_of_the_files() -> None:
    plan = arranged(FOUND, "together", "Downloads", "in/Downloads", TEMPLATE, {}, False)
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


def test_a_track_added_to_a_collection_changes_no_other() -> None:
    mine = {
        "album": "Downloads",
        "albumartist": "Various Artists",
        "albumartists": ["Various Artists"],
        "albumartist_sort": "Various Artists",
        "albumtype": "compilation",
        "albumtypes": ["compilation"],
        "comp": True,
        "mb_albumartistid": "89ad4ac3-39f7-470e-963a-56509c546377",
        "mb_albumartistids": ["89ad4ac3-39f7-470e-963a-56509c546377"],
    }
    there = [
        {**ONE, "tags": [], "own": {**mine, "track": 1}},
        {**TWO, "tags": [], "own": {**mine, "track": 2}},
    ]
    groups = [group(c) for c in there]
    before = arranged(FOUND, "together", "Downloads", "Downloads", TEMPLATE, {}, False)
    alone = {"groups": groups, "changes": there, "unknown": []}
    assert settled(alone, before, "Downloads", TEMPLATE, {}, False)
    more = {"groups": [*groups, group(TEN)], "changes": [*there, TEN], "unknown": []}
    assert not settled(more, before, "Downloads", TEMPLATE, {}, False)
    plan = arranged(more, "together", "Downloads", "Downloads", TEMPLATE, {}, False)
    assert {f: t.get("track") for f, t in tags_of(plan).items() if t} == {"1 noon.flac": 3}


def test_each_in_its_own_album_and_by_artist() -> None:
    plan = arranged(FOUND, "albums", "", "Downloads", TEMPLATE, {}, False)
    assert {c["file"]: c["path"]["to"] for c in plan["changes"]} == {
        "2 dawn.mp3": "Ann/1990 - Early/03 2 Dawn.mp3",
        "10 dusk.mp3": "Ben/1991 - Late/03 10 Dusk.mp3",
        "1 noon.flac": "Ann/1992 - Middle/03 1 Noon.flac",
    }
    assert tags_of(plan)["2 dawn.mp3"]["mb_albumid"] == "r-Early"
    plan = arranged(FOUND, "artist", "", "Downloads", TEMPLATE, {}, False)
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


def test_a_track_of_a_compilation_is_filed_under_its_own_artist() -> None:
    theirs = change("song.mp3", "Hits", "Cal", 1980)
    theirs["names"]["albumartist"] = "Various Artists"
    found = {"groups": [group(theirs)], "changes": [theirs], "unknown": []}
    plan = arranged(found, "artist", "", "Downloads", TEMPLATE, {}, False)
    assert plan["changes"][0]["path"]["to"] == "Cal/Loose tracks/Song.mp3"


def test_the_second_of_two_files_of_one_track_stays() -> None:
    again = {**ONE, "file": "dawn copy.mp3"}
    found = {"groups": [group(ONE, again)], "changes": [ONE, again], "unknown": []}
    plan = arranged(found, "albums", "", "Downloads", TEMPLATE, {}, False)
    assert [c["file"] for c in plan["changes"]] == ["2 dawn.mp3"]
    assert plan["loose"]["copies"] == ["dawn copy.mp3"]


def test_an_album_nearly_whole_is_apart_unless_the_user_says_otherwise() -> None:
    four = [change(f"{n}.mp3", "Whole", "Duo", 2001) for n in range(3)]
    for n, each in enumerate(four):
        each["names"]["track"] = n + 1
    found = {
        "groups": [group(*four, whole=True), group(ONE)],
        "changes": [*four, ONE],
        "unknown": [],
    }
    plan = arranged(found, "together", "Downloads", "Downloads", TEMPLATE, {}, False)
    assert [(p["kind"], len(p["files"])) for p in plan["loose"]["parts"]] == [
        ("album", 3),
        ("together", 1),
    ]
    plan = arranged(found, "together", "Downloads", "Downloads", TEMPLATE, {}, False, [])
    assert [(p["kind"], len(p["files"])) for p in plan["loose"]["parts"]] == [("together", 4)]


def album_lacking(folder: str, *recordings: str, **more: Any) -> dict[str, Any]:
    missing = [{"track": n + 4, "disc": 1, "recording": r} for n, r in enumerate(recordings)]
    said = {"release": f"in-{folder}", "title": folder, "artist": "Ann", "year": 1985, "discs": 1}
    return {"folder": folder, "to": folder, **said, "missing": missing, **more}


def test_a_track_an_album_in_library_misses_goes_there() -> None:
    each = [{**c, "recordings": [f"rec-{c['file'][0]}"]} for c in (ONE, TWO, TEN)]
    again = {**each[0], "file": "3 dawn again.mp3"}
    found = {**FOUND, "changes": [*each, again], "groups": [group(each[0], again), group(TWO)]}
    [home] = homes_of(found, [album_lacking("Ann/First", "rec-2", "rec-none")])
    # One file for the track it misses; the other file of it is left with the rest.
    assert home["tracks"] == [{"file": "2 dawn.mp3", "track": 4, "disc": 1}]
    plan = arranged(found, "together", "Downloads", "Downloads", TEMPLATE, {}, False, None, [home])
    first = plan["changes"][0]
    assert first["path"]["to"] == "Ann/First/04 2 Dawn.mp3"
    assert first["home"] == {"release": "in-Ann/First", "track": 4, "disc": 1}
    # Only what is the track's own: the album's tags come from the tracks beside it.
    assert {t["field"] for t in first["tags"]} == {"title", "artist"}
    assert [(p["kind"], p["files"]) for p in plan["loose"]["parts"]] == [
        ("home", ["2 dawn.mp3"]),
        ("together", ["3 dawn again.mp3", "10 dusk.mp3"]),
    ]


def test_two_albums_missing_one_track_don_t_both_get_it() -> None:
    each = [{**ONE, "recordings": ["rec", "other"]}]
    found = {"changes": each, "groups": [group(ONE)], "unknown": []}
    lacking = [album_lacking("A", "rec"), album_lacking("B", "rec")]
    assert [h["folder"] for h in homes_of(found, lacking)] == ["A"]


def test_what_is_left_of_a_nearly_whole_album_may_be_too_little() -> None:
    four = [
        {**change(f"{n}.mp3", "Whole", "Duo", 2001), "recordings": [f"rec-{n}"]} for n in range(3)
    ]
    for n, each in enumerate(four):
        each["names"]["track"] = n + 1
    found = {"changes": four, "groups": [group(*four, whole=True)], "unknown": []}
    homes = homes_of(found, [album_lacking("In Library", "rec-0")])
    plan = arranged(found, "together", "D", "D", TEMPLATE, {}, False, None, homes)
    assert [(p["kind"], len(p["files"])) for p in plan["loose"]["parts"]] == [
        ("home", 1),
        ("together", 2),
    ]
