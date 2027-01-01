# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether a music file plays (decision 0113), by the decoders players use: what mutagen reads
of a file is its beginning, and one that stops half way, or is damaged inside, reads as well as
any other.

As a file is loaded, its first seconds are decoded and its end is looked for: where the music
is to end by what the file says of itself, and what is there. The health check decodes it from
beginning to end; a FLAC file's checksum then says whether it is still what was recorded.

A look at the beginning and the end only gives reason to doubt a file (decision 0124): what a
file says of its length can be wrong while its music is whole, and fpcalc gives up at the first
thing it can't decode, which players pass over. Its music settles it: an MP3's frames counted,
whether the last of it was broken off, and the file decoded whole.

A file can be damaged and play: players skip what they can't decode. How much of it is lost, and
how likely that is heard, is measured (hear.py, decision 0125)."""

from __future__ import annotations

import contextlib
import json
import struct
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

import mutagen

from .hear import CLEARLY, HARDLY, PROBABLY, SILENT, Gap, Heard, hear, patience
from .mend import _RATES, Mended, _first_frame, _flac_frame, _frame, begins_well
from .mend import of as mended
from .slots import SlotClient

# How many seconds of each file are decoded as it is loaded.
FIRST = 5
# Music missing for less than this isn't told: a frame or two at the end, which no one hears.
MISSING = 0.5
# Nor zeros at the end, in a file that doesn't say how long it is, for less than this.
SILENCE = 2.0
# Missing at the end, in seconds and as a share of the file: anyone hears it; less than SOME is
# hardly heard.
MUCH, SHARE, SOME = 10.0, 0.1, 2.0
# Nor what an MP3 loses in all where two were made one, with a tag left between them.
SKIPPED = 0.1
TAIL = 1 << 17
CHUNK = 1 << 20

# Sorts whose sound is written as it is, in which zeros are silence.
PLAIN = frozenset({".wav", ".aif", ".aiff", ".dsf"})


@dataclass(frozen=True)
class End:
    """How far a file's music goes: the share of it that is there, or the seconds, where the
    file says; zeros: whether the rest is there, as zeros."""

    share: float | None = None
    seconds: float | None = None
    zeros: bool = False


def clock(seconds: float) -> str:
    """2:51, or 1:02:51."""
    whole = max(0, round(seconds))
    hours, minutes = whole // 3600, whole % 3600 // 60
    return f"{hours}:{minutes:02}:{whole % 60:02}" if hours else f"{minutes}:{whole % 60:02}"


# Where the music ends ------------------------------------------------------------------


def _tags_at_the_end(f: BinaryIO, size: int) -> int:
    """Where a file ends without the tags that stand after its music: ID3v1, APEv2, Lyrics3."""
    end = size
    for _ in range(4):
        f.seek(max(0, end - 128))
        last = f.read(min(end, 128))
        if last[:3] == b"TAG" and len(last) == 128:
            end -= 128
        elif last[-32:-24] == b"APETAGEX":
            length, _items, flags = struct.unpack("<III", last[-20:-8])
            end -= length + (32 if flags & 0x80000000 else 0)
        elif last[-9:] == b"LYRICS200" and last[-15:-9].isdigit():
            end -= int(last[-15:-9]) + 15
        else:
            break
        if end <= 0:
            return size
    return end


def _zeros_from(f: BinaryIO, start: int, end: int) -> int:
    """Where the zeros begin that a file ends in; its end where it doesn't."""
    step = 4096

    def zeros(pos: int) -> bool:
        f.seek(pos)
        piece = f.read(min(step, end - pos))
        return not piece.strip(b"\0")

    if end - start < 2 * step or not zeros(end - step):
        return end
    low, high = start, end - step  # not zeros before low, zeros from high
    while high - low > step:
        middle = (low + high) // 2
        low, high = (low, middle) if zeros(middle) else (middle, high)
    return high


def _flac_end(f: BinaryIO, size: int) -> End | None:
    f.seek(0)
    head = f.read(1 << 16)
    begins = head.find(b"fLaC")
    if begins < 0 or len(head) < begins + 42:
        return None
    packed = int.from_bytes(head[begins + 18 : begins + 26], "big")
    rate, total = packed >> 44, packed & ((1 << 36) - 1)
    if not rate or not total:
        return None
    end = _tags_at_the_end(f, size)
    whole = _zeros_from(f, begins + 42, end)
    block = _block(f, begins)
    for back in (TAIL, 8 * TAIL) if block else ():
        at = max(begins + 42, whole - back)
        f.seek(at)
        tail = f.read(whole - at)
        last: tuple[int, int] | None = None
        pos = begun = len(tail)
        while (pos := tail.rfind(b"\xff", 0, pos)) >= 0:
            if not _flac_frame(tail[pos : pos + 24]):
                continue
            found = _samples(tail[pos : pos + 24], block, total)
            if found is None or found[0] > total:
                continue
            if last is not None and found[0] + found[1] == last[0]:
                break  # two frames in a row: both are what they look like
            if last is None or found[0] + found[1] > last[0]:
                last, begun = found, pos
        if last is not None:
            there = min(total, last[0] + last[1])
            if there < total and whole == end and not _crc16(tail[begun:]):
                # Its last frame is whole, so nothing broke off: it was cut out of a longer file
                # as it was, or its count is wrong.
                return None
            return End(seconds=there / rate, share=there / total, zeros=whole < end)
    return End(share=(whole - begins) / max(1, end - begins), zeros=True) if whole < end else None


def _first(f: BinaryIO, begins: int) -> tuple[int, int] | None:
    """Where the first frame a FLAC file has begins in its music, and how much it holds, in
    samples; None where none is found."""
    size = _block(f, begins)
    f.seek(_music(f, begins))
    music = f.read(TAIL)
    at = music.find(b"\xff")
    while at >= 0:
        if _flac_frame(music[at : at + 24]):
            return _samples(music[at : at + 24], size, 1 << 40)
        at = music.find(b"\xff", at + 1)
    return None


def _block(f: BinaryIO, begins: int) -> int:
    """How many samples each frame but the last holds, by the first: what the file says of its
    smallest and largest isn't always so. 0 where no first frame is found."""
    f.seek(_music(f, begins))
    music = f.read(TAIL)
    at = music.find(b"\xff")
    while at >= 0:
        head = music[at : at + 24]
        if _flac_frame(head) and (found := _samples(head, 1, 0)) is not None:
            return found[1]
        at = music.find(b"\xff", at + 1)
    return 0


def _table() -> tuple[int, ...]:
    out = []
    for n in range(256):
        crc = n << 8
        for _ in range(8):
            crc = (crc << 1 ^ 0x8005 if crc & 0x8000 else crc << 1) & 0xFFFF
        out.append(crc)
    return tuple(out)


_CRC16 = _table()


def _crc16(data: bytes) -> int:
    """FLAC's checksum of a frame, which is 0 over a whole one."""
    crc = 0
    for byte in data:
        crc = (crc << 8 & 0xFF00) ^ _CRC16[crc >> 8 ^ byte]
    return crc


def _samples(head: bytes, block: int, total: int) -> tuple[int, int] | None:
    """Where a FLAC frame's sound begins, and how much it holds, in samples. block: how much
    each frame holds, for one that gives its number, not its place."""
    first = head[4]
    more = 0 if first < 0x80 else next((n for n in range(1, 7) if not first & (0x80 >> (n + 1))), 0)
    number = first if first < 0x80 else first & (0x3F >> more)
    for byte in head[5 : 5 + more]:
        number = number << 6 | byte & 0x3F
    code, at = head[2] >> 4, 5 + more
    if code == 1:
        size = 192
    elif 2 <= code <= 5:
        size = 576 << (code - 2)
    elif code == 6:
        size = head[at] + 1
    elif code == 7:
        size = int.from_bytes(head[at : at + 2], "big") + 1
    else:
        size = 256 << (code - 8)
    if head[1] & 1:
        return number, size
    # Encoders before 2007 gave the place without saying so: the number of a frame it can't be.
    return (number if number * block > total else number * block), size


def _mp3_begins(f: BinaryIO, size: int) -> int | None:
    """Where an MP3's first frame is, after its ID3 tag."""
    f.seek(0)
    head = f.read(10)
    tag = 0
    if head[:3] == b"ID3" and len(head) == 10 and all(b < 128 for b in head[6:]):
        tag = 10 + ((head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9])
    return _first_frame(f, tag, size, CHUNK) if tag < size else None


@dataclass(frozen=True)
class _Said:
    """What an MP3's first frame says of the rest: its frames, its bytes, and where in it each
    hundredth of its time is."""

    frames: int
    size: int
    places: bytes


def _said_of_itself(f: BinaryIO, start: int) -> _Said | None:
    f.seek(start)
    head = f.read(200)
    one = head[1] >> 3 & 3 == 3 if len(head) > 1 else False
    alone = head[3] >> 6 == 3 if len(head) > 3 else False
    at = 4 + ((17 if alone else 32) if one else (9 if alone else 17))
    if head[at : at + 4] in (b"Xing", b"Info"):
        flags, at = int.from_bytes(head[at + 4 : at + 8], "big"), at + 8
        frames = length = 0
        if flags & 1:
            frames, at = int.from_bytes(head[at : at + 4], "big"), at + 4
        if flags & 2:
            length, at = int.from_bytes(head[at : at + 4], "big"), at + 4
        return _Said(frames, length, head[at : at + 100] if flags & 4 else b"")
    if head[36:40] == b"VBRI":
        return _Said(int.from_bytes(head[50:54], "big"), int.from_bytes(head[46:50], "big"), b"")
    return None


def _time_at(share: float, places: bytes) -> float:
    """What share of an MP3's time is in this share of its bytes."""
    if len(places) < 100 or share >= 1:
        return min(1.0, share)
    wanted = share * 256
    after = next((i for i, place in enumerate(places) if place > wanted), 100)
    if not after:
        return 0.0
    low = places[after - 1]
    high = places[after] if after < 100 else 256
    return (after - 1 + (wanted - low) / max(1, high - low)) / 100


def _mp3_end(f: BinaryIO, size: int) -> End | None:
    start = _mp3_begins(f, size)
    if start is None:
        return None
    end = _tags_at_the_end(f, size)
    whole = _zeros_from(f, start, end)
    said = _said_of_itself(f, start)
    if whole == end and (said is None or not said.size or end - start >= said.size):
        return None  # nothing gives reason to doubt it
    # Fewer bytes than it says, or zeros at its end: what is there is counted. Programs count
    # tags as music, leave the count of a file they split, and fill files up with zeros.
    f.seek(start)
    data = f.read(end - start)
    frames, at = _counted(data)
    # As long as it says, and zeros at its end: they are where the rest of it was to be.
    filled = whole < end and said is not None and 0 < end - start <= said.size
    if not filled and not _broken_off(data, at):
        return None
    if said is not None and said.frames:
        # The first frame holds the count, and isn't in it.
        return End(share=min(1.0, (frames - 1) / said.frames), zeros=whole < end)
    if said is not None and said.size:
        return End(share=_time_at(min(1.0, at / said.size), said.places), zeros=whole < end)
    return End(share=at / len(data), zeros=True)


def _counted(data: bytes) -> tuple[int, int]:
    """How many frames an MP3 has, and where the last one that is there ends."""
    pos = frames = at = 0
    while pos + 4 <= len(data):
        found = _frame(data[pos : pos + 4])
        if found is None:
            on = _frame_after(data, pos + 1, len(data))
            if on is None:
                break
            pos = on
            continue
        if pos + found[0] > len(data):
            break
        pos += found[0]
        frames, at = frames + 1, pos
    # One that goes over into zeros isn't there: they took the place of the rest of it. One that
    # was filled up with zeros is, and so are those before it.
    music = len(data.rstrip(b"\0"))
    if music < at:
        last = _last_before(data, at)
        if music < at - PADDING and data[last - PADDING : last].strip(b"\0"):
            return frames - 1, last
    return frames, at


# Zeros enough at a frame's end to say that it was filled up with them.
PADDING = 16


def _last_before(data: bytes, end: int) -> int:
    """Where the frame begins that ends here."""
    pos = data.rfind(b"\xff", max(0, end - 4096), end)
    while pos >= 0:
        found = _frame(data[pos : pos + 4])
        if found is not None and pos + found[0] == end:
            return pos
        pos = data.rfind(b"\xff", max(0, end - 4096), pos)
    return end


def _broken_off(data: bytes, at: int) -> bool:
    """Whether an MP3 stops within a frame, after the last that is there: a copy that broke off
    does. One that ends with a frame, or goes on with something else, is as it was made."""
    rest = data[at : at + 4]
    return bool(rest) and (_frame(rest) is not None or (len(rest) < 4 and rest[0] == 0xFF))


def _boxes(f: BinaryIO, size: int) -> End | None:
    """An MP4's parts, one after another, each saying its length."""
    pos = 0
    while pos + 8 <= size:
        f.seek(pos)
        head = f.read(16)
        length, name, first = int.from_bytes(head[:4], "big"), head[4:8], 8
        if length == 1:
            length, first = int.from_bytes(head[8:16], "big"), 16
        elif length == 0:
            length = size - pos
        if length < first:
            return None
        end = min(size, pos + length)
        if name == b"mdat" and (pos + length > size or end == size):
            whole = _zeros_from(f, pos + first, end)
            return End(share=(whole - pos) / length, zeros=whole < end)
        pos += length
    return None


def _chunk_end(f: BinaryIO, size: int, name: bytes, order: str) -> End | None:
    """A WAV's or AIFF's sound, which says its length; where it was written as it came in, it
    doesn't."""
    pos = 12
    while pos + 8 <= size:
        f.seek(pos)
        head = f.read(8)
        length = int.from_bytes(head[4:8], "little" if order == "<" else "big")
        if head[:4] == name:
            if not length or length >= 0x7FFFF000:  # what programs write that can't know it
                return None
            return End(share=min(1.0, (size - pos - 8) / length))
        pos += 8 + length + (length & 1)
    return None


def _dsf_end(f: BinaryIO, size: int) -> End | None:
    f.seek(0)
    head = f.read(92)
    if head[:4] != b"DSD " or head[80:84] != b"data":
        return None
    length = int.from_bytes(head[84:92], "little")
    return End(share=min(1.0, (size - 80) / length)) if length > 12 else None


_ASF_DATA = bytes.fromhex("3626b2758e66cf11a6d900aa0062ce6c")


def _asf_end(f: BinaryIO, size: int) -> End | None:
    f.seek(16)
    begins = int.from_bytes(f.read(8), "little")
    f.seek(begins)
    head = f.read(24)
    length = int.from_bytes(head[16:24], "little")
    if head[:16] != _ASF_DATA or length <= 50:
        return None
    end = min(size, begins + length)
    whole = _zeros_from(f, begins + 50, end)
    return End(share=(whole - begins) / length, zeros=whole < end)


def _wavpack_end(f: BinaryIO, size: int) -> End | None:
    f.seek(0)
    first = f.read(32)
    if first[:4] != b"wvpk":
        return None
    total = int.from_bytes(first[12:16], "little") | first[11] << 32
    if total & 0xFFFFFFFF == 0xFFFFFFFF or not total:
        return None
    end = _tags_at_the_end(f, size)
    whole = _zeros_from(f, 32, end)
    at = max(0, whole - 8 * TAIL)
    f.seek(at)
    tail = f.read(whole - at)
    pos = len(tail)
    while (pos := tail.rfind(b"wvpk", 0, pos)) >= 0:
        head = tail[pos : pos + 32]
        if len(head) < 32:
            continue
        length = int.from_bytes(head[4:8], "little") + 8
        index = int.from_bytes(head[16:20], "little") | head[10] << 32
        samples = int.from_bytes(head[20:24], "little")
        if not samples:
            continue  # what follows the music: its checksum, or what the WAV held after it
        there = index + samples
        if there <= total and at + pos + length <= whole:
            return End(share=there / total, zeros=whole < end)
    return End(share=whole / max(1, end), zeros=whole < end)


def _ape_end(f: BinaryIO, size: int) -> End | None:
    f.seek(0)
    head = f.read(52)
    if head[:4] != b"MAC " or int.from_bytes(head[4:6], "little") < 3980:
        return None
    before = sum(int.from_bytes(head[n : n + 4], "little") for n in (8, 12, 16, 20))
    length = int.from_bytes(head[24:28], "little") | int.from_bytes(head[28:32], "little") << 32
    if not length:
        return None
    end = min(size, before + length)
    whole = _zeros_from(f, before, end)
    return End(share=(whole - before) / length, zeros=whole < end)


def _ogg_end(f: BinaryIO, size: int) -> End | None:
    """An Ogg file doesn't say how long it is: only its last page says that it is the last."""
    whole = _zeros_from(f, 0, size)
    at = max(0, whole - TAIL)
    f.seek(at)
    tail = f.read(whole - at)
    pos = tail.rfind(b"OggS")
    if whole < size:
        return End(share=whole / size, zeros=True)
    if pos < 0 or len(tail) < pos + 27:
        return None
    lacing = tail[pos + 27 : pos + 27 + tail[pos + 26]]
    cut = pos + 27 + tail[pos + 26] + sum(lacing) > len(tail)
    return End() if cut and not tail[pos + 5] & 4 else None


def zeros_at_the_end(path: Path) -> int:
    """How many zeros a file of a sort that isn't known ends in."""
    with path.open("rb") as f:
        size = f.seek(0, 2)
        return 0 if _silent(f) else size - _zeros_from(f, 0, size)


def _silent(f: BinaryIO) -> bool:
    """Whether zeros are silence in it: a WAV too long for its own kind, as RF64 is."""
    f.seek(0)
    return f.read(4) in (b"RF64", b"BW64", b"RIFF", b"FORM", b"DSD ")


def end_of(path: Path, sort: bytes) -> End | None:
    """How far a file's music goes, where it doesn't go as far as the file says; None where
    it does, or the file doesn't say."""
    with path.open("rb") as f:
        size = f.seek(0, 2)
        match sort:
            case b"flac":
                return _flac_end(f, size)
            case b"mp3":
                return _mp3_end(f, size)
            case b"mp4":
                return _boxes(f, size)
            case b"wav":
                return _chunk_end(f, size, b"data", "<")
            case b"aiff":
                return _chunk_end(f, size, b"SSND", ">")
            case b"ogg":
                return _ogg_end(f, size)
            case b"asf":
                return _asf_end(f, size)
            case b"wavpack":
                return _wavpack_end(f, size)
            case b"ape":
                return _ape_end(f, size)
            case b"dsf":
                return _dsf_end(f, size)
    return None


def sort_of(path: Path) -> bytes:
    """What sort of file it is, by how it begins."""
    with path.open("rb") as f:
        head = f.read(16)
        if head[:3] == b"ID3" and len(head) >= 10:
            f.seek(10 + ((head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9]))
            if f.read(4) == b"fLaC":
                return b"flac"
            return b"mp3"
    if head[4:8] == b"ftyp":
        return b"mp4"
    if head[:4] == b"FORM" and head[8:11] == b"AIF":
        return b"aiff"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return b"wav"
    known = {
        b"fLaC": b"flac",
        b"OggS": b"ogg",
        b"wvpk": b"wavpack",
        b"MAC ": b"ape",
        b"DSD ": b"dsf",
        b"\x30\x26\xb2\x75": b"asf",
    }
    if (found := known.get(head[:4])) is not None:
        return found
    return b"mp3" if _frame(head) is not None else b""


# What a file that plays though it is damaged is told by: the health report's and Identify's lists
# of those, by how likely it is heard (grade, hear.py).
SMALL = {"plays": True, "small": True}


def _early(end: End | None, length: float) -> dict[str, Any] | None:
    """What an end that comes too soon is told as."""
    if end is None:
        return None
    if end.share is None:
        why = f"Stops early, after {clock(length)}: the rest of it is missing."
        return {"kind": "short", "why": why, "have": round(length), "grade": PROBABLY} | SMALL
    missing = (1 - end.share) * length
    if end.seconds is not None:
        missing = max(0.0, length - end.seconds)
    if missing < (SILENCE if end.zeros and end.seconds is None else MISSING):
        return None
    if length < 1 or round(length - missing) == round(length):
        return None
    little = missing < MUCH and missing < SHARE * length
    grade = (HARDLY if missing < SOME else PROBABLY) if little else CLEARLY
    why = "Stops a little early: " if little else "Stops early: "
    if end.zeros:
        why += f"the last {clock(missing)} are zeros."
    else:
        why += f"{clock(length - missing)} of {clock(length)} are there."
    of = {"of": round(length), "have": round(length - missing)}
    return {"kind": "short", "why": why, **of, "grade": grade} | SMALL


# Decoding ------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Heard:
    """What the decoder made of a file: whether it opened, and whether something in it couldn't
    be decoded."""

    opened: bool = True
    fault: bool = False


def _fpcalc(paths: Sequence[Path], seconds: int, wait: float) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(  # noqa: S603
        ["fpcalc", "-length", str(seconds), *map(str, paths)],  # noqa: S607
        capture_output=True,
        timeout=wait,
        check=False,
    )


def _decoded(path: Path, seconds: int, wait: float) -> _Heard | None:
    """One file decoded, whole for no seconds; None where that couldn't be found out."""
    try:
        return _said_by(_fpcalc([path], seconds, wait))
    except OSError, subprocess.SubprocessError:
        return None


# What fpcalc says of a file FFmpeg finds no music in. Whatever else it stops at, such as what it
# couldn't make of the sound for a fingerprint, or being stopped itself, says nothing of the file.
_NO_MUSIC = (
    "Could not open the input file",
    "not find stream information",
    "Could not find any audio stream",
    "Could not open the codec",
    "Not enough audio data",
)


def _said_by(done: subprocess.CompletedProcess[bytes]) -> _Heard:
    """What fpcalc said of the last file it came to. An "Input/output error" is no word of the
    disk's: FFmpeg gives it for a WavPack file that breaks off."""
    said = done.stderr.decode(errors="replace")
    if done.returncode == 0:
        return _Heard()
    if "rror decoding" in said or "rror reading" in said:
        return _Heard(fault=True)
    return _Heard(opened=not any(words in said for words in _NO_MUSIC))


NOT_OPENED = {
    "kind": "open",
    "why": "Can’t be opened: players make no music of it.",
    "grade": SILENT,
}


def begin(paths: Mapping[Path, Mended | None]) -> dict[Path, dict[str, Any] | None]:
    """The first seconds of a folder's files decoded, many in one go: a program started for each
    takes longer than what it does. What is wrong with each; nothing for one with a beginning
    that is damaged, whose music was followed frame by frame to open it (mend.py)."""
    out: dict[Path, dict[str, Any] | None] = dict.fromkeys(paths)
    left = [p for p, mended in paths.items() if mended is None]
    while left:
        try:
            done = _fpcalc(left, FIRST, 20 + 5 * len(left))
        except OSError:
            break  # without fpcalc nothing is known, and nothing is said
        except subprocess.TimeoutExpired:
            for path in left:
                out[path] = _at_first(path, _decoded(path, FIRST, 25))
            break
        if done.returncode == 0:
            break
        # It stops at the first it can't make a fingerprint of, or after one with a fault.
        at = done.stdout.count(b"FINGERPRINT=") - (done.returncode == 3)
        at = min(max(at, 0), len(left) - 1)
        out[left[at]] = _at_first(left[at], _said_by(done))
        left = left[at + 1 :]
    return out


def _at_first(path: Path, heard: _Heard | None) -> dict[str, Any] | None:
    if heard is None or (heard.opened and not heard.fault):
        return None
    try:
        _read(path, 8 * CHUNK)
        # Heard with others in one go, or while much else went on: once more, alone, and whole.
        came = hear(path, patience(path))
        sort = sort_of(path)
        if came is not None:
            came = _with_what_was_skipped(came, path, sort)
    except OSError:
        return None  # the disk's fault, which may pass
    if came is None:
        return None if heard.opened else dict(NOT_OPENED)
    return _damage(came, sort)


def ends(path: Path, length: float) -> dict[str, Any] | None:
    """What is wrong with where a file ends."""
    # A header that says what can't be: the file's end isn't told, and it is read as it is.
    with contextlib.suppress(OSError, struct.error, IndexError, ValueError, ArithmeticError):
        return _early(end_of(path, sort_of(path)), length)
    return None


def _same(path: Path, wait: float) -> bool | None:
    """Whether a FLAC file's music has the checksum it was made with, by FLAC's own program, which
    passes over what it can't decode, as players do; None where it has none, or the program isn't
    there or didn't end."""
    try:
        done = subprocess.run(  # noqa: S603
            ["flac", "--test", "--silent", "--decode-through-errors", str(path)],  # noqa: S607
            capture_output=True,
            timeout=wait,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    if b"MD5 signature mismatch" in done.stderr:
        return False
    if done.returncode or b"cannot check MD5" in done.stderr:
        return None
    return True


def _music(f: BinaryIO, begins: int) -> int:
    """Where the blocks a FLAC file begins with end, by their own lengths."""
    pos, last = begins + 4, False
    while not last:
        f.seek(pos)
        head = f.read(4)
        if len(head) < 4:
            break
        last, pos = bool(head[0] & 0x80), pos + 4 + int.from_bytes(head[1:4], "big")
    return pos


# What a tag begins with that is left where two files were made one.
_LEFT = (b"ID3", b"TAG", b"APETAGEX")


def _frames(data: bytes, start: int, end: int) -> tuple[float, list[tuple[float, float]], float]:
    """An MP3's frames from the first to the last: how long they play, where they break off
    and for how long, and how much at the end is no music, in seconds."""
    pos, played = start, 0.0
    breaks: list[tuple[float, float]] = []
    mean = lasts = 0.0
    seen = 0
    while pos + 4 <= end:
        found = _frame(data[pos : pos + 4])
        if found is not None:
            length, (version, layer, rate) = found
            lasts = (1152 if version == 3 or layer == 2 else 576) / _RATES[version][rate]
            played, seen, pos = played + lasts, seen + 1, pos + length
            mean += (length - mean) / seen
            continue
        on = _frame_after(data, pos + 1, end)
        lost = ((end if on is None else on) - pos) / mean * lasts if mean else 0.0
        if on is None:
            return played, breaks, lost
        if not data.startswith(_LEFT, pos) and lost > lasts:
            breaks.append((played, lost))
        played, pos = played + lost, on
    return played, breaks, 0.0


def _frame_after(data: bytes, pos: int, end: int) -> int | None:
    """Where the next three frames in a row begin."""
    while (pos := data.find(b"\xff", pos, end)) >= 0:
        here, shared = pos, None
        for n in range(3):
            found = _frame(data[here : here + 4]) if here + 4 <= end else None
            if found is None or shared not in (None, found[1]):
                break
            here, shared = here + found[0], found[1]
            if n == 2 or here >= end:
                return pos
        pos += 1
    return None


def _with_what_was_skipped(came: Heard, path: Path, sort: bytes) -> Heard:
    """What the decoder passes over without a word: bytes in an MP3 that are no frame's, from
    which it goes on as if nothing had been there; and a FLAC file's beginning, where the first
    frame there is isn't the first by its number."""
    if not came.opened:
        return came
    if sort == b"mp3":
        data = path.read_bytes()
        with path.open("rb") as f:
            start, end = _mp3_begins(f, len(data)), _tags_at_the_end(f, len(data))
        breaks = _frames(data, start, end)[1] if start is not None else []
        if sum(lost for _at, lost in breaks) > came.lost:
            return came.but([Gap(at, lost, 0.0) for at, lost in breaks])
    if sort == b"flac" and came.end < came.length:
        with path.open("rb") as f:
            begins = playing_info(f)
            first = _first(f, begins)
            f.seek(begins + 18)
            rate = int.from_bytes(f.read(8), "big") >> 44
        # What stood there instead can have been taken for a frame.
        lead = came.gaps[0].took if came.gaps and not came.gaps[0].at else 0.0
        took = first[0] / rate if first is not None and rate else 0.0
        # No more than is missing: cut out of a longer file, it goes on with that one's numbers.
        if 0 < took <= came.length - came.end + lead + 0.1:
            later = [Gap(g.at + took - lead, g.took, g.loud) for g in came.gaps if g.at]
            return came.but([Gap(0.0, took, 0.0), *later], came.end + took - lead)
    return came


def _damage(came: Heard, sort: bytes) -> dict[str, Any] | None:
    """What a file's damage inside is told as, by what came of it as it was decoded whole."""
    if not came.opened:
        return dict(NOT_OPENED)
    if came.gaps and not came.more and came.gaps[-1].at >= came.length - MISSING > 0:
        came = came.but(came.gaps[:-1])  # in its last moment, which no one hears
    grade = came.grade()
    if not grade or (sort == b"mp3" and grade == HARDLY and came.lost < SKIPPED):
        return None
    places, first = came.places, came.gaps[0].at if came.gaps else 0.0
    if not places:
        why = "Loud noise in it, where it is damaged."
    elif places == 1:
        why = f"A dropout of {came.lost:.1f} s, {clock(first)} into it."
    else:
        why = (
            f"{places:,} dropouts, {came.lost:.1f} s lost in all, the longest {came.longest:.1f} s,"
            f" the first {clock(first)} into it."
        )
    return {
        "kind": "damaged",
        "why": why,
        "at": round(first),
        "grade": grade,
        "count": places,
        "lost": round(came.lost, 2),
        "longest": round(came.longest, 2),
        "places": came.line(),
    } | SMALL


ANOTHER = SMALL | {
    "kind": "checksum",
    "grade": HARDLY,
    "why": "Plays, but doesn’t hold what was recorded: its checksum is another.",
}


def whole(path: Path, length: float, mended: Mended | None = None) -> dict[str, Any] | None:
    """A file played from beginning to end, without a sound: what is wrong with it, or
    nothing. An error of the disk is raised, as it says nothing of the file."""
    with begins_well(path, mended) as playing:
        sort = sort_of(playing)
        wait = patience(playing)
        same = _same(playing, wait) if sort == b"flac" else None
        if same:
            return None  # all that was recorded, whatever the file says of its length
        early = _early(end_of(playing, sort), length)
        came = hear(playing, wait)
        if came is None:
            return early or (dict(ANOTHER) if same is False else None)
        came = _with_what_was_skipped(came, playing, sort)
        hurt = _damage(came, sort)
        if hurt is not None:
            _read(playing)  # the disk's own errors are raised
        if hurt is not None and hurt["kind"] == "open":
            return hurt
        if early is None and came.errors and sort != b"mp3" and 0 < came.end < came.length:
            # Nothing came after a while, though the file goes on. An MP3's own length is often
            # wrong, and its frames are counted.
            share = came.end / came.length
            early = _early(End(share=share, seconds=came.end), came.length)
        if early is not None and hurt is not None:
            told = f"{early['why']} And inside: {hurt['why'][0].lower()}{hurt['why'][1:]}"
            return {**hurt, **early, "why": told, "grade": max(early["grade"], hurt["grade"])}
        return early or hurt or (dict(ANOTHER) if same is False else None)


def carried(files: Sequence[Mapping[str, Any]], was: Sequence[Mapping[str, Any]]) -> list[Known]:
    """What is known of whether each of these files plays, from what was known of them before the
    curator wrote or renamed them, which changes nothing of their music: by the name, else by
    the sort of file and how long it is, where one file alone is so. was: the index's rows."""
    names = {w["name"]: w for w in was}
    same = [names.get(f["name"]) for f in files]
    stays = [w for f, w in zip(files, same, strict=True) if w is not None and _alike(f, w)]
    others = [w for w in was if not any(w is s for s in stays)]
    out = []
    for f, mine in zip(files, same, strict=True):
        if "played" in f:  # just played whole
            out.append(Known(_left_so(f["wrong"], mine), f["played"], True))
        elif "wrong" in f:  # just looked at: what playing it whole came to stays, unchanged
            kept = mine is not None and mine["played"] and _unchanged(f, mine)
            looked = Known(_left_so(f["wrong"], mine, f), None, True)
            # Looked at now, whatever was so before: else it would be at every check from now on.
            out.append(replace(_of(mine), looked=True) if kept and mine is not None else looked)
        elif mine is not None and _alike(f, mine):
            out.append(_of(mine))
        else:
            alike = [w for w in others if _alike(f, w)]
            # Several as long as one another tell nothing apart, unless the same is known of all.
            one = alike[0] if len(set(map(_told, alike))) == 1 else None
            out.append(_of(one) if one is not None else Known(None, None, False))
    return out


# What stands for a record of what is wrong with a file that can't be read: the file is told apart
# as one that isn't known to play, and the others are read as they are.
UNKNOWN = "What is known of this file can’t be read. Check the library again."


def wrong_of(text: str | None) -> dict[str, Any] | None:
    """What is wrong with a file, as the index kept it; None where nothing is, and a record of
    a file that can't be told about where what was kept can't be read."""
    if not text:
        return None
    try:
        found = json.loads(text)
    except ValueError:
        return {"kind": "file", "why": UNKNOWN}
    return found if isinstance(found, dict) else {"kind": "file", "why": UNKNOWN}


def _left_so(
    wrong: Mapping[str, Any] | None,
    was: Mapping[str, Any] | None,
    looked: Mapping[str, Any] | None = None,
) -> Mapping[str, Any] | None:
    """What is wrong with a file now, still left alone at the user's word while it is the same
    as before. looked: the file, of which only the beginning and the end were looked at; what
    only playing it whole tells, in music as long as before, is kept until it is played again
    (unheard)."""
    old = (wrong_of(was["wrong"]) if was is not None else None) or {}
    if was is None or not old.get("left"):
        return wrong
    if wrong:
        return {**wrong, "left": True} if old.get("why") == wrong["why"] else wrong
    heard = old.get("kind") in ("damaged", "checksum") and (was["played"] or old.get("unheard"))
    if looked is None or "error" in looked or not heard or not _alike(looked, was):
        return wrong
    return {**old, "unheard": True}


@dataclass(frozen=True)
class Known:
    """What is wrong with a file, when it was last played from beginning to end, and whether it
    was looked at at all: if not, the library's next check does."""

    wrong: Mapping[str, Any] | None
    played: str | None
    looked: bool


def _of(row: Mapping[str, Any]) -> Known:
    wrong = wrong_of(row["wrong"])
    return Known(wrong, row["played"], bool(row["looked"]))


def _told(row: Mapping[str, Any]) -> tuple[Any, bool, bool]:
    """What is known of a file, but for when it was played."""
    return row["wrong"], bool(row["played"]), bool(row["looked"])


def _unchanged(f: Mapping[str, Any], w: Mapping[str, Any]) -> bool:
    return bool(f["size"] == w["size"] and f["mtime_ns"] == w["mtime_ns"])


def _alike(f: Mapping[str, Any], w: Mapping[str, Any]) -> bool:
    """Whether two rows can be of the same music; a tag at an MP3's end may add to its length."""
    if f.get("format") != w["format"]:
        return False
    return abs(float(f.get("length") or 0) - float(w["length"] or 0)) < 0.05


def playing_info(f: BinaryIO) -> int:
    """Where a FLAC file's own beginning is: after an ID3 tag, in some."""
    f.seek(0)
    return max(0, f.read(1 << 16).find(b"fLaC"))


def today() -> str:
    """When a file is played whole, as the index keeps it."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def wrong_with(path: Path) -> dict[str, Any] | None:
    """What is wrong with a file by what it says of itself, played from beginning to end, or
    nothing. An error of the disk is raised."""
    try:
        opened = mutagen.File(str(path))
        length = float(getattr(getattr(opened, "info", None), "length", None) or 0)
        how = mended(opened)
    except OSError:
        raise
    except Exception:  # a header that can't be read: it may play all the same
        length, how = 0.0, None
    return whole(path, length, how)


def play_album(_subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """A unit of the health check: an album's files played from beginning to end. What is wrong
    with each; those gone or renamed since are left out, and are played another time."""
    root, out, began, size = Path(params["root"]), [], time.monotonic(), 0
    for f in params["files"]:
        path = root / f["folder"] / f["name"]
        try:
            opened = mutagen.File(str(path))
            wrong = whole(path, float(f["length"] or 0), mended(opened))
            size += path.stat().st_size
        except FileNotFoundError:
            continue
        except (OSError, mutagen.MutagenError) as error:
            if not path.exists():
                continue
            said = error.strerror if isinstance(error, OSError) else str(error)
            why = f"The disk gave an error while it was played ({said})."
            wrong = {"kind": "disk", "why": why}
        except Exception:  # a header that has gone bad since it was read
            wrong = {"kind": "file", "why": "Its header can’t be read."}
        out.append({"folder": f["folder"], "name": f["name"], "wrong": wrong})
    took = round(time.monotonic() - began, 2)
    # Which piece of the album this was (playing.py): the service's to know.
    of = {k: params.get(k) for k in ("more", "before")}
    return {"files": out, "bytes": size, "time": took, **of}


def _read(path: Path, most: int | None = None) -> None:
    """The file read to its end, or so far: an error of the disk is raised, so that it isn't
    taken for one of the file."""
    with path.open("rb") as f:
        while f.read(CHUNK) and (most is None or f.tell() < most):
            pass
