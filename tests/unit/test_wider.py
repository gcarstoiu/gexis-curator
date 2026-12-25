# SPDX-License-Identifier: GPL-3.0-or-later
"""What else says which release a folder is, where its tags' names don't (decision 0103)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from gexis_curator import matching, wider


@pytest.mark.parametrize(
    ("folder", "said"),
    [
        ("Example Duo/Paper Lanterns (2008)", ("Example Duo", "Paper Lanterns", 2008)),
        ("Example Duo/2008 - Paper Lanterns", ("Example Duo", "Paper Lanterns", 2008)),
        ("Example Duo/[2008] Paper Lanterns {CAT 12}", ("Example Duo", "Paper Lanterns", 2008)),
        ("Example Duo - Paper Lanterns [FLAC]", ("Example Duo", "Paper Lanterns", 0)),
        ("Rock/Example Duo - 2008 - Paper Lanterns", ("Example Duo", "Paper Lanterns", 2008)),
        ("Example_Duo-Paper_Lanterns-WEB-2008-GRP", ("Example Duo", "Paper Lanterns", 2008)),
        ("Example Duo/Paper Lanterns/CD1", ("Example Duo", "Paper Lanterns", 0)),
        ("Example Duo/1999 (1982) [24bit 96kHz]", ("Example Duo", "1999", 1982)),
        ("Example Duo/Paper Lanterns (Live)", ("Example Duo", "Paper Lanterns (Live)", 0)),
        ("Paper Lanterns", ("", "Paper Lanterns", 0)),
        ("", ("", "", 0)),
    ],
)
def test_a_folder_s_name_says_its_artist_album_and_year(
    folder: str, said: tuple[str, str, int]
) -> None:
    assert wider.of_folder(folder) == said


@pytest.mark.parametrize(
    ("names", "said"),
    [
        (["01 - First.mp3", "02 - Second.mp3"], [(1, "First"), (2, "Second")]),
        (["1-01 First.mp3", "2-01 Second.mp3"], [(1, "First"), (1, "Second")]),
        (["CD1/101 First.mp3", "CD2/201 Second.mp3"], [(1, "First"), (1, "Second")]),
        (
            ["Duo - Lamps - 01 - First.mp3", "Duo - Lamps - 02 - Second.mp3"],
            [(1, "First"), (2, "Second")],
        ),
        (["01 Duo - First.mp3", "02 Duo - Second.mp3"], [(1, "First"), (2, "Second")]),
        (["01_first_light.mp3", "02_paper_boats.mp3"], [(1, "first light"), (2, "paper boats")]),
        (["Track 01.mp3", "Track 02.mp3"], [(1, ""), (2, "")]),
        (["01.mp3", "02.mp3"], [(1, ""), (2, "")]),
        # A title that starts with a number, in a folder whose files aren't numbered.
        (["7 Days.mp3", "Hello.mp3", "Goodbye.mp3"], [(0, "7 Days"), (0, "Hello"), (0, "Goodbye")]),
    ],
)
def test_a_file_s_name_says_its_track_and_title(names: list[str], said: list[Any]) -> None:
    assert list(wider.of_files(names).values()) == said


def test_a_tag_that_says_nothing() -> None:
    nothing = ["", None, "Unknown Artist", "<Unknown>", "[unknown album]", "Track 01", "Titel 3"]
    assert all(wider.blank(name) for name in nothing)
    assert not any(wider.blank(name) for name in ["The Unknown", "Track", "Untitled", "1999", "1"])


def test_an_album_with_guests_is_its_artist_s() -> None:
    def tags(*artists: str, **every: Any) -> list[dict[str, Any]]:
        return [{"artist": a, **every} for a in artists]

    assert wider.one_artist(tags("Example Duo", "Example Duo feat. A Friend", "Example Duo"))
    assert wider.one_artist(tags("Example Duo (ft. A)", "Example Duo Featuring B", "Someone"))
    # Its album artist says so, whoever each track names.
    assert wider.one_artist(tags("One", "Two", "Three", albumartist="Example Duo"))
    assert not wider.one_artist(tags("One", "Two", "Three"))
    assert not wider.one_artist(tags("One", "One", "One", albumartist="Various Artists"))
    assert not wider.one_artist(tags("One", "One", "Two", comp=True))


def group(name: str, *releases: str, second: bool = False) -> dict[str, Any]:
    return {
        "group": name,
        "title": name,
        "type": "Album",
        "second": second,
        "date": "2008",
        "official": True,
        "releases": {r: {"official": True, "date": "2008", "tracks": 6} for r in releases},
    }


class Asked:
    """MusicBrainz stood in: the albums each recording is on, and what it was asked."""

    def __init__(self, on: dict[str, list[dict[str, Any]]]) -> None:
        self.on = on
        self.asked: list[str] = []

    def albums(self, recording: str, pages: int) -> dict[str, Any]:
        self.asked.append(recording)
        return {g["group"]: g for g in self.on.get(recording, [])}


def test_the_album_most_of_the_sound_is_on() -> None:
    lanterns, best_of = group("Lanterns", "r1"), group("Best of", "r2", second=True)
    single = group("A single", "r3")
    on = {f"rec-{i}": [best_of, lanterns] for i in range(10)}
    on["rec-0"].append(single)
    ask: Any = Asked(on)
    heard: dict[str, list[str] | None] = {f"{i:02d}.mp3": [f"rec-{i}"] for i in range(10)}
    # The album before a compilation that has them all too; never one that few of them are on.
    assert [g["group"] for g in wider.by_sound(ask, heard)] == ["Lanterns", "Best of"]
    # Asked for a few of the files, from the first to the last.
    assert ask.asked == ["rec-0", "rec-3", "rec-6", "rec-9"]
    # A recording MusicBrainz has on no release: the next AcoustID names for the file.
    ask = Asked(on)
    assert wider.by_sound(ask, {"a.mp3": ["gone", "rec-1"], "b.mp3": [], "c.mp3": None})
    assert ask.asked == ["gone", "rec-1"]
    assert wider.by_sound(ask, {}) == []


def test_names_spelled_slightly_differently() -> None:
    def release(rid: str, title: str, artist: str, of: str) -> dict[str, Any]:
        return {
            "id": rid,
            "title": title,
            "status": "Official",
            "artist-credit": [{"name": artist}],
            "release-group": {"id": of, "title": title, "primary-type": "Album"},
            "media": [{"track-count": 6}],
        }

    asked: list[str] = []

    class Search:
        def get(self, path: str, **params: Any) -> dict[str, Any]:
            asked.append(params["query"])
            return {
                "releases": [
                    release("1", "Lantern Paper", "Example Trio", "other"),
                    release("2", "Paper Lanterns", "Example Duo", "right"),
                    release("3", "Paper Lanterns", "Somebody Else", "namesake"),
                ]
            }

    ask: Any = Search()
    found = wider.by_names(ask, "Exmple Duo", "Paper Lantrens (Deluxe)")
    assert [g["group"] for g in found] == ["right"]
    assert asked == ["artist:(Exmple~2 AND Duo~1) AND release:(Paper~1 Lantrens~2)"]
    assert wider.by_names(ask, "", "Paper Lanterns") == [] and len(asked) == 1


# With beets -----------------------------------------------------------------------------


def files(*names: str, **tags: Any) -> list[Any]:
    from beets.library import Item

    return [Item(path=f"/x/{n}".encode(), length=200.0, **tags) for n in names]


def test_a_folder_without_tags_is_looked_for_by_its_names() -> None:
    items = files("01 - First Light.mp3", "02 - Paper Boats.mp3")
    folder = matching._Folder(items, {}, "Example Duo/2008 - Paper Lanterns")
    source = folder.source
    assert (source.artist, source.name, source.data.year) == ("Example Duo", "Paper Lanterns", 2008)
    assert (source.data.artist, source.data.album) == ("Example Duo", "Paper Lanterns")
    with matching._hearing({}, items):
        assert [(i.track, i.title) for i in items] == [(1, "First Light"), (2, "Paper Boats")]
    # What is written is still worked out from what the files say themselves.
    assert [(i.track, i.title) for i in items] == [(0, ""), (0, "")]


def test_tags_come_before_the_folder_s_name_and_typed_names_before_both() -> None:
    tagged = files("01.mp3", artist="Exmple Duo", album="Paper Lantrens", title="A", year=2009)
    folder = matching._Folder(tagged, {}, "Else/2008 - Other")
    assert (folder.source.artist, folder.source.name) == ("Exmple Duo", "Paper Lantrens")
    assert folder.source.data.year == 2009
    said = matching._Folder(tagged, {}, "", {"artist": "Example Duo", "album": None})
    assert (said.source.artist, said.source.name) == ("Example Duo", "Paper Lantrens")
    assert said.source.data.artist == "Example Duo" and tagged[0].artist == "Exmple Duo"


def test_an_album_with_a_guest_is_not_looked_for_among_various_artists() -> None:
    names = ("01.mp3", "02.mp3", "03.mp3")
    items = files(*names, artist="Example Duo", album="Lamps", title="A")
    items[1]["artist"] = "Example Duo feat. A Friend"
    assert matching._Folder(items, {}).source.va_likely is False
    for item, artist in zip(items, ("One", "Two", "Three"), strict=True):
        item["artist"] = artist
    assert matching._Folder(items, {}).source.va_likely is True


# The order of the search -----------------------------------------------------------------


def match(release: str, distance: float, album: str = "", extra: int = 0, **info: Any) -> Any:
    from beets.autotag.distance import Distance
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import AlbumMatch

    items = files("01.mp3", artist="Example Duo", album="Lamps", title="A")
    track = TrackInfo(title="A", track_id=f"{release}-t", index=1, length=200.0)
    found = Distance()
    found.add("album", distance)
    about = {"album": "Lamps", "releasegroup_id": album or release, "data_source": "MusicBrainz"}
    whole = AlbumInfo(tracks=[track], album_id=release, artist="Example Duo", **{**about, **info})
    more = [TrackInfo(title="B", track_id="b", index=n + 2) for n in range(extra)]
    return AlbumMatch(found, whole, {items[0]: track}, [], more)


class Looked:
    """A folder stood in: what each search of it gives, and what was asked."""

    def __init__(self, named: list[Any], **more: Any) -> None:
        self.named, self.more = named, more
        self.asked: list[str] = []
        self.recordings: dict[str, Any] = more.get("heard", {})
        source = matching._Folder(files("01.mp3", artist="Example Duo", album="Lamps"), {}).source
        self.source = more.get("source", source)

    def found(self, first: bool | None, release: str | None = None) -> list[Any]:
        self.asked.append(f"release {release}" if release else "names" if first else "others")
        if release:
            return [match(release, 0.0, "right")]
        return self.named if first else self.more.get("others", [])

    def editions(self, listed: Any) -> list[Any]:
        return list(listed)


@pytest.fixture
def wide(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    gives: dict[str, Any] = {"sound": [], "names": [], "editions": {}, "asked": []}

    def by_sound(_ask: Any, _heard: Any) -> list[Any]:
        gives["asked"].append("sound")
        return list(gives["sound"])

    def by_names(_ask: Any, _artist: str, _album: str) -> list[Any]:
        gives["asked"].append("names")
        return list(gives["names"])

    def editions(_ask: Any, of: str) -> tuple[list[Any], int]:
        gives["asked"].append(of)
        return gives["editions"].get(of, []), 0

    monkeypatch.setattr(wider, "by_sound", by_sound)
    monkeypatch.setattr(wider, "by_names", by_names)
    monkeypatch.setattr(wider, "editions", editions)
    yield gives


def looked(folder: Any) -> list[tuple[str, float]]:
    found = matching._looked_for(folder, {}, 0.04)
    return [(m.info.album_id, round(float(m.distance), 2)) for m in found]


def test_a_sure_match_that_holds_every_file_asks_nothing_more(wide: dict[str, Any]) -> None:
    folder = Looked([match("r1", 0.0, "right")])
    assert looked(folder) == [("r1", 0.0)]
    assert folder.asked == ["names"] and wide["asked"] == []


def test_every_edition_of_an_album_nearly_right_is_looked_at(wide: dict[str, Any]) -> None:
    # Sure of the album, but it has a track more than the folder: another edition may not.
    folder = Looked([match("bonus", 0.02, "right", extra=1)])
    wide["editions"]["right"] = [
        match("bonus", 0.02, "right", extra=1),
        match("first", 0.0, "right"),
    ]
    assert looked(folder) == [("first", 0.0), ("bonus", 0.02)]
    # The one that is sure is looked up by itself, for the credits a list doesn't give.
    assert folder.asked == ["names", "release first"] and wide["asked"] == ["right"]


def test_a_match_far_off_is_looked_for_by_sound_then_by_names(wide: dict[str, Any]) -> None:
    folder = Looked([match("wrong", 0.4, "other")], others=[match("d", 0.3, data_source="Discogs")])
    wide["sound"] = [group("right", "r1")]
    wide["editions"]["right"] = [match("r1", 0.1, "right")]
    assert looked(folder) == [("r1", 0.1), ("d", 0.3), ("wrong", 0.4)]
    assert wide["asked"] == ["sound", "right", "other"] and folder.asked == ["names", "others"]
    # Nothing heard: by names nearly the same. Nothing found at all isn't a failure.
    wide.update(sound=[], names=[group("right", "r1")], asked=[])
    assert looked(Looked([])) == [("r1", 0.1)]
    assert wide["asked"] == ["sound", "names", "right"]
    wide.update(names=[], asked=[])
    assert looked(Looked([])) == []


def test_what_was_heard_overrules_a_near_match(wide: dict[str, Any]) -> None:
    folder = Looked([match("namesake", 0.1, "other")], heard={"01.mp3": ["elsewhere"]})
    wide["sound"] = [group("right", "r1")]
    wide["editions"]["right"] = [match("r1", 0.12, "right")]
    assert looked(folder) == [("namesake", 0.1), ("r1", 0.12)]
    assert wide["asked"] == ["sound", "right", "other"]


def test_one_album_leaves_a_place_for_others() -> None:
    of_one = [match(f"r{i}", 0.1 + i / 100, "one") for i in range(6)]
    other = match("x", 0.3, "two")
    kept = [m.info.album_id for m in matching._shortlist([*of_one, other, of_one[0]])]
    assert kept == ["r0", "r1", "r2", "r3", "x"]


def test_a_listed_release_is_read_as_one_looked_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from beetsplug.musicbrainz import MusicBrainzPlugin

    plugin = MusicBrainzPlugin()
    monkeypatch.setitem(matching._ready, "sources", [plugin])
    credit = [
        {
            "name": "Example Duo",
            "joinphrase": "",
            "artist": {"id": "a", "name": "Example Duo", "sort-name": "Example Duo"},
        }
    ]
    about: dict[str, Any] = {
        "title": "Lamps",
        "status": "Official",
        "disambiguation": "",
        "asin": None,
        "barcode": None,
        "artist-credit": credit,
        "label-info": [],
        "release-events": [],
        "date": "2008",
        "country": "DE",
        "text-representation": {"language": "eng", "script": "Latn"},
        "release-group": {
            "id": "right",
            "title": "Lamps",
            "primary-type": "Album",
            "secondary-types": [],
            "first-release-date": "2008",
            "disambiguation": "",
        },
    }

    def track(rid: str, n: int, title: str) -> dict[str, Any]:
        own = {"title": title, "length": 200000, "artist-credit": credit}
        recording = {**own, "id": f"rec-{title}", "disambiguation": "", "video": False}
        return {**own, "id": f"{rid}-{n}", "position": n, "number": str(n), "recording": recording}

    def release(rid: str, *titles: str) -> dict[str, Any]:
        tracks = [track(rid, n, title) for n, title in enumerate(titles, 1)]
        medium = {"format": "CD", "title": "", "position": 1, "tracks": tracks}
        return {"id": rid, "media": [medium], **about}

    items = files("01.mp3", "02.mp3", artist="Example Duo", album="Lamps")
    items[0].update({"title": "A", "track": 1})
    items[1].update({"title": "B", "track": 2})
    folder = matching._Folder(items, {})
    listed = [
        release("long", "A", "B", "C"),
        release("same", "A", "B"),
        {"id": "bare", "media": []},
    ]
    found = {m.info.album_id: m for m in folder.editions(listed)}
    assert float(found["same"].distance) == 0.0 and len(found["long"].extra_tracks) == 1
    shown = matching.describe(found["same"], {})
    assert (shown["release_group"], shown["country"], shown["media"], shown["tracks"]) == (
        "right",
        "DE",
        "CD",
        2,
    )
