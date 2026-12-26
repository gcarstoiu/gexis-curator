# SPDX-License-Identifier: GPL-3.0-or-later
"""One artist written in several ways (rc.30 findings)."""

import pytest

from gexis_curator.checks import names
from gexis_curator.spelling import apart, best, respelt

CURLY = "Kite’s Season"
STRAIGHT = "Kite's Season"


@pytest.mark.parametrize(
    ("one", "other", "why"),
    [
        (CURLY, STRAIGHT, "the apostrophe"),
        ("Paper\u2010Lanterns", "Paper-Lanterns", "the dash"),
        ("Low  Tide", "Low Tide", "the spaces"),
        ("LOW TIDE", "Low Tide", "capital letters"),
        ("Maree\u0301", "Mare\u00e9", "how accents are stored"),
        ("Mar\u00e9e", "Maree", "accents"),
        ("Tin & Roof", "Tin and Roof", "“&” and “and”"),
        ("The Low Tides", "Low Tides, The", "“The”"),
        ("KITE’S SEASON", STRAIGHT, "the apostrophe and capital letters"),
        # The same accents in both, and another apostrophe: only that is named.
        ("Mar\u00e9e’s", "Mar\u00e9e's", "the apostrophe"),
        ("Tin Roof", "Marram", ""),
        ("Same", "Same", ""),
    ],
)
def test_what_tells_two_spellings_apart(one: str, other: str, why: str) -> None:
    assert (apart(one, other), apart(other, one)) == (why, why)


def test_the_name_to_show() -> None:
    assert best({STRAIGHT: [1, 2], CURLY: [3]}) == STRAIGHT
    assert best({STRAIGHT: [1, 2], CURLY: [3]}, CURLY) == CURLY  # as MusicBrainz writes it
    assert best({STRAIGHT: [1]}, "Another") == STRAIGHT
    assert best({}, "Known") == "Known"


def test_one_name_written_for_the_others() -> None:
    def new(value: object) -> object:
        return respelt(value, [STRAIGHT, CURLY], CURLY)

    assert new(STRAIGHT) == CURLY and new(CURLY) == CURLY and new(None) is None
    assert new([STRAIGHT, "Marram"]) == [CURLY, "Marram"]
    assert new(f"{STRAIGHT} & Marram") == f"{CURLY} & Marram"
    # Not inside another name.
    assert respelt("Kites", ["Kite"], "Dragon") == "Kites"


def _album(folder: str, name: str, mbid: str = "a1") -> dict[str, object]:
    tags = {"albumartist": name, "mb_albumartistid": mbid}
    return {"folder": folder, "cover": None, "files": [{"name": "1.mp3", "tags": tags}]}


def test_the_report_lists_an_artist_once() -> None:
    albums = [_album("A", CURLY), _album("B", CURLY), _album("C", STRAIGHT)]
    albums += [_album("D", "Marram", "b2"), _album("E", "Tin Roof", "c3")]
    [found] = names(albums)
    assert (found["title"], found["artist"], found["album"]) == (CURLY, "a1", "C")
    assert found["message"] == ("on 2 albums · “Kite's Season” on 1, apart by the apostrophe")
    # Two artists of one name are two artists.
    assert names([_album("A", "Tin Roof", "a1"), _album("B", "Tin Roof", "b2")]) == []
