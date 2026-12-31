# SPDX-License-Identifier: GPL-3.0-or-later
"""A file that is clearly another recording than the track it is on isn't given that track's
tags: it is left out of what is written, and stays where it is."""

import re
from typing import Any

import pytest
from beets import config
from beets.autotag import match as beets_match
from beets.autotag.hooks import AlbumInfo, TrackInfo
from beets.library import Item

from gexis_curator import matching

WORDS = re.findall(
    r"\w+",
    "Amber Birch Cedar Dune Ember Fern Grove Harbour Iris Juniper Kestrel Lantern Meadow North"
    " Ocean Pebble Quarry River Stone Tide Umber Valley Willow Yarrow",
)
PARAMS: dict[str, Any] = {"template": "%track% %title%"}


@pytest.fixture(autouse=True)
def beets_weighs() -> None:
    config.read(user=False, defaults=True)
    config["per_disc_numbering"] = True
    config["musicbrainz"]["data_source_mismatch_penalty"] = 0
    matching._weigh_fingerprints()


def release() -> Any:
    tracks = [
        TrackInfo(
            title=title,
            track_id=f"r1-rec-{n}",
            release_track_id=f"r1-track-{n}",
            index=n,
            medium=1,
            medium_index=n,
            length=200.0 + 3 * n,
            artist="Marram",
        )
        for n, title in enumerate(WORDS, 1)
    ]
    return AlbumInfo(
        tracks=tracks, album_id="r1", artist="Marram", album="Low Lanterns", year=2008, mediums=1
    )


def folder(strange: dict[int, tuple[str, float]]) -> list[Any]:
    """24 files on the 24 tracks; those numbered are other songs: a title and a length."""
    out = []
    for n, title in enumerate(WORDS, 1):
        said, length = strange.get(n, (title, 200.0 + 3 * n))
        out.append(
            Item(
                path=f"/none/{n:02d}.flac".encode(),
                title=said,
                track=n,
                length=length,
                artist="Marram",
                albumartist="Marram",
                album="Low Lanterns",
                year=2008,
                disc=1,
                disctotal=1,
            )
        )
    return out


def matched(items: list[Any], heard: dict[str, Any] | None = None) -> Any:
    found: dict[Any, Any] = {}
    sought = matching._Folder(items, heard or {})
    with matching._hearing(sought.recordings, sought.items):
        beets_match._add_candidate(sought.source, found, release())
    return next(iter(found.values()))


def proposal(
    items: list[Any], heard: dict[str, Any] | None = None, pairs: Any = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    match = matched(items, heard)
    params = {**PARAMS, **({"pairs": pairs} if pairs else {})}
    shown = matching.describe(match, heard or {}, pairs)
    return shown, matching._proposal(match, heard or {}, params, "In")


SIX = {n: (f"Another Song {n}", 60.0) for n in (2, 5, 9, 14, 17, 21)}


def test_six_files_that_are_other_songs_are_not_written_and_stay() -> None:
    shown, made = proposal(folder(SIX))
    names = sorted(f"{n:02d}.flac" for n in SIX)
    assert shown["odd"] == names and shown["stays"] == names
    written = {c["file"] for c in made["changes"]}
    assert written == {f"{n:02d}.flac" for n in range(1, 25)} - set(names)
    # Not sure, as before.
    assert not matching.sure(shown, 0.5)


def test_a_file_the_sound_knows_as_another_recording_stays_whatever_its_length() -> None:
    items = folder({n: (f"Another Song {n}", 200.0 + 3 * n) for n in (2, 3, 4, 5, 6, 7, 8, 9)})
    heard = {f"{n:02d}.flac": [f"other-rec-{n}"] for n in (2, 3, 4, 5, 6, 7, 8, 9)}
    shown, made = proposal(items, heard)
    # Eight of 24 is a third: the sound alone decides.
    assert shown["stays"] == sorted(heard)
    assert {c["file"] for c in made["changes"]}.isdisjoint(heard)


def test_a_title_that_differs_but_a_length_that_fits_stays_in_the_album() -> None:
    near = {n: (f"Another Song {n}", 200.0 + 3 * n + 4) for n in (3, 8)}
    shown, made = proposal(folder(near))
    assert shown["odd"] and shown["stays"] == []
    assert len(made["changes"]) == 24


def test_a_file_put_on_its_track_by_hand_is_written() -> None:
    pairs = {"05.flac": [1, 5], "09.flac": [1, 9]}
    shown, made = proposal(folder(SIX), pairs=pairs)
    assert "05.flac" not in shown["stays"] and "02.flac" in shown["stays"]
    assert {"05.flac", "09.flac"} <= {c["file"] for c in made["changes"]}
    assert "02.flac" not in {c["file"] for c in made["changes"]}


def test_where_most_files_are_odd_none_is_left_out() -> None:
    """Titles in another language: no file is a stranger among the rest."""
    most = {n: (f"Ander Lied {n}", 60.0) for n in range(1, 15)}
    shown, made = proposal(folder(most))
    assert len(shown["odd"]) == 14 and shown["stays"] == []
    assert len(made["changes"]) == 24


def test_where_most_files_are_odd_those_stay_that_sound_and_length_name_another_song() -> None:
    """A release of another album was picked for it: 19 of 32 files got its titles, though
    AcoustID knew them as other songs."""
    wrong = {n: (f"Quite Different {n}", 60.0) for n in range(1, 15)}
    heard = {f"{n:02d}.flac": [f"other-rec-{n}"] for n in wrong}
    shown, made = proposal(folder(wrong), heard)
    assert shown["stays"] == shown["odd"] and len(shown["odd"]) >= 13
    assert {c["file"] for c in made["changes"]}.isdisjoint(shown["odd"])
    # In another language, as long as the tracks: they are the same songs.
    same = {n: (f"Ander Lied {n}", 200.0 + 3 * n) for n in range(1, 15)}
    shown, made = proposal(folder(same), heard)
    assert shown["stays"] == [] and len(made["changes"]) == 24


def test_the_lists_know_which_files_stay() -> None:
    from gexis_curator import proposals

    shown, made = proposal(folder(SIX))
    brief = proposals._brief([shown], {"release": shown["release"], "changes": made["changes"]})
    assert brief["strangers"] == shown["stays"] and len(brief["strangers"]) == 6
    # They aren't among the files that fit no track: those can go to another album's folder.
    assert not set(brief["strangers"]) & set(brief["extra"])
