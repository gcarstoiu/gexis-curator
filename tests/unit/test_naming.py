# SPDX-License-Identifier: GPL-3.0-or-later
"""Where Rename puts an album's files (naming.py), and a folder with one album twice."""

from typing import Any

from gexis_curator import naming, twice
from gexis_curator.albums import _renames

TEMPLATE = "%albumartist%/%year% - %album%/%track% %title%"


def file(name: str, title: str, track: int, folder: str = "In", **more: Any) -> naming.File:
    tags = {"albumartist": "Band", "album": "Tide", "year": 2001, "title": title, "track": track}
    return naming.File(name, {**tags, **more}, "." + name.rsplit(".", 1)[1], folder)


def test_two_of_one_name_keep_their_numbers() -> None:
    files = [file("b.mp3", "Star", 1), file("a.mp3", "Star", 1), file("c.mp3", "Moon", 2)]
    assert naming.place(files, TEMPLATE)[0] == ""
    assert [f.to.rsplit("/", 1)[1] for f in files] == [
        "01 Star.mp3",
        "01 Star (2).mp3",
        "02 Moon.mp3",
    ]
    # Worked out again, in whatever order, ten of them too.
    many = [file(f"{n}.mp3", "Star", 1) for n in range(12)]
    naming.place(many, TEMPLATE)
    folder = "Band/2001 - Tide"
    again = [file(f.to.rsplit("/", 1)[1], "Star", 1, folder) for f in many]
    again.sort(key=lambda f: f.name)
    assert naming.place(again, TEMPLATE)[0] == ""
    assert [f.to for f in again] == [f.old for f in again]
    # Nor in a folder beside another album's, which isn't the one its names ask for: they
    # would swap names each time.
    beside = [file(f.old.rsplit("/", 1)[1], "Star", 1, f"{folder} (2)") for f in again]
    kept = naming.place(beside, TEMPLATE, beside_it=lambda *_: f"{folder} (2)")
    assert kept[0] == "" and [f.to for f in beside] == [f.old for f in beside]


def test_why_an_album_stays() -> None:
    lacks = [file("a.mp3", "", 0)]
    assert "a.mp3 has no track number or title" in naming.place(lacks, TEMPLATE)[0]
    split = [file("a.mp3", "Star", 1), file("b.mp3", "Moon", 2, year=2002)]
    assert naming.place(split, TEMPLATE)[0] == naming.SPLIT
    folder = "Band/2001 - Tide"
    swap = [file("01 Star.mp3", "Moon", 1, folder), file("01 Moon.mp3", "Star", 1, folder)]
    assert naming.place(swap, TEMPLATE)[0] == naming.SWAPPED


def test_names_are_made_in_the_usual_form() -> None:
    e = "e\N{COMBINING ACUTE ACCENT}"
    files = [file("a.mp3", f"Caf{e}", 1, albumartist=f"Zo{e}")]
    naming.place(files, TEMPLATE)
    assert files[0].to == (
        "Zo\N{LATIN SMALL LETTER E WITH ACUTE}/2001 - Tide/"
        "01 Caf\N{LATIN SMALL LETTER E WITH ACUTE}.mp3"
    )


def test_an_artist_of_several_names_in_an_album_without_an_album_artist() -> None:
    files = [file("a.mp3", "Star", 1, albumartist=None, artist=["Ann", "Bob"])]
    naming.place(files, TEMPLATE)
    assert files[0].to == "Ann/2001 - Tide/01 Star.mp3"


def track(name: str, spot: int, kind: str = "FLAC", **more: Any) -> twice.Track:
    return twice.Track(name, spot, kind, **more)


def test_the_copies_in_one_folder() -> None:
    flac = [track(f"{n}.flac", n) for n in (1, 2, 3)]
    mp3 = [track(f"{n}.mp3", n, "MP3", kbps=320) for n in (1, 2, 3)]
    mixed = [flac[0], mp3[0], mp3[1], flac[1], flac[2], mp3[2]]
    assert twice.copies(mixed) == [["1.flac", "2.flac", "3.flac"], ["1.mp3", "2.mp3", "3.mp3"]]
    # One that doesn't play counts as missing, as in Duplicates.
    silent = [track("1.flac", 1, silent=True), *flac[1:], *mp3]
    assert twice.copies(silent)[0] == ["1.mp3", "2.mp3", "3.mp3"]
    # Doubles of one format: the ones that sound better together, else those without a mark.
    doubles = [track(f"{n}{mark}.flac", n) for n in (1, 2) for mark in (" (1)", "")]
    assert twice.copies(doubles) == [["1.flac", "2.flac"], ["1 (1).flac", "2 (1).flac"]]
    # What one format lacks is in another.
    parts = [*flac, track("1.mp3", 1, "MP3"), track("2.ogg", 2, "OGG"), track("3.ogg", 3, "OGG")]
    assert twice.copies(parts) == [["1.flac", "2.flac", "3.flac"], ["1.mp3", "2.ogg", "3.ogg"]]


def test_two_albums_used_by_an_earlier_version_are_to_rename() -> None:
    """It kept only how many parts there are: the index's answer goes by the files alone, whose
    names ask for two folders."""
    used = {"state": "applied", "detail": {"tags_only": True}, "brief": {"parts": [{}]}}
    split = {"rename": False, "why": naming.SPLIT}
    row = _renames(split, used)
    assert row["rename"] and row["stays"] is None
    # Rename came to it since, and couldn't.
    row = _renames({**split, "settled": True}, used)
    assert not row["rename"] and row["stays"] == naming.SPLIT
    assert not _renames(split, {**used, "brief": {}})["rename"]
