# SPDX-License-Identifier: GPL-3.0-or-later
"""Several values in the artist and album artist tags, which mediafile reads and writes
only one of: how each format stores several, and the tag family a player profile names.
Genres and moods may hold several values too (Phase 16: styles join the genres, moods are
added), with the mood of an ID3v2.3 file in TXXX:MOOD, since v2.3 has no TMOO. In ID3v2.3
their values are null-separated: joined with '/', every player of Finding 012 showed one
combined genre."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mutagen
import mutagen.id3 as id3
from mutagen.mp4 import MP4FreeForm

FIELDS = ("artist", "albumartist")
# Several values that aren't credits: no player profile reshapes them.
LISTED = ("genre", "mood")
ALL = FIELDS + LISTED
_MOOD23 = "TXXX:MOOD"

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
    "id3": {"artist": ("TPE1",), "albumartist": ("TPE2",), "genre": ("TCON",), "mood": ("TMOO",)},
    "vorbis": {
        "artist": ("ARTIST",),
        "albumartist": ("ALBUMARTIST", "ALBUM ARTIST", "ALBUM_ARTIST"),
        "genre": ("GENRE",),
        "mood": ("MOOD",),
    },
    "ape": {
        "artist": ("ARTIST",),
        "albumartist": ("ALBUM ARTIST", "ALBUM_ARTIST", "ALBUMARTIST"),
        "genre": ("GENRE",),
        "mood": ("MOOD",),
    },
    "mp4": {
        "artist": ("\xa9ART",),
        "albumartist": ("aART",),
        "genre": ("\xa9gen",),
        "mood": ("----:com.apple.iTunes:MOOD",),
    },
    "asf": {
        "artist": ("Author",),
        "albumartist": ("WM/AlbumArtist",),
        "genre": ("WM/Genre",),
        "mood": ("WM/Mood",),
    },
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
    return read_opened(*_opened(path))


def read_opened(opened: mutagen.FileType, kind: str) -> dict[str, list[str]]:
    """read(), for a file already open: the scan's (Library filters, decision 0053)."""
    tags = opened.tags
    out: dict[str, list[str]] = {}
    if tags is None:
        return out
    for field in ALL:
        keys = _KEYS[kind][field] + ((_MOOD23,) if kind == "id3" and field == "mood" else ())
        for key in keys:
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
    if kind == "mp4" and key.startswith("----:"):
        return [bytes(v).decode("utf-8", "replace") for v in found if bytes(v)]
    return [str(v) for v in found if str(v)]


def write(path: Path, values: dict[str, list[str]], v23: bool) -> None:
    """Writes each field's values as several values of every key mediafile uses for it.
    In ID3v2.3, mutagen joins an artist's several values with '/', so callers don't ask for
    them; genres and moods are null-separated there (Finding 012)."""
    opened, kind = _opened(path)
    if opened.tags is None:
        opened.add_tags()
    tags: Any = opened.tags
    for field, given in values.items():
        first = _KEYS[kind][field][0]
        if kind == "id3" and field == "mood":
            # v2.3 has no TMOO, which mutagen drops on saving as v2.3: a user text frame.
            tags.delall("TMOO" if v23 else _MOOD23)
            if not given:
                tags.delall(_MOOD23 if v23 else "TMOO")
            elif v23:
                frame = id3.TXXX(encoding=1, desc="MOOD", text=list(given))  # type: ignore[no-untyped-call]
                tags.setall(_MOOD23, [frame])
            else:
                tmoo = id3.TMOO(encoding=3, text=list(given))  # type: ignore[no-untyped-call]
                tags.setall("TMOO", [tmoo])
            continue
        for key in _KEYS[kind][field]:
            if not given:
                # Nothing left: the key goes (only moods are written empty).
                if kind == "id3":
                    tags.delall(key)
                elif key in tags:
                    del tags[key]
            elif kind == "id3":
                frame = getattr(id3, key)
                tags.setall(key, [frame(encoding=3, text=list(given))])
            elif kind == "mp4" and key.startswith("----:"):
                tags[key] = [MP4FreeForm(v.encode("utf-8")) for v in given]  # type: ignore[no-untyped-call]
            elif kind in ("vorbis", "ape") and key != first and key not in tags:
                continue  # only the keys mediafile wrote
            else:
                tags[key] = list(given)
    if kind == "id3":
        listed = any(field in LISTED for field in values)
        if v23:
            # As mediafile does before saving ID3v2.3: mutagen reads every tag as v2.4, so
            # its date (TDRC) and other v2.4 frames go back to TYER, TDAT and the rest.
            tags.update_to_v23()
        opened.save(v2_version=3 if v23 else 4, v23_sep=None if listed else "/")
    else:
        opened.save()
