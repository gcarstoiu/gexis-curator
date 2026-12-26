# SPDX-License-Identifier: GPL-3.0-or-later
"""A library removed from the curator (decision 0091): everything the curator keeps of it
goes, and its music is never touched. What only reads or looks up for it stops by itself; a
write under way ends first, since the file it is on would be left half told: also the album a
cancelled job is finishing, which was cut off (the review of release candidate 31). Its watched
folder goes with it, and the folders its music comes from (0092), one of which can also go
alone; its profile stays.

It is gone for everyone at once (0093); what was kept of it goes after, a little at a time
and in a thread, since a large library's records take minutes on a slow disk."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import sqlite3
import threading
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any

from aiohttp import web

from . import job_names
from .apply import APPLY_KEY
from .artists import ARTISTS_KEY
from .body import NO_LIBRARY, read_json, refuse
from .covers import COVERS_KEY
from .editing import UPLOADS_KEY, prune_uploads
from .jobs import SCHEDULER_KEY, Scheduler
from .library import SERVICE_KEY, Libraries
from .watch import WATCH_KEY

log = logging.getLogger(__name__)

# Jobs that write into music files, or beside them: never cut short.
WRITES = frozenset({"apply", "undo", "delete-copies", "artist-files", "album-artist"})
# How long a removal waits for the album a cancelled job is finishing before it says so, and
# how long after that first time it goes ahead all the same (seconds).
PATIENCE = 20.0
LONGEST = 600.0
# How many rows go at a time: as many as go in about this long (seconds), at most this many.
# A change made meanwhile waits for them.
QUICK = 0.05
STEP = 2000
# How long until clearing the records is tried again where it failed (seconds).
RETRY = 60.0
# How long an album that is being put back is waited for, on a disk that may not answer
# (seconds).
PUT_BACK = 600.0
# How long the service, as it stops, waits for the thread that clears them (seconds).
PATIENT = 3.0
# The tables whose rows can be many: emptied in steps, before the library's row takes the rest.
LONG = ("files", "folders", "proposals", "undo", "sound", "lyrics")
_STAGED = re.compile(r"[0-9a-f]{64}\.jpg")


@dataclass(frozen=True)
class Going:
    """A library to remove, and those kept for it, by their numbers."""

    ids: tuple[int, ...]

    def has(self, queue: object) -> bool:
        """Whether a job's queue ('3', '3:sound') is one of theirs."""
        return str(queue).split(":")[0] in {str(i) for i in self.ids}


def going(libraries: Libraries, library: int) -> Going:
    rows = libraries.conn.execute(
        "SELECT id FROM libraries WHERE watched_for = ? OR source_for = ? ORDER BY id",
        (library, library),
    ).fetchall()
    return Going((library, *(int(r[0]) for r in rows)))


def unfinished(conn: sqlite3.Connection, all_of: Going) -> list[tuple[int, str]]:
    """Their jobs that run, wait or are paused: number and kind."""
    return [
        (int(number), str(kind))
        for number, kind, queue in conn.execute(
            "SELECT id, kind, library FROM jobs WHERE state IN ('queued', 'running', 'paused')"
            " ORDER BY id"
        )
        if all_of.has(queue)
    ]


def writing(
    scheduler: Scheduler | None, conn: sqlite3.Connection, all_of: Going
) -> tuple[int, bool] | None:
    """The job of theirs that is writing an album now, if one is; and whether it was cancelled,
    and only finishes that album."""
    for number, on in (scheduler.current if scheduler is not None else {}).items():
        row = conn.execute("SELECT kind, library, state FROM jobs WHERE id = ?", (number,))
        kind, queue, state = row.fetchone() or ("", "", "")
        if on and kind in WRITES and all_of.has(queue):
            return number, state == "cancelled"
    return None


def _counted(libraries: Libraries, all_of: Going) -> dict[str, Any]:
    """What goes: the folders read, the albums that can still be undone, and the artists one of
    whose pictures took the place of the user's own, which only Put back brings back."""
    marks = ", ".join("?" * len(all_of.ids))
    one = libraries.conn.execute
    return {
        "folders": one(
            f"SELECT COUNT(*) FROM folders WHERE library_id IN ({marks})",  # noqa: S608
            all_of.ids,
        ).fetchone()[0],
        "undo": one(
            "SELECT COUNT(DISTINCT library_id || ':' || folder) FROM undo"  # noqa: S608
            f" WHERE state IN ('kept', 'written') AND library_id IN ({marks})",
            all_of.ids,
        ).fetchone()[0],
        "replaced": sorted(
            str(name or "An artist")
            for (name,) in one(
                "SELECT COALESCE(NULLIF(json_extract(detail, '$.name'), ''),"  # noqa: S608
                " json_extract(detail, '$.facts.name')) FROM artists"
                f" WHERE library_id IN ({marks}) AND json_array_length(detail, '$.replaced') > 0",
                all_of.ids,
            )
        ),
    }


async def show_removal(request: web.Request) -> web.Response:
    """What removing a library would take with it, for its sheet."""
    service = request.app[SERVICE_KEY]
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None or library.get("watched_for"):
        return refuse("not found", NO_LIBRARY, 404)
    all_of = going(service.libraries, library["id"])
    jobs = unfinished(service.libraries.conn, all_of)
    busy = writing(request.app.get(SCHEDULER_KEY), service.libraries.conn, all_of)
    # One that was cancelled is waited for as the library is removed.
    named = service.jobs.get(busy[0]) if busy is not None and not busy[1] else None
    watched = service.libraries.watcher(library["id"])
    return web.json_response(
        {
            **await asyncio.to_thread(_counted, service.libraries, all_of),
            "watched": watched["folder"] if watched else None,
            "sources": [s["folder"] for s in service.libraries.sources(library["id"])],
            "jobs": len(jobs),
            "writing": job_names.said(named["name"]) if named else None,
        }
    )


class Removals:
    """The libraries removed whose records are still going, one after another; after a
    restart, it carries on with them."""

    def __init__(self, app: web.Application) -> None:
        self.app = app
        self.libraries: Libraries = app[SERVICE_KEY].libraries
        self.wake = asyncio.Event()
        # The service is stopping: what is left goes after its next start.
        self.stopping = threading.Event()
        # When a removal first met each cancelled job that was still at an album.
        self.asked: dict[int, float] = {}
        # Held by the thread that clears them, which ends between two steps.
        self.clearing = threading.Lock()

    @property
    def scheduler(self) -> Scheduler:
        return self.app[SCHEDULER_KEY]

    async def finished(self, all_of: Going) -> tuple[int, bool] | None:
        """Wait a while for the album a cancelled job of theirs is finishing. What is writing
        after that; None too for one that has been at it so long that its disk doesn't
        answer any more, or the library could never go."""
        scheduler, conn = self.app.get(SCHEDULER_KEY), self.libraries.conn
        until = time.monotonic() + PATIENCE
        while (busy := writing(scheduler, conn, all_of)) is not None and busy[1]:
            since = self.asked.setdefault(busy[0], time.monotonic())
            if time.monotonic() - since > LONGEST:
                return None
            if time.monotonic() > until:
                break
            await asyncio.sleep(0.1)
        return busy

    def begin(self, all_of: Going) -> None:
        """Gone for everyone; its jobs are cancelled, and the rest is left to run()."""
        self._cancel(all_of)
        self.libraries.leave(all_of.ids)
        for each in all_of.ids:
            self.app[WATCH_KEY].forget(each)
        self.scheduler.jobs.changed(None)
        self.wake.set()

    def _cancel(self, all_of: Going) -> None:
        for number, _kind in unfinished(self.libraries.conn, all_of):
            self.scheduler.jobs.set_state(number, "cancelled")
        self.scheduler.repace()

    async def run(self) -> None:
        while True:
            self.wake.clear()
            if self.libraries.leaving:
                all_of = Going(tuple(sorted(self.libraries.leaving)))
                try:
                    await self._clear(all_of)
                except Exception:
                    # Kept in the settings: tried again in a while, at the next removal, or start.
                    log.exception("The records of removed libraries couldn't be cleared")
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(self.wake.wait(), timeout=RETRY)
                    continue
            if not self.wake.is_set():
                await self.wake.wait()

    async def _clear(self, all_of: Going) -> None:
        began = time.monotonic()
        await self._stopped(all_of)
        self._cancel(all_of)  # one that was being added as the library went
        await self._stopped(all_of)
        rows = await asyncio.to_thread(self._held, self._emptied, all_of)
        for each in all_of.ids:
            self.libraries.remove(each)
        await asyncio.to_thread(self._held, _tidied, self.app)
        await asyncio.to_thread(self.app[COVERS_KEY].forget, set(all_of.ids))
        for each in all_of.ids:
            log.info(
                "Library %d: what was kept of it is cleared, %d rows in %.1f s",
                each,
                rows,
                time.monotonic() - began,
                extra={"library": each},
            )

    async def _stopped(self, all_of: Going) -> None:
        """Its workers stopped, and nothing of it in progress: what a worker hands back
        meanwhile is kept for no one (Scheduler.gone)."""
        scheduler = self.scheduler
        # An album that a cancelled job was cut off at is put back whole first (letting_go.py).
        until = time.monotonic() + PUT_BACK
        while time.monotonic() < until and self._putting_back(all_of):
            await asyncio.sleep(0.1)
        # The scheduler itself lets go of a worker that stopped (Scheduler._units).
        workers = [w for key, w in scheduler.workers.items() if all_of.has(key.split("#")[0])]
        await asyncio.gather(*(asyncio.to_thread(w.stop) for w in workers))
        while any(all_of.has(queue) for queue in scheduler.running):
            await asyncio.sleep(0.05)

    def _putting_back(self, all_of: Going) -> bool:
        scheduler = self.scheduler
        ended = [n for n, on in scheduler.current.items() if on and n not in scheduler.under_way]
        return any(all_of.has((scheduler.jobs.get(n) or {}).get("library")) for n in ended)

    def _held[A, B](self, what: Callable[[A], B], of: A) -> B:
        with self.clearing:
            return what(of)

    def ended(self) -> None:
        """Waits for the thread to end, before the database is closed."""
        if self.clearing.acquire(timeout=PATIENT):
            self.clearing.release()

    def _emptied(self, all_of: Going) -> int:
        """The rows of the long tables, and the jobs with what they came to, in a thread: on
        its own connection, so what is only read never waits for them."""
        conn = self.libraries.conn
        rows = 0
        # Nothing here has to be on the disk at once: what a power cut brings back goes again.
        conn.execute("PRAGMA synchronous = NORMAL")
        try:
            for library in all_of.ids:
                for table in LONG:
                    rows += self._delete(conn, table, "library_id", library)
            for number, queue in conn.execute("SELECT id, library FROM jobs").fetchall():
                if all_of.has(queue):
                    rows += self._delete(conn, "units", "job_id", int(number))
                    rows += self._delete(conn, "jobs", "id", int(number))
        finally:
            conn.execute("PRAGMA synchronous = FULL")
        return rows

    def _delete(self, conn: sqlite3.Connection, table: str, column: str, value: int) -> int:
        """A table's rows of one library or job, some at a time."""
        rows, step = 0, min(50, STEP)
        while not self.stopping.is_set():
            began = time.monotonic()
            gone = conn.execute(
                f"DELETE FROM {table} WHERE rowid IN"  # noqa: S608
                f" (SELECT rowid FROM {table} WHERE {column} = ? LIMIT ?)",
                (value, step),
            ).rowcount
            rows += gone
            if gone < step:
                break
            took = time.monotonic() - began
            time.sleep(min(took, 0.2))  # room for what others write meanwhile
            if took < QUICK / 2:
                step = min(step * 2, STEP)
            elif took > QUICK * 2:
                step = max(step // 2, 1)
        return rows


def _tidied(app: web.Application) -> None:
    """What was kept for it in the data folder and nothing else needs: undo's images,
    uploaded covers and artists' pictures."""
    service = app[APPLY_KEY]
    service.undo.prune(service.undoing())
    prune_uploads(app[UPLOADS_KEY], set().union(*service.proposals.uploads().values()))
    conn, staging = service.libraries.conn, app[ARTISTS_KEY].staging
    if not staging.is_dir():
        return
    used = {
        match
        for (detail,) in conn.execute("SELECT detail FROM artists")
        for match in _STAGED.findall(str(detail))
    }
    for path in staging.iterdir():
        if _STAGED.fullmatch(path.name) and path.name not in used:
            path.unlink(missing_ok=True)


async def remove_library(request: web.Request) -> web.Response:
    """Forget a library. No file of its folders is read, written or removed by this."""
    service = request.app[SERVICE_KEY]
    await read_json(request, {})
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if library.get("watched_for"):
        return refuse(
            "watched",
            "a watched folder is turned off in the settings of the library it is watched for.",
            409,
        )
    all_of = going(service.libraries, library["id"])
    removals = request.app[REMOVALS_KEY]
    busy = await removals.finished(all_of)
    if busy is not None and busy[1]:
        return refuse(
            "finishing",
            "one of its albums is still being finished. Remove the library once that is done: "
            "a large album takes a while on a slow disk.",
            409,
        )
    if busy is not None:
        return refuse(
            "writing",
            "files of it are being written now. Wait until that has finished, or pause it in "
            "Jobs, then remove the library.",
            409,
        )
    removals.begin(all_of)
    log.info("Library %d removed from the curator", library["id"], extra={"library": library["id"]})
    return web.json_response({"removed": library["id"], "profile": library["profile"]})


REMOVALS_KEY = web.AppKey("removals", Removals)


def lifecycle() -> Callable[[web.Application], AsyncIterator[None]]:
    async def run(app: web.Application) -> AsyncIterator[None]:
        app[SCHEDULER_KEY].gone = lambda queue: (
            (head := queue.split(":")[0]).isdigit()
            and int(head) in app[SERVICE_KEY].libraries.leaving
        )
        task = asyncio.create_task(app[REMOVALS_KEY].run())
        yield
        app[REMOVALS_KEY].stopping.set()
        task.cancel()
        await asyncio.to_thread(app[REMOVALS_KEY].ended)

    return run


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/removal", show_removal)
    app.router.add_post(r"/api/libraries/{id:\d+}/remove", remove_library)
