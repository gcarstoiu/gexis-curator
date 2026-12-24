# SPDX-License-Identifier: GPL-3.0-or-later
"""A library whose music comes from another folder (decision 0092), moved or copied into its
own. The other folder is a library of its own, kept for that one (source_for), as a watched
folder's is: its folders are identified there, and an album lands in the library, by the
library's names, when its release is used or when the user has the identified ones moved.
From then on it is the library's, and every action works on it there."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aiohttp import web

from .answers import worked_out
from .apply import written_all
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .editing import taken_up
from .jobs import SCHEDULER_KEY, Jobs
from .library import SERVICE_KEY, Libraries, LibraryService, chosen_destination, queue_check
from .players import BUSY, PLAYERS_KEY
from .proposals import MatchService, place

log = logging.getLogger(__name__)

# States in which an album is being worked on, and can't be moved.
_BUSY = ("working", "editing", "applying")
# Jobs that only read, which a change of what happens to the files needn't wait for.
_READS = ("scan", "report")


@dataclass(frozen=True)
class Held:
    """What is still in the folder a library's music comes from: identified and ready to go,
    asked for before and why it stayed, being worked on, still to identify; and how many went
    as copies."""

    ready: list[str]
    stayed: dict[str, str]
    working: int
    identify: int
    copied: int


@dataclass
class MovingService:
    libraries: Libraries
    jobs: Jobs
    matches: MatchService
    _held: dict[int, tuple[str, Held]] = field(default_factory=dict)

    def held(self, source: Mapping[str, Any]) -> Held:
        """What a source holds, worked out again once its proposals, its folders or its moves
        have changed."""
        number = int(source["id"])
        _counts, changed = self.matches.proposals.counts(number)
        ended = self.libraries.conn.execute(
            "SELECT COUNT(*), MAX(finished) FROM jobs WHERE library IN (?, ?)",
            (str(number), f"{number}:you"),
        ).fetchone()
        mark = f"{changed}#{self.libraries.summed(number)}#{ended}"
        kept = self._held.get(number)
        if kept is None or kept[0] != mark:
            kept = (mark, self._counted(number))
            self._held[number] = kept
        return kept[1]

    def _counted(self, source: int) -> Held:
        briefs = {b["folder"]: b for b in self.matches.proposals.briefs(source)}
        reasons = self._reasons(source)
        beside = self.matches.keeps(source)
        ready: list[str] = []
        stayed: dict[str, str] = {}
        working = identify = copied = 0
        for folder, named in self.matches.named_releases(source).items():
            found = briefs.get(folder)
            if found is not None and found["detail"].get("copied"):
                copied += 1
            elif place(found, named) != "library":
                identify += folder not in beside
            elif found is not None and found["state"] in _BUSY:
                working += 1
            elif folder in reasons:
                stayed[folder] = reasons[folder]
            else:
                ready.append(folder)
        return Held(ready, stayed, working, identify, copied)

    def _reasons(self, source: int) -> dict[str, str]:
        """Why each album asked to go stayed, by what its last move came to."""
        out: dict[str, str] = {}
        for folder, state, result, error in self.libraries.conn.execute(
            "SELECT u.subject, u.state, u.result, u.error FROM units u JOIN jobs j ON"
            " j.id = u.job_id WHERE j.library IN (?, ?) AND j.kind IN ('edit', 'apply')"
            " AND json_extract(j.params, '$.place') IS NOT NULL"
            " AND u.state IN ('done', 'failed') ORDER BY j.id",
            (str(source), f"{source}:you"),
        ):
            came = json.loads(result) if result else {}
            why = error if state == "failed" else came.get("reason")
            if why:
                out[str(folder)] = str(why)
            else:
                out.pop(str(folder), None)
        return out

    def can_go_back(self, home: Mapping[str, Any], source: Mapping[str, Any]) -> bool:
        """Whether the library can be the folder its music comes from again: the other was
        made for it, and holds nothing."""
        copied = self.libraries.conn.execute(
            "SELECT 1 FROM proposals WHERE library_id = ?"
            " AND json_extract(detail, '$.copied') IS NOT NULL LIMIT 1",
            (source["id"],),
        ).fetchone()
        return not copied and (
            self.libraries.made_for(home, source) and not self.libraries.folders(int(home["id"]))
        )

    def under_way(self, *numbers: int) -> bool:
        """Whether a job of these libraries works on albums, or waits to: it reads what
        happens to the files as it runs."""
        return any(kind not in _READS for kind in self.unfinished(*numbers))

    def unfinished(self, *numbers: int) -> list[str]:
        """The kinds of these libraries' jobs that run, wait or are paused."""
        mine = {str(n) for n in numbers}
        return [
            str(kind)
            for queue, kind in self.jobs.conn.execute(
                "SELECT library, kind FROM jobs WHERE state IN ('queued', 'running', 'paused')"
            )
            if str(queue).split(":")[0] in mine
        ]


MOVING_KEY = web.AppKey("moving", MovingService)


def adopt(service: LibraryService, matches: MatchService) -> None:
    """As the service starts: a library that built a clean copy (0004) has its copies in the
    library from now on, and its folder as where they come from. No file is touched, and
    albums copied before aren't offered again."""
    libraries = service.libraries
    for old in libraries.all(counts=False):
        if old["mode"] != "copy" or not old["copy_to"] or old["source_for"]:
            continue
        to, into = Path(old["copy_to"]), None
        for other in libraries.all(counts=False):
            home = Path(other["folder"])
            if other["id"] == old["id"] or not (to == home or home in to.parents):
                continue
            into = other
            break
        if into is not None and (into["source_for"] or into["watched_for"]):
            continue  # another library's old or watched folder: it stays as it is
        home_id = libraries.bring(
            old["id"], "copy", to, int(into["id"]) if into is not None else None
        )
        _copied_before(matches, old["id"])
        log.info(
            "Library %d now holds the copies made of library %d",
            home_id,
            old["id"],
            extra={"library": home_id},
        )
        home_now = libraries.get(home_id)
        assert home_now is not None
        queue_check(service, home_now, {"load": True} if into is None else None)


def _copied_before(matches: MatchService, source: int) -> None:
    """Albums whose copy was written before 0092 say so. One written in place, before the
    library built a copy, wasn't."""
    for brief in matches.proposals.briefs(source):
        job = brief["detail"].get("applied_by")
        if brief["state"] != "applied" or job is None:
            continue
        result = matches.jobs.result(int(job), brief["detail"].get("from") or brief["folder"])
        if result and result.get("mode") not in (None, "copy"):
            continue
        detail = {**brief["detail"], "copied": (result or {}).get("to") or brief["folder"]}
        matches.proposals.set_state(brief["id"], "applied", detail)


def _mount(path: Path) -> str:
    """The mount a folder is on. Two of them can't be renamed between, even on one disk,
    which their device number doesn't tell."""
    try:
        text = Path("/proc/self/mountinfo").read_text(encoding="utf-8")
    except OSError:
        return str(path.stat().st_dev)
    points = {line.split(" ")[4].replace("\\040", " ") for line in text.splitlines()}
    return next((str(p) for p in (path, *path.parents) if str(p) in points), "/")


def _source(request: web.Request) -> tuple[MovingService, dict[str, Any] | None]:
    service = request.app[MOVING_KEY]
    library = service.libraries.get(int(request.match_info["id"]))
    return service, library if library and library["source_for"] else None


async def show_sources(request: web.Request) -> web.Response:
    """The folders a library's music comes from, and what each still holds."""
    service = request.app[MOVING_KEY]
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)

    def found() -> dict[str, Any]:
        out = []
        for source in service.libraries.sources(library["id"]):
            held = service.held(source)
            out.append(
                {
                    "library": source["id"],
                    "folder": source["folder"],
                    "copy_to": source["copy_to"],
                    "mode": source["mode"],
                    "there": Path(source["folder"]).is_dir(),
                    "ready": len(held.ready),
                    "stayed": len(held.stayed),
                    "working": held.working,
                    "copied": held.copied,
                    "identify": held.identify,
                    "back": service.can_go_back(library, source),
                }
            )
        counts, changed = service.matches.proposals.counts(library["id"])
        own = {
            "albums": len(service.matches.albums(library["id"])),
            "identify": service.matches.to_identify(library["id"], changed),
            "edited": counts.get("edited", 0),
        }
        return {"sources": out, "own": own}

    return await worked_out(request, found)


async def show_move(request: web.Request) -> web.Response:
    """What moving a source's identified albums would do, for its sheet."""
    service, source = _source(request)
    if source is None:
        return refuse("not found", NO_LIBRARY, 404)

    def plan() -> dict[str, Any]:
        held = service.held(source)
        going = set(held.ready) | set(held.stayed)
        discs = service.libraries.discs(source["id"])
        folders = {p for f in going for p in discs.get(f) or [f]}
        sizes = service.libraries.conn.execute(
            "SELECT folder, SUM(size) FROM files WHERE library_id = ? GROUP BY folder",
            (source["id"],),
        )
        # What waits to be written for them, other than new names, which they get anyway.
        proposals = service.matches.proposals
        waiting = sum(
            1
            for b in proposals.briefs(source["id"])
            if b["state"] == "edited"
            and b["folder"] in going
            and set(written_all((proposals.get(b["id"]) or {}).get("chosen") or {}, False))
            - {"rename"}
        )
        to = Path(source["copy_to"])
        free = None
        if to.is_dir():
            space = os.statvfs(to)
            free = space.f_bavail * space.f_frsize
        return {
            "mode": source["mode"],
            "folder": source["folder"],
            "to": source["copy_to"],
            "ready": held.ready,
            "stayed": [{"folder": f, "reason": why} for f, why in held.stayed.items()],
            "waiting": waiting,
            "bytes": sum(int(size or 0) for folder, size in sizes if folder in folders),
            "free": free,
            "renames": source["mode"] == "move" and _mount(Path(source["folder"])) == _mount(to),
        }

    return await worked_out(request, plan)


async def move_albums(request: web.Request) -> web.Response:
    """Have a source's identified albums go into the library: worked out first, with the names
    the library's profile gives them, then written. Without folders, every one that is ready."""
    service, source = _source(request)
    body = await read_json(request, {"folders": list}, optional=("folders",))
    if source is None:
        return refuse("not found", NO_LIBRARY, 404)
    held = await asyncio.to_thread(service.held, source)
    can = [*held.ready, *held.stayed]
    asked = body.get("folders")
    if asked is None:
        folders = held.ready
    elif not all(isinstance(f, str) for f in asked):
        return refuse("folders", UNEXPECTED, 422)
    else:
        wanted = set(asked)
        folders = [f for f in can if f in wanted]
    if not folders:
        return refuse(
            "nothing",
            "no album there is ready to go now: they went already, or a job is on them. "
            "Reload the page.",
            409,
        )
    for folder in (Path(source["folder"]), Path(source["copy_to"])):
        if not folder.is_dir():
            return refuse("gone", f"{folder} can’t be found. Check that it is still mounted.", 409)
    taken_up(service.matches, source["id"], folders)
    params = {
        "library": source["id"],
        "album": {},
        "tracks": {},
        "cover": None,
        "rename": True,
        "write": True,
        # Every album goes, one whose names are right already too, and is written at once.
        "place": source["mode"],
    }
    job = service.jobs.add(f"{source['id']}:you", "edit", folders, params)
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job), "albums": len(folders)}, status=202)


async def set_mode(request: web.Request) -> web.Response:
    """What happens to a library's files (0004, 0092): cleaned where they are, or moved or
    copied into another folder, which is the library from then on. For the folder its music
    comes from: another way for its albums to go, or the library back in that folder while
    nothing has gone."""
    service = request.app[MOVING_KEY]
    body = await read_json(request, {"mode": str, "copy_to": object})
    libraries = service.libraries
    library = libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if library.get("watched_for"):
        # A watched folder's albums always move into the library it is watched for.
        return refuse(
            "watched",
            "a watched folder’s albums always move into the library it is watched for.",
            409,
        )
    mode = body["mode"]
    if mode not in ("inplace", "copy", "move"):
        return refuse("mode", UNEXPECTED, 422)
    if mode != "copy" and not os.access(library["folder"], os.W_OK):
        return refuse(
            "readonly",
            "the library’s folder is mounted read-only, so it can only build a clean copy.",
            422,
        )
    home = libraries.landing(library)
    came = home["id"] != library["id"]
    asked = body["copy_to"]
    same = came and mode != "inplace" and asked in (None, library["copy_to"])
    if came and not same and not service.can_go_back(home, library):
        return refuse(
            "there",
            f"albums are in {library['copy_to']} already, so the library stays there.",
            409,
        )
    if not came and mode != "inplace" and libraries.sources(library["id"]):
        return refuse(
            "sources", "its music comes from another folder already. Change that one.", 409
        )
    target: Path | None = None
    into: dict[str, Any] | None = None
    if mode != "inplace" and not same:
        others = request.app[SERVICE_KEY]
        target, into, refused = chosen_destination(
            others, asked, Path(library["folder"]), leave_out=home["id"] if came else None
        )
        if refused is not None:
            return refused
    leaves = came and not same
    if service.under_way(library["id"], home["id"]) or (leaves and service.unfinished(home["id"])):
        return refuse("busy", BUSY, 409)
    now = home["id"]
    if same:
        libraries.set_mode(library["id"], mode, Path(library["copy_to"]))
    else:
        if came:
            now = _back(service, library, home)
        if target is not None:
            now = libraries.bring(
                library["id"], mode, target, int(into["id"]) if into is not None else None
            )
            made = libraries.get(now)
            assert made is not None
            if into is None:
                queue_check(request.app[SERVICE_KEY], made, {"load": True})
                if SCHEDULER_KEY in request.app:
                    request.app[SCHEDULER_KEY].poke()
    log.info("Library %d: mode, now %s, changed", now, mode, extra={"library": now})
    shown = libraries.get(now)
    assert shown is not None
    reshaped = request.app[PLAYERS_KEY].rework(shown)
    return web.json_response(
        {"library": request.app[SERVICE_KEY].shown(shown), "reshaped": reshaped}
    )


def _back(service: MovingService, source: dict[str, Any], home: dict[str, Any]) -> int:
    """The library back in the folder its music came from, as nothing went to the other: that
    one goes, with the checks made of it."""
    for job in service.jobs.all():
        if str(job["library"]).split(":")[0] == str(home["id"]):
            service.jobs.conn.execute("DELETE FROM units WHERE job_id = ?", (job["id"],))
            service.jobs.conn.execute("DELETE FROM jobs WHERE id = ?", (job["id"],))
    service.libraries.unbring(source["id"], home["id"])
    return int(source["id"])


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/sources", show_sources)
    app.router.add_get(r"/api/libraries/{id:\d+}/move", show_move)
    app.router.add_post(r"/api/libraries/{id:\d+}/move", move_albums)
    app.router.add_post(r"/api/libraries/{id:\d+}/mode", set_mode)
