# SPDX-License-Identifier: GPL-3.0-or-later
"""One item that fails doesn't take the others with it: a list or a pass over many gives each
item to alone(), which stands in for the one that raised and goes on. An error that is about
everything (the disk, the curator's own records, a service or the folder that is away) goes on
up, as it would fail every item the same."""

from __future__ import annotations

import logging
import threading
import traceback
from collections.abc import Awaitable, Callable
from pathlib import Path

from .logs import parts_of
from .trouble import trouble


class Said(Exception):
    """An error whose message is words for the user: a job's unit or a request that fails with
    it says it as it is, with no name of an exception before it."""


# How many different faults are remembered as told; past that, all are told again.
KEPT = 256
_PACKAGE = Path(__file__).resolve().parent
_told: set[tuple[str, str, tuple[str, ...]]] = set()
_lock = threading.Lock()


def _place(error: BaseException) -> str:
    """The last line of the error's traceback that is in our package: file, function and line."""
    where = "?"
    for frame in traceback.extract_tb(error.__traceback__):
        if Path(frame.filename).resolve().is_relative_to(_PACKAGE):
            where = f"{Path(frame.filename).name}:{frame.name}:{frame.lineno}"
    return where


def _first(error: BaseException, said: str, names: tuple[object, ...]) -> bool:
    """Whether this fault, of this place for these names, is met for the first time."""
    key = (_place(error), said, tuple(str(n) for n in names))
    with _lock:
        if key in _told:
            return False
        if len(_told) >= KEPT:
            _told.clear()
        _told.add(key)
    return True


def _held[T](
    error: Exception,
    other: Callable[[Exception], T],
    log: logging.Logger,
    said: str,
    names: tuple[object, ...],
) -> T:
    """What alone and aalone do with an error: on up where it is about everything, else told
    and stood in for."""
    from .jobs import Away  # jobs may itself use alone

    if isinstance(error, Away) or trouble(error) is not None:
        raise error
    # Numbers may be read in the log; what names an album or a folder never is (logs.py).
    numbers = ", ".join(str(n) for n in names if isinstance(n, int)) or "-"
    blank = {"names": [p for n in names if not isinstance(n, int) for p in parts_of(str(n))]}
    if _first(error, said, names):
        log.error("%s (%s)", said, numbers, exc_info=error, extra=blank)
    else:
        log.debug("%s (%s) again", said, numbers, exc_info=error, extra=blank)
    return other(error)


def alone[T](
    work: Callable[[], T],
    other: Callable[[Exception], T],
    log: logging.Logger,
    said: str,
    *names: object,
) -> T:
    """work(), or other(error) if it raises an Exception. The first time the same fault of one
    place comes for the same said and names it is logged with its traceback, after that only
    at debug, so that a list asked for every ten seconds doesn't fill the log. names: numbers
    are written there; a folder's or an artist's name isn't, and is blanked in the error too."""
    try:
        return work()
    except MemoryError:
        raise
    except Exception as error:
        return _held(error, other, log, said, names)


async def aalone[T](
    work: Callable[[], Awaitable[T]],
    other: Callable[[Exception], T],
    log: logging.Logger,
    said: str,
    *names: object,
) -> T:
    """alone for work that waits: one round or one item of a task that runs for long."""
    try:
        return await work()
    except MemoryError:
        raise
    except Exception as error:
        return _held(error, other, log, said, names)
