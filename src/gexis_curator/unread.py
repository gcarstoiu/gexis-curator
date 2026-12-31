# SPDX-License-Identifier: GPL-3.0-or-later
"""Music files that don't play (decisions 0105 and 0113): those that can't be read, and those
that stop early or are damaged inside, each with what is wrong with it; and putting them
together in one folder, quarantine, where they can be looked at and no player finds them.

A library the curator changes has its files moved there, which each album's Changes can undo.
A folder that albums are only copied from is never changed (0004): the files are copied, and
no longer listed.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from functools import partial
from pathlib import Path
from typing import Any

from aiohttp import web

from . import faults, plays
from .alone import aalone, alone
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .jobs import SCHEDULER_KEY, plain
from .library import SERVICE_KEY, LibraryService, resolve
from .mend import Mended
from .scan import read_file
from .slots import SlotClient
from .sources import SOURCES_KEY

log = logging.getLogger(__name__)

# The hidden folder of a library that files were moved aside to before 0105, and still are
# where no other folder can be made beside the library.
INSIDE = ".quarantine"
NAME = "Quarantine"
# Where the user last had them put.
SETTING = "quarantine.folder"

# How long the files are played for, in all; those left are known by their beginning and end.
LONG = 60.0


UNLOOKED = "The curator couldn’t look at this file. Its file is as it was."


def _unlooked(f: Mapping[str, Any], _error: Exception) -> dict[str, Any]:
    """A file that couldn't be looked at: told apart as one that can't be read."""
    return {"kind": "file", "size": f.get("size") or 0, "why": UNLOOKED}


def look_at(root: Path, f: Mapping[str, Any], again: bool, until: float) -> dict[str, Any]:
    """What is wrong with one file: as was found before, where it hasn't changed since, or
    looked at again. kind: "well" where it plays now, "gone", else plays.py's or faults.py's.
    read: the file as the index is to have it, where it was looked at. before: as was found
    before, though it was to be looked at again: there was no time left for it."""
    path = root / f["folder"] / f["name"]
    known = f.get("wrong")
    try:
        stat = path.stat()
    except FileNotFoundError:
        return {"kind": "gone", "size": 0, "why": "It is gone since the last check."}
    except OSError:
        stat = None
    same = stat is not None and (stat.st_size, stat.st_mtime_ns) == (f["size"], f["mtime_ns"])
    settled = f.get("looked", True)  # else only an earlier version judged it (_renew)
    if same and not again and known and known.get("kind") != "disk" and settled:
        return {"kind": "file", **known, "size": f["size"]}
    size = stat.st_size if stat is not None else f["size"]
    # One that wasn't played whole is judged as it was then: by its beginning and its end.
    ending = same and not again and not settled and not f.get("played")
    if known and settled and time.monotonic() >= until:
        return {"kind": "file", **known, "size": size, "before": True}
    try:
        opened: dict[str, Mended | None] = {}
        read = read_file(path, opened)
        if "error" in read:
            wrong: Mapping[str, Any] | None = faults.why(path, until)
        else:
            how = opened.get(path.name)
            if ending:
                wrong = plays.ends(path, read["length"]) or plays.begin({path: how})[path]
            else:
                wrong = plays.whole(path, read["length"], how)
                read["played"] = plays.today()
    except OSError as error:
        why = f"The disk gave an error while it was read ({error.strerror})."
        return {"kind": "disk", "size": size, "why": why}
    read["wrong"] = dict(wrong) if wrong else None
    if wrong is None:
        return {"kind": "well", "size": size, "why": "It plays now.", "read": read}
    return {**wrong, "size": size, "read": read}


def look(_subject: str, params: Mapping[str, Any], _slots: SlotClient) -> list[dict[str, Any]]:
    """The question the list asks as it opens: what is wrong with every file that doesn't
    play; again: each looked at once more, whether it changed or not, and those played the
    longest ago first, as there may not be time for all."""
    root, until = Path(params["root"]), time.monotonic() + LONG
    again, files = bool(params.get("again")), params["files"]
    out: list[dict[str, Any]] = [{} for _ in files]
    for n in sorted(range(len(files)), key=lambda n: files[n].get("played") or ""):
        f = files[n]
        out[n] = {"folder": f["folder"], "name": f["name"], "unread": f["unread"]}
        # One file that can't be looked at is listed as one, and the others are looked at.
        out[n] |= alone(
            partial(look_at, root, f, again, until),
            partial(_unlooked, f),
            log,
            "A file couldn't be looked at",
            f["folder"],
            f["name"],
        )
    return out


# The service's side ----------------------------------------------------------------

# How many of the damaged files that play are sent where a health check ends.
FIRST = 200


def _files(
    service: LibraryService, library: int, folders: Iterable[str] | None = None, small: bool = False
) -> list[dict[str, Any]]:
    """The library's files that don't play, or can't be read, but for those the user left; small:
    with those that play though they are damaged."""
    libraries = service.libraries
    ignored = libraries.ignored(library)
    return [
        f
        for f in libraries.wrong(library, folders)
        if f["name"] not in ignored.get(f["folder"], ())
        and not (wrong := f["wrong"] or {}).get("left")
        and (small or not wrong.get("small"))
    ]


def place_for(service: LibraryService, library: Mapping[str, Any], kept: str | None) -> Path:
    """Where the files go: where the user last had them put; else a folder beside the
    library's, where no player looks; else, where none can be made there, a hidden one in it."""
    if kept and (found := resolve(kept, service.folders)) is not None and _may(found[0]):
        return found[0]
    home = Path(service.libraries.landing(dict(library))["folder"])
    beside = home.parent / NAME
    inside_a_mount = any(m == home.parent or m in home.parent.parents for m in service.folders)
    if inside_a_mount and _may(beside) and not _in_a_library(service, beside):
        return beside
    return home / INSIDE


def _may(folder: Path) -> bool:
    """Whether files can be written there, the folder made if it isn't there."""
    at = folder if folder.exists() else folder.parent
    return at.is_dir() and os.access(at, os.W_OK)


def _in_a_library(service: LibraryService, folder: Path) -> bool:
    homes = [Path(os.path.realpath(lib["folder"])) for lib in service.libraries.all(counts=False)]
    return any(folder == h or h in folder.parents for h in homes)


def _played_by(service: LibraryService, library: int, job: int) -> list[str]:
    """The folders a health check has played so far, disc folders each for itself."""
    found = service.jobs.get(job)
    if found is None or str(found["library"]).split(":")[0] != str(library):
        return []
    discs = service.libraries.discs(library)
    done = [str(u["subject"]) for u in service.jobs.results(job) if u["state"] == "done"]
    return [piece for folder in done for piece in discs.get(folder) or [folder]]


async def show(request: web.Request) -> web.Response:
    """The files that don't play, and where quarantine would be: those that can't be read now
    looked at again, or with again, all; of a health check (job), those it played, with those
    that play though they are damaged."""
    service = request.app[SERVICE_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    number = int(library["id"])
    folders: list[str] | None = None
    if (job := request.query.get("job", "")).isdigit():
        folders = await asyncio.to_thread(_played_by, service, number, int(job))
    one = "name" in request.query  # one of them, from the health report
    files = await asyncio.to_thread(_files, service, number, folders, one or folders is not None)
    if one:
        asked = f"{request.query.get('folder', '')}/{request.query['name']}"
        files = [f for f in files if f"{f['folder']}/{f['name']}" == asked]
    looked: list[dict[str, Any]] = []
    again = request.query.get("again") == "1"
    # Damaged ones that play can be thousands: a health check's are told by their number, and the
    # first of them as they are known; the health report has them all.
    small = [f for f in files if not one and (f["wrong"] or {}).get("small")]
    files = [f for f in files if one or not (f["wrong"] or {}).get("small")]
    if files:
        params = {"root": library["folder"], "files": files, "again": again}
        outcome, looked, _ = await request.app[SCHEDULER_KEY].ask("unread", "unread", "", params)
        if outcome != "done":
            return refuse("failed", f"the files couldn’t be read again: {plain(str(looked))}", 502)
    _keep(service, number, looked)

    def fine(f: Mapping[str, Any]) -> bool:
        return f["kind"] == "well" or (not one and bool(f.get("small")))

    kept = request.app[SOURCES_KEY].get(SETTING)
    to = await asyncio.to_thread(place_for, service, library, kept)
    return web.json_response(
        {
            "files": [f for f in looked if f["kind"] != "gone" and not fine(f)],
            "well": sum(map(fine, looked)),
            # Where those are that can be read now, whose folders are to be identified again: one
            # that could be was identified with its album all the same.
            "mended": sorted({f["folder"] for f in looked if fine(f) and f["unread"]}),
            "small": len(small),
            "few": [
                {**{k: f[k] for k in ("folder", "name", "unread", "size")}, **f["wrong"]}
                for f in small[:FIRST]
            ],
            # Those there was no time for, which are as they were.
            "before": sum(1 for f in looked if f.get("before")),
            "to": str(to),
            "how": "copy" if library["mode"] == "copy" else "move",
            "root": library["folder"],
        }
    )


def _keep(service: LibraryService, library: int, looked: Iterable[dict[str, Any]]) -> None:
    """The library has each file looked at as it is now."""
    read: dict[str, list[dict[str, Any]]] = {}
    for one in looked:
        if (found := one.pop("read", None)) is not None:
            read.setdefault(one["folder"], []).append(found)
    for folder, files in read.items():
        service.libraries.keep(library, folder, files)


# How many are looked at in one go after an update: what they came to shows after each.
FEW = 20


async def _renew(app: web.Application) -> None:
    """What an earlier version said of files is looked at again as the service starts, where this
    one judges them otherwise (decision 0124). Until then nothing is said of them: their list,
    which lost some every few seconds, was drawn anew each time (rc.33 findings). By a worker of
    its own, so that nobody who opens the list waits for it."""
    service = app[SERVICE_KEY]
    for library in service.libraries.all(counts=False):
        # One library that can't be looked at again is told, and the others are.
        await aalone(
            partial(_renew_in, app, service, library),
            lambda _: None,
            log,
            "Files said not to play couldn't be looked at again",
            library["id"],
        )


async def _renew_in(app: web.Application, service: LibraryService, library: dict[str, Any]) -> None:
    """One library's files said to be damaged, looked at again."""
    number = int(library["id"])
    found = await asyncio.to_thread(service.libraries.wrong, number, None, True)
    if not (files := [f for f in found if not f["looked"]]):
        return
    log.info("Library %d: %d files said to be damaged are looked at again", number, len(files))
    done: Counter[str] = Counter()
    for at in range(0, len(files), FEW):
        params = {"root": library["folder"], "files": files[at : at + FEW], "again": False}
        outcome, looked, _ = await app[SCHEDULER_KEY].ask("renew", "unread", "", params)
        # Removed meanwhile, or its disk isn't there: at the next start.
        if outcome != "done" or service.libraries.found(number) is None:
            break
        for f in looked:
            well = f["kind"] == "well"
            done["whole" if well else "small" if f.get("small") else f["kind"]] += 1
        _keep(service, number, looked)
    whole, small = done.pop("whole", 0), done.pop("small", 0)
    log.info(
        "Library %d: of %d files looked at again %d are whole, %d play but are damaged,"
        " %d don’t play",
        number,
        whole + small + sum(done.values()),
        whole,
        small,
        sum(done.values()),
    )


def renewing() -> Callable[[web.Application], AsyncIterator[None]]:
    async def run(app: web.Application) -> AsyncIterator[None]:
        async def look_again() -> None:
            try:
                await _renew(app)
            except Exception:
                log.exception("Looking again at files said not to play failed")

        task = asyncio.create_task(look_again())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    return run


async def quarantine(request: web.Request) -> web.Response:
    """Have files that don't play put in quarantine: all of them, or those named."""
    service = request.app[SERVICE_KEY]
    body = await read_json(request, {"files": list, "to": str}, optional=("to",))
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    settings = request.app[SOURCES_KEY]
    to = place_for(service, library, settings.get(SETTING))
    if body.get("to") and body["to"] != str(to):
        found = resolve(body["to"], service.folders)
        if found is None or not found[0].is_dir():
            return refuse("folder", "that folder can’t be used. Choose another.", 422)
        to = found[0]
        if _in_a_library(service, to):
            return refuse(
                "library",
                "that folder is in a library, where players find what is in it. Choose one "
                "outside it.",
                422,
            )
        settings.put(SETTING, str(to))
    if not _may(to):
        return refuse("readonly", "nothing can be written there. Choose another folder.", 422)
    there = {(f["folder"], f["name"]) for f in _files(service, int(library["id"]), small=True)}
    names: dict[str, list[str]] = {}
    whys: dict[str, dict[str, str]] = {}
    for one in body["files"]:
        if not isinstance(one, dict):
            return refuse("files", UNEXPECTED, 422)
        folder, name = str(one.get("folder")), str(one.get("name"))
        if (folder, name) in there:
            names.setdefault(folder, []).append(name)
            whys.setdefault(folder, {})[name] = str(one.get("why") or "")[:300]
    if not names:
        return refuse("nothing", "those files play now, or are gone. Reload the page.", 409)
    jobs = service.jobs
    params = {
        "library": library["id"],
        "albums": len(names),
        "quarantine": str(to),
        "copy": library["mode"] == "copy",
        "names": names,
        "whys": whys,
    }
    job = jobs.add(f"{library['id']}:you", "apply", list(names), params)
    request.app[SCHEDULER_KEY].poke()
    files = sum(map(len, names.values()))
    return web.json_response({"job": jobs.get(job), "files": files, "to": str(to)}, status=202)


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/unreadable", show)
    app.router.add_post(r"/api/libraries/{id:\d+}/quarantine", quarantine)
