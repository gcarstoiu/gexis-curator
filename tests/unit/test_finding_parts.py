# SPDX-License-Identifier: GPL-3.0-or-later
"""The searches of the sheet that finds a release by hand (decision 0102), with MusicBrainz's
answers stood in, and files put on tracks by hand."""

from collections.abc import Callable
from typing import Any

import pytest

from gexis_curator import finding, matching


def release(
    rid: str, title: str, artist: str, group: str, tracks: int, date: str = "2008", **of: Any
) -> dict[str, Any]:
    kind = {"primary-type": of.get("type", "Album"), "secondary-types": of.get("second", [])}
    return {
        "id": rid,
        "title": title,
        "status": "Official",
        "date": date,
        "artist-credit": [{"name": artist, "artist": {"id": "duo"}}],
        "release-group": {"id": group, "title": title, **kind},
        "media": [{"track-count": tracks}],
    }


LANTERNS = [
    release("l1", "Paper Lanterns", "Example Duo", "lanterns", 6, "2009-05-01"),
    release("l2", "Paper Lanterns", "Example Duo", "lanterns", 8, "2008-02"),
]
LIVE = release("v1", "Paper Lanterns (live)", "Example Duo", "live", 9, second=["Live"])
SMALL = release("s1", "Small Hours", "Example Duo", "small", 6, "2014", type="EP")
KITCHEN = release("k1", "Kitchen Songs", "Example Duo", "kitchen", 10, "2003")


class Asked:
    """MusicBrainz stood in: an answer for each search, and what was asked."""

    def __init__(self, answer: Callable[[str, dict[str, Any]], Any]) -> None:
        self.answer = answer
        self.asked: list[tuple[str, str]] = []

    def get(self, path: str, **params: Any) -> dict[str, Any]:
        self.asked.append((path, str(params.get("query") or params.get("inc"))))
        return dict(self.answer(path, params))


@pytest.fixture
def musicbrainz(monkeypatch: pytest.MonkeyPatch) -> Callable[[Any], Asked]:
    def stand_in(answer: Callable[[str, dict[str, Any]], Any]) -> Asked:
        asked = Asked(answer)
        monkeypatch.setattr(finding, "_asked", lambda _params, _slots: asked)
        return asked

    return stand_in


def search(artist: str, album: str = "", files: int = 6, by: str | None = None) -> dict[str, Any]:
    params = {"artist": artist, "album": album, "files": files, "by": by}
    slots: Any = None
    return finding.search("Folder", params, slots)


def test_albums_by_the_names_typed(musicbrainz: Callable[[Any], Asked]) -> None:
    asked = musicbrainz(lambda _p, _q: {"releases": [LIVE, *LANTERNS]})
    found = search("Example Duo", "Paper Lanterns")
    assert asked.asked == [("release", "artist:(Example AND Duo) AND release:(Paper Lanterns)")]
    # The nearest name first; an album's releases are its editions, and its year the first's.
    assert [(a["title"], a["editions"], a["tracks"]) for a in found["albums"]] == [
        ("Paper Lanterns", 2, 6),
        ("Paper Lanterns (live)", 1, 9),
    ]
    first, live = found["albums"]
    assert (first["fits"], first["year"], first["artist"]) == (True, 2008, "Example Duo")
    assert (live["fits"], live["second"]) == (False, ["Live"])


def test_a_name_spelled_wrong_is_searched_for_loosely(musicbrainz: Callable[[Any], Asked]) -> None:
    def answer(_path: str, params: dict[str, Any]) -> dict[str, Any]:
        return {"releases": LANTERNS if "~" in params["query"] else []}

    asked = musicbrainz(answer)
    assert [a["group"] for a in search("Exmple Duo", "Paper Lantrens")["albums"]] == ["lanterns"]
    assert asked.asked[1] == (
        "release",
        "artist:((Exmple OR Exmple~2) AND (Duo OR Duo~1))"
        " AND release:((Paper OR Paper~1) (Lantrens OR Lantrens~2))",
    )
    # An album alone, of namesakes the one with the most editions first.
    other = release("o1", "Paper Lanterns", "Somebody", "other", 6)
    asked = musicbrainz(lambda _p, _q: {"releases": [other, *LANTERNS]})
    assert [a["group"] for a in search("", "Paper Lanterns")["albums"]] == ["lanterns", "other"]
    assert asked.asked == [("release", "release:(Paper Lanterns)")]


def test_an_artist_alone_lists_all_their_albums(musicbrainz: Callable[[Any], Asked]) -> None:
    duo = {"id": "duo", "name": "Example Duo", "score": 90, "disambiguation": "folk"}
    others = [
        {"id": "tribute", "name": "Example Duo Tribute", "score": 100},
        {"id": "jazz", "name": "Example Duo", "score": 60, "disambiguation": "jazz, Norway"},
    ]

    def answer(path: str, params: dict[str, Any]) -> dict[str, Any]:
        if path == "artist":
            return {"artists": [others[0], duo, others[1]]}
        every = [KITCHEN, LIVE, SMALL, *LANTERNS]
        return {"count": len(every), "releases": every[params.get("offset", 0) :][:3]}

    asked = musicbrainz(answer)
    found = search("example duo")
    assert found["artist"] == {"id": "duo", "name": "Example Duo", "about": "folk"}
    assert found["others"] == [{"id": "jazz", "name": "Example Duo", "about": "jazz, Norway"}]
    # Those with as many tracks as the folder has files first, then by year.
    assert [(a["group"], a["fits"]) for a in found["albums"]] == [
        ("lanterns", True),
        ("small", True),
        ("kitchen", False),
        ("live", False),
    ]
    assert found["unread"] == 0 and len(asked.asked) == 3
    assert asked.asked[1][1].startswith("arid:duo AND NOT status:(bootleg")
    # The other artist of that name, chosen.
    assert search("Example Duo", by="jazz")["artist"]["id"] == "jazz"
    musicbrainz(lambda _p, _q: {"artists": []})
    assert search("Nobody")["albums"] == []


def test_an_artist_with_more_than_is_read_still_shows_what_fits(
    musicbrainz: Callable[[Any], Asked], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(finding, "PAGES", 1)

    def answer(path: str, params: dict[str, Any]) -> dict[str, Any]:
        if path == "artist":
            return {"artists": [{"id": "duo", "name": "Example Duo"}]}
        fits = "tracks:6" in params["query"]
        return {"count": 900, "releases": [SMALL] if fits else [KITCHEN]}

    musicbrainz(answer)
    found = search("Example Duo")
    assert [a["group"] for a in found["albums"]] == ["small", "kitchen"]
    assert found["unread"] == 898


def test_who_the_sound_says_a_folder_is_by(musicbrainz: Callable[[Any], Asked]) -> None:
    by = {"a": "Example Duo", "b": "Example Duo", "c": "Someone", "d": "Another"}

    def answer(path: str, _params: dict[str, Any]) -> dict[str, Any]:
        return {"artist-credit": [{"name": by[path.removeprefix("recording/")]}]}

    asked = musicbrainz(answer)
    slots: Any = None

    def heard(*recordings: str) -> str:
        files = {f"{n}.mp3": [r] if r else [] for n, r in enumerate(recordings)}
        return str(finding.heard("Folder", {"heard": files}, slots)["artist"])

    assert heard("a", "", "b", "c") == "Example Duo" and len(asked.asked) == 3
    assert heard("d") == "Another"
    # Each by someone else: a compilation says no one.
    assert heard("a", "c", "d") == "" and heard("") == ""


def test_editions_the_best_fit_first(
    musicbrainz: Callable[[Any], Asked], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Match:
        def __init__(self, rid: str, distance: float) -> None:
            self.info = type("Info", (), {"album_id": rid})
            self.distance = distance

    listed = [
        {"id": "promo", "status": "Promotion", "date": "2007"},
        {"id": "later", "status": "Official", "date": "2018"},
        {"id": "first", "status": "Official", "date": "2008-02"},
        {"id": "longer", "status": "Official", "date": "2008"},
    ]
    musicbrainz(lambda _p, q: {"releases": [] if q["offset"] else listed, "release-count": 5})

    class Folder:
        def __init__(self, items: Any, heard: Any, subject: str, said: Any) -> None:
            assert (subject, said, heard) == ("Folder", {"artist": "Duo"}, {"01.mp3": ["rec"]})

        def editions(self, given: Any) -> list[Any]:
            far = {"longer": 0.2}
            return [Match(str(r["id"]), far.get(str(r["id"]), 0.0)) for r in given]

    monkeypatch.setattr(matching, "_Folder", Folder)
    monkeypatch.setattr(matching, "_items", lambda *_a: [])
    params = {"root": "/", "group": "g", "said": {"artist": "Duo"}, "heard": {"01.mp3": ["rec"]}}
    slots: Any = None
    with pytest.raises(matching.Failed, match="None of its files"):
        finding.editions("Folder", params, slots)
    monkeypatch.setattr(matching, "describe", lambda m, _h: m.info.album_id)
    monkeypatch.setattr(matching, "_items", lambda *_a: [{"curator_name": "01.mp3", "length": 9}])
    found = finding.editions("Folder", params, slots)
    # Of those as near, an official one, and the first.
    assert found["editions"] == ["first", "later", "promo", "longer"]
    assert (found["total"], found["files"]) == (5, [{"file": "01.mp3", "length": 9.0}])


def test_files_on_the_tracks_the_user_gave_them() -> None:
    from beets.autotag import Source
    from beets.autotag.distance import Distance
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import AlbumMatch
    from beets.library import Item

    items = [Item(path=f"/x/{n}.mp3".encode(), title=n, length=1.0) for n in "abc"]
    tracks = [
        TrackInfo(title=t, track_id=t, index=n, medium=1, medium_index=n, length=1.0)
        for n, t in enumerate(("a", "b", "c"), 1)
    ]

    def paired(pairs: dict[str, Any]) -> tuple[dict[str, str], list[str], list[str], float]:
        info = AlbumInfo(tracks=tracks, album="Lamps", album_id="r", artist="Duo")
        on = {items[0]: tracks[0], items[1]: tracks[1]}
        match = AlbumMatch(Distance(), info, on, [items[2]], [tracks[2]])
        matching._paired(match, pairs, Source.from_items(items))
        return (
            {matching._name(i): str(t.title) for i, t in match.mapping.items()},
            [matching._name(i) for i in match.extra_items],
            [str(t.title) for t in match.extra_tracks],
            float(match.distance),
        )

    whole = paired({"c.mp3": [1, 3]})
    assert whole[:3] == ({"a.mp3": "a", "b.mp3": "b", "c.mp3": "c"}, [], [])
    # A file on another's track leaves that one without; a file on none stays where it is.
    moved = paired({"c.mp3": [1, 2]})
    assert moved[:3] == ({"a.mp3": "a", "c.mp3": "b"}, ["b.mp3"], ["c"])
    assert paired({"a.mp3": None})[:3] == ({"b.mp3": "b"}, ["a.mp3", "c.mp3"], ["a", "c"])
    # What it scores is what it is now.
    assert whole[3] < moved[3]
    with pytest.raises(matching.Failed, match="have changed"):
        paired({"a.mp3": [1, 9]})
    with pytest.raises(matching.Failed, match="on a track"):
        paired({"a.mp3": None, "b.mp3": None, "c.mp3": None})
