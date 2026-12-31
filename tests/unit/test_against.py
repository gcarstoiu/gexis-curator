# SPDX-License-Identifier: GPL-3.0-or-later
"""A song its sound named as another than its own title says (loose.against)."""

from typing import Any

import pytest

from gexis_curator import laid
from gexis_curator.choosing import unsure
from gexis_curator.loose import Limits, against


def change(title: str, artist: str = "Duo") -> dict[str, Any]:
    return {"names": {"title": title, "artist": artist}}


@pytest.mark.parametrize(
    ("tags", "name", "heard", "says"),
    [
        ({"title": "Dusk Song"}, "x.mp3", "Dawn Chorus", "Dusk Song"),
        ({"title": "Dusk Song", "artist": "Other"}, "x.mp3", "Dawn Chorus", "Dusk Song"),
        ({}, "05 - Duo - Dusk Song.mp3", "Dawn Chorus", "Dusk Song"),
        ({}, "05 Dusk Song.mp3", "Dawn Chorus", "Dusk Song"),
        # Nearly the same, spelled otherwise, or with a note: no other song.
        ({"title": "Dawn Chorus (Remastered)"}, "x.mp3", "Dawn Chorus", ""),
        ({"title": "dawn  chorus"}, "x.mp3", "Dawn Chorus", ""),
        ({"title": "Dawn Chorus!"}, "x.mp3", "Dawn Chorus", ""),
        # The artist stands with it, before it or after it.
        ({}, "Dawn Chorus - A Very Long Name of an Artist.mp3", "Dawn Chorus", ""),
        ({}, "01-a_very_long_name_of_an_artist-dawn_chorus.mp3", "Dawn Chorus", ""),
        ({"title": "Dawn Chorus - A Very Long Name"}, "x.mp3", "Dawn Chorus", ""),
        ({"title": "Dusk Song "}, "05 Dawn Chorus.mp3", "Dawn Chorus", "Dusk Song"),
        # Nothing said, or said in another alphabet.
        ({"title": ""}, "recording.mp3", "Dawn Chorus", ""),
        ({}, "New Recording 12.m4a", "Dawn Chorus", ""),
        ({}, "AUD-20200101-WA0001.mp3", "Dawn Chorus", ""),
        ({}, "3f2a9c1e.mp3", "Dawn Chorus", ""),
        ({"title": "Track 03"}, "03.mp3", "Dawn Chorus", ""),
        ({"title": "夜明けの歌"}, "x.mp3", "Dawn Chorus", ""),
        ({"title": "Dawn Chorus"}, "x.mp3", "Рассвет", ""),
    ],
)
def test_what_its_own_title_says(tags: dict[str, str], name: str, heard: str, says: str) -> None:
    assert against(tags, change(heard), name) == says


def test_a_song_whose_title_says_another_is_unsure_up_to_a_high_score() -> None:
    song = {"how": "sound", "score": 0.9, "agrees": False, "against": "Dusk Song"}
    limits = Limits()
    assert not unsure({**song, "against": ""}, limits)
    assert unsure(song, limits)
    assert unsure({**song, "score": 0.94}, limits)
    assert not unsure({**song, "score": 0.95}, limits)
    # Whatever the profile asks.
    assert unsure(song, Limits(sure=50))
    # One that the tags back, or that was named by hand, is as it was.
    assert not unsure({**song, "agrees": True}, limits)
    assert not unsure({**song, "how": "found"}, limits)
    # A folder identified by an earlier version has no such mark.
    assert not unsure({k: v for k, v in song.items() if k != "against"}, limits)


def test_the_file_goes_on_the_track_its_own_title_names() -> None:
    tracks = [
        {"title": "Dawn Chorus", "recordings": ["a"]},
        {"title": "Dusk Song", "recordings": ["b"]},
    ]
    version = {"id": "r", "tracks": tracks, "releases": [], "spots": [], "titles": []}
    found = {
        "files": {
            "x.mp3": {"recordings": ["a"], "title": "Dawn Chorus", "against": "Dusk Song"},
            "y.mp3": {"recordings": ["a"], "title": "Dawn Chorus", "against": ""},
        },
        "changes": {},
    }
    lay = laid.lay(found, ["x.mp3", "y.mp3"], version, {}, {})
    assert lay.on == ["y.mp3", "x.mp3"]
