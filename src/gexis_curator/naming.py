# SPDX-License-Identifier: GPL-3.0-or-later
"""Where Rename puts an album's files, by the library's names: worked out here for the worker
that renames, from what the files hold now, and for the count of the albums it would change,
from what the index has of them. The count went by a guess of the screens' own, from the
folder's name alone: with a wrong file name it said "All done", and with names made of a field
the guess didn't know, albums were to be renamed for ever (review of release candidate 31).

The index's answer is kept with each album's summary (Libraries.told), until its files, the
library's names or the files left out of it change: thousands are listed every few seconds."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import twice
from .applying import numbered
from .matching import NAMING, path_for

# Raised when the same files get other names than they did: every album is looked at again.
VERSION = 1

SPLIT = "The naming template puts the album’s files in several folders."
SWAPPED = "The album’s files would swap names."
UNREAD = "None of its files can be read."

# How the fields a name is made from are called in a refusal.
_SAID = {
    "albumartist": "album artist",
    "original_year": "first release year",
    "albumtype": "release type",
    "tracktotal": "number of tracks",
    "disc": "disc number",
    "disctotal": "number of discs",
    "track": "track number",
}


@dataclass
class File:
    """One of an album's files, as its names are made from it."""

    name: str  # from the album's folder: CD1/01 Star.flac in an album of disc folders
    tags: Mapping[str, Any]  # what it holds: NAMING, albumartists, mb_albumid
    ending: str  # the ending its name should have (mend.ending)
    folder: str = ""  # the folder it lies in: another album's, for a track that comes from one
    kind: str = ""  # its format, as a folder beside another's is marked with it
    # How it sounds, and whether it plays, for a folder with one album twice (twice.Track).
    sound: Mapping[str, Any] = field(default_factory=dict)
    # What its name is made from, with what the album's other files say; and its place.
    made: dict[str, Any] = field(default_factory=dict)
    to: str = ""

    @property
    def old(self) -> str:
        return f"{self.folder}/{self.name}" if self.folder else self.name


def none(value: Any) -> Any:
    """beets and mediafile read a missing number as 0 and a missing text as "": both none."""
    return None if value in (None, "", 0, []) else value


def _several(value: Any) -> list[str]:
    values = value if isinstance(value, (list, tuple)) else [value]
    return [str(v) for v in values if v not in (None, "", 0)]


def _disc(value: Any) -> int:
    return int(value) if str(value or "").isdigit() else 0


def make(files: Sequence[File]) -> None:
    """What each file's names are made from."""
    # Without an album artist, the names take the album's most common track artist, so a
    # loose album isn't filed under Unknown, and all of it stays in one folder.
    artists = Counter(a[0] for f in files if (a := _several(f.tags.get("artist"))))
    # Ties go to the name first in character order, as the editor works it out.
    fallback = min(artists.items(), key=lambda kv: (-kv[1], kv[0]))[0] if artists else None
    # Discs without a count of them: as on an album that says it has several, or one disc's
    # tracks are named 01 beside another's 2-01 (rc.29 findings).
    discs = max((_disc(f.tags.get("disc")) for f in files), default=0)
    for f in files:
        f.made = {k: f.tags[k] for k in NAMING if none(f.tags.get(k)) is not None}
        # An album credited to several artists is filed under the first (decision 0062).
        credited = f.tags.get("albumartists")
        if isinstance(credited, list) and len([c for c in credited if c]) > 1:
            f.made["albumartists"] = [c for c in credited if c]
        if "albumartist" not in f.made and fallback:
            f.made["albumartist"] = fallback
        if discs > 1 and "disctotal" not in f.made:
            f.made["disctotal"] = discs


def _lacking(files: Sequence[File], template: str) -> str:
    """Why an album can't be renamed: a folder or file name one of its files has nothing for,
    which would be called Unknown."""
    for f in files:
        lacks: list[str] = []
        for piece in template.split("/"):
            used = re.findall(r"%(\w+)%", piece)
            if used and all(none(f.made.get(u)) is None for u in used):
                lacks += [_SAID.get(u, u) for u in used if _SAID.get(u, u) not in lacks]
        if lacks:
            either = lacks[0] if len(lacks) == 1 else ", ".join(lacks[:-1]) + " or " + lacks[-1]
            return (
                f"{f.name} has no {either}, which its names are made from. "
                "Edit the album first, or identify it again."
            )
    return ""


def _apart(files: Sequence[File]) -> None:
    """Files that would get one name get (2), (3) after it; a file that has its name already
    keeps it, so that nothing changes when names are worked out again."""
    taken: dict[str, set[str]] = {}
    for f in sorted(files, key=lambda f: (f.to != f.old, _numbered(f))):
        folder, _, name = f.to.rpartition("/")
        there = taken.setdefault(folder, set())
        new = numbered(name, there)
        there.add(new)
        f.to = f"{folder}/{new}" if folder else new


def _numbered(f: File) -> int:
    """The number a file has behind the name it is to get, from the last time: it keeps it,
    after the ones before it."""
    stem, new = f.old.rsplit(".", 1)[0], f.to.rsplit(".", 1)[0]
    rest = stem[len(new) :] if stem.startswith(f"{new} (") else ""
    return int(rest[2:-1]) if re.fullmatch(r" \(\d+\)", rest) else 1 << 30


def _swapped(files: Sequence[File]) -> bool:
    """Whether each of some files is to get the name another of them has: none can go first."""
    left = {f.old: f.to for f in files if f.to != f.old}
    while left:
        free = [old for old, to in left.items() if to not in left]
        if not free:
            return True
        for old in free:
            del left[old]
    return False


def _copies(files: Sequence[File], parts: Sequence[Sequence[str]]) -> Sequence[Sequence[str]]:
    """The parts of a folder; where they are one album twice, its copies, the better first."""
    mine = {n for part in parts for n in part}
    here = [f for f in files if f.name in mine]
    releases = {str(f.tags.get("mb_albumid") or "") for f in here}
    if len(parts) < 2 or len(releases) != 1 or "" in releases:
        return parts

    def track(f: File) -> twice.Track:
        number = none(f.tags.get("track"))
        spot = (_disc(f.tags.get("disc")) or 1, number or f.tags.get("title"))
        return twice.Track(f.name, spot, **f.sound)

    return twice.copies([track(f) for f in here])


# The folder an album gets whose names ask for one: another, where that has other music in it.
# Told the files, the folder, and those the other albums of this folder get, with their files.
Beside = Callable[[Sequence[File], str, Mapping[str, Sequence[File]]], str]


def place(
    files: Sequence[File],
    template: str,
    parts: Sequence[Sequence[str]] = (),
    beside_it: Beside | None = None,
    strict: bool = True,
) -> tuple[str, Sequence[Sequence[str]]]:
    """Each file's place by the library's names (File.to); why the album stays as it is, if it
    does; and the files of each album, or copy, that gets a folder of its own. parts: those of
    each album in a folder of several, as Use left them. strict: as Rename was asked for; else
    names are made as well as can be."""
    make(files)
    parts = _copies(files, parts)
    if strict and (why := _lacking(files, template)):
        return why, parts
    for f in files:
        f.to = path_for(template, f.made, f.ending)
    given: dict[str, Sequence[File]] = {}
    for part in parts or [[f.name for f in files]]:
        names = set(part)
        mine = [f for f in files if f.name in names]
        _apart(mine)
        tops = {f.to.rpartition("/")[0] for f in mine}
        if strict and len(tops) > 1:
            return SPLIT, parts
        if beside_it is None or len(tops) != 1:
            continue
        [top] = tops
        new = beside_it(mine, top, given)
        given[new] = mine
        for f in mine if new != top else ():
            f.to = new + f.to[len(top) :]
    return SWAPPED if strict and _swapped(files) else "", parts
