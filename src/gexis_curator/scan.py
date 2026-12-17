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

# A file read before version 2 lacks what the Library's filters ask (decision 0053): the
# next check reads it once more.
READ_VERSION = 2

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


def _extra(path: Path, media: MediaFile) -> dict[str, Any]:
    """What the Library's filters ask beyond the kept tags: the audio's rate and depth, and
    whether it has lyrics, a tempo, a key and moods."""
    opened = media.mgfile
    tags = getattr(opened, "tags", None)
    sylt = hasattr(tags, "getall") and bool(tags.getall("SYLT"))  # type: ignore[union-attr]
    try:
        mood = bool(several.read_opened(opened, several.FAMILY[type(opened).__name__]).get("mood"))
    except KeyError, ValueError:
        mood = False
    return {
        "samplerate": int(media.samplerate or 0),
        "bitdepth": int(media.bitdepth or 0),
        "lyrics": held(path, media.lyrics, sylt),
        "bpm": bool(media.bpm),
        "key": bool(media.initial_key),
        "mood": mood,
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
