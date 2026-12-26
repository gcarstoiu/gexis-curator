# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether a library's folder is really there. A disk or a share that isn't connected leaves
its mount point: a folder that is there and holds nothing. Taken for a library without music,
everything known of it was forgotten, and albums were moved into it, to be hidden under the
disk once that was back (the review of release candidate 31)."""

import os
from pathlib import Path

from .listing import left_out


def away(root: str | Path, had: bool) -> str | None:
    """'gone' where the folder isn't there or can't be read, 'empty' where it holds nothing
    although the library had albums, else None. Asks the disk: not on the service's loop."""
    try:
        with os.scandir(root) as entries:
            for entry in entries:
                # What an empty disk holds all the same, or marks the place it is mounted on.
                mark = entry.name.startswith(".") and not entry.is_dir(follow_symlinks=False)
                if not mark and not left_out(entry.name):
                    return None
    except OSError:
        return "gone"
    return "empty" if had else None


def says(why: str) -> str:
    """The reason in words, the rest of a sentence that says what didn't happen."""
    if why == "empty":
        return "the library’s folder is empty. Is its disk or share connected?"
    return "the library’s folder isn’t there. Is its disk or share connected?"
