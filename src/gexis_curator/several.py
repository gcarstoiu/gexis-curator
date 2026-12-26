# SPDX-License-Identifier: GPL-3.0-or-later
"""Several values in the artist and album artist tags, which mediafile reads and writes
only one of: how each format stores several, and the tag family a player profile names.
Genres and moods may hold several values too (Phase 16: styles join the genres, moods are
added), with the mood of an ID3v2.3 file in TXXX:MOOD, since v2.3 has no TMOO. In ID3v2.3
their values are null-separated: joined with '/', every player of Finding 012 showed one
combined genre. Every ID3v2.3 tag the curator writes is saved here (save_v23)."""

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


# Frames ID3v2.3 hasn't, which programs read there all the same, so that Picard keeps them
# (picard/formats/mutagenext/compatid3.py; Finding 015): what a track, an album and an artist
# are sorted by, and the disc's subtitle. mutagen's conversion drops them.
_KEPT23 = ("TSOP", "TSOA", "TSOT", "TSST")
_APART23 = frozenset({"TCON", _MOOD23})


def to_v23(tags: Any) -> None:
    """ID3 tags made those of ID3v2.3, with what is kept there beside the standard."""
    kept = [frame for key in _KEPT23 for frame in tags.getall(key)]
    moods = [str(v) for frame in tags.getall("TMOO") for v in frame.text if str(v)]
    tags.update_to_v23()
    for frame in kept:
        tags.add(frame)
    if moods and not tags.getall(_MOOD23):
        tags.add(id3.TXXX(encoding=1, desc="MOOD", text=moods))  # type: ignore[no-untyped-call]


def apart(tags: Any) -> dict[str, list[str]]:
    """The frames of an ID3v2.3 tag that hold several values, as some programs write them."""
    if tags is None or tags.version[1] != 3:
        return {}
    texts = {str(k): [str(v) for v in f.text] for k, f in tags.items() if _is_text(f)}
    return {key: text for key, text in texts.items() if len(text) > 1}


def _is_text(frame: Any) -> bool:
    return isinstance(frame, id3.TextFrame)


def save_v23(opened: Any, had: dict[str, list[str]]) -> None:
    """Saved as ID3v2.3. Genres and moods stay apart, and so do several values the file had
    so (had, from apart); others are joined with '/', as mutagen does."""
    to_v23(opened.tags)
    for key, frame in opened.tags.items():
        if not _is_text(frame) or len(frame.text) < 2 or key in _APART23:
            continue
        text = [str(v) for v in frame.text]
        if text != had.get(str(key)):
            frame.text = ["/".join(text)]
    opened.save(v2_version=3, v23_sep=None)


def is_joined(now: Any, wanted: Any) -> bool:
    """Whether several names stand in a tag as ID3v2.3 has them, "Ann/Bob"."""
    one = now[0] if isinstance(now, list | tuple) and len(now) == 1 else now
    many = isinstance(wanted, list | tuple) and len(wanted) > 1
    return many and bool(one == "/".join(str(v) for v in wanted))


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
    In ID3v2.3, an artist's several values are joined with '/'; genres and moods are
    null-separated there (Finding 012)."""
    opened, kind = _opened(path)
    if opened.tags is None:
        opened.add_tags()
    tags: Any = opened.tags
    had = apart(tags) if kind == "id3" else {}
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
    if kind == "id3" and v23:
        save_v23(opened, had)
    else:
        opened.save()
