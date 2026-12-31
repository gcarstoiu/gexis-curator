# SPDX-License-Identifier: GPL-3.0-or-later
"""A library's watched folder for new music (decision 0056).

The watched folder is a library of its own, linked to the one it is watched for: mode
"move", its copies' folder that library's. It is looked at every so many minutes; an album
whose files have stopped changing is checked, then matched like any other, and a sure match
waits in the preview or is applied, as matching's settings say. Applied, it is tagged and
moved into the library by the library's names (apply.py); until then it stays where it is.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from aiohttp import web

from . import job_names
from .alone import aalone
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .jobs import SCHEDULER_KEY, Jobs, Scheduler
from .library import (
    FOLDER_TAKEN,
    SERVICE_KEY,
    Compared,
    Libraries,
    library_fault,
    resolve,
)
from .listing import Listing, Passed, walking
from .proposals import MatchService
from .undo import UndoStore

log = logging.getLogger(__name__)

# Minutes between looks, as the screens offer them; and the default.
EVERY = (1, 5, 15, 60)
DEFAULT_EVERY = 5
# A folder is taken once its files have not changed for this long (seconds); and the
# poller wakes this often to see which watched folders are due. Tests lower both.
SETTLE = 120.0
TICK = 15.0
# A folder with a file that can't be opened, or that can't be loaded at all, is tried again this
# often (seconds) while nothing in it changes: at every look, it made 288 checks a day.
TRY_AGAIN = 86400.0


@dataclass
class WatchService:
    libraries: Libraries
    jobs: Jobs
    matches: MatchService
    undo: UndoStore
    # When each watched library is next looked at (time.monotonic()), by its id.
    due: dict[int, float] = field(default_factory=dict)
    # Each album folder's listing as last seen, and since when it has looked that way.
    seen: dict[tuple[int, str], tuple[str, float]] = field(default_factory=dict)
    # As each folder was when it was last to be read, when that was, and by which check.
    tried: dict[tuple[int, str], tuple[str, float, int]] = field(default_factory=dict)
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    # Each watched library's last look, for the diagnostics (decision 0061): when (seconds
    # since the epoch), and how many album folders were there.
    looked: dict[int, tuple[float, int]] = field(default_factory=dict)
    # Why each watched library's albums can't go into theirs now, by the last look.
    held: dict[int, str | None] = field(default_factory=dict)

    def forget(self, library: int) -> None:
        """A library that is gone: nothing of its looks is kept."""
        self.due.pop(library, None)
        self.looked.pop(library, None)
        self.held.pop(library, None)
        for kept in (self.seen, self.tried):
            for key in [k for k in kept if k[0] == library]:
                del kept[key]

    def read(self, library: int, folder: str, as_it_is: str, now: float) -> bool:
        """Whether a folder was read as it is now, less than a day ago, or is about to be: not
        where its check was cancelled before it, or failed for it."""
        was, when, check = self.tried.get((library, folder), ("", now, 0))
        if was != as_it_is or now - when >= TRY_AGAIN:
            return False
        found = self.jobs.conn.execute(
            "SELECT 1 FROM units u JOIN jobs j ON j.id = u.job_id WHERE j.id = ? AND subject = ?"
            " AND (u.state = 'done' OR j.state IN ('queued', 'running', 'paused'))",
            (check, folder),
        ).fetchone()
        return found is not None

    def soon(self, library: int) -> None:
        """Look at this watched folder at once, as its next round would (decision 0065)."""
        self.due[library] = 0.0
        self.wake.set()

    def shown(self, library: dict[str, Any]) -> dict[str, Any]:
        """A library's watched folder as the screens get it."""
        linked = self.libraries.watcher(library["id"])
        if linked is None:
            nothing = {"folder": None, "every": DEFAULT_EVERY, "library": None}
            return {**nothing, "fault": None, "unopened": []}
        folder = Path(linked["folder"])
        fault = None
        if not folder.is_dir():
            fault = "The folder can’t be found. Check that it is still mounted."
        elif not os.access(folder, os.W_OK):
            fault = "The folder can’t be written to, so new albums can’t be moved out of it."
        elif why := self.held.get(linked["id"]):
            fault = f"New albums wait: {why}"
        return {
            "folder": linked["folder"],
            "every": int(linked["every"] or DEFAULT_EVERY),
            "library": linked["id"],
            "fault": fault,
            # Its files the disk doesn't give, or that no one but others may open.
            "unopened": self.libraries.refused(linked["id"]),
        }

    def busy(self, library: int) -> bool:
        return any(j["library"] == str(library) for j in self.jobs.runnable())

    def written(self, library: int) -> bool:
        """Albums of the watched folder written into the library that can still be put
        back: their undo records belong to the watched folder's library."""
        return bool(self.undo.jobs(library))

    def watched(self) -> list[dict[str, Any]]:
        return [
            lib
            for lib in self.libraries.all(counts=False)
            if lib.get("watched_for") and lib["mode"] == "move"
        ]


WATCH_KEY = web.AppKey("watch", WatchService)


def queue_match(
    service: WatchService, library: dict[str, Any], group: int | None = None
) -> int | None:
    """Match the watched folder's new and changed albums, as Match new music does; albums
    that failed or were skipped wait for the user, rather than being asked again on every
    look. group: the check it follows, which Jobs shows it with (rc.11 findings)."""
    matches = service.matches
    if not matches.on():
        return None
    if any(
        j["library"] == str(library["id"]) and j["kind"] == "match" for j in service.jobs.runnable()
    ):
        return None
    matches.settle(library["id"])
    folders = [f for f, why in matches.reasons(library).items() if why in ("new", "changed")]
    if not folders:
        return None
    return service.jobs.add(
        str(library["id"]),
        "match",
        folders,
        {
            "library": library["id"],
            "root": library["folder"],
            "threshold": matches.threshold(library["id"]),
            "apply": matches.applies(library["id"]),
            **({"group": group} if group is not None else {}),
        },
    )


def look(
    service: WatchService,
    library: dict[str, Any],
    found: dict[str, Listing],
    compared: Compared | None = None,
    changed: Mapping[str, int] | None = None,
) -> tuple[int | None, bool]:
    """Look at one watched folder, as walked: check the albums whose files have settled,
    or, with nothing new to read, match what the last check found. The job queued, if any,
    and whether an album was still changing. compared: the index beside it, if worked out;
    changed: when anything of its folders' files changed last, their rights too."""
    # Settled: its files' times are older than SETTLE, and its listing (names, sizes, times)
    # has looked the same for as long; a copy that keeps the files' own times passes the
    # first but not the second while it is still under way. A time ahead of the clock says
    # nothing: only the listing counts there.
    clock = time.time_ns()
    settled_before = clock - int(SETTLE * 1e9)
    now = time.monotonic()
    for folder, listing in found.items():
        mark = repr(sorted(listing.files.items()))
        was = service.seen.get((library["id"], folder))
        if was is None or was[0] != mark:
            service.seen[(library["id"], folder)] = (mark, now)
    for key in [k for k in service.seen if k[0] == library["id"] and k[1] not in found]:
        del service.seen[key]
        service.tried.pop(key, None)
    settled = {
        folder
        for folder, listing in found.items()
        if all(not settled_before < mtime <= clock for _size, mtime in listing.files.values())
        and now - service.seen[(library["id"], folder)][1] >= SETTLE
    }
    changing = len(settled) < len(found)
    read = [f for f in service.libraries.plan(library["id"], found, compared) if f in settled]
    # Not one that was read as it is now: a file of it can't be opened.
    as_it_is = {f: f"{found[f].files}{(changed or {}).get(f)}" for f in read}
    read = [f for f in read if not service.read(library["id"], f, as_it_is[f], now)]
    known = service.libraries.folders(library["id"])
    service.libraries.arriving[library["id"]] = found.keys() - set(known)
    if read:
        params = {"library": library["id"], "root": library["folder"]}
        job = service.jobs.add(str(library["id"]), "scan", read, params)
        service.tried.update({(library["id"], f): (as_it_is[f], now, job) for f in read})
        return job, changing
    _let_go(service, library["id"])
    return queue_match(service, library), changing


def _let_go(service: WatchService, library: int) -> None:
    """Once a check let albums go: a copy left where it is for one of them isn't any more."""
    if library in service.libraries.forgot:
        service.libraries.forgot.discard(library)
        service.matches.pairs(library)


def finished(service: WatchService) -> Callable[[Scheduler, dict[str, Any]], None]:
    """Told of each finished job: a watched folder's check is followed by its match; one of a
    library that the user said is empty, by forgetting what waits for its albums; and one that
    let albums go, by looking at what waits for those."""

    def done(scheduler: Scheduler, job: dict[str, Any]) -> None:
        if job["kind"] != "scan":
            return
        library = service.libraries.get(int(job["params"]["library"]))
        if library is not None and job["params"].get("emptied"):
            service.matches.settle(library["id"])
        if library is not None:
            _let_go(service, library["id"])
        if library is None or not library.get("watched_for"):
            return
        if queue_match(service, library, group=int(job["id"])) is not None:
            scheduler.poke()

    return done


def _seen(
    libraries: Libraries, library: dict[str, Any]
) -> tuple[dict[str, Listing], Compared, dict[str, int]]:
    """A watched folder walked, the index beside it, and when anything of the folders to be
    read changed last (look)."""
    passed, root = Passed(), Path(library["folder"])
    found = dict(walking(root, passed=passed))
    compared = libraries.compared(library["id"], found, passed)
    changed = {}
    for folder in compared.read:
        with contextlib.suppress(OSError):
            names = found[folder].files if folder in found else ()
            changed[folder] = max(
                ((root / folder / n).stat().st_ctime_ns for n in names), default=0
            )
    return found, compared, changed


async def _round(app: web.Application) -> None:
    service = app[WATCH_KEY]
    now = time.monotonic()
    for library in service.watched():
        # One library's trouble is told, and the others are looked at in the same round.
        await aalone(
            partial(_look_at, app, service, library, now),
            partial(_later, service, library, now),
            log,
            "A watched folder couldn't be looked at",
            library["id"],
        )


def _later(service: WatchService, library: dict[str, Any], now: float, _error: Exception) -> None:
    """A watched folder that couldn't be looked at is looked at again at its next time, not at
    every round."""
    service.due[library["id"]] = now + 60 * int(library["every"] or DEFAULT_EVERY)


async def _look_at(
    app: web.Application, service: WatchService, library: dict[str, Any], now: float
) -> None:
    """One watched folder's look, if it is due."""
    if service.due.get(library["id"], 0.0) > now or service.busy(library["id"]):
        return
    why = await asyncio.to_thread(service.libraries.why_not_into, library, False)
    service.held[library["id"]] = why
    if why or not Path(library["folder"]).is_dir():
        service.due[library["id"]] = now + 60 * int(library["every"] or DEFAULT_EVERY)
        return
    found, compared, changed = await asyncio.to_thread(_seen, service.libraries, library)
    job, changing = look(service, library, found, compared, changed)
    service.looked[library["id"]] = (time.time(), len(found))
    every = 60.0 * int(library["every"] or DEFAULT_EVERY)
    # An album still arriving is looked at again once it may have settled.
    service.due[library["id"]] = now + (min(every, SETTLE + 1) if changing else every)
    if job is not None:
        queued = service.jobs.get(job) or {}
        log.info(
            "Watched folder of library %d: job %d waits to run: %s",
            library["id"],
            job,
            job_names.said(queued["name"]) if queued else "a job",
            extra={"library": library["id"], "job": job},
        )
        if SCHEDULER_KEY in app:
            app[SCHEDULER_KEY].poke()


def poller() -> Callable[[web.Application], AsyncIterator[None]]:
    """Looks at the watched folders for the life of the service."""

    async def loop(app: web.Application) -> None:
        service = app[WATCH_KEY]
        while True:
            service.wake.clear()
            try:
                await _round(app)
            except Exception:
                log.exception("Looking at the watched folders failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(service.wake.wait(), timeout=TICK)

    async def run(app: web.Application) -> AsyncIterator[None]:
        task = asyncio.create_task(loop(app))
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    return run


async def show_watch(request: web.Request) -> web.Response:
    service = request.app[WATCH_KEY]
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    return web.json_response(service.shown(library))


async def set_watch(request: web.Request) -> web.Response:
    """Watch a folder for the library's new music, look at it this often, or stop (null)."""
    service = request.app[WATCH_KEY]
    body = await read_json(request, {"folder": object, "every": int})
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if library.get("watched_for") or library.get("source_for"):
        # New music goes into the library, never where its music comes from (0092).
        return refuse("watched", UNEXPECTED, 422)
    asked, every = body["folder"], body["every"]
    if isinstance(every, bool) or every not in EVERY:
        return refuse("every", "choose how often to look.", 422)
    if asked is not None and not isinstance(asked, str):
        return refuse("folder", UNEXPECTED, 422)
    linked = service.libraries.watcher(library["id"])
    folder = None
    if asked is not None:
        found = resolve(asked, request.app[SERVICE_KEY].folders)
        if found is None or not found[0].is_dir():
            return refuse(
                "folder",
                "that folder can’t be watched: it must be inside a mounted folder, and no system’s "
                "own, such as a recycle bin.",
                422,
            )
        folder = found[0]
        others = [
            lib
            for lib in service.libraries.all(counts=False)
            if linked is None or lib["id"] != linked["id"]
        ]
        fault, name = library_fault(folder, others)
        if fault:
            return refuse(fault, FOLDER_TAKEN[fault](name), 422, library=name)
        if not os.access(folder, os.W_OK):
            return refuse(
                "readonly",
                "that folder is mounted read-only, so albums can’t be moved out of it.",
                422,
            )
    if linked is not None and folder is not None and Path(linked["folder"]) == folder:
        service.libraries.watch(linked["id"], library["id"], every)
        service.due.pop(linked["id"], None)
        service.wake.set()
        log.info(
            "Library %d's watched folder: looked at every %d minutes",
            library["id"],
            every,
            extra={"library": library["id"]},
        )
        return web.json_response(service.shown(library))
    if linked is not None:
        # Another folder, or none: the old one's albums and what was found for them go,
        # unless some were written into the library and can still be put back.
        if service.busy(linked["id"]):
            return refuse(
                "busy",
                "a job of the watched folder is under way. Change this once it has finished: "
                "see Jobs.",
                409,
            )
        if service.written(linked["id"]):
            return refuse(
                "written",
                "albums from it were written into the library and can still be put back. Put "
                "them back, or clear the undo records in Settings → Undo, first.",
                409,
                reason="Albums from it were written into the library and can still be put back. "
                "Put them back or clear the undo records first.",
            )
        service.libraries.remove(linked["id"])
        service.forget(linked["id"])
        log.info(
            "Library %d's watched folder stopped", library["id"], extra={"library": library["id"]}
        )
    if folder is not None:
        made = service.libraries.add(folder, "move", Path(library["folder"]), library["players"])
        service.libraries.watch(made, library["id"], every)
        service.wake.set()
        log.info(
            "Library %d's watched folder set: library %d, looked at every %d minutes",
            library["id"],
            made,
            every,
            extra={"library": library["id"]},
        )
    return web.json_response(service.shown(library))


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/watch", show_watch)
    app.router.add_post(r"/api/libraries/{id:\d+}/watch", set_watch)
