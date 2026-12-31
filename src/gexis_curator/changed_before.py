# SPDX-License-Identifier: GPL-3.0-or-later
"""Folders whose files changed after they were identified, where the version before didn't note
it (review of release candidate 31): they said Sure, and using many at once took them. Looked
for once, at the first start with this, in what that version kept; from then on a check notes
what it finds (proposals.noticed).

A folder's files, as they were when it was identified, are one mark (seen). Which of them
changed is told by when the index last wrote each: a check writes only the files it reads. What
the curator wrote into a folder itself made the same difference, and wasn't always kept as its
own: such a folder is left as it is, as is any where that can't be told."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import sqlite3
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from dataclasses import dataclass
from functools import partial
from typing import Any

from aiohttp import web

from .alone import alone
from .db import whole
from .proposals import FOUND, MATCH_KEY, MatchService, paths_of
from .settings import Settings

log = logging.getLogger(__name__)
# Noted once it was done.
KEY = "match.changed_before"
_STATES = ", ".join(f"'{state}'" for state in FOUND)
# Later than any job: a folder another album's tracks were written in, whenever that was.
_ALWAYS = "~"


@dataclass(frozen=True)
class Changed:
    library: int
    folder: str
    seen: str
    names: list[str]
    # Every file of it, as which of them changed can't be told.
    every: bool


def _ended(conn: sqlite3.Connection, jobs: Iterable[int]) -> dict[tuple[int, str], str]:
    """When each of these jobs was done with each folder."""
    return {
        (job, str(folder)): str(finished)
        for job in set(jobs)
        for folder, finished in conn.execute(
            "SELECT subject, finished FROM units WHERE job_id = ? AND finished IS NOT NULL", (job,)
        )
    }


def _written(conn: sqlite3.Connection) -> dict[str, str]:
    """When the curator last wrote into each folder, or tried to, by what its jobs say."""
    out: dict[str, str] = {}
    for subject, finished, was, to, read, sorted_to in conn.execute(
        "SELECT u.subject, u.finished, json_extract(u.result, '$.from'),"
        " json_extract(u.result, '$.to'), json_extract(u.result, '$.read'),"
        " json_extract(u.result, '$.loose.others') FROM units u JOIN jobs j ON j.id = u.job_id"
        " WHERE j.kind IN ('apply', 'undo', 'delete-copies') AND u.finished IS NOT NULL"
    ):
        for folder in (subject, was, to):
            if isinstance(folder, str):
                out[folder] = max(out.get(folder, ""), str(finished))
        # Where it wrote beside the album's own folder; an Undo of it does so again.
        others = alone(
            partial(_beside, read, sorted_to),
            lambda _: [],
            log,
            "What a job wrote beside an album couldn't be read",
            str(subject),
        )
        out.update({str(folder): _ALWAYS for folder in others if folder != subject})
    return out


def _beside(read: str | None, sorted_to: str | None) -> list[str]:
    """The folders a job wrote into beside an album's own, as it kept them."""
    return [*json.loads(read or "[]"), *(o["folder"] for o in json.loads(sorted_to or "[]"))]


def _known(found: Mapping[str, Any]) -> set[str]:
    """The files of a folder its releases were set against."""
    other = set(paths_of(found["detail"].get("gathered") or {}))
    names = set()
    for release in found["candidates"]:
        names |= {str(f["file"]) for f in release.get("files") or []}
        names |= set(release.get("extra_files") or [])
    return names - other


def _which(
    service: MatchService, library: int, folder: str, pieces: list[str], seen: str, when: str
) -> tuple[list[str], bool] | None:
    """The files that changed since a folder was identified (when), and whether these are all of
    it as it can't be told which; None where none did, or that is in doubt."""
    rows = [
        (name if piece == folder else f"{piece.rsplit('/', 1)[-1]}/{name}", *row)
        for piece in pieces
        for name, *row in service.proposals.conn.execute(
            "SELECT name, size, mtime_ns, read_at, error FROM files"
            " WHERE library_id = ? AND folder = ? ORDER BY name",
            (library, piece),
        )
    ]
    read = [name for name, _, _, at, error in rows if error is None]
    since = [name for name, _, _, at, error in rows if error is None and at > when]
    if len(since) < len(read) or not since:
        return (since, False) if since else None
    # All were read since: written to by another program, or read once more for an update.
    found = service.proposals.find(library, folder) or {"detail": {}, "candidates": []}
    if known := _known(found):
        added = [name for name in since if name not in known]
        was = hashlib.sha256()  # as Libraries.signatures makes it
        for name, size, mtime, *_ in rows:
            if name not in added:
                was.update(f"{name}\0{size}\0{mtime}\n".encode())
        if added and pieces == [folder] and was.hexdigest() == seen:
            return added, False
        if not added and known - {row[0] for row in rows}:
            return None  # one is gone, and that may be all
    return since, True


def find(service: MatchService) -> list[Changed]:
    """Every folder found and not written yet whose files another program changed since."""
    libraries, conn = service.libraries, service.proposals.conn
    waiting = conn.execute(
        "SELECT library_id, folder, job_id, json_extract(detail, '$.seen') FROM proposals"  # noqa: S608
        f" WHERE state IN ({_STATES}) AND job_id IS NOT NULL"
        " AND IFNULL(json_extract(detail, '$.seen'), '') != ''"
        " AND json_extract(detail, '$.apply_error') IS NULL"
    ).fetchall()
    now = {library: libraries.signatures(library) for library in {row[0] for row in waiting}}
    differ = []
    for library, folder, job, seen in waiting:
        is_now = now[library].get(folder) or libraries.signature(library, folder)
        if is_now is not None and is_now != seen:
            differ.append((library, folder, job, seen))
    if not differ:
        return []
    ended, written = _ended(conn, (job for _, _, job, _ in differ)), _written(conn)
    out = []
    for library, folder, job, seen in differ:
        when = ended.get((job, folder))
        pieces = libraries.discs(library).get(folder) or [folder]
        if when is None or any(written.get(f, "") > when for f in (folder, *pieces)):
            continue
        which = alone(
            partial(_which, service, library, folder, pieces, seen, when),
            lambda _: None,
            log,
            "What changed in a folder couldn't be told",
            library,
            folder,
        )
        if which is not None:
            out.append(Changed(library, folder, seen, *which))
    return out


def _mark(conn: sqlite3.Connection, one: Changed) -> None:
    """One folder, unless it was identified again, or used, meanwhile."""
    where = (
        f"library_id = ? AND folder = ? AND state IN ({_STATES})"
        " AND json_extract(detail, '$.seen') = ?"
    )
    is_it = (one.library, one.folder, one.seen)
    row = conn.execute(
        f"SELECT json_extract(detail, '$.changed') FROM proposals WHERE {where}",  # noqa: S608
        is_it,
    ).fetchone()
    if row is not None:
        names = sorted({*json.loads(row[0] or "[]"), *one.names})
        conn.execute(
            "UPDATE proposals SET detail = json_set(detail, '$.changed', json(?),"  # noqa: S608
            f" '$.changed_all', json(?)) WHERE {where}",
            (json.dumps(names), json.dumps(one.every), *is_it),
        )


def keep(service: MatchService, settings: Settings, found: list[Changed]) -> None:
    """What was found, and that it was looked for, together or not at all."""
    conn = service.proposals.conn
    with whole(conn):
        for one in found:
            _mark(conn, one)
        settings.put(KEY, True)


async def once(app: web.Application) -> None:
    service = app[MATCH_KEY]
    settings = Settings(service.proposals.conn)
    if settings.get(KEY):
        return

    def look() -> list[Changed]:
        found = find(service)
        keep(service, settings, found)
        return found

    found = await asyncio.to_thread(look)
    for library in {one.library for one in found}:
        service.proposals.told(library)
    if found:
        log.info("%d folders changed since they were identified, before that was noted", len(found))


def lifecycle() -> Callable[[web.Application], AsyncIterator[None]]:
    async def run(app: web.Application) -> AsyncIterator[None]:
        async def look() -> None:
            try:
                await once(app)
            except Exception:
                log.exception("Looking for folders changed since they were identified failed")

        task = asyncio.create_task(look())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    return run
