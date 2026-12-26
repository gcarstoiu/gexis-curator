# SPDX-License-Identifier: GPL-3.0-or-later
"""What an Undo looks at before it touches a file (the review of release candidate 31): whether
the libraries' folders are there, whether a copy it is to delete is the only one left, and
whether another album has the folder this one goes back to."""

from __future__ import annotations

import contextlib
import hashlib
import os
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from mediafile import MediaFile

from . import in_place, writing
from .away import away, says
from .listing import AUDIO, left_out

Record = dict[str, Any]


def respelt(record: Mapping[str, Any]) -> bool:
    """Whether a record is of a folder given other capitals, on a disk that doesn't tell them
    apart: no file went anywhere."""
    before, after = record["path_before"], record["path_after"]
    return bool(record["action"] == "folder" and before and after and before != after)


def is_music(path: Path) -> bool:
    return path.suffix.lower() in AUDIO and not left_out(path.name)


def sha_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(writing.CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def one_file(one: Path, other: Path) -> bool:
    """Whether two paths lead to one and the same file, by a link or another mount. A second
    name on the disk (a hard link) is a file of its own: the other keeps what it has."""
    if not os.path.samefile(one, other):
        return False
    linked = one.is_symlink() or other.is_symlink()
    return linked or one.stat().st_nlink < 2 or writing.itself(one, other)


def twice(one: Path, other: Path) -> bool:
    """Whether a file is there under both paths, as after a move between two disks that was cut
    off: copied already, and the old one not yet gone."""
    return (
        one.is_file()
        and other.is_file()
        and not one_file(one, other)
        and one.stat().st_size == other.stat().st_size
        and sha_of(one) == sha_of(other)
    )


class Roots:
    """The libraries' folders an album's files are in: a file that isn't there was deleted
    only where its library's folder is. given: each folder, and whether it had albums."""

    def __init__(self, given: Iterable[Sequence[Any]] = ()) -> None:
        self.given = [(Path(str(root)), bool(had)) for root, had in given]

    def away(self, *paths: Path | None) -> str:
        """Why these can't be told from files that were deleted, in words; '' where they can."""
        for root, had in dict.fromkeys(each for p in paths if p for each in self._of(p)):
            if why := away(root, had):
                return says(why).split(". ")[0]
        return ""

    def _of(self, path: Path) -> list[tuple[Path, bool]]:
        """The innermost of the folders a file is in, if it is in one."""
        roots = [(r, had) for r, had in self.given if r == path or r in path.parents]
        return sorted(roots, key=lambda each: len(each[0].parts))[-1:]


# ── A copy, and what it is a copy of ─────────────────────────────────────────────


def copies(records: Iterable[Record]) -> list[Record]:
    """The records of music files copied."""
    return [
        r
        for r in records
        if r["action"] == "copy" and r["path_after"] and is_music(Path(r["path_after"]))
    ]


def _quickly(path: Path) -> tuple[Any, ...]:
    """What tells most music files apart, from a few reads: how much audio it has, and its
    first and last bytes. Ogg's pages are numbered, so only how much."""
    try:
        where = writing.layout(path)
    except OSError:
        raise
    except Exception:  # not one the curator can take apart, as in quarantine
        return ("whole", path.stat().st_size)
    if where.ogg:
        return ("ogg", where.end - where.start)
    fd = os.open(path, os.O_RDONLY)
    try:
        return (where.end - where.start, in_place.audio_sum(fd, where.start, where.end))
    finally:
        os.close(fd)


class Read:
    """The files read whole, so that none is read twice, as long as nobody writes to it."""

    def __init__(self) -> None:
        self._sums: dict[str, tuple[tuple[int, ...], str]] = {}

    @staticmethod
    def _mark(path: Path) -> tuple[int, ...]:
        there = path.stat()
        return there.st_ino, there.st_size, there.st_mtime_ns, there.st_ctime_ns

    def sha(self, path: Path) -> str:
        kept = self._sums.get(str(path))
        return kept[1] if kept is not None and kept[0] == self._mark(path) else sha_of(path)

    def music(self, path: Path) -> tuple[str, str]:
        """All of a file's audio; or all of the file, where the curator can't tell its audio."""
        mark = self._mark(path)
        try:
            found = writing.examine(path)
        except OSError:
            raise
        except Exception:
            return "file", sha_of(path)
        self._sums[str(path)] = (mark, found.sha256)
        return "audio", found.digest


def _same_music(copy: Path, original: Path, read: Read | None) -> bool:
    if not original.is_file() or original.is_symlink() or one_file(copy, original):
        return False
    same = _quickly(copy) == _quickly(original)
    return same and (read is None or read.music(copy) == read.music(original))


def only_copy(
    records: Iterable[Record], copied: Mapping[str, Any], read: Read | None = None
) -> str:
    """Why the copies these records made stay: '' where each one's original is still there
    with the same music. The copy has other tags, so the music is compared, not the files.
    copied: the library they came from (root, and whether it had albums), the album's folder in
    it, and the folders its files were in, for a copy whose record doesn't say what of.
    read: reads the files whole, as before one is deleted; without it a few reads of each tell,
    as before a click is answered."""
    mine = [r for r in copies(records) if os.path.lexists(r["path_after"])]
    if not mine:
        return ""
    root, folder = Path(copied["root"]), str(copied["folder"])
    if away(root, bool(copied["had"])):
        return (
            f"{root} isn’t there now, so the curator can’t tell whether the original is still "
            "in it. The copy stays."
        )
    there = [
        root / f / name
        for f in dict.fromkeys(copied["folders"])
        if (root / f).is_dir()
        for name in sorted(os.listdir(root / f))
        if is_music(Path(name))
    ]
    for record in mine:
        copy = Path(record["path_after"])
        of = record["detail"].get("of")
        try:
            kept = any(_same_music(copy, o, read) for o in ([Path(of)] if of else there))
        except OSError as error:
            why = error.strerror or type(error).__name__
            return f"its original couldn’t be compared with it ({why}). The copy stays."
        if not kept:
            return (
                f"its original isn’t in {root / folder} any more, so this copy is the only one. "
                "It stays."
            )
    return ""


# ── The folder an album goes back to ─────────────────────────────────────────────


def where_now(record: Record) -> str:
    """Where a record left its file."""
    return str(record["path_after"] or record["detail"].get("to"))


def _goes_back(record: Record) -> bool:
    """Whether a record moved a music file out of its folder."""
    before, after = record["path_before"], record["path_after"] or record["detail"].get("to")
    return bool(
        record["action"] in ("move", "tags")
        and before
        and after
        and is_music(Path(before))
        and os.path.dirname(before) != os.path.dirname(after)
    )


def in_the_way(
    records: Sequence[Record],
    home: Path,
    stayed: Collection[str] | None,
    back: Collection[str] = (),
    now: Callable[[Record], str] = where_now,
) -> Path | None:
    """A music file of another album in the folder this one goes back to, if there is one.
    home: that folder; stayed: the music files that were left in it, by their names from there,
    as those on no track of the album are; None where that wasn't kept, before release
    candidate 32: then only a folder that was left empty can be told. back: files put back
    there by an Undo that got only so far. now: where a record's file is."""
    moved = {str(r["path_before"]): (now(r), r) for r in records if _goes_back(r)}
    emptied = {
        str(r["path_before"])
        for r in records
        if r["action"] == "folder" and not r["detail"].get("made") and not respelt(r)
    }
    where = {now(r) for r in records if r["action"] != "folder"}
    ours: set[tuple[int, int]] = set()  # by what they are, told of last, as it asks the disk

    def is_ours(path: Path) -> bool:
        """One of its own under a name in other capitals, on a disk that doesn't tell them
        apart."""
        for each in where if not ours else ():
            with contextlib.suppress(OSError):
                there = os.stat(each)
                ours.add((there.st_dev, there.st_ino))
        there = path.stat()
        return (there.st_dev, there.st_ino) in ours

    # Put there before a stop, and not told yet (replay.py).
    where |= {str((r["detail"].get("next") or {}).get("at")) for r in records}
    for folder in dict.fromkeys(os.path.dirname(p) for p in moved):
        at = Path(folder)
        if not (at == home or home in at.parents) or not at.is_dir():
            continue
        for name in sorted(os.listdir(at)):
            path = at / name
            if not is_music(path) or not path.is_file():
                continue
            if str(path) in moved:
                mine, record = moved[str(path)]
                # It never left, or is back; or it was on its way between two disks.
                if record["state"] == "kept" or mine == str(path) or not os.path.lexists(mine):
                    continue
                half = record["detail"].get("across") and twice(Path(mine), path)
                if not half and not is_ours(path):
                    return path
                continue
            if str(path) in where or str(path) in back:
                continue
            known = path.relative_to(home).as_posix() in stayed if stayed is not None else None
            another = known is False or (known is None and folder in emptied)
            if another and not is_ours(path) and _plays(path):
                return path
    return None


def _plays(path: Path) -> bool:
    """Whether a file can be read as music: one that can't is no album, as when it is back
    from quarantine alone."""
    try:
        MediaFile(str(path))
    except OSError:
        raise
    except Exception:
        return False
    return True


def taken(path: Path, folder: str) -> str:
    """That another album has the folder, and which."""
    named = ""
    try:
        media = MediaFile(str(path))
        album, artist = media.album, media.albumartist or media.artist
        named = f": “{album}”" + (f" by {artist}" if artist else "") if album else ""
    except Exception:  # not one that says
        named = ""
    return (
        f"its old folder, {folder}, holds another album now{named}. Nothing was put back. Once "
        "that album is somewhere else, Undo works again."
    )
