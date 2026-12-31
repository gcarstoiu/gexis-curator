# SPDX-License-Identifier: GPL-3.0-or-later
"""What stands between the curator and mediafile where a file's own bytes can't be trusted.

mediafile's reader of a WMA's picture (WM/Picture) looks for two zero bytes past the end of the
data when they aren't there, and never ends: a check stood at one file for ever. Its own bounded
reader takes its place, once, wherever mediafile is used (mend.install, which every place that
opens a file calls). A picture it can't read is a picture that can't be read, as any damaged
one, and costs itself only: the rest of the file and its album are read as ever.
"""

from __future__ import annotations

import contextlib
import signal
import struct
import threading
import time
from collections.abc import Iterator

from mediafile.storage import afs

# How long a file may be read at the least, and how fast, at the least, its size says it is read:
# the slowest legitimate read is a whole-file decode of an hour of 24/192 (some 4 GB) over a slow
# share, which takes minutes. A file that takes longer than this has stopped, not slowed.
BASE = 120.0
RATE = 2 << 20
# How long a file must have been read before Pause or Cancel may end it: files take milliseconds,
# so one that has been at it this long is not one that is nearly done.
QUIET = 30.0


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


def install() -> None:
    """mediafile reads a WMA's pictures by unpack_asf_image from here on."""
    afs._unpack_asf_image = unpack_asf_image


class Overlong(TimeoutError):
    """A file that wasn't read in the time its size explains, or that was given up on once
    the user paused or cancelled the job and it had been at it for a long time."""


# When the file now being read was begun, in the worker's main thread: none, none being read.
_BEGUN: list[float | None] = [None]


def how_long(size: int) -> float:
    """The most seconds a file of this size may be read for."""
    return BASE + size / RATE


def _alarm(_signal: int, _frame: object) -> None:
    raise Overlong("The file wasn’t read in a time its size explains, and is left as unread.")


def give_up(_signal: int, _frame: object) -> None:
    """The service asks that the file now being read, if it has been at it long, is let go of."""
    if (began := _BEGUN[0]) is not None and time.monotonic() - began >= QUIET:
        raise Overlong(
            "The file was let go of as the job was paused or cancelled, and is left as unread."
        )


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
    _BEGUN[0] = time.monotonic()
    signal.setitimer(signal.ITIMER_REAL, how_long(size))
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
        _BEGUN[0] = None
