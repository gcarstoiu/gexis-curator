# SPDX-License-Identifier: GPL-3.0-or-later
"""Several values in the artist and album artist tags, which mediafile reads and writes
only one of: how each format stores several, and the tag family a player profile names."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mutagen
import mutagen.id3 as id3

FIELDS = ("artist", "albumartist")

# mutagen's type name (as writing.layout reads it) -> the family of tags it carries
FAMILY = {
    "MP3": "id3",
    "AIFF": "id3",
    "WAVE": "id3",
    "DSF": "id3",
    "FLAC": "vorbis",
    "OggVorbis": "vorbis",
    "OggOpus": "vorbis",
    "MP4": "mp4",
    "MonkeysAudio": "ape",
    "Musepack": "ape",
    "WavPack": "ape",
    "ASF": "asf",
}
FAMILIES = ("id3v24", "id3v23", "vorbis", "mp4", "ape", "asf")

# family -> field -> the keys mediafile writes, every one of which gets the values
_KEYS: dict[str, dict[str, tuple[str, ...]]] = {
    "id3": {"artist": ("TPE1",), "albumartist": ("TPE2",)},
    "vorbis": {
        "artist": ("ARTIST",),
        "albumartist": ("ALBUMARTIST", "ALBUM ARTIST", "ALBUM_ARTIST"),
    },
    "ape": {"artist": ("ARTIST",), "albumartist": ("ALBUM ARTIST", "ALBUM_ARTIST", "ALBUMARTIST")},
    "mp4": {"artist": ("\xa9ART",), "albumartist": ("aART",)},
    "asf": {"artist": ("Author",), "albumartist": ("WM/AlbumArtist",)},
}


def family(kind: str, v23: bool) -> str:
    """The tag family of a file of this kind, ID3 split by the version written."""
    found = FAMILY[kind]
    if found == "id3":
        return "id3v23" if v23 else "id3v24"
    return found


def _opened(path: Path) -> tuple[mutagen.FileType, str]:
    opened = mutagen.File(str(path))
    if opened is None:
        raise ValueError(f"{path.name}: not a format mutagen knows")
    return opened, FAMILY[type(opened).__name__]


def read(path: Path) -> dict[str, list[str]]:
    """Every value of each field, from the first of its keys that has any."""
    opened, kind = _opened(path)
    tags = opened.tags
    out: dict[str, list[str]] = {}
    if tags is None:
        return out
    for field in FIELDS:
        for key in _KEYS[kind][field]:
            values = _values(tags, kind, key)
            if values:
                out[field] = values
                break
    return out


def _values(tags: object, kind: str, key: str) -> list[str]:
    if kind == "id3":
        frames = tags.getall(key)  # type: ignore[attr-defined]
        return [str(v) for f in frames for v in f.text if str(v)]
    found = tags.get(key)  # type: ignore[attr-defined]
    if found is None:
        return []
    if kind == "ape":
        return [v for v in found if v]
    return [str(v) for v in found if str(v)]


def write(path: Path, values: dict[str, list[str]], v23: bool) -> None:
    """Writes each field's values as several values of every key mediafile uses for it.
    ID3v2.3 has no several values: mutagen joins them with '/', so callers don't ask."""
    opened, kind = _opened(path)
    if opened.tags is None:
        opened.add_tags()
    tags: Any = opened.tags
    for field, given in values.items():
        first = _KEYS[kind][field][0]
        for key in _KEYS[kind][field]:
            if kind == "id3":
                frame = getattr(id3, key)
                tags.setall(key, [frame(encoding=3, text=list(given))])
            elif kind in ("vorbis", "ape") and key != first and key not in tags:
                continue  # only the keys mediafile wrote
            else:
                tags[key] = list(given)
    if kind == "id3":
        opened.save(v2_version=3 if v23 else 4)
    else:
        opened.save()
