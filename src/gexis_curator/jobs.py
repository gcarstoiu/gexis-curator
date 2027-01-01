# SPDX-License-Identifier: GPL-3.0-or-later
"""The job queue (the wiki's Architecture page, section 2; Phase 3, criterion 5).

A job is one run over one library, split into units of one album. Jobs and
units live in the database, and a unit's result is saved as soon as it
finishes, so a job stopped by a restart carries on from its next unfinished
unit. One scheduler hands each library's worker one unit at a time; libraries
run side by side. Pausing stops the handing out; the unit in progress finishes.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import errno
import json
import logging
import multiprocessing
import os
import re
import sqlite3
import threading
import time
from collections import Counter
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Collection,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

from aiohttp import web

from . import job_names, worker
from .alone import Said, aalone, alone
from .answers import worked_out
from .body import NO_JOB, read_json, refuse
from .db import relaxed, whole
from .limits import Limiter
from .limits import named as service_name
from .listing import Unlisted
from .logs import new_ref, parts_of
from .slots import SlotServer
from .trouble import Trouble, trouble, troubled
from .worker import MORE

log = logging.getLogger(__name__)

# What each kind of job runs for one unit, as 'module:function' (see worker.py).
KINDS: Mapping[str, str] = {
    # Phase 4: read a folder's new or changed files; then run the health report's checks.
    "scan": "gexis_curator.scan:read_folder",
    # What a check does before its first unit: the library's folders, listed.
    "listing": "gexis_curator.scan:list_library",
    "report": "gexis_curator.checks:report",
    # Phase 5: match an album; look up the release the user chose for it.
    "match": "gexis_curator.matching:match_album",
    "pick": "gexis_curator.matching:pick",
    # Decision 0102: the albums that fit names the user types, an album's editions against a
    # folder's files, and who its sound says it is by; asked by the sheet, outside any job.
    "find": "gexis_curator.finding:search",
    "editions": "gexis_curator.finding:editions",
    "heard": "gexis_curator.finding:heard",
    # Decision 0128: a song by the names the user types, what it is from, and the tags of the
    # editions chosen for a folder of loose tracks; asked by its sheet, outside any job.
    "songs": "gexis_curator.songs:search",
    "song": "gexis_curator.songs:known_as",
    "song-tags": "gexis_curator.songs:tags",
    "versions": "gexis_curator.songs:versions",
    # Phase 6: write an album's chosen changes; put an album back from its undo record.
    "apply": "gexis_curator.applying:apply_album",
    "undo": "gexis_curator.applying:undo_album",
    # Phase 12: work out an album's changes edited by hand, from its files.
    "edit": "gexis_curator.editing:edit_album",
    # Phase 15: an album artist's picture, background and biography.
    "artists": "gexis_curator.artists:look_up",
    "artist-files": "gexis_curator.artists:artist_files",
    "album-artist": "gexis_curator.artists:album_files",
    # Phase 10: a message, through one notifier; a unit outside any job (Scheduler.call).
    "notify": "gexis_curator.notify:send_unit",
    # Phase 16: an album's tempo, key, moods and styles; MTG's models, downloaded.
    "sound": "gexis_curator.analysis:analyse_album",
    "models": "gexis_curator.analysis:download_models",
    # Phase 17: an album's lyrics, from LRCLIB.
    "lyrics": "gexis_curator.lyrics:look_up",
    # Decision 0131: what the release an album's files name says now.
    "release-tags": "gexis_curator.releases:look_up",
    # Decision 0087: one copy of a release that is there twice, deleted from the disk.
    "delete-copies": "gexis_curator.deleting:delete_copy",
    # Decision 0113: an album's files played from beginning to end; nothing is written.
    "health": "gexis_curator.plays:play_album",
    # Decision 0105: what is wrong with the files that don't play; outside any job.
    "unread": "gexis_curator.unread:look",
}

# Why albums weren't written, by the word a worker gives (applying._code), as the end of a
# job's entry in the log says it after how many.
WHY = {
    "there": "in the library already",
    "changed": "changed since identified",
    "gone": "with a file gone",
    "names": "whose names clash",
    "name": "with a name beside its tracks that can't be read",
    "file": "with a file that can't be written",
    "disk": "the disk failed for",
    "room": "there was no room for",
    "readonly": "the library’s folder was read-only for",
    "service": "a service didn't answer for",
    "busy": "held by another job",
    "stopped": "the system stopped the curator at",
    "other": "for another reason",
}

RUNNABLE = ("queued", "running")
# How many of the jobs that ended the screens are sent.
RECENT = 200
# How many of what the user started within a day are sent besides, at the most.
SINCE_ASKED = 60
STOPPED = "The worker stopped."
# How often a unit is done once more by another worker where the system stopped the first, which
# it does to one that takes too much memory; and what a unit given up on after that says, of what
# it was on.
ONCE_MORE = 2
GIVEN_UP = (
    "The system stopped the curator three times while it was on this {}, as it does where memory"
    " runs out."
)
# Kinds whose results are only read again if a power cut loses them (db.relaxed): a folder
# identified is identified again.
READING = frozenset({"scan", "match"})
# Kinds that take several folders at once, each in a worker of its own, how many, and from how
# many folders left. Nearly all of their time is waiting. A check waits for the disk: on
# George's server 16 ms for a file that takes half of one to read, 17 minutes for 4,049
# albums, a folder at a time (his log of 24 December 2026). Identifying waits for the disk
# and for each service in turn, 10 s a folder there, so that no service was kept busy; the
# limiter keeps every service's pace whatever the number (decision 0098). A few folders
# aren't worth starting workers for.
SEVERAL = READING | {"match"}
ABREAST = 4
MANY = 24
# How long a worker that answers what the user asks stays for the next: beets takes a second
# or two to start, and a search by hand asks several times in a row (decision 0102).
STAYS = 60.0
# How long a worker asked to stop has for what it is on, such as a file it is writing (seconds).
GRACE = 2.0
# The subject of a unit about the whole library: no album's folder, relative to it, is this.
WHOLE = "/"
# How many rows of a long list a worker is sent at once.
PIECE = 200
# How many of a job's units are added at a time, between which the screens are answered.
STEP = 1000
_CLASS = re.compile(r"[A-Z][A-Za-z]*: ")
# urllib3's words for a host that didn't answer at all.
_UNREACHABLE = re.compile(r"HTTPS?ConnectionPool\(host='([^']+)'.*(Max retries exceeded|timed out)")


# What a copied album's result says went with it, by its place in the result.
_CARRIED = {
    "tracks": "written",
    "covers": "with.covers",
    "scans": "with.scans",
    "lyrics": "with.lyrics",
    "artist": "with.artist",
    "other": "with.other",
    "bytes": "took.bytes",
    "read": "took.read",
    "disk": "took.disk",
    "small": "took.small",
    "whole": "took.whole",
    "whole_time": "took.whole_time",
    "owners": "owners",
}


def _took(carried: Mapping[str, float]) -> str:
    """What copying took, for the end of a job's entry: how much, and how long it read and
    waited for the disk, of which the longer is what a faster disk would shorten."""
    if carried.get("bytes"):
        return (
            f"; {carried['bytes'] / 1e9:,.1f} GB in {carried['tracks']:,.0f} tracks:"
            f" {carried['read'] / 60:,.0f} min reading, {carried['disk'] / 60:,.0f} min until the"
            " disk had it, both at once"
        )
    small, whole = carried.get("small") or 0, carried.get("whole") or 0
    if not small and not whole:
        return ""
    # What an action wrote, and what it waited for (decision 0110): the next log says where
    # its time went, on the disks it runs on.
    parts = []
    if small:
        parts.append(
            f"{small:,.0f} files changed where they are ({carried['read']:,.0f} s reading,"
            f" {carried['disk']:,.0f} s until the disk had them)"
        )
    if whole:
        parts.append(f"{whole:,.0f} written whole ({carried['whole_time']:,.0f} s)")
    if owners := carried.get("owners"):
        parts.append(f"{owners:,.0f} of another user's are the curator's now")
    return "; " + ", ".join(parts)


class Away(Exception):
    """The library's folder isn't there (away.py): what a unit came to says nothing of its
    album, and it is taken up again once the folder is back."""


class Taken(Away):
    """Another job has an album that is to be undone before a unit's own: the unit is taken up
    again once that is let go of. Waited for with its own albums held, two such units could wait
    for each other for ever."""


class Silent(Away):
    """A service the job needs doesn't answer: what its unit came to says nothing of its album,
    and it is asked again after a wait."""


@dataclass(frozen=True)
class Unanswered:
    """A job waiting for a service that doesn't answer: what it says, how many times it asked
    again, and when it asks next (the scheduler's clock)."""

    says: str
    tries: int
    until: float


def _in_words(error: Exception) -> str:
    """Why a unit couldn't be begun or followed, for its report."""
    if isinstance(error, Said):
        return str(error)
    if isinstance(error, FileNotFoundError):
        return "a file it needs isn’t there any more"
    if isinstance(error, OSError) and error.strerror:
        return f"the disk gave an error ({error.strerror})"
    return f"{type(error).__name__}: {error}"


def _unkept(job: Mapping[str, Any], ref: str) -> str:
    """What a unit says whose result the curator made an error keeping (ref, as in the log):
    where files may have been written or put back, that they may have been changed."""
    if job["kind"] in ("apply", "undo"):
        return (
            f"The curator made an error keeping what came of it ({ref}). Its files may have been "
            "changed; look at them before trying again."
        )
    return f"The curator made an error with it ({ref}); its files are as they were."


# What a unit that stopped on the disk's refusal says: "[Errno 13] Permission denied: '<path>'",
# with the name of the exception before it where the jobs didn't strip it.
_DISK_SAID = re.compile(r"^(?:\w+Error: )?\[Errno (\d+)\] ([^:]*)(?:: '(.*)')?$")


def vanished(text: str) -> bool:
    """Whether a unit stopped because a file it was about isn't there any more: no fault of the
    user's, and no address or path for a screen."""
    found = _DISK_SAID.match(text)
    return found is not None and int(found.group(1)) == errno.ENOENT


def disk_said(text: str) -> tuple[str, str] | None:
    """What the disk refused, in words, and its code, for a unit that stopped on it: the
    file or folder it was about, by its name, and what the disk said of it."""
    found = _DISK_SAID.match(text)
    if found is None:
        return None
    number, said, path = int(found.group(1)), found.group(2).strip(), found.group(3)
    leaf = (path or "").replace("\\", "/").rstrip("/").rpartition("/")[2]
    if number in (errno.EACCES, errno.EPERM):
        words = "the disk doesn’t let the curator in"
    elif number in (errno.ENOSPC, errno.EDQUOT):
        words = "there is no room left on the disk"
    elif number == errno.EROFS:
        words = "the folder is read-only"
    elif number == errno.ENOENT:
        words = "it isn’t there any more"
    else:
        words = f"the disk gave an error ({said})"
    code = "room" if number in (errno.ENOSPC, errno.EDQUOT) else "disk"
    return (f"{leaf}: {words}" if leaf else f"{words[0].upper()}{words[1:]}"), code


def plain(error: str) -> str:
    """A unit's failure as the screens show it: without the names of the exceptions it
    passed through ("Failed: TokenMissing: Discogs needs…"), and a host that didn't
    answer named by its service. The log keeps the original."""
    while _CLASS.match(error):
        error = error.split(": ", 1)[1]
    if found := _UNREACHABLE.search(error):
        return f"{service_name(found.group(1))} couldn’t be reached."
    if said := disk_said(error):
        return said[0]
    return error


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _quiet(_library: int | None = None) -> None:
    """A store's change, told to no one: until the service wires it (events.py)."""


class Jobs:
    """The jobs and their units, in the database."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        # Told of every job queued, changing state or finishing a unit (events.py).
        self.changed: Callable[[int | None], None] = _quiet
        # Finished jobs as they are shown: they change no more, and the screens ask for
        # every job each time one moves on.
        self._ended: dict[int, dict[str, Any]] = {}
        # Which albums an Undo that undoes later writes too comes to before a job added to a
        # queue now, or is on (ApplyService.under_an_undo); set by that.
        self.undone_first: Callable[
            [int, str, Mapping[tuple[str, str], int], Collection[str]], set[str]
        ] = lambda *_: set()
        # Each library's first check, once it finished, and how many jobs ever ended (facts).
        self._loaded: dict[str, dict[str, Any]] = {}
        self._counted: dict[str, int] | None = None

    def add(
        self, library: str, kind: str, subjects: list[str], params: Mapping[str, Any] | None = None
    ) -> int:
        with whole(self.conn):
            cursor = self.conn.execute(
                "INSERT INTO jobs (library, kind, state, params, created)"
                " VALUES (?, ?, 'queued', ?, ?)",
                (library, kind, json.dumps(params or {}), _now()),
            )
            job = int(cursor.lastrowid or 0)
            self.conn.executemany(
                "INSERT INTO units (job_id, seq, subject, state) VALUES (?, ?, ?, 'pending')",
                [(job, seq, subject) for seq, subject in enumerate(subjects)],
            )
        self.changed(None)
        return job

    def append(self, job: int, subjects: list[str]) -> int:
        """More units for a job that hasn't ended: those it doesn't hold pending already.
        A paced job's lanes, or the next unit of any other, take them up."""
        pending = {
            str(row[0])
            for row in self.conn.execute(
                "SELECT subject FROM units WHERE job_id = ? AND state = 'pending'", (job,)
            )
        }
        last = self.conn.execute(
            "SELECT COALESCE(MAX(seq), -1) FROM units WHERE job_id = ?", (job,)
        ).fetchone()[0]
        new = [s for s in dict.fromkeys(subjects) if s not in pending]
        self.conn.executemany(
            "INSERT INTO units (job_id, seq, subject, state) VALUES (?, ?, ?, 'pending')",
            [(job, last + 1 + i, s) for i, s in enumerate(new)],
        )
        if new:
            self.changed(None)
        return len(new)

    async def listed(self, job: int, subjects: list[str]) -> None:
        """What a check found to read: its units, in place of any that a listing cut short
        left; after the last of them it is no longer being listed. A few at a time, so that
        the screens are answered between them."""
        with relaxed(self.conn):
            self.conn.execute("DELETE FROM units WHERE job_id = ?", (job,))
        for at in range(0, len(subjects), STEP):
            with relaxed(self.conn), whole(self.conn):
                self.conn.executemany(
                    "INSERT INTO units (job_id, seq, subject, state) VALUES (?, ?, ?, 'pending')",
                    [(job, at + i, s) for i, s in enumerate(subjects[at : at + STEP])],
                )
            await asyncio.sleep(0)
        self.conn.execute(
            "UPDATE jobs SET params = json_remove(params, '$.listing') WHERE id = ?", (job,)
        )
        self.changed(None)

    def unlisted(self, job: int, error: str) -> None:
        """A check whose library couldn't be listed: one unit for the whole of it, failed."""
        self.conn.execute("DELETE FROM units WHERE job_id = ?", (job,))
        self.conn.execute(
            "INSERT INTO units (job_id, seq, subject, state, error, finished)"
            " VALUES (?, 0, ?, 'failed', ?, ?)",
            (job, WHOLE, error, _now()),
        )
        self.conn.execute(
            "UPDATE jobs SET params = json_remove(params, '$.listing') WHERE id = ?", (job,)
        )
        self.changed(None)

    def get(self, job: int) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT id, library, kind, state, params, created, started, finished FROM jobs"
            " WHERE id = ?",
            (job,),
        ).fetchone()
        return self._shown(row) if row else None

    def all(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, library, kind, state, params, created, started, finished FROM jobs"
            " ORDER BY id DESC"
        ).fetchall()
        return [self._shown(row) for row in rows]

    def shown(self) -> list[dict[str, Any]]:
        """The jobs the screens show or go by, the newest first: what runs, waits or is
        paused, with the job each followed from; those that ended last (RECENT); each
        library's newest check with its report; and the last run of each of Library's actions
        that ended within a day. All that ever ran were sent, once a second."""
        run = self.conn.execute
        wanted: dict[int, tuple[Any, ...]] = {}

        def take(where: str, *of: Any) -> list[tuple[Any, ...]]:
            rows = run(
                "SELECT id, library, kind, state, params, created, started, finished FROM jobs"  # noqa: S608
                f" WHERE {where}",
                of,
            ).fetchall()
            wanted.update({int(row[0]): row for row in rows})
            return rows

        live = take("state IN ('queued', 'running', 'paused')")
        numbers = {
            int(row[0])
            for row in run(
                "SELECT id FROM (SELECT id FROM jobs WHERE state = 'finished'"
                " ORDER BY finished DESC, id DESC LIMIT ?) UNION ALL"
                # When a job was cancelled isn't kept.
                " SELECT id FROM (SELECT id FROM jobs WHERE state = 'cancelled'"
                " ORDER BY id DESC LIMIT ?)",
                (RECENT, RECENT // 4),
            )
        }
        for (queue,) in run("SELECT CAST(id AS TEXT) FROM libraries").fetchall():
            newest = "SELECT MAX(id) FROM jobs WHERE library = ? AND kind = ?"
            (scan,), (report,) = (
                run(newest, (queue, kind)).fetchone() for kind in ("scan", "report")
            )
            numbers |= {int(n) for n in (scan, report) if n is not None}
        day = datetime.now(UTC) - timedelta(days=1)
        # What the user started, within a day, however many jobs came after it: a refresh that is
        # undone asks for a job of its own for many of its albums. Not the look-up of a release
        # picked for one album: with a few thousand of these it was a megabyte, twice a second.
        numbers |= {
            int(row[0])
            for row in run(
                "SELECT id FROM jobs WHERE state = 'finished' AND library LIKE '%:you'"
                " AND kind != 'pick' AND finished > ? ORDER BY id DESC LIMIT ?",
                (day.isoformat(timespec="seconds"), SINCE_ASKED),
            )
        }
        for (number,) in run(
            "SELECT MAX(id) FROM jobs WHERE state = 'finished' AND finished > ?"
            " AND (kind IN ('artists', 'health') OR json_extract(params, '$.find') IS NOT NULL)"
            " AND json_extract(params, '$.now') IS NULL GROUP BY library",
            (day.isoformat(timespec="seconds"),),
        ):
            numbers.add(int(number))
        for row in live:
            up: Any = row
            for _ in range(6):
                params = json.loads(up[4])
                before = params.get("group") or params.get("after")
                if before is None or int(before) in wanted:
                    break
                up = next(iter(take("id = ?", int(before))), None)
                if up is None:
                    break
        take("id IN (SELECT value FROM json_each(?))", json.dumps(sorted(numbers - wanted.keys())))
        return [self._shown(wanted[number]) for number in sorted(wanted, reverse=True)]

    def facts(self) -> dict[str, Any]:
        """What the screens go by of the jobs they aren't sent: each library's first check, by
        which it was loaded; and how many jobs ended, by which they read again what those
        changed."""
        for (queue,) in self.conn.execute("SELECT CAST(id AS TEXT) FROM libraries").fetchall():
            if queue in self._loaded:
                continue
            number, at = self.conn.execute(
                "SELECT MIN(id), MIN(finished) FROM jobs WHERE library = ? AND kind = 'scan'"
                " AND state = 'finished'",
                (queue,),
            ).fetchone()
            if number is not None:
                self._loaded[queue] = {"id": int(number), "finished": str(at)}
        if self._counted is None:
            self._counted = {"finished": 0, "cancelled": 0, "covers": 0, "artists": 0}
            for state, kind, cover, count in self.conn.execute(
                "SELECT state, kind, json_extract(params, '$.cover_only') IS NOT NULL, COUNT(*)"
                " FROM jobs WHERE state IN ('finished', 'cancelled') GROUP BY 1, 2, 3"
            ):
                self._count(state, kind, cover, count)
        return {"loaded": self._loaded, "ended": self._counted}

    def _count(self, state: str, kind: str, cover: bool, count: int) -> None:
        assert self._counted is not None
        self._counted[state] += count
        if cover and state == "finished":
            self._counted["covers"] += count
        if kind in ("artists", "artist-files", "album-artist"):
            self._counted["artists"] += count

    def pending_subjects(self, queues: Sequence[str]) -> dict[str, list[str]]:
        """What still waits to be done to each subject on these queues: the kinds of the
        jobs whose unit for it hasn't finished, Library's actions by their names (0066)."""
        if not queues:
            return {}
        marks = ", ".join("?" * len(queues))
        rows = self.conn.execute(
            "SELECT u.subject, COALESCE(json_extract(j.params, '$.find'), j.kind)"  # noqa: S608
            " FROM units u JOIN jobs j ON j.id = u.job_id"
            f" WHERE j.library IN ({marks}) AND j.state IN ('queued', 'running', 'paused')"
            " AND u.state = 'pending' ORDER BY j.id",
            tuple(queues),
        ).fetchall()
        out: dict[str, list[str]] = {}
        for subject, kind in rows:
            kinds = out.setdefault(str(subject), [])
            if kind not in kinds:
                kinds.append(str(kind))
        return out

    def coming(self, library: int) -> dict[str, list[str]]:
        """The albums that Library's actions under way have yet to do, by which (0107)."""
        out: dict[str, list[str]] = {}
        for folder, action in self.conn.execute(
            "SELECT DISTINCT u.subject, json_extract(j.params, '$.find') FROM jobs j JOIN units u"
            " ON u.job_id = j.id WHERE j.state IN ('queued', 'running', 'paused')"
            " AND j.kind = 'apply' AND json_extract(j.params, '$.find') IS NOT NULL"
            " AND json_extract(j.params, '$.library') = ? AND u.state = 'pending'",
            (library,),
        ).fetchall():
            out.setdefault(str(folder), []).append(str(action))
        return out

    def renamed_by_undo(
        self, library: int, queue: str, on: Mapping[tuple[str, str], int]
    ) -> set[str]:
        """The albums of a library that an Undo gives another folder, or other names in it,
        before a job that is added to this queue now comes to them: one that goes before it there,
        or one that is on them (on: by library and folder). By the folders they have and go back
        to. What came later and goes too: undone_first."""
        rows = self.conn.execute(
            "SELECT j.id, j.library, u.subject, COALESCE(json_extract(o.result, '$.to'), u.subject)"
            " FROM jobs j JOIN units u ON u.job_id = j.id JOIN units o"
            " ON o.job_id = json_extract(j.params, '$.of') AND o.subject = u.subject"
            " WHERE j.kind = 'undo' AND j.state IN ('queued', 'running', 'paused')"
            " AND u.state = 'pending' AND (json_extract(j.params, '$.library') = ?"
            " OR json_extract(o.result, '$.into') = ?) AND (json_extract(o.result, '$.renamed') > 0"
            " OR json_extract(o.result, '$.to') != u.subject"
            " OR json_extract(o.result, '$.into') IS NOT NULL)",
            (library, library),
        ).fetchall()
        at = {(job, folder) for (_, folder), job in on.items()}
        return {
            str(folder)
            for job, before, *names in rows
            if before == queue or any((job, name) in at for name in names)
            for folder in names
        }

    def under_way(self, queue: str, kind: str, subject: str) -> int | None:
        """The job of a kind on a queue that still has this subject to do."""
        row = self.conn.execute(
            "SELECT j.id FROM jobs j JOIN units u ON u.job_id = j.id WHERE j.library = ?"
            " AND j.kind = ? AND j.state IN ('queued', 'running', 'paused') AND u.subject = ?"
            " AND u.state = 'pending' ORDER BY j.id DESC LIMIT 1",
            (queue, kind, subject),
        ).fetchone()
        return int(row[0]) if row else None

    def unfinished(self) -> list[dict[str, Any]]:
        """Every job that runs, waits to, or is paused, as it is shown."""
        rows = self.conn.execute(
            "SELECT id, library, kind, state, params, created, started, finished FROM jobs"
            " WHERE state IN ('queued', 'running', 'paused') ORDER BY id"
        ).fetchall()
        return [self._shown(row) for row in rows]

    def check_behind(self, queue: str, under_way: Iterable[int]) -> dict[str, Any] | None:
        """The next check of a library, or its report, on this queue that isn't under way: it
        waits there, or ran ahead of the job before it as the service stopped."""
        row = self.conn.execute(
            "SELECT id, library, kind, state, params, created, started, finished FROM jobs"
            " WHERE state IN ('queued', 'running') AND +library = ? AND (+kind = 'report' OR"
            " +kind = 'scan' AND json_extract(params, '$.listing'))"
            " AND id NOT IN (SELECT value FROM json_each(?)) ORDER BY id LIMIT 1",
            (queue, json.dumps(sorted(under_way))),
        ).fetchone()
        return self._shown(row) if row else None

    def alive(self) -> set[int]:
        """The jobs that run, wait to, or are paused."""
        return {
            int(row[0])
            for row in self.conn.execute(
                "SELECT id FROM jobs WHERE state IN ('queued', 'running', 'paused')"
            )
        }

    def cancelled(self) -> set[int]:
        rows = self.conn.execute("SELECT id FROM jobs WHERE state = 'cancelled'").fetchall()
        return {int(row[0]) for row in rows}

    def queue_of(self, job: int) -> str:
        row = self.conn.execute("SELECT library FROM jobs WHERE id = ?", (job,)).fetchone()
        return str(row[0]) if row else ""

    def half_done(self, job: Mapping[str, Any]) -> bool:
        """Whether a job was stopped at an album it had begun to write; or, one of Library's
        actions, had worked out, as that is written as it was found."""
        half = self.conn.execute(
            "SELECT EXISTS (SELECT 1 FROM undo WHERE job_id = ? AND state IN ('kept', 'written'))"
            " OR EXISTS (SELECT 1 FROM proposals WHERE library_id = ? AND state = 'applying'"
            " AND json_extract(detail, '$.held_by') = ?)",
            (job["id"], job["params"].get("library"), job["id"]),
        ).fetchone()
        return bool(half[0])

    def live_one(self, job: int) -> bool:
        """Whether a job runs, waits to, or is paused."""
        return self.state(job) in ("queued", "running", "paused")

    def newest(self, queue: str) -> int | None:
        """The newest job on a queue that was started, not one proposing held results."""
        row = self.conn.execute(
            "SELECT id FROM jobs WHERE library = ? AND json_extract(params, '$.held') IS NULL"
            " ORDER BY id DESC LIMIT 1",
            (queue,),
        ).fetchone()
        return int(row[0]) if row else None

    def latest(self, count: int) -> list[dict[str, Any]]:
        """The newest jobs, for the diagnostics' zip (decision 0061)."""
        rows = self.conn.execute(
            "SELECT id, library, kind, state, params, created, started, finished FROM jobs"
            " ORDER BY id DESC LIMIT ?",
            (count,),
        ).fetchall()
        return [self._shown(row) for row in rows]

    def failures(self, job: int, count: int = 200) -> list[tuple[str, str]]:
        """A job's failed units: each subject and why."""
        rows = self.conn.execute(
            "SELECT subject, COALESCE(error, '') FROM units WHERE job_id = ? AND state = 'failed'"
            " ORDER BY seq LIMIT ?",
            (job, count),
        ).fetchall()
        return [(str(subject), str(error)) for subject, error in rows]

    def pending(self, queue: str) -> list[tuple[str, str]]:
        """The kind and state of each job that waits, runs or is paused on one queue."""
        rows = self.conn.execute(
            "SELECT kind, state FROM jobs WHERE library = ?"
            " AND state IN ('queued', 'running', 'paused') ORDER BY id",
            (queue,),
        ).fetchall()
        return [(str(kind), str(state)) for kind, state in rows]

    def live(self) -> list[tuple[str, str, int]]:
        """How many jobs run, wait or are paused, by queue."""
        rows = self.conn.execute(
            "SELECT library, state, COUNT(*) FROM jobs"
            " WHERE state IN ('queued', 'running', 'paused') GROUP BY library, state"
        ).fetchall()
        return [(str(queue), str(state), int(n)) for queue, state, n in rows]

    def _shown(self, row: tuple[Any, ...]) -> dict[str, Any]:
        if row[3] != "finished":
            self._ended.pop(int(row[0]), None)
            return self._worked_out(row)
        kept = self._ended.get(int(row[0]))
        if kept is None:
            kept = self._ended[int(row[0])] = self._worked_out(row)
        # Its own to change, as the jobs list does: what is kept is never handed out.
        return copy.deepcopy(kept)

    def _worked_out(self, row: tuple[Any, ...]) -> dict[str, Any]:
        job = dict(
            zip(
                ("id", "library", "kind", "state", "params", "created", "started", "finished"),
                row,
                strict=True,
            )
        )
        job["params"] = json.loads(job["params"])
        if asked := job["params"].pop("undo_asked", None):
            # What the user pressed Undo on while it wasn't written yet.
            items = asked.get("items") or []
            said = "To be undone once it is written."
            if not asked.get("all"):
                said = (
                    "An album of it is to be undone once it is written."
                    if len(items) == 1
                    else f"{len(items)} albums of it are to be undone once they are written."
                )
            job["undoing"] = {
                "all": bool(asked.get("all")),
                "folders": [i["folder"] for i in items],
                "says": said,
            }
        counts = dict(
            self.conn.execute(
                "SELECT state, COUNT(*) FROM units WHERE job_id = ? GROUP BY state", (job["id"],)
            ).fetchall()
        )
        job["units"] = {
            "total": sum(counts.values()),
            "done": counts.get("done", 0),
            "failed": counts.get("failed", 0),
        }
        # What its finished units came to, by the state each result names: a match's
        # sure and review albums, an apply's applied ones (Home's latest changes).
        job["outcomes"] = dict(
            self.conn.execute(
                "SELECT json_extract(result, '$.state'), COUNT(*) FROM units"
                " WHERE job_id = ? AND state = 'done' AND json_type(result) = 'object'"
                " AND json_type(result, '$.state') = 'text' GROUP BY 1",
                (job["id"],),
            ).fetchall()
        )
        if job["params"].get("find") == "sort" and (came := self._came(job["id"])) is not None:
            job["came"] = came
        if job["kind"] == "scan":
            # How many files it found not to play, which loading a library counts (0113).
            job["wrong"] = self.conn.execute(
                "SELECT COALESCE(SUM(json_extract(result, '$.wrong')), 0) FROM units"
                " WHERE job_id = ? AND state = 'done'",
                (job["id"],),
            ).fetchone()[0]
        if job["params"].get("along") is not None:
            # How many later writes were undone with its albums, also where an album stayed.
            job["also"] = self.conn.execute(
                "SELECT COALESCE(SUM(json_array_length(result, '$.also')), 0) FROM units"
                " WHERE job_id = ? AND json_valid(result)",
                (job["id"],),
            ).fetchone()[0]
        # What it is called, the same wherever it is named (rc.21 findings).
        params = {**job["params"], "what": self.writes(job)}
        job["name"] = job_names.named(job["kind"], params, job["units"]["total"])
        return job

    def _came(self, job: int) -> dict[str, int] | None:
        """What a job that writes mixed folders came to, by the groups asked for of them and not
        by folder: albums that went whole or in part, of these in part, albums none of which
        went, and single songs that went. Of the units that have said so; None where none has,
        as one that an earlier version wrote."""
        rows = self.conn.execute(
            "SELECT json_extract(g.value, '$.kind') = 'songs', json_extract(g.value, '$.went'),"
            " json_extract(g.value, '$.asked'), COUNT(*)"
            " FROM units u, json_each(u.result, '$.groups') g"
            " WHERE u.job_id = ? AND u.state = 'done' AND json_type(u.result) = 'object'"
            " AND json_type(u.result, '$.groups') = 'array' GROUP BY 1, 2, 3",
            (job,),
        ).fetchall()
        if not rows:
            return None
        out = {"albums": 0, "part": 0, "not": 0, "songs": 0}
        for songs, went, asked, n in rows:
            if songs:
                out["songs"] += int(went) * int(n)
            elif went:
                out["albums"] += n
                out["part"] += n if went < asked else 0
            else:
                out["not"] += n
        return out

    def writes(self, job: Mapping[str, Any]) -> list[str]:
        """What an apply writes, or an undo puts back, by the action it came from. One
        queued before rc.22 kept no record: what its albums' results say, else what it
        was queued for."""
        params = job["params"]
        if job["kind"] == "undo" and "what" not in params:
            row = self.conn.execute(
                "SELECT id, kind, params FROM jobs WHERE id = ?", (params.get("of"),)
            ).fetchone()
            if row is None or row[1] != "apply":
                return []
            return self.writes({"id": row[0], "kind": row[1], "params": json.loads(row[2])})
        if job["kind"] not in ("apply", "undo"):
            return []
        if params.get("what"):
            return [str(w) for w in params["what"]]
        if params.get("cover_only"):
            return ["covers"]
        if params.get("tags_only") or params.get("after") is not None:
            return ["identify"]
        rows = self.conn.execute(
            "SELECT DISTINCT json_extract(result, '$.what') FROM units WHERE job_id = ?"
            " AND state = 'done' AND json_type(result) = 'object'",
            (job["id"],),
        ).fetchall()
        return job_names.ordered(str(row[0]) for row in rows if row[0])

    def runnable(self) -> list[dict[str, Any]]:
        """For each library, its oldest job that is queued or running."""
        rows = self.conn.execute(
            "SELECT id, library, kind, state, params, created, started, finished FROM jobs"
            " WHERE state IN ('queued', 'running') ORDER BY id"
        ).fetchall()
        first: dict[str, dict[str, Any]] = {}
        for row in rows:
            if row[1] not in first:
                first[row[1]] = self._shown(row)
        return list(first.values())

    def next_unit(
        self, job: int, taken: set[int] | frozenset[int] = frozenset()
    ) -> tuple[int, str] | None:
        """The job's first pending unit, apart from those taken by other lanes."""
        rows = self.conn.execute(
            "SELECT seq, subject FROM units WHERE job_id = ? AND state = 'pending' ORDER BY seq"
            " LIMIT ?",
            (job, len(taken) + 1),
        ).fetchall()
        for seq, subject in rows:
            if int(seq) not in taken:
                return (int(seq), str(subject))
        return None

    def left_to_do(self, job: int) -> Iterator[tuple[int, str]]:
        """The job's pending units in order, read a few hundred at a time."""
        last = -1
        while rows := self.conn.execute(
            "SELECT seq, subject FROM units WHERE job_id = ? AND state = 'pending' AND seq > ?"
            " ORDER BY seq LIMIT 200",
            (job, last),
        ).fetchall():
            for seq, subject in rows:
                yield int(seq), str(subject)
            last = int(rows[-1][0])

    def unit_finished(self, job: int, seq: int, outcome: str, detail: Any) -> None:
        """Save a unit's result the moment it finishes (outcome 'done' or 'failed'). A failure
        its hooks made an answer of ("not applied", with why) is kept as that why: its text
        used to be the answer's own, braces and all (rc.29 findings)."""
        if isinstance(detail, dict) and outcome != "done":
            detail = detail.get("reason") or "no reason given"
        result, error = (json.dumps(detail), None) if outcome == "done" else (None, str(detail))
        if also := (first := self.kept_with(job, seq)).get("also"):
            # What was undone with an album stays told, whatever came of the album itself; and
            # what of that couldn't go back.
            told = dict(detail) if outcome == "done" and isinstance(detail, dict) else {}
            if notes := first.get("notes"):
                told["said"] = [*notes, *(told.get("said") or ())]
            result = json.dumps({**told, "also": also})
        self.conn.execute(
            "UPDATE units SET state = ?, result = ?, error = ?, finished = ?"
            " WHERE job_id = ? AND seq = ? AND state = 'pending'",
            (outcome, result, error, _now(), job, seq),
        )
        self.changed(None)

    def kept_with(self, job: int, seq: int) -> dict[str, Any]:
        """What is kept with a unit for as long as it isn't done, which holds over a stop. An
        Undo's: which later writes may be undone with its album (named), which were (also), what
        of those couldn't go back (notes), the one being undone (now), and whether the album's own
        turn came (began). Another's: the files
        being copied (making), and whether it was given up on and is being put back (given_up)."""
        row = self.conn.execute(
            "SELECT result FROM units WHERE job_id = ? AND seq = ? AND state = 'pending'"
            " AND result IS NOT NULL",
            (job, seq),
        ).fetchone()
        return dict(json.loads(row[0])) if row else {}

    def _keep_with(self, job: int, seq: int, kept: Mapping[str, Any]) -> None:
        self.conn.execute(
            "UPDATE units SET result = ? WHERE job_id = ? AND seq = ? AND state = 'pending'",
            (json.dumps(kept), job, seq),
        )

    def gives_up(self, job: int, seq: int) -> None:
        """An album isn't to be written any more: what was of it is being put back."""
        self._keep_with(job, seq, {**self.kept_with(job, seq), "given_up": True})

    def begins(self, job: int, seq: int, whether: bool = True) -> None:
        """A unit is about to do what it is for; or it only waits again."""
        kept = self.kept_with(job, seq)
        if bool(kept.get("began")) != whether:
            rest = {k: v for k, v in kept.items() if k != "began"}
            self._keep_with(job, seq, {**rest, "began": True} if whether else rest)

    def making(self, job: int, folder: str) -> list[list[str]] | None:
        """The files of an album that a job hasn't ended with were being copied, each its place
        and what it is of; None where none was noted."""
        row = self.conn.execute(
            "SELECT json_extract(result, '$.making') FROM units WHERE job_id = ? AND subject = ?"
            " AND state = 'pending' AND result IS NOT NULL",
            (job, folder),
        ).fetchone()
        return list(json.loads(row[0])) if row and row[0] else None

    def made(self, job: int, folder: str) -> None:
        """Nothing is left of what was being copied for an album."""
        self.conn.execute(
            "UPDATE units SET result = json_remove(result, '$.making') WHERE job_id = ?"
            " AND subject = ? AND state = 'pending' AND result IS NOT NULL",
            (job, folder),
        )

    def begins_first(self, job: int, seq: int, write: Mapping[str, Any]) -> None:
        """A later write is about to be undone for a unit."""
        self._keep_with(job, seq, {**self.kept_with(job, seq), "now": dict(write)})

    def went_first(
        self, job: int, seq: int, write: Mapping[str, Any], notes: Iterable[str] = ()
    ) -> None:
        """A later write was undone for a unit, all of it or in part: told once."""
        kept = self.kept_with(job, seq)
        kept.pop("now", None)
        kept["also"] = [*(w for w in kept.get("also") or [] if w != write), write]
        if notes:
            kept["notes"] = list(dict.fromkeys([*(kept.get("notes") or []), *notes]))
        self._keep_with(job, seq, kept)

    def may_go_first(self, job: int, named: Mapping[str, Sequence[Any]], along: int) -> None:
        """Which later writes may be undone with each album of an Undo that waits, by its folder,
        as the question before it named them; and the last record there was then. Of one asked
        for again, those named then as well."""
        with whole(self.conn):
            for seq, subject in self.left_to_do(job) if named else ():
                if new := named.get(subject):
                    kept = self.kept_with(job, seq)
                    old = kept.get("named") or []
                    both = [*old, *(w for w in new if w not in old)]
                    self._keep_with(job, seq, {**kept, "named": both})
            self.conn.execute(
                "UPDATE jobs SET params = json_set(params, '$.along',"
                " MAX(json_extract(params, '$.along'), ?)) WHERE id = ?",
                (along, job),
            )

    def along(self, job: int) -> int | None:
        """The last undo record there was as an Undo was asked for with what came later; None for
        one that leaves an album as it is where something was written to it since."""
        row = self.conn.execute(
            "SELECT json_extract(params, '$.along') FROM jobs WHERE id = ?", (job,)
        ).fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def undoing_first(self) -> set[int]:
        """The jobs whose writes an Undo that isn't done has undone with its albums, or is
        undoing."""
        return {
            int(write["job"])
            for (kept,) in self.conn.execute(
                "SELECT u.result FROM jobs j JOIN units u ON u.job_id = j.id WHERE"
                " j.kind = 'undo' AND j.state IN ('queued', 'running', 'paused')"
                " AND u.state = 'pending' AND u.result IS NOT NULL"
            ).fetchall()
            for said in (json.loads(kept),)
            for write in (*(said.get("also") or ()), *([said["now"]] if said.get("now") else ()))
        }

    def follow(self, library: int, old: str, new: str, by: int) -> None:
        """An album has another folder now: what waits to be done to it is done there (0107).
        by: the job that gave it that, whose own unit keeps the folder it began with."""
        self.conn.execute(
            "UPDATE units SET subject = ? WHERE subject = ? AND state = 'pending' AND job_id IN"
            " (SELECT id FROM jobs WHERE state IN ('queued', 'running', 'paused') AND"
            " (kind = 'health' OR kind = 'apply' AND json_extract(params, '$.find') IS NOT NULL)"
            " AND json_extract(params, '$.library') = ? AND id != ?)",
            (new, old, library, by),
        )
        # And the Undo of one album of a job's several, which names it by its folder.
        self.conn.execute(
            "UPDATE jobs SET params = json_set(params, '$.album.folder', ?) WHERE kind = 'undo'"
            " AND state IN ('queued', 'running', 'paused') AND id != ?"
            " AND json_extract(params, '$.album.library') = ?"
            " AND json_extract(params, '$.album.folder') = ?",
            (new, by, library, old),
        )

    def rehoused(self, job: int, old: str, new: str, to: str) -> None:
        """A finished job's album is known by another folder now, as a rename before it was
        taken back; and so it is to the Undos asked for of it that wait. By its old one (was) it
        is still found where that was named before."""
        self.conn.execute(
            "UPDATE units SET subject = ?, result = json_insert(json_insert(json_set(result,"
            " '$.from', ?, '$.to', ?), '$.was', json('[]')), '$.was[#]', ?)"
            " WHERE job_id = ? AND subject = ? AND json_type(result) = 'object'",
            (new, new, to, old, job, old),
        )
        self.conn.execute(
            "UPDATE units SET subject = ? WHERE subject = ? AND state = 'pending' AND job_id IN"
            " (SELECT id FROM jobs WHERE kind = 'undo' AND state IN ('queued', 'running',"
            " 'paused') AND json_extract(params, '$.of') = ?)",
            (new, old, job),
        )
        asked = self.undo_asked(job)
        if items := [i for i in asked.get("items") or [] if i["folder"] == old]:
            for item in items:
                item["folder"] = new
            self.keep_undo(job, asked)

    def units_named(self, job: int, folders: Collection[str]) -> dict[str, int]:
        """The units of these albums of a job's, which stay theirs whatever folder they get."""
        return {
            str(subject): int(seq)
            for subject, seq in self.conn.execute(
                "SELECT subject, seq FROM units WHERE job_id = ? AND subject IN"
                " (SELECT value FROM json_each(?))",
                (job, json.dumps(list(folders))),
            ).fetchall()
        }

    def now_called(self, job: int, units: Mapping[str, int]) -> dict[str, str]:
        """Those of a job's albums that have another folder than they were asked about by (by
        that: units_named), and which."""
        now = {
            int(seq): str(subject)
            for seq, subject in self.conn.execute(
                "SELECT seq, subject FROM units WHERE job_id = ? AND seq IN"
                " (SELECT value FROM json_each(?))",
                (job, json.dumps(list(units.values()))),
            ).fetchall()
        }
        return {f: now[n] for f, n in units.items() if now.get(n, f) != f}

    def called_since(self, job: int, folder: str) -> str:
        """The folder a job's album has now that had this one; or this one."""
        row = self.conn.execute(
            "SELECT subject FROM units WHERE job_id = ? AND json_type(result) = 'object' AND"
            " EXISTS (SELECT 1 FROM json_each(result, '$.was') w WHERE w.value = ?)"
            " ORDER BY seq LIMIT 1",
            (job, folder),
        ).fetchone()
        return str(row[0]) if row else folder

    def reopen(self, job: int, seq: int) -> None:
        """A unit that finished with its result kept for later is to be taken up again."""
        self.conn.execute(
            "UPDATE units SET state = 'pending', result = NULL, error = NULL, finished = NULL"
            " WHERE job_id = ? AND seq = ?",
            (job, seq),
        )
        self.changed(None)

    def kept_waiting(self, job: int) -> list[tuple[int, str]]:
        """A job's units whose results were kept, their albums busy or changed (state
        "waiting")."""
        rows = self.conn.execute(
            "SELECT seq, subject FROM units WHERE job_id = ? AND state = 'done'"
            " AND json_type(result) = 'object' AND json_extract(result, '$.state') = 'waiting'"
            " ORDER BY seq",
            (job,),
        ).fetchall()
        return [(int(seq), str(subject)) for seq, subject in rows]

    def count_requests(self, job: int, asked: Mapping[str, int]) -> None:
        """Add a unit's requests to its job's, per host."""
        self.conn.executemany(
            "INSERT INTO job_requests (job_id, host, requests) VALUES (?, ?, ?)"
            " ON CONFLICT (job_id, host) DO UPDATE SET requests = requests + excluded.requests",
            [(job, host, n) for host, n in asked.items() if n],
        )

    def requests(self, job: int) -> dict[str, int]:
        return dict(
            self.conn.execute(
                "SELECT host, requests FROM job_requests WHERE job_id = ? ORDER BY host", (job,)
            ).fetchall()
        )

    def recent(self, job: int, last: int = 20) -> float | None:
        """Seconds per unit over the job's last units to finish: its pace now, which a
        pause before them doesn't slow. Over more of them in a long job, whose units may
        take a moment each and whose estimate would leap about."""
        rows = self.conn.execute(
            "SELECT finished FROM units WHERE job_id = ? AND finished IS NOT NULL"
            " ORDER BY finished DESC LIMIT ?",
            (job, last),
        ).fetchall()
        if len(rows) < 2:
            return None
        newest = datetime.fromisoformat(rows[0][0])
        oldest = datetime.fromisoformat(rows[-1][0])
        return (newest - oldest).total_seconds() / (len(rows) - 1)

    def result(self, job: int, subject: str) -> Any:
        """One unit's result, by its subject, without reading the rest."""
        row = self.conn.execute(
            "SELECT result FROM units WHERE job_id = ? AND subject = ? ORDER BY seq DESC LIMIT 1",
            (job, subject),
        ).fetchone()
        return json.loads(row[0]) if row and row[0] is not None else None

    def afresh(self, jobs: Sequence[int]) -> set[int]:
        """Those of these jobs that are a refresh's (decision 0131)."""
        rows = self.conn.execute(
            "SELECT id FROM jobs WHERE id IN (SELECT value FROM json_each(?))"
            " AND json_extract(params, '$.refresh') IS NOT NULL",
            (json.dumps(list(jobs)),),
        ).fetchall()
        return {int(row[0]) for row in rows}

    def taken_back(self, job: int) -> set[str]:
        """The albums of a finished job that were put back since, wherever that was asked for:
        also those that went with the Undo of an earlier write, which says so itself (also),
        whatever became of that one's own album."""
        rows = self.conn.execute(
            "SELECT u.subject FROM jobs j JOIN units u ON u.job_id = j.id WHERE j.kind = 'undo'"
            " AND json_extract(j.params, '$.of') = ? AND u.state = 'done'"
            " AND json_extract(u.result, '$.state') IN ('undone', 'partly undone')"
            " UNION SELECT json_extract(w.value, '$.folder') FROM jobs j"
            " JOIN units u ON u.job_id = j.id JOIN json_each(CASE WHEN json_valid(u.result)"
            " THEN u.result END, '$.also') w WHERE j.kind = 'undo'"
            " AND json_extract(j.params, '$.along') IS NOT NULL"
            " AND json_extract(w.value, '$.job') = ?",
            (job, job),
        ).fetchall()
        return {str(row[0]) for row in rows}

    def deleted_as_copy(self, library: int, folder: str) -> tuple[str, str] | None:
        """The folder an album was deleted from as a copy, by Duplicates: the one that was kept,
        and when the deleting ended; None where it never was."""
        row = self.conn.execute(
            "SELECT d.keep, COALESCE(j.finished, d.created) FROM deletions d"
            " LEFT JOIN jobs j ON j.id = d.job_id WHERE d.library_id = ? AND d.folder = ?"
            " AND json_extract(d.result, '$.state') = 'deleted' ORDER BY d.id DESC LIMIT 1",
            (library, folder),
        ).fetchone()
        return (str(row[0]), str(row[1])) if row else None

    def renamed_since(self, library: int, job: int) -> dict[str, str]:
        """The folders albums of a library went to after a job, by those they had."""
        out: dict[str, str] = {}
        for old, new in self.conn.execute(
            "SELECT u.subject, json_extract(u.result, '$.to') AS new FROM units u JOIN jobs j"
            " ON j.id = u.job_id WHERE j.id > ? AND j.kind = 'apply'"
            " AND json_extract(j.params, '$.library') = ? AND json_type(u.result) = 'object'"
            " AND json_extract(u.result, '$.state') = 'applied' AND new IS NOT NULL"
            " AND new != u.subject ORDER BY j.id",
            (job, library),
        ).fetchall():
            out[str(old)] = str(new)
        return out

    def subjects(self, job: int) -> set[str]:
        """The albums a job is about, by their folders."""
        rows = self.conn.execute("SELECT subject FROM units WHERE job_id = ?", (job,))
        return {str(row[0]) for row in rows.fetchall()}

    def results(self, job: int) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT seq, subject, state, result, error FROM units WHERE job_id = ? ORDER BY seq",
            (job,),
        ).fetchall()
        return [
            {
                "seq": seq,
                "subject": subject,
                "state": state,
                "result": json.loads(result) if result is not None else None,
                "error": error,
            }
            for seq, subject, state, result, error in rows
        ]

    def failed_for(self, job: int, most: int = 3) -> list[tuple[str, int, str]]:
        """Why units failed, in words, the most frequent first; how many for each, and the
        subject of one of them."""
        rows = self.conn.execute(
            "SELECT error, COUNT(*), MIN(subject) FROM units WHERE job_id = ? AND state = 'failed'"
            " GROUP BY error ORDER BY 2 DESC, 1",
            (job,),
        )
        # Added up as they read: what each asked of a service that was away is another error.
        out: dict[str, tuple[int, str]] = {}
        for error, n, subject in rows:
            why = plain(str(error or "no reason given"))
            before, first = out.get(why, (0, str(subject)))
            out[why] = (before + int(n), first)
        ranked = sorted(out.items(), key=lambda one: (-one[1][0], one[0]))
        return [(why, n, subject) for why, (n, subject) in ranked[:most]]

    def whys(self, job: int) -> list[tuple[str, int]]:
        """Why its albums weren't written, by a word for each reason, the most first."""
        rows = self.conn.execute(
            "SELECT COALESCE(json_extract(result, '$.code'), 'other'), COUNT(*) FROM units"
            " WHERE job_id = ? AND json_extract(result, '$.state') IN ('not applied', 'not edited')"
            " GROUP BY 1 ORDER BY 2 DESC, 1",
            (job,),
        ).fetchall()
        return [(str(code), int(n)) for code, n in rows]

    def carried(self, job: int) -> dict[str, float]:
        """What a job's albums took with them, added up (decision 0104): tracks, and covers,
        scans, lyrics and the rest by kind; and what copying took."""
        return self._carried("job_id = ?", job)

    def carried_from(self, library: int) -> dict[str, float]:
        """What went with every album copied or moved out of a folder (carried)."""
        return self._carried(
            "job_id IN (SELECT id FROM jobs WHERE kind = 'apply' AND library IN (?, ?, ?)"
            " AND (json_extract(params, '$.copies') OR json_extract(params, '$.moves')))",
            str(library),
            f"{library}:you",
            f"{library}:copy",
        )

    def _carried(self, where: str, *of: Any) -> dict[str, float]:
        sums = ", ".join(
            f"COALESCE(SUM(json_extract(result, '$.{path}')), 0)" for path in _CARRIED.values()
        )
        row = self.conn.execute(
            f"SELECT COUNT(*), {sums},"  # noqa: S608
            " COALESCE(SUM(json_extract(result, '$.cover_of') = 'tracks'), 0)"
            f" FROM units WHERE {where} AND json_extract(result, '$.state') = 'applied'",
            of,
        ).fetchone()
        return dict(zip(("albums", *_CARRIED, "made"), row, strict=True))

    def stayed(self, library: int) -> dict[str, tuple[str, str, str]]:
        """Why each album asked to go into the library its folder is kept for (decision 0092)
        stayed, by what its last move or copy came to: in words, as a word (WHY), and the
        library's folder that was in the way, if one was."""
        out: dict[str, tuple[str, str, str]] = {}
        for folder, state, result, error in self.conn.execute(
            "SELECT u.subject, u.state, u.result, u.error FROM units u JOIN jobs j ON"
            " j.id = u.job_id WHERE j.library IN (?, ?, ?) AND j.kind IN ('edit', 'apply')"
            " AND json_extract(j.params, '$.place') IS NOT NULL"
            " AND u.state IN ('done', 'failed') ORDER BY j.id",
            (str(library), f"{library}:you", f"{library}:copy"),
        ):
            came = json.loads(result) if result else {}
            said = disk_said(str(error)) if state == "failed" else None
            why = (
                (said[0] if said else plain(str(error)))
                if state == "failed"
                else came.get("reason")
            )
            if why:
                code = said[1] if said else str(came.get("code") or "other")
                at = str(came.get("at") or "")
                out[str(folder)] = (str(why), code, at)
            else:
                out.pop(str(folder), None)
        return out

    def undo_asked(self, job: int) -> dict[str, Any]:
        """The Undos asked for while the job was under way, not begun yet: {"all": True} and
        {"items": [{"folder", "album"?}]}."""
        row = self.conn.execute(
            "SELECT json_extract(params, '$.undo_asked') FROM jobs WHERE id = ?", (job,)
        ).fetchone()
        asked = json.loads(row[0]) if row and row[0] else {}
        return dict(asked)

    def keep_undo(self, job: int, asked: Mapping[str, Any] | None) -> None:
        """What is asked of its Undo is kept with the job: that survives a restart."""
        if asked:
            self.conn.execute(
                "UPDATE jobs SET params = json_set(params, '$.undo_asked', json(?)) WHERE id = ?",
                (json.dumps(asked), job),
            )
        else:
            self.conn.execute(
                "UPDATE jobs SET params = json_remove(params, '$.undo_asked') WHERE id = ?",
                (job,),
            )
        self.changed(None)

    def undo_kept(self) -> list[int]:
        """The jobs an Undo was asked for while they were under way, not begun yet."""
        rows = self.conn.execute(
            "SELECT id FROM jobs WHERE json_type(params, '$.undo_asked') IS NOT NULL"
        ).fetchall()
        return [int(row[0]) for row in rows]

    def unit_of(self, job: int, subject: str) -> tuple[int, str] | None:
        """A job's unit for an album: its number and state."""
        row = self.conn.execute(
            "SELECT seq, state FROM units WHERE job_id = ? AND subject = ?", (job, subject)
        ).fetchone()
        return (int(row[0]), str(row[1])) if row else None

    def pause_for(self, job: int, why: str) -> None:
        """A job that can't go on now, and why: the user resumes it."""
        self.conn.execute(
            "UPDATE jobs SET state = 'paused', params = json_set(params, '$.why', ?) WHERE id = ?",
            (why, job),
        )
        self.changed(None)

    def set_state(self, job: int, state: str) -> None:
        now = _now()
        self.conn.execute(
            "UPDATE jobs SET state = ?, params = json_remove(params, '$.why'),"
            " started = CASE WHEN ? = 'running' THEN COALESCE(started, ?) ELSE started END,"
            " finished = CASE WHEN ? = 'finished' THEN ? ELSE finished END"
            " WHERE id = ?",
            (state, state, now, state, now, job),
        )
        if self._counted is not None and state in ("finished", "cancelled"):
            kind, cover = self.conn.execute(
                "SELECT kind, json_extract(params, '$.cover_only') IS NOT NULL FROM jobs"
                " WHERE id = ?",
                (job,),
            ).fetchone() or ("", False)
            self._count(state, str(kind), bool(cover), 1)
        self.changed(None)

    def state(self, job: int) -> str | None:
        row = self.conn.execute("SELECT state FROM jobs WHERE id = ?", (job,)).fetchone()
        return str(row[0]) if row else None


class Worker:
    """One library's worker process."""

    def __init__(
        self,
        kinds: Mapping[str, str],
        slots: SlotServer,
        urgent: bool = False,
        nice: int = 0,
        logs: Any = None,
        debug: bool = False,
    ) -> None:
        context = multiprocessing.get_context("spawn")
        self.conn, child = context.Pipe()
        self.nice = nice
        # Its log records go to the service's log through `logs` (decision 0061).
        self.process = context.Process(
            target=worker.main,
            args=(dict(kinds), child, slots.address, slots.authkey, urgent, nice, logs, debug),
            daemon=True,
        )
        self.process.start()
        child.close()
        # A thread of its own to wait in: the pages work in the common ones, and waited for
        # an album in work as soon as there were as many of those.
        self.waits = ThreadPoolExecutor(1, "worker")
        self.talking = threading.Lock()
        self.ending = threading.Lock()
        self.ended = False

    async def run(
        self, kind: str, subject: str, params: Mapping[str, Any]
    ) -> tuple[str, Any, dict[str, int]]:
        """The unit's outcome, its result or error, and its requests per host."""
        try:
            return await asyncio.get_running_loop().run_in_executor(
                self.waits, self._asked, kind, subject, dict(params)
            )
        except EOFError, OSError, RuntimeError:  # it has ended, or is told to
            return ("failed", STOPPED, {})

    def _asked(
        self, kind: str, subject: str, params: dict[str, Any]
    ) -> tuple[str, Any, dict[str, int]]:
        """Send the unit and wait for its reply, in a thread. A long list among what it
        needs, such as every album for the health report, goes a piece at a time."""
        with self.talking:
            for key, value in params.items():
                if isinstance(value, list) and len(value) > PIECE:
                    for at in range(0, len(value), PIECE):
                        self.conn.send(("more", key, value[at : at + PIECE]))
                    params[key] = MORE
            self.conn.send(("unit", kind, subject, params))
            reply: tuple[str, Any, dict[str, int]] = self.conn.recv()
            return reply

    def tell(self) -> None:
        """Asked to stop once it is done with what it is on."""
        with contextlib.suppress(OSError):
            self.conn.send(("stop",))

    def stop(self) -> None:
        """Stopped, whoever asks and however often: closed twice, its connection could have
        been another's by then."""
        with self.ending:
            if self.ended:
                return
            self.tell()
            self.process.join(timeout=GRACE)
            for end in (self.process.terminate, self.process.kill):
                if self.process.is_alive():
                    end()
                    self.process.join(timeout=GRACE)
            self.ended = True
            self.waits.shutdown(wait=False, cancel_futures=True)
            # Its last answer, or that there is none, is read first.
            if self.talking.acquire(timeout=1):
                self.conn.close()
                self.talking.release()


@dataclass(frozen=True)
class Pace:
    """How a paced kind of job runs now (the sound analysis, 0047): how many units at once,
    each worker's niceness, and whether its schedule lets it run; if not, when it may."""

    at: int
    nice: int
    now: bool
    until: str | None = None


@dataclass(frozen=True)
class Hooks:
    """The service's side of a kind of job. Workers never open the database, so the
    service gives each unit what it needs when it starts (prepare: the job and the
    unit's subject give parameters laid over the job's), and keeps what comes back
    (record: the job, subject, outcome and detail give what the unit's row keeps)."""

    # What a job added with "listing" found to do, as its first step in the worker gave it,
    # and what that step answered: keeps it, and gives the job's subjects.
    listed: Callable[[dict[str, Any], Any, Any], Awaitable[list[str]]] | None = None
    # What a listing that failed (not one that was stopped) means for what the job is about.
    unlisted: Callable[[dict[str, Any]], Awaitable[None]] | None = None
    prepare: Callable[[dict[str, Any], str], Mapping[str, Any]] | None = None
    record: Callable[[dict[str, Any], str, str, Any], Any] | None = None
    # Whether a result kept because its album was busy or changed under it (state
    # "waiting") can be proposed now: its unit is taken up again in the same job.
    again: Callable[[dict[str, Any], str], bool] | None = None
    # Whether its units are about the whole library: prepared and kept in a thread, as no
    # screen is answered while the service's own does it.
    whole: bool = False
    # What follows a unit that is kept, at once and as part of it: what was found written
    # (decision 0107). Given what the unit came to.
    then: Callable[[dict[str, Any], str, Any], Sequence[Step]] | None = None
    # Whether a unit cut short by a stop had found something already, which is written now
    # without looking again (0107).
    found: Callable[[dict[str, Any], str], bool] | None = None
    # Whether a unit whose worker is stopped under it is left at that: a delete, which says
    # what is gone and what isn't.
    once: bool = False
    # What a unit comes to where the service knows it already, without asking a worker: the
    # old tags in an album's files, which its last check kept (decision 0110). None: ask.
    known: Callable[[dict[str, Any], str], Any] | None = None
    # What a unit does before its own step, such as undoing what was written to its album later:
    # the next of it, asked for after each and given what those before it came to; or what the
    # unit comes to, where its own step can't follow; or None, once it can. In a thread.
    first: (
        Callable[
            [dict[str, Any], str, Sequence[tuple[Step, str, Any]]], Step | dict[str, Any] | None
        ]
        | None
    ) = None


@dataclass(frozen=True)
class Step:
    """One thing a unit does: the kind of job it is done as, and to what. The unit comes to
    what its last step came to, but for those beside it."""

    job: dict[str, Any]
    subject: str
    beside: bool = False


# What Library's actions find with, by the action (decision 0107): each is a job of the kind
# "apply" with its name as "find", which finds something for an album and writes it.
FINDS: Mapping[str, str] = {
    "covers": "edit",
    "clean": "edit",
    "rename": "edit",
    "names": "edit",
    "lyrics": "lyrics",
    "sound": "sound",
    # Rows of a folder of loose tracks (decision 0129): what a release changes in its songs is
    # looked up where it isn't known, and written.
    "sort": "song-tags",
    # The tags of the release the files name, asked for again (decision 0131).
    "tags": "release-tags",
}
# How many albums an action writes at once (decision 0110), but for those with a pace of their
# own: old tags are cleared where they are, so albums on different disks don't wait for one
# another, and a disk with several to do goes round once for them. Not many: what plays from
# the same disks is to be read in time.
# The health check reads whole files: two of them, as albums are often on several disks.
LANES: Mapping[str, int] = {"clean": 3, "health": 2}
# What goes at the lowest priority: hours of work that no one waits for.
GENTLE = 10
# The kinds whose units are albums of a library: two never work on one at once.
ALBUMS = frozenset(
    {
        "apply",
        "undo",
        "edit",
        "sound",
        "lyrics",
        "song-tags",
        "release-tags",
        "delete-copies",
        "album-artist",
    }
)
# The kinds that write into a library's files: one unit at a time, whatever the job.
WRITING = frozenset({"apply", "artist-files", "album-artist"})


def first_of(job: Mapping[str, Any]) -> str:
    """The kind a job's units begin as."""
    return FINDS.get(str(job["params"].get("find")), str(job["kind"]))


# How often a unit whose result was kept is taken up again before its job ends without it.
AGAIN = 3
# How long until a library's folder that isn't there is looked for again (seconds).
LOOK_AGAIN = 30
# The kinds that need nothing of a library's folder.
ANYWHERE = frozenset({"models", "report"})
# The kinds that can't do a unit without MusicBrainz, or the mirror in its place.
NEEDS_MUSICBRAINZ = frozenset({"match", "pick", "song-tags", "release-tags"})
# What a worker takes from its first unit and keeps: where MusicBrainz is, the sources asked
# after it, the keys and the name sent along.
SET_UP_BY = ("musicbrainz", "sources", "acoustid", "user_agent")
# How long a job waits for a service it needs that doesn't answer before it asks again, the
# first time; the wait doubles up to the most (seconds).
ANSWER_AGAIN = 30.0
ANSWER_MOST = 300.0
# From how many times in a row that a service left a unit unanswered, though it answers others,
# the unit is given up: a mirror took over a minute for one release, and 1,496 albums waited
# behind it (31 December 2026).
UNHEARD = 2


class Scheduler:
    def __init__(
        self,
        jobs: Jobs,
        kinds: Mapping[str, str],
        slots: SlotServer,
        hooks: Mapping[str, Hooks] | None = None,
    ) -> None:
        self.jobs = jobs
        self.kinds = kinds
        self.hooks = hooks or {}
        self.slots = slots
        self.wake = asyncio.Event()
        self.running: dict[str, asyncio.Task[None]] = {}
        self.workers: dict[str, Worker] = {}
        # What each worker was set up by (SET_UP_BY), to make another where it changed.
        self.set_up: dict[str, str] = {}
        # Told of each job that finishes (notifications, Phase 10).
        self.finished: list[Callable[[Scheduler, dict[str, Any]], None]] = []
        # What takes its time after a job's last unit, done before the job counts as finished.
        self.ending: list[Callable[[Scheduler, dict[str, Any]], Awaitable[None]]] = []
        # Told of each job cancelled, once the unit it was on has ended.
        self.stopped: list[Callable[[Scheduler, dict[str, Any]], None]] = []
        # Told of each unit done in a job that an Undo was asked for while it was under way.
        self.written: list[Callable[[Scheduler, dict[str, Any]], None]] = []
        # Gives back what a cancelled job had taken and didn't come to, or one album of a job
        # (letting_go.py); and the libraries for which that is under way.
        self.let_go: Callable[[dict[str, Any], str | None], Awaitable[None]] = _nothing_held
        # What is done for a unit whose worker the system stopped each time, such as putting back
        # what was written of an album; and what the unit comes to (letting_go.py).
        self.give_up: Callable[[dict[str, Any], str], Awaitable[tuple[str, Any]]] = _given_up
        self.letting: Counter[str] = Counter()
        # Why nothing can be done in a job's library now, as its folder isn't there; the jobs
        # that wait for one, with why. Asks the disk: in a thread.
        self.missing: Callable[[dict[str, Any]], str | None] = lambda _job: None
        self.away: dict[int, str] = {}
        # The hosts a job can't do without, by its job: those it waits for when one of them
        # doesn't answer; and the jobs that wait so now.
        self.needs: Callable[[dict[str, Any]], Collection[str]] = lambda _job: ()
        self.unanswered: dict[int, Unanswered] = {}
        # Whether one of them answers what it always knows, asked once a job waited for it a few
        # times; and of each job, how many times each unit was left unanswered.
        self.answers: Callable[[str], Awaitable[bool]] = _not_asked
        self.unheard: dict[int, Counter[str]] = {}
        # The checks run ahead of a job that waits so, by their queue.
        self.checking: dict[str, int] = {}
        # When each job last saw that it is there: once a second is enough before a unit.
        self.seen_there: dict[int, float] = {}
        # What a unit was at, where a folder that wasn't there is of that and not of the job's next
        # album: a later write to be undone first, or an album to be put back.
        self.wants: dict[int, dict[str, Any]] = {}
        # The jobs whose task runs; and those that can't go on, with why, until that is kept.
        self.under_way: set[int] = set()
        # What a job waits for before its next unit, if anything: its library's albums worked
        # out again by names that changed (players.py).
        self.settling: Callable[[dict[str, Any]], asyncio.Future[Any] | None] = lambda _job: None
        self.halted: dict[int, str] = {}
        # The album each unit works on now, by its library and folder, and for which job; told
        # of each let go. An album is held only while a unit is on it: it was held from the
        # start of a job to its end, and whatever else was asked for waited (rc.29 findings).
        self.on: dict[tuple[str, str], int] = {}
        self.freed = asyncio.Event()
        # Whether something outside the units has an album: a match, or an edit on its way; and
        # whether that will let go of it by itself.
        self.held: Callable[[dict[str, Any], str], bool] = lambda _job, _subject: False
        self.coming: Callable[[dict[str, Any], str, set[str]], str | None] = lambda *_: None
        # The queues whose job waits for an album, and the queue of the job that has it.
        self.waits: dict[str, str] = {}
        # Whether an album is still in its library, as an action comes to it.
        self.there: Callable[[dict[str, Any], str], bool] = lambda _job, _subject: True
        # Why an action leaves an album out, if it does.
        self.unwritten: Callable[[dict[str, Any], str], str | None] = lambda _job, _subject: None
        # The folders a unit's album is in now, by library: of an Undo, wherever later writes
        # took it, or its albums, where a folder was taken apart.
        self.at_now: Callable[[dict[str, Any], str], list[tuple[str, str]]] = lambda job, subject: [
            (_head(job), subject)
        ]
        # One unit at a time writes into a library, in the order they ask.
        self.turns: dict[str, asyncio.Lock] = {}
        self.calls = asyncio.Lock()
        # One question at a time for each worker that stays, and when each leaves (ask).
        self.asking: dict[str, asyncio.Lock] = {}
        self.leaving: dict[str, asyncio.TimerHandle] = {}
        # Kinds that run several units at once, on a schedule (Pace); and why a paced job
        # waits now, by job: the time it may carry on, or "" while paused by its schedule.
        self.paces: dict[str, Callable[[], Pace]] = {}
        self.waiting: dict[int, str] = {}
        # Whether a queue is of a library the user removed (removing.py): what its worker
        # still hands back is kept for no one, and its jobs are listed nowhere.
        self.gone: Callable[[str], bool] = lambda _queue: False
        # Each job's units taken up again as their albums changed under them: how often,
        # and those being proposed again now.
        self.tries: dict[int, dict[int, int]] = {}
        self.again: dict[int, set[int]] = {}
        # What each job is on now, by subject, for its progress (George's rc.6 findings);
        # and how a library's subjects are named on screen.
        self.current: dict[int, list[str]] = {}
        # What each check being listed has found so far, as its worker hands it over.
        self.found: dict[int, dict[str, Any]] = {}
        self.describe: Callable[[dict[str, Any], list[str]], list[str]] = lambda _j, s: s
        # Its albums as its report names them, by folder.
        self.called: Callable[[dict[str, Any], list[str]], dict[str, str]] = lambda _j, _s: {}
        self.repaced = asyncio.Event()
        # How the log names a unit's subject ("album 12"), with the entry's fields and the
        # names it must never carry (decision 0061); where workers' records go, and
        # whether debugging is on as a worker starts.
        self.about: Callable[[dict[str, Any], str], tuple[str, dict[str, int], list[str]]] = (
            lambda _j, s: ("a unit", {}, [s])
        )
        self.logs: Any = None
        self.debugging: Callable[[], bool] = lambda: False

    def _worker(self, urgent: bool = False, nice: int = 0) -> Worker:
        return Worker(
            self.kinds, self.slots, urgent=urgent, nice=nice, logs=self.logs, debug=self.debugging()
        )

    def _kept(self, job: dict[str, Any], subject: str, detail: Any) -> None:
        """A unit that ran but did nothing, such as an album not applied: its reason in the
        log, which only the Jobs page showed (George's rc.15 diagnostics)."""
        said = ("not applied", "not edited", "refused", "partly deleted")
        if isinstance(detail, dict) and detail.get("state") in said:
            why = detail.get("reason") or "no reason given"
            state = CAME.get(detail["state"], detail["state"])
            # The folder in the way is another album's, which its reason names.
            at = parts_of(str(detail["at"])) if detail.get("at") else []
            self._said(logging.INFO, job, subject, "%s: %s", state, why, also=at)

    def _said(
        self,
        level: int,
        job: dict[str, Any],
        subject: str,
        text: str,
        *args: Any,
        also: Sequence[str] = (),
    ) -> None:
        """A unit's entry: its subject by number, never by name. also: what else it names."""
        if not log.isEnabledFor(level):
            return
        what, fields, names = self._about(job, subject)
        log.log(
            level,
            "Job %d (%s), %s: " + text,
            job["id"],
            job_names.brief(job["name"]),
            what,
            *args,
            extra={"job": job["id"], **_library_of(job), **fields, "names": [*names, *also]},
        )

    def _started(self, number: int, job: dict[str, Any]) -> None:
        shown = self.jobs.get(number) or job
        units = shown["units"]
        parts = [f"{units['total'] - units['done'] - units['failed']} left"]
        at = self.at(job)
        if at is not None:
            parts.append(f"{at} at once")
        log.info(
            "Job %d running: %s, %s",
            number,
            job_names.said(shown["name"]),
            ", ".join(parts),
            extra={"job": number, **_library_of(job)},
        )

    def at(self, job: Mapping[str, Any]) -> int | None:
        """How many of its units a paced job runs at once, by the user's setting."""
        pace = self._pace(job)
        return None if pace is None else 1 if job["params"].get("now") else pace.at

    def _pace(self, job: Mapping[str, Any]) -> Pace | None:
        """How many of a job's units go on at once, and when, where that isn't one by one."""
        if first_of(job) in self.paces:
            return self.paces[first_of(job)]()
        lanes = LANES.get(str(job["params"].get("find") or job["kind"]))
        nice = GENTLE if job["kind"] == "health" and not job["params"].get("now") else 0
        return None if lanes is None else Pace(at=lanes, nice=nice, now=True)

    def _finished(self, number: int, job: dict[str, Any]) -> None:
        shown = self.jobs.get(number) or job
        units = shown["units"]
        came = [
            f"{n} {CAME.get(state, state)}"
            for state, n in sorted((shown.get("outcomes") or {}).items())
        ]
        # One warning for all it couldn't do, with why: an entry each, at Info, says which.
        # Each was a warning of its own (George's findings of 25 December 2026).
        whys = [f"{n} {WHY.get(code, WHY['other'])}" for code, n in self.jobs.whys(number)]
        names: list[str] = []
        for why, n, subject in self.jobs.failed_for(number) if units["failed"] else ():
            whys.append(f"{n} failed: {why}")
            # What a reason may name of its album is blanked, as in the album's own entry.
            names += self._about(job, subject)[2]
        log.log(
            logging.WARNING if whys or units["failed"] else logging.INFO,
            "Job %d finished: %s, %s%s%s",
            number,
            job_names.said(shown["name"]),
            ", ".join([*(came or [f"{units['done']} done"]), f"{units['failed']} failed"]),
            f" ({', '.join(whys)})" if whys else "",
            _took(self.jobs.carried(number)),
            extra={"job": number, **_library_of(job), "names": names},
        )

    def _held(self, number: int, seq: int, job: dict[str, Any], subject: str, detail: Any) -> bool:
        """Whether a unit just done is to be taken up again at once: its album changed under
        it, as when another action found something for it meanwhile, and is free. Nothing is
        analysed again: what was kept is proposed on top of what waits now."""
        again = self.hooks.get(first_of(job), Hooks()).again
        if again is None or not isinstance(detail, dict) or detail.get("state") != "waiting":
            return False
        tries = self.tries.setdefault(number, {})
        if tries.get(seq, 0) >= AGAIN or not self._again(again, job, subject):
            return False
        tries[seq] = tries.get(seq, 0) + 1
        self.again.setdefault(number, set()).add(seq)
        self._said(logging.DEBUG, job, subject, "changed meanwhile: what was kept is proposed")
        return True

    def _again(
        self, again: Callable[[dict[str, Any], str], bool], job: dict[str, Any], subject: str
    ) -> bool:
        """Whether a unit is to be taken up again; where that can't be told, it isn't, and the
        result kept for it stays as it is."""
        return alone(
            lambda: again(job, subject),
            lambda _: False,
            log,
            "Whether an album is taken up again couldn't be told",
            job["id"],
            subject,
        )

    def _kept_again(self, number: int, job: dict[str, Any]) -> bool:
        """Before a job ends: its units whose albums were busy when they were done, and are
        free now, are taken up again in the job itself (rc.21 findings)."""
        again = self.hooks.get(first_of(job), Hooks()).again
        if again is None:
            return False
        tries, some = self.tries.setdefault(number, {}), False
        for seq, subject in self.jobs.kept_waiting(number):
            if tries.get(seq, 0) < AGAIN and self._again(again, job, subject):
                tries[seq] = tries.get(seq, 0) + 1
                self.again.setdefault(number, set()).add(seq)
                self.jobs.reopen(number, seq)
                some = True
        return some

    def _done(self, number: int, job: dict[str, Any], seq: int, outcome: str, detail: Any) -> None:
        with self._lasting(job):
            self.jobs.unit_finished(number, seq, outcome, detail)
        self.again.get(number, set()).discard(seq)
        self.unanswered.pop(number, None)  # what it asked of its services was answered
        if self.written and self.jobs.undo_asked(number):
            self._tell(self.written, number, job)

    def going(self, number: int) -> bool:
        return number not in self.halted and self.jobs.state(number) == "running"

    def _halt(self, number: int, job: dict[str, Any], error: Exception) -> None:
        """What stopped a job itself, not one of its units: it pauses, with why, rather than
        start over at once and for ever (rc.31 review)."""
        extra = {"job": number, **_library_of(job)}
        why = trouble(error)
        if why is None:
            log.exception("Job %d stopped", number, extra=extra)
            why = (
                f"the curator met an error of its own ({type(error).__name__}); the log in"
                " Settings → Diagnostics says more"
            )
        log.warning("Job %d paused: %s", number, why, extra=extra)
        self.halted[number] = why
        self._keep_halted()

    def _keep_halted(self) -> None:
        """Those that can't go on, paused: at the latest once there is room to keep it."""
        for number, why in list(self.halted.items()):
            with contextlib.suppress(sqlite3.Error):
                if self.jobs.state(number) in RUNNABLE:
                    self.jobs.pause_for(number, why)
                del self.halted[number]

    async def change(self, number: int, action: str) -> None:
        """A job paused, resumed or cancelled. The unit in progress always finishes."""
        state = {"pause": "paused", "resume": "queued", "cancel": "cancelled"}[action]
        self.jobs.set_state(number, state)
        self.halted.pop(number, None)
        said = {"pause": "paused", "resume": "resumed", "cancel": "cancelled"}[action]
        changed = self.jobs.get(number)
        name = job_names.said(changed["name"]) if changed else "a job"
        log.info("Job %d %s: %s", number, said, name, extra={"job": number})
        if action == "cancel" and number not in self.under_way:
            await self.has_stopped(number)
        self.poke()
        self.repace()  # its lanes that wait end now, and what it held is let go of

    def poke(self) -> None:
        """Look for work now: a job was added or resumed."""
        self.wake.set()

    def repace(self) -> None:
        """A paced kind's settings changed: its lanes look again now."""
        self.repaced.set()

    async def run(self) -> None:
        failing = False
        while True:
            try:
                self._keep_halted()
                for job in self.jobs.runnable():
                    library, number = job["library"], job["id"]
                    if library not in self.running and number not in self.halted:
                        self.under_way.add(number)
                        self.running[library] = asyncio.create_task(self._run_job(job))
                failing = False
            except Exception:
                # Without this, every job would stand still until a restart.
                if not failing:
                    log.exception("Jobs couldn't be looked for; tried again every 5 seconds")
                failing = True
            self.wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.wake.wait(), timeout=5)

    async def _run_job(self, job: dict[str, Any]) -> None:
        library, idle = job["library"], None
        try:
            await self._worked(library, job)
            # An idle library's worker stops; its next job, if any, starts at once.
            if not any(j["library"] == library for j in self.jobs.runnable()):
                idle = self.workers.pop(library, None)
        except Exception:
            log.exception("Job %d: its end couldn't be kept", job["id"], extra={"job": job["id"]})
        finally:
            del self.running[library]
            self.poke()
        if idle is not None:
            await self._put_away(idle)

    async def _worked(self, library: str, job: dict[str, Any]) -> None:
        """A job from where it is to where it stops, and what it held let go of if it was
        cancelled: before the library's next job, which may want the same albums. Not as the
        service stops: what a cancelled job was on is put right at the next start."""
        number = job["id"]
        self.under_way.add(number)
        try:
            try:
                if self.jobs.state(number) in RUNNABLE:  # not cancelled or paused just then
                    await self._units(library, number, job)
            except Exception as error:
                self._halt(number, job, error)
            self.current.pop(number, None)
            if self.jobs.state(number) == "cancelled":
                await self.has_stopped(number)
        finally:
            self.under_way.discard(number)
            self.current.pop(number, None)
            each: dict[int, Any]
            for each in (
                self.found,
                self.tries,
                self.again,
                self.away,
                self.seen_there,
                self.wants,
                self.unanswered,
                self.unheard,
            ):
                each.pop(number, None)

    async def _units(self, library: str, number: int, job: dict[str, Any]) -> None:
        if self._pace(job) is not None:
            await self._paced(library, number, job)
            return
        self.jobs.set_state(number, "running")
        if job["params"].get("listing"):
            await self._list(library, number, job)
        self._started(number, job)
        if job["kind"] in SEVERAL:
            await self._abreast(library, number, job)

        def made() -> Worker:
            # A library's second worker ('<id>:you') does what the user waits for.
            return self._worker(urgent=library.endswith(":you"))

        while self.going(number) and not self.gone(library):
            if self.jobs.next_unit(number) is not None and await self._stands(number, job):
                continue
            unit, busy = self._next(number, job)
            if unit is None and busy is not None:
                await self._wait_for(number, job, busy)
                continue
            if unit is None:
                if self._kept_again(number, job) or not await self._ended(number, job):
                    continue
                break
            seq, subject = unit
            self.current[number] = [subject]
            try:
                outcome, detail = await self._unit(library, number, job, seq, subject, made)
            except Taken:
                await self._let_go_of()
                continue
            except Away:
                self.jobs.begins(number, seq, False)
                continue
            finally:
                self.current[number] = []  # it may wait for hours now, and is on none
            if self.gone(library):
                break
            if outcome == "done" and self._held(number, seq, job, subject, detail):
                continue
            if outcome == "done":
                self._kept(job, subject, detail)
            self._done(number, job, seq, outcome, detail)

    async def _missing(self, job: dict[str, Any]) -> str | None:
        if first_of(job) in ANYWHERE:
            return None
        why = await asyncio.to_thread(self.missing, job)
        if why is None and (first := self.wants.get(job["id"])) not in (None, job):
            why = await asyncio.to_thread(self.missing, first)
            if why is None:
                self.wants.pop(job["id"], None)
        if why is None:
            self.seen_there[job["id"]] = time.monotonic()
        return why

    async def _stands(self, number: int, job: dict[str, Any]) -> bool:
        """Whether a job can't go on for now, as its library's folder isn't there: it waits a
        while, then looks again, and carries on by itself once the folder is back. Or as its
        albums are being worked out by names that have just changed."""
        first = alone(
            lambda: self.settling(job),
            lambda _: None,
            log,
            "What a job waits for couldn't be told",
            job["id"],
        )
        if first is not None:
            await asyncio.wait({first})
            return True
        if self.checking.get(str(job["library"]), number) != number:
            await asyncio.sleep(0.5)  # another lane has a check run first
            return True
        if (quiet := self.unanswered.get(number)) is not None and time.monotonic() < quiet.until:
            await asyncio.sleep(min(0.5, max(quiet.until - time.monotonic(), 0.01)))
            return True
        if number not in self.away and time.monotonic() - self.seen_there.get(number, -9) < 1:
            return False
        why = await self._missing(job)
        if why is None:
            if self.away.pop(number, None) is not None:
                extra = {"job": number, **_library_of(job)}
                log.info("Job %d goes on: the library's folder is back", number, extra=extra)
            return False
        if number not in self.away:
            extra = {"job": number, **_library_of(job)}
            log.warning("Job %d waits: %s", number, why, extra=extra)
        self.away[number] = why
        self.jobs.changed(None)
        until, queue = time.monotonic() + LOOK_AGAIN, str(job["library"])
        while time.monotonic() < until and self.going(number) and not self.gone(queue):
            # One at a time, whichever lane finds it.
            by_itself = queue not in self.checking
            if by_itself and (check := self.jobs.check_behind(queue, self.under_way)) is not None:
                # It says that the folder isn't there, or lets the library go where it really
                # is empty: behind this job, it waited for a folder that never comes.
                self.checking[queue] = check["id"]
                try:
                    await self._worked(queue, check)
                finally:
                    del self.checking[queue]
                break
            await asyncio.sleep(0.5)
        return True

    def _silent(self, job: dict[str, Any]) -> tuple[str, bool] | None:
        """The host a job needs that doesn't answer, or that keeps refusing as busy, if one, and
        whether it is the second: its unit failed for that, and no album is to blame."""
        limiter = self.slots.limiter
        needs = alone(
            lambda: self.needs(job),
            lambda _: (),
            log,
            "What a job needs couldn't be told",
            job["id"],
        )
        return next(
            ((h, False) for h in needs if limiter.not_answering(h)),
            next(((h, True) for h in needs if limiter.busy(h)), None),
        )

    async def _answers_others(self, number: int, subject: str, host: str) -> bool:
        """Whether the service only leaves this one unit unanswered: every time it was asked for
        it, though it answers now what it always knows. No other then waits for it."""
        times = self.unheard.setdefault(number, Counter())
        times[subject] += 1
        if times[subject] < UNHEARD:
            return False
        return await aalone(
            lambda: self.answers(host),
            lambda _: False,
            log,
            "Whether a service answers couldn't be asked",
            number,
        )

    def _called(self, host: str) -> str:
        return self.slots.limiter.names.get(host) or service_name(host)

    def _wait_for_service(self, number: int, host: str, busy: bool = False) -> None:
        """A job that waits for a service to answer, and says so; asked again after 30 seconds,
        then after longer, up to five minutes. One that is busy is asked every 30 seconds: its
        gap between requests is what keeps it from being asked too often, and it is back soon
        after it answers."""
        old, now = self.unanswered.get(number), time.monotonic()
        if old is not None and old.until > now:
            return  # another lane found it so a moment ago
        tries = old.tries + 1 if old else 1
        name = self._called(host)
        says = (
            f"{name} is busy, and is asked again. It carries on by itself once it answers."
            if busy
            else f"{name} isn’t answering. It carries on by itself once it does."
        )
        wait = ANSWER_AGAIN if busy else min(ANSWER_MOST, ANSWER_AGAIN * 2 ** (tries - 1))
        self.unanswered[number] = Unanswered(says, tries, now + wait)
        if old is None:
            log.warning("Job %d waits: %s", number, says, extra={"job": number})
        self.jobs.changed(None)

    def _next(
        self, number: int, job: dict[str, Any], taken: set[int] | frozenset[int] = frozenset()
    ) -> tuple[tuple[int, str] | None, tuple[int, str] | None]:
        """The job's next unit whose album nothing else is on; and, where there is none but
        some wait for theirs, the first of those."""
        first = None
        for unit in self.jobs.left_to_do(number):
            if unit[0] in taken:
                continue
            if self._free(number, job, unit[1]):
                return unit, first
            first = first or unit
        return None, first

    def _free(self, number: int, job: dict[str, Any], subject: str) -> bool:
        if first_of(job) not in ALBUMS:
            return True
        if self._taken(number, job, subject):
            return False
        # What can't be told of one album doesn't hold the job: its unit is taken up, and fails
        # with its own words if it must.
        return not job["params"].get("find") or not alone(
            lambda: self.held(job, subject),
            lambda _: False,
            log,
            "A job's album couldn't be asked",
            job["id"],
            subject,
        )

    def _about(self, job: dict[str, Any], subject: str) -> tuple[str, dict[str, int], list[str]]:
        """What the log says of a unit's album, or of nothing where that can't be worked out."""
        return alone(
            lambda: self.about(job, subject),
            lambda _: ("a unit", {}, []),
            log,
            "A unit couldn't be named",
            job["id"],
            subject,
        )

    def _at(self, job: dict[str, Any], subject: str) -> list[tuple[str, str]]:
        """The folders a unit is on; its own, at the least, where that can't be worked out: no
        two jobs are to write one folder at once."""
        return alone(
            lambda: self.at_now(job, subject),
            lambda _: [(_head(job), subject)],
            log,
            "A unit's folders couldn't be told",
            job["id"],
            subject,
        )

    def _taken(self, number: int, job: dict[str, Any], subject: str) -> bool:
        """Whether a unit of another job is on a unit's album."""
        others = any(who != number for who in self.on.values())
        return others and any(self.on.get(at, number) != number for at in self._at(job, subject))

    async def _wait_for(self, number: int, job: dict[str, Any], unit: tuple[int, str]) -> None:
        """Every album left is one something else is on: looked at again once one is let go.
        Where what has it won't let go of it by itself, as a paused job, it is left, with why.
        Another job that wants it too is no reason to wait: two of them waited for each other
        for ever."""
        going = self._taken(number, job, unit[1]) or self.letting[_head(job)] > 0
        queue = str(job["library"])
        # Those that stand still until this job goes on: its own queue, whose other jobs come
        # after it, and any whose job waits for one of these.
        still = {queue}
        while more := {one for one, of in self.waits.items() if of in still} - still:
            still |= more
        by = None if going else self.coming(job, unit[1], still)
        if going or by is not None:
            self.freed.clear()
            if by is not None:
                self.waits[queue] = by
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.freed.wait(), timeout=2)
            self.waits.pop(queue, None)
            return
        why = "Another job has it, which is paused or was stopped half way."
        if self.coming(job, unit[1], set()) is not None:
            why = "Another job has it, which can only go on after this one."
        came = {"state": "not applied", "reason": why, "code": "busy"}
        self._done(number, job, unit[0], "done", came)

    @contextlib.asynccontextmanager
    async def holds(
        self, number: int, places: Collection[tuple[str, str]], patience: float
    ) -> AsyncIterator[None]:
        """More folders held for a unit beside those of its album, by library: all at once, as
        soon as no other job is on any; or, after a while, those that are free."""
        until = time.monotonic() + patience
        while time.monotonic() < until and any(self.on.get(p, number) != number for p in places):
            await self._let_go_of()
        mine = [place for place in places if place not in self.on]
        self.on.update(dict.fromkeys(mine, number))
        try:
            yield
        finally:
            for place in mine:
                self.on.pop(place, None)
            self.freed.set()

    async def _let_go_of(self) -> None:
        """Until some album is let go of; or a moment, as one may have been just before."""
        self.freed.clear()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self.freed.wait(), timeout=2)

    @contextlib.asynccontextmanager
    async def _holding(self, number: int, job: dict[str, Any], subject: str) -> AsyncIterator[None]:
        """An album held for a unit of this job; waited for, where another has it."""
        if job["kind"] not in ALBUMS:
            yield
            return
        # Looked up again after each wait: what had the album may have moved it on.
        while self._taken(number, job, subject):
            await self._let_go_of()
        mine = [at for at in self._at(job, subject) if at not in self.on]
        self.on.update(dict.fromkeys(mine, number))
        try:
            yield
        finally:
            for at in mine:
                self.on.pop(at, None)
            self.freed.set()

    def _turn(self, job: dict[str, Any]) -> contextlib.AbstractAsyncContextManager[Any]:
        """A turn to write into a library's files: one album at a time, whichever job it is
        of, as they share the disk. Not for what the user waits for, nor for albums on their
        way into another folder, which go beside the rest; nor for an action, which holds up
        the others only while it writes a file whole (applying._alone): a cover embedded in
        an album is 14 files read and written, and Clean up's few bytes waited for them all
        (decision 0110)."""
        params = job["params"]
        away = params.get("copies") or params.get("moves") or params.get("quarantine")
        beside = away or params.get("find") or str(job["library"]).endswith(":you")
        if job["kind"] not in WRITING or beside:
            return contextlib.nullcontext()
        return self.turns.setdefault(_head(job), asyncio.Lock())

    async def _unit(
        self,
        key: str,
        number: int,
        job: dict[str, Any],
        seq: int,
        subject: str,
        made: Callable[[], Worker],
    ) -> tuple[str, Any]:
        """One unit, whole: what it does, and what follows from that at once, such as writing
        what was found (decision 0107). What it came to."""
        view = {**job, "kind": first_of(job), "unit": seq}
        async with self._holding(number, view, subject):
            try:
                mine = self.hooks.get(job["kind"], Hooks())
                if self._was_given_up(number, {**job, "unit": seq}):
                    return await self._step(key, number, {**job, "unit": seq}, subject, made)
                if job["params"].get("find") and not self.there(job, subject):
                    why = "It is gone from the library since."
                    return "done", {"state": "nothing", "reason": why}
                if (why_not := self.unwritten(job, subject)) is not None:
                    return "done", {"state": "not applied", "reason": why_not, "code": "other"}
                if view["kind"] != job["kind"] and mine.found and mine.found(job, subject):
                    step = Step({**job, "unit": seq}, subject)
                    return await self._steps(key, number, [step], made, ("done", None))
                if (stays := await self._first(key, number, view, subject, made)) is not None:
                    return "done", stays
                async with self._turn(view):
                    came = await self._step(key, number, view, subject, made)
                return await self._follow(key, number, view, subject, made, came)
            except Away, Trouble:
                raise
            except Exception as error:
                # Between its steps: no step's own record frees the album.
                why = self._couldnt(number, job, subject, error)
                # What it held is let go of; where that fails, it is told, and the unit still ends.
                await aalone(
                    lambda: self.let_go(job, subject),
                    lambda _: None,
                    log,
                    "What a unit held couldn't be let go of",
                    number,
                    subject,
                )
                return "failed", why

    async def _first(
        self,
        key: str,
        number: int,
        job: dict[str, Any],
        subject: str,
        made: Callable[[], Worker],
    ) -> dict[str, Any] | None:
        """What a unit does before its own step (Hooks.first), one after another; what the unit
        comes to where that step can't follow."""
        first = self.hooks.get(job["kind"], Hooks()).first
        went: list[tuple[Step, str, Any]] = []
        while first is not None:
            step = await asyncio.to_thread(first, job, subject, tuple(went))
            if not isinstance(step, Step):
                return step
            if self._taken(number, step.job, step.subject):
                raise Taken
            try:
                async with self._holding(number, step.job, step.subject), self._turn(step.job):
                    came = await self._step(key, number, step.job, step.subject, made)
            except Away:
                self.waits_for(number, step.job)
                raise
            if self.gone(str(job["library"])):
                return {}
            went.append((step, *came))
        return None

    def waits_for(self, number: int, what: dict[str, Any]) -> None:
        """A job goes on once the folders this needs are there, though its own may be."""
        self.wants[number] = what
        self.seen_there.pop(number, None)

    def _couldnt(self, number: int, job: dict[str, Any], subject: str, error: Exception) -> str:
        """Why a unit couldn't be begun or followed, which is its failure and no other's; or,
        where any would fail by the same, the job's."""
        if (why := trouble(error)) is not None:
            raise Trouble(why) from error
        extra = {"job": number, **_library_of(job), "names": self._about(job, subject)[2]}
        log.exception("Job %d: a unit couldn't be done", number, extra=extra)
        return _in_words(error)

    async def _follow(
        self,
        key: str,
        number: int,
        job: dict[str, Any],
        subject: str,
        made: Callable[[], Worker],
        came: tuple[str, Any],
    ) -> tuple[str, Any]:
        then = self.hooks.get(job["kind"], Hooks()).then
        if came[0] != "done" or then is None or self.gone(str(job["library"])):
            return came
        return await self._steps(key, number, then(job, subject, came[1]), made, came)

    async def _steps(
        self,
        key: str,
        number: int,
        steps: Sequence[Step],
        made: Callable[[], Worker],
        came: tuple[str, Any],
    ) -> tuple[str, Any]:
        for step in steps:
            async with self._holding(number, step.job, step.subject):
                async with self._turn(step.job):
                    done = await self._step(key, number, step.job, step.subject, made)
                done = await self._follow(key, number, step.job, step.subject, made, done)
            if not step.beside:
                came = done
        return came

    async def _step(
        self,
        key: str,
        number: int,
        job: dict[str, Any],
        subject: str,
        made: Callable[[], Worker],
    ) -> tuple[str, Any]:
        """One thing done by a worker (key), and its result kept."""
        hooks = self.hooks.get(job["kind"], Hooks())
        self._said(logging.DEBUG, job, subject, "started")
        began = time.monotonic()
        try:
            known = hooks.known(job, subject) if hooks.known else None
            if known is not None:
                outcome, detail = "done", known
            elif self._was_given_up(number, job):
                outcome, detail = "failed", STOPPED
            else:
                outcome, detail = await self._asked(key, number, job, subject, made)
        except Exception as error:
            # Kept as any other failure is, so that the album is let go of too.
            outcome, detail = "failed", self._couldnt(number, job, subject, error)
        if self.gone(str(job["library"])):
            return outcome, detail
        if detail == STOPPED and not hooks.once:
            if await self._missing(job) is not None:
                raise Away
            outcome, detail = await self._given_up(number, job, subject)
            if self.gone(str(job["library"])):
                return outcome, detail
        if not hooks.once:
            # What a copy's deletion came to is kept whatever is wrong: it isn't done again.
            if (why := troubled(detail)) is not None:
                raise Trouble(why)
            if outcome == "failed" and (silent := self._silent(job)) is not None:
                if not await self._answers_others(number, subject, silent[0]):
                    self._wait_for_service(number, *silent)
                    raise Silent(silent[0])
                name = self._called(silent[0])
                detail = f"{name} answers, but gave no answer for this one."
            if not _done_there(job, outcome, detail) and await self._missing(job) is not None:
                raise Away
        if outcome == "failed":
            self._said(logging.INFO, job, subject, "failed: %s", plain(str(detail)))
        else:
            self._said(logging.DEBUG, job, subject, "done in %.1f s", time.monotonic() - began)
        try:
            if hooks.record and hooks.whole:
                detail = await asyncio.to_thread(hooks.record, job, subject, outcome, detail)
            elif hooks.record:
                detail = self._recorded(hooks.record, number, job, subject, outcome, detail)
        except Exception as error:
            if (why := trouble(error)) is not None and not hooks.once:
                raise Trouble(why) from error
            ref = new_ref()
            log.exception(
                "Job %d: a result couldn't be kept (%s)",
                number,
                ref,
                extra={"job": number, "ref": ref, "names": self._about(job, subject)[2]},
            )
            outcome, detail = "failed", _unkept(job, ref)
        return outcome, detail

    def _was_given_up(self, number: int, job: Mapping[str, Any]) -> bool:
        """Whether an album was being put back, not to be written any more, as the service
        stopped: that is done first, and then told."""
        if job["kind"] != "apply" or "unit" not in job:
            return False
        return bool(self.jobs.kept_with(number, job["unit"]).get("given_up"))

    async def _given_up(self, number: int, job: dict[str, Any], subject: str) -> tuple[str, Any]:
        """A unit that isn't tried again, as the system stopped its worker each time."""
        self._said(logging.WARNING, job, subject, "its worker stopped each time; given up")
        try:
            return await self.give_up(job, subject)
        except Away, Trouble:
            raise
        except Exception as error:
            # What was left of it couldn't be seen to: the unit says both.
            why = self._couldnt(number, job, subject, error)
            return "failed", f"{given_up(job)} What was done of it couldn’t be looked at: {why}."

    def _recorded(
        self,
        record: Callable[[dict[str, Any], str, str, Any], Any],
        number: int,
        job: dict[str, Any],
        subject: str,
        outcome: str,
        detail: Any,
    ) -> Any:
        """A unit's result kept. An album written is known as written, and its unit as done, at
        once: killed between the two, the curator took it for one that wasn't, though it was."""
        if job["kind"] != "apply" or "unit" not in job:
            with self._lasting(job):
                return record(job, subject, outcome, detail)
        with whole(self.jobs.conn):
            detail = record(job, subject, outcome, detail)
            self.jobs.unit_finished(number, job["unit"], outcome, detail)
        return detail

    async def _asked(
        self,
        key: str,
        number: int,
        job: dict[str, Any],
        subject: str,
        made: Callable[[], Worker],
    ) -> tuple[str, Any]:
        """A worker's answer (key). One that was stopped under it, as by a system short of
        memory, or as the service itself is being stopped, is asked again, by another, twice
        at most: what it had half written is put back first, as after a restart."""
        hooks = self.hooks.get(job["kind"], Hooks())
        for last in (True,) if hooks.once else (*[False] * ONCE_MORE, True):
            # The job it is for, which its requests tell the limiter (Limiter.waiting_for).
            params = {**job["params"], "_job": number}
            if hooks.prepare and hooks.whole:
                params.update(await asyncio.to_thread(hooks.prepare, job, subject))
            elif hooks.prepare:
                params.update(hooks.prepare(job, subject))
            await self._set_up_as(key, params)
            if key not in self.workers:
                self.workers[key] = made()
            outcome, detail, asked = await self.workers[key].run(job["kind"], subject, params)
            if self.gone(str(job["library"])):
                break
            with self._lasting(job):
                self.jobs.count_requests(number, asked)
            if detail != STOPPED:
                break
            if (stopped := self.workers.pop(key, None)) is not None:
                await self._put_away(stopped)
            if not last:
                self._said(logging.WARNING, job, subject, "its worker stopped; once more")
        return outcome, detail

    async def _put_away(self, old: Worker) -> None:
        """A worker ended, with all it asked for done: another may take up what it was on."""
        await asyncio.to_thread(old.stop)
        await self.slots.settled(old.process.pid)

    async def _set_up_as(self, key: str, params: Mapping[str, Any]) -> None:
        """A worker is set up once, by what its first unit brings: where MusicBrainz is, the
        sources, the keys. A unit that brings others goes to a worker made anew, so that a new
        mirror address or key is used from the next unit and no restart is needed."""
        wanted = json.dumps([params.get(name) for name in SET_UP_BY], sort_keys=True, default=str)
        if self.set_up.get(key, wanted) != wanted and (old := self.workers.pop(key, None)):
            await self._put_away(old)
        self.set_up[key] = wanted

    def _lasting(self, job: dict[str, Any]) -> contextlib.AbstractContextManager[None]:
        """How a unit's result is kept: what is only read again if lost, without waiting for
        the disk to have it."""
        return relaxed(self.jobs.conn) if job["kind"] in READING else contextlib.nullcontext()

    async def _side(self, number: int, job: dict[str, Any], lane: Awaitable[None]) -> None:
        """One of a job's lanes. What stops it stops the job, and so the others, each once it is
        done with its unit: left to themselves, they went on beside the job started anew."""
        try:
            await lane
        except Exception as error:
            self._halt(number, job, error)
        finally:
            self.repaced.set()  # those that wait look again: they may have nothing to wait for

    async def _abreast(self, library: str, number: int, job: dict[str, Any]) -> None:
        """A long check's or match's folders, several at once. What is left when it returns,
        such as after a pause, is the caller's: one folder at a time."""
        left = (self.jobs.get(number) or job)["units"]
        if left["total"] - left["done"] - left["failed"] < MANY:
            return
        taken: set[int] = set()
        self.current[number] = []

        async def lane(key: str) -> None:
            while self.going(number):
                if self.jobs.next_unit(number, taken) is not None and await self._stands(
                    number, job
                ):
                    continue
                unit = self.jobs.next_unit(number, taken)
                if unit is None:
                    return
                seq, subject = unit
                taken.add(seq)
                self.current[number].append(subject)
                try:
                    outcome, detail = await self._step(key, number, job, subject, self._worker)
                    if self.gone(library):
                        return
                    self._done(number, job, seq, outcome, detail)
                except Away:
                    continue
                finally:
                    taken.discard(seq)
                    with contextlib.suppress(ValueError, KeyError):
                        self.current[number].remove(subject)

        keys = [library, *(f"{library}#{i}" for i in range(1, ABREAST))]
        try:
            await asyncio.gather(*(self._side(number, job, lane(key)) for key in keys))
        finally:
            # The first is the library's own, which its next job may use.
            for key in keys[1:]:
                stopped = self.workers.pop(key, None)
                if stopped is not None:
                    await self._put_away(stopped)

    async def _list(self, library: str, number: int, job: dict[str, Any]) -> None:
        """What a check does before its first unit: the library's folders listed by its
        worker, and those with something to read made its units. Cut short by a restart, it
        is done again; paused meanwhile, what it found is kept."""
        self.current[number] = []
        params = {**job["params"], "job": number}
        # As a unit is, it is done again where its worker was stopped under it (_asked).
        for last in (False, False, True):
            self.found[number] = {}
            if library not in self.workers:
                self.workers[library] = self._worker()
            outcome, detail, _asked = await self.workers[library].run("listing", "", params)
            found = self.found.pop(number, {})
            if self.jobs.state(number) == "cancelled" or self.gone(library):
                return
            if detail != STOPPED or last or not self.going(number):
                break
            extra = {"job": number, **_library_of(job)}
            log.warning("Job %d: what lists the library stopped; once more", number, extra=extra)
            if (stopped := self.workers.pop(library, None)) is not None:
                await self._put_away(stopped)
        listed, subjects = self.hooks[job["kind"]].listed, list[str]()
        assert listed is not None
        if outcome != "failed":
            try:
                subjects = await listed(job, found, detail)
            except Unlisted as error:
                outcome, detail = "failed", str(error)
            except Exception as error:
                self.jobs.unlisted(number, self._couldnt(number, job, WHOLE, error))
                job["params"].pop("listing", None)
                return
        if outcome == "failed":
            if detail == STOPPED:
                await self._put_away(self.workers.pop(library))
            elif (unlisted := self.hooks[job["kind"]].unlisted) is not None:
                await unlisted(job)
            log.warning(
                "Job %d: the library couldn't be listed: %s",
                number,
                detail,
                extra={"job": number, **_library_of(job)},
            )
            self.jobs.unlisted(number, plain(str(detail)))
        else:
            try:
                await self.jobs.listed(number, subjects)
            except Exception as error:
                self.jobs.unlisted(number, self._couldnt(number, job, WHOLE, error))
        job["params"].pop("listing", None)

    def told_found(self, said: Mapping[str, Any]) -> None:
        """A worker listing a library hands over the folders it has found since the last
        time."""
        if (found := self.found.get(int(said["job"]))) is not None:
            found.update(said["found"])
            self.jobs.changed(None)

    async def _ended(self, number: int, job: dict[str, Any]) -> bool:
        """The end of a job whose last unit is done; False if it goes on, as more joined it, or
        doesn't end yet. What follows from its end, such as writing the sure albums a match
        found, is queued with it at once: killed between the two, that was never done."""
        for first in self.ending:
            try:
                await first(self, self.jobs.get(number) or job)
            except Exception as error:
                if trouble(error) is not None:
                    raise
                log.exception("Job %d: what follows its last unit failed", number)
        if not self.going(number) or self.jobs.next_unit(number) is not None:
            return False
        with whole(self.jobs.conn):
            self.jobs.set_state(number, "finished")
            self._finished(number, job)
            self._tell(self.finished, number, job)
        return True

    async def has_stopped(self, number: int) -> None:
        """A cancelled job has nothing in progress any more: what it had taken and didn't come
        to is let go of."""
        job = self.jobs.get(number)
        if job is None or self.gone(job["library"]):
            return
        await self.let_go(job, None)
        self._tell(self.stopped, number, job)

    def _tell(
        self,
        who: list[Callable[[Scheduler, dict[str, Any]], None]],
        number: int,
        job: dict[str, Any],
    ) -> None:
        for told in who:
            try:
                told(self, self.jobs.get(number) or job)
            except Exception as error:
                if trouble(error) is not None:
                    raise  # none of it is kept, and the job ends once it can be
                log.exception("Job %d: telling of its end failed", number)

    async def _paced(self, library: str, number: int, job: dict[str, Any]) -> None:
        """Several units at once, each lane on a worker of its own at the pace's niceness;
        lanes beyond the pace's number, or outside its schedule, wait (0047)."""
        self.jobs.set_state(number, "running")
        self._started(number, job)
        taken: set[int] = set()
        keys: dict[int, str] = {}

        async def lane(i: int) -> None:
            key = keys[i] = f"{library}#{i}"
            while self.going(number):
                pace = self._pace(job)
                assert pace is not None
                if job["params"].get("now"):
                    # One album asked for from its page (0079): now, one at a time, at the
                    # user's priority, whatever the schedule says.
                    pace = replace(pace, at=1, now=True, until=None)
                if self.jobs.next_unit(number, taken) is None:
                    if not taken:
                        return  # nothing left, and no lane is on a unit
                    # Another lane is still on one: albums may yet join the run (Jobs.append),
                    # and are shared out, not left to that lane alone (rc.13 findings).
                    self.repaced.clear()
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(self.repaced.wait(), timeout=2)
                    continue
                if i >= pace.at or not pace.now:
                    if not pace.now:
                        self.waiting[number] = pace.until or ""
                    old = self.workers.pop(key, None)
                    if old is not None:
                        await self._put_away(old)
                    self.repaced.clear()
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(self.repaced.wait(), timeout=30)
                    continue
                self.waiting.pop(number, None)
                if await self._stands(number, job):
                    continue
                unit, busy = self._next(number, job, taken)
                if unit is None:
                    if busy is None:
                        continue  # another lane took it as this one looked for the folder
                    if not taken:
                        await self._wait_for(number, job, busy)
                    else:
                        await asyncio.sleep(1)
                    continue
                seq, subject = unit
                taken.add(seq)
                self.current.setdefault(number, []).append(subject)
                try:
                    current = self.workers.get(key)
                    if current is not None and current.nice != pace.nice:
                        self.workers.pop(key)
                        await self._put_away(current)
                    outcome, detail = await self._unit(
                        key, number, job, seq, subject, partial(self._worker, nice=pace.nice)
                    )
                    if self.gone(library):
                        return
                    if outcome == "done" and self._held(number, seq, job, subject, detail):
                        continue
                    if outcome == "done":
                        self._kept(job, subject, detail)
                    self._done(number, job, seq, outcome, detail)
                except Away:
                    continue
                finally:
                    taken.discard(seq)
                    with contextlib.suppress(ValueError, KeyError):
                        self.current[number].remove(subject)
                    # Waiting lanes look again: they end once nothing is left.
                    self.repaced.set()

        lanes = max(self.at(job) or 1, os.cpu_count() or 1)
        try:
            # Units appended while the last lanes ended start them again (Jobs.append).
            while True:
                await asyncio.gather(*(self._side(number, job, lane(i)) for i in range(lanes)))
                if not self.going(number) or self.gone(library):
                    break
                left = self.jobs.next_unit(number) or self._kept_again(number, job)
                if not left and await self._ended(number, job):
                    break
        finally:
            self.waiting.pop(number, None)
            for key in keys.values():
                stopped = self.workers.pop(key, None)
                if stopped is not None:
                    await self._put_away(stopped)

    async def call(
        self, key: str, kind: str, subject: str, params: Mapping[str, Any]
    ) -> tuple[str, Any, dict[str, int]]:
        """One unit outside any job, on a worker of its own (`key`), one at a time; the
        worker stops when it is done. Nothing of it shows on the Jobs page."""
        async with self.calls:
            worker = self._worker()
            self.workers[key] = worker
            try:
                return await worker.run(kind, subject, params)
            finally:
                self.workers.pop(key, None)
                await self._put_away(worker)

    async def ask(
        self, key: str, kind: str, subject: str, params: Mapping[str, Any]
    ) -> tuple[str, Any, dict[str, int]]:
        """A unit outside any job that the user waits for, its requests ahead of every
        job's; its worker (`key`) stays a while for the next. Given up, it still ends
        before that worker is asked again."""
        return await asyncio.shield(asyncio.create_task(self._ask(key, kind, subject, params)))

    async def _ask(
        self, key: str, kind: str, subject: str, params: Mapping[str, Any]
    ) -> tuple[str, Any, dict[str, int]]:
        async with self.asking.setdefault(key, asyncio.Lock()):
            if (timer := self.leaving.pop(key, None)) is not None:
                timer.cancel()
            if key not in self.workers:
                self.workers[key] = self._worker(urgent=True)
            outcome = await self.workers[key].run(kind, subject, params)
            if outcome[1] == STOPPED:
                await self._leaves(key)
            else:
                self.leaving[key] = asyncio.get_running_loop().call_later(
                    STAYS, lambda: asyncio.ensure_future(self._leaves(key))
                )
            return outcome

    async def _leaves(self, key: str) -> None:
        """A worker that stayed for the next question goes."""
        self.leaving.pop(key, None)
        worker = self.workers.pop(key, None)
        if worker is not None:
            await self._put_away(worker)

    async def stop(self) -> None:
        """Stop with the service. The unit in progress is abandoned, and done again at
        the next start. Every worker is told at once, and they end side by side: one after
        the other, a few busy ones took longer than Docker waits. In threads, so that one in
        the middle of a file still gets its answers and can finish it."""
        for timer in self.leaving.values():
            timer.cancel()
        self.leaving.clear()
        tasks = list(self.running.values())
        for task in tasks:
            task.cancel()
        workers = list(self.workers.values())
        self.workers.clear()
        if workers:
            loop = asyncio.get_running_loop()
            with ThreadPoolExecutor(len(workers), "stop") as side_by_side:
                await asyncio.gather(
                    *(loop.run_in_executor(side_by_side, worker.stop) for worker in workers)
                )
        await asyncio.gather(*tasks, return_exceptions=True)


SCHEDULER_KEY = web.AppKey("scheduler", Scheduler)

# What a job's albums came to, as the log says it.
CAME = {
    "applied": "written",
    "not applied": "not written",
    "undone": "put back",
    "partly undone": "put back in part",
    "not undone": "not put back",
    "proposed": "found",
    "edited": "worked out",
    "not edited": "left as they are",
    "nothing": "with nothing to add",
    "waiting": "busy, taken up later",
    "review": "to pick a release for",
    "picked": "release looked up",
    "empty": "with no tracks to read",
    "partly deleted": "deleted in part",
    "plays": "playing from beginning to end",
    "broken": "with files that don't play",
    "hurt": "damaged, though they play",
    "refused": "left as they are",
}


def _done_there(job: Mapping[str, Any], outcome: str, detail: Any) -> bool:
    """Whether a unit wrote an album, so that its library's folder was there: it may be empty
    now, as the last album was moved out of it. Not so for one put back: a copy that isn't
    there counts as taken away."""
    done = outcome == "done" and isinstance(detail, dict) and detail.get("state") == "applied"
    return bool(done and job["kind"] == "apply")


async def _not_asked(_host: str) -> bool:
    return False


def given_up(job: Mapping[str, Any]) -> str:
    """Why a unit is given up on whose worker the system stopped each time."""
    return GIVEN_UP.format(job_names.unit_of(str(job["kind"])))


async def _given_up(job: dict[str, Any], _subject: str) -> tuple[str, Any]:
    """Without the service, a unit given up on leaves nothing."""
    return "failed", given_up(job)


async def _nothing_held(_job: dict[str, Any], _subject: str | None) -> None:
    """Without the service, no job's units hold anything."""


def _head(job: Mapping[str, Any]) -> str:
    return str(job["library"]).split(":")[0]


def _library_of(job: dict[str, Any]) -> dict[str, int]:
    """A job's library by number, for its entries: its queue's head ('3', '3:sound')."""
    head = str(job.get("library", "")).split(":")[0]
    return {"library": int(head)} if head.isdigit() else {}


def progress(
    jobs: Jobs, limiter: Limiter, job: dict[str, Any], needs: Collection[str] = ()
) -> dict[str, Any]:
    """An unfinished job's progress per service (Phase 8, M12): the requests made, those
    left at the job's own average per album, the gap the limiter keeps now, and the time
    that leaves; and the job's time left at the pace of its last albums."""
    units = job["units"]
    done = units["done"] + units["failed"]
    left_units = units["total"] - done
    grouped: dict[str, dict[str, Any]] = {}
    for host, asked in jobs.requests(job["id"]).items():
        name = limiter.names.get(host) or service_name(host)
        entry = grouped.setdefault(name, {"done": 0, "hosts": []})
        entry["done"] += asked
        entry["hosts"].append(host)
    services = []
    for name, entry in grouped.items():
        lanes = [limiter.lanes[h] for h in entry["hosts"] if h in limiter.lanes]
        every = max((lane.interval for lane in lanes), default=limiter.base(entry["hosts"][0]))
        base = max((lane.base for lane in lanes), default=every)
        left = round(entry["done"] / done * left_units) if done else None
        # Refused lately, or still waiting longer than its limit since a refusal.
        busy = any(limiter.refused_lately(h) for h in entry["hosts"]) or every > base * 1.01
        # Until when it asked not to be asked again, where it said so.
        until = max((u for h in entry["hosts"] if (u := limiter.until(h))), default=None)
        services.append(
            {
                "name": name,
                "done": entry["done"],
                "left": left,
                "every": every,
                "busy": busy or until is not None,
                "until": datetime.fromtimestamp(until, UTC).isoformat() if until else None,
                "seconds_left": None if busy or left is None or every <= 0 else round(left * every),
            }
        )
    # What its unit waits for now, whether or not it has asked it anything that was counted.
    waiting = limiter.waiting_for(job["id"], needs)
    for name in waiting:
        found = next((s for s in services if s["name"] == name), None)
        if found is None:
            services.append(
                {
                    "name": name,
                    "done": 0,
                    "left": None,
                    "every": 0,
                    "busy": False,
                    "until": None,
                    "seconds_left": None,
                    "waiting": True,
                }
            )
        else:
            found["waiting"] = True
    pace = jobs.recent(job["id"], max(20, min(400, done // 5)))
    return {
        "services": services,
        "waiting_for": waiting,
        "seconds_left": round(pace * left_units) if pace is not None else None,
    }


def _decorated(scheduler: Scheduler, job: dict[str, Any]) -> None:
    """What a job that is listed says beyond its record: how far it is, what it waits for."""
    # What a job is to write of folders of loose tracks is its own, and long.
    job["params"].pop("sort", None)
    if job["state"] not in ("queued", "running", "paused"):
        return
    # What a job that runs needs is asked of what answers for it, or doesn't.
    wants = scheduler.needs(job) if job["state"] == "running" else ()
    job.update(progress(scheduler.jobs, scheduler.slots.limiter, job, wants))
    if job["id"] in scheduler.halted:
        # Paused by itself, though that couldn't be kept yet.
        job["state"] = "paused"
        job["params"]["why"] = scheduler.halted[job["id"]]
    if scheduler.current.get(job["id"]) and job["state"] == "running":
        # What it is on now, named as the screens name it.
        job["now"] = scheduler.describe(job, list(scheduler.current[job["id"]]))
    if job["id"] in scheduler.found:
        job["found"] = len(scheduler.found[job["id"]])
    # How many it runs at once, what it left for later, and how many of its albums
    # changed under it and are proposed again now (rc.21 findings).
    if (at := scheduler.at(job)) is not None:
        job["at"] = at
    if again := len(scheduler.again.get(job["id"], ())):
        job["again"] = again
    if job["id"] in scheduler.waiting:
        # Held by its schedule: the time it carries on, or "" while paused (0047).
        job["waiting"] = scheduler.waiting[job["id"]]
    if job["id"] in scheduler.away:
        # Its library's folder isn't there: why it waits, in words.
        job["away"] = scheduler.away[job["id"]]
    if job["id"] in scheduler.unanswered:
        # A service it needs doesn't answer: it asks again by itself.
        job["unanswered"] = scheduler.unanswered[job["id"]].says
    elif silent := scheduler.slots.limiter.silent_for(job["id"], wants):
        # Its unit asked a service and has heard nothing for a good while.
        job["unanswered"] = f"{silent[0]} isn’t answering. It carries on by itself once it does."


def _undecorated(_: Exception) -> None:
    """What a job is left as where its progress couldn't be worked out."""


async def list_jobs(request: web.Request) -> web.Response:
    scheduler = request.app[SCHEDULER_KEY]
    shown = [job for job in scheduler.jobs.shown() if not scheduler.gone(job["library"])]
    for job in shown:
        # One whose progress can't be worked out is listed as it was kept, and the rest are
        # as they are.
        alone(
            partial(_decorated, scheduler, job),
            _undecorated,
            log,
            "A job's progress couldn't be worked out",
            job["id"],
        )
    return web.json_response({"jobs": shown, **scheduler.jobs.facts()})


async def change_job(request: web.Request) -> web.Response:
    """Pause, resume or cancel a job. The unit in progress always finishes."""
    scheduler = request.app[SCHEDULER_KEY]
    await read_json(request, {})
    number, action = int(request.match_info["id"]), request.match_info["action"]
    state = "paused" if number in scheduler.halted else scheduler.jobs.state(number)
    if state is None:
        return refuse("not found", NO_JOB, 404)
    allowed = {
        "pause": ("queued", "running"),
        "resume": ("paused",),
        "cancel": ("queued", "running", "paused"),
    }
    if state not in allowed[action]:
        now = {
            "finished": "has finished",
            "cancelled": "was cancelled",
            "paused": "is paused already",
            "running": "is running",
            "queued": "waits to run",
        }.get(state, "has changed")
        verb = {"pause": "paused", "resume": "resumed", "cancel": "cancelled"}[action]
        return refuse(
            "state", f"that job {now}, so it can’t be {verb}. Reload the page.", 409, state=state
        )
    await scheduler.change(number, action)
    return web.json_response({"job": scheduler.jobs.get(number)})


# What a unit came to, as the sheet of the action it is of counts it (decision 0107).
# Written: it did what it was asked, also for an Undo (put back) or a deletion; the states a
# kind of job ends in are all told here or in the sets below, so that none is counted a failure
# that isn't (tests/unit/test_job_states.py).
_WROTE = frozenset(
    {
        "applied", "written", "removed", "undone", "edited", "deleted",
        "analysed", "downloaded", "looked", "proposed", "found",
    }
)  # fmt: skip
WITHOUT = frozenset({"nothing", "no old tags", "already named"})
# Ended, but not all of what was asked: counted as not done, with what stayed as the reason.
IN_PART = frozenset({"partly undone", "partly deleted", "part"})
# What a check found: it writes nothing, so none of these failed.
CHECKED = frozenset({"plays", "broken", "hurt"})
# Not run yet: held for a later try.
HELD = frozenset({"waiting"})
# What a look-up (Identify) came to: it writes nothing, so none of these failed.
IDENTIFIED = frozenset({"sure", "review", "picked", "skipped", "empty", "left", "up to date"})
# How many albums a reason names, and how many it can be tried again for.
_NAMED = 3


_OF_A_FILE = re.compile(r".{1,300}?\.\w{2,5}: (.+)", re.DOTALL)
_REASONS = 12
# What a reason says where a write failed and not all of it could be undone (applying._failed).
_NOT_BACK = "couldn’t be put back"


def stayed(units: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """How many files, but for music, an action left in the folders their albums had
    (applying._told_rest), and how many of these are artists', which the new names have no folder
    for. Each folder once: several albums may leave it, each with less in it than the one
    before."""
    least: dict[str, tuple[int, str]] = {}
    for unit in units:
        result = unit["result"] if isinstance(unit["result"], dict) else {}
        for folder, (n, why) in (result.get("rest") or {}).items():
            if folder not in least or n <= least[folder][0]:
                least[folder] = (int(n), str(why))
    # Each says what is anywhere in it, a folder told of itself too: no file counts twice.
    for folder in sorted(least, key=len, reverse=True):
        around = [f for f in least if f != folder and folder.startswith(f"{f}/")]
        for f in around:
            least[f] = (max(least[f][0] - least[folder][0], 0), least[f][1])
    return {
        "files": sum(n for n, why in least.values() if why != "names"),
        "artists": sum(n for n, why in least.values() if why == "names"),
    }


def unread_lists(units: Iterable[Mapping[str, Any]]) -> list[str]:
    """The cue sheets and playlists that couldn't be opened, and so name an album's files as they
    were called (applying._lists_renamed), each by its place in the library."""
    out = []
    for unit in units:
        result = unit["result"] if isinstance(unit["result"], dict) else {}
        at = str(result.get("to") or unit["subject"])
        out += [f"{at}/{name}" for name in result.get("unread_lists") or []]
    return out


def came(units: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """What an action's albums or artists came to: how many written, without anything to
    write, kept in the curator or not written, and of these how many have files that couldn't
    be put back; and why, each reason with those it is for."""
    # owners: files another user put there, which are the curator's since they were written.
    kinds = ("written", "without", "kept", "failed", "changed", "left", "owners")
    counts = dict.fromkeys(kinds, 0)
    whys: dict[tuple[str, str], list[str]] = {}
    whole: dict[tuple[str, str], str] = {}
    told: list[Mapping[str, Any]] = []
    for unit in units:
        result = unit["result"] if isinstance(unit["result"], dict) else {}
        state = result.get("state")
        if unit["state"] == "pending":
            counts["left"] += 1
            continue
        if state in IDENTIFIED | CHECKED and unit["state"] != "failed":
            continue
        if state in HELD and unit["state"] != "failed":
            counts["left"] += 1
            continue
        if state in _WROTE:
            counts["owners"] += int(result.get("owners") or 0)
        if isinstance(result.get("groups"), list):
            # A mixed folder, told by each group asked for of it and not as one.
            told += result["groups"]
            continue
        if state in _WROTE:
            counts["written"] += 1
            continue
        kind = "without" if state in WITHOUT else "kept" if state == "kept" else "failed"
        counts[kind] += 1
        why = plain(str(unit["error"] or "")) if unit["state"] == "failed" else ""
        # What stayed of an Undo that went back in part is its reason.
        left = " ".join(str(x) for x in result.get("left") or [])
        why = why or str(result.get("reason") or left or "No reason was given.")
        part = bool(result.get("part") or state == "partly undone" or _NOT_BACK in why)
        counts["changed"] += kind == "failed" and part
        # The same reason for many albums is one, though each names its own file.
        named = _OF_A_FILE.match(why)
        key = (kind, named[1][0].upper() + named[1][1:] if named else why)
        whole.setdefault(key, why)
        whys.setdefault(key, []).append(str(unit["subject"]))
    sort = _of_groups(told)
    for g in told:
        if g["why"]:
            kind = "part" if g["went"] else "none"
            why = str(g["why"])
            whole.setdefault((kind, why), why)
            whys.setdefault((kind, why), []).append(str(g["title"] or "single songs"))
    if told:
        counts["written"] += sort["albums"]
        counts["failed"] += sort["not"]
    rows = []
    for kind in ("failed", "kept", "without", "part", "none"):
        mine = sorted((r for r in whys.items() if r[0][0] == kind), key=lambda r: -len(r[1]))
        rows += mine[:_REASONS]
        # Many albums, each with a reason of its own: the first dozen, and the rest as one.
        if rest := [s for _, subjects in mine[_REASONS:] for s in subjects]:
            rows.append(((kind, "Other reasons, each for an album or a few."), rest))
    return {
        **counts,
        **({"part": sort["part"], "songs": sort["songs"]} if told else {}),
        "stayed": stayed(units),
        "unread_lists": unread_lists(units),
        "whys": [
            {
                "kind": kind,
                "why": whole.get((kind, why), why) if len(subjects) == 1 else why,
                "n": len(subjects),
                "subjects": subjects,
                # Albums of mixed folders are told by their titles.
                **({"names": subjects[:_NAMED]} if kind in ("part", "none") else {}),
            }
            for (kind, why), subjects in rows
        ],
    }


def _of_groups(groups: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """What the groups asked for of mixed folders came to: albums written whole or in part, of
    these how many in part, albums none of which was, and single songs written."""
    out = {"albums": 0, "part": 0, "not": 0, "songs": 0}
    for g in groups:
        if g["kind"] == "songs":
            out["songs"] += int(g["went"])
        elif g["went"]:
            out["albums"] += 1
            out["part"] += g["went"] < g["asked"]
        else:
            out["not"] += 1
    return out


async def job_came(request: web.Request) -> web.Response:
    scheduler = request.app[SCHEDULER_KEY]
    number = int(request.match_info["id"])
    job = scheduler.jobs.get(number)
    if job is None or scheduler.gone(job["library"]):
        return refuse("not found", NO_JOB, 404)

    def gather() -> dict[str, Any]:
        found = came(scheduler.jobs.results(number))
        for why in found["whys"]:
            if "names" not in why:
                why["names"] = alone(
                    partial(scheduler.describe, job, why["subjects"][:_NAMED]),
                    lambda _: [],
                    log,
                    "A job's albums couldn't be named",
                    number,
                )
        return found

    return web.json_response(await asyncio.to_thread(gather))


async def job_units(request: web.Request) -> web.Response:
    """A job's units and what each returned: what a job report lists."""
    jobs = request.app[SCHEDULER_KEY].jobs
    number = int(request.match_info["id"])
    job = jobs.get(number)
    if job is None:
        return refuse("not found", NO_JOB, 404)
    called = request.app[SCHEDULER_KEY].called

    def units() -> dict[str, Any]:
        found = jobs.results(number)
        names = alone(
            lambda: called(job, [u["subject"] for u in found]),
            lambda _: {},
            log,
            "A job's albums couldn't be named",
            number,
        )
        return {
            # What is kept with one that isn't done is the curator's own (Jobs.kept_with).
            "units": [
                {**u, "name": names.get(u["subject"])}
                | ({"result": None} if u["state"] == "pending" else {})
                for u in found
            ],
            # What its albums took with them, and why others weren't written (0104, 0105).
            "carried": jobs.carried(number),
            "stayed": stayed(found),
            "unread_lists": unread_lists(found),
            "whys": [{"code": code, "n": n} for code, n in jobs.whys(number)],
        }

    return await worked_out(request, units, lasting=True)


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/jobs", list_jobs)
    app.router.add_get(r"/api/jobs/{id:\d+}/units", job_units)
    app.router.add_get(r"/api/jobs/{id:\d+}/came", job_came)
    app.router.add_post(r"/api/jobs/{id:\d+}/{action:pause|resume|cancel}", change_job)
