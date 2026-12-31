# SPDX-License-Identifier: GPL-3.0-or-later
"""Files that play and that mutagen doesn't open, and mediafile and beets with it (rc.29
findings). Of twenty odd files made as other programs leave them, fourteen played in full and
were called unreadable: a tag that states a wrong length, so that its picture stands between it
and the music; more than a megabyte of nothing before the first frame; an ID3 version there
never was; a FLAC file with something before it, or with a block that holds other than it
says; and files with another sort's ending.

Such a file is looked at by its music: an MP3's frames, one after another, a FLAC's first
frame, checked by its checksum. What can be made out of its tags is kept. Reading it, mutagen
is given a stand-in that begins as it should. Writing it, the copy that takes its place begins
so: the music is byte for byte the file's, and what stood before it is kept by the undo record.
A file with another sort's ending is opened as what it is."""

from __future__ import annotations

import contextlib
import io
import os
import struct
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.id3 import ID3
from mutagen.mp3 import MP3

from . import media

# Frames in a row that make it an MP3 file, not bytes that look like one.
FRAMES = 6
# How far into a file its music is looked for: a picture left before it may be large.
FAR = 48 << 20
STEP = 1 << 20
# How much of the music, at each end, the stand-in holds (in_place.PIECE).
PIECE = 1 << 18

_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
_BITS = {
    # (MPEG-1?, layer): kbit/s by the header's index
    (True, 3): (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    (True, 2): (32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
    (False, 3): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    (False, 2): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}


@dataclass(frozen=True)
class Mended:
    """How a file is to begin, where its music does, and what was wrong with it."""

    kind: str  # mutagen's name for the sort of file
    start: int  # where its music begins in the file as it is
    head: bytes  # what is to stand before it
    ending: str
    why: str


def _frame(head: bytes) -> tuple[int, tuple[int, int, int]] | None:
    """An MPEG audio frame's length and what every frame of its file shares, by its header."""
    if len(head) < 4 or head[0] != 0xFF or head[1] & 0xE0 != 0xE0:
        return None
    version, layer = (head[1] >> 3) & 3, 4 - ((head[1] >> 1) & 3)
    rate, bits = (head[2] >> 2) & 3, head[2] >> 4
    if version == 1 or layer not in (2, 3) or rate == 3 or bits in (0, 15):
        return None
    kbit = _BITS[(version == 3, layer)][bits - 1]
    hertz, padded = _RATES[version][rate], (head[2] >> 1) & 1
    samples = 1152 if version == 3 or layer == 2 else 576
    return samples * kbit * 125 // hertz + padded, (version, layer, rate)


def _music_at(f: BinaryIO, pos: int, size: int) -> bool:
    """Whether frames follow one another from here: several, or to the end of the file."""
    shared = None
    for n in range(FRAMES):
        f.seek(pos)
        found = _frame(f.read(4))
        if found is None or (shared is not None and found[1] != shared):
            return False
        shared, pos = found[1], pos + found[0]
        if pos + 4 > size:
            return n > 1
    return True


def _first_frame(f: BinaryIO, start: int, size: int, far: int = FAR) -> int | None:
    pos = start
    while pos < min(size, start + far):
        f.seek(pos)
        piece = f.read(STEP + 1)
        at = piece.find(b"\xff")
        while 0 <= at < STEP:
            if (
                len(piece) > at + 1
                and piece[at + 1] & 0xE0 == 0xE0
                and _music_at(f, pos + at, size)
            ):
                return pos + at
            at = piece.find(b"\xff", at + 1)
        pos += STEP
    return None


def _mostly_music(f: BinaryIO, start: int, size: int) -> bool:
    """Whether what follows is an MP3's frames to the end, but for a tag there or a damaged
    spot: a video with MP3 sound has them too, between its pictures."""
    pos, covered, breaks = start, 0, 0
    while pos + 4 <= size:
        f.seek(pos)
        if (found := _frame(f.read(4))) is not None:
            pos, covered = pos + found[0], covered + found[0]
            continue
        breaks += 1
        on = _first_frame(f, pos + 1, size, 1 << 16)
        if on is None or breaks > 50:
            break
        pos = on
    return covered >= 0.8 * (size - start)


def _id3(data: bytes) -> Any:
    return ID3(io.BytesIO(data))  # type: ignore[no-untyped-call]


def _tag_of(f: BinaryIO, end: int) -> bytes:
    """What can be read of the ID3 tag a file begins with, as a tag that says its length
    right; nothing where there is none, or nothing in it can be made out."""
    f.seek(0)
    raw = f.read(min(end, FAR))
    if raw[:3] != b"ID3" or len(raw) < 20:
        return b""
    version = raw[3] if raw[3] in (2, 3, 4) else 4
    length = len(raw) - 10
    stated = bytes([(length >> 21) & 127, (length >> 14) & 127, (length >> 7) & 127, length & 127])
    for major in dict.fromkeys((version, 4, 3)):
        tags = None
        with contextlib.suppress(Exception):  # not a tag of this version
            tags = _id3(b"ID3" + bytes([major, 0, 0]) + stated + raw[10:])
        if tags:
            out = io.BytesIO()
            tags.save(out, v2_version=3 if major == 3 else 4)
            return out.getvalue()
    return b""


def _crc8(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc << 1) ^ 0x07 if crc & 0x80 else crc << 1
    return crc & 0xFF


def _flac_frame(head: bytes, first_of_all: bool = False) -> bool:
    """Whether a FLAC frame begins here: its sync, no value that stands for none, and its
    header's own checksum. first_of_all: the stream's first, by its number."""
    if len(head) < 16 or head[0] != 0xFF or head[1] & 0xFE != 0xF8 or head[3] & 1:
        return False
    if not head[2] >> 4 or head[2] & 15 == 15 or head[3] >> 4 > 10 or (head[3] >> 1) & 7 == 3:
        return False
    if first_of_all and head[4]:
        return False
    # The number of the frame or sample, as UTF-8 writes one, then what the codes ask for.
    first = head[4]
    more = 0 if first < 0x80 else next((n for n in range(1, 7) if not first & (0x80 >> (n + 1))), 7)
    if 0x80 <= first < 0xC0 or more > 6:
        return False
    end = 5 + more + {6: 1, 7: 2}.get(head[2] >> 4, 0) + {12: 1, 13: 2, 14: 2}.get(head[2] & 15, 0)
    return end < len(head) and _crc8(head[:end]) == head[end]


def _comments(block: bytes) -> bytes:
    """A comment block with the comments that are whole, and as many as it says."""
    at = 4 + int.from_bytes(block[:4], "little")
    if at + 4 > len(block):
        return b""
    vendor, at, kept = block[:at], at + 4, []
    while at + 4 <= len(block):
        length = int.from_bytes(block[at : at + 4], "little")
        text = block[at + 4 : at + 4 + length]
        if len(text) < length or b"=" not in text:
            break
        kept.append(block[at : at + 4 + length])
        at += 4 + length
    return vendor + struct.pack("<I", len(kept)) + b"".join(kept)


def _flac(f: BinaryIO, size: int) -> Mended | None:
    f.seek(0)
    head = f.read(FAR)
    begins = head.find(b"fLaC")
    if begins < 0:
        return None
    pos, blocks = begins + 4, []
    while pos + 4 <= len(head):
        last, kind = head[pos] & 0x80, head[pos] & 0x7F
        block = head[pos + 4 : pos + 4 + int.from_bytes(head[pos + 1 : pos + 4], "big")]
        blocks.append((kind, block))
        pos += 4 + len(block)
        if last or _flac_frame(head[pos : pos + 24]):
            break
    if not blocks or blocks[0][0] != 0 or len(blocks[0][1]) != 34 or not any(blocks[0][1][10:13]):
        return None  # without what its first block says, no player knows what it holds
    if not _flac_frame(head[pos : pos + 24]):
        # Its blocks' lengths lead somewhere else: the first frame after the first block.
        at = head.find(b"\xff", begins + 42)
        while at >= 0 and not _flac_frame(head[at : at + 24], first_of_all=True):
            at = head.find(b"\xff", at + 1)
        if at < 0:
            return None
        pos = at
    good = [(0, blocks[0][1])]
    for kind, block in blocks[1:]:
        if kind == 4:
            block = _comments(block)
        if kind == 6 and not _picture(block):
            continue
        if kind in (2, 3, 4, 5, 6) and block:
            good.append((kind, block))
    made = b"".join(
        bytes([kind | (0x80 if n == len(good) - 1 else 0)]) + len(block).to_bytes(3, "big") + block
        for n, (kind, block) in enumerate(good)
    )
    return Mended("FLAC", pos, b"fLaC" + made, ".flac", "its beginning is damaged")


def _picture(block: bytes) -> bool:
    try:
        Picture(block)  # type: ignore[no-untyped-call]
    except Exception:  # not a picture as it says
        return False
    return True


def look(path: Path) -> Mended | None:
    """How a file that mutagen doesn't open can be: None where its music isn't found."""
    size = path.stat().st_size
    with path.open("rb") as f:
        begins = f.read(1 << 16)
        flac = _flac(f, size) if b"fLaC" in begins or path.suffix.lower() == ".flac" else None
        if flac is not None:
            return flac
        tag = 0
        if begins[:3] == b"ID3" and all(b < 128 for b in begins[6:10]):
            tag = 10 + ((begins[6] << 21) | (begins[7] << 14) | (begins[8] << 7) | begins[9])
        # Where the tag ends by its own word, else from the beginning.
        start = tag if tag < size and _music_at(f, tag, size) else _first_frame(f, 0, size)
        if start is None or not _mostly_music(f, start, size):
            return None
        return Mended("MP3", start, _tag_of(f, start), ".mp3", "its beginning is damaged")


def write(source: Path, target: Path, mended: Mended) -> None:
    """A copy of the file that begins as it should; the music as it is."""
    with source.open("rb") as f, target.open("wb") as out:
        out.write(mended.head)
        f.seek(mended.start)
        while piece := f.read(STEP):
            out.write(piece)


_REAL: Callable[..., Any] = mutagen.File
_BY_ENDING = {"MP3": ".mp3", "FLAC": ".flac"}


def _as_it_is(path: Path) -> Any:
    """A file with another sort's ending, opened as what it begins as."""
    with path.open("rb") as f:
        head = f.read(4)
    if head == b"fLaC":
        return FLAC(str(path))  # type: ignore[no-untyped-call]
    if head[:3] == b"ID3" or _frame(head):
        return MP3(str(path))  # type: ignore[no-untyped-call]
    return None


def _opened(filething: Any, *args: Any, **kwargs: Any) -> Any:
    """mutagen.File, and where it doesn't open a file, what can be made of it. filething: a
    path, or mutagen's own of one, as mediafile hands over."""
    why: mutagen.MutagenError | None = None
    try:
        if (found := _REAL(filething, *args, **kwargs)) is not None:
            return found
    except mutagen.MutagenError as error:
        why = error
    named = getattr(filething, "filename", None) or filething
    path = Path(str(named)) if isinstance(named, str | os.PathLike) else None
    if path is not None and path.is_file():
        for opened in (_as_it_is, _stand_in):
            with contextlib.suppress(mutagen.MutagenError, OSError, ValueError, struct.error):
                if (made := opened(path)) is not None:
                    return made
    if why is not None:
        raise why
    return None


def _stand_in(path: Path) -> Any:
    """The file as mutagen reads it once it begins as it should, by a stand-in as long as it
    would be: what is between the music's ends takes no room on the disk."""
    mended = look(path)
    if mended is None:
        return None
    size = path.stat().st_size
    length = len(mended.head) + size - mended.start
    with tempfile.TemporaryDirectory(prefix="curator-mend-") as folder:
        other = Path(folder) / f"music{mended.ending}"
        with path.open("rb") as f, other.open("wb") as out:
            out.write(mended.head)
            f.seek(mended.start)
            out.write(f.read(PIECE))
            last = max(mended.start + PIECE, size - PIECE)
            if last < size:
                f.seek(last)
                out.seek(length - (size - last))
                out.write(f.read())
            out.truncate(length)
        opened = _REAL(str(other))
    if opened is not None:
        opened.curator_mended = mended
        opened.filename = str(path)
        opened.save = _only_as_a_copy
    return opened


def _only_as_a_copy(*_args: Any, **_kwargs: Any) -> None:
    """Written, it is written as a copy that begins as it should (writing.write_copy)."""
    raise mutagen.MutagenError("a file whose beginning is damaged is written as a copy")


def of(opened: Any) -> Mended | None:
    """What had to be made good to open a file, if anything."""
    found = getattr(opened, "curator_mended", None)
    return found if isinstance(found, Mended) else None


@contextlib.contextmanager
def begins_well(path: Path, mended: Mended | None) -> Iterator[Path]:
    """The file for a decoder, which may not find the music either: a copy that begins as it
    should, for as long as it is needed, where the file doesn't."""
    if mended is None:
        yield path
        return
    with tempfile.TemporaryDirectory(prefix="curator-mend-") as folder:
        copy = Path(folder) / f"music{mended.ending}"
        write(path, copy, mended)
        yield copy


def ending(path: Path) -> str:
    """The ending a file's name should have: its own, unless it is another sort of file."""
    try:
        opened = mutagen.File(str(path))
    except mutagen.MutagenError:
        return path.suffix.lower()
    right = _BY_ENDING.get(type(opened).__name__)
    own = path.suffix.lower()
    return right if right and own in (".mp3", ".flac") and own != right else own


def install() -> None:
    """From here on every file is opened so, by mediafile and beets too: called where the
    service and each worker start."""
    media.install()
    mutagen.File = _opened


install()
