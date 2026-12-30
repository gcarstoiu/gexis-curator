# SPDX-License-Identifier: GPL-3.0-or-later
"""Release tags looked up again (decision 0131): which track a file is on, and what is shown."""

from pathlib import Path
from typing import Any

import pytest
from beets.autotag.distance import Distance
from beets.autotag.hooks import AlbumInfo, TrackInfo
from beets.autotag.match import AlbumMatch
from beets.library import Item

from gexis_curator import releases


@pytest.fixture(autouse=True)
def _beets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BEETSDIR", str(tmp_path / "beets"))


def track(disc: int, number: int, title: str, recording: str) -> TrackInfo:
    return TrackInfo(
        title=title,
        track_id=recording,
        release_track_id=f"{disc}-{number}",
        medium=disc,
        medium_index=number,
        index=number,
        length=100.0,
    )


def file(name: str, title: str, disc: int, number: int, **ids: str) -> Item:
    item = Item(path=f"/x/{name}".encode(), title=title, disc=disc, track=number)
    item.update(ids)
    return item


def paired(*items: Item) -> dict[str, str]:
    tracks = [
        track(1, 1, "Ebb", "ebb"),
        track(1, 2, "Flow", "flow"),
        track(2, 1, "Flow", "flow"),
        track(2, 2, "Slack Water", "slack"),
    ]
    info = AlbumInfo(tracks=tracks, album="Tide", album_id="tide", artist="Aldo")
    match = AlbumMatch(Distance(), info, {}, list(items), tracks)
    found = releases._paired(match, items)
    return {i.path.decode().rpartition("/")[2]: str(t.release_track_id) for i, t in found.items()}


def test_a_file_is_on_the_track_it_names() -> None:
    # Whatever its number and title say.
    moved = file("a", "Slack", 1, 1, mb_releasetrackid="2-2", mb_trackid="slack")
    assert paired(moved) == {"a": "2-2"}
    assert paired(file("a", "Else", 1, 1, mb_trackid="slack")) == {"a": "2-2"}


def test_a_recording_twice_on_a_release_is_told_by_where_the_file_is() -> None:
    assert paired(file("a", "Flow", 2, 1, mb_trackid="flow")) == {"a": "2-1"}
    # Where that doesn't say either, it is left alone.
    assert paired(file("a", "Flow", 2, 2, mb_trackid="flow")) == {}


def test_a_file_without_known_ids_goes_by_its_number_unless_its_title_is_anothers() -> None:
    merged = file("a", "Slack water", 2, 2, mb_trackid="old", mb_releasetrackid="old")
    assert paired(merged) == {"a": "2-2"}
    assert paired(file("a", "Regatta", 2, 2, mb_trackid="old")) == {}
    assert paired(file("a", "Ebb", 1, 7)) == {}
    assert paired(merged, file("b", "Regatta", 1, 1)) == {"a": "2-2"}
    # Nor where another file names that track, or the title is only like it.
    named = file("b", "Slack Water", 1, 4, mb_releasetrackid="2-2")
    assert paired(merged, named) == paired(named, merged) == {"b": "2-2"}
    assert paired(file("a", "Slack Water 2", 2, 2)) == {}


def test_what_changes_is_shown_once_for_all_and_else_by_the_track() -> None:
    def change(name: str, *tags: tuple[str, Any, Any]) -> dict[str, Any]:
        return {"file": name, "tags": [{"field": f, "from": a, "to": b} for f, a, b in tags]}

    spots = {"a": "Track 1", "b": "Track 2"}
    label = ("label", None, "A Label")
    each = [
        change("a", label, ("title", "Eb", "Ebb"), ("mb_trackid", "x", "y")),
        change("b", label, ("performers", None, [["guitar", "Cyd"], ["", "Dora"]])),
    ]
    assert releases.rows(each, spots) == [
        {"field": "Label", "was": "", "to": "A Label"},
        {"field": "Track 1", "was": "Eb", "to": "Ebb"},
        {"field": "Track 2, performers", "was": "", "to": "Cyd (guitar), Dora"},
    ]
    # An artist's sort name and list of names say nothing beside the name itself.
    artist = change("a", ("artist", "A", "B"), ("artists", ["A"], ["B"]), ("artist_sort", "A", "B"))
    assert [r["field"] for r in releases.rows([artist], spots)] == ["Track 1, artist"]
    # Only its IDs: said as that.
    ids = [change(n, ("mb_albumid", "x", "y"), ("mb_trackid", "1", "2")) for n in "ab"]
    assert releases.rows(ids, spots) == [{"field": "MusicBrainz IDs", "was": "x", "to": "y"}]


def test_what_was_typed_stays_with_the_rest_of_its_date() -> None:
    tags = [
        {"field": "year", "from": 1999, "to": 2001},
        {"field": "month", "from": None, "to": 2},
        {"field": "artists", "from": ["Me"], "to": ["Aldo"]},
        {"field": "label", "from": None, "to": "A Label"},
    ]
    change = {
        "file": "a",
        "tags": tags,
        "names": {"year": 2001, "title": "Ebb"},
        "dates": {"date": ["1999", "2001-02"]},
        "credit": {},
    }
    left, kept = releases._stay(change, releases._typed(["year", "artist"]), [])
    assert [t["field"] for t in left["tags"]] == ["label"]
    assert left["names"] == {"year": 1999, "title": "Ebb"}
    assert "dates" not in left and "credit" not in left
    assert kept is not None
    assert [t["field"] for t in kept["tags"]] == ["year", "month", "artists"]
    assert releases._stay(change, set(), []) == (change, None)
