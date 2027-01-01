# SPDX-License-Identifier: GPL-3.0-or-later
"""Files that are a missing track by what they are called (named.py)."""

import random
import time
from typing import Any

import pytest

from gexis_curator.named import Album, Names, Own, placed

ALBUM = Album("Morning Songs", "Duo")


def fits(
    file: str,
    own: Own | None = None,
    title: str = "Dawn Chorus",
    spot: tuple[int, int] = (1, 3),
    length: float | None = None,
    artist: str | None = "Duo",
    album: Album = ALBUM,
    beside: tuple[str, ...] = (),
    more: dict[str, Own] | None = None,
) -> int | None:
    """The score of a file for the one missing track, None where it isn't that track."""
    names = Names({file: own or Own(), **(more or {})})
    track = {"title": title, "artist": artist, "length": length}
    ranked = names.on([file], {0: track}, [list(spot)], album, beside)
    return ranked[0][0] if ranked else None


@pytest.mark.parametrize(
    ("file", "fit"),
    [
        ("03 Dawn Chorus.mp3", True),
        ("03. Dawn Chorus.mp3", True),
        ("03 - Dawn Chorus.mp3", True),
        ("1-03 Dawn Chorus.mp3", True),
        ("1.03 Dawn Chorus.mp3", True),
        ("103 Dawn Chorus.mp3", True),
        ("Track 03 - Dawn Chorus.mp3", True),
        ("Duo - Dawn Chorus.mp3", True),
        ("Duo - Morning Songs - 03 - Dawn Chorus.mp3", True),
        ("Duo - 03 - Dawn Chorus.mp3", True),
        ("03_Dawn_Chorus.mp3", True),
        ("Duo - Dawn Chorus - Live.mp3", False),
        # Another number, another song of the same name, or nothing else to go by.
        ("05 Dawn Chorus.mp3", False),
        ("Other Artist - Dawn Chorus.mp3", False),
        ("Dawn Chorus.mp3", False),
        ("Dawn Chorus (Remastered 2011).mp3", False),
    ],
)
def test_what_a_name_says(file: str, fit: bool) -> None:
    assert (fits(file) is not None) is fit, file


def test_a_title_alone_is_a_track_by_its_length() -> None:
    assert fits("Dawn Chorus.mp3", Own(length=181.0), length=180.0) == 2
    assert fits("Dawn Chorus.mp3", Own(length=300.0), length=180.0) is None
    # Within a few seconds is no more than that.
    assert fits("Dawn Chorus.mp3", Own(length=190.0), length=180.0) is None


def test_brackets_and_guests_are_not_part_of_a_title() -> None:
    exact = fits("03 Dawn Chorus (feat. Guest).mp3")
    assert exact == fits("03 Dawn Chorus.mp3") == 2
    # Only the title without its brackets is the same: a point less.
    assert fits("03 Dawn Chorus (Remastered 2011).mp3", length=None) is None
    bare = fits("03 Dawn Chorus (Remastered 2011).mp3", Own(length=180.0), length=181.0)
    assert bare == 3
    # The track's own guest is no part of it either.
    assert fits("03 Dawn Chorus.mp3", title="Dawn Chorus (feat. Guest)") == 2
    assert fits("Duo - Dawn Chorus [Live].mp3") is None


def test_the_tags_say_what_the_name_does_not() -> None:
    own = Own(title="Dawn Chorus", artist="Duo", track=3)
    assert fits("recording-17.mp3", own) == 4
    # A song of the same title by someone else.
    assert fits("recording-17.mp3", own._replace(artist="Other Artist")) is None
    # Where the tags name nothing useful, the name does.
    assert fits("03 Dawn Chorus.mp3", Own(title="Track 03")) == 2


def test_a_disc_folder_says_the_disc() -> None:
    assert fits("CD2/03 Dawn Chorus.mp3", spot=(2, 3)) == 2
    assert fits("CD2/03 Dawn Chorus.mp3", spot=(1, 3)) is None
    assert fits("Disc 1/03 Dawn Chorus.mp3", spot=(1, 3)) == 2
    assert fits("Disc 2/03 Dawn Chorus.mp3", Own(disc=1), spot=(2, 3)) == 2


def test_a_file_with_no_title_goes_by_its_number_and_length() -> None:
    own = Own(length=180.0, album="Morning Songs")
    assert fits("03.mp3", own, length=181.0) == 6
    assert fits("Track 03.mp3", own, length=181.0) == 6
    assert fits("03.mp3", own, length=250.0) is None
    assert fits("03.mp3", own, length=None) is None
    assert fits("04.mp3", own, length=181.0) is None
    # Neither its album tag nor its place says where it belongs.
    assert fits("03.mp3", Own(length=180.0), length=181.0) is None
    both = {"a/01.mp3": Own(), "b/02.mp3": Own()}
    where = fits("a/03.mp3", Own(length=180.0), length=181.0, beside=("a/01.mp3",), more=both)
    assert where == 5


def test_where_the_album_lies_counts() -> None:
    more = {"a/01.mp3": Own(), "b/02.mp3": Own()}
    plain_ = fits("a/Dawn Chorus.mp3", Own(length=180.0), length=181.0, more=more)
    near = fits(
        "a/Dawn Chorus.mp3", Own(length=180.0), length=181.0, more=more, beside=("a/01.mp3",)
    )
    assert (plain_, near) == (2, 3)
    # Album, in its tag or its folder, and artist, in the name.
    assert fits("Morning Songs/Dawn Chorus.mp3", Own(length=180.0), length=500.0) is None
    assert fits("Morning Songs/Dawn Chorus.mp3", Own(album="Morning Songs (Deluxe)")) == 2
    assert fits("Duo - Dawn Chorus.mp3", Own(album="Morning Songs")) == 4


def test_a_length_far_off_counts_against() -> None:
    assert fits("03 Dawn Chorus.mp3", Own(length=60.0), length=180.0) is None
    # Another edition's take can be some seconds longer or shorter.
    assert fits("03 Dawn Chorus.mp3", Own(length=200.0), length=180.0) == 2
    assert fits("03 Dawn Chorus.mp3", Own(length=181.0), length=180.0) == 4


def test_each_file_and_each_track_once() -> None:
    names = Names(
        {
            "03 Dawn Chorus.mp3": Own(),
            "Duo - Dawn Chorus.mp3": Own(),
            "04 Dusk Song.mp3": Own(),
        }
    )
    tracks = {2: {"title": "Dawn Chorus"}, 3: {"title": "Dusk Song"}}
    spots = [[1, 1], [1, 2], [1, 3], [1, 4]]
    ranked = names.on(list(names._own), tracks, spots, ALBUM, ())
    assert [(f, t) for _, f, t in ranked] == [
        ("03 Dawn Chorus.mp3", 2),
        ("04 Dusk Song.mp3", 3),
        ("Duo - Dawn Chorus.mp3", 2),
    ]
    assert placed(ranked) == {"03 Dawn Chorus.mp3": 2, "04 Dusk Song.mp3": 3}


def test_a_thousand_files_are_quick() -> None:
    random.seed(4)
    own = {f"{n:04} Song {n}.mp3": Own(length=100.0 + n) for n in range(1000)}
    names = Names(own)
    spots = [[1, n] for n in range(1, 9)]
    began = time.monotonic()
    for group in range(200):
        tracks: dict[int, Any] = {
            t: {"title": f"Song {group * 5 + t}", "length": 100.0 + group * 5 + t} for t in range(5)
        }
        names.on(list(own)[group * 5 : group * 5 + 20], tracks, spots, ALBUM, ())
    assert time.monotonic() - began < 0.5


# A name that says another artist and another album ------------------------------------------


def test_a_name_of_another_artist_and_album_is_no_track_whatever_its_number_and_length() -> None:
    """Two parts of the name that name neither the artist nor the album: never. The number and
    the length of the track are four points, and were enough."""
    other = "Raisea - Nezainai Sedea - 01 - Dawn Chorus.mp3"
    assert fits(other, Own(length=180.0), spot=(1, 1), length=180.0) is None
    assert fits(other, spot=(1, 1)) is None
    # One part of the name that names no one of ours costs two points, and four are needed then.
    one = "Raisea - 03 - Dawn Chorus.mp3"
    assert fits(one, Own(length=180.0), length=180.0) is None
    assert fits(one, Own(length=180.0, album="Morning Songs"), length=180.0) == 4
    # The artist named is what makes the other parts the artist's words.
    assert fits("Duo - Nezainai Sedea - 03 - Dawn Chorus.mp3", LONG, length=180.0) == 4
    both = "Duo - Morning Songs - 03 - Dawn Chorus.mp3"
    assert fits(both, LONG, length=180.0) == 8


def test_an_album_tag_that_names_another_album_costs_two_points() -> None:
    own = Own(length=180.0, album="Nezainai Sedea")
    assert fits("03 Dawn Chorus.mp3", own, length=180.0) is None
    assert fits("03 Dawn Chorus.mp3", own._replace(album="Morning Songs"), length=180.0) == 6
    # Unless its artist fits: a best-of of the same artist is the album's too.
    assert fits("03 Dawn Chorus.mp3", own._replace(artist="Duo"), length=180.0) == 6
    assert fits("03 Dawn Chorus.mp3", Own(length=180.0, album=""), length=180.0) == 4
    assert fits("03 Dawn Chorus.mp3", Own(length=180.0, album="Track 03"), length=180.0) == 4


# More ways of naming ------------------------------------------------------------------------

LONG = Own(length=180.0)


@pytest.mark.parametrize(
    "file",
    [
        "Dawn Chorus (Duo).mp3",
        "03-duo-dawn_chorus.mp3",
        "03-Duo-Dawn Chorus.mp3",
        "[Morning Songs] 03. Dawn Chorus.mp3",
        "[Morning Songs] 03 Dawn Chorus.mp3",
        "(Morning Songs) Dawn Chorus.mp3",
        "The_Duo-Dawn_Chorus.mp3",
        "Dawn Chorus - Duo.mp3",
        "Dawn Chorus - Duo - Morning Songs.mp3",
        "(03) Dawn Chorus.mp3",
        "[03] Dawn Chorus.mp3",
        "A3 Dawn Chorus.mp3",
        "CD1-03 Dawn Chorus.mp3",
        "CD1 - 03 - Dawn Chorus.mp3",
        "Duo - Morning Songs (2011) - 03 - Dawn Chorus.mp3",
    ],
)
def test_more_ways_of_naming_a_track(file: str) -> None:
    assert fits(file) is not None, file
    assert fits(file, LONG, length=181.0) is not None, file


@pytest.mark.parametrize(
    "file",
    [
        "Dawn Chorus (Official Video).mp3",
        "Dawn Chorus (1).mp3",
        "Dawn Chorus [HD].mp3",
        "Dawn Chorus (Lyrics) (2011).mp3",
    ],
)
def test_what_is_in_brackets_may_be_nothing(file: str) -> None:
    # Nothing is said but the title: its length makes it the track, as a title alone does.
    assert fits(file) is None, file
    assert fits(file, LONG, length=181.0) == 2, file
    assert fits(file, Own(length=300.0), length=181.0) is None, file


@pytest.mark.parametrize(
    "file",
    [
        "Other Artist - Dawn Chorus (Official Video).mp3",
        "Dawn Chorus (Other Artist).mp3",
        "03 Dawn Chorus (Other Artist).mp3",
        "03-other_artist-dawn_chorus.mp3",
        "The_Other_Artist-Dawn_Chorus.mp3",
        "Dawn Chorus - Other Artist.mp3",
        "[Other Album] 03. Dawn Chorus.mp3",
        "(03) Other Artist - Dawn Chorus.mp3",
        "CD1-03 Other Artist - Dawn Chorus.mp3",
        "Other Artist - Other Album - A3 Dawn Chorus.mp3",
    ],
)
def test_the_same_ways_with_another_artist_are_refused(file: str) -> None:
    assert fits(file) is None, file
    assert fits(file, LONG, length=180.0) is None, file


def test_a_dash_without_blanks_splits_only_where_it_makes_sense() -> None:
    # A title with a dash is a title: no number, and no part that names the artist.
    assert fits("Dawn-Chorus.mp3", LONG, length=180.0) == 2
    assert fits("Dawn-Chorus.mp3", LONG, length=180.0, title="Chorus") is None
    assert fits("Wake-Chorus.mp3", LONG, length=180.0, title="Wake-Chorus") == 2
    assert fits("Wake-Dawn Chorus.mp3", LONG, length=180.0) is None
    assert fits("Duo-Dawn Chorus.mp3") == 2
    assert fits("03-Dawn Chorus.mp3") == 2


def strong(file: str, title: str = "Dawn Chorus", title_tag: str = "", **more: Any) -> int | None:
    """As fits, with all else for the track: its number, its length, its artist and album tags."""
    own = Own(title=title_tag, artist="Duo", album="Morning Songs", length=180.0)
    return fits(file, own, title=title, length=180.0, **more)


@pytest.mark.parametrize(
    "file",
    [
        "03 Dawn Chorus (Soulwax Remix).mp3",
        "03 Dawn Chorus (instrumental).mp3",
        "03 Dawn Chorus (Demo Version).mp3",
        "03 Dawn Chorus (alternate take).mp3",
        "03 Dawn Chorus (Piano Version).mp3",
        "03 Dawn Chorus - Live.mp3",
        "03 Dawn Chorus [Club Mix].mp3",
        "03 Dawn Chorus (take 2).mp3",
        "03 Dawn Chorus - Radio Edit.mp3",
        "03 Dawn Chorus (A Cappella).mp3",
        "03 Dawn Chorus (soundtrack version).mp3",
        "03 Dawn Chorus (7″ Version).mp3",
        "03 Dawn Chorus (Outtake).mp3",
    ],
)
def test_a_file_named_as_another_take_is_not_the_plain_track_by_its_name(file: str) -> None:
    assert strong(file) is None, file


@pytest.mark.parametrize(
    "file",
    [
        "03 Dawn Chorus (Remastered).mp3",
        "03 Dawn Chorus (2011 Remaster).mp3",
        "03 Dawn Chorus (mono).mp3",
        "03 Dawn Chorus (Album Version).mp3",
        "03 Dawn Chorus (2011 Remastered Version).mp3",
        "03 Dawn Chorus - 2026 Remastered Edition.mp3",
        "03 Dawn Chorus (Deluxe Edition).mp3",
        "03 Dawn Chorus (Original Version).mp3",
        "03 Dawn Chorus (Explicit).mp3",
        "03 Dawn Chorus (Bonus Track).mp3",
        "03 Dawn Chorus (feat. Someone).mp3",
        "03 Dawn Chorus (with Someone).mp3",
    ],
)
def test_a_file_that_says_the_same_song_again_still_fits(file: str) -> None:
    assert strong(file) is not None, file


def test_a_track_that_has_the_qualifier_itself_fits_a_file_that_has_it() -> None:
    assert (
        strong("03 Dawn Chorus (Soulwax Remix).mp3", title="Dawn Chorus (Soulwax Remix)")
        is not None
    )
    assert strong("03 Dawn Chorus (Soulwax Remix).mp3", title="Dawn Chorus (Radio Edit)") is None


def test_a_tag_that_says_another_take_counts_too() -> None:
    assert strong("03 Dawn Chorus.mp3", title_tag="Dawn Chorus (Demo)") is None


def test_on_a_live_or_remix_album_that_word_is_no_reason_against() -> None:
    live = Album("Morning Songs (Live)", "Duo")
    assert strong("03 Dawn Chorus (Live).mp3", album=live) is not None
    assert strong("03 Dawn Chorus (Live).mp3", album=Album("Morning", "Duo", ("Live",))) is not None
    assert strong("03 Dawn Chorus (Demo).mp3", album=live) is None
    remix = Album("Morning Songs", "Duo", ("Remix",))
    assert strong("03 Dawn Chorus (Soulwax Remix).mp3", album=remix) is not None
