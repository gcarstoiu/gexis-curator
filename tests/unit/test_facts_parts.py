# SPDX-License-Identifier: GPL-3.0-or-later
"""Home's facts (rc.10 findings): every key placed from C up to B whatever its notation,
and where each track stands for lyrics."""

from __future__ import annotations

import pytest

from gexis_curator.albums import key_of, words


@pytest.mark.parametrize(
    ("written", "key"),
    [
        # By name: sharps and flats in letters or signs, the mode in any spelling.
        ("C", (0, "major")),
        ("c", (0, "major")),
        ("C#", (1, "major")),
        ("Db", (1, "major")),
        ("F♯ maj", (6, "major")),
        ("Gb Major", (6, "major")),
        ("Am", (9, "minor")),
        ("am", (9, "minor")),
        ("A♭m", (8, "minor")),
        ("Bbmin", (10, "minor")),
        ("Eb minor", (3, "minor")),
        ("Bm", (11, "minor")),
        ("B", (11, "major")),
        # Camelot: B major keys, A minor ones; 8B is C major, 8A A minor.
        ("8B", (0, "major")),
        ("8A", (9, "minor")),
        ("1B", (11, "major")),
        ("1A", (8, "minor")),
        ("12B", (4, "major")),
        ("12a", (1, "minor")),
        # Open Key: d major, m minor; 1d is C major, 1m A minor.
        ("1d", (0, "major")),
        ("1m", (9, "minor")),
        ("2m", (4, "minor")),
        ("12d", (5, "major")),
    ],
)
def test_a_key_in_any_notation(written: str, key: tuple[int, str]) -> None:
    assert key_of(written) == key


@pytest.mark.parametrize("written", ["", "x", "H", "13A", "0B", "Cmaj7", "C dorian", "Am?"])
def test_what_is_no_key(written: str) -> None:
    assert key_of(written) is None


def test_where_a_track_stands_for_lyrics() -> None:
    looked = {"1.mp3": "instrumental", "2.mp3": "synced", "3.mp3": "none", "4.mp3": "plain"}
    # Lyrics in the file count first, even on a track once found instrumental.
    assert words({"lyrics": "synced"}, looked, "1.mp3") == "synced"
    assert words({"lyrics": "plain"}, None, "9.mp3") == "plain"
    # No voice: the look-up said so, or the sound analysis, whether looked up or not.
    assert words({"lyrics": ""}, looked, "1.mp3") == "instrumental"
    assert words({"lyrics": "", "mood": ["Calm", "Instrumental"]}, None, "9.mp3") == "instrumental"
    # Found by the look-up but not in the file yet; looked up and nothing; not looked up.
    assert words({"lyrics": ""}, looked, "2.mp3") == "waiting"
    assert words({"lyrics": ""}, looked, "4.mp3") == "waiting"
    assert words({"lyrics": ""}, looked, "3.mp3") == "notfound"
    assert words({"lyrics": ""}, looked, "5.mp3") == "notfound"
    assert words({"lyrics": ""}, None, "5.mp3") == "notlooked"
