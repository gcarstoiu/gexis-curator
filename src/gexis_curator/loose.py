# SPDX-License-Identifier: GPL-3.0-or-later
"""Loose tracks: a folder of single tracks from many albums (decision 0097). Matched as one
album, it was offered whichever release came least far from it: 60 tracks of 60 albums were
a compilation of 48 none of them was on, whose tags Use would have written into 48 files."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

# From this many albums, or artists where no album is named, a folder can be loose tracks.
SEVERAL = 3
# A release further from the folder than this doesn't explain it. The 60 tracks' best was at
# 0.68; a folder that is one album, badly tagged, is nearer.
FAR = 0.5


def _names(values: Sequence[Any]) -> Counter[str]:
    return Counter(" ".join(str(v).split()).casefold() for v in values if v and str(v).strip())


def recognised(
    tags: Sequence[Mapping[str, Any]], candidates: Sequence[Mapping[str, Any]]
) -> dict[str, Any] | None:
    """Whether a folder's files, by their album and artist tags, are loose tracks, and of
    how many albums (None where they don't say); None for a folder that may be one album.
    One release that explains the folder decides first: a box of many discs in one folder
    names an album for each."""
    if len(tags) < SEVERAL:
        return None
    best = candidates[0] if candidates else None
    if best is not None:
        on_it = len(best.get("files") or [])
        if best["distance"] <= FAR and on_it * 2 >= len(tags):
            return None
        # AcoustID heard at least half of the files on it: it is that release.
        if best["acoustid"]["agree"] * 2 >= len(tags):
            return None
    albums = _names([t.get("album") for t in tags])
    if albums.total() * 2 >= len(tags):
        if len(albums) < SEVERAL or max(albums.values()) * 2 >= len(tags):
            return None
        return {"albums": len(albums)}
    # Few of them name an album: by their artists, of whom an album has one, or is a
    # compilation, which a release would have explained.
    artists = _names([t.get("artist") for t in tags])
    if artists.total() * 2 < len(tags):
        return None
    if len(artists) < SEVERAL or max(artists.values()) * 2 >= len(tags):
        return None
    return {"albums": None}
