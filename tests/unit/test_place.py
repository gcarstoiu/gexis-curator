# SPDX-License-Identifier: GPL-3.0-or-later
"""Where an album is shown, Identify or Library (decision 0079)."""

from typing import Any

import pytest

from gexis_curator.proposals import place


def p(state: str, **detail: Any) -> dict[str, Any]:
    chosen = detail.pop("chosen", None)
    return {"state": state, "chosen": chosen, "detail": detail}


@pytest.mark.parametrize(
    ("found", "matched", "where"),
    [
        # Never matched: Library when its files already name a release (Picard's, say).
        (None, False, "identify"),
        (None, True, "library"),
        # What a match found waits in Identify, even for an album tagged before.
        (p("sure"), True, "identify"),
        (p("review"), False, "identify"),
        (p("picked"), False, "identify"),
        (p("working"), True, "identify"),
        (p("failed"), False, "identify"),
        (p("left"), False, "identify"),
        # While it is written: where it was when asked.
        (p("applying", at="identify", was="sure"), False, "identify"),
        (p("applying", at="library", was="edited"), False, "library"),
        (p("applying", was="sure"), False, "identify"),
        (p("applying", was="edited"), False, "library"),
        # Written: Library, unless written by hand with no release and not added yet.
        (p("applied", chosen={"release": "rel"}), False, "library"),
        (p("applied", chosen={"release": None}), False, "identify"),
        (p("applied", chosen={"release": None}, added=True), False, "library"),
        (p("applied", chosen={"release": None}), True, "library"),
        (p("up to date"), False, "library"),
        # Edited: where it was before the edit.
        (p("edited", pre_edit={"state": "sure", "chosen": {"release": "rel"}}), False, "identify"),
        (
            p("editing", pre_edit={"state": "applied", "chosen": {"release": "rel"}}),
            False,
            "library",
        ),
        (p("edited", pre_edit=None), True, "library"),
        (p("edited", pre_edit=None), False, "identify"),
        (p("edited", pre_edit={"state": "edited", "chosen": {"release": "rel"}}), False, "library"),
    ],
)
def test_where_an_album_is_shown(found: dict[str, Any] | None, matched: bool, where: str) -> None:
    assert place(found, matched) == where


def test_a_brief_names_its_release() -> None:
    """The lists keep a proposal as its brief, whose release says it was identified."""
    brief = {"state": "applied", "detail": {}, "brief": {"release": "rel"}}
    assert place(brief, False) == "library"
