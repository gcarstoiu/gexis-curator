# SPDX-License-Identifier: GPL-3.0-or-later
"""Music files of any length, made of silence, in the sorts the curator reads: each as its
format says one is, so that what is missing or damaged can be made missing or damaged."""

import hashlib
import struct
import zlib
from pathlib import Path

from gexis_curator.mend import _crc8, _frame

# Each byte with its bits in the other order: Ogg's checksum is zlib's the other way round.
_TURNED = bytes(int(f"{n:08b}"[::-1], 2) for n in range(256))


def _ogg_sum(page: bytes) -> int:
    turned = (page[:22] + b"\0\0\0\0" + page[26:]).translate(_TURNED)
    found = zlib.crc32(turned, 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int(f"{found:032b}"[::-1], 2)


SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


def _crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1 ^ 0x8005 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def _number(n: int) -> bytes:
    """As UTF-8 writes one."""
    return chr(n).encode()


def flac(seconds: int, rate: int = 8000, block: int = 4000, channels: int = 1) -> bytes:
    """16 bits, each frame saying it is silent."""
    total = seconds * rate
    info = struct.pack(">HH", block, block) + bytes(6)
    info += ((rate << 44) | (channels - 1 << 41) | (15 << 36) | total).to_bytes(8, "big")
    info += hashlib.md5(bytes(2 * total * channels), usedforsecurity=False).digest()
    out = [b"fLaC", bytes([0x80, 0, 0, 34]), info]
    for n in range(total // block):
        said = bytes([0x70 | {8000: 4, 44100: 9}[rate], channels - 1 << 4 | 8])
        head = b"\xff\xf8" + said + _number(n) + struct.pack(">H", block - 1)
        frame = head + bytes([_crc8(head)]) + bytes(3 * channels)
        out.append(frame + struct.pack(">H", _crc16(frame)))
    return b"".join(out)


def _mp3_frame() -> bytes:
    """One of the silent file's own, after the one that says what it holds."""
    data = (SILENCE / "silence.mp3").read_bytes()
    at = 10 + ((data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9])
    for _ in range(3):
        found = _frame(data[at : at + 4])
        assert found is not None
        one, at = data[at : at + found[0]], at + found[0]
    return one


MP3_FRAME = _mp3_frame()
MP3_SECONDS = 1152 / 44100


def mp3(seconds: int, says: bool = True) -> bytes:
    """says: its first frame says how many follow, and how long they are."""
    frames = round(seconds / MP3_SECONDS)
    first = b""
    if says:
        size = (frames + 1) * len(MP3_FRAME)
        first = MP3_FRAME[:4] + bytes(32 if MP3_FRAME[3] >> 6 != 3 else 17)
        first += b"Info" + struct.pack(">III", 3, frames, size)
        first = first.ljust(len(MP3_FRAME), b"\0")
    return first + MP3_FRAME * frames


def wav(seconds: int, says: bool = True) -> bytes:
    data = bytes(16000 * seconds)
    size = len(data) if says else 0xFFFFFFFF
    head = b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000, 2, 16)
    return b"RIFF" + struct.pack("<I", size) + head + b"data" + struct.pack("<I", size) + data


def aiff(seconds: int) -> bytes:
    data = bytes(16000 * seconds)
    rate = struct.pack(">HQ", 0x400B, 8000 << 51)
    comm = b"COMM" + struct.pack(">IhIh", 18, 1, 8000 * seconds, 16) + rate
    body = b"AIFF" + comm + b"SSND" + struct.pack(">III", len(data) + 8, 0, 0) + data
    return b"FORM" + struct.pack(">I", len(body)) + body


def ogg(pages: int) -> bytes:
    """Pages of a second each, with nothing any decoder knows in them."""
    out = []
    for n in range(pages):
        kind = (2 if n == 0 else 0) | (4 if n == pages - 1 else 0)
        head = b"OggS\0" + bytes([kind]) + struct.pack("<qIII", n * 48000, 7, n, 0) + bytes([4])
        page = head + bytes([200] * 4) + bytes([n % 256]) * 800
        out.append(page[:22] + _ogg_sum(page).to_bytes(4, "little") + page[26:])
    return b"".join(out)


def mp4(size: int) -> bytes:
    """What it holds first, then its sound, as one meant for the web."""
    top = struct.pack(">I", 24) + b"ftypM4A " + bytes(12)
    return top + struct.pack(">I", 108) + b"moov" + bytes(100) + _box(b"mdat", b"\x21" * size)


def _box(name: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data) + 8) + name + data


def wavpack(seconds: int, rate: int = 8000) -> bytes:
    """A block for each second."""
    out = []
    for n in range(seconds):
        head = struct.pack("<HBBIIIII", 0x410, 0, 0, seconds * rate, n * rate, rate, 0, 0)
        out.append(b"wvpk" + struct.pack("<I", 24 + 500) + head + b"\x11" * 500)
    return b"".join(out)


def closed(wavpack: bytes) -> bytes:
    """With a last block that has no sound, as holds its checksum, or what the WAV it was made
    from had after its music."""
    end = wavpack.find(b"APETAGEX") % (len(wavpack) + 1)
    block = (
        b"wvpk" + struct.pack("<I", 24 + 18) + wavpack[8:16] + bytes(16) + b"\x26\x08" + bytes(16)
    )
    return wavpack[:end] + block + wavpack[end:]


def wma(size: int) -> bytes:
    head = bytes.fromhex("3026b2758e66cf11a6d900aa0062ce6c") + struct.pack("<Q", 130) + bytes(106)
    data = bytes.fromhex("3626b2758e66cf11a6d900aa0062ce6c") + struct.pack("<Q", 50 + size)
    return head + data + bytes(26) + b"\x82" * size


def ape(size: int) -> bytes:
    head = b"MAC " + struct.pack("<HHIIIIII", 3990, 0, 52, 24, 40, 0, size, 0)
    return head.ljust(52, b"\0") + bytes(64) + b"\x33" * size


def dsf(size: int) -> bytes:
    head = b"DSD " + struct.pack("<QQQ", 28, 92 + size, 0) + b"fmt " + struct.pack("<Q", 52)
    return head.ljust(80, b"\0") + b"data" + struct.pack("<Q", 12 + size) + b"\x69" * size
