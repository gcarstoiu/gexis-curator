# SPDX-License-Identifier: GPL-3.0-or-later
"""Whose a folder is, by its name (along.py): its artist's or an album's."""

import pytest

from gexis_curator import along


@pytest.mark.parametrize(
    ("folder", "artist", "same"),
    [
        ("Beatles", "The Beatles", True),
        ("Beatles, The", "The Beatles", True),
        ("beyonce", "Beyonc\u00e9", True),
        ("AC_DC", "AC/DC", True),
        ("ACDC", "AC/DC", True),
        ("Dylan, Bob", "Bob Dylan", True),
        ("The The", "The The", True),
        ("the", "The The", False),
        ("Beatles old", "The Beatles", False),
        ("Beatles - Help", "The Beatles", False),
        ("", "", False),
        ("Nils", None, False),
    ],
)
def test_the_artists_name(folder: str, artist: str | None, same: bool) -> None:
    assert along.has_the_name(folder, artist) is same


@pytest.mark.parametrize(
    ("folder", "title", "own"),
    [
        ("2001 - Tide", "Tide", True),
        ("Tide", "Tide (Deluxe Edition)", True),
        ("Tide [FLAC]", "Tide [2001 Remaster]", True),
        ("2001 - Tide_ The Sessions", "Tide: The Sessions", True),
        ("1999 - Band", "The Band", False),
        ("1999 - The Band", "The Band", True),
        ("Band", "The Band", False),
        ("Rips", "Tide", False),
        ("Rips", "(What's)", False),
    ],
)
def test_an_albums_own_folder(folder: str, title: str, own: bool) -> None:
    assert along.is_its_own(folder, [{"album": title, "albumartist": "The Band"}]) is own


def test_what_is_called_as_an_artists() -> None:
    assert along.is_the_artists("Artist.JPG") and along.is_the_artists("biography.txt")
    assert not along.is_the_artists("folder.jpg") and not along.is_the_artists("artists.jpg")
    assert along.is_an_artists_folder("extraFanart") and along.is_an_artists_folder("Biography")
    assert not along.is_an_artists_folder("Scans") and not along.is_an_artists_folder("fan")
