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
import json
import logging
import multiprocessing
import os
import re
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from aiohttp import web

from . import worker
from .body import read_json
from .limits import Limiter
from .slots import SlotServer

log = logging.getLogger(__name__)

# What each kind of job runs for one unit, as 'module:function' (see worker.py).
KINDS: Mapping[str, str] = {
    # Phase 4: read a folder's new or changed files; then run the health report's checks.
    "scan": "gexis_curator.scan:read_folder",
    "report": "gexis_curator.checks:report",
    # Phase 5: match an album; look up the release the user chose for it.
    "match": "gexis_curator.matching:match_album",
    "pick": "gexis_curator.matching:pick",
    # Phase 6: write an album's chosen changes; put an album back from its undo record.
    "apply": "gexis_curator.applying:apply_album",
    "undo": "gexis_curator.applying:undo_album",
    # Phase 12: work out an album's changes edited by hand, from its files.
    "edit": "gexis_curator.editing:edit_album",
    # Phase 15: an album artist's picture, background and biography.
    "artists": "gexis_curator.artists:look_up",
    "artist-files": "gexis_curator.artists:artist_files",
    # Phase 10: a message, through one notifier; a unit outside any job (Scheduler.call).
    "notify": "gexis_curator.notify:send_unit",
    # Phase 16: an album's tempo, key, moods and styles; MTG's models, downloaded.
    "sound": "gexis_curator.analysis:analyse_album",
    "models": "gexis_curator.analysis:download_models",
    # Phase 17: an album's lyrics, from LRCLIB.
    "lyrics": "gexis_curator.lyrics:look_up",
}

RUNNABLE = ("queued", "running")
# How the screens name each outside host; the Cover Art Archive's images come from
# archive.org's hosts, which it redirects to.
SERVICES = {
    "musicbrainz.org": "MusicBrainz",
    "api.acoustid.org": "AcoustID",
    "coverartarchive.org": "Cover Art Archive",
}


_CLASS = re.compile(r"[A-Z][A-Za-z]*: ")
# urllib3's words for a host that didn't answer at all.
_UNREACHABLE = re.compile(r"HTTPS?ConnectionPool\(host='([^']+)'.*(Max retries exceeded|timed out)")


def plain(error: str) -> str:
    """A unit's failure as the screens show it: without the names of the exceptions it
    passed through ("Failed: TokenMissing: Discogs needs…"), and a host that didn't
    answer named by its service. The log keeps the original."""
    while _CLASS.match(error):
        error = error.split(": ", 1)[1]
    if found := _UNREACHABLE.search(error):
        return f"{service_name(found.group(1))} couldn’t be reached."
    return error


def service_name(host: str) -> str:
    if host == "archive.org" or host.endswith(".archive.org"):
        return "Cover Art Archive"
    return SERVICES.get(host, host)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Jobs:
    """The jobs and their units, in the database."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def add(
        self, library: str, kind: str, subjects: list[str], params: Mapping[str, Any] | None = None
    ) -> int:
        self.conn.execute("BEGIN")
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
        self.conn.execute("COMMIT")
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
        return len(new)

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

    def _shown(self, row: tuple[Any, ...]) -> dict[str, Any]:
        job = dict(
            zip(
                ("id", "library", "kind", "state", "params", "created", "started", "finished"),
                row,
                strict=True,
            )
        )
        job["params"] = json.loads(job["params"])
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
        return job

    def runnable(self) -> list[dict[str, Any]]:
        """For each library, its oldest job that is queued or running."""
        rows = self.conn.execute(
            "SELECT id, library, kind, state, params, created, started, finished FROM jobs"
            " WHERE state IN ('queued', 'running') ORDER BY id"
        ).fetchall()
        first: dict[str, dict[str, Any]] = {}
        for row in rows:
            first.setdefault(row[1], self._shown(row))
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

    def unit_finished(self, job: int, seq: int, outcome: str, detail: Any) -> None:
        """Save a unit's result the moment it finishes (outcome 'done' or 'failed')."""
        result, error = (json.dumps(detail), None) if outcome == "done" else (None, str(detail))
        self.conn.execute(
            "UPDATE units SET state = ?, result = ?, error = ?, finished = ?"
            " WHERE job_id = ? AND seq = ?",
            (outcome, result, error, _now(), job, seq),
        )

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
        pause before them doesn't slow."""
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

    def set_state(self, job: int, state: str) -> None:
        now = _now()
        self.conn.execute(
            "UPDATE jobs SET state = ?,"
            " started = CASE WHEN ? = 'running' THEN COALESCE(started, ?) ELSE started END,"
            " finished = CASE WHEN ? = 'finished' THEN ? ELSE finished END"
            " WHERE id = ?",
            (state, state, now, state, now, job),
        )

    def state(self, job: int) -> str | None:
        row = self.conn.execute("SELECT state FROM jobs WHERE id = ?", (job,)).fetchone()
        return str(row[0]) if row else None


class Worker:
    """One library's worker process."""

    def __init__(
        self, kinds: Mapping[str, str], slots: SlotServer, urgent: bool = False, nice: int = 0
    ) -> None:
        context = multiprocessing.get_context("spawn")
        self.conn, child = context.Pipe()
        self.nice = nice
        self.process = context.Process(
            target=worker.main,
            args=(dict(kinds), child, slots.address, slots.authkey, urgent, nice),
            daemon=True,
        )
        self.process.start()
        child.close()

    async def run(
        self, kind: str, subject: str, params: Mapping[str, Any]
    ) -> tuple[str, Any, dict[str, int]]:
        """The unit's outcome, its result or error, and its requests per host."""
        try:
            self.conn.send(("unit", kind, subject, dict(params)))
            reply: tuple[str, Any, dict[str, int]] = await asyncio.to_thread(self.conn.recv)
        except EOFError, OSError:
            return ("failed", "The worker stopped.", {})
        return reply

    def stop(self) -> None:
        with contextlib.suppress(OSError):
            self.conn.send(("stop",))
        self.process.join(timeout=2)
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(timeout=2)
        self.conn.close()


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

    prepare: Callable[[dict[str, Any], str], Mapping[str, Any]] | None = None
    record: Callable[[dict[str, Any], str, str, Any], Any] | None = None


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
        # Told of each job that finishes (notifications, Phase 10).
        self.finished: list[Callable[[Scheduler, dict[str, Any]], None]] = []
        self.calls = asyncio.Lock()
        # Kinds that run several units at once, on a schedule (Pace); and why a paced job
        # waits now, by job: the time it may carry on, or "" while paused by its schedule.
        self.paces: dict[str, Callable[[], Pace]] = {}
        self.waiting: dict[int, str] = {}
        # What each job is on now, by subject, for its progress (George's rc.6 findings);
        # and how a library's subjects are named on screen.
        self.current: dict[int, list[str]] = {}
        self.describe: Callable[[dict[str, Any], list[str]], list[str]] = lambda _j, s: s
        self.repaced = asyncio.Event()

    def poke(self) -> None:
        """Look for work now: a job was added or resumed."""
        self.wake.set()

    def repace(self) -> None:
        """A paced kind's settings changed: its lanes look again now."""
        self.repaced.set()

    async def run(self) -> None:
        while True:
            for job in self.jobs.runnable():
                library = job["library"]
                if library not in self.running:
                    self.running[library] = asyncio.create_task(self._run_job(job))
            self.wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.wake.wait(), timeout=5)

    async def _run_job(self, job: dict[str, Any]) -> None:
        library, number = job["library"], job["id"]
        try:
            await self._units(library, number, job)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Job %d stopped", number)
        finally:
            del self.running[library]
            self.current.pop(number, None)
            # Its next job, if any, starts at once; an idle library's worker stops.
            if library in self.workers and not any(
                j["library"] == library for j in self.jobs.runnable()
            ):
                self.workers.pop(library).stop()
            self.poke()

    async def _units(self, library: str, number: int, job: dict[str, Any]) -> None:
        if job["kind"] in self.paces:
            await self._paced(library, number, job)
            return
        self.jobs.set_state(number, "running")
        while self.jobs.state(number) == "running":
            unit = self.jobs.next_unit(number)
            if unit is None:
                self.jobs.set_state(number, "finished")
                for told in self.finished:
                    try:
                        told(self, self.jobs.get(number) or job)
                    except Exception:
                        log.exception("Job %d: telling of its end failed", number)
                break
            seq, subject = unit
            hooks = self.hooks.get(job["kind"], Hooks())
            params = dict(job["params"])
            if hooks.prepare:
                params.update(hooks.prepare(job, subject))
            self.current[number] = [subject]
            if library not in self.workers:
                # A library's second worker ('<id>:you') does what the user waits for.
                self.workers[library] = Worker(
                    self.kinds, self.slots, urgent=library.endswith(":you")
                )
            outcome, detail, asked = await self.workers[library].run(job["kind"], subject, params)
            self.jobs.count_requests(number, asked)
            if outcome == "failed":
                log.warning("Job %d, unit %d failed: %s", number, seq, detail)
                if detail == "The worker stopped.":
                    self.workers.pop(library).stop()
            if hooks.record:
                try:
                    detail = hooks.record(job, subject, outcome, detail)
                except Exception as error:
                    log.exception("Job %d, unit %d: its result couldn't be kept", number, seq)
                    outcome, detail = "failed", f"Its result couldn't be kept: {error}"
            self.jobs.unit_finished(number, seq, outcome, detail)

    def _ended(self, number: int, job: dict[str, Any]) -> None:
        self.jobs.set_state(number, "finished")
        for told in self.finished:
            try:
                told(self, self.jobs.get(number) or job)
            except Exception:
                log.exception("Job %d: telling of its end failed", number)

    async def _paced(self, library: str, number: int, job: dict[str, Any]) -> None:
        """Several units at once, each lane on a worker of its own at the pace's niceness;
        lanes beyond the pace's number, or outside its schedule, wait (0047)."""
        self.jobs.set_state(number, "running")
        hooks = self.hooks.get(job["kind"], Hooks())
        taken: set[int] = set()
        keys: dict[int, str] = {}

        async def lane(i: int) -> None:
            key = keys[i] = f"{library}#{i}"
            while self.jobs.state(number) == "running":
                pace = self.paces[job["kind"]]()
                if self.jobs.next_unit(number, taken) is None:
                    return  # nothing left that another lane hasn't taken
                if i >= pace.at or not pace.now:
                    if not pace.now:
                        self.waiting[number] = pace.until or ""
                    old = self.workers.pop(key, None)
                    if old is not None:
                        await asyncio.to_thread(old.stop)
                    self.repaced.clear()
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(self.repaced.wait(), timeout=30)
                    continue
                self.waiting.pop(number, None)
                unit = self.jobs.next_unit(number, taken)
                if unit is None:
                    return
                seq, subject = unit
                taken.add(seq)
                self.current.setdefault(number, []).append(subject)
                try:
                    params = dict(job["params"])
                    if hooks.prepare:
                        params.update(hooks.prepare(job, subject))
                    current = self.workers.get(key)
                    if current is None or current.nice != pace.nice:
                        if current is not None:
                            await asyncio.to_thread(current.stop)
                        current = self.workers[key] = Worker(self.kinds, self.slots, nice=pace.nice)
                    outcome, detail, asked = await current.run(job["kind"], subject, params)
                    self.jobs.count_requests(number, asked)
                    if outcome == "failed":
                        log.warning("Job %d, unit %d failed: %s", number, seq, detail)
                        if detail == "The worker stopped.":
                            stopped = self.workers.pop(key, None)
                            if stopped is not None:
                                stopped.stop()
                    if hooks.record:
                        try:
                            detail = hooks.record(job, subject, outcome, detail)
                        except Exception as error:
                            log.exception(
                                "Job %d, unit %d: its result couldn't be kept", number, seq
                            )
                            outcome, detail = "failed", f"Its result couldn't be kept: {error}"
                    self.jobs.unit_finished(number, seq, outcome, detail)
                finally:
                    taken.discard(seq)
                    with contextlib.suppress(ValueError, KeyError):
                        self.current[number].remove(subject)
                    # Waiting lanes look again: they end once nothing is left.
                    self.repaced.set()

        lanes = max(1, os.cpu_count() or 1)
        try:
            # Units appended while the last lanes ended start them again (Jobs.append).
            while True:
                await asyncio.gather(*(lane(i) for i in range(lanes)))
                if self.jobs.state(number) != "running":
                    break
                if self.jobs.next_unit(number) is None:
                    self._ended(number, job)
                    break
        finally:
            self.waiting.pop(number, None)
            for key in keys.values():
                stopped = self.workers.pop(key, None)
                if stopped is not None:
                    await asyncio.to_thread(stopped.stop)

    async def call(
        self, key: str, kind: str, subject: str, params: Mapping[str, Any]
    ) -> tuple[str, Any, dict[str, int]]:
        """One unit outside any job, on a worker of its own (`key`), one at a time; the
        worker stops when it is done. Nothing of it shows on the Jobs page."""
        async with self.calls:
            worker = Worker(self.kinds, self.slots)
            self.workers[key] = worker
            try:
                return await worker.run(kind, subject, params)
            finally:
                self.workers.pop(key, None)
                await asyncio.to_thread(worker.stop)

    async def stop(self) -> None:
        """Stop with the service. The unit in progress is abandoned, and done again at
        the next start."""
        tasks = list(self.running.values())
        for task in tasks:
            task.cancel()
        for process in list(self.workers.values()):
            process.stop()
        self.workers.clear()
        await asyncio.gather(*tasks, return_exceptions=True)


SCHEDULER_KEY = web.AppKey("scheduler", Scheduler)


def progress(jobs: Jobs, limiter: Limiter, job: dict[str, Any]) -> dict[str, Any]:
    """An unfinished job's progress per service (Phase 8, M12): the requests made, those
    left at the job's own average per album, the gap the limiter keeps now, and the time
    that leaves; and the job's time left at the pace of its last albums."""
    units = job["units"]
    done = units["done"] + units["failed"]
    left_units = units["total"] - done
    grouped: dict[str, dict[str, Any]] = {}
    for host, asked in jobs.requests(job["id"]).items():
        entry = grouped.setdefault(service_name(host), {"done": 0, "hosts": []})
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
        services.append(
            {
                "name": name,
                "done": entry["done"],
                "left": left,
                "every": every,
                "busy": busy,
                "seconds_left": None if busy or left is None or every <= 0 else round(left * every),
            }
        )
    pace = jobs.recent(job["id"])
    return {
        "services": services,
        "seconds_left": round(pace * left_units) if pace is not None else None,
    }


async def list_jobs(request: web.Request) -> web.Response:
    scheduler = request.app[SCHEDULER_KEY]
    shown = scheduler.jobs.all()
    for job in shown:
        if job["state"] in ("queued", "running", "paused"):
            job.update(progress(scheduler.jobs, scheduler.slots.limiter, job))
        if scheduler.current.get(job["id"]) and job["state"] == "running":
            # What it is on now, named as the screens name it.
            job["now"] = scheduler.describe(job, list(scheduler.current[job["id"]]))
        if job["id"] in scheduler.waiting:
            # Held by its schedule: the time it carries on, or "" while paused (0047).
            job["waiting"] = scheduler.waiting[job["id"]]
    return web.json_response({"jobs": shown})


async def change_job(request: web.Request) -> web.Response:
    """Pause, resume or cancel a job. The unit in progress always finishes."""
    scheduler = request.app[SCHEDULER_KEY]
    await read_json(request, {})
    number, action = int(request.match_info["id"]), request.match_info["action"]
    state = scheduler.jobs.state(number)
    if state is None:
        return web.json_response({"error": "not found"}, status=404)
    allowed = {
        "pause": ("queued", "running"),
        "resume": ("paused",),
        "cancel": ("queued", "running", "paused"),
    }
    if state not in allowed[action]:
        return web.json_response({"error": "state", "state": state}, status=409)
    scheduler.jobs.set_state(
        number, {"pause": "paused", "resume": "queued", "cancel": "cancelled"}[action]
    )
    scheduler.poke()
    return web.json_response({"job": scheduler.jobs.get(number)})


async def job_units(request: web.Request) -> web.Response:
    """A job's units and what each returned: what a job report lists."""
    jobs = request.app[SCHEDULER_KEY].jobs
    number = int(request.match_info["id"])
    if jobs.get(number) is None:
        return web.json_response({"error": "not found"}, status=404)
    return web.json_response({"units": jobs.results(number)})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/jobs", list_jobs)
    app.router.add_get(r"/api/jobs/{id:\d+}/units", job_units)
    app.router.add_post(r"/api/jobs/{id:\d+}/{action:pause|resume|cancel}", change_job)
