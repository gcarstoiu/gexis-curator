# SPDX-License-Identifier: GPL-3.0-or-later
"""The health check (decision 0113): an action of Library that plays every file of an album
from beginning to end, without a sound, and writes nothing. What doesn't play is listed, for
the user to decide; and what the report is given of each album's release, to compare with."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from typing import Any

from aiohttp import web

from .body import NO_LIBRARY, read_json, refuse
from .jobs import SCHEDULER_KEY, Hooks, Jobs, Step
from .library import Libraries
from .proposals import MatchService

KIND = "health"
# How many files of a folder are played before what they came to is kept: a folder of thousands
# takes hours, and Cancel or a restart comes between two pieces.
PIECE = 100
# Files enough for how fast they were played to say something of the next.
ENOUGH = 200


class HealthService:
    def __init__(self, libraries: Libraries, jobs: Jobs, matches: MatchService) -> None:
        self.libraries, self.jobs, self.matches = libraries, jobs, matches

    def pieces(self, library: int, folder: str) -> list[str]:
        """The folders an album's files are in: its own, or its discs'."""
        return self.libraries.discs(library).get(folder) or [folder]

    def files(self, library: int, folder: str) -> list[dict[str, Any]]:
        """The album's files that can be read; what is wrong with the others is known."""
        rows = self.libraries.rows(library, self.pieces(library, folder))
        return sorted((r for r in rows if r["format"] is not None), key=_at)

    def asked(self, library: int, body: Mapping[str, Any]) -> list[str]:
        """The albums a check is asked for: those named; or all, or all that no check has played
        as they are now."""
        which = body.get("which")
        if which == "all":
            return self.libraries.albums_in(library)
        if which == "unplayed":
            return self.unplayed(library)
        return self.picked(library, body["folders"])

    def unplayed(self, library: int) -> list[str]:
        """The albums with files that no check has played as they are now."""
        album_of = {p: a for a, pieces in self.libraries.discs(library).items() for p in pieces}
        rows = self.libraries.conn.execute(
            "SELECT DISTINCT folder FROM files WHERE library_id = ? AND error IS NULL"
            " AND played IS NULL",
            (library,),
        )
        left = {album_of.get(folder, folder) for (folder,) in rows}
        return [folder for folder in self.libraries.albums_in(library) if folder in left]

    def picked(self, library: int, folders: list[Any]) -> list[str]:
        there = set(self.libraries.albums_in(library))
        return [f for f in dict.fromkeys(folders) if isinstance(f, str) and f in there]

    def about(self, library: int, folders: list[str]) -> dict[str, Any]:
        """How much there is to play, and how long that takes: as fast as the last check of
        the library went; None before one."""
        files = [f for folder in folders for f in self.files(library, folder)]
        size = sum(int(f["size"]) for f in files)
        pace = self.pace(library)
        return {
            "albums": len(folders),
            "files": len(files),
            "bytes": size,
            "seconds": round(size / pace) if pace else None,
        }

    def pace(self, library: int) -> float | None:
        """Bytes a second, of the newest check that played enough: each of its albums' bytes
        over the time from its first to its last, its pauses left out by their size."""
        rows = self.jobs.conn.execute(
            "SELECT id FROM jobs WHERE library = ? AND kind = ? ORDER BY id DESC LIMIT 5",
            (f"{library}:{KIND}", KIND),
        ).fetchall()
        for (job,) in rows:
            files, size, took = self.jobs.conn.execute(
                "SELECT COALESCE(SUM(json_extract(result, '$.files')), 0),"
                " COALESCE(SUM(json_extract(result, '$.bytes')), 0),"
                " COALESCE(SUM(json_extract(result, '$.time')), 0)"
                " FROM units WHERE job_id = ? AND state = 'done'",
                (job,),
            ).fetchone()
            if files >= ENOUGH and took:
                return float(size) / float(took) * AT_ONCE
        return None

    def start(self, library: int, folders: list[str], now: bool) -> int:
        """now: one album, from its own page, not behind a check of the library."""
        queue = f"{library}:you" if now else f"{library}:{KIND}"
        params = {"library": library, "albums": len(folders), **({"now": True} if now else {})}
        return self.jobs.add(queue, KIND, folders, params)


# How many albums are played at once: a disk that turns reads one file at a time best, and
# the albums of a library are often on several.
AT_ONCE = 2
HEALTH_KEY = web.AppKey("health_check", HealthService)


def health_hooks(service: HealthService) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        library = service.libraries.found(int(job["params"]["library"]))
        if library is None:
            return {"root": "", "files": []}
        keep = ("folder", "name", "length")
        files = service.files(library["id"], folder)
        # On from the piece before, and from what this job played before it was paused or cut
        # short. Not too many pieces either: each is a step of the unit within the last.
        (begun,) = service.jobs.conn.execute(
            "SELECT COALESCE(started, created) FROM jobs WHERE id = ?", (job["id"],)
        ).fetchone()
        last = tuple(job["params"].get("last") or ())
        left = [f for f in files if (f["played"] or "") < begun and _at(f) > last]
        piece = max(PIECE, len(files) // 100)
        take = left if len(left) < piece * 3 // 2 else left[:piece]
        return {
            "root": library["folder"],
            "files": [{k: f[k] for k in keep} for f in take],
            "more": _at(take[-1]) if len(take) < len(left) else None,
            "before": sum((f["played"] or "") >= begun for f in files),
        }

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        if outcome != "done":
            return detail
        library = int(job["params"]["library"])
        by_folder: dict[str, list[dict[str, Any]]] = {}
        for f in detail["files"]:
            by_folder.setdefault(f["folder"], []).append(f)
        heard = sum(service.libraries.heard(library, *each) for each in by_folder.items())
        if not heard and (detail["files"] or not (detail.get("before") or detail.get("more"))):
            # Renamed while it was played: its unit follows it (Jobs.follow), and is taken up
            # again before the job ends. A piece whose files are only gone leaves the next ones.
            return {"state": "waiting"}
        so_far = job["params"].get("so_far") or {}
        came = {k: detail[k] + so_far.get(k, 0) for k in ("bytes", "time")}
        came["files"] = len(detail["files"]) + so_far.get("files", 0)
        if detail.get("more"):
            return {"state": "waiting", "more": detail["more"], "so_far": came}
        # With those that can't be read, which were known not to play.
        ignored = service.libraries.untold(library)
        told = [
            f
            for f in service.libraries.wrong(library, service.pieces(library, folder))
            if f["name"] not in ignored.get(f["folder"], ())
        ]
        wrong = [f for f in told if not (f["wrong"] or {}).get("plays")]
        hurt = [f for f in told if (f["wrong"] or {}).get("small")]
        return {
            "state": "broken" if wrong else "hurt" if hurt else "plays",
            # Damaged, though they play (decision 0125).
            "hurt": len(hurt),
            "files": came["files"],
            "wrong": len(wrong),
            "bytes": came["bytes"],
            "time": round(came["time"], 2),
        }

    def then(job: dict[str, Any], folder: str, detail: Any) -> list[Step]:
        """The next piece of a large folder, unless the job was paused or cancelled meanwhile."""
        if not detail.get("more") or service.jobs.state(job["id"]) != "running":
            return []
        params = {**job["params"], "last": detail["more"], "so_far": detail["so_far"]}
        return [Step({**job, "params": params}, folder)]

    def again(job: dict[str, Any], folder: str) -> bool:
        return bool(service.files(int(job["params"]["library"]), folder))

    return Hooks(prepare=prepare, record=record, again=again, then=then)


def _at(f: Mapping[str, Any]) -> tuple[str, str]:
    """A file's place in the order an album's are read from the index."""
    return str(f["folder"]), str(f["name"])


def lengths(matches: MatchService, library: int) -> dict[str, dict[str, float]]:
    """How long each identified album's release says its recordings are, by the album: from what
    identifying found, read once for each release and kept with the album's folder."""
    conn = matches.libraries.conn
    kept = {
        str(folder): text
        for folder, text in conn.execute(
            "SELECT folder, lengths FROM folders WHERE library_id = ?", (library,)
        )
    }
    out: dict[str, dict[str, float]] = {}
    fresh = []
    for folder, release in matches.libraries.release_ids(library).items():
        known = json.loads(kept[folder]) if kept.get(folder) else {}
        if known.get("release") == release:
            out[folder] = known["of"]
            continue
        found = matches.proposals.find(library, folder)
        candidate = next(
            (c for c in (found or {}).get("candidates") or [] if c.get("release") == release), None
        )
        if candidate is None:
            continue
        out[folder] = {
            str(f["recording"]): f["length"]
            for f in candidate.get("files") or []
            if f.get("recording") and f.get("length")
        }
        if folder in kept:
            text = json.dumps({"release": release, "of": out[folder]})
            fresh.append((text, library, folder))
    conn.executemany("UPDATE folders SET lengths = ? WHERE library_id = ? AND folder = ?", fresh)
    return out


def identified_again(matches: MatchService) -> Any:
    """Told of each job's end: albums that lost files to quarantine that were found on a track
    of their release, and wait in Identify, are identified again without them."""

    def told(scheduler: Any, job: dict[str, Any]) -> None:
        params = job["params"]
        if job["kind"] != "apply" or not params.get("quarantine"):
            return
        library = int(params["library"])
        folders = []
        for folder, names in (params.get("names") or {}).items():
            album = matches.album_of(library).get(folder, folder)
            found = matches.proposals.find(library, album)
            if found is None or found["state"] not in WAITING:
                continue
            on_tracks = [f for c in found["candidates"] for f in c.get("files") or []]
            on_tracks += (found["chosen"] or {}).get("changes") or []
            used = {str(f.get("file") or "").rsplit("/", 1)[-1] for f in on_tracks}
            if used & set(names):
                folders.append(album)
        home = matches.libraries.found(library)
        if home is None or not folders or not matches.on():
            return
        if folders := list(matches.chosen(home, folders)):
            matches.jobs.add(
                str(library),
                "match",
                folders,
                {
                    "library": library,
                    "root": home["folder"],
                    "threshold": matches.threshold(library),
                    "apply": False,
                    "group": job["id"],
                },
            )
            scheduler.poke()

    return told


WAITING = frozenset({"sure", "review", "picked", "edited"})


async def about(request: web.Request) -> web.Response:
    """How much the health check of these albums plays, and how long it takes."""
    service = request.app[HEALTH_KEY]
    body = await read_json(request, {"folders": list, "which": str}, optional=("which",))
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    folders = await asyncio.to_thread(service.asked, library["id"], body)
    return web.json_response(await asyncio.to_thread(service.about, library["id"], folders))


async def check(request: web.Request) -> web.Response:
    """Play these albums from beginning to end."""
    service = request.app[HEALTH_KEY]
    body = await read_json(
        request, {"folders": list, "now": bool, "which": str}, optional=("now", "which")
    )
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    folders = await asyncio.to_thread(service.asked, library["id"], body)
    if not folders:
        return refuse("nothing", "those albums aren’t in the library any more.", 422)
    job = service.start(library["id"], folders, bool(body.get("now")) and len(folders) == 1)
    request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job), "albums": len(folders)}, status=202)


def add_routes(app: web.Application) -> None:
    app.router.add_post(r"/api/libraries/{id:\d+}/health", check)
    app.router.add_post(r"/api/libraries/{id:\d+}/health/about", about)
