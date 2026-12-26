# SPDX-License-Identifier: GPL-3.0-or-later
"""Tags written into the file itself (decision 0106, which amends 0018), where they fit in
the space the old ones used. Copying a file whole to change a few bytes of its tags took 5.8
seconds an album on George's server, 3.5 hours for 2,188 of them.

Everything is worked out on a stand-in: an empty file as long as the music file, holding only
what comes before the audio and after it, and the audio's first and last pieces. mutagen
changes its tags there. Only when that left the audio where it was are the two ends written
over the file's own, and the caller has kept the old ones by then (the undo record), so a
power cut in between is put right at the next start.

Not for a file with another name on the disk (a hard link, such as a download program's), nor
one the service may not write to: those are copied and swapped in, as every file was."""

from __future__ import annotations

import contextlib
import hashlib
import os
import stat
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mediafile import MediaFile

from . import writing

# How much of the audio, at its beginning and its end, the stand-in holds: what mutagen reads
# of it to know the format. The first and last CHECK bytes are compared before and after.
PIECE = 1 << 18
CHECK = 1 << 16


class NotTheSame(Exception):
    """The file isn't the one the tags were worked out for; nothing was written."""


@dataclass(frozen=True)
class Change:
    """A file's two ends as they are and as they are to be, and what is between them."""

    start: int  # where the audio begins, and the head ends
    end: int  # where it ends
    size: int
    head: bytes
    tail: bytes
    new_head: bytes
    new_tail: bytes
    audio: str  # the checksum of the audio's first and last bytes
    images: tuple[bytes, ...] = ()  # the pictures in its ends, kept once each by the record

    @property
    def nothing(self) -> bool:
        """Whether the file would be as it is, as with the cover it has already."""
        return (self.head, self.tail) == (self.new_head, self.new_tail)

    def detail(self) -> dict[str, Any]:
        """What the undo record keeps to know the file by."""
        return {
            "in_place": {
                "start": self.start,
                "end": self.end,
                "size": self.size,
                "size_after": self.end + len(self.new_tail),
                "audio": self.audio,
                "before": ends_sum(self.head, self.tail),
                "after": ends_sum(self.new_head, self.new_tail),
            }
        }


def ends_sum(head: bytes, tail: bytes) -> str:
    return hashlib.sha256(len(head).to_bytes(8, "big") + head + tail).hexdigest()


def _read(fd: int, at: int, count: int) -> bytes:
    out = b""
    while count > 0 and (piece := os.pread(fd, count, at)):
        out += piece
        at, count = at + len(piece), count - len(piece)
    return out


def _write(fd: int, at: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        done = os.pwrite(fd, view, at)
        at, view = at + done, view[done:]


def audio_sum(fd: int, start: int, end: int) -> str:
    """A checksum of the audio's first and last bytes."""
    first = _read(fd, start, min(CHECK, end - start))
    last = _read(fd, max(start, end - CHECK), min(CHECK, end - start))
    return _sum_of(first, last)


def _sum_of(first: bytes, last: bytes) -> str:
    return hashlib.sha256(first + last).hexdigest()


def worked_out(
    path: Path, edit: Callable[[Path], None], where: writing.Layout | None = None
) -> Change | None:
    """The change of tags as it would be made in the file itself; None where it can't be, for
    whatever reason: then the file is written to a copy, which also says what is wrong. The
    file is opened once here, and its two ends read once: on a disk that turns, each look at
    it is a wait (decision 0110). where: its layout, where that is known."""
    try:
        there = path.lstat()
        if not stat.S_ISREG(there.st_mode) or there.st_nlink != 1 or not os.access(path, os.W_OK):
            return None
        where = where or writing.layout(path)
        if where.mended is not None:
            return None  # its beginning is made anew
        size = there.st_size
        at = max(0, min(where.end, size) - PIECE)
        fd = os.open(path, os.O_RDONLY)
        try:
            first = _read(fd, 0, min(size, where.start + PIECE))
            last = _read(fd, at, size - at)
        finally:
            os.close(fd)
        head, tail = first[: where.start], b"" if where.ogg else last[where.end - at :]
        known = _sum_of(
            first[where.start : min(where.start + CHECK, where.end)],
            last[max(where.start, where.end - CHECK) - at : where.end - at],
        )
        with _stand_in(path, size, first, at, last) as other:
            audio = _pieces(other, where)
            images = tuple(i.data for i in MediaFile(str(other)).images or [])
            edit(other)
            now = writing.layout(other)
            if (now.kind, now.start, now.end) != (where.kind, where.start, where.end):
                return None
            new_head, new_tail = writing.envelope(other, now)
            if len(new_tail) > len(tail) or _pieces(other, where) != audio:
                return None
    except Exception:  # a file it can't be told for is written to a copy
        return None
    return Change(where.start, where.end, size, head, tail, new_head, new_tail, known, images)


@contextlib.contextmanager
def _stand_in(path: Path, size: int, first: bytes, at: int, last: bytes) -> Any:
    """A file as long as the music file, with its ends and a piece of the audio at each; what
    is between them takes no room on the disk. Its name ends as the file's does."""
    with tempfile.TemporaryDirectory(prefix="curator-tags-") as folder:
        other = Path(folder) / f"music{path.suffix}"
        with other.open("wb") as out:
            out.write(first)
            out.seek(at)
            out.write(last)
            out.truncate(size)
        yield other


def _pieces(path: Path, where: writing.Layout) -> tuple[bytes, bytes]:
    with path.open("rb") as f:
        f.seek(where.start)
        first = f.read(min(PIECE, where.end - where.start))
        f.seek(max(where.start, where.end - PIECE))
        return first, f.read(min(PIECE, where.end - where.start))


def written(path: Path, change: Change) -> None:
    """The new ends written over the old: only the bytes that differ. The old ones are kept by
    now. The file is checked to be the one the change was worked out for, and read back."""
    fd = os.open(path, os.O_RDWR)
    try:
        if (
            os.fstat(fd).st_size != change.size
            or _read(fd, 0, change.start) != change.head
            or _read(fd, change.end, len(change.tail)) != change.tail
        ):
            raise NotTheSame(f"{path.name} changed while it was being written.")
        _over(fd, change, change.new_head, change.new_tail)
    finally:
        os.close(fd)


def _over(fd: int, at: Any, head: bytes, tail: bytes) -> None:
    """Both ends written where they belong, and read back."""
    old = _read(fd, 0, at.start)
    if len(head) != at.start:
        raise NotTheSame("The tags kept don’t fit the file.")
    if head != old:
        first = next(i for i, (a, b) in enumerate(zip(head, old, strict=True)) if a != b)
        last = next(i for i in range(at.start - 1, -1, -1) if head[i] != old[i])
        _write(fd, first, head[first : last + 1])
    size = os.fstat(fd).st_size
    if _read(fd, at.end, size - at.end) != tail:
        _write(fd, at.end, tail)
        os.ftruncate(fd, at.end + len(tail))
    if size == at.end + len(tail):
        # As long as it was: the disk needn't also write down when it was changed, which on a
        # disk that turns is as long a wait again (decision 0110).
        os.fdatasync(fd)
    else:
        os.fsync(fd)
    if (
        _read(fd, 0, at.start) != head
        or _read(fd, at.end, len(tail) + 1) != tail
        or audio_sum(fd, at.start, at.end) != at.audio
    ):
        raise writing.NotKept("what was read back isn’t what was written")


@dataclass(frozen=True)
class _Kept:
    start: int
    end: int
    audio: str


def _known(fd: int, kept: Mapping[str, Any]) -> tuple[_Kept, str, int]:
    """A file written this way, as it is now: its ends "before" or "after" the write, "other"
    when they are neither, or "changed" when its audio isn't the one."""
    at = _Kept(int(kept["start"]), int(kept["end"]), str(kept["audio"]))
    size = os.fstat(fd).st_size
    if size < at.end or audio_sum(fd, at.start, at.end) != at.audio:
        return at, "changed", size
    now = ends_sum(_read(fd, 0, at.start), _read(fd, at.end, size - at.end))
    if now == kept["before"] and size == int(kept["size"]):
        return at, "before", size
    if now == kept["after"] and size == int(kept["size_after"]):
        return at, "after", size
    return at, "other", size


def state_of(path: Path, kept: Mapping[str, Any]) -> str:
    fd = os.open(path, os.O_RDONLY)
    try:
        return _known(fd, kept)[1]
    finally:
        os.close(fd)


def is_as_written(path: Path, kept: Mapping[str, Any]) -> bool:
    """Whether a file is as a write left it. A write that changed nothing, whose record says
    the same of before and after, was kept until release candidate 32."""
    same = (kept["before"], kept["size"]) == (kept["after"], kept["size_after"])
    return state_of(path, kept) in (("before", "after") if same else ("after",))


def put_back(path: Path, kept: Mapping[str, Any], head: bytes, tail: bytes) -> str:
    """The old ends put back into a file written this way: "undone"; or "changed", and nothing
    written, when it isn't the file. Its ends may be anything, as after a power cut while they
    were written: its audio and its length say that it is the one."""
    fd = os.open(path, os.O_RDWR)
    try:
        at, state, size = _known(fd, kept)
        if state == "before":
            return "undone"
        if state == "changed" or not int(kept["size_after"]) <= size <= int(kept["size"]):
            return "changed"
        _over(fd, at, head, tail)
    finally:
        os.close(fd)
    return "undone"
