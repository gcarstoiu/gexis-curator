# SPDX-License-Identifier: GPL-3.0-or-later
"""Tiny audio files made on the spot, so no audio is committed: a few silent MPEG
frames for MP3, and a silent second for FLAC. Tags are written with mediafile."""

from pathlib import Path
from typing import Any

from mediafile import Image, ImageType, MediaFile
from sounds_for_tests import flac

# MPEG-1 Layer III, 128 kbit/s, 44.1 kHz: 417 bytes a frame.
_FRAME = bytes([0xFF, 0xFB, 0x90, 0x64]) + bytes(413)
_FLAC = flac(1, rate=44100, block=4410, channels=2)
# A 1x1 PNG.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000154a24f2e0000000049454e44ae426082"
)


def make(path: Path, cover: bool = False, **tags: Any) -> Path:
    """An MP3 or FLAC file, by the path's suffix, carrying these tags."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_FRAME * 40 if path.suffix == ".mp3" else _FLAC)
    if tags or cover:
        media = MediaFile(str(path))
        for key, value in tags.items():
            setattr(media, key, value)
        if cover:
            media.images = [Image(data=PNG, desc="", type=ImageType.front)]
        media.save()
    return path
