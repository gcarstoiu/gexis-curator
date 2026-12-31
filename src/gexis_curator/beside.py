# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder of its own for an album whose folder's name another album has (decision 0108):
another edition of the same album, or a copy in another format. Moved or copied in, such an
album was refused; renamed where it was, its files went in between the other album's, as
their names differ by their endings (rc.29 findings). A second version kept in a folder inside
the album's, or among its files, gets one too; a disc of the album goes into the album's folder."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

from mediafile import MediaFile

from .listing import left_out
from .loose import plain
from .matching import AUDIO, _part
from .media import tagged
from .writing import NAME_MAX, alike, in_bytes

# An edition's words longer than this say too much for a folder's name.
LONGEST = 60
# A disc's number in the name of its folder: CD2, Disc 2, Vinyl 3 (library.disc_groups).
_DISC = re.compile(
    r"(?:dis[ck]|cd|cassette|digital\s+media|vinyl)[\W_]*(\d{1,2})(?!\d)", re.IGNORECASE
)

# What a file says of the album it is of (about).
About = Mapping[str, str]


def _audio(folder: Path, inside: bool = True) -> list[Path]:
    """The music in a folder, and in the folders directly in it (inside), as an album's discs
    are."""
    found = []
    folders = [f for f in sorted(folder.iterdir()) if f.is_dir()] if inside else []
    for here in (folder, *folders):
        try:
            found += [
                path
                for path in sorted(here.iterdir())
                if path.suffix.lower() in AUDIO and not left_out(path.name) and path.is_file()
            ]
        except OSError:
            if here == folder:
                raise
            # A folder inside that can't be read (a share's own, a scans folder) holds no music
            # the curator knows of; the music beside it is still there.
    return found


def others(top: Path, mine: Iterable[Path], inside: bool = True) -> list[Path]:
    """The music another album has in this folder already."""
    if not top.is_dir():
        return []
    # By what they are on the disk, as a folder may go by its name in either case.
    own = {_which(path) for path in mine}
    return [path for path in _audio(top, inside) if _which(path) not in own]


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
        return str((said[field] if field in said else tagged(media, field)) or "")

    return said_by({f: of(f) for f in _SAYS}, getattr(media, "format", ""), path.parent.name)


def _nothing(_paths: Sequence[Path]) -> str:
    return ""


def _told(paths: Sequence[Path]) -> list[About]:
    return [about(path) for path in paths]


def disc_of(folder: str) -> str:
    """The disc a folder is of, by its name, where that says it."""
    found = _DISC.search(folder)
    return str(int(found[1])) if found else ""


_SAYS = (
    *("mb_albumid", "albumdisambig", "album", "albumartist", "artist"),
    *("disc", "track", "title", "mb_trackid"),
)


def said_by(tags: Mapping[str, Any], kind: Any, folder: str) -> dict[str, str]:
    """What a file's tags, its format and the name of the folder it lies in say: the release,
    what tells its edition apart, and what tells whether two files are of one album, and one
    track of it."""
    return {
        "release": str(tags.get("mb_albumid") or ""),
        "edition": str(tags.get("albumdisambig") or ""),
        "format": str(kind or "").upper(),
        "album": plain(tags.get("album")),
        "artist": plain(tags.get("albumartist") or tags.get("artist")),
        "disc": str(tags.get("disc") or "") or disc_of(folder),
        "track": str(tags.get("track") or ""),
        "title": plain(tags.get("title")),
        "recording": str(tags.get("mb_trackid") or ""),
    }


def _one_album(one: About, other: About) -> bool:
    """Whether two files are of one album: of one release, or, where one of them names none, of
    one title and artist."""
    if one["release"] and other["release"]:
        return one["release"] == other["release"]
    return bool(one["album"]) and (one["album"], one["artist"]) == (other["album"], other["artist"])


def track_of(file: About) -> tuple[str, str]:
    """Which track of an album a file is: its disc and number, else (no number) its title."""
    if file["track"]:
        return (file["disc"] or "1", file["track"])
    return ("", file["title"])


def _tracks(files: Iterable[About]) -> set[tuple[str, str]]:
    return {track_of(f) for f in files}


def _there_already(mine: About, there: Sequence[About]) -> bool:
    """Whether a file's track is one of these: by its disc and number, else its title, or by
    the recording it is of."""
    key = track_of(mine)
    for other in there:
        if key != ("", "") and key == track_of(other):
            return True
        if mine.get("recording") and mine["recording"] == other.get("recording"):
            return True
    return False


def how_many_there(mine: Sequence[About], there: Sequence[About]) -> int:
    """How many of the files, as tracks of an album, are among those already there."""
    return sum(_there_already(m, there) for m in mine)


# How much of a folder's music that names no release must be tracks of the album for it to be
# taken for the album: four fifths.
MOST = 0.8


def have(mine: Sequence[About], there: Sequence[About]) -> int | None:
    """How many of the files, as tracks of an album, a folder of the library has, if it is the
    same album, else None: of the one release that both name; or, where its files name none, of
    the same album and artist, with at least MOST of its files tracks of the album by their
    number and title. Another edition, by its title or its tracks, is never taken for it."""
    release = mine[0]["release"] if mine else ""
    if not release or not there or any(m["release"] != release for m in mine):
        return None
    if {t["release"] for t in there} == {release}:
        return how_many_there(mine, there)
    if {t["release"] for t in there} != {""}:
        return None
    if any((t["album"], t["artist"]) != (mine[0]["album"], mine[0]["artist"]) for t in there):
        return None
    if not mine[0]["album"]:
        return None

    def named(one: About, other: About) -> bool:
        return (
            bool(one["title"])
            and one["title"] == other["title"]
            and track_of(one) == track_of(other)
        )

    tracks = sum(any(named(m, t) for m in mine) for t in there)
    if tracks < MOST * len(there):
        return None
    return sum(any(named(m, t) for t in there) for m in mine)


def tracks_in(top: Path) -> set[tuple[str, str]]:
    """The tracks of the music in a folder, and in those directly in it, whatever the format
    and name of each file."""
    if not top.is_dir():
        return set()
    return {track_of(about(path)) for path in _audio(top)} - {("", "")}


def stems_in(top: Path) -> set[str]:
    """The names of the music in a folder, without their endings, as a disk that doesn't tell
    capitals apart has them."""
    return {alike(path.stem) for path in _audio(top, inside=False)} if top.is_dir() else set()


def is_a_disc(mine: Sequence[About], there: Sequence[About]) -> bool:
    """Whether these files are the rest of the album that is there, as another disc of it: of
    one release, and none of them a track it has already."""
    return all(_one_album(mine[0], f) for f in there) and not _tracks(mine) & _tracks(there)


def is_the_rest(mine: Sequence[About], there: Sequence[About]) -> bool:
    """Whether these files are the rest of an album that is there: of one release, which both
    name, and none of their tracks there already. Another edition, or a copy of the same
    tracks, has a folder of its own."""
    release = mine[0]["release"] if mine else ""
    return (
        bool(release)
        and all(m["release"] == release for m in mine)
        and all(t["release"] == release for t in there)
        and not how_many_there(mine, there)
    )


def folder_for[File](
    top: str,
    subject: str,
    mine: Callable[[], Sequence[About]],
    there: Callable[[str, bool], Sequence[File]],
    tell: Callable[[Sequence[File]], Sequence[About]],
    asks: Callable[[Sequence[File]], str],
    given: Container[str] = (),
    wanted: bool = False,
) -> tuple[str, Sequence[File]]:
    """The folder an album in one (subject) gets, whose names ask for another (top): that one,
    unless another album has its music there; else the one beside it that it has already, or
    none, where it needs a new one: then with the files it is to be told apart from.
    mine: what its files say; there: the music of others in a folder, and in those directly in
    it (True) or not; tell: what these say; asks: the folder their own names ask for; given:
    the folders that the other albums of this folder get; wanted: whether another album's names
    ask for the same folder, which this one, beside it, then leaves to that: an MP3 copy renamed
    before its album took the album's name in the next run. Asks the disk, or the index
    (naming.py), for no more than it needs."""
    taken = top in given
    if not top or (top == subject and not taken):
        return top, ()
    files = there(top, True)
    inside = subject.startswith(f"{top}/") and not taken
    if files and inside and is_a_disc(mine(), tell(files)):
        return top, ()
    if files and not taken and is_the_rest(mine(), tell(files)):
        return top, ()
    above = subject.rpartition("/")[0]
    if not files and not taken and above and above != top:
        # A second version, kept inside the folder of an album that is to have this one: the
        # name is that album's, whichever is renamed first.
        above_it = there(above, False)
        if above_it and asks(above_it) == top and not is_a_disc(mine(), tell(above_it)):
            files = above_it
    if not files and not taken:
        return (subject if wanted and is_beside(subject, top) else top), ()
    if is_beside(subject, top) and subject not in given:
        return subject, ()
    return "", files


def on_the_disk(
    root: Path,
    top: str,
    subject: str,
    mine: Sequence[Path],
    says: Callable[[], Sequence[About]],
    given: Mapping[str, About] = MappingProxyType({}),
    asks: Callable[[Sequence[Path]], str] | None = None,
    wanted: Container[str] = (),
) -> str:
    """folder_for, by what is on the disk now; a new folder beside the other by the first name
    that is free. given: with what the album says that gets each. asks: not given just before
    it is written, when only what is in the folder counts: the name was worked out before.
    wanted: the folders that other albums' names ask for (naming.wanted)."""

    def there(folder: str, inside: bool) -> list[Path]:
        return others(root / folder, mine, inside) if inside or asks is not None else []

    asked = asks or _nothing
    folder, its = folder_for(top, subject, says, there, _told, asked, given, top in wanted)
    if folder:
        return folder
    theirs = given.get(top) or (about(its[0]) if its else says()[0])
    new = name(root / top, says()[0], theirs, [root / g for g in given])
    return new.relative_to(root).as_posix()


def name(
    top: Path, mine: Mapping[str, str], theirs: Mapping[str, str], given: Container[Path] = ()
) -> Path:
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
    return next(path for path in free if not os.path.lexists(path) and path not in given)


def is_beside(folder: str, wanted: str) -> bool:
    """Whether a folder has the name wanted with something in brackets after it."""
    return (
        folder.startswith(f"{wanted} (")
        and folder.endswith(")")
        and "/" not in folder[len(wanted) :]
    )
