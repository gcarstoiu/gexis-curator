# SPDX-License-Identifier: GPL-3.0-or-later
"""What a job had taken and never came to, let go of (the review of release candidate 31).

An album counts as looked up, edited or written, and an artist as written, from the moment
such a job is queued, or from the start of its unit. A cancelled job does none of it: each
gets back the state it had. One that was cut off half way is put back first, by its undo
records, once its library's folder is there. Done as a job is cancelled; and at every start,
and a moment after any job ends, for whatever no job has any more, as the service may have
stopped in between, or the album got another name."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from collections.abc import Coroutine, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

from .apply import ApplyService, copied_from, given_back, since
from .artists import BACK, ArtistService, left_half_way, settled_now
from .away import away, says
from .db import whole
from .editing import restore
from .jobs import LOOK_AGAIN, Away, Jobs, Scheduler, given_up
from .library import Libraries
from .one_go import BUSY, HELD_BY
from .proposals import found_again
from .trouble import Trouble, troubled
from .writing import is_temp

log = logging.getLogger(__name__)

# How many are let go of at a time, between which the screens are answered.
STEP = 200
# How long after a job ended the albums that no job has are looked for (seconds), and how long
# one is left alone after it was taken.
AFTER = 3
# How often putting an album back is tried where not all of it goes back.
TRIES = 3
# How long an album that is given up on waits for other jobs to be done in the folders it was on
# its way into (seconds).
PATIENCE = 60.0
CANCELLED = "the job that was to write it was cancelled"
CUT_SHORT = "the curator stopped before it was written"
# Of an Undo given up on: why a file isn't back, and what holds of the album.
STOPPED_AT = "the system stopped the curator while it was on them"
HALF_BACK = (
    "What was put back of it stays so, and the rest is as it was. Undo is still offered, and does "
    "the rest."
)


def missing(
    jobs: Jobs, libraries: Libraries, job: Mapping[str, Any], folder: str | None = None
) -> str | None:
    """Why nothing can be done in a job's library now: a folder that its next album (or this
    one, folder; or the one it says itself, as the Undo of a later write does) needs isn't
    there, or one that what follows needs (after). A watched folder is empty whenever its albums
    went. Asks the disk."""
    for other in job.get("after") or ():
        if why := missing(jobs, libraries, other):
            return why
    folder = job.get("subject") if folder is None else folder
    if folder is None and job["kind"] in ("apply", "undo"):
        unit = jobs.next_unit(job["id"])
        folder = unit[1] if unit is not None else None
    on = _on(jobs, job, folder)
    for one, new in _needed(jobs, libraries, job, folder):
        had = not one.get("watched_for") and _holds(libraries, one, on)
        why = away(one["folder"], had)
        # One nothing went into yet is made with the first album.
        if why and (had or not new):
            return says(why)
    return None


def _needed(
    jobs: Jobs, libraries: Libraries, job: Mapping[str, Any], folder: str | None
) -> list[tuple[dict[str, Any], bool]]:
    """The libraries whose folders a job reads or writes for an album, and whether that folder
    may still have to be made. Every job works in its own library's; an album that goes into
    another needs that one too. An Undo needs only the folders it changes: a copy is taken
    away from where it went, whether or not what it was made of is there."""
    params = job["params"]
    number = params.get("library") or str(job["library"]).split(":")[0]
    if not str(number).isdigit() or (library := libraries.found(int(number))) is None:
        return []
    own, home, mode = [(library, False)], libraries.landing(library), library["mode"]
    if job["kind"] == "undo":
        went = jobs.result(int(params["of"]), folder) or {} if folder is not None else {}
        mode = went.get("mode") or mode
        if params.get("quarantine"):
            return [] if mode == "copy" else own
        there = libraries.found(int(went["into"])) if went.get("into") is not None else home
        if mode not in ("copy", "move") or there is None or there["id"] == library["id"]:
            return own
        return [(there, False)] if mode == "copy" else [*own, (there, False)]
    if job["kind"] != "apply" or home["id"] == library["id"]:
        return own
    if params.get("cover_only") or params.get("quarantine"):
        return own
    if mode == "move":
        # Folders put together stay, and of the folder a library's music comes from, all but
        # what is used, sorted out or asked to go (apply.prepared).
        what = params.get("what")
        goes = params.get("tags_only") or params.get("place") or what == ["sort"]
        if what == ["together"] or (library["source_for"] and not goes):
            return own
    return [*own, (home, True)]


def _any(library: int) -> dict[str, Any]:
    """Whatever is to be done in a library."""
    return {"kind": "", "library": str(library), "params": {}}


def _on(jobs: Jobs, job: Mapping[str, Any], folder: str | None) -> set[str]:
    """The folders that a job which writes albums or puts them back has at an album: where its
    files were, and where they went. With the last album moved out or put back, its library
    is rightly empty, though the index has it until that is kept."""
    if folder is None or job["kind"] not in ("apply", "undo"):
        return set()
    of = job["params"].get("of") if job["kind"] == "undo" else job["id"]
    rows = jobs.conn.execute(
        "SELECT path_before, path_after FROM undo WHERE job_id = ? AND folder = ?", (of, folder)
    ).fetchall()
    return {os.path.dirname(path) for row in rows for path in row if path}


def _holds(libraries: Libraries, library: Mapping[str, Any], but: Iterable[str]) -> bool:
    """Whether the index has any album of a library, but for those in these folders."""
    root = str(library["folder"]).rstrip("/")
    mine = [f[len(root) + 1 :] for f in but if f == root or f.startswith(f"{root}/")]
    found = libraries.conn.execute(
        "SELECT EXISTS (SELECT 1 FROM files WHERE library_id = ?"
        " AND folder NOT IN (SELECT value FROM json_each(?)))",
        (library["id"], json.dumps(mine)),
    ).fetchone()
    return bool(found[0])


def _cleared(folders: Iterable[Path]) -> None:
    """A file the worker was still making beside the one it was to take the place of, gone."""
    for folder in folders:
        with contextlib.suppress(OSError):
            for name in os.listdir(folder):
                if is_temp(name):
                    (folder / name).unlink()


@dataclass
class LettingGo:
    """The scheduler asks it for a cancelled job, or one album of a job; the service as it
    starts."""

    service: ApplyService
    artists: ArtistService
    tasks: set[asyncio.Task[None]] = field(default_factory=set)
    # The look for albums that no job has any more, a moment after one ended.
    soon: asyncio.TimerHandle | None = None

    @property
    def jobs(self) -> Jobs:
        return self.service.jobs

    def start(self, scheduler: Scheduler) -> None:
        """At the start: what no job has any more, an album cut off half way last."""
        with whole(self.jobs.conn):
            cut = self._cut_short()
            taken = self._taken()
            half = {(library, folder) for _, library, folder in cut}
            for library, folder, found_by in taken:
                if (library, folder) not in half:
                    self._album(library, folder, found_by)
            for number, library in self._artists():
                if missing(self.jobs, self.service.libraries, _any(library)):
                    # What was written for it can't be seen yet.
                    self._run(scheduler, self._artist_later(scheduler, number, library))
                else:
                    self._artist(number)
        if taken:
            log.info("%d albums that a job which is gone still had are free again", len(taken))
        for job, library, folder in cut:
            self._put_back(scheduler, job, library, folder)

    async def of(self, scheduler: Scheduler, job: dict[str, Any], subject: str | None) -> None:
        """What a cancelled job has left, or one album of a job that couldn't go on with it."""
        library = job["params"].get("library")
        if library is None:
            return
        library, head = int(library), str(library)
        scheduler.letting[head] += 1
        try:
            units = self.jobs.conn.execute(
                "SELECT subject FROM units WHERE job_id = ? AND (state = 'pending' OR ?)",
                # Edits worked out are written together, once the last is: none was yet.
                (job["id"], job["kind"] == "edit"),
            ).fetchall()
            whole_job = subject is None
            left = [str(u[0]) for u in units] if subject is None else [subject]
            half = self._half(job["id"], left) if whole_job and job["kind"] == "apply" else set()
            for at in range(0, len(left), STEP):
                with whole(self.jobs.conn):
                    for each in left[at : at + STEP]:
                        if each not in half:
                            self._of(job, library, each)
                await asyncio.sleep(0)
            for folder in half:
                self._put_back(scheduler, job["id"], library, folder)
        finally:
            scheduler.letting[head] -= 1
            scheduler.freed.set()

    def stop(self) -> None:
        if self.soon is not None:
            self.soon.cancel()
        for task in self.tasks:
            task.cancel()

    def ended(self, scheduler: Scheduler, _job: Mapping[str, Any]) -> None:
        """A job has ended: a moment later, an album that no job has any more is free."""
        if self.soon is None:
            loop = asyncio.get_running_loop()
            self.soon = loop.call_later(AFTER, self._free_again, scheduler)

    def _free_again(self, scheduler: Scheduler) -> None:
        """An album a job took under a name it has no more, as an Undo gave it its old one back
        meanwhile: the job found none by that name, and the album was being edited, or looked
        up, until the next start. One that was taken just now may have its job yet to come."""
        self.soon = None
        later = bool(self.tasks) or any(scheduler.letting.values())
        if not later:
            alive = self.jobs.alive()
            for library, folder, held_by, updated in self._without_job():
                if held_by in alive:
                    continue  # a mixed folder's, which says so itself
                if datetime.fromisoformat(updated) > datetime.now(UTC) - timedelta(seconds=AFTER):
                    later = True
                    continue
                log.info("An album that no job has any more is free again")
                self._album(library, folder, None)
        if later:
            self.ended(scheduler, {})

    # What a job has ───────────────────────────────────────────────────────────

    def _of(self, job: Mapping[str, Any], library: int, subject: str) -> None:
        if job["kind"] == "artist-files":
            self._artist(int(subject))
        elif job["kind"] == "artists":
            found = self.jobs.conn.execute(
                "SELECT id FROM artists WHERE library_id = ? AND mbid = ? AND state = 'writing'",
                (library, subject),
            ).fetchone()
            if found is not None:
                self._artist(int(found[0]))
        elif job["kind"] in ("pick", "edit", "apply"):
            params = job["params"]
            if params.get("cover_only") or params.get("quarantine"):
                return  # these never took the album
            row = self.jobs.conn.execute(
                f"SELECT state, json_extract(detail, '$.{HELD_BY}'), job_id"  # noqa: S608
                " FROM proposals WHERE library_id = ? AND folder = ?",
                (library, subject),
            ).fetchone()
            if row is None:
                return
            state, held_by, found_by = row
            if state == "edited":
                mine = found_by == job["id"]
            else:
                # Another job's, which took it meanwhile, says so.
                mine = state in BUSY and held_by == (job["id"] if params.get("find") else None)
            if mine:
                self._album(library, subject, job["id"])

    def _without_job(self) -> list[tuple[int, str, int | None, str]]:
        """The albums being worked on that no job has: their library, folder, the job they say
        has them, and when that was set."""
        has = self._had()
        return [
            (int(library), str(folder), held_by, str(updated))
            for library, folder, held_by, updated in self.jobs.conn.execute(
                f"SELECT library_id, folder, json_extract(detail, '$.{HELD_BY}'), updated"  # noqa: S608
                " FROM proposals WHERE state IN ('working', 'editing', 'applying')"
            ).fetchall()
            if (held_by or 0) not in has.get((int(library), str(folder)), ())
        ]

    def _had(self) -> dict[tuple[int, str], set[int]]:
        """The albums that jobs have, by library and folder: an action's by its number, as its
        albums say it; 0 for any other."""
        conn = self.jobs.conn
        has: dict[tuple[int, str], set[int]] = {}
        for number, find, library, folder in conn.execute(
            "SELECT j.id, json_extract(j.params, '$.find'), json_extract(j.params, '$.library'),"
            " u.subject FROM jobs j JOIN units u ON u.job_id = j.id"
            " WHERE j.state IN ('queued', 'running', 'paused') AND"
            " (u.state = 'pending' OR j.kind = 'edit') AND j.kind IN ('pick', 'edit', 'apply')"
        ):
            has.setdefault((int(library), str(folder)), set()).add(int(number) if find else 0)
        return has

    def _taken(self) -> list[tuple[int, str, int | None]]:
        """The albums marked as a job's, or as found by one, that no job has: their library,
        folder, and the job that found what waits."""
        conn, has = self.jobs.conn, self._had()
        ended = self.jobs.cancelled()
        out = []
        for library, folder, state, held_by, found_by, told in conn.execute(
            f"SELECT library_id, folder, state, json_extract(detail, '$.{HELD_BY}'), job_id,"  # noqa: S608
            " json_extract(detail, '$.apply_error') IS NOT NULL FROM proposals"
            " WHERE state IN ('working', 'editing', 'applying', 'edited')"
        ).fetchall():
            by = has.get((int(library), str(folder)), set())
            if state == "edited":
                if told or 0 in by or found_by in by:
                    continue
                # Found by a cancelled job, it goes; else it waits to be written, and says so.
                mine = int(found_by) if found_by in ended else None
                out.append((int(library), str(folder), mine))
            elif (int(held_by) if held_by is not None else 0) not in by:
                out.append((int(library), str(folder), None))
        return out

    def _album(self, library: int, folder: str, found_by: int | None) -> None:
        """An album as it was before the job took it."""
        proposals = self.service.proposals
        found = proposals.find(library, folder)
        if found is None:
            return
        # What was only emptied as the job took it says nothing.
        said = {k: v for k, v in found["detail"].items() if v is not None}
        detail = {k: v for k, v in said.items() if k not in ("was", "at", HELD_BY)}
        now, was = found["state"], found["detail"].get("was") or "sure"
        chosen = found["chosen"] or {}
        if now == "edited" and found_by is None:
            proposals.set_state(found["id"], now, {**detail, "apply_error": CUT_SHORT})
        elif now == "applying" and was != "edited":
            proposals.set_state(found["id"], was, detail)
        elif now == "applying" and not (HELD_BY in found["detail"] or chosen.get("place")):
            # Typed in Edit: it stays, and the user writes or drops it.
            proposals.set_state(found["id"], was, {**detail, "apply_error": CANCELLED})
        elif now in ("applying", "editing", "edited"):
            restore(proposals, {**found, "detail": detail}, None)
            if now != "editing":
                found_again(proposals.conn, library, folder, chosen)
        elif now == "working" and detail.get("asked_in"):
            # As it was when the release was asked for (proposals.queue_pick).
            if (was := detail.pop("asked_in")) != "picked":
                detail.pop("before_pick", None)
            proposals.set_state(found["id"], was, detail)
        elif now == "working":
            before = detail.pop("before_pick", None) or {}
            if before and before.get("chosen") != found["chosen"]:
                # A pick after another: that one stands.
                detail["before_pick"], was = before, "picked"
            else:
                was = before.get("state") or ("review" if found["candidates"] else "failed")
            proposals.set_state(found["id"], was, detail)

    def _artists(self) -> list[tuple[int, int]]:
        """The artists marked as being written that no job writes, and their libraries."""
        conn = self.jobs.conn
        units: dict[str, set[tuple[int, str]]] = {"artists": set(), "artist-files": set()}
        for kind, library, subject in conn.execute(
            "SELECT j.kind, json_extract(j.params, '$.library'), u.subject FROM jobs j"
            " JOIN units u ON u.job_id = j.id WHERE j.state IN ('queued', 'running', 'paused')"
            " AND u.state = 'pending' AND j.kind IN ('artists', 'artist-files')"
        ):
            units[kind].add((int(library), str(subject)))
        return [
            (int(number), int(library))
            for number, library, mbid in conn.execute(
                "SELECT id, library_id, mbid FROM artists WHERE state = 'writing'"
            ).fetchall()
            if (int(library), str(number)) not in units["artist-files"]
            and (int(library), str(mbid)) not in units["artists"]
        ]

    def _artist(self, number: int) -> None:
        """An artist as it was before it was to be written; with the files that were written
        all the same, those are the curator's."""
        artists = self.artists.artists
        found = artists.get(number)
        if found is None or found["state"] != "writing":
            return
        detail = settled_now(self.artists, found)
        if detail.get("written") != found["detail"].get("written"):
            artists.set(number, "written", detail)
            return
        before = found["detail"].get(BACK, ...)
        if before is None:
            artists.forget(number)
        elif before is ... or before["state"] == "found":
            # Taken by a version that kept no word of what it was.
            artists.set(number, "written" if detail.get("written") else "kept", detail)
        else:
            artists.set(number, before["state"], before["detail"])

    # An album cut off half way ─────────────────────────────────────────────────

    def _half(self, job: int, folders: Iterable[str]) -> set[str]:
        """Which of a job's albums it had begun to write: by what it did, or was copying."""
        begun = {
            str(row[0])
            for row in self.jobs.conn.execute(
                "SELECT DISTINCT folder FROM undo WHERE job_id = ?"
                " AND state IN ('kept', 'written') UNION SELECT subject FROM units"
                " WHERE job_id = ? AND state = 'pending' AND result IS NOT NULL"
                " AND json_type(result, '$.making') IS NOT NULL",
                (job, job),
            )
        }
        return begun & set(folders)

    def _cut_short(self) -> list[tuple[int, int, str]]:
        """The albums cancelled jobs were writing as the service stopped: the job, the library
        and the folder. One whose files another job wrote to since stays as it is, with its
        Undo in its Changes."""
        rows = self.jobs.conn.execute(
            "SELECT DISTINCT j.id, r.library_id, n.subject FROM jobs j"
            " JOIN units n ON n.job_id = j.id AND n.state = 'pending'"
            " JOIN undo r ON r.job_id = j.id AND r.folder = n.subject"
            " AND r.state IN ('kept', 'written')"
            " WHERE j.state = 'cancelled' AND j.kind = 'apply'"
            # Or it was copying the first of its files.
            " UNION SELECT j.id, json_extract(j.params, '$.library'), n.subject FROM jobs j"
            " JOIN units n ON n.job_id = j.id AND n.state = 'pending' AND n.result IS NOT NULL"
            " WHERE j.state = 'cancelled' AND j.kind = 'apply'"
            " AND json_type(n.result, '$.making') IS NOT NULL"
        ).fetchall()
        return [
            (int(job), int(library), str(folder))
            for job, library, folder in rows
            if not self._written_since(int(job), str(folder))
        ]

    def _written_since(self, job: int, folder: str) -> bool:
        of = self.jobs.get(job)
        return of is not None and bool(since(self.service, of, [folder])[folder].later)

    def _put_back(self, scheduler: Scheduler, job: int, library: int, folder: str) -> None:
        """Begun in the background; no other job is on the album until it is done."""
        key = (str(library), folder)
        if key in scheduler.on:
            return
        scheduler.on[key] = job

        async def run() -> None:
            try:
                await self._back(scheduler, job, library, folder)
            finally:
                scheduler.current.pop(job, None)
                scheduler.on.pop(key, None)
                scheduler.freed.set()

        self._run(scheduler, run())

    def _run(self, scheduler: Scheduler, work: Coroutine[Any, Any, None]) -> None:
        async def run() -> None:
            try:
                await work
            except Exception:
                log.exception("What a cancelled job was on couldn't be put back")

        task = asyncio.create_task(run())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _there(
        self, scheduler: Scheduler, library: int, job: int | None = None, folder: str | None = None
    ) -> bool:
        """Waits for the library's folder, and those a job's album was in; False where the
        library was removed meanwhile."""
        of = (self.jobs.get(job) if job is not None else None) or _any(library)
        look = partial(missing, self.jobs, self.service.libraries, of, folder)
        while await asyncio.to_thread(look) is not None:
            if scheduler.gone(str(library)):
                return False
            await asyncio.sleep(LOOK_AGAIN)
        return not scheduler.gone(str(library))

    async def _artist_later(self, scheduler: Scheduler, number: int, library: int) -> None:
        if await self._there(scheduler, library):
            self._artist(number)

    async def _back(self, scheduler: Scheduler, job: int, library: int, folder: str) -> None:
        tries = 0
        while True:
            if not await self._there(scheduler, library, job, folder):
                return
            if self.service.libraries.found(library) is None:
                return
            scheduler.current[job] = [folder]  # it is written to, as by the job itself
            try:
                outcome, detail = await self._once(scheduler, job, library, folder)
            finally:
                scheduler.current.pop(job, None)
            if scheduler.gone(str(library)):
                return
            if outcome == "done" and detail.get("only_copy"):
                break  # nothing of it is touched, and its Undo is offered
            if outcome == "done" and detail.get("stays"):
                await asyncio.sleep(1)
                continue  # the folder went just now: waited for again
            if outcome == "done" and all(r["outcome"] == "undone" for r in detail["results"]):
                break
            # Its worker was stopped, or the disk kept it from some of it: tried again, for as
            # long as there is no room, and a few times where its files changed or are gone.
            tries += troubled(detail) is None
            if tries >= TRIES:
                break
            await asyncio.sleep(1 if tries else LOOK_AGAIN)
        if outcome != "done":
            raise RuntimeError(str(detail))
        scheduler.current[job] = [folder]  # until its library has it as it is now
        left = await self._kept_as_back(job, library, folder, detail)
        found = self.service.proposals.find(library, folder)
        if found is not None and found["state"] in (*BUSY, "edited"):
            self._album(library, folder, job)
        if not left:
            self.jobs.made(job, folder)
        log.log(
            logging.WARNING if left else logging.INFO,
            "Job %d was cancelled half way through an album: %s",
            job,
            f"put back in part: {' '.join(map(str, left))}" if left else "put back as it was",
            extra={"job": job, "library": library, "names": [folder]},
        )

    async def _once(
        self, scheduler: Scheduler, job: int, library: int, folder: str
    ) -> tuple[str, Any]:
        """What was written of an album half way put back by a worker of its own: tried once."""
        libraries, undo = self.service.libraries, self.service.undo
        home = libraries.found(library)
        assert home is not None
        folders = [folder, *(libraries.discs(library).get(folder) or [])]
        records, images = undo.records(job, folder)
        into = libraries.landing(home)
        on = _on(self.jobs, {"kind": "apply", "id": job}, folder)
        roots = [(one["folder"], _holds(libraries, one, on)) for one in (home, into)]
        params = {"records": records, "images": images, "root": home["folder"], "roots": roots}
        params |= {"cut_off": True, "making": self.jobs.making(job, folder), "read": folders}
        if any(r["action"] == "copy" for r in records):
            params["copied"] = copied_from(self.service, home, job, folder)
        outcome, detail, _asked = await scheduler.ask(f"{library}:back", "undo", folder, params)
        return outcome, detail

    async def _kept_as_back(
        self, job: int, library: int, folder: str, detail: Mapping[str, Any]
    ) -> list[str]:
        """What is known of an album once what was written of it is back, or as far as it is: its
        records, and the index, also of the folders it was on its way into. What isn't back."""
        libraries, undo = self.service.libraries, self.service.undo
        records = undo.bare(job, folder)
        undo.marked(detail["results"])
        if self.jobs.making(job, folder) is None and any(r["action"] == "copy" for r in records):
            # Of a version that didn't note what was being copied.
            paths = [p for r in records for p in (r["path_before"], r["path_after"]) if p]
            await asyncio.to_thread(_cleared, {Path(p).parent for p in paths})
        seen = libraries.signature(library, folder)
        for read in detail.get("read") or []:
            if read["files"]:
                libraries.keep(library, read["folder"], read["files"])
        for went in detail.get("went") or []:
            # A check in between may have read what was there of it.
            place = self.service.trail().named(str(went["at"]))
            if place is not None and place[1] in libraries.folders(place[0]):
                libraries.left(*place, went["files"])
                given_back(self.service, *place)
        found = self.service.proposals.find(library, folder)
        if found is not None and found["detail"].get("seen") == seen:
            # The curator's own writing is no change a later match should take it again for.
            now = {**found["detail"], "seen": libraries.signature(library, folder)}
            self.service.proposals.set_state(found["id"], found["state"], now)
        left = [r["note"] for r in detail["results"] if r["outcome"] != "undone"]
        return [*map(str, left), *([detail["stays"]] if detail.get("stays") else [])]

    # A unit whose worker the system stopped each time ─────────────────────────

    async def given_up(
        self, scheduler: Scheduler, job: dict[str, Any], subject: str
    ) -> tuple[str, Any]:
        """What is done for a unit that isn't tried again, and what it comes to: an album is put
        back as it was, and its job goes on with the next; of an Undo it is told how far it is."""
        kind, said = job["kind"], given_up(job)
        if kind == "apply":
            return "done", {
                "state": "failed",
                "code": "stopped",
                **await self._unwritten(scheduler, job, subject, said),
            }
        if kind == "undo" and not job["params"].get("look"):
            return await self._half_undone(scheduler, job, subject)
        if kind in ("artist-files", "album-artist"):
            await asyncio.to_thread(left_half_way, self.artists, job, subject)
        return "failed", said

    async def _unwritten(
        self, scheduler: Scheduler, job: dict[str, Any], folder: str, said: str
    ) -> dict[str, Any]:
        """An album that isn't to be written any more, put back: why, and whether some stayed."""
        number, library = int(job["id"]), int(job["params"]["library"])
        if "unit" in job:
            # A stop meanwhile, or a folder that is away, and this is done first after it.
            self.jobs.gives_up(number, int(job["unit"]))
        if self._written_since(number, folder):
            why = "Another job wrote to it since, so what was written of it stays. In its Changes,"
            return {"reason": f"{said} {why} undo that one first and then this one.", "part": True}
        making = self.jobs.making(number, folder) or []
        if not self.service.undo.can(number, folder) and not making:
            return {"reason": f"{said} Nothing of it was written."}
        tries = 0
        async with scheduler.holds(number, self._on_its_way(number, folder, making), PATIENCE):
            while True:
                outcome, detail = await self._once(scheduler, number, library, folder)
                if scheduler.gone(str(library)):
                    return {"reason": said}
                if (trouble := troubled(detail)) is not None:
                    raise Trouble(trouble)
                # What was written lies there: its folder isn't one that is yet to be made.
                back = {"id": number, "kind": "undo", "library": job["library"], "subject": folder}
                back["params"] = {"library": library, "of": number}
                if await asyncio.to_thread(missing, self.jobs, self.service.libraries, back):
                    scheduler.waits_for(number, back)
                    raise Away
                tries += 1
                whole = outcome == "done" and not detail.get("stays")
                whole = whole and all(r["outcome"] == "undone" for r in detail["results"])
                if whole or tries >= TRIES or detail.get("only_copy"):
                    break
                await asyncio.sleep(1)
            if outcome != "done":
                raise RuntimeError(str(detail))
            left = await self._kept_as_back(number, library, folder, detail)
        if whole:
            return {"reason": f"{said} What was written of it was put back."}
        why = " ".join(dict.fromkeys(filter(None, left))).rstrip(".") or "no reason was given"
        stays = "Some of its files couldn’t be put back"
        again = "Undo, in the album’s Changes, tries that again."
        return {"reason": f"{said} {stays}: {why}. {again}", "part": True}

    def _on_its_way(
        self, job: int, folder: str, making: Iterable[Sequence[str]]
    ) -> set[tuple[str, str]]:
        """The folders an album was being written into, by library."""
        trail, paths = self.service.trail(), [str(place) for place, *_ in making]
        for record in self.service.undo.outline(job, folder):
            if record["action"] != "folder":
                paths.append(str(record["after"] or record["before"]))
        places = {trail.named(at) for at in {os.path.dirname(path) for path in paths}}
        return {(str(place[0]), place[1]) for place in places if place is not None}

    async def _half_undone(
        self, scheduler: Scheduler, job: dict[str, Any], folder: str
    ) -> tuple[str, Any]:
        """An Undo given up on half way: what is back is told by the files, as the Undo itself
        would, and the rest is for another one. By a worker that changes nothing but the hidden
        files left."""
        hooks = scheduler.hooks["undo"]
        assert hooks.prepare is not None
        for _ in range(TRIES):
            given = {**job["params"], **hooks.prepare(job, folder), "stopped": STOPPED_AT}
            queue = f"{str(job['library']).split(':')[0]}:back"
            outcome, detail, _asked = await scheduler.ask(queue, "undo", folder, given)
            if outcome == "done" or scheduler.gone(str(job["library"])):
                break
        if outcome != "done":
            return "failed", f"{given_up(job)} {HALF_BACK}"
        return "done", {**detail, "stopped": f"{given_up(job)} {HALF_BACK}"}
