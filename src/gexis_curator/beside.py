# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder of its own for an album whose folder's name another album has (decision 0108):
another edition of the same album, or a copy in another format. Moved or copied in, such an
album was refused; renamed where it was, its files went in between the other album's, as
their names differ by their endings (rc.29 findings)."""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from mediafile import MediaFile

from .listing import left_out
from .matching import AUDIO, _part
from .writing import NAME_MAX, in_bytes

# An edition's words longer than this say too much for a folder's name.
LONGEST = 60


def _audio(folder: Path) -> list[Path]:
    """The music in a folder, and in the folders directly in it, as an album's discs are."""
    found = []
    for here in (folder, *(f for f in sorted(folder.iterdir()) if f.is_dir())):
        found += [
            path
            for path in sorted(here.iterdir())
            if path.suffix.lower() in AUDIO and not left_out(path.name) and path.is_file()
        ]
    return found


def others(top: Path, mine: Iterable[Path]) -> list[Path]:
    """The music another album has in this folder already."""
    if not top.is_dir():
        return []
    # By what they are on the disk, as a folder may go by its name in either case.
    own = {_which(path) for path in mine}
    return [path for path in _audio(top) if _which(path) not in own]


def _which(path: Path) -> tuple[int, int]:
    found = path.stat()
    return found.st_dev, found.st_ino


def about(path: Path, tags: Sequence[Mapping[str, Any]] = ()) -> dict[str, str]:
    """The release a file names, what tells its edition apart, and its format; tags: the
    changes on their way into it."""
    said = {str(t["field"]): t["to"] for t in tags}
    try:
        media: Any = MediaFile(str(path))
    except Exception:  # what can't be read names nothing
        media = None

    def of(field: str) -> str:
        return str((said[field] if field in said else getattr(media, field, None)) or "")

    return {
        "release": of("mb_albumid"),
        "edition": of("albumdisambig"),
        "format": str(getattr(media, "format", "") or "").upper(),
    }


def name(top: Path, mine: Mapping[str, str], theirs: Mapping[str, str]) -> Path:
    """The folder's name with, in brackets, what MusicBrainz tells the edition apart by, else
    the format where the other album has another, else a number: the first that is free."""
    marks = []
    edition = _part(mine["edition"], "")
    if edition and len(edition) <= LONGEST and edition != _part(theirs["edition"], ""):
        marks.append(edition)
    if mine["format"] and mine["format"] != theirs["format"]:
        marks.append(mine["format"])
    marks += [str(n) for n in range(2, 1000)]
    names = (f"{top.name} ({mark})" for mark in marks)
    # What doesn't fit beside a long name goes unsaid, as an edition's many words do.
    free = (top.with_name(name) for name in names if in_bytes(name) <= NAME_MAX)
    return next(path for path in free if not os.path.lexists(path))


def is_beside(folder: str, wanted: str) -> bool:
    """Whether a folder has the name wanted with something in brackets after it."""
    return (
        folder.startswith(f"{wanted} (")
        and folder.endswith(")")
        and "/" not in folder[len(wanted) :]
    )
