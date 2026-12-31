# SPDX-License-Identifier: GPL-3.0-or-later
"""What the list of what came of a mixed folder's groups says (came.listed)."""

from typing import Any

from gexis_curator import came


def line(key: str, asked: int, went: int, why: str | None = None, to: str | None = None) -> Any:
    return {
        "key": key,
        "kind": "album",
        "title": key,
        "artist": "Duo",
        "asked": asked,
        "went": went,
        "to": to,
        "why": why,
    }


def test_a_group_that_went_whole_later_drops_its_earlier_lines_that_didnt() -> None:
    detail = {
        "came": {
            "4": [line("A", 5, 0, "5 files stayed.")],
            "7": [line("A", 5, 5, None, "Duo/A")],
            "9": [line("B", 3, 1, "2 files stayed.")],
        },
        "done": {"a.mp3": 7, "b.mp3": 9},
    }
    shown = came.listed(detail)
    assert [(c["job"], c["key"], c["went"]) for c in shown] == [(9, "B", 1), (7, "A", 5)]


def test_a_group_that_goes_in_two_times_adds_up() -> None:
    detail = {
        "came": {
            "4": [line("A", 5, 3, "2 files stayed.", "Duo/A")],
            "7": [line("A", 2, 2, None, "Duo/A")],
            "8": [line("C", 4, 1, "3 files stayed.")],
            "9": [line("C", 3, 1, "2 files stayed.")],
        },
        "done": {"a": 4, "b": 7, "c": 8, "d": 9},
    }
    shown = {c["key"]: c for c in came.listed(detail)}
    assert (shown["A"]["asked"], shown["A"]["went"], shown["A"]["why"]) == (5, 5, None)
    assert (shown["C"]["asked"], shown["C"]["went"], shown["C"]["why"]) == (4, 2, "2 files stayed.")
    assert len(came.listed(detail)) == 2


def test_nothing_is_said_of_what_an_undo_took_back() -> None:
    detail = {
        "came": {
            "4": [line("A", 5, 5), line("B", 2, 0, "2 files stayed.")],
            "7": [line("C", 1, 1)],
        },
        "done": {"c.mp3": 7},
    }
    # The job 4 wrote A and was undone since: its files are no more among those that went.
    assert [(c["job"], c["key"]) for c in came.listed(detail)] == [(7, "C"), (4, "B")]


def test_each_job_of_the_single_songs_has_a_line_of_its_own() -> None:
    songs = {"kind": "songs", "title": None, "artist": None, "to": None, "why": None}
    detail = {
        "came": {
            "4": [{"key": came.SONGS, "asked": 2, "went": 1, **songs}],
            "7": [{"key": came.SONGS, "asked": 1, "went": 1, **songs}],
        },
        "done": {"a": 4, "b": 7},
    }
    assert [(c["job"], c["asked"], c["went"]) for c in came.listed(detail)] == [
        (7, 1, 1),
        (4, 2, 1),
    ]


def test_why_a_group_stayed_is_gone_once_it_went_whole() -> None:
    before = {"A": "2 files stayed.", "B": "1 file stayed."}
    groups = [line("A", 5, 5), line("B", 3, 1, "2 files stayed."), line("C", 2, 0, "Why.")]
    assert came.faults(before, groups) == {"B": "2 files stayed.", "C": "Why."}
