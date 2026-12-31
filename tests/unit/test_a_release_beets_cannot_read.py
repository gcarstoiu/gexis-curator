# SPDX-License-Identifier: GPL-3.0-or-later
"""One release that can't be read costs itself, never the folder; a service that is busy is
told from it."""

from types import SimpleNamespace
from typing import Any

import pytest
from test_loose_tracks import ALBUM, HITS, Match, release

from gexis_curator import loose, matching, wider
from gexis_curator.loose import groups_of, sorted_out

CREDIT = [
    {"name": "Duo", "joinphrase": "", "artist": {"id": "a", "name": "Duo", "sort-name": "Duo"}}
]


def box(rid: str, tracks: int) -> dict[str, Any]:
    """A box as MusicBrainz gives it: CDs of music and a disc nobody listed the tracks of, which
    has a count of 0 and no "tracks" (five official releases of over 500 tracks have one)."""

    def track(n: int) -> dict[str, Any]:
        own = {"title": f"Song {n}", "length": 200000, "artist-credit": CREDIT}
        about = {"disambiguation": "", "video": False, "aliases": []}
        return {
            **own,
            "id": f"{rid}-{n}",
            "position": n,
            "number": str(n),
            "recording": {**own, **about, "id": f"rec-{n}"},
        }

    return {
        "id": rid,
        "title": "Everything",
        "status": "Official",
        "disambiguation": "",
        "asin": None,
        "barcode": None,
        "artist-credit": CREDIT,
        "label-info": [],
        "release-events": [],
        "date": "2008",
        "country": "DE",
        "text-representation": {"language": "eng", "script": "Latn"},
        "release-group": {
            "id": "g-box",
            "title": "Everything",
            "primary-type": "Album",
            "secondary-types": [],
            "first-release-date": "2008",
            "disambiguation": "",
        },
        "media": [
            {
                "format": "CD",
                "title": "",
                "position": 1,
                "track-count": tracks,
                "tracks": [track(n) for n in range(1, tracks + 1)],
            },
            {"format": "Data DVD", "title": "", "position": 2, "track-count": 0},
        ],
    }


class Api:
    """beets' MusicBrainz client, with these releases."""

    def __init__(self, normal: Any, *some: dict[str, Any]) -> None:
        self.releases = {r["id"]: normal(r) for r in some}

    def get_release(self, rid: str, **_: Any) -> Any:
        return self.releases[rid]

    def browse_recordings(self, release: str, limit: int, offset: int, **_: Any) -> Any:
        every = [t["recording"] for t in self.releases[release]["media"][0]["tracks"]]
        return every[offset : offset + limit]


BOX = "00000000-0000-4000-8000-000000000001"


class Item(dict[str, Any]):
    __hash__ = object.__hash__  # type: ignore[assignment]


def folder(unreadable: str, items: list[dict[str, Any]], heard: dict[str, list[str]]) -> Any:
    """rec-1 is on ALBUM, a later release of it and HITS, rec-2 on HITS alone; the release named
    can't be read."""
    later = release("r-later", "g-album", "Home", date="1977")
    on = {"rec-1": [ALBUM, later, HITS], "rec-2": [HITS]}
    ask: Any = SimpleNamespace(albums=lambda r: groups_of(on.get(r, [])), by_tags=lambda _i: [])
    asked: list[str] = []

    def lookup(_some: Any, release: str) -> Match:
        asked.append(release)
        if release == unreadable:
            raise loose.Unreadable("KeyError: 'tracks'")
        return Match({"rec-1": "One", "rec-2": "Two"})

    def propose(match: Match) -> dict[str, Any]:
        return {
            "changes": [
                {"file": i["name"], "tags": [], "names": {"title": t.title, "artist": "Duo"}}  # type: ignore[index]
                for i, t in match.mapping.items()
            ]
        }

    out = sorted_out(
        [Item(i) for i in items], heard, ask, lookup, propose, lambda i: i["name"], None, {}, 1
    )
    out["asked"] = asked
    return out


FILES = [{"name": "a.mp3", "title": "One"}, {"name": "c.mp3", "title": "Two"}]
HEARD = {"a.mp3": ["rec-1"], "c.mp3": ["rec-2"]}


def test_a_song_goes_by_the_next_release_it_is_on() -> None:
    found = folder("r-album", FILES[:1], {"a.mp3": ["rec-1"]})
    assert found["unknown"] == []
    assert {r: [c["file"] for c in cs] for r, cs in found["changes"].items()} == {
        "r-later": ["a.mp3"]
    }


def test_a_song_on_no_other_release_stays_as_recognised_without_its_tags() -> None:
    found = folder("r-hits", FILES, HEARD)
    assert found["unknown"] == []
    assert {n: s["of"] for n, s in found["files"].items()} == {
        "a.mp3": "g-album",
        "c.mp3": "g-hits",
    }
    song = found["files"]["c.mp3"]
    assert (song["title"], song["agrees"], song["against"], song["tagged"]) == (
        "Two",
        False,
        "",
        None,
    )
    assert found["changes"].get("r-hits") is None


def test_the_other_releases_are_read_as_ever() -> None:
    found = folder("none", FILES, HEARD)
    assert found["unknown"] == []
    assert sorted(c["file"] for cs in found["changes"].values() for c in cs) == ["a.mp3", "c.mp3"]


def read_with(error: Exception, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Releases looked up by a beets that fails with this; how often it was asked."""
    import beets.autotag.match as beets_match

    tries: list[int] = []

    def tag_album(*_a: Any, **_k: Any) -> Any:
        tries.append(1)
        raise error

    monkeypatch.setattr(beets_match, "tag_album", tag_album)
    monkeypatch.setattr(matching, "_asking", lambda first: _Nothing())
    return tries


class _Nothing:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *_: object) -> None:
        return None


def song() -> Any:
    from beets.library import Item as Song

    return Song(title="Song", artist="Duo", length=200.0)


@pytest.mark.parametrize(
    "error", [KeyError("tracks"), IndexError(), TypeError("x"), AttributeError("y")]
)
def test_a_release_with_a_fault_of_its_own_is_asked_once(
    error: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    tries = read_with(error, monkeypatch)
    with pytest.raises(loose.Unreadable):
        matching._release_with([song()], "r")
    assert len(tries) == 1


@pytest.mark.parametrize("error", [ConnectionError("down"), TimeoutError(), ValueError("not JSON")])
def test_a_busy_service_is_asked_again_and_then_fails_the_unit(
    error: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    tries = read_with(error, monkeypatch)
    with pytest.raises(matching.Failed):
        matching._release_with([song()], "r")
    assert len(tries) == loose.Asked.TRIES


@pytest.mark.parametrize("tracks", [500, 501])
def test_a_disc_nobody_listed_is_a_disc_of_none(
    tracks: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Of box sets over 500 tracks one disc has no "tracks": through the ways releases come in."""
    from beets import config, metadata_plugins
    from beets.library import Item as Song
    from beetsplug.musicbrainz import MusicBrainzPlugin

    plugin = MusicBrainzPlugin()
    normal = plugin.mb_api._normalize_data
    monkeypatch.setitem(plugin.__dict__, "mb_api", Api(normal, box(BOX, tracks)))
    monkeypatch.setitem(matching._ready, "sources", [plugin])
    monkeypatch.setitem(matching._active, "now", [plugin])
    monkeypatch.setattr(metadata_plugins, "find_metadata_source_plugins", lambda: [plugin])
    config["raise_on_error"] = True
    try:
        match = matching._release_with([Song(title="Song 7", artist="Duo", length=200.0)], BOX)
        listed = plugin.album_info(normal(box(BOX, tracks)))
    finally:
        config["raise_on_error"] = False
    assert match is not None and len(match.info.tracks) == tracks
    assert len(listed.tracks) == tracks
    assert listed.tracks[0].title == "Song 1"


def test_such_a_folder_is_worked_out_to_its_rows() -> None:
    """What identifying kept of it goes through the piles, with the songs that have no tags."""
    from test_piles import rows

    from gexis_curator.piles import summed

    found = folder("r-hits", FILES, HEARD)
    found.update(lists={}, versions={})
    piles = rows(found)
    every = [f for p in piles.rows for f in p.files] + [*piles.ready, *piles.asis, *piles.look]
    assert sorted(every) == ["a.mp3", "c.mp3"]
    summed(found, piles)


def test_an_album_goes_on_without_a_listed_release_beets_cannot_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The releases of an ordinary album's group are listed with their tracks: one that fails
    to be read is left out, the others are set against the files."""

    made: list[str] = []

    def as_listed(release: Any) -> Any:
        if release["id"] == "bad":
            raise KeyError("tracks")
        made.append(release["id"])
        return SimpleNamespace(info=SimpleNamespace(album_id=release["id"]))

    monkeypatch.setattr(matching, "as_listed", as_listed)
    monkeypatch.setattr(wider, "readable", lambda _r: True)
    monkeypatch.setattr(
        "beets.autotag.match._add_candidate", lambda _s, out, m: out.update({m.info.album_id: m})
    )
    folder_ = matching._Folder.__new__(matching._Folder)
    folder_.source, folder_.recordings, folder_.items = None, {}, []  # type: ignore[assignment]
    monkeypatch.setattr(matching, "_hearing", lambda *_: _Nothing())
    got = folder_.editions([{"id": "one"}, {"id": "bad"}, {"id": "two"}])
    assert made == ["one", "two"] and len(got) == 2
