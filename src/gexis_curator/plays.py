# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether a music file plays (decision 0113), by the decoders players use: what mutagen reads
of a file is its beginning, and one that stops half way, or is damaged inside, reads as well as
any other.

As a file is loaded, its first seconds are decoded and its end is looked for: where the music
is to end by what the file says of itself, and what is there. The health check decodes it from
beginning to end; a FLAC file's checksum then says whether it is still what was recorded.

fpcalc decodes with FFmpeg's decoders. It says nothing of an MP3 or Ogg file that stops early
or skips (checked with version 1.5.1 on 26 December 2026), so those files' own parts, their
frames and pages, are followed here."""

from __future__ import annotations

import contextlib
import json
import re
import struct
import subprocess
import time
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

import mutagen

from .mend import _RATES, Mended, _first_frame, _flac_frame, _frame, begins_well
from .mend import of as mended
from .slots import SlotClient

# How many seconds of each file are decoded as it is loaded.
FIRST = 5
# Music missing for less than this isn't told: a frame or two at the end, which no one hears.
MISSING = 0.5
# Nor zeros at the end, in a file that doesn't say how long it is, for less than this.
SILENCE = 2.0
# Nor an MP3's or Ogg file's damaged spots that take less than this in all.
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
    info = head[begins + 8 : begins + 42]
    block = int.from_bytes(info[:2], "big")
    packed = int.from_bytes(info[10:18], "big")
    rate, total = packed >> 44, packed & ((1 << 36) - 1)
    if not rate or not total:
        return None
    end = _tags_at_the_end(f, size)
    whole = _zeros_from(f, begins + 42, end)
    for back in (TAIL, 8 * TAIL):
        at = max(begins + 42, whole - back)
        f.seek(at)
        tail = f.read(whole - at)
        last: tuple[int, int] | None = None
        pos = len(tail)
        while (pos := tail.rfind(b"\xff", 0, pos)) >= 0:
            if not _flac_frame(tail[pos : pos + 24]):
                continue
            found = _samples(tail[pos : pos + 24], block)
            if found is None or found[0] > total:
                continue
            if last is not None and found[0] + found[1] == last[0]:
                break  # two frames in a row: both are what they look like
            if last is None or found[0] + found[1] > last[0]:
                last = found
        if last is not None:
            there = min(total, last[0] + last[1])
            return End(seconds=there / rate, share=there / total, zeros=whole < end)
    return End(share=(whole - begins) / max(1, end - begins), zeros=True) if whole < end else None


def _samples(head: bytes, block: int) -> tuple[int, int] | None:
    """Where a FLAC frame's sound begins, and how much it holds, in samples."""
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
    return (number if head[1] & 1 else number * block), size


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
    if said is not None and said.size:
        share = (whole - start) / said.size
        if share < 1 and whole == end and _ends_whole(f, start, end):
            # Nothing of it is cut: a program that split it left the old count standing.
            return None
        return End(share=_time_at(share, said.places), zeros=whole < end)
    if whole < end:
        return End(share=(whole - start) / (end - start), zeros=True)
    return None


def _ends_whole(f: BinaryIO, start: int, end: int) -> bool:
    """Whether an MP3's last frame ends where the file does: a copy that broke off ends
    anywhere in one."""
    at = max(start, end - 8192)
    f.seek(at)
    tail = f.read(end - at)
    pos = tail.find(b"\xff")
    while 0 <= pos < len(tail) - 4:
        here, frames = pos, 0
        while (found := _frame(tail[here : here + 4])) is not None:
            here, frames = here + found[0], frames + 1
        if frames > 1 and here == len(tail):
            return True
        pos = tail.find(b"\xff", pos + 1)
    return False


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


def _early(end: End | None, length: float) -> dict[str, Any] | None:
    """What an end that comes too soon is told as."""
    if end is None:
        return None
    if end.share is None:
        why = f"Stops early, after {clock(length)}: the rest of it is missing."
        return {"kind": "short", "why": why, "have": round(length)}
    missing = (1 - end.share) * length
    if end.seconds is not None:
        missing = max(0.0, length - end.seconds)
    if missing < (SILENCE if end.zeros and end.seconds is None else MISSING):
        return None
    if length < 1 or round(length - missing) == round(length):
        return None
    if end.zeros:
        why = f"Stops early: the last {clock(missing)} are zeros."
    else:
        why = f"Stops early: {clock(length - missing)} of {clock(length)} are there."
    return {"kind": "short", "why": why, "of": round(length), "have": round(length - missing)}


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


def _said_by(done: subprocess.CompletedProcess[bytes]) -> _Heard:
    """What fpcalc said of the last file it came to. An "Input/output error" is no word of the
    disk's: FFmpeg gives it for a WavPack file that breaks off."""
    said = done.stderr.decode(errors="replace")
    if done.returncode == 0:
        return _Heard()
    if "rror decoding" in said or "rror reading" in said:
        return _Heard(fault=True)
    # Shorter than what a fingerprint is made of, about three seconds, it plays all the same.
    return _Heard(opened="Empty fingerprint" in said)


NOT_OPENED = {"kind": "open", "why": "Can’t be opened: players make no music of it."}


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
    except OSError:
        return None  # the disk's fault, which may pass
    if not heard.opened:
        return dict(NOT_OPENED)
    if heard.fault and sort_of(path) != b"mp3":
        why = "Damaged in its first seconds: players skip there, or don’t begin."
        return {"kind": "damaged", "why": why, "at": 0}
    return None


def ends(path: Path, length: float) -> dict[str, Any] | None:
    """What is wrong with where a file ends."""
    with contextlib.suppress(OSError, struct.error, IndexError):
        return _early(end_of(path, sort_of(path)), length)
    return None


_AFTER = re.compile(rb"after processing (\d+) samples")


def _by_flac(path: Path, total: int, wait: float) -> tuple[str, int]:
    """A FLAC file decoded by FLAC's own program, which compares it with its checksum: "well",
    "another" for another checksum, or "fault" and after how many samples; "" where the
    program isn't there, or didn't begin."""
    try:
        done = subprocess.run(  # noqa: S603
            ["flac", "--test", "--silent", str(path)],  # noqa: S607
            capture_output=True,
            timeout=wait,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return "", 0
    if done.returncode == 0:
        return "well", 0
    found = _AFTER.search(done.stderr)
    if found is not None:
        after = int(found.group(1))
        # What follows the last of the music, such as an old ID3 tag, is no fault of it.
        return ("well", 0) if total and after >= total else ("fault", after) if after else ("", 0)
    return ("another", 0) if b"MD5 signature mismatch" in done.stderr else ("", 0)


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
        if data[pos : pos + 3] != b"ID3" and lost > lasts:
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


# Each byte with its bits in the other order: Ogg's checksum is zlib's the other way round.
_TURNED = bytes(int(f"{n:08b}"[::-1], 2) for n in range(256))


def _ogg_sum(page: bytes) -> int:
    turned = (page[:22] + b"\0\0\0\0" + page[26:]).translate(_TURNED)
    found = zlib.crc32(turned, 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int(f"{found:032b}"[::-1], 2)


def _pages(data: bytes, length: float) -> tuple[float, bool, bool] | None:
    """An Ogg file's pages from the first to the last: where the first damaged one is, as a
    share of its time, whether any is, and whether the last is there. A recording of a station
    begins with the pages that say what it is, and goes on where the station was: the numbers
    leap there, and nothing is missing."""
    pos = last = top = 0
    first: int | None = None
    final, numbers = False, dict[bytes, int]()
    begun: set[bytes] = set()  # the streams whose music has begun
    while pos + 27 <= len(data):
        head = data[pos : pos + 27]
        end = pos + 27 + head[26] + sum(data[pos + 27 : pos + 27 + head[26]])
        stream, number = head[14:18], int.from_bytes(head[18:22], "little")
        good = (
            head[:4] == b"OggS"
            and end <= len(data)
            and _ogg_sum(data[pos:end]) == int.from_bytes(head[22:26], "little")
        )
        before = numbers.get(stream, number - 1)
        if good and (before == number - 1 or (before < number and stream not in begun)):
            granule = int.from_bytes(head[6:14], "little", signed=True)
            if granule > 0:
                begun.add(stream)
                last = granule
            top = max(top, last)
        elif first is None:
            first = last
        if good:
            numbers[stream], final, pos = number, bool(head[5] & 4), end
            continue
        final = False
        pos = data.find(b"OggS", pos + 1)
        if pos < 0:
            break
    if first is None:
        return None if final else (length, False, False)
    return (length * first / top if top else 0.0, True, final)


def _inside(path: Path, sort: bytes, length: float) -> dict[str, Any] | None:
    """What fpcalc doesn't tell: where an MP3's frames or an Ogg file's pages break off."""
    if sort == b"mp3":
        data = path.read_bytes()
        with path.open("rb") as f:
            start, end = _mp3_begins(f, len(data)), _tags_at_the_end(f, len(data))
        if start is None:
            return None
        _played, breaks, _rest = _frames(data, start, end)
        if sum(lost for _, lost in breaks) >= SKIPPED:
            return _damaged(breaks[0][0], len(breaks))
    if sort == b"ogg":
        found = _pages(path.read_bytes(), length)
        if found is not None and found[1]:
            return _damaged(found[0])
    return None


def _damaged(at: float | None, places: int = 1) -> dict[str, Any]:
    if at is None:
        return {"kind": "damaged", "why": "Damaged inside: players skip there, or stop."}
    if places > 1:
        why = f"Damaged at {places:,} places, the first {clock(at)} into it: players skip there."
    else:
        why = f"Damaged {clock(at)} into it: players skip there, or stop."
    return {"kind": "damaged", "why": why, "at": round(at)}


ANOTHER = {
    "kind": "checksum",
    "why": "Plays, but doesn’t hold what was recorded: its checksum is another.",
}


def whole(path: Path, length: float, mended: Mended | None = None) -> dict[str, Any] | None:
    """A file played from beginning to end, without a sound: what is wrong with it, or
    nothing. An error of the disk is raised, as it says nothing of the file."""
    with begins_well(path, mended) as playing:
        sort = sort_of(playing)
        wait = 120 + length  # far slower than it plays, something else is wrong
        early = _early(end_of(playing, sort), length)
        if sort == b"flac":
            with playing.open("rb") as f:
                f.seek(playing_info(f) + 18)
                total = int.from_bytes(f.read(8), "big") & ((1 << 36) - 1)
            came, after = _by_flac(playing, total, wait)
            if came == "well":
                return early
            if came == "another":
                return early or dict(ANOTHER)
            if came == "fault":
                _read(playing)
                return (
                    early
                    if early and not _before(after, total, early)
                    else _fault(after, total, length)
                )
        heard = _decoded(playing, 0, wait)
        if heard is not None and not heard.opened:
            _read(playing)
            return dict(NOT_OPENED)
        inside = _inside(playing, sort, length)
        if early is not None and (inside is None or inside["at"] >= early.get("have", 0) - 1):
            return early
        if inside is not None:
            return inside
        if heard is not None and heard.fault and sort not in (b"mp3", b"ogg"):
            _read(playing)
            return _damaged(None)
        return None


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


def _left_so(
    wrong: Mapping[str, Any] | None,
    was: Mapping[str, Any] | None,
    looked: Mapping[str, Any] | None = None,
) -> Mapping[str, Any] | None:
    """What is wrong with a file now, still left alone at the user's word while it is the same
    as before. looked: the file, of which only the beginning and the end were looked at; what
    only playing it whole tells, in music as long as before, is kept until it is played again
    (unheard)."""
    old = json.loads(was["wrong"]) if was is not None and was["wrong"] else {}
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
    wrong = json.loads(row["wrong"]) if row["wrong"] else None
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


def _before(after: int, total: int, early: Mapping[str, Any]) -> bool:
    """Whether a FLAC's fault is before where it ends too soon."""
    return bool(total and after / total * early.get("of", 0) < early.get("have", 0) - 1)


def _fault(after: int, total: int, length: float) -> dict[str, Any]:
    return _damaged(after / total * length if total else None)


def today() -> str:
    """When a file is played whole, as the index keeps it."""
    return datetime.now(UTC).isoformat(timespec="seconds")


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
