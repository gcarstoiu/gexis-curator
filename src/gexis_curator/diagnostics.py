# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings → Diagnostics (decision 0061): the curator's status, its log, and a zip of both.

The log is logs.py's. Here: debugging switched on for 24 hours and off again, the entries
the service writes when it starts and stops (and notices it stopped unexpectedly), the
request log (each request's kind, result and time, never its address or who sent it), a
reference for every request that fails unexpectedly, and the API the screens read.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import logging
import os
import platform
import re
import shutil
import time
import zipfile
from collections import Counter, deque
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from importlib import metadata
from pathlib import Path
from typing import Any

from aiohttp import web

from . import __version__, job_names, logs, sound, watch
from .alone import aalone, alone
from .body import UNEXPECTED, read_json, refuse
from .config import Config
from .jobs import SCHEDULER_KEY, Jobs, Scheduler
from .keys import KEYS_KEY
from .library import SERVICE_KEY, Libraries
from .library_profiles import PROFILES_KEY
from .limits import Limiter, named, own, result_of
from .plugins import PLUGINS_KEY
from .settings import Settings
from .trouble import NO_ROOM, trouble

log = logging.getLogger(__name__)
web_log = logging.getLogger("gexis_curator.web")

# Settings whose values the zip may hold: numbers, switches and the curator's own words.
# Any other is said to be set or not: a value can hold a folder, an address or a name.
SAFE_SETTINGS = frozenset(
    {
        "match.threshold",
        "match.sure",
        "lyrics.on",
        "sound",
        "sources.order",
        "artists.release_types",
        "access.ask_at_home",
        logs.DEBUG_KEY,
    }
)
# A profile's settings that the zip may hold: all of them are numbers, switches, the curator's
# own words or the services' names.
SAFE_PROFILE = frozenset(
    {
        "match.threshold",
        "match.sure",
        "lyrics.on",
        "sound.sure",
        "sources.order",
        "artists.release_types",
    }
)
# A job's parameters that the zip may hold.
SAFE_PARAMS = ("threshold", "apply", "after", "group", "albums", "action", "rename")
# Kinds of job whose units are albums, named by number in the log.
ALBUM_KINDS = frozenset(
    {
        "scan",
        "match",
        "pick",
        "apply",
        "undo",
        "edit",
        "sound",
        "lyrics",
        "delete-copies",
        "health",
    }
)
JOBS_IN_ZIP = 200

README = """gexis curator: diagnostics
===========================

Made by Settings → Diagnostics → Download diagnostics. It holds:

  logs/            the curator's log, each day's entries as JSON lines (14 days at most)
  about.json       the curator's version, and Python's, beets', Essentia's and aiohttp's
  settings.json    the settings; keys and anything that could hold a folder, an address
                   or a name are said to be set or not, without their values
  libraries.json   each library by number: what it does, its players, its counts,
                   and how many of its files don't play, by what is wrong with them
  profiles.json    each library profile by number (not its name): its settings and the
                   libraries that use it
  jobs.json        the last 200 jobs: kind, name, state, counts and why units failed
  plugins.json     each plugin: version, and whether it is on
  status.json      the curator's status as Diagnostics shows it, without names

What it doesn't hold: music, album, artist or track names, tags, folders and file names,
keys, tokens or passwords, IP or email addresses, the names of servers of your own, or
what outside services answered.
Albums and artists are named by their number in this curator ("album 12"), which only
this curator can turn back into a name. Before an entry is written, anything that looks
like a path, a web address past its host, an IP or email address, or quoted text in an
error is blanked.
"""


@dataclass
class Diagnostics:
    pipeline: logs.Pipeline
    settings: Settings
    config: Config
    jobs: Jobs
    limiter: Limiter
    libraries: Libraries
    started: datetime = field(default_factory=lambda: datetime.now(UTC))
    # When the page last reported its own errors: at most PAGE_ERRORS a minute are logged.
    page_errors: deque[float] = field(default_factory=deque)

    def __post_init__(self) -> None:
        self.pipeline.cleaner.own = lambda: [host for host in list(self.limiter.lanes) if own(host)]

    def until(self) -> datetime | None:
        """Until when debugging is on, if it is: it ends by itself after 24 hours."""
        raw = self.settings.get(logs.DEBUG_KEY)
        until = None
        if isinstance(raw, str):
            with contextlib.suppress(ValueError):
                until = datetime.fromisoformat(raw)
        if until is not None and until <= datetime.now(UTC):
            self.settings.put(logs.DEBUG_KEY, None)
            logs.debugging_level(False)
            log.info("Debugging switched itself off after %d hours", logs.DEBUG_HOURS)
            return None
        logs.debugging_level(until is not None)
        return until

    def debug(self, on: bool) -> datetime | None:
        if not on:
            self.settings.put(logs.DEBUG_KEY, None)
            logs.debugging_level(False)
            log.info("Debugging switched off")
            return None
        until = (datetime.now(UTC) + timedelta(hours=logs.DEBUG_HOURS)).replace(microsecond=0)
        self.settings.put(logs.DEBUG_KEY, until.isoformat())
        logs.debugging_level(True)
        log.info("Debugging switched on for %d hours", logs.DEBUG_HOURS)
        return until

    def roots(self) -> None:
        """The folders the log names by what they are: each library's, and the data's."""
        found: list[tuple[str, str]] = [
            (str(self.config.config_dir), "<data>"),
            (str(self.config.plugin_folder), "<plugins>"),
        ]
        for library in self.libraries.all(counts=False):
            found.append((str(library["folder"]), f"<library {library['id']}>"))
            if library.get("copy_to"):
                found.append((str(library["copy_to"]), f"<library {library['id']} copies>"))
        self.pipeline.cleaner.set_roots(found)


DIAGNOSTICS_KEY = web.AppKey("diagnostics", Diagnostics)


# ── Starting and stopping ──────────────────────────────────────────────────────


def lifecycle() -> Callable[[web.Application], AsyncIterator[None]]:
    """The pipeline takes every record from the start to the stop of the service."""

    async def run(app: web.Application) -> AsyncIterator[None]:
        found = app[DIAGNOSTICS_KEY]
        pipeline = found.pipeline
        pipeline.attach()
        found.roots()
        found.started = datetime.now(UTC)
        marker = pipeline.folder / ".running"
        if marker.exists():
            log.warning(
                "The service stopped unexpectedly; its last entry before this start was at %s",
                pipeline.before or "an unknown time",
            )
        with contextlib.suppress(OSError):
            marker.write_text(found.started.isoformat(), encoding="utf-8")
        found.until()
        log.info("gexis curator %s started", release())
        task = asyncio.create_task(_every_minute(found))
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            log.info("gexis curator %s stopped", release())
            with contextlib.suppress(OSError):
                marker.unlink()
            pipeline.detach()

    return run


async def _every_minute(found: Diagnostics) -> None:
    while True:
        await asyncio.sleep(60)
        # Each of its steps on its own: one that fails each minute keeps none of the others.
        for what, step in (
            ("Looking at the library folders for the log", found.roots),
            ("Looking at how long the log is kept", found.until),
            ("Clearing the old entries of the log", found.pipeline.prune),
        ):
            await aalone(partial(asyncio.to_thread, step), lambda _: None, log, f"{what} failed")


# ── Requests ───────────────────────────────────────────────────────────────────


def _route(request: web.Request) -> str:
    """The route a request took, with its placeholders, never what filled them."""
    with contextlib.suppress(AttributeError):
        resource = request.match_info.route.resource
        if resource is not None:
            return str(resource.canonical)
    return "?"


def _asked(request: web.Request) -> list[str]:
    """What a request's address held: blanked in its entries, whatever the code wrote."""
    found: list[str] = []
    for value in request.query.values():
        found += logs.parts_of(value)
    return found


Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]

# The log's own reads, which Settings → Diagnostics repeats every few seconds: at Debug they
# would fill the log they show. Logged only when they fail or are slow.
QUIET = ("/api/diagnostics/log", "/api/diagnostics/status")
# Open for as long as a page is (events.py): long by design, so never a slow request.
STREAMS = ("/api/events",)
# Answered once MusicBrainz has answered, each of whose answers is logged with its time.
ASKING = ("/api/libraries/{id}/find", "/api/libraries/{id}/find/editions")


@web.middleware
async def requests_logged(request: web.Request, handler: Handler) -> web.StreamResponse:
    """Each request's kind, result and time: Debug; Info when it was slow, which is for the
    curator to be made faster by; and a Warning when it failed."""
    began = time.monotonic()
    status = 500
    try:
        response = await handler(request)
        status = response.status
        return response
    except web.HTTPException as error:
        status = error.status
        raise
    except asyncio.CancelledError:
        status = 499  # the browser stopped waiting
        raise
    finally:
        took = time.monotonic() - began
        route = _route(request)
        failed = status >= 500 and status != 499
        slow = took > logs.SLOW and route not in (*STREAMS, *ASKING)
        level = logging.WARNING if failed else logging.INFO if slow else logging.DEBUG
        quiet = level == logging.DEBUG and request.method == "GET" and route in QUIET
        if not quiet and web_log.isEnabledFor(level):
            web_log.log(
                level, "%s %s · %d · %d ms", request.method, route, status, round(took * 1000)
            )
        if request.method == "POST" and status < 400 and route.startswith("/api/libraries"):
            # A library added or changed: the log names its folder by what it is.
            with contextlib.suppress(Exception):
                request.app[DIAGNOSTICS_KEY].roots()


@web.middleware
async def errors_explained(request: web.Request, handler: Handler) -> web.StreamResponse:
    """A request that fails unexpectedly gets a reference, in its answer and its entry."""
    try:
        return await handler(request)
    except web.HTTPException, asyncio.CancelledError:
        raise
    except Exception as error:
        ref = logs.new_ref()
        if (why := trouble(error)) is not None:
            # The disk or the curator's own records, not the request: said as a job says it.
            log.warning(
                "%s %s failed: %s", request.method, _route(request), why, extra={"ref": ref}
            )
            full = why.startswith(NO_ROOM)
            return web.json_response(
                {
                    "error": "room" if full else "records",
                    "ref": ref,
                    "message": f"{why}. Settings → Diagnostics shows what happened, under "
                    f"reference {ref}.",
                },
                status=507 if full else 500,
            )
        log.exception(
            "%s %s failed",
            request.method,
            _route(request),
            extra={"ref": ref, "names": _asked(request)},
        )
        return web.json_response(
            {
                "error": "internal",
                "ref": ref,
                # The rest of a sentence, as every refusal's (decision 0061); the screens show
                # the reference beside it, with Show in log.
                "message": "something went wrong in the curator. Settings → Diagnostics "
                f"shows what happened, under reference {ref}.",
            },
            status=500,
        )


# ── Jobs' units, by number ─────────────────────────────────────────────────────


def about_units(
    app: web.Application,
) -> Callable[[dict[str, Any], str], tuple[str, dict[str, int], list[str]]]:
    """How the log names a unit: an album or artist by number, with the names to blank."""
    from .artists import ARTISTS_KEY

    def about(job: dict[str, Any], subject: str) -> tuple[str, dict[str, int], list[str]]:
        head = str(job.get("library", "")).split(":")[0]
        kind = job.get("kind")
        # Whatever it is, its subject and the subject's parts are blanked.
        names = logs.parts_of(subject)
        if not head.isdigit():
            return ("a unit", {}, names)
        library = int(head)
        if kind in ("artists", "artist-files"):
            names.append(str((job.get("params", {}).get("names") or {}).get(subject, "")))
            kept = {}
            with contextlib.suppress(Exception):
                kept = app[ARTISTS_KEY].artists.all(library).get(subject) or {}
            number = kept.get("id") if isinstance(kept, dict) else None
            if isinstance(number, int):
                return (f"artist {number}", {"artist": number}, names)
            return ("an artist", {}, names)
        if kind == "report":
            return ("its report", {}, names)
        # Any other unit whose subject is an album of the library: by its number.
        libraries = app[SERVICE_KEY].libraries
        number = libraries.number(library, subject)
        if number is not None:
            return (f"album {number}", {"album": number}, names + libraries.names(library, subject))
        return ("an album" if kind in ALBUM_KINDS else "a unit", {}, names)

    return about


# ── The status ─────────────────────────────────────────────────────────────────


def _iso(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds")


def _storage(folder: str) -> dict[str, Any]:
    try:
        usage = shutil.disk_usage(folder)
        free, total = usage.free, usage.total
    except OSError:
        free, total = None, None
    return {"free": free, "total": total, "writable": os.access(folder, os.W_OK)}


def _database(config: Config, conn_version: int) -> dict[str, Any]:
    base = config.config_dir / "curator.db"
    size = 0
    for suffix in ("", "-wal", "-shm"):
        with contextlib.suppress(OSError):
            size += (base.parent / (base.name + suffix)).stat().st_size
    return {"bytes": size, "schema": conn_version}


async def status_of(app: web.Application, named_too: bool = True) -> dict[str, Any]:
    """How the curator is doing; named_too adds the libraries' names, which only the
    screens get, never the zip."""
    found = app[DIAGNOSTICS_KEY]
    until = found.until()
    now = datetime.now(UTC)
    libraries = found.libraries.all(counts=False)
    names = {library["id"]: library["name"] for library in libraries}

    def with_name(entry: dict[str, Any], library: int | None) -> dict[str, Any]:
        if named_too and library in names:
            entry["name"] = names[library]
        return entry

    scheduler: Scheduler | None = app.get(SCHEDULER_KEY)
    workers = [
        {"queue": key, "alive": worker.process.is_alive()}
        for key, worker in list((scheduler.workers if scheduler else {}).items())
    ]
    queues: dict[str, dict[str, Any]] = {}
    for queue, state, count in found.jobs.live():
        head = queue.split(":")[0]
        number = int(head) if head.isdigit() else None
        entry = queues.setdefault(
            str(number) if number is not None else queue,
            with_name({"library": number, "running": 0, "waiting": 0, "paused": 0}, number),
        )
        entry[{"running": "running", "queued": "waiting", "paused": "paused"}[state]] += count
    services: dict[str, dict[str, Any]] = {}
    for host, lane in list(found.limiter.lanes.items()):
        name = found.limiter.names.get(host) or named(host)
        if not named_too:
            # A host on the home network is named by its address: blanked as in the log.
            name = found.pipeline.cleaner.text(name)
        entry = services.setdefault(name, {"name": name, "last": None, "every": lane.interval})
        entry["every"] = max(entry["every"], lane.interval)
        if lane.last_at is not None and (
            entry["last"] is None or lane.last_at > entry["last"]["_at"]
        ):
            status = lane.last_status or 0
            entry["last"] = {
                "_at": lane.last_at,
                "at": _iso(lane.last_at),
                "result": result_of(status),
                "status": status,
            }
    for entry in services.values():
        if entry["last"] is not None:
            entry["last"].pop("_at", None)
    folders = [("data", None, str(found.config.config_dir))] + [
        ("library", library["id"], str(library["folder"])) for library in libraries
    ]
    measured = await asyncio.to_thread(lambda: [_storage(folder) for _, _, folder in folders])
    storage = [
        with_name(
            {"what": what, **({"library": number} if number is not None else {}), **usage}, number
        )
        for (what, number, _), usage in zip(folders, measured, strict=True)
    ]
    version = int(found.jobs.conn.execute("PRAGMA user_version").fetchone()[0])
    watching = app[watch.WATCH_KEY]
    clock = time.monotonic()
    watched = []
    for library in libraries:
        if not library.get("watched_for"):
            continue
        looked = watching.looked.get(library["id"])
        due = watching.due.get(library["id"])
        watched.append(
            with_name(
                {
                    "library": library["id"],
                    "for": library["watched_for"],
                    "last_look": _iso(looked[0]) if looked else None,
                    "found": looked[1] if looked else None,
                    "next": _iso(time.time() + max(0.0, due - clock)) if due is not None else None,
                },
                library["id"],
            )
        )
    size, oldest = await asyncio.to_thread(found.pipeline.size)
    return {
        "version": release(),
        "started": found.started.isoformat(timespec="seconds"),
        "uptime": round((now - found.started).total_seconds()),
        "debug_until": until.isoformat() if until else None,
        "workers": workers,
        "queues": list(queues.values()),
        "services": sorted(services.values(), key=lambda s: s["name"].casefold()),
        "storage": storage,
        "database": await asyncio.to_thread(_database, found.config, version),
        "models": app[sound.SOUND_KEY].models_state(),
        "watched": watched,
        "log": {"bytes": size, "oldest": oldest},
    }


# ── The zip ────────────────────────────────────────────────────────────────────


def release() -> str:
    """The version that runs, as its image was tagged: 0.1.0-rc.33 for one built from
    v0.1.0-rc.33+<commit>. Every candidate called itself 0.1.0 (rc.33 findings)."""
    tagged = re.fullmatch(r"v(\d[\w.-]*)\+[0-9a-f]+", os.environ.get("CURATOR_BUILD", ""))
    return tagged[1] if tagged else __version__


def _version(package: str) -> str | None:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def _set_only(value: Any) -> dict[str, Any]:
    shown: dict[str, Any] = {"set": value not in (None, "", [], {})}
    if isinstance(value, list | dict):
        shown["items"] = len(value)
    return shown


def _not_read(errors: Sequence[tuple[str, str]]) -> dict[str, int]:
    """How many files couldn't be read, by their ending and what the reader said of them,
    without a word of what they are called."""
    out: Counter[str] = Counter()
    for name, error in errors:
        kind, _, rest = error.partition(": ")
        said = rest.rpartition(name)[2].strip(": '\"") if name in rest else ""
        said = re.sub(r"'.*'|\".*\"", "…", said)
        out[f"{Path(name).suffix.lower()}: {kind}{f': {said}' if said else ''}"] += 1
    return dict(out.most_common(20))


def _not_playing(files: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """How many files are said not to play, or to be damaged, by their ending, what is wrong with
    them and how much of them is missing: without a word of what they are called."""
    out: Counter[str] = Counter()

    def counted(f: Mapping[str, Any]) -> None:
        wrong = f["wrong"] or {}
        if f["unread"] or not wrong:
            return
        if not f.get("looked", True):
            out["to be looked at again"] += 1
            return
        said = str(wrong.get("kind"))
        if "of" in wrong:
            gone = wrong["of"] - wrong["have"]
            most = next((n for n in (2, 5, 10, 30, 60) if gone <= n), None)
            said += f", {f'up to {most} s' if most else 'more than a minute'} missing"
        said += ", small" if wrong.get("small") else ", left" if wrong.get("left") else ""
        out[f"{Path(f['name']).suffix.lower()}: {said}"] += 1

    def unsaid(_: Exception) -> None:
        out["a record that can't be read"] += 1

    for f in files:
        alone(partial(counted, f), unsaid, log, "A file's record couldn't be counted")
    return dict(out.most_common(20))


def _jobs(found: Diagnostics) -> list[dict[str, Any]]:
    """The last jobs, and why their units failed without a name in it. Read in a thread: a
    reason is compared with every name its job holds, of which there can be thousands."""

    def one(job: dict[str, Any]) -> dict[str, Any]:
        why: Counter[str] = Counter()
        head = str(job["library"]).split(":")[0]
        failures = found.jobs.failures(job["id"])
        # A look-up of artists brings their names, the same for all its reasons.
        artists = [str(n) for n in (job["params"].get("names") or {}).values()]
        if artists:
            artists += [part for subject, _ in failures for part in logs.parts_of(subject)]
        # Each different reason once: what it can name is of the first album it is said of.
        said: dict[str, str] = {}
        for subject, error in failures:
            if error not in said:
                names = artists or logs.parts_of(subject)
                if head.isdigit() and not artists:
                    names += found.libraries.names(int(head), subject)
                said[error] = found.pipeline.cleaner.text(error, names)
            why[said[error]] += 1
        return {
            "job": job["id"],
            "queue": job["library"],
            "kind": job["kind"],
            # What the screens call it: the act and counts, no name from the music.
            "name": job_names.said(job["name"]),
            "state": job["state"],
            "created": job["created"],
            "started": job["started"],
            "finished": job["finished"],
            "units": job["units"],
            "outcomes": job["outcomes"],
            "params": {k: job["params"][k] for k in SAFE_PARAMS if k in job["params"]},
            "failures": [{"reason": r, "count": n} for r, n in why.most_common(20)],
        }

    def unread(job: dict[str, Any]) -> Callable[[Exception], dict[str, Any]]:
        return lambda _: {"job": job.get("id"), "error": "This job couldn't be read."}

    jobs = [
        alone(partial(one, job), unread(job), log, "A job couldn't be put in the zip", job["id"])
        for job in found.jobs.latest(JOBS_IN_ZIP)
    ]
    return jobs


def _contents(
    app: web.Application, status: dict[str, Any], jobs: list[dict[str, Any]]
) -> dict[str, str]:
    """The zip's files but the log's, each as text; read in the service's own thread."""
    found = app[DIAGNOSTICS_KEY]
    settings = {
        key: (
            found.settings.get(key) if key in SAFE_SETTINGS else _set_only(found.settings.get(key))
        )
        for key in found.settings.names()
    }
    plugins = app[PLUGINS_KEY]
    discovered, refused = plugins.scan()
    settings_of_plugins = {
        p.id: {key: "set" for key in plugins.store.values(p.id)}
        for p in discovered
        if plugins.store.values(p.id)
    }
    keys = app[KEYS_KEY]
    libraries = found.libraries.all(counts=True)
    folders = {str(library["folder"]): library["id"] for library in libraries}

    def of_library(library: dict[str, Any]) -> dict[str, Any]:
        copy_to = library.get("copy_to")
        return {
            "library": library["id"],
            "mode": library["mode"],
            "players": library["players"],
            "favour": library["favour"],
            "id3": library["id3"],
            "names": "custom" if library["template"] else "default",
            "copies": (
                f"library {folders[str(copy_to)]}" if str(copy_to) in folders else "a folder"
            )
            if copy_to
            else None,
            "watched_for": library["watched_for"],
            "source_for": library["source_for"],
            "every": library["every"],
            "profile": (library.get("profile") or {}).get("id"),
            "counts": library.get("counts"),
            "not_read": _not_read(found.libraries.errors(library["id"])),
            "not_playing": _not_playing(found.libraries.wrong(library["id"], unlooked=True)),
        }

    shown_libraries = [
        alone(
            partial(of_library, library),
            lambda _, n=library["id"]: {"library": n, "error": "This library couldn't be read."},  # type: ignore[misc]
            log,
            "A library couldn't be put in the zip",
            library["id"],
        )
        for library in libraries
    ]
    # Library profiles (decision 0070), by number: their names are the user's words.
    shown_profiles = [
        {
            "profile": profile["id"],
            "players": profile["players"],
            "favour": profile["favour"],
            "id3": profile["id3"],
            "names": "custom" if profile["template"] else "default",
            "settings": {k: v for k, v in profile["settings"].items() if k in SAFE_PROFILE},
            "libraries": found.libraries.users(profile["id"]),
        }
        for profile in app[PROFILES_KEY].all()
    ]
    about = {
        "curator": __version__,
        # Which image: its release, or the commit it was built from.
        "build": os.environ.get("CURATOR_BUILD") or None,
        "python": platform.python_version(),
        "beets": _version("beets"),
        "essentia": _version("essentia") or _version("essentia-tensorflow"),
        "aiohttp": _version("aiohttp"),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "timezone": str(datetime.now().astimezone().tzinfo),
        "uptime": status["uptime"],
        "made": datetime.now(UTC).isoformat(timespec="seconds"),
    }

    def dumped(value: Any) -> str:
        return json.dumps(value, indent=2, ensure_ascii=False) + "\n"

    return {
        "README.txt": README,
        "about.json": dumped(about),
        "settings.json": dumped(
            {
                "settings": settings,
                "keys": {service: "set" for service in keys.keys.services()},
                "acoustid_application_key": "built in" if keys.app_key else "none",
                "plugins": settings_of_plugins,
            }
        ),
        "libraries.json": dumped(shown_libraries),
        "profiles.json": dumped(shown_profiles),
        "jobs.json": dumped(jobs),
        "plugins.json": dumped(
            {
                "plugins": [
                    {
                        "id": p.id,
                        "version": p.version,
                        "builtin": p.builtin,
                        "on": plugins.on(p),
                        "form": p.form,
                        "kinds": list(p.kinds),
                    }
                    for p in discovered
                ],
                "refused": len(refused),
            }
        ),
        "status.json": dumped(status),
    }


def _zipped(contents: dict[str, str], files: list[Path]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as made:
        for name, text in contents.items():
            made.writestr(name, text)
        for path in files:
            with contextlib.suppress(OSError):
                kept = path.read_text(encoding="utf-8", errors="replace")
                made.writestr(f"logs/{path.name}", _mended(kept))
    return out.getvalue()


def _mended(kept: str) -> str:
    """A day of the log, less what an earlier version left of a name (rc.27 and rc.31
    findings)."""
    lines = kept.split("\n")
    for n, line in enumerate(lines):
        if logs.may_hold_a_name(line):
            with contextlib.suppress(ValueError):
                entry = json.loads(line)
                clean = {k: logs.mended(entry[k]) for k in ("message", "detail") if k in entry}
                if any(entry.get(k) != v for k, v in clean.items()):
                    lines[n] = json.dumps({**entry, **clean}, ensure_ascii=False)
    return "\n".join(lines)


# ── The API ────────────────────────────────────────────────────────────────────


async def show_log(request: web.Request) -> web.Response:
    found = request.app[DIAGNOSTICS_KEY]
    found.until()
    level = request.query.get("level", "debug")
    if level not in logs.LEVELS:
        return refuse("level", UNEXPECTED, 422)
    before_text = request.query.get("before", "")
    limit_text = request.query.get("limit", "")
    before = int(before_text) if before_text.isdigit() else None
    limit = max(1, min(1000, int(limit_text))) if limit_text.isdigit() else 200
    text = request.query.get("q", "")[:200]
    entries, more = await asyncio.to_thread(found.pipeline.entries, level, text, before, limit)
    return web.json_response({"entries": entries, "more": more})


async def show_status(request: web.Request) -> web.Response:
    return web.json_response(await status_of(request.app))


async def set_debug(request: web.Request) -> web.Response:
    body = await read_json(request, {"on": bool})
    until = request.app[DIAGNOSTICS_KEY].debug(body["on"])
    return web.json_response({"debug_until": until.isoformat() if until else None})


# ── Errors in the page ────────────────────────────────────────────────────────

page_log = logging.getLogger("gexis_curator.page")
PAGE_ERRORS = 10
_SVELTE = re.compile(r"https://svelte\.dev/e/(\w+)")
_ASSET = re.compile(r"/assets/([\w.-]+\.js):(\d+):(\d+)")
_CALLED = re.compile(r"[\w$.<>/]{1,80}")
_PAGE = re.compile(r"[a-z-]{1,24}")


def _frames(stack: str) -> list[str]:
    """The built page's frames in a browser's stack, as "function index-ab12.js:1:2345":
    nothing else of their address, which the log would blank whole. Firefox writes a frame
    as function@address, Chrome as "at function (address)"."""
    out: list[str] = []
    for line in stack.splitlines()[:50]:
        at = _ASSET.search(line)
        if at is None:
            continue
        text = line.strip()
        called = text.split("@", 1)[0] if "@" in text else ""
        if text.startswith("at "):
            called = text[3:].split(" (", 1)[0] if " (" in text else ""
        called = called if _CALLED.fullmatch(called) else "?"
        out.append(f"{called} {at[1]}:{at[2]}:{at[3]}")
        if len(out) == 12:
            break
    return out


async def page_error(request: web.Request) -> web.Response:
    """An error in the page itself, such as a screen that failed to draw: logged with a
    reference, which the page shows as any unexpected failure's (decision 0061)."""
    body = await read_json(request, {"message": str, "stack": str, "page": str}, ("stack",))
    found = request.app[DIAGNOSTICS_KEY]
    now = time.monotonic()
    while found.page_errors and now - found.page_errors[0] > 60:
        found.page_errors.popleft()
    if len(found.page_errors) >= PAGE_ERRORS:
        return refuse("busy", "the page has reported many errors this minute.", 429)
    found.page_errors.append(now)
    ref = logs.new_ref()
    message = _SVELTE.sub(r"Svelte's \1", body["message"])[:300] or "no message"
    page = body["page"] if _PAGE.fullmatch(body["page"]) else "?"
    frames = _frames(body.get("stack", "")[:8000])
    page_log.error(
        "The page failed on %s: %s",
        page,
        message,
        extra={"ref": ref, "detail": "\n".join(frames)},
    )
    return web.json_response(
        {
            "ref": ref,
            "message": "reload the page to carry on. Settings → Diagnostics shows what "
            f"happened, under reference {ref}.",
        }
    )


async def download(request: web.Request) -> web.Response:
    found = request.app[DIAGNOSTICS_KEY]
    status = await status_of(request.app, named_too=False)
    contents = _contents(request.app, status, await asyncio.to_thread(_jobs, found))
    body = await asyncio.to_thread(_zipped, contents, found.pipeline.files())
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    log.info("Diagnostics downloaded")
    return web.Response(
        body=body,
        content_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="gexis-curator-diagnostics-{stamp}.zip"',
            "Cache-Control": "no-store",
        },
    )


async def album_by_number(request: web.Request) -> web.Response:
    """The album a log entry is about, for its Open the album."""
    libraries = request.app[DIAGNOSTICS_KEY].libraries
    folder = libraries.by_number(int(request.match_info["id"]), int(request.match_info["n"]))
    if folder is None:
        return refuse(
            "gone", "that album has moved or gone since; it isn’t in the library now.", 404
        )
    return web.json_response({"folder": folder})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/diagnostics/log", show_log)
    app.router.add_get("/api/diagnostics/status", show_status)
    app.router.add_post("/api/diagnostics/debug", set_debug)
    app.router.add_post("/api/diagnostics/page-error", page_error)
    app.router.add_get("/api/diagnostics/zip", download)
    app.router.add_get(r"/api/libraries/{id:\d+}/albums/by-number/{n:\d+}", album_by_number)
