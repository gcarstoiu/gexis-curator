# SPDX-License-Identifier: GPL-3.0-or-later
"""The sound analysis, the service's side (Phase 16; decisions 0045 to 0047): its settings,
what each album's analysis found, and its way into the preview.

An album's analysis (analysis.py) runs in a queue of its own beside the library's other
jobs, several albums at once on the schedule the user sets. What it would write goes into
the preview as an edit does, on top of what already waits there for the album; an album
waiting for the user's review, or busy, keeps its analysis until the next run proposes it.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import shutil
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aiohttp import web

from . import analysis, fresh
from .alone import alone
from .answers import worked_out
from .body import (
    NO_ALBUM,
    NO_LIBRARY,
    NO_PROFILE,
    UNEXPECTED,
    read_json,
    refuse,
    why_held,
)
from .counting import COULDNT_SAYS as COULDNT
from .jobs import SCHEDULER_KEY, Hooks, Jobs, Pace, Step
from .library import Libraries
from .one_go import OneGo, start
from .outside import USER_AGENT
from .players import ID3_DEFAULT
from .proposals import IN_PREVIEW, TEMPLATE, WAITS, MatchService, as_it_waits
from .settings import Settings, asked
from .standing import BEFORE

SETTING = "sound"
# A profile's level (decision 0070); the rest of the sound settings stay the curator's.
SURE_KEY = "sound.sure"
# The defaults George accepted on 17 December 2026 (0047).
DEFAULTS: dict[str, Any] = {
    "when": "any",
    "from": "01:00",
    "until": "07:00",
    "at": 1,
    "priority": "lowest",
    "sure": "sure",
}
WHEN = ("any", "between", "paused")
PRIORITY = {"lowest": 19, "normal": 0}
# Albums whose proposal is waiting for the user, or being worked on, aren't analysed.
HELD = ("review", "working", "applying", "editing")
# Of those, the ones that wait in Identify; an action comes to the others in their turn.
IDENTIFYING = ("review", "working")
# The states of an analysis kept that is offered again: what it wrote was undone, or its
# proposal discarded; or none of its tracks could be analysed, the first time.
OFFERED = ("again", "failed")
MODELS_JOB = "sound:models"


def proposed_again(
    state: str | None, proposal: Mapping[str, Any] | None, summary: Mapping[str, Any] | None
) -> bool:
    """Whether an album's kept analysis is to be proposed again: it was proposed, nothing
    waits to write it, and none of its files has a tempo, key or mood, as when what was
    written was undone or what was proposed was discarded (rc.20 findings). One whose
    files took only styles is offered once more, and that run finds nothing to write."""
    if state != "proposed" or (proposal and proposal["state"] in WAITS):
        return False
    held = summary or {}
    return not (held.get("bpm") or held.get("key") or held.get("mood"))


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def cores() -> int:
    """The processors this service may use."""
    counted = getattr(os, "process_cpu_count", os.cpu_count)()
    return max(1, int(counted or 1))


def real_cores() -> int:
    """The processor's own cores among those: where each runs two threads, two albums on one
    take nearly twice as long as one alone."""
    own, at = set(), {}
    allowed = os.sched_getaffinity(0) if hasattr(os, "sched_getaffinity") else None
    try:
        text = Path("/proc/cpuinfo").read_text()
    except OSError:
        return cores()
    for line in [*text.splitlines(), ""]:
        name, _, value = line.partition(":")
        if name.strip() in ("processor", "physical id", "core id"):
            at[name.strip()] = value.strip()
        elif not name.strip() and at:
            if "core id" in at and (allowed is None or int(at.get("processor", -1)) in allowed):
                own.add((at.get("physical id"), at["core id"]))
            at = {}
    return min(len(own), cores()) if own else cores()


def held(pids: Sequence[int]) -> int:
    """The memory these processes hold, in bytes, what they share counted once."""
    total = 0
    for pid in pids:
        with contextlib.suppress(OSError, ValueError, IndexError):
            for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
                if line.startswith("Pss:"):
                    total += int(line.split()[1]) * 1024
    return total


def memory() -> int | None:
    """The memory this service may use, in bytes: its container's limit, else the server's."""
    limit = Path("/sys/fs/cgroup/memory.max")
    try:
        text = limit.read_text().strip()
        if text.isdigit():
            return int(text)
    except OSError:
        pass
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) * 1024
    except OSError, ValueError, IndexError:
        pass
    return None


def _clock(value: Any) -> str | None:
    """'HH:MM', 24-hour, or None."""
    text = str(value or "")
    parts = text.split(":")
    if len(parts) != 2 or not all(p.isdigit() and len(p) == 2 for p in parts):
        return None
    hour, minute = int(parts[0]), int(parts[1])
    return text if hour < 24 and minute < 60 else None


def settings_of(store: Settings | None) -> dict[str, Any]:
    kept = (store.get(SETTING) if store else None) or {}
    out = {**DEFAULTS, **{k: v for k, v in kept.items() if k in DEFAULTS}}
    out["at"] = max(1, min(int(out["at"]), cores()))
    return out


def clean(body: dict[str, Any], current: dict[str, Any]) -> dict[str, Any] | None:
    """The settings with the body's changes, or None if one isn't valid."""
    valid: dict[str, Callable[[Any], bool]] = {
        "when": lambda v: v in WHEN,
        "from": lambda v: _clock(v) is not None,
        "until": lambda v: _clock(v) is not None,
        "at": lambda v: type(v) is int and 1 <= v <= cores(),
        "priority": lambda v: v in PRIORITY,
        "sure": lambda v: v in analysis.LEVELS,
    }
    out = dict(current)
    for key, value in body.items():
        if key not in valid or not valid[key](value):
            return None
        out[key] = value
    if out["from"] == out["until"]:
        return None
    return out


def pace(chosen: dict[str, Any], now: datetime | None = None) -> Pace:
    """How the analysis runs now: the user's number and priority, within their schedule."""
    nice = PRIORITY[chosen["priority"]]
    if chosen["when"] == "paused":
        return Pace(at=chosen["at"], nice=nice, now=False)
    if chosen["when"] == "any":
        return Pace(at=chosen["at"], nice=nice, now=True)
    local = (now or datetime.now()).strftime("%H:%M")
    start, end = chosen["from"], chosen["until"]
    inside = start <= local < end if start < end else (local >= start or local < end)
    return Pace(at=chosen["at"], nice=nice, now=inside, until=None if inside else start)


class Sound:
    """What each album's analysis found, in the database (schema 19), by its folder."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def keep(self, library: int, folder: str, state: str, found: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO sound (library_id, folder, state, result, analysed)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT (library_id, folder) DO UPDATE SET"
            " state = excluded.state, result = excluded.result, analysed = excluded.analysed",
            (library, folder, state, json.dumps(found), _now()),
        )

    def get(self, library: int, folder: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT state, result, analysed FROM sound WHERE library_id = ? AND folder = ?",
            (library, folder),
        ).fetchone()
        if row is None:
            return None
        return {"state": row[0], "sound": json.loads(row[1]), "analysed": row[2]}

    def states(self, library: int) -> dict[str, str]:
        """Each album's, but for those analysed in part, which are still to do."""
        return dict(
            self.conn.execute(
                "SELECT folder, state FROM sound WHERE library_id = ? AND state != 'part'",
                (library,),
            ).fetchall()
        )


def _token(found: dict[str, Any] | None) -> str:
    """What waits for an album, as a checksum: the analysis is proposed on top of it only if
    it hasn't changed while the album was being analysed."""
    if found is None:
        return ""
    text = json.dumps([found["state"], found.get("chosen")], sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass
class SoundService:
    sound: Sound
    matches: MatchService
    libraries: Libraries
    jobs: Jobs
    settings: Settings
    models: Path

    def on(self, _library: int) -> bool:
        return True

    def chosen(self) -> dict[str, Any]:
        return settings_of(self.settings)

    def sure(self, library: int) -> str:
        """How sure the analysis must be to write, for a library: its profile's (decision
        0070); a library without one, the curator's."""
        held = self.settings.of_library(library).get(SURE_KEY) if self.settings else None
        return str(held) if held in analysis.LEVELS else str(self.chosen()["sure"])

    def states(self, library: int) -> dict[str, str]:
        """Each album's analysis as it stands: as kept ("again" where its writing was undone
        or its proposal discarded), and "again" too where an analysis kept from before that
        was marked is to be proposed again (proposed_again)."""
        kept = self.sound.states(library)
        if "proposed" not in kept.values():
            return kept
        found = {f: {"state": s} for f, s in self.matches.proposals.states(library).items()}
        named = self.libraries.named(library)
        return {
            f: "again" if proposed_again(s, found.get(f), named.get(f)) else s
            for f, s in kept.items()
        }

    def wanted(self, library: int, held: tuple[str, ...] = IDENTIFYING) -> list[str]:
        """The albums an analysis would take now: not analysed yet, or analysed with what
        it found still to propose, or to propose again; none that waits for the user's
        review or is busy."""
        kept, states = self.states(library), self.matches.proposals.states(library)
        return [
            f
            for f in self.libraries.albums_in(library)
            if states.get(f) not in held and kept.get(f) in (None, "waiting", *OFFERED)
        ]

    def free(self, library: int, folder: str) -> bool:
        """Whether an album's kept analysis can be proposed now, or gone on with."""
        found = self.matches.proposals.find(library, folder)
        kept = self.sound.get(library, folder)
        ready = bool(kept and kept["state"] in ("waiting", "part"))
        return ready and not (found and found["state"] in HELD)

    def waiting(self, library: int) -> list[str]:
        """Albums whose analysis waits to be proposed, and that are free now."""
        kept = self.sound.states(library)
        states = self.matches.proposals.states(library)
        held = {folder for folder, state in states.items() if state in HELD}
        return [
            f
            for f in self.libraries.albums_in(library)
            if f not in held and kept.get(f) == "waiting"
        ]

    def running(self, library: int) -> dict[str, Any] | None:
        for job in self.jobs.runnable():
            if job["library"] == f"{library}:sound":
                return job
        return None

    def picked(
        self, library: int, folders: list[Any], held: tuple[str, ...] = IDENTIFYING
    ) -> list[str]:
        """Albums the user chose, analysed again: those the library has, and none busy."""
        known, states = (
            set(self.libraries.albums_in(library)),
            self.matches.proposals.states(library),
        )
        return [
            f
            for f in dict.fromkeys(folders)
            if isinstance(f, str) and f in known and states.get(f) not in held
        ]

    def models_state(self) -> str:
        for job in self.jobs.runnable():
            if job["library"] == MODELS_JOB:
                return "downloading"
        return "ready" if analysis.models_ready(self.models) else "missing"

    def download(self) -> dict[str, int] | None:
        """How far the models' download has got: files and bytes (rc.6 findings)."""
        for job in self.jobs.runnable():
            if job["library"] == MODELS_JOB:
                done = [u for u in self.jobs.results(job["id"]) if u["state"] == "done"]
                return {
                    "files": len(done),
                    "of": job["units"]["total"],
                    "bytes": sum(int((u["result"] or {}).get("bytes") or 0) for u in done),
                    "total": analysis.MODEL_BYTES,
                }
        return None


def _wrote(
    kept: Mapping[str, Any] | None, found: Mapping[str, Any] | None, level: str
) -> dict[str, dict[str, list[Any]]]:
    """What the curator wrote to each file of an album (analysis.Wrote), by its analyses so far:
    as noted with them, else worked out from the last."""
    if kept is None:
        return {}
    sound = kept["sound"]
    if kept["state"] == "part":
        return dict(sound.get("wrote") or {})
    added = _added_by(found)
    return {
        name: track["wrote"]
        if "wrote" in track
        else analysis.wrote_before(track, sound.get("styles") or [], level, added.get(name))
        for name, track in (sound.get("tracks") or {}).items()
        if "bpm" in track
    }


def _added_by(found: Mapping[str, Any] | None) -> dict[str, dict[str, list[str]]]:
    """The styles and moods that an album's writes that still stand added to its files' genres
    and moods, as far as what they changed is kept (standing.py)."""

    def listed(value: Any) -> list[str]:
        return [str(v) for v in (value if isinstance(value, list) else [value]) if v]

    out: dict[str, dict[str, list[str]]] = {}
    if found is None:
        return out
    under = (found["detail"].get(BEFORE) or {}).get("each") or []
    for chosen in (found["chosen"], *((level or {}).get("chosen") for level in under)):
        for change in (chosen or {}).get("changes") or [] if (chosen or {}).get("sound") else []:
            mine = out.setdefault(str(change["file"]), {"genre": [], "mood": []})
            for tag in change["tags"]:
                if tag["field"] in mine:
                    had = listed(tag["from"])
                    mine[tag["field"]] += [v for v in listed(tag["to"]) if v not in had]
    return out


# An album's analysis that came to its end, whatever it wrote.
DONE = ("proposed", "nothing")


def _was(kept: Mapping[str, Any] | None) -> str:
    """How an album's analysis stood before the refresh that is on it."""
    if kept is None:
        return ""
    on_it = kept["state"] in ("part", "waiting")
    return str((on_it and kept["sound"].get("was")) or kept["state"])


def models_finished(service: SoundService) -> Any:
    """Told of each job's end: a models download whose every file came puts them in place."""

    def told(_scheduler: Any, job: dict[str, Any]) -> None:
        if job["kind"] == "models" and job["units"]["failed"] == 0:
            analysis.models_in_place(service.models)

    return told


def sound_hooks(service: SoundService, one: OneGo, store: fresh.Store | None = None) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        library = service.libraries.found(job["params"]["library"])
        if library is None:
            return dict(job["params"])
        found = service.matches.proposals.find(library["id"], folder)
        waiting = found["chosen"] if found and found["state"] in IN_PREVIEW else None
        kept = service.sound.get(library["id"], folder)
        # What it found before, proposed again without analysing it again (rc.20 findings).
        again = kept is not None and proposed_again(
            kept["state"], found, service.libraries.named_one(library["id"], folder)
        )
        landing = service.libraries.landing(library)
        seen = service.libraries.signature(library["id"], folder)
        # A large folder analysed in part, whose files are as they were then.
        part = kept["sound"] if kept and kept["state"] == "part" else None
        stored = (
            kept["sound"] if kept and (kept["state"] in ("waiting", "again") or again) else None
        )
        afresh = fresh.asked(job["params"]) is not None
        if afresh:
            # Analysed again, but for what this very job has of it.
            part = part if part and part.get("of") == job["id"] else None
            waits = bool(kept and kept["state"] == "waiting")
            stored = stored if waits and stored and stored.get("of") == job["id"] else None
        level = service.sure(library["id"])
        return {
            **job["params"],
            "part": part["part"] if part and part["seen"] == seen else None,
            "seen": seen,
            "skip": sorted(service.matches.left(library["id"], folder)),
            "pieces": service.matches.pieces(library["id"], folder),
            "root": library["folder"],
            "template": landing.get("template") or TEMPLATE,
            "id3v23": (landing.get("id3") or ID3_DEFAULT) == "2.3",
            "base": waiting["changes"] if waiting else None,
            "token": _token(found),
            "sure": level,
            "wrote": _wrote(kept, found, level),
            **({"hand": fresh.by_hand(found)} if afresh else {}),
            "models": str(service.models) if analysis.models_ready(service.models) else None,
            "stored": stored,
        }

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        detail = fresh.taken_out(store, job, folder, detail)
        library = job["params"]["library"]
        if outcome != "done" or not isinstance(detail, dict):
            return detail
        afresh = fresh.asked(job["params"]) is not None
        before = service.sound.get(library, folder)
        # A refresh goes on from what it has of an album by its number, and leaves the album as
        # analysed as it was: undone, it isn't offered again for what it had already.
        its = {"of": job["id"], "was": _was(before)} if afresh else {}
        stood = afresh and _was(before) in DONE
        if detail.get("state") == "part":
            proposal = service.matches.proposals.find(library, folder)
            part = {
                "part": detail["part"],
                # As they were when it began: one replaced meanwhile was perhaps heard before.
                "seen": detail["seen"],
                "failed": _failed_before(before),
                "wrote": _wrote(before, proposal, service.sure(library)),
                **its,
            }
            service.sound.keep(library, folder, "part", part)
            return {"state": "waiting", "part": True}
        if detail.get("state") == "failed":
            if stood and before and before["state"] in DONE:
                return {"state": "not analysed", "reason": detail["reason"]}
            # What the disk didn't give may come the next time; not every time, for ever.
            once = _failed_before(before)
            service.sound.keep(library, folder, "unheard" if once else "failed", detail["sound"])
            last = " It isn’t offered again. Start Sound from its page to try once more."
            return {"state": "not analysed", "reason": detail["reason"] + (last if once else "")}
        if detail.get("state") != "analysed":
            return detail
        found = service.matches.proposals.find(library, folder)
        sound = detail["sound"]
        edit = detail.get("edit")
        changes = (edit or {}).get("changes") or []
        if (
            edit is None
            or edit.get("state") != "edited"
            or not any(c["tags"] or c["path"] for c in changes)
        ):
            service.sound.keep(library, folder, _was(before) if stood else "nothing", sound)
            return {"state": "nothing", "reason": (edit or {}).get("reason")}
        if (found and found["state"] in HELD) or _token(found) != detail.get("token"):
            # Busy, or changed while it was analysed: taken up again by the same job once
            # it is free (Hooks.again), else by a run of its own.
            service.sound.keep(library, folder, "waiting", {**sound, **its})
            return {"state": "waiting"}
        waiting = found["chosen"] if found and found["state"] in IN_PREVIEW else None
        # The release Use wrote stays the album's, which keeps it in Library (0079).
        kept = found["chosen"] if found and found["state"] == "applied" else None
        chosen = {
            "release": (waiting or {}).get("release") or (kept or {}).get("release"),
            "changes": changes,
            "cover": (waiting or {}).get("cover"),
            "cover_path": (waiting or {}).get("cover_path"),
            "by_hand": (waiting or {}).get("by_hand") or [],
            "sound": True,
            # Lyrics found meanwhile wait with it, and are written with it.
            **({"lyrics": True} if (waiting or {}).get("lyrics") else {}),
        }
        extra = {
            **(found["detail"] if found else {}),
            "pre_edit": as_it_waits(found),
            "edit_error": None,
            "seen": service.libraries.signature(library, folder),
        }
        service.matches.proposals.keep(
            library,
            folder,
            "edited",
            found["candidates"] if found else [],
            chosen,
            extra,
            # What a run of its own proposes belongs to the run that analysed it.
            job["params"].get("group") or job["id"] if job["params"].get("held") else job["id"],
        )
        service.sound.keep(library, folder, "nothing" if stood else "proposed", sound)
        return {"state": "proposed", "files": sum(1 for c in changes if c["tags"])}

    def again(job: dict[str, Any], folder: str) -> bool:
        return service.free(int(job["params"]["library"]), folder)

    def then(job: dict[str, Any], folder: str, detail: Any) -> list[Step]:
        if isinstance(detail, dict) and detail.get("part"):
            # The next piece, unless the job was paused or cancelled meanwhile.
            return [Step(job, folder)] if service.jobs.state(job["id"]) == "running" else []
        return one.then(job, folder, detail)

    return Hooks(prepare=prepare, record=record, again=again, then=then)


def _failed_before(kept: Mapping[str, Any] | None) -> bool:
    """Whether an album's last analysis came to nothing, for any of its tracks."""
    if kept is None:
        return False
    return kept["state"] in ("failed", "unheard") or bool(kept["sound"].get("failed"))


def make_pace(service: SoundService) -> Callable[[], Pace]:
    return lambda: pace(service.chosen())


log = logging.getLogger(__name__)


SOUND_KEY = web.AppKey("sound", SoundService)


def _scheduler_poke(request: web.Request, repace: bool = False) -> None:
    if SCHEDULER_KEY in request.app:
        scheduler = request.app[SCHEDULER_KEY]
        scheduler.poke()
        if repace:
            scheduler.repace()


def _held_now(request: web.Request) -> dict[str, int] | None:
    """What the albums being analysed now hold of the memory."""
    if SCHEDULER_KEY not in request.app:
        return None
    workers = list(request.app[SCHEDULER_KEY].workers.items())
    pids = [w.process.pid for key, w in workers if ":sound#" in key and w.process.pid]
    found = held(pids)
    return {"bytes": found, "albums": len(pids)} if found else None


async def show_sound(request: web.Request) -> web.Response:
    """The sound analysis's settings; with ?profile=, its level is that profile's (0070)."""
    service = request.app[SOUND_KEY]
    chosen = service.chosen()
    if "profile" in request.query:
        store = asked(service.settings, request.query)
        if store is None:
            return refuse("not found", NO_PROFILE, 404)
        held = store.get(SURE_KEY)
        chosen["sure"] = held if held in analysis.LEVELS else DEFAULTS["sure"]
    return web.json_response(
        {
            "settings": chosen,
            "server": {
                "cores": cores(),
                "real": real_cores(),
                "memory": memory(),
                "held": await asyncio.to_thread(_held_now, request),
            },
            "models": service.models_state(),
            "download": service.download(),
            "levels": list(analysis.LEVELS),
        }
    )


async def change_sound(request: web.Request) -> web.Response:
    service = request.app[SOUND_KEY]
    shape = {"when": str, "from": str, "until": str, "at": int, "priority": str, "sure": str}
    body = await read_json(request, shape, optional=tuple(shape))
    if "profile" in request.query:
        # A profile holds only the level (decision 0070).
        store = asked(service.settings, request.query)
        if store is None:
            return refuse("not found", NO_PROFILE, 404)
        if set(body) != {"sure"} or body["sure"] not in analysis.LEVELS:
            return refuse("settings", UNEXPECTED, 422)
        store.put(SURE_KEY, body["sure"])
        return await show_sound(request)
    changed = clean(body, service.chosen())
    if changed is None:
        return refuse("settings", UNEXPECTED, 422)
    service.settings.put(SETTING, changed)
    _scheduler_poke(request, repace=True)
    return web.json_response({"settings": service.chosen()})


async def get_models(request: web.Request) -> web.Response:
    """Download MTG's models, once the user has seen their licence (0045)."""
    service = request.app[SOUND_KEY]
    await read_json(request, {})
    if service.models_state() == "downloading":
        return refuse(
            "running", "the mood and style models are downloading now. Wait for it to end.", 409
        )
    params = {"library": None, "folder": str(service.models), "user_agent": USER_AGENT}
    files = [path for path, _ in analysis.MODEL_FILES]
    job = service.jobs.add(MODELS_JOB, "models", files, params)
    _scheduler_poke(request)
    return web.json_response({"job": service.jobs.get(job)}, status=202)


async def remove_models(request: web.Request) -> web.Response:
    service = request.app[SOUND_KEY]
    await read_json(request, {})
    if service.models_state() == "downloading":
        return refuse(
            "running", "the mood and style models are downloading now. Wait for it to end.", 409
        )
    shutil.rmtree(service.models, ignore_errors=True)
    return web.json_response({"models": service.models_state()})


async def library_sound(request: web.Request) -> web.Response:
    """For Home's to-do: the albums an analysis would take, and the one running."""
    service = request.app[SOUND_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    return await worked_out(
        request,
        lambda: {
            "albums": len(service.wanted(library["id"])),
            "job": service.running(library["id"]),
            "models": service.models_state(),
        },
    )


async def analyse(request: web.Request) -> web.Response:
    """Start the analysis of every album that wants one; or, with folders, of those albums
    again, joining the run in progress if there is one (George's rc.6 findings)."""
    service = request.app[SOUND_KEY]
    body = await read_json(request, {"folders": list, "now": bool}, optional=("folders", "now"))
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    # One album from its page (0079): on the user's queue, now, whatever the schedule.
    now = bool(body.get("now")) and len(body.get("folders") or []) == 1
    running = None if now else service.running(library["id"])
    if "folders" in body:
        folders = service.picked(library["id"], body["folders"])
    else:
        if running:
            return refuse(
                "running",
                "a sound analysis of this library is already under way. It carries on in Jobs.",
                409,
            )
        folders = service.wanted(library["id"])
    if not folders:
        return refuse(
            "nothing",
            why_held(
                service.matches.proposals.states(library["id"]),
                set(service.libraries.albums_in(library["id"])),
                body["folders"],
            )
            if "folders" in body
            else "every album has been analysed already. Choose albums to analyse them again.",
            422,
        )
    if running:
        # Joins the run under way.
        service.jobs.append(running["id"], folders)
        job = int(running["id"])
    else:
        job = start(service.jobs, library["id"], "sound", folders, now=now)
    _scheduler_poke(request, repace=True)
    return web.json_response({"job": service.jobs.get(job), "albums": len(folders)}, status=202)


def _shown(found: dict[str, Any], level: str) -> dict[str, Any]:
    """An album's analysis as the preview shows it: each value, and whether it is sure
    enough to be written at the chosen level."""
    sound = found["sound"]
    tracks = []
    for name, track in sorted((sound.get("tracks") or {}).items()):
        if "bpm" not in track:
            tracks.append({"file": name, "skipped": track.get("skipped") or "error"})
            continue
        key = track["keys"]["bgate"]
        moods = track.get("moods") or {}
        tracks.append(
            {
                "file": name,
                "bpm": round(float(track["bpm"])),
                "bpm_sure": analysis.tempo_sure(track, level),
                "key": analysis.notation(key),
                "key_sure": analysis.key_sure(track, level),
                "moods": [
                    {"name": label, "sure": float(moods[h]) >= analysis.LEVELS[level]["mood"]}
                    for h, (_cls, label) in analysis.HEADS.items()
                    if float(moods.get(h, 0)) >= analysis.LEVELS["any"]["mood"]
                ],
            }
        )
    written = set(analysis.styles_sure(sound.get("styles") or [], level))
    # A style under two genres (Disco is Electronic's and Funk / Soul's) is named once, as
    # it is written.
    styles: list[dict[str, Any]] = []
    for label, value in (sound.get("styles") or [])[: analysis.STYLES]:
        name = analysis.style_name(str(label))
        if float(value) < analysis.LEVELS["any"]["style"]:
            continue
        if name.lower() not in {s["name"].lower() for s in styles}:
            styles.append({"name": name, "sure": name in written})
    return {
        "state": found["state"],
        "analysed": found["analysed"],
        "models": bool(sound.get("models")),
        "tracks": tracks,
        "styles": styles,
    }


async def album_sound(request: web.Request) -> web.Response:
    """One album's analysis, for its Sound tab in the preview."""
    service = request.app[SOUND_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    folder = request.query.get("folder")
    if library is None or folder is None:
        return refuse("not found", NO_ALBUM, 404)

    def shown() -> dict[str, Any]:
        found = service.sound.get(library["id"], folder)
        if found is None or found["state"] == "part":
            return {"sound": None}
        return {"sound": _shown(found, service.sure(library["id"]))}

    # What can't be read of this album's analysis is said, not a failure of the page.
    return web.json_response(
        alone(
            shown,
            lambda _: {"sound": None, "error": COULDNT},
            log,
            "An analysis couldn't be read",
            library["id"],
            folder,
        )
    )


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/sound", show_sound)
    app.router.add_post("/api/sound", change_sound)
    app.router.add_post("/api/sound/models", get_models)
    app.router.add_post("/api/sound/models/remove", remove_models)
    app.router.add_get(r"/api/libraries/{id:\d+}/sound", library_sound)
    app.router.add_post(r"/api/libraries/{id:\d+}/sound", analyse)
    app.router.add_get(r"/api/libraries/{id:\d+}/sound/album", album_sound)
