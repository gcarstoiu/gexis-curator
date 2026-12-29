# SPDX-License-Identifier: GPL-3.0-or-later
"""When a folder holds loose tracks (decision 0097)."""

from typing import Any

import pytest

from gexis_curator.loose import recognised


def best(distance: float, on_it: int, agree: int = 0) -> list[dict[str, Any]]:
    files = [{"file": f"{n}.mp3"} for n in range(on_it)]
    return [{"distance": distance, "files": files, "acoustid": {"agree": agree, "files": agree}}]


def tags(*albums: tuple[str | None, str | None, int]) -> list[dict[str, Any]]:
    return [{"album": a, "artist": by} for a, by, n in albums for _ in range(n)]


SINGLES = tags(*((f"Album {n}", f"Artist {n}", 1) for n in range(20)))


@pytest.mark.parametrize(
    ("files", "candidates", "expected"),
    [
        # Twenty tracks of twenty albums; the nearest release is far from all of them.
        (SINGLES, best(0.68, 16), {"albums": 20}),
        (SINGLES, [], {"albums": 20}),
        # Three albums, whole or nearly, in one folder.
        (tags(("A", "x", 9), ("B", "y", 8), ("C", "z", 7)), best(0.6, 9), {"albums": 3}),
        # Case and spaces don't make another album.
        (tags(("A", "x", 4), ("a ", "x", 4), (" A", "x", 4)), best(0.6, 9), None),
        # Two albums are two albums (decision 0077), and most of one is that one.
        (tags(("A", "x", 9), ("B", "y", 8)), best(0.6, 9), None),
        (tags(("A", "x", 9), ("B", "y", 1), ("C", "z", 1)), best(0.6, 9), None),
        # One album is most of it, and two others are there too.
        (tags(("A", "x", 12), ("B", "y", 4), ("C", "z", 4)), best(0.6, 12), {"albums": 3}),
        # A release that explains them: a box whose discs are named each, a compilation.
        (tags(*((f"Box, disc {n}", "x", 5) for n in range(6))), best(0.3, 28), None),
        (SINGLES, best(0.6, 18, agree=15), None),
        # Without album tags, by their artists.
        (tags(*((None, f"Artist {n}", 1) for n in range(20))), best(0.69, 16), {"albums": None}),
        (tags((None, "One artist", 12)), best(0.6, 9), None),
        # Nothing to go by, and too few to say.
        (tags((None, None, 30)), best(0.7, 10), None),
        (SINGLES[:2], [], None),
    ],
)
def test_loose_tracks(
    files: list[dict[str, Any]], candidates: list[dict[str, Any]], expected: dict[str, Any] | None
) -> None:
    assert recognised(files, candidates) == expected
