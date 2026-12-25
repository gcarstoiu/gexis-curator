# SPDX-License-Identifier: GPL-3.0-or-later
"""Albums asked for that have to wait (rc.21 findings).

A lyrics look-up or a sound analysis leaves out the albums that wait to be written with
what another of Library's actions found, so that an album waits in one sheet at a time
(decision 0081). Left out, they used to be forgotten, and showed as without lyrics once the
rest was done. They are kept here, as asked for, in the database: once what waits for them
is written or discarded they are taken up without another click. Only albums the user asked
for are ever here, each once for each action.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from aiohttp import web

from . import job_names
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .jobs import Jobs, Scheduler
from .library import Libraries
from .proposals import WAITS, Proposals, run_action

log = logging.getLogger(__name__)


def _quiet(_library: int | None = None) -> None:
    """A store's change, told to no one: until the service wires it (events.py)."""


class Asked:
    """The albums asked for that wait, in the database (schema 26), by their folder."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.changed: Callable[[int | None], None] = _quiet

    def keep(self, library: int, action: str, waits: Mapping[str, str], job: int | None) -> None:
        """These albums wait for what an action found for them (waits: each folder, and
        which action's); job: the run they were asked for with, if it had others to do."""
        now = datetime.now(UTC).isoformat(timespec="seconds")
        self.conn.executemany(
            "INSERT INTO asked (library_id, folder, action, waits, job_id, created)"
            " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (library_id, folder, action) DO UPDATE SET"
            " waits = excluded.waits, job_id = excluded.job_id, created = excluded.created",
            [(library, folder, action, what, job, now) for folder, what in waits.items()],
        )
        self.changed(None)

    def all(self, library: int | None = None) -> list[dict[str, Any]]:
        where, values = ("", ()) if library is None else (" WHERE library_id = ?", (library,))
        rows = self.conn.execute(
            "SELECT library_id, folder, action, waits, job_id FROM asked"  # noqa: S608
            f"{where} ORDER BY created, folder",
            values,
        ).fetchall()
        keys = ("library", "folder", "action", "waits", "job")
        return [dict(zip(keys, row, strict=True)) for row in rows]

    def forget(self, library: int, action: str, folders: Sequence[str]) -> None:
        """These albums were taken up, or looked up some other way."""
        cursor = self.conn.executemany(
            "DELETE FROM asked WHERE library_id = ? AND action = ? AND folder = ?",
            [(library, action, f) for f in folders],
        )
        if cursor.rowcount:
            self.changed(None)

    def forget_all(self, library: int, action: str) -> int:
        """None of a library's albums waits for this action any more: the user said so, or
        turned it off."""
        cursor = self.conn.execute(
            "DELETE FROM asked WHERE library_id = ? AND action = ?", (library, action)
        )
        self.changed(None)
        return int(cursor.rowcount)

    def forget_run(self, job: int) -> None:
        """The run they were asked for with was cancelled."""
        if self.conn.execute("DELETE FROM asked WHERE job_id = ?", (job,)).rowcount:
            self.changed(None)


class Finder(Protocol):
    """The sound analysis's service, or the lyrics look-up's."""

    def on(self, library: int) -> bool: ...

    def running(self, library: int) -> dict[str, Any] | None: ...


@dataclass
class Waiting:
    """Which albums an action leaves for later, and taking them up."""

    asked: Asked
    jobs: Jobs
    proposals: Proposals
    libraries: Libraries
    # The actions that keep the albums they leave out, by their kind of job.
    finders: dict[str, Finder] = field(default_factory=dict)

    def split(
        self, library: int, action: str, folders: Sequence[str]
    ) -> tuple[list[str], dict[str, str]]:
        """Of the albums asked for, those free now, and those waiting to be written with
        what another action found, each with which."""
        free: list[str] = []
        waits: dict[str, str] = {}
        states = self.proposals.states(library)
        jobs: dict[int, dict[str, Any] | None] = {}
        for folder in folders:
            if states.get(folder) not in WAITS:
                free.append(folder)
                continue
            found = self.proposals.find(library, folder) or {}
            if (found.get("chosen") or {}).get(action):
                # What this action found for it waits: looked up again on top, as before.
                if found["state"] == "edited":
                    free.append(folder)
            else:
                waits[folder] = self.what(found, jobs)
        return free, waits

    def what(self, found: Mapping[str, Any], jobs: dict[int, dict[str, Any] | None]) -> str:
        """Which action found, or is finding now, what waits for an album (decision 0081);
        jobs: those read already."""
        job = None
        if found["state"] == "editing":
            job = self.jobs.under_way(f"{found['library']}:you", "edit", found["folder"])
        if job is None:
            job = self.proposals.job_of(int(found["id"]))
        if job is not None and job not in jobs:
            jobs[job] = self.jobs.get(job)
        chosen = found["chosen"] or {}
        moves = any(c.get("path") for c in chosen.get("changes") or [])
        brief = {k: bool(chosen.get(k)) for k in ("sound", "lyrics")}
        return run_action(jobs.get(job) if job is not None else None, {**brief, "to": moves})[0]

    def of_run(self, job: int) -> dict[str, int]:
        """How many albums asked for with a run wait, by what they wait for."""
        out: dict[str, int] = {}
        for row in self.asked.all():
            if row["job"] == job:
                out[row["waits"]] = out.get(row["waits"], 0) + 1
        return out

    def later(self) -> list[dict[str, Any]]:
        """What waits apart from the runs under way, for the jobs' screens: each library's
        action, how many albums, what for, and its name as the job they become will have.
        Those asked for with a run under way are said with it (of_run)."""
        rows = self.asked.all()
        ended = {j for j in {r["job"] for r in rows} if j is None or not self.jobs.live_one(j)}
        groups: dict[tuple[int, str], list[dict[str, Any]]] = {}
        for row in rows:
            if row["job"] in ended:
                groups.setdefault((row["library"], row["action"]), []).append(row)
        out = []
        for (library, action), mine in groups.items():
            waits: dict[str, int] = {}
            for row in mine:
                waits[row["waits"]] = waits.get(row["waits"], 0) + 1
            out.append(
                {
                    "library": library,
                    "action": action,
                    "albums": len(mine),
                    "waits": waits,
                    "name": job_names.named(action, {}, len(mine)),
                }
            )
        return out

    def look(self, scheduler: Scheduler) -> None:
        """Take up the albums that are free now. Looked at each time the scheduler looks
        for work, so what was written, discarded or undone, and a restart, are all seen.
        Several albums being written are waited for together: they make one run."""
        groups: dict[tuple[int, str], list[dict[str, Any]]] = {}
        for row in self.asked.all():
            groups.setdefault((int(row["library"]), str(row["action"])), []).append(row)
        for (library, action), rows in groups.items():
            finder = self.finders.get(action)
            if finder is None or not finder.on(library):
                self.asked.forget_all(library, action)
                continue
            known = set(self.libraries.albums_in(library))
            states = self.proposals.states(library)
            gone = [r["folder"] for r in rows if r["folder"] not in known]
            if gone:
                self.asked.forget(library, action, gone)
            free, busy = [], False
            for row in rows:
                if row["folder"] not in known:
                    continue
                state = states.get(row["folder"])
                busy = busy or state in ("applying", "editing", "working")
                if state not in (*WAITS, "working", "review"):
                    free.append(row["folder"])
            if not free or busy:
                continue
            self._take(scheduler, library, action, free, finder)

    def _take(
        self, scheduler: Scheduler, library: int, action: str, free: list[str], finder: Finder
    ) -> None:
        queue = f"{library}:{action}"
        # Queued already, as when the service stopped between queueing and forgetting them.
        there = self.jobs.pending_subjects([queue, f"{library}:you"])
        new = [f for f in free if action not in there.get(f, [])]
        if new:
            running = finder.running(library)
            if running:
                job = int(running["id"])
                self.jobs.append(job, new)
            else:
                job = self.jobs.add(queue, action, new, {"library": library})
            name = (self.jobs.get(job) or {}).get("name") or {"act": "Work on", "what": "albums"}
            log.info(
                "Job %d: %s, %d of them asked for before and free now",
                job,
                job_names.said(name),
                len(new),
                extra={"job": job, "library": library},
            )
        self.asked.forget(library, action, free)


WAITING_KEY = web.AppKey("waiting", Waiting)


async def forget_asked(request: web.Request) -> web.Response:
    """The albums an action left for later are no longer to be taken up."""
    service = request.app[WAITING_KEY]
    body = await read_json(request, {"action": str})
    library = int(request.match_info["id"])
    if service.libraries.get(library) is None:
        return refuse("not found", NO_LIBRARY, 404)
    if body["action"] not in service.finders:
        return refuse("action", UNEXPECTED, 422)
    return web.json_response({"forgotten": service.asked.forget_all(library, body["action"])})


def add_routes(app: web.Application) -> None:
    app.router.add_post(r"/api/libraries/{id:\d+}/asked/forget", forget_asked)
