# SPDX-License-Identifier: GPL-3.0-or-later
"""A library's folders as the disk lists them: which hold audio, each file's size and time,
and the folder's cover. Reads listings only. A check runs it in the library's worker, never
in the service: on a large library, or a share on spinning disks, it takes minutes, and the
screens waited for it (rc.23 findings).
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

AUDIO = frozenset(
    {
        ".mp3",
        ".flac",
        ".ogg",
        ".oga",
        ".opus",
        ".m4a",
        ".mp4",
        ".aac",
        ".wav",
        ".aif",
        ".aiff",
        ".wma",
        ".ape",
        ".wv",
        ".mpc",
        ".dsf",
    }
)
IMAGES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif"})
# A folder's cover file, by its name without extension, as players look for it.
COVER_NAMES = ("cover", "folder", "front", "album", "albumart")


def cover_file(names: Iterable[str]) -> str | None:
    """The folder's cover image, if it has one by a name players look for."""
    images = sorted(n for n in names if Path(n).suffix.lower() in IMAGES)
    for wanted in COVER_NAMES:
        for name in images:
            if Path(name).stem.lower() == wanted:
                return name
    return None


@dataclass(frozen=True)
class Listing:
    """One folder as a walk sees it: its audio files' size and time, and its cover file."""

    files: dict[str, tuple[int, int]]
    cover: str | None


def _suffix(name: str) -> str:
    return os.path.splitext(name)[1].lower()


def _audio(entries: Iterable[os.DirEntry[str]]) -> dict[str, tuple[int, int]]:
    """The audio files among a folder's entries, each asked of the disk once; hidden files
    and links are left out."""
    files: dict[str, tuple[int, int]] = {}
    for entry in entries:
        if entry.name.startswith(".") or _suffix(entry.name) not in AUDIO:
            continue
        try:
            if entry.is_file(follow_symlinks=False):
                stat = entry.stat(follow_symlinks=False)
                files[entry.name] = (stat.st_size, stat.st_mtime_ns)
        except OSError:
            continue
    return files


def _entries(folder: Path) -> list[os.DirEntry[str]]:
    with os.scandir(folder) as scanned:
        return sorted(scanned, key=lambda e: e.name)


def walk(root: Path) -> dict[str, Listing]:
    """Every folder under the root that holds audio files, by its path relative to the
    root."""
    return dict(walking(root))


def walking(root: Path, skip: Iterable[str] = ()) -> Iterator[tuple[str, Listing]]:
    """walk(), a folder at a time as it is found. A folder inside that can't be listed is
    passed over, and so are those to skip; the root itself raises."""
    left_out = {Path(s) for s in skip}
    waiting = [""]
    while waiting:
        relative = waiting.pop()
        try:
            entries = _entries(root / relative)
        except OSError:
            if not relative:
                raise
            continue
        inside, names, files = [], [], []
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if not entry.name.startswith(".") and Path(entry.path) not in left_out:
                        inside.append(f"{relative}/{entry.name}" if relative else entry.name)
                else:
                    names.append(entry.name)
                    files.append(entry)
            except OSError:
                continue
        waiting.extend(reversed(inside))
        audio = _audio(files)
        if audio:
            yield relative, Listing(audio, cover_file(names))


def walk_one(root: Path, folder: str) -> dict[str, tuple[int, int]]:
    """One folder's audio files, as walk() sees them."""
    try:
        return _audio(_entries(root / folder))
    except OSError:
        return {}
