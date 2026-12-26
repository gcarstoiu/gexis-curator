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
import os
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from aiohttp import web

from . import faults, plays
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .jobs import SCHEDULER_KEY, plain
from .library import SERVICE_KEY, LibraryService, resolve
from .mend import Mended
from .scan import read_file
from .slots import SlotClient
from .sources import SOURCES_KEY

# The hidden folder of a library that files were moved aside to before 0105, and still are
# where no other folder can be made beside the library.
INSIDE = ".quarantine"
NAME = "Quarantine"
# Where the user last had them put.
SETTING = "quarantine.folder"

# How long the files are played for, in all; those left are known by their beginning and end.
LONG = 60.0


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
    if same and not again and known and known["kind"] != "disk" and f.get("looked", True):
        return {**known, "size": f["size"]}
    size = stat.st_size if stat is not None else f["size"]
    # Its end is all there is to look at again: what was found there was the curator's mistake.
    ending = same and not again and not f.get("looked", True)
    if known and not ending and time.monotonic() >= until:
        return {**known, "size": size, "before": True}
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
        out[n] |= look_at(root, f, again, until)
    return out


# The service's side ----------------------------------------------------------------


def _files(
    service: LibraryService, library: int, folders: Iterable[str] | None = None
) -> list[dict[str, Any]]:
    """The library's files that don't play, or can't be read, but for those the user left."""
    libraries = service.libraries
    ignored = libraries.ignored(library)
    return [
        f
        for f in libraries.wrong(library, folders)
        if f["name"] not in ignored.get(f["folder"], ()) and not (f["wrong"] or {}).get("left")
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
    looked at again, or with again, all; of a health check (job), those it played."""
    service = request.app[SERVICE_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    number = int(library["id"])
    folders: list[str] | None = None
    if (job := request.query.get("job", "")).isdigit():
        folders = await asyncio.to_thread(_played_by, service, number, int(job))
    files = await asyncio.to_thread(_files, service, number, folders)
    if "name" in request.query:  # one of them, from the health report
        asked = f"{request.query.get('folder', '')}/{request.query['name']}"
        files = [f for f in files if f"{f['folder']}/{f['name']}" == asked]
    looked: list[dict[str, Any]] = []
    if files:
        again = request.query.get("again") == "1"
        params = {"root": library["folder"], "files": files, "again": again}
        outcome, looked, _ = await request.app[SCHEDULER_KEY].ask("unread", "unread", "", params)
        if outcome != "done":
            return refuse("failed", f"the files couldn’t be read again: {plain(str(looked))}", 502)
    # The library has each as it is now.
    for one in looked:
        if (read := one.pop("read", None)) is not None:
            service.libraries.keep(number, one["folder"], [read])
    kept = request.app[SOURCES_KEY].get(SETTING)
    to = await asyncio.to_thread(place_for, service, library, kept)
    return web.json_response(
        {
            "files": [f for f in looked if f["kind"] not in ("well", "gone")],
            "well": sum(1 for f in looked if f["kind"] == "well"),
            # Where those are that play now, whose folders are to be identified again.
            "mended": sorted({f["folder"] for f in looked if f["kind"] == "well"}),
            # Those there was no time for, which are as they were.
            "before": sum(1 for f in looked if f.get("before")),
            "to": str(to),
            "how": "copy" if library["mode"] == "copy" else "move",
            "root": library["folder"],
        }
    )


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
    there = {(f["folder"], f["name"]) for f in _files(service, int(library["id"]))}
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
