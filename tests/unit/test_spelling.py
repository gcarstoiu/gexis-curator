# SPDX-License-Identifier: GPL-3.0-or-later
"""One artist written in several ways (rc.30 findings)."""

from typing import Any

import pytest

from gexis_curator.checks import names, report
from gexis_curator.spelling import alone, apart, best, respelt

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


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Low Tides", "The Low Tides"),
        # Right already: exactly the name chosen, never "The The Low Tides".
        ("The Low Tides", "The Low Tides"),
        ("The Low Tides feat. Marram", "The Low Tides feat. Marram"),
        ("Low Tides feat. Marram", "The Low Tides feat. Marram"),
        ("Marram (feat. Low Tides)", "Marram (feat. The Low Tides)"),
        ("Low Tides, Marram & Low Tides", "The Low Tides, Marram & The Low Tides"),
        ("Marram vs. Low Tides", "Marram vs. The Low Tides"),
        # Another artist, whose name holds this one's.
        ("Red Low Tides", "Red Low Tides"),
        ("Marram & the Red Low Tides", "Marram & the Red Low Tides"),
        ("Low Tides Trio & Marram", "Low Tides Trio & Marram"),
        ("Low Tides (2)", "Low Tides (2)"),
        ("Low Tides/Kite", "Low Tides/Kite"),
        ("Low Tides, Jr.", "Low Tides, Jr."),
        ("Low Tides, The & Marram", "Low Tides, The & Marram"),
        ("Low Tides, The Kites, and Low Tides", "The Low Tides, The Kites, and The Low Tides"),
    ],
)
def test_only_a_whole_name_is_written_anew(before: str, after: str) -> None:
    assert respelt(before, ["Low Tides"], "The Low Tides") == after
    assert respelt([before], ["Low Tides"], "The Low Tides") == [after]
    # Written once more, nothing changes.
    assert respelt(after, ["Low Tides"], "The Low Tides") == after


def test_a_name_with_an_and_in_it() -> None:
    def new(value: str) -> Any:
        return respelt(value, ["Tin & Roof", "Tin"], "Tin and Roof")

    assert new("Tin & Roof") == new("Tin and Roof") == "Tin and Roof"
    assert new("Tin & Roof & Marram") == new("Tin and Roof & Marram") == "Tin and Roof & Marram"
    assert new("Tin & Marram") == "Tin and Roof & Marram"


def test_an_album_of_two_artists_is_no_spelling_of_one() -> None:
    ways = {"Tin Roof": [1, 2], "Tin Roof & Kite Season": [3], "The Tin Roof": [4]}
    assert list(alone(ways, "Tin Roof")) == ["Tin Roof", "The Tin Roof"]
    assert list(alone(ways)) == ["Tin Roof", "The Tin Roof"]
    # One artist whose own name is that of two, as MusicBrainz writes it.
    assert list(alone(ways, "Tin Roof & Kite Season")) == list(ways)
    assert list(alone({"Tin & Roof": [1], "Tin and Roof": [2]})) == ["Tin & Roof", "Tin and Roof"]
    sorted_by = {"Low Tides": [1], "Low Tides, The": [2]}
    assert list(alone(sorted_by)) == list(sorted_by)
    # A band named after its leader: the longer name is the one most albums have.
    band = {"Ann Kite & The Season": [1, 2, 3], "Ann Kite": [4]}
    assert list(alone(band)) == list(band)
    fewer = {"Ann Kite and the Season": [1], "Ann Kite": [2, 3]}
    assert list(alone(fewer)) == ["Ann Kite"]
    # Another spelling of what MusicBrainz calls the artist is no album of two.
    assert list(alone(fewer, "Ann Kite & The Season")) == list(fewer)
    assert list(alone({"Tin Roof & Kite Season": [3]})) == ["Tin Roof & Kite Season"]


def _album(folder: str, name: str, mbid: str = "a1", **more: Any) -> dict[str, Any]:
    tags = {"albumartist": name, "mb_albumartistid": mbid, **more}
    return {"folder": folder, "cover": None, "files": [{"name": "1.mp3", "tags": tags}]}


def test_the_report_lists_an_artist_once() -> None:
    albums = [_album("A", CURLY), _album("B", CURLY), _album("C", STRAIGHT)]
    albums += [_album("D", "Marram", "b2"), _album("E", "Tin Roof", "c3")]
    [found] = names(albums)
    assert (found["title"], found["artist"], found["album"]) == (CURLY, "a1", "C")
    assert found["message"] == ("on 2 albums · “Kite's Season” on 1, apart by the apostrophe")
    # Two artists of one name are two artists.
    assert names([_album("A", "Tin Roof", "a1"), _album("B", "Tin Roof", "b2")]) == []


def test_the_report_leaves_an_album_of_two_artists_out() -> None:
    joint = _album("C", "Tin Roof & Kite Season", mbartists=["a1", "b2"])
    assert names([_album("A", "Tin Roof"), _album("B", "Tin Roof"), joint]) == []
    # As some programs write it, with the first one's MusicBrainz artist only.
    one = _album("C", "Tin Roof & Kite Season")
    assert names([_album("A", "Tin Roof"), _album("B", "Tin Roof"), one]) == []


def test_the_report_names_an_artist_as_musicbrainz_does() -> None:
    albums = [_album("A", STRAIGHT), _album("B", STRAIGHT), _album("C", CURLY)]
    assert [f["title"] for f in names(albums)] == [STRAIGHT]
    made = report("report", {"albums": albums, "known": {"a1": CURLY}}, None)  # type: ignore[arg-type]
    [section] = [s for s in made["sections"] if s["section"] == "names"]
    [found] = section["findings"]
    assert (found["title"], found["album"]) == (CURLY, "A")
    assert found["message"].startswith("on 1 album · “Kite's Season” on 2")
