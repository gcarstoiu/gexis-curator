# SPDX-License-Identifier: GPL-3.0-or-later
"""What a run of one of Library's actions came to, as its sheet says it (decision 0107)."""

from typing import Any

from gexis_curator.jobs import came


def unit(subject: str, state: str, reason: str = "", error: str | None = None) -> dict[str, Any]:
    result = {"state": state, **({"reason": reason} if reason else {})}
    return {
        "subject": subject,
        "state": "failed" if error else "done",
        "error": error,
        "result": None if error else result,
    }


def test_one_reason_for_many_albums_is_one_though_each_names_its_file() -> None:
    why = "the curator may not write there. What was written was put back."
    found = came(
        [
            unit("A", "not applied", f"01 One: a song.mp3: {why}"),
            unit("B", "not applied", f"02 Two.flac: {why}"),
            unit("C", "not applied", "03 Three.flac: the disk is full."),
            unit("D", "applied"),
            unit("E", "nothing", "LRCLIB has none for its tracks."),
        ]
    )
    assert (found["written"], found["failed"], found["without"]) == (1, 3, 1)
    assert [(w["kind"], w["n"], w["why"]) for w in found["whys"]] == [
        ("failed", 2, "The curator may not write there. What was written was put back."),
        ("failed", 1, "03 Three.flac: the disk is full."),
        ("without", 1, "LRCLIB has none for its tracks."),
    ]


def test_a_reason_of_its_own_for_each_of_many_ends_in_one_line() -> None:
    found = came([unit(f"A{n}", "not applied", f"Reason {n}.") for n in range(40)])
    assert len(found["whys"]) == 13
    assert found["whys"][-1]["n"] == 28
    assert sum(w["n"] for w in found["whys"]) == found["failed"] == 40
