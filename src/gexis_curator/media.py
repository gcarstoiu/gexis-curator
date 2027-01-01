# SPDX-License-Identifier: GPL-3.0-or-later
"""What stands between the curator and mediafile where a file's own bytes can't be trusted.

mediafile's reader of a WMA's picture (WM/Picture) looks for two zero bytes past the end of the
data when they aren't there, and never ends: a check stood at one file for ever. Its own bounded
reader takes its place, once, wherever mediafile is used (mend.install, which every place that
opens a file calls). A picture it can't read is a picture that can't be read, as any damaged
one, and costs itself only: the rest of the file and its album are read as ever.
"""

from __future__ import annotations

import base64
import contextlib
import signal
import struct
import threading
import weakref
from collections.abc import Iterator
from typing import Any

import mutagen.flac
from mediafile import storage
from mediafile.storage import afs
from mediafile.utils import Image
from mutagen.mp4 import AtomDataType, MP4Cover

# How long a file may be read at the least, and how fast, at the least, its size says it is read:
# the slowest legitimate read is a whole-file decode of an hour of 24/192 (some 4 GB) over a slow
# share, which takes minutes. A file that takes longer than this has stopped, not slowed.
BASE = 120.0
RATE = 2 << 20
# How often the alarm comes again, until the reading is left.
AGAIN = 5.0


class PictureUnreadable(ValueError):
    """A picture of a file that can't be read."""


def _terminated(data: bytes, at: int) -> int:
    """Where the zero-terminated UTF-16 text begins at `at` ends, at an even distance, or
    PictureUnreadable where the data ends first."""
    while at + 2 <= len(data):
        if data[at : at + 2] == b"\x00\x00":
            return at
        at += 2
    raise PictureUnreadable("the picture’s text isn’t finished")


def unpack_asf_image(data: bytes) -> tuple[str, bytes, int, str]:
    """A WM/Picture value as (mime type, image, kind, description), read within its bounds."""
    if len(data) < 5:
        raise PictureUnreadable("the picture is cut off")
    kind, size = struct.unpack_from("<bi", data)
    end = _terminated(data, 5)
    mime = data[5:end].decode("utf-16-le", "replace")
    if mime and not mime.startswith("image/"):
        raise PictureUnreadable("the picture isn’t written as pictures are")
    start = end + 2
    end = _terminated(data, start)
    description = data[start:end].decode("utf-16-le", "replace")
    start = end + 2
    if size <= 0 or start >= len(data):
        raise PictureUnreadable("the picture holds no image")
    return mime, bytes(data[start : start + size]), kind, description


# What of a file's pictures couldn't be read, by the tag object that holds them (mutagen's own
# file), counted as mediafile asked for them last.
_CANT: weakref.WeakKeyDictionary[Any, int] = weakref.WeakKeyDictionary()
_STYLES = (
    afs.ASFImageStorageStyle,
    storage.APEv2ImageStorageStyle,
    storage.FlacImageStorageStyle,
    storage.MP3ImageStorageStyle,
    storage.MP4ImageStorageStyle,
    storage.VorbisImageStorageStyle,
)


def unread_pictures(opened: Any) -> int:
    """How many of an opened file's pictures couldn't be read, as last asked for."""
    try:
        return _CANT.get(opened, 0)
    except TypeError:
        return 0


def _vorbis_fetch(self: Any, mutagen_file: Any) -> list[Any]:
    """The raw pictures of a Vorbis comment, each as it is: one that can't be decoded is given
    as it is and refused where it is made into a picture, so that it is counted and the others
    are read."""
    if "metadata_block_picture" in mutagen_file:
        return list(mutagen_file["metadata_block_picture"])
    return [("coverart", d) for d in mutagen_file["coverart"]] if "coverart" in mutagen_file else []


def _vorbis_deserialize(self: Any, data: Any) -> Image:
    if isinstance(data, tuple):
        return Image(base64.b64decode(data[1]))
    pic = mutagen.flac.Picture(base64.b64decode(data))  # type: ignore[no-untyped-call]
    return Image(data=pic.data, desc=pic.desc, type=pic.type)


def _readable(klass: Any) -> None:
    """A picture of this sort of file that can't be read is no picture: the others are read, and
    what couldn't be is counted (unread_pictures). Nothing is written back that wasn't asked
    for, so its bytes stay as they are in the file."""
    first = klass.get_list

    def get_list(self: Any, mutagen_file: Any) -> list[Any] | None:
        try:
            raw = self.fetch(mutagen_file)
        except Exception:
            _count(mutagen_file, 1)
            return []
        if raw is None:
            return None
        found, cant = [], 0
        for item in raw:
            try:
                found.append(self.deserialize(item))
            except Exception:
                cant += 1
        _count(mutagen_file, cant)
        return found

    get_list.__wrapped__ = first  # type: ignore[attr-defined]
    klass.get_list = get_list


class _AsItIs(Image):  # type: ignore[misc]
    """A picture of a kind mediafile doesn't know (by its first bytes): written back as it is,
    with what ID3 says for a picture whose kind isn't told."""

    @property
    def mime_type(self) -> str:
        return "image/"


def as_it_is(image: Image) -> Image:
    """A picture of a file, to be written back beside a new cover: mediafile writes none whose
    kind it doesn't know, and the file's other pictures stay whatever they are."""
    return image if image.mime_type else _AsItIs(image.data, image.desc, image.type)


def _mp4_serialize(self: Any, image: Image) -> Any:
    """MP4 names three kinds of pictures; one of another is there with none named."""
    kinds = {"image/png": AtomDataType.PNG, "image/jpeg": AtomDataType.JPEG}
    kind = kinds.get(str(image.mime_type), AtomDataType.IMPLICIT)
    return MP4Cover(image.data, kind)  # type: ignore[no-untyped-call]


def _count(mutagen_file: Any, cant: int) -> None:
    with contextlib.suppress(TypeError):
        _CANT[mutagen_file] = cant


def install() -> None:
    """mediafile reads a WMA's pictures by unpack_asf_image from here on, and a picture of any
    file that can't be read is no picture."""
    afs._unpack_asf_image = unpack_asf_image
    if not getattr(storage.VorbisImageStorageStyle.get_list, "__wrapped__", None):
        storage.VorbisImageStorageStyle.fetch = _vorbis_fetch
        storage.VorbisImageStorageStyle.deserialize = _vorbis_deserialize
        storage.MP4ImageStorageStyle.serialize = _mp4_serialize
        for klass in _STYLES:
            _readable(klass)


class Overlong(TimeoutError):
    """A file that wasn't read in the time its size explains. It isn't known to be damaged:
    it is read again at the next check."""


def how_long(size: int) -> float:
    """The most seconds a file of this size may be read for."""
    return BASE + size / RATE


def _alarm(_signal: int, _frame: object) -> None:
    raise Overlong("The file wasn’t read in a time its size explains, and is left as unread.")


@contextlib.contextmanager
def within(size: int) -> Iterator[None]:
    """One file's reading, ended by Overlong where it doesn't come to an end. Only in the main
    thread of a process that has no alarm of its own: where a service's thread reads a file, it
    is not bounded."""
    if (
        threading.current_thread() is not threading.main_thread()
        or signal.getsignal(signal.SIGALRM) not in (signal.SIG_DFL, signal.SIG_IGN)
        or signal.getitimer(signal.ITIMER_REAL)[0]
    ):
        yield
        return
    old = signal.signal(signal.SIGALRM, _alarm)
    # Again every few seconds: the first Overlong may be swallowed by a handler on its way
    # (it is an OSError), and the file would stand for ever after all.
    signal.setitimer(signal.ITIMER_REAL, how_long(size), AGAIN)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def tagged(opened: Any, field: str, default: Any = None) -> Any:
    """What mediafile reads of a tag, or `default` where the tag is of a kind it can't read:
    APEv2 text stored as binary or as an address, a number that isn't one. The tag is left
    as it is on writing: it is only written if it is given a new value."""
    try:
        return getattr(opened, field, default)
    except Exception:
        return default
