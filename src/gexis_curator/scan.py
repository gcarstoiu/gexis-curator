# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading a library's files, in a worker (Phase 4; the wiki's Architecture page, sections 1 and 3).

Only reads. Tags come through mediafile, the tag layer beets itself uses,
which opens each file for reading and writes nothing unless asked to save.
A file that can't be read is reported with the reason, never skipped
silently.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from mediafile import FileTypeError, ImageType, MediaFile, UnreadableFileError

from . import several
from .lrc import held
from .slots import SlotClient
from .tags import old_tags

# A file read before version 2 lacks what the Library's filters ask (decision 0053), before
# version 3 its tempo, key and moods as values, its bit rate and the names of the tags other
# programs left (decision 0056), and before version 4 the album artists it credits, which
# Library's Rename count reads (rc.19 findings), and before version 5 their MusicBrainz
# artists, each shown with their own picture (decision 0080): the next check reads it once more.
READ_VERSION = 5

# The tags the index keeps, by mediafile's names.
FIELDS = (
    "title",
    "artist",
    "album",
    "albumartist",
    "track",
    "tracktotal",
    "disc",
    "disctotal",
    "year",
    "genre",
    "comp",
    "mb_trackid",
    "mb_albumid",
    "mb_releasegroupid",
    "mb_artistid",
    "mb_albumartistid",
)


def read_file(path: Path) -> dict[str, Any]:
    """One file's index entry: its size and time as read, format, length, tags, and
    whether it carries a front cover or any image."""
    stat = path.stat()
    entry: dict[str, Any] = {"name": path.name, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    try:
        media = MediaFile(str(path))
    except (FileTypeError, UnreadableFileError) as error:
        entry["error"] = f"{type(error).__name__}: {error}"
        return entry
    tags = {}
    for field in FIELDS:
        value = getattr(media, field)
        if value not in (None, ""):
            tags[field] = value
    credited = _credited(media)
    if len(credited) > 1:
        tags["albumartists"] = credited
    ids = [str(i) for i in media.mb_albumartistids or [] if i]
    if len(ids) > 1:
        tags["mbartists"] = ids
    images = media.images or []
    entry.update(
        format=media.type,
        length=round(float(media.length or 0), 3),
        tags=tags,
        images=len(images),
        front=any(image.type == ImageType.front for image in images),
        extra=_extra(path, media),
        read_v=READ_VERSION,
    )
    return entry


def _credited(media: MediaFile) -> list[str]:
    """The album artists a file credits, as Rename reads them (matching.path_for, decision
    0062): its album artists' list, else its album artist's several values."""
    listed = [str(a) for a in media.albumartists or [] if a]
    if listed:
        return listed
    try:
        family = several.FAMILY[type(media.mgfile).__name__]
        return several.read_opened(media.mgfile, family).get("albumartist") or []
    except KeyError, ValueError:
        return []


def _extra(path: Path, media: MediaFile) -> dict[str, Any]:
    """What the Library's filters and Home's facts ask beyond the kept tags: the audio's
    rate, depth and bit rate, its lyrics, tempo, key and moods, and the tags other
    programs left."""
    opened = media.mgfile
    tags = getattr(opened, "tags", None)
    sylt = hasattr(tags, "getall") and bool(tags.getall("SYLT"))  # type: ignore[union-attr]
    try:
        moods = several.read_opened(opened, several.FAMILY[type(opened).__name__]).get("mood")
    except KeyError, ValueError:
        moods = None
    return {
        "samplerate": int(media.samplerate or 0),
        "bitdepth": int(media.bitdepth or 0),
        "bitrate": int(media.bitrate or 0),
        "lyrics": held(path, media.lyrics, sylt),
        # Values since version 3, for Home's facts; each still reads as whether it has one.
        "bpm": int(media.bpm or 0),
        "key": str(media.initial_key or ""),
        "mood": [str(m) for m in moods or [] if str(m).strip()][:12],
        "old": old_tags(media),
    }


def read_folder(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """A scan unit: read the folder's files that are new or changed (params['read'])."""
    folder = Path(params["root"]) / subject
    files = []
    for name in params["read"]:
        path = folder / name
        if not path.is_file() or os.path.islink(path):
            continue  # gone since the scan was planned
        files.append(read_file(path))
    return {"files": files}
