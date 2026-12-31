# SPDX-License-Identifier: GPL-3.0-or-later
"""What no album is to blame for, and each would fail by: a full disk, or the curator's own
records that can't be read or written. A job that meets it pauses and says why, rather than
fail thousands of albums one after another or start over without end."""

from __future__ import annotations

import errno
import sqlite3
from typing import Any

# SQLite's result codes for the file and the disk, not for what was asked of it: busy, locked,
# no memory, read-only, I/O, corrupt, full, can't open, protocol, not a database.
_RECORDS = frozenset({5, 6, 7, 8, 10, 11, 13, 14, 15, 26})
NO_ROOM = "there is no room left on the disk"
_FULL = ("[Errno 28]", "[Errno 122]", NO_ROOM)
# The library's disk or share is mounted to be read, not written to.
READ_ONLY = "the library’s folder is read-only. Check how its disk or share is mounted, then resume"
_SHUT = ("[Errno 30]", READ_ONLY)
# What a worker is told where the service couldn't keep what it handed over, before why.
UNKEPT = "The curator couldn’t keep what Undo needs: "


class Trouble(Exception):
    """Raised with the reason in words: the job pauses, and the unit it was on is taken up
    again."""


def trouble(error: BaseException) -> str | None:
    """What of the disk or of the curator's own records an error tells, in words."""
    if isinstance(error, Trouble):
        return str(error)
    if isinstance(error, sqlite3.DatabaseError):
        code = getattr(error, "sqlite_errorcode", None)
        ours = isinstance(error, sqlite3.OperationalError) if code is None else False
        if not (ours or (code or 0) & 0xFF in _RECORDS):
            return None
        if "full" in str(error):
            return "there is no room left on the disk for the curator’s own records"
        return f"the curator’s own records can’t be read or written now ({error})"
    if isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT):
        return NO_ROOM
    if isinstance(error, OSError) and error.errno == errno.EROFS:
        return READ_ONLY
    return None


def troubled(detail: Any) -> str | None:
    """The same, from what a worker says of a unit: one that failed, or was put back, by it."""
    said: list[Any] = [detail] if isinstance(detail, str) else []
    if isinstance(detail, dict):
        failed = detail.get("state") in ("failed", "refused")
        if failed and detail.get("code") == "room":
            return NO_ROOM
        if failed and detail.get("code") == "readonly":
            return READ_ONLY
        said = [detail.get("reason")] if failed else []
        # What an Undo couldn't put back.
        put_back = [r for r in detail.get("results") or [] if isinstance(r, dict)]
        said += [r.get("note") for r in put_back if r.get("outcome") != "undone"]
    for text in (str(t) for t in said if t):
        if UNKEPT in text:
            return text.split(UNKEPT, 1)[1].split(". ", 1)[0].rstrip(".")
        if any(mark in text for mark in _FULL):
            return NO_ROOM
        if any(mark in text for mark in _SHUT):
            return READ_ONLY
    return None
