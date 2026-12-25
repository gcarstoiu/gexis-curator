# SPDX-License-Identifier: GPL-3.0-or-later
"""Every tag of an album's files, shown and edited (Phase 14, decision 0042).

Fields go by mediafile's names, the tag layer beets itself uses. Everything the files carry
is shown, and everything is editable except what 0042 keeps read-only (Claude's calls, for
George's review):

- the audio's own properties, which aren't tags;
- MusicBrainz and AcoustID identifiers, changed by choosing a release, since a mistyped
  one would point every player and later match at another release;
- loudness values, measured from the audio;
- tags other programs wrote under names mediafile doesn't know, kept as they are.
"""

from __future__ import annotations

import datetime
import os
from pathlib import Path
from typing import Any

from mediafile import FileTypeError, MediaFile, UnreadableFileError

from . import credits, mend, several
from .lrc import elsewhere, held

mend.install()

# Editable for the whole album: one value on every file.
EDIT_ALBUM = (
    "album",
    "albumartist",
    "year",
    "month",
    "day",
    "genre",
    "original_year",
    "original_month",
    "original_day",
    "label",
    "catalognum",
    "barcode",
    "country",
    "media",
    "albumtype",
    "albumstatus",
    "language",
    "script",
    "albumdisambig",
    "asin",
    "comp",
    "albumartist_sort",
    "grouping",
    "comments",
    "copyright",
    "url",
)
# Editable for each track.
EDIT_TRACK = (
    "title",
    "artist",
    "track",
    "disc",
    "artist_sort",
    "tracktotal",
    "disctotal",
    "composer",
    "composer_sort",
    "lyricist",
    "arranger",
    "disctitle",
    "subtitle",
    "bpm",
    "initial_key",
    "mood",
    "isrc",
    "lyrics",
)
# The largest each number may be; none is negative.
NUMBERS = {
    "year": 9999,
    "month": 12,
    "day": 31,
    "original_year": 9999,
    "original_month": 12,
    "original_day": 31,
    "track": 9999,
    "tracktotal": 9999,
    "disc": 999,
    "disctotal": 999,
    "bpm": 999,
}
FLAGS = ("comp",)
# Free text that may run long; other text is kept to a line's length.
LONG = ("lyrics", "comments")
LONGEST = 1000
LONGEST_TEXT = 20000
# Shown, not edited.
IDENTIFIERS = (
    "mb_albumid",
    "mb_releasegroupid",
    "mb_albumartistid",
    "mb_trackid",
    "mb_releasetrackid",
    "mb_artistid",
    "mb_workid",
    "acoustid_id",
)
LOUDNESS = (
    "rg_track_gain",
    "rg_track_peak",
    "rg_album_gain",
    "rg_album_peak",
    "r128_track_gain",
    "r128_album_gain",
)
AUDIO = ("format", "length", "bitrate", "samplerate", "bitdepth", "channels")
# Raw tags never listed among other programs' tags: pictures and binary frames.
_BINARY = ("apic", "priv", "geob", "covr", "metadata_block_picture", "wm/picture", "coverart")


def _known() -> set[str]:
    """Every raw key mediafile reads, lower case: ID3 frames, Vorbis comments, MP4 atoms and
    ASF attributes, ID3's user text and link frames by their description, and the YEAR it
    writes beside every date in Vorbis and APEv2 tags and reads when DATE is missing."""
    keys: set[str] = set()
    for klass in MediaFile.__mro__:
        for field in vars(klass).values():
            year = getattr(field, "_year_field", None)
            for style in (*getattr(field, "_styles", ()), *getattr(year, "_styles", ())):
                key = str(getattr(style, "key", "") or "").lower()
                description = getattr(style, "description", None)
                if key:
                    keys.add(key)
                if key in ("txxx", "wxxx") and description is not None:
                    keys.add(f"{key}:{description.lower()}")
    return keys


# An ID3v2.3 file's moods, which the curator writes there (several.py).
# And the credits the curator writes where mediafile has no field (decision 0067).
KNOWN = _known() | {"txxx:mood"} | credits.KEYS


def _plain(value: Any) -> Any:
    """A tag's value as the page shows it, or None for one that is empty or binary."""
    if value in (None, "", [], b""):
        return None
    if isinstance(value, bytes):
        return None
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, list | tuple):
        out = [str(v) for v in value if v not in (None, "")]
        return out or None
    if isinstance(value, bool | int | float | str):
        return value
    return str(value)


def _other(media: MediaFile) -> dict[str, str]:
    """Tags other programs wrote under names mediafile doesn't read: what Edit lists as
    other tags, and what clearing old tags offers (decision 0056). An ID3 comment under a
    description of its own, such as iTunes' iTunNORM, is one; the comment is not."""
    tags = getattr(media.mgfile, "tags", None)
    if not tags:
        return {}
    out: dict[str, str] = {}
    vorbis = hasattr(tags, "vendor")
    for raw in list(tags.keys()):
        key = str(raw)
        low = key.lower()
        head = low.split(":", 1)[0]
        if head == "comm" and not [*low.split(":"), ""][1]:
            continue  # COMM::eng, the comment itself
        if low in KNOWN or head in _BINARY or head in ("uslt", "sylt"):
            continue
        try:
            value = tags[raw]
        except KeyError, ValueError:
            continue
        text = getattr(value, "text", value)
        if isinstance(text, list):
            text = "; ".join(str(v) for v in text if not isinstance(v, bytes))
        if isinstance(text, bytes) or not str(text).strip():
            continue
        # Vorbis comment names don't mind case; mutagen lists them in lower case.
        out[key.upper() if vorbis else key] = str(text)[:200]
    return dict(sorted(out.items()))


# The old tags the user unticked, offered unticked the next time (decision 0056).
KEEP_OLD = "tags.keep_old"

# Old tags players were seen using (Finding 014), by the name clearing them lists, upper case:
# a Vorbis comment's name, or an ID3 frame (TXXX by its description, COMM by its own). Each
# with the player and what it does with the tag, the rest of a sentence after its name.
_YEAR_OVER = "shows it as the year, even where the album has a date"
_YEAR_ELSE = "shows it as the year, only where the album has no other date"
READ_BY: dict[str, tuple[tuple[str, str], ...]] = {
    "ORIGINALYEAR": (("Lyrion", _YEAR_OVER),),
    "TXXX:YEAR": (("Lyrion", _YEAR_OVER), ("Plex", _YEAR_ELSE)),
    "RETAIL DATE": (("Jellyfin", _YEAR_ELSE),),
    "RELEASETIME": (("Plex", _YEAR_ELSE),),
    "TXXX:RETAIL DATE": (("Jellyfin", _YEAR_ELSE),),
    "TXXX:ORIGINALDATE": (("Jellyfin", _YEAR_ELSE), ("Plex", _YEAR_ELSE)),
    "TXXX:DATE": (("Jellyfin", _YEAR_ELSE), ("Plex", _YEAR_ELSE)),
    "TDRL": (("Jellyfin", _YEAR_ELSE), ("Plex", _YEAR_ELSE)),
    "TDEN": (("Jellyfin", _YEAR_ELSE),),
    "TXXX:RELEASETYPE": (
        ("Lyrion", "shows it as the release type, only where the album has no other"),
        ("Plex", "shows it as the release type, only where the album has no other"),
    ),
    "ALBUMSORT": (("Lyrion", "sorts albums by it"), ("Plex", "sorts albums by it")),
    "TSOA": (("Lyrion", "sorts albums by it"), ("Plex", "sorts albums by it")),
    "TITLESORT": (("Lyrion", "sorts tracks by it"),),
    "TSOT": (("Lyrion", "sorts tracks by it"),),
    "CONDUCTOR": (("Lyrion", "shows it as the conductor"),),
    "TPE3": (("Lyrion", "shows it as the conductor"),),
    "UNSYNCEDLYRICS": (("Lyrion", "shows it as the lyrics, even where the track has lyrics"),),
    "SETSUBTITLE": (("Lyrion", "shows it as the disc's subtitle, even where it has one"),),
    "GRP1": (("Lyrion", "shows it as the grouping, even where the track has one"),),
    "COMM:ITUNNORM": (("Lyrion", "sets the volume by it, only where the track has no ReplayGain"),),
}


# Those Lyrion shows even over what the curator writes: they start ticked, so Lyrion shows
# only the curator's (George, 19 December 2026; decision 0065).
OVER = frozenset({"ORIGINALYEAR", "TXXX:YEAR", "UNSYNCEDLYRICS", "SETSUBTITLE", "GRP1"})


def _frame_name(name: str) -> str:
    """The name READ_BY knows a tag by: an ID3 comment without its language, a rating or a
    link frame without its address."""
    upper = name.upper()
    head, _, rest = upper.partition(":")
    if head == "COMM":
        return f"COMM:{rest.split(':', 1)[0]}"
    if head == "POPM" or (len(head) == 4 and head.startswith("W") and head != "WXXX"):
        return head
    return upper


def read_by(name: str) -> list[str]:
    """What players were seen doing with this old tag, such as "Jellyfin shows it as the
    year"; empty for one no player was seen using (Finding 014)."""
    return [f"{player} {does}" for player, does in READ_BY.get(_frame_name(name), ())]


def shown_over(name: str) -> bool:
    """Whether a player shows this old tag even over what the curator writes (OVER)."""
    return _frame_name(name) in OVER


def old_tags(media: MediaFile) -> list[str]:
    """The names of the tags other programs wrote, as clearing them names them."""
    return list(_other(media))


def remove_old(media: MediaFile, names: list[str]) -> list[str]:
    """Take these tags other programs wrote off the opened file, where it has them; the
    names taken. Only ever a name _other lists, so nothing the curator reads goes. The
    caller saves, through mediafile, so an ID3v2.3 file stays one."""
    tags = getattr(media.mgfile, "tags", None)
    if tags is None:
        return []
    there = set(_other(media))
    gone = [n for n in names if n in there]
    for name in gone:
        # Vorbis comment names don't mind case: _other lists them in upper case.
        del tags[name.lower() if hasattr(tags, "vendor") else name]
    return gone


def read_file(path: Path) -> dict[str, Any]:
    """One file's every tag, its audio and the tags other programs wrote."""
    entry: dict[str, Any] = {"name": path.name}
    try:
        media = MediaFile(str(path))
    except (FileTypeError, UnreadableFileError, OSError) as error:
        entry["error"] = f"{type(error).__name__}: {error}"
        return entry
    fields = (*EDIT_ALBUM, *EDIT_TRACK, *IDENTIFIERS, *LOUDNESS)
    shown = {f: _plain(getattr(media, f, None)) for f in fields}
    # Several genres or moods, which mediafile reads one of (Phase 16).
    try:
        listed = several.read(path)
    except Exception:  # mediafile read it: its own values stand
        listed = {}
    for field in several.LISTED:
        values = listed.get(field) or []
        if len(values) > 1 or (values and shown.get(field) is None):
            shown[field] = values if len(values) > 1 else values[0]
    # mediafile reads a missing number as 0.
    shown.update({f: None for f in NUMBERS if shown.get(f) == 0})
    entry["tags"] = {f: v for f, v in shown.items() if v is not None and v is not False}
    audio = {f: _plain(getattr(media, f, None)) for f in AUDIO}
    audio["size"] = path.stat().st_size
    entry["audio"] = {f: v for f, v in audio.items() if v is not None}
    entry["other"] = _other(media)
    # The lyrics it has, in its tags or in a file beside it, as the Library shows them.
    tags = getattr(media.mgfile, "tags", None)
    frames = tags.getall("SYLT") if hasattr(tags, "getall") else []  # type: ignore[union-attr]
    entry["lyrics"] = held(path, media.lyrics, bool(frames))
    if words := elsewhere(path, media.lyrics, frames):
        entry["words"] = words
    return entry


def read_album(here: Path, names: list[str]) -> list[dict[str, Any]]:
    """Every file of an album, read where it is now, named as asked (a disc folder's as
    CD1/01 Star.flac, decision 0076); a file gone since is left out."""
    return [
        {**read_file(here / n), "name": n}
        for n in names
        if (here / n).is_file() and not os.path.islink(here / n)
    ]
