# SPDX-License-Identifier: GPL-3.0-or-later
"""What is wrong with a music file that can't be read, in words (decision 0105): found by what
it begins with, and by reading it from beginning to end."""

from __future__ import annotations

import contextlib
import struct
import subprocess
import time
from pathlib import Path
from typing import Any

from . import plays

CHUNK = 1 << 20
_MB = 1 << 20


def _size(n: int) -> str:
    if n < 1024:
        return f"{n} bytes"
    return f"{n / _MB:,.1f} MB" if n >= _MB else f"{n / 1024:,.0f} KB"


def _tagged(head: bytes) -> int:
    """The length of the ID3 tag a file begins with, 0 without one."""
    if head[:3] != b"ID3" or len(head) < 10:
        return 0
    return 10 + ((head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9])


# What a file begins with, whatever its name says: the sort of file, and its ending; no
# ending where it is no music.
_BEGINS: tuple[tuple[bytes, str, str], ...] = (
    (b"fLaC", "a FLAC file", ".flac"),
    (b"OggS", "an Ogg file", ".ogg"),
    (b"RIFF", "a WAV file", ".wav"),
    (b"FORM", "an AIFF file", ".aiff"),
    (b"MAC ", "a Monkey’s Audio file", ".ape"),
    (b"wvpk", "a WavPack file", ".wv"),
    (b"DSD ", "a DSF file", ".dsf"),
    (bytes.fromhex("3026b2758e66cf11"), "a WMA file", ".wma"),
    (b"\x89PNG", "a picture", ""),
    (b"\xff\xd8\xff", "a picture", ""),
    (b"GIF8", "a picture", ""),
    (b"%PDF", "a PDF", ""),
    (b"PK\x03\x04", "a ZIP archive", ""),
    (b"Rar!", "a RAR archive", ""),
    (b"7z\xbc\xaf", "a 7-Zip archive", ""),
    (b"\x00\x05\x16\x07", "a file macOS keeps beside another", ""),
)
# Other endings of the same sorts, which are as right.
_ALSO = {".opus": ".ogg", ".oga": ".ogg", ".mp4": ".m4a", ".aif": ".aiff"}


def _sort_of(head: bytes, inside: bytes) -> tuple[str, str] | None:
    """What sort of file it is by how it begins; inside: what follows its ID3 tag."""
    for begins, what, ending in _BEGINS:
        if inside.startswith(begins):
            return what, ending
    if inside[4:8] == b"ftyp":
        return "an MP4 (M4A) file", ".m4a"
    if len(inside) > 1 and inside[0] == 0xFF and inside[1] & 0xE6 in (0xE2, 0xE4):
        return "an MP3 file", ".mp3"
    start = head[:512].lstrip().lower()
    if start.startswith((b"<!doctype", b"<html", b"<?xml", b"{")):
        return "a web page or an answer of a server", ""
    if head and all(c in b"\t\n\r" or 32 <= c < 127 for c in head[:512]):
        return "a text file", ""
    return None


def _said(error: OSError) -> str:
    return error.strerror or type(error).__name__


def why(path: Path, until: float) -> dict[str, Any]:
    """What keeps a file from being read. kind: 'disk' for a failing disk, 'gone', else 'file';
    plays: whether it plays all the same. until: when to stop reading files whole; those left
    are known by their beginning."""
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            head = f.read(1 << 16)
            tag = _tagged(head)
            f.seek(tag)
            inside = f.read(1 << 16) if tag else head
            # Read to its end, as a disk can fail further in.
            zeros, pos, read = 0, 0, True
            f.seek(0)
            leading = True
            while True:
                if time.monotonic() > until:
                    read = False
                    break
                try:
                    chunk = f.read(CHUNK)
                except OSError as error:
                    at = f"The disk gave an error {_size(pos)} into it ({_said(error)})."
                    return {"kind": "disk", "why": at}
                if not chunk:
                    break
                if leading:
                    bare = chunk.lstrip(b"\0")
                    zeros += len(chunk) - len(bare)
                    leading = not bare
                pos += len(chunk)
    except FileNotFoundError:
        return {"kind": "gone", "why": "It is gone since the last check."}
    except OSError as error:
        return {"kind": "disk", "why": f"The disk didn’t give it ({_said(error)})."}
    # Whether it plays all the same, as a sort of file that holds no tags does; and to its end,
    # as far as that can be told.
    sort = _tagless(inside)
    if sort is not None or (zeros < size and time.monotonic() < until and _plays(path)):
        early, whole = _end(path, size)
        if early:
            return {"kind": "file", "why": early}
        what = (
            f"but it is {sort}, which the curator can’t write tags to"
            if sort
            else "but the curator can’t make out its tags, nor write any"
        )
        said = (
            f"It plays, {what}. It can stay."
            if whole
            else f"Its beginning plays, {what}. Whether the rest of it is there can’t be told."
        )
        return {"kind": "file", "plays": True, "why": said}
    return {"kind": "file", "why": _wrong(path, size, head, inside, zeros, read)}


# Less than this missing at the end isn't told: about a second.
_LITTLE = 1 << 14


def _end(path: Path, size: int) -> tuple[str, bool]:
    """What is said of a file whose music breaks off, or ends in zeros; and whether it can be
    told of this sort of file at all."""
    end, sort = None, b""
    with contextlib.suppress(OSError, struct.error, IndexError):
        sort = plays.sort_of(path)
        end = plays.end_of(path, sort)
        if sort == b"" and (zeros := plays.zeros_at_the_end(path)) >= _LITTLE:
            return f"Stops early: the last {_size(zeros)} of {_size(size)} are zeros.", True
    if end is None:
        return "", sort not in (b"", b"mp3")
    if end.share is None:
        return "Stops early: it breaks off, and the rest of it is missing.", True
    missing = round((1 - end.share) * size)
    if missing < _LITTLE:
        return "", True
    if end.zeros:
        return f"Stops early: the last {_size(missing)} of {_size(size)} are zeros.", True
    return f"Stops early: about {end.share:.0%} of it is there.", True


def _tagless(inside: bytes) -> str | None:
    """A sort of music file that plays and that mediafile, and so beets, has no tags for."""
    if inside.startswith(b"OggS") and b"\x7fFLAC" in inside[:128]:
        return "FLAC sound in an Ogg file"
    pos = 0
    for _ in range(4):  # frames of AAC (ADTS) in a row, each saying its length
        head = inside[pos : pos + 7]
        if len(head) < 7 or head[0] != 0xFF or head[1] & 0xF6 != 0xF0:
            return None
        pos += max(7, (head[3] & 3) << 11 | head[4] << 3 | head[5] >> 5)
    return "AAC sound without an M4A file around it"


def _plays(path: Path) -> bool:
    """Whether the decoder that takes fingerprints makes music of its first seconds."""
    try:
        done = subprocess.run(  # noqa: S603
            ["fpcalc", "-length", "10", str(path)],  # noqa: S607
            capture_output=True,
            timeout=10,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return False
    return done.returncode == 0 and b"FINGERPRINT=" in done.stdout


def _cut_short(path: Path, size: int) -> int | None:
    """How long an MP4 file says it is, where that is longer than it is: its parts each say
    their length, and the one that says what it holds is often the last."""
    pos = 0
    with path.open("rb") as f:
        while pos + 8 <= size:
            f.seek(pos)
            head = f.read(16)
            length = int.from_bytes(head[:4], "big")
            if length == 1:
                length = int.from_bytes(head[8:16], "big")
            if length < 8:
                return None
            pos += length
    return pos if pos > size else None


def _wrong(path: Path, size: int, head: bytes, inside: bytes, zeros: int, read: bool) -> str:
    ending = path.suffix.lower()
    if not size:
        return "It is empty: nothing of it was ever copied, or it was lost."
    if (read and zeros == size) or (not read and not head.strip(b"\0")):
        return "It holds only zeros: the copy or download that made it never finished."
    sort = _sort_of(head, inside)
    if sort is not None and not sort[1]:
        return f"It is {sort[0]}, not music."
    if sort is not None and sort[1] != _ALSO.get(ending, ending):
        return f"It is {sort[0]}, named {ending}. With the ending {sort[1]} it can be read."
    if zeros > 4096:
        return f"Its first {_size(zeros)} of {_size(size)} are zeros: it is damaged."
    if size < 4096:
        return f"It ends at once: {_size(size)} are all there is of it."
    if sort is None:
        return "Nothing in it is music the curator knows: it is damaged, or another sort of file."
    if sort[1] == ".m4a" and (meant := _cut_short(path, size)) is not None:
        return f"It was cut short: {_size(size)} of {_size(meant)} are there, too few to play."
    return "Its beginning is damaged, so players can’t tell what it holds."
