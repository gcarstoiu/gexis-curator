# SPDX-License-Identifier: GPL-3.0-or-later
"""A file's tags as they stand in it, whatever program wrote them, and what one write changed
of them: every frame, comment, atom or item under its own name, pictures among them. So that a
change can be taken from under a later one (replay.py), which knows nothing of the fields the
curator gives a name to."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mutagen
from mutagen.flac import FLAC
from mutagen.id3 import ID3

from . import several

# Where a FLAC file's pictures are, which are blocks of their own.
PICTURES = "\0pictures"

Tags = dict[str, Any]


def _opened(path: Path) -> Any:
    opened = mutagen.File(str(path))
    if opened is None:
        raise ValueError("not a format mutagen knows")
    return opened


def version(path: Path) -> int:
    """The major version of a file's ID3 tag, 0 for a file whose tags are of another sort."""
    tags = getattr(_opened(path), "tags", None)
    return int(tags.version[1]) if isinstance(tags, ID3) else 0


def _id3(path: Path, major: int) -> tuple[Any, Any]:
    """The file and its ID3 tags as a tag of this version has them: read as they stand where
    they are of that version, else brought to it as the curator does."""
    opened = _opened(path)
    if opened.tags is None:
        opened.add_tags()
    if int(opened.tags.version[1]) == major or not len(opened.tags):
        raw = type(opened)(str(path), translate=False)
        if raw.tags is None:
            raw.add_tags()
        return raw, raw.tags
    if major == 3:
        several.to_v23(opened.tags)
    return opened, opened.tags


def read(path: Path, major: int = 0) -> Tags:
    """Everything a file's tags hold, by name. major: the ID3 version they are asked in."""
    if major:
        _, tags = _id3(path, major)
        return {str(key): frame for key, frame in tags.items()}
    opened = _opened(path)
    tags = opened.tags
    out: Tags = {}
    if isinstance(opened, FLAC):
        out[PICTURES] = [picture.write() for picture in opened.pictures]
    if tags is None:
        return out
    if isinstance(tags, list):  # Vorbis comments, and ASF's: names with a value each, again
        for name, value in tags:
            key = str(name) if type(opened).__name__ == "ASF" else str(name).upper()
            out.setdefault(key, []).append(value)
        return out
    return out | {str(key): value for key, value in tags.items()}


def _plain(value: Any) -> Any:
    """What a value holds, to compare."""
    if hasattr(value, "_framespec"):  # an ID3 frame
        specs = [*value._framespec, *getattr(value, "_optionalspec", ())]
        held = [getattr(value, spec.name, None) for spec in specs if spec.name != "encoding"]
        return [type(value).__name__, *(_plain(v) for v in held)]
    if isinstance(value, bytes):
        # MP4's covers and free atoms are bytes that say of what sort they are.
        sort = getattr(value, "imageformat", None) or getattr(value, "dataformat", None)
        return (bytes(value), sort)
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    if hasattr(value, "value"):  # an APEv2 item, or an ASF attribute
        return (type(value).__name__, _plain(value.value))
    return str(value) if not isinstance(value, bool | int | float) else value


def changed(before: Tags, after: Tags) -> Tags:
    """What a write changed: each name whose value it gave, or None where it took it away."""
    return {
        name: after.get(name)
        for name in before.keys() | after.keys()
        if name not in before or name not in after or _plain(before[name]) != _plain(after[name])
    }


def put(path: Path, change: Tags, major: int = 0) -> None:
    """The same change made in another file, or in what this one was before."""
    if major:
        opened, tags = _id3(path, major)
        for name, frame in change.items():
            if name in tags:
                del tags[name]
            if frame is not None:
                tags.add(frame)
        opened.save(v2_version=major, v23_sep=None)
        return
    opened = _opened(path)
    if opened.tags is None:
        opened.add_tags()
    if isinstance(opened, FLAC) and PICTURES in change:
        from mutagen.flac import Picture

        opened.clear_pictures()  # type: ignore[no-untyped-call]
        for data in change[PICTURES] or []:
            opened.add_picture(Picture(data))  # type: ignore[no-untyped-call]
    for name, value in change.items():
        if name == PICTURES:
            continue
        if name in opened.tags:
            del opened.tags[name]
        if value is not None:
            opened.tags[name] = value
    opened.save()
