# SPDX-License-Identifier: GPL-3.0-or-later
"""A library removed from the curator (decision 0091): everything the curator keeps of it
goes, and its music is never touched. What only reads or looks up for it stops by itself; a
write under way ends first, since the file it is on would be left half told. Its watched
folder goes with it, and the folders its music comes from (0092), one of which can also go
alone; its profile stays."""

from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
import time
from collections.abc import Iterable
from dataclasses import dataclass

from aiohttp import web

from . import job_names
from .apply import APPLY_KEY
from .artists import ARTISTS_KEY
from .body import NO_LIBRARY, read_json, refuse
from .db import relaxed
from .editing import UPLOADS_KEY, prune_uploads
from .jobs import SCHEDULER_KEY, Scheduler
from .library import SERVICE_KEY, Libraries
from .watch import WATCH_KEY

log = logging.getLogger(__name__)

# Jobs that write into music files, or beside them: never cut short.
WRITES = frozenset({"apply", "undo", "delete-copies", "artist-files", "album-artist"})
# How long reading and look-ups get to stop (seconds); and how many rows go at a time,
# between which the screens are answered (decision 0088).
PATIENCE = 20.0
STEP = 2000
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


def writing(scheduler: Scheduler | None, jobs: Iterable[tuple[int, str]]) -> int | None:
    """The job among these that is writing an album now, if one is."""
    if scheduler is None:
        return None
    return next((n for n, kind in jobs if kind in WRITES and scheduler.current.get(n)), None)


def _counted(libraries: Libraries, all_of: Going) -> dict[str, int]:
    """What goes: the folders read, and the albums that can still be undone."""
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
    }


async def show_removal(request: web.Request) -> web.Response:
    """What removing a library would take with it, for its sheet."""
    service = request.app[SERVICE_KEY]
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None or library.get("watched_for"):
        return refuse("not found", NO_LIBRARY, 404)
    all_of = going(service.libraries, library["id"])
    jobs = unfinished(service.libraries.conn, all_of)
    busy = writing(request.app.get(SCHEDULER_KEY), jobs)
    named = service.jobs.get(busy) if busy is not None else None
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


async def _stopped(scheduler: Scheduler | None, jobs: list[int], all_of: Going) -> bool:
    """Every job of theirs cancelled, its worker stopped, and nothing of it in progress."""
    if scheduler is None:
        return True
    for number in jobs:
        scheduler.jobs.set_state(number, "cancelled")
        for told in scheduler.cancelled:
            told(number)
    scheduler.repace()
    # The scheduler itself lets go of a worker that stopped (Scheduler._units).
    workers = [w for key, w in scheduler.workers.items() if all_of.has(key.split("#")[0])]
    await asyncio.gather(*(asyncio.to_thread(w.stop) for w in workers))
    until = time.monotonic() + PATIENCE
    while any(all_of.has(queue) for queue in scheduler.running):
        if time.monotonic() > until:
            return False
        await asyncio.sleep(0.05)
    return True


async def _emptied(conn: sqlite3.Connection, all_of: Going) -> None:
    """Their rows, the long tables a step at a time, and their jobs with what they came to:
    another library is never taken for this one, as numbers aren't used again
    (Libraries.add), but the Jobs page would list a library that is gone."""
    for library in all_of.ids:
        for table in LONG:
            while True:
                with relaxed(conn):
                    gone = conn.execute(
                        f"DELETE FROM {table} WHERE rowid IN"  # noqa: S608
                        f" (SELECT rowid FROM {table} WHERE library_id = ? LIMIT ?)",
                        (library, STEP),
                    ).rowcount
                await asyncio.sleep(0)
                if gone < STEP:
                    break
    numbers = [
        int(n) for n, queue in conn.execute("SELECT id, library FROM jobs") if all_of.has(queue)
    ]
    for number in numbers:
        while True:
            with relaxed(conn):
                gone = conn.execute(
                    "DELETE FROM units WHERE rowid IN"
                    " (SELECT rowid FROM units WHERE job_id = ? LIMIT ?)",
                    (number, STEP),
                ).rowcount
            await asyncio.sleep(0)
            if gone < STEP:
                break
        conn.execute("DELETE FROM job_requests WHERE job_id = ?", (number,))
        conn.execute("DELETE FROM jobs WHERE id = ?", (number,))


def _tidied(app: web.Application) -> None:
    """What was kept for it in the data folder and nothing else needs: undo's images,
    uploaded covers and artists' pictures."""
    service = app[APPLY_KEY]
    service.undo.prune()
    kept = {
        str(p["chosen"]["cover_path"])
        for other in service.libraries.all(counts=False)
        for p in service.proposals.all(other["id"])
        if p["chosen"] and p["chosen"].get("cover_path")
    }
    prune_uploads(app[UPLOADS_KEY], kept)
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
    conn, scheduler = service.libraries.conn, request.app.get(SCHEDULER_KEY)
    all_of = going(service.libraries, library["id"])
    jobs = unfinished(conn, all_of)
    if writing(scheduler, jobs) is not None:
        return refuse(
            "writing",
            "files of it are being written now. Wait until that job has finished, or cancel it "
            "in Jobs, then remove the library.",
            409,
        )
    if not await _stopped(scheduler, [n for n, _ in jobs], all_of):
        return refuse(
            "busy", "something of it is still under way. Try again in a minute: see Jobs.", 409
        )
    # Gone for everyone from here on; a job that came meanwhile, as from its watched folder,
    # goes with it.
    service.libraries.leaving.update(all_of.ids)
    try:
        await _stopped(scheduler, [n for n, _ in unfinished(conn, all_of)], all_of)
        await _emptied(conn, all_of)
        for each in reversed(all_of.ids):
            service.libraries.remove(each)
    finally:
        service.libraries.leaving.difference_update(all_of.ids)
    for each in all_of.ids:
        request.app[WATCH_KEY].forget(each)
    await asyncio.to_thread(_tidied, request.app)
    log.info("Library %d removed from the curator", library["id"], extra={"library": library["id"]})
    return web.json_response({"removed": library["id"], "profile": library["profile"]})


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/removal", show_removal)
    app.router.add_post(r"/api/libraries/{id:\d+}/remove", remove_library)
