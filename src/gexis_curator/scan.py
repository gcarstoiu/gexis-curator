# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading a library's files, in a worker (Phase 4; the wiki's Architecture page, sections 1 and 3).

Only reads. Tags come through mediafile, the tag layer beets itself uses,
which opens each file for reading and writes nothing unless asked to save.
A file that can't be read is reported with the reason, never skipped
silently.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path
from typing import Any

from mediafile import FileTypeError, ImageType, MediaFile, UnreadableFileError

from . import faults, mend, plays, several
from .listing import Listing, Passed, Unlisted, walk_one, walking
from .lrc import held
from .media import Overlong, unread_pictures, within
from .slots import SlotClient
from .tags import old_tags

mend.install()

# A file read before version 2 lacks what the Library's filters ask (decision 0053), before
# version 3 its tempo, key and moods as values, its bit rate and the names of the tags other
# programs left (decision 0056), and before version 4 the album artists it credits, which
# Library's Rename count reads (rc.19 findings), and before version 5 their MusicBrainz
# artists, each shown with their own picture (decision 0080), and before version 6 whether it
# plays (decision 0113): the next check reads it once more.
READ_VERSION = 6

# A file that couldn't be read before version 2 of trying is tried again: files that play are
# opened though mutagen alone doesn't (mend.py); and before version 3 what is wrong with it
# wasn't kept (decision 0113); and before version 4 one that ends in zeros was said to play, and
# one with another right ending of its sort to need its usual one (faults.py).
TRIED = 4
# How long what is wrong with a folder's files is looked for: a file that can't be read is read
# from beginning to end for it.
LONG = 60.0

# How many folders a check hands to the service at once while it finds them.
AT_ONCE = 250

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


def read_file(path: Path, opened: dict[str, mend.Mended | None] | None = None) -> dict[str, Any]:
    """One file's index entry: its size and time as read, format, length, tags, and
    whether it carries a front cover or any image. opened: takes, by its name, how a file
    whose beginning is damaged was opened all the same."""
    stat = path.stat()
    entry: dict[str, Any] = {"name": path.name, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    try:
        media = _opened(path)
    except Overlong:
        raise
    except Exception as error:  # what else a damaged file makes the tag layer stumble over
        entry["error"] = f"{type(error).__name__}: {error}"
        entry["read_v"] = TRIED
        return entry
    try:
        # What the audio's header says: one that can't be read makes the file one that can't be.
        audio = {
            "samplerate": int(media.samplerate or 0),
            "bitdepth": int(media.bitdepth or 0),
            "bitrate": int(media.bitrate or 0),
        }
        length = round(float(media.length or 0), 3)
        sort = media.type
    except Overlong:
        raise
    except Exception as error:  # a header that is damaged where the tag layer doesn't mind
        entry["error"] = f"{type(error).__name__}: {error}"
        entry["read_v"] = TRIED
        return entry
    if opened is not None:
        opened[path.name] = mend.of(media.mgfile)
    parts = _Parts()
    tags = {}
    for field in FIELDS:
        value = parts.read("a tag", partial(getattr, media, field), None)
        if value not in (None, ""):
            tags[field] = value
    credited: list[str] = parts.read("a tag", partial(_credited, media), list[str]())
    if len(credited) > 1:
        tags["albumartists"] = credited
    ids = [str(i) for i in parts.read("a tag", lambda: media.mb_albumartistids, None) or [] if i]
    if len(ids) > 1:
        tags["mbartists"] = ids
    images = parts.read("a picture", lambda: media.images, None) or []
    if unread_pictures(media.mgfile) and "a picture" not in parts.unread:
        parts.unread.append("a picture")
    front = [i for i in images if i.type == ImageType.front] or images
    extra = _extra(path, media, parts) | audio
    entry.update(
        format=sort,
        length=length,
        tags=tags,
        images=len(images),
        front=any(image.type == ImageType.front for image in images),
        extra=extra
        # Which cover it carries: the small one a list shows is made anew only for another.
        | ({"art": hashlib.sha256(front[0].data).hexdigest()[:12]} if front else {})
        # What of it couldn't be read, for the health report.
        | ({"unread": parts.unread} if parts.unread else {})
        | {"naming": parts.read("a tag", partial(_naming, media), dict[str, Any]())},
        # What the disk didn't give is asked for once more by the next check.
        read_v=READ_VERSION - parts.refused,
    )
    return entry


class _Parts:
    """A file read part by part: one that can't be read, such as a damaged picture, is left out
    and named. It took the whole album with it, though the file plays."""

    def __init__(self) -> None:
        self.unread: list[str] = []
        self.refused = False

    def read[T](self, part: str, how: Callable[[], T], without: T) -> T:
        try:
            return how()
        except Overlong:
            raise  # what is read next of this file would stand as long
        except Exception as error:
            self.refused |= isinstance(error, OSError) and error.errno is not None
            if part not in self.unread:
                self.unread.append(part)
            return without


def _opened(path: Path) -> MediaFile:
    """The file opened; once more after a moment where the disk failed, unless it fails for
    every file, as a share that is away does."""
    try:
        media = MediaFile(str(path))
    except (FileTypeError, UnreadableFileError) as error:
        if "[Errno " not in str(error) or _FAILED[-2:] == [True, True]:
            raise
        time.sleep(1)
        try:
            media = MediaFile(str(path))
        except FileTypeError, UnreadableFileError:
            _FAILED.append(True)
            raise
    _FAILED.clear()
    return media


# Whether the last files read failed twice (_opened).
_FAILED: list[bool] = []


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


# What names can be made from (matching.NAMING) and the index doesn't keep otherwise. A file
# read before it was kept lacks "naming": it is read once more only where the library's names
# ask for one of these (Libraries.compared).
NAMED_BY = ("original_year", "albumtype", "label", "country")


def _naming(media: MediaFile) -> dict[str, Any]:
    """What else a file's names may be made from, as Rename reads it (editing._now): these
    fields, and its artist and album artist where they hold several names."""
    out = {f: v for f in NAMED_BY if (v := getattr(media, f, None)) not in (None, "", 0)}
    family = several.FAMILY.get(type(media.mgfile).__name__)
    if family is not None:
        found = several.read_opened(media.mgfile, family)
        out |= {f: v for f in several.FIELDS if len(v := found.get(f) or []) > 1}
    return out


def _moods(opened: Any) -> list[str]:
    try:
        return several.read_opened(opened, several.FAMILY[type(opened).__name__]).get("mood") or []
    except KeyError, ValueError:
        return []


def _extra(path: Path, media: MediaFile, parts: _Parts) -> dict[str, Any]:
    """What the Library's filters and Home's facts ask beyond the kept tags: the audio's
    rate, depth and bit rate, its lyrics, tempo, key and moods, and the tags other
    programs left."""
    opened = media.mgfile
    tags = getattr(opened, "tags", None)
    sylt = hasattr(tags, "getall") and bool(tags.getall("SYLT"))  # type: ignore[union-attr]
    moods = parts.read("a tag", partial(_moods, opened), list[str]())
    lyrics = parts.read("a tag", lambda: media.lyrics, None)
    return {
        "lyrics": parts.read("the lyrics beside it", partial(held, path, lyrics, sylt), ""),
        # Values since version 3, for Home's facts; each still reads as whether it has one.
        "bpm": parts.read("a tag", lambda: int(media.bpm or 0), 0),
        "key": parts.read("a tag", lambda: str(media.initial_key or ""), ""),
        "mood": [str(m) for m in moods if str(m).strip()][:12],
        "old": parts.read("a tag", lambda: old_tags(media), list[str]()),
    }


def list_library(_subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """What a check does before its first unit: every folder of the library that holds
    audio, handed to the service twice a second as they are found, and never very many at
    once: taking in a large library in one piece held every screen up. passed: what it had to
    leave out."""
    root = Path(params["root"])
    found: dict[str, Listing] = {}
    passed = Passed()
    folders, said = 0, time.monotonic()

    def hand_over() -> None:
        slots.call("check.found", {"job": params["job"], "found": dict(found)})
        found.clear()

    try:
        for folder, listing in walking(root, params.get("skip") or (), passed):
            found[folder] = listing
            folders += 1
            now = time.monotonic()
            if len(found) >= AT_ONCE or now - said >= 0.5:
                said = now
                hand_over()
    except OSError as error:
        raise Unlisted(
            "The library’s folder can’t be read. Check that it is there and mounted, then "
            f"check the library again. ({error.strerror})"
        ) from error
    hand_over()
    return {"folders": folders, "passed": passed}


def read_folder(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """A scan unit: read the folder's files that are new or changed, or were read before
    READ_VERSION. The folder is listed here, not in the service, whose screens would wait
    for the disk (rc.23 findings)."""
    root = Path(params["root"])
    known, stale = params["known"], set(params["stale"])
    files = []
    opened: dict[str, mend.Mended | None] = {}
    try:
        there = walk_one(root, subject)
    except OSError as error:
        raise Unlisted(
            f"The folder can’t be read ({error.strerror or error}). What is known of its music "
            "is kept."
        ) from error
    for name, seen in there.items():
        if known.get(name) != seen or name in stale:
            try:
                with within(seen[0]):
                    files.append(read_file(root / subject / name, opened))
            except FileNotFoundError:
                continue  # gone since it was listed
            except Overlong as error:
                # Not known to be damaged: it stopped, or it is slow. The next check reads it once
                # more, as one the disk didn't give (library._NEEDS), and nothing else is tried
                # on it now (_begun).
                size, mtime = seen
                files.append(
                    {"name": name, "size": size, "mtime_ns": mtime, "error": str(error)}
                    | {"read_v": TRIED - 1, "slow": True}
                )
            except OSError as error:
                size, mtime = seen
                files.append(
                    {"name": name, "size": size, "mtime_ns": mtime, "error": str(error)}
                    | {"read_v": TRIED}
                )
    _begun(root / subject, files, opened)
    return {"files": files}


def _begun(
    folder: Path, files: list[dict[str, Any]], opened: Mapping[str, mend.Mended | None]
) -> None:
    """What keeps each of these files from playing (decision 0113), as far as its first seconds
    and its end tell; for one that can't be read, what is wrong with it."""
    begun = plays.begin({folder / name: how for name, how in opened.items()})
    until = time.monotonic() + LONG
    for f in files:
        path = folder / f["name"]
        if f.pop("slow", False):
            f["wrong"] = None  # it stood: nothing is read of it again before the next check
        elif "error" in f:
            f["wrong"] = faults.why(path, until)
        else:
            f["wrong"] = plays.ends(path, f["length"]) or begun.get(path)
