# SPDX-License-Identifier: GPL-3.0-or-later
"""Applying the preview and undoing it, the service's side (Phase 6; M2, M3).

Apply and undo are jobs in the library's own queue, one album per unit, so they never
run beside a match of the same library. The undo record is the UndoStore's; workers hand
records over through the slot socket ('undo.keep', 'undo.written') before each change.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from aiohttp import web

from . import fresh, standing, trail, twice, undoing
from .along import artists_folder
from .answers import worked_out
from .body import (
    LOOSE,
    NO_JOB,
    NO_LIBRARY,
    NO_PROPOSAL,
    UNEXPECTED,
    album_is,
    read_json,
    refuse,
)
from .damage import HELD, Marks
from .db import at_once, whole
from .editing import UPLOADS_KEY, left_by_use, prune_uploads, restore, stays_named
from .finding import by_hand
from .job_names import ordered, said
from .jobs import MANY, SCHEDULER_KEY, Hooks, Jobs, Scheduler
from .laid import of_release
from .library import PICKED, Libraries
from .listing import cover_file
from .loose import Limits
from .loose_rows import LooseBook
from .one_go import HELD_BY, OneGo
from .outside import USER_AGENT

# ID3 version for MP3s when a library sets none: ID3v2.4, beets' own default.
from .players import ID3_DEFAULT
from .proposals import (
    IN_PREVIEW,
    MATCH_KEY,
    PREVIEWED,
    TEMPLATE,
    USABLE,
    WAITS,
    Proposals,
    found_again,
    is_stuck,
    not_a_release,
    place,
    queue_pick,
    release_id,
    stands,
    unseen_in,
)
from .trail import Trail, Write
from .undo import AGAIN, UndoStore

log = logging.getLogger(__name__)


def _untold(_job: int, _old: str, _new: str) -> None:
    """No one keeps anything by the folders of a job's albums."""


def _always() -> bool:
    return True


def _never(_library: int) -> bool:
    return False


def _none(_library: int) -> Marks:
    return Marks()


def _limits(_library: int) -> Limits:
    return Limits()


@dataclass
class ApplyService:
    proposals: Proposals
    libraries: Libraries
    jobs: Jobs
    undo: UndoStore
    # Whether the Cover Art Archive plugin is on; set when the app is made.
    covers: Callable[[], bool] = _always
    # Whether a library's profile keeps copies of a release apart (0075); set the same way.
    apart: Callable[[int], bool] = _never
    # What of a folder music comes from is damaged and stays there, set aside or waiting for a
    # choice (decision 0127). Set the same way.
    marks: Callable[[int], Marks] = _none
    # What a library's profile says of loose tracks (decision 0128). Set the same way.
    limits: Callable[[int], Limits] = _limits
    # What is kept of folders of loose tracks (decision 0129). Set the same way.
    book: LooseBook = field(default=None)  # type: ignore[assignment]
    # Told of an album a finished job wrote that is known by another folder now: what a refresh
    # found is kept by it (fresh.Store). Set the same way.
    rehoused: Callable[[int, str, str], None] = _untold

    def free(self, library: int, chosen: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Those of these albums that aren't held back as damaged."""
        whole = self.marks(library).whole
        return [found for found in chosen if found["folder"] not in whole]

    def busy(self) -> set[int]:
        """The jobs whose records are needed: those that write, or are to; and those an Undo
        that isn't done yet is of, with what was written on top of them since."""
        needed: set[int] = set()
        for number, kind, params in self.jobs.conn.execute(
            "SELECT id, kind, params FROM jobs WHERE state IN ('queued', 'running', 'paused')"
            " AND kind IN ('apply', 'undo')"
        ).fetchall():
            needed.add(int(number))
            of = self.jobs.get(int(json.loads(params)["of"])) if kind == "undo" else None
            if of is None:
                continue
            left = [folder for _, folder in self.jobs.left_to_do(int(number))]
            needed.add(int(of["id"]))
            for found in since(self, of, left).values():
                needed.update(job for job, _ in found.later)
        return needed

    def undoing(self) -> set[int]:
        """The jobs an Undo is under way of."""
        rows = self.jobs.conn.execute(
            "SELECT json_extract(params, '$.of') FROM jobs WHERE kind = 'undo'"
            " AND state IN ('queued', 'running', 'paused')"
        ).fetchall()
        return {int(row[0]) for row in rows}

    def trail(self) -> Trail:
        """What was written to albums, by their files' paths."""
        return trail.of(self.libraries, self.jobs, self.undo)

    def hand_cover(self, library: int, folder: str) -> bool:
        """Whether a cover chosen by hand was written into this album and not put back
        (decision 0064): a later apply keeps it rather than fetching one."""
        rows = self.jobs.conn.execute(
            "SELECT j.id FROM jobs j JOIN units u ON u.job_id = j.id"
            " WHERE j.kind = 'apply' AND j.library = ? AND u.subject = ? AND u.state = 'done'"
            " AND json_extract(j.params, '$.cover_only') IS NOT NULL",
            (str(library), folder),
        ).fetchall()
        return any(folder in self.undo.folders(int(row[0])) for row in rows)

    def picked(self, library: int, folder: str) -> bool:
        """Whether the cover an album has is one chosen or uploaded by hand: as was noted when
        it was written, else by the last cover written that can be undone (decision 0131)."""
        if folder in self.libraries.hinted(library, PICKED):
            return True
        last = next((w for w in written_to(self, library, folder) if _wrote_cover(w.result)), None)
        return last is not None and self._by_hand(last, self.proposals.find(library, folder))

    def note_cover(self, library: int, folder: str, picked: bool) -> None:
        """Whose the cover is that an album has now. Kept with its folder, which it follows, as
        an album needs no proposal to be given one."""
        if (folder in self.libraries.hinted(library, PICKED)) != picked:
            self.libraries.hint(library, folder, PICKED, picked)

    def _by_hand(self, write: Write, found: Mapping[str, Any] | None) -> bool:
        """Whether a cover written was the user's: written by itself, or with an edit."""
        if write.result.get("cover_only"):
            return True
        detail = (found or {}).get("detail") or {}
        now = {"applied_by": detail.get("applied_by"), "chosen": (found or {}).get("chosen")}
        levels = [now, *(detail.get(standing.BEFORE) or {}).get("each", [])]
        return any(
            level and level.get("applied_by") == write.job and _chosen_cover(level)
            for level in levels
        )

    def poke(self, request: web.Request) -> None:
        if SCHEDULER_KEY in request.app:
            request.app[SCHEDULER_KEY].poke()

    def place_of(self, found: dict[str, Any]) -> str:
        """Where an album is shown now: Identify or Library (decision 0079)."""
        library, folder = int(found["library"]), str(found["folder"])
        pieces = self.libraries.discs(library).get(folder) or [folder]
        return place(found, self.libraries.matched(library, pieces))

    def write_queue(self, library: dict[str, Any], folders: list[str]) -> str:
        """The queue Use's writing goes on (decision 0079): the one picks take, beside a long
        match or the check that follows each write, so the user isn't kept waiting; the
        library's own when one of these albums still waits there to be written. A check
        beside it reads each file whole, before or after: files are written to a copy and
        swapped in, and the check after the write reads them again. A match still to come to
        one leaves it alone (proposals.stands)."""
        own = str(library["id"])
        return own if self._waits([own], folders) else f"{own}:you"

    def _waits(self, queues: list[str], folders: list[str]) -> bool:
        """Whether one of these albums waits on these queues, for more than a match."""
        pending = self.jobs.pending_subjects(queues)
        return any(set(pending.get(f, ())) - {"match"} for f in folders)

    def going_queue(self, library: dict[str, Any], folders: list[str]) -> str:
        """The queue for many albums on their way into another folder: one of its own, since
        that takes hours. On the one picks take, a pick, or working out where more of them
        go, waited for all of them (George's log of 25 December 2026)."""
        own = str(library["id"])
        return own if self._waits([own, f"{own}:you"], folders) else f"{own}:copy"


def _wrote_cover(result: Mapping[str, Any]) -> bool:
    return "covers" in (result.get("wrote") or [result.get("what")])


def _chosen_cover(level: Mapping[str, Any]) -> bool:
    return bool((level.get("chosen") or {}).get("cover_path"))


def _cover(cover: dict[str, Any] | None, caa_on: bool) -> dict[str, Any] | None:
    if not cover:
        return None
    if cover.get("source", "caa") == "caa" and not caa_on:
        return None
    return cover


def _cover_only(service: ApplyService, job: dict[str, Any], folder: str) -> dict[str, Any]:
    """A cover chosen by hand, written at once (decision 0064): only the cover, embedded in
    the album's files and saved as its cover file, whatever else waits in the preview."""
    library = service.libraries.found(job["params"]["library"])
    album = service.libraries.album(job["params"]["library"], folder)
    if library is None or album is None or library["mode"] == "copy":
        # Never into the originals of a clean copy (0004).
        return {"gone": True}
    landing = service.libraries.landing(library)
    return {
        "job": job["id"],
        "library": library["id"],
        "root": library["folder"],
        "target": library["folder"],
        "mode": "inplace",
        "changes": [
            {"file": f["name"], "tags": [], "path": None}
            for f in album["files"]
            if not f.get("error")
        ],
        "cover": None,
        "release": None,
        "cover_path": job["params"]["cover_only"],
        "by_hand": True,
        "aside": None,
        "moves_only": False,
        "id3v23": (landing.get("id3") or ID3_DEFAULT) == "2.3",
        "cover_file": album.get("cover"),
        "user_agent": USER_AGENT,
    }


# Why Rename couldn't name an album, where that is of its own music, which the index has: it
# isn't counted among those to rename until that changes. Nothing would tell that a booklet's
# name was put right since, that a file in the way is gone, or that a full disk has room.
_LASTING = ("names",)


def _why(detail: Any) -> tuple[str, str]:
    """Why an album wasn't written, in words, and as the word jobs.WHY knows."""
    if isinstance(detail, dict):
        return str(detail.get("reason") or "no reason given"), str(detail.get("code") or "other")
    return str(detail), "other"


def _quarantined(
    service: ApplyService,
    job: dict[str, Any],
    folder: str,
    found: dict[str, Any] | None,
    outcome: str,
    detail: Any,
) -> dict[str, Any]:
    """Files that can't be read, put in quarantine or not (decision 0105): the index takes the
    folder as it is now; copied, they are where they were, and no longer listed. What waits
    for the album, or was found for it, stays: such a file was never part of that."""
    library = int(job["params"]["library"])
    if outcome != "done" or detail.get("state") != "applied":
        service.undo.marked(detail.get("results", []) if isinstance(detail, dict) else [])
        why, code = _why(detail)
        return {"state": "not applied", "reason": why, "code": code}
    copy = bool(job["params"].get("copy"))
    if copy:
        for name in job["params"]["names"][folder]:
            service.libraries.ignore(library, folder, name, True)
        service.proposals.told(library)
    elif detail["files"]:
        cover = cover_file(detail["names"])
        service.libraries.moved(library, folder, folder, detail["files"], cover)
        if found and found["detail"].get("seen"):
            seen = service.libraries.signature(library, folder)
            service.proposals.set_state(
                found["id"], found["state"], {**found["detail"], "seen": seen}
            )
    else:
        service.libraries.left(library, folder, [])
    return {
        "state": "applied",
        "mode": "copy" if copy else "inplace",
        "what": "aside",
        "wrote": ["aside"],
        "quarantine": True,
        **{k: detail.get(k) for k in ("from", "to", "moved")},
    }


def _cover_written(
    service: ApplyService,
    library: int,
    folder: str,
    found: dict[str, Any] | None,
    outcome: str,
    detail: Any,
) -> Any:
    """A cover chosen by hand, written or not: whatever waits for the album in the preview
    is left as it is; the index takes its files as they are now."""
    if outcome != "done" or detail.get("state") != "applied":
        if outcome == "done" and detail.get("state") == "failed":
            service.undo.marked(detail.get("results", []))
        why = detail.get("reason") if isinstance(detail, dict) else str(detail)
        return {"state": "not applied", "reason": why}
    before = service.picked(library, folder)
    service.note_cover(library, folder, True)
    if "files" in detail:
        service.libraries.moved(
            library, folder, detail["to"], detail["files"], cover_file(detail["names"])
        )
        # The curator's own writing is no change a later match should take the album again for.
        if found and found["detail"].get("seen") is not None:
            seen = _seen(service, library, detail["to"], detail)
            service.proposals.set_state(
                found["id"], found["state"], {**found["detail"], "seen": seen}
            )
    keep = ("from", "to", "written", "renamed", "moved", "cover", "cover_note", "owners")
    return {
        "state": "applied",
        "mode": "inplace",
        "cover_only": True,
        "what": "covers",
        "wrote": ["covers"],
        **{k: detail.get(k) for k in keep},
        **({"picked": True} if before else {}),
    }


def _seen(service: ApplyService, library: int, folder: str, detail: Any) -> str | None:
    """An album's files as they were just written: the curator's own writing is no change a
    later run should match again. None, for not known, where the disk didn't give them again
    after (applying._now)."""
    return None if detail.get("unread") else service.libraries.signature(library, folder)


def written_all(chosen: Mapping[str, Any], tags_only: bool) -> list[str]:
    """Which of the curator's actions an apply writes for one album, from what was chosen
    (decision 0081), the one its Changes name first: what one found can be worked out on top
    of what another's left waiting, and both are written at once."""
    changes = chosen.get("changes") or []
    # Taken into the library its folder is kept for (decision 0092): its new names, where it
    # gets any, are part of that; what else waited for it is written with it.
    place = chosen.get("place")
    if chosen.get("loose"):
        return ["sort"]
    if tags_only:
        return ["identify"]
    if chosen.get("together") is not None:
        return ["together"]
    found = [
        ("tags", chosen.get("tags")),
        ("sound", chosen.get("sound")),
        ("lyrics", chosen.get("lyrics")),
        ("edit", chosen.get("by_hand")),
        ("names", chosen.get("respelt")),
        (place, True) if place else ("rename", any(c.get("path") for c in changes)),
        ("clean", any(c.get("drop") for c in changes)),
        ("covers", chosen.get("cover") or chosen.get("cover_path") or chosen.get("covers")),
    ]
    # The release Use wrote stays with an album's later changes: alone, it is what is written.
    return [w for w, there in found if there] or [
        "identify" if chosen.get("release") else "changes"
    ]


def _without(chosen: Mapping[str, Any], names: Collection[str]) -> dict[str, Any]:
    """What was chosen for an album, less its damaged files that are set aside."""
    out = {**chosen, "changes": [c for c in chosen["changes"] if c["file"] not in names]}
    if loose := chosen.get("loose"):
        parts = [{**p, "files": [f for f in p["files"] if f not in names]} for p in loose["parts"]]
        out["loose"] = {**loose, "parts": [p for p in parts if p["files"]]}
    return out


def written_what(chosen: Mapping[str, Any], tags_only: bool) -> str:
    """The action an album's Changes name a write by."""
    return written_all(chosen, tags_only)[0]


def _went(library: int, source_for: int | None, result: Mapping[str, Any]) -> int:
    """The library an apply left an album in: its own, or the one it was moved or copied to.
    A copy from before 0092 didn't say which."""
    into = result.get("into")
    if into is None and result.get("mode") == "copy":
        into = source_for
    return int(into) if into is not None else library


def _places(own: int, source_for: int | None, result: Mapping[str, Any]) -> list[tuple[int, str]]:
    """Where an apply left what it wrote: one folder; or, for loose tracks sorted out, every
    folder they went to (decision 0097)."""
    loose = result.get("loose")
    if loose:
        places = [loose["home"]] if loose.get("home") else []
        return [(int(o["library"]), str(o["folder"])) for o in (*places, *loose["others"])]
    to = result.get("to")
    return [(_went(own, source_for, result), str(to))] if to else []


def written_to(service: ApplyService, library: int, folder: str) -> list[Write]:
    """What was written to an album that can still be undone, newest first: to its files,
    wherever they were then, or to its folder while it was in it (trail.py). An album of disc
    folders is known by the folder holding them."""
    pieces = service.libraries.discs(library).get(folder) or []
    return service.trail().written(library, [folder, *pieces])


def album_history(service: ApplyService, library: int, folder: str) -> list[dict[str, Any]]:
    """An album's Changes (decision 0081), newest first: each write's job, what it wrote,
    when, and the folder its undo records name."""
    out, writes = [], written_to(service, library, folder)
    afresh = service.jobs.afresh([write.job for write in writes])
    for write in writes:
        result = write.result
        when, tried = service.undo.about(write.job, write.folder)
        # One that didn't end as it should says nothing of what it wrote; its job does.
        job = {} if result.get("what") else service.jobs.get(write.job) or {}
        of_job = service.jobs.writes(job) if job else []
        what = result.get("what") or (of_job[0] if len(of_job) == 1 else _guessed(result))
        entry = {
            "job": write.job,
            "folder": write.folder,
            "what": what,
            "wrote": result.get("wrote") or [what],
            "when": when,
            # Undone, all of the folder's tracks go back, not this album's alone.
            **({"files": result.get("written")} if result.get("loose") else {}),
            # An Undo that got only so far: when, and what kept it from the rest.
            **({"tried": tried} if tried else {}),
            # Asked for again, though it was there (decision 0131).
            **({"refresh": True} if write.job in afresh else {}),
        }
        source = service.libraries.found(write.library) or {}
        at = f"{str(source.get('folder') or '').rstrip('/')}/{write.folder}".rstrip("/")
        if write.copies and not result.get("quarantine"):
            # Undone, files are deleted: always called a copy, whatever it was written with.
            entry |= {"what": "copy", "wrote": ["copy"]}
            entry["copy"] = {"files": service.undo.copied(write.job, write.folder), "from": at}
        elif write.copies:  # out of a folder the curator doesn't change
            entry["aside"] = {"files": service.undo.copied(write.job, write.folder), "from": at}
        out.append(entry)
    return out


@dataclass
class Since:
    """What was written to an album after a job, by job and the folder it had then; its folder
    now; and whether that job's change can be taken from under the later ones (replay.py)."""

    now: str
    later: list[tuple[int, str]] = field(default_factory=list)
    apart: bool = True
    # Whether one of them was left half made, by a stop or an Undo that met a fault: what came
    # later has to go first then.
    half: bool = False
    # Every folder its files are in, by library: those of both albums of a folder taken apart,
    # and another album's where a track of it lies there.
    places: list[tuple[str, str]] = field(default_factory=list)
    # Those of the later writes that were another album's, which took along what this one had,
    # such as the artist's picture: they say nothing of where this album is.
    others: list[tuple[int, str]] = field(default_factory=list)
    # Of a job's records, those of files that another album took along since, and to what was
    # written to that one they go as the job is undone: nothing of that stands in its way.
    passed: dict[int, tuple[int, str]] = field(default_factory=dict)


def _by_itself(service: ApplyService, job: int, folder: str) -> bool:
    """Whether a job changed an album where it is and nothing else: its tags, its files' names
    and its folder's. Only such a change can be taken from under a later one, or stay on top."""
    result = service.jobs.result(job, folder) or {}
    params = (service.jobs.get(job) or {}).get("params") or {}
    other = any(result.get(k) for k in ("loose", "split", "quarantine")) or "together" in result
    return bool(
        result.get("state") == "applied"
        and result.get("mode") == "inplace"
        and not other
        and not params.get("quarantine")
        # Its own folder's files alone, or its discs' folders inside it.
        and all(r == folder or r.startswith(f"{folder}/") for r in result.get("read") or [])
    )


def since(service: ApplyService, of: Mapping[str, Any], folders: Sequence[str]) -> dict[str, Since]:
    """What was written to each of these albums since a job wrote to it, followed through
    every place its files had."""
    with at_once(service.proposals.conn):
        return _since(service, of, folders)


def _since(
    service: ApplyService, of: Mapping[str, Any], folders: Sequence[str]
) -> dict[str, Since]:
    number, own = int(of["id"]), int(of["params"]["library"])
    source_for = (service.libraries.found(own) or {}).get("source_for")
    each = service.trail()
    if len(folders) > MANY:
        each.ahead()
    out = {}
    for folder in folders:
        result = service.jobs.result(number, folder) or {}
        landed = _places(own, source_for, result) or [(own, folder)]
        after = each.after(number, folder)
        now = landed[0][1]
        apart = True
        for write in after.writes:
            apart = apart and write.library == own and _by_itself(service, write.job, write.folder)
            if write.own and write.result.get("mode") == "inplace":
                now = str(write.result.get("to") or write.folder)
        # Taking back the release an album was identified by is more than its tags.
        used = "identify" in (result.get("wrote") or [])
        later = [(w.job, w.folder) for w in after.writes]
        apart = not later or (
            apart and not used and not after.crossed and _by_itself(service, number, folder)
        )
        here = {(str(own), folder), *((str(lib), at) for lib, at in after.homes)}
        others = [(w.job, w.folder) for w in after.writes if not w.own]
        passed = None
        if later and not apart and len(others) == len(later) and not after.half:
            passed = each.passed(number, folder, others)
        if passed is not None:
            later, apart, others = [], True, []
        half = bool(later) and after.half
        out[folder] = Since(now, later, apart, half, sorted(here), others, passed or {})
    return out


def _guessed(result: Mapping[str, Any]) -> str:
    """What an apply from before 0081 wrote, from its counts."""
    if result.get("cover_only"):
        return "covers"
    if result.get("renamed"):
        return "rename"
    return "changes"


async def album_changes(request: web.Request) -> web.Response:
    service = request.app[APPLY_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    folder = request.query.get("folder")
    if not folder:
        return refuse("folder", UNEXPECTED, 422)
    changes = await asyncio.to_thread(album_history, service, library["id"], folder)
    return web.json_response({"changes": changes})


def queue_cover(service: ApplyService, library: dict[str, Any], folder: str, path: str) -> int:
    """An apply job writing only a cover chosen by hand into one album (decision 0064)."""
    return service.jobs.add(
        str(library["id"]),
        "apply",
        [folder],
        {"library": library["id"], "albums": 1, "cover_only": path},
    )


def _theirs(
    service: ApplyService,
    library: Mapping[str, Any],
    landing: Mapping[str, Any],
    found: Mapping[str, Any],
    folder: str,
    leaves: bool,
) -> list[tuple[str, bool]]:
    """The folders an album leaves, or is copied from, that can be its artist's
    (Libraries.theirs)."""
    stays = ""
    if library["mode"] == "inplace":
        to = next((c["path"]["to"] for c in found["chosen"]["changes"] if c.get("path")), "")
        if not to:
            return []
        template = landing.get("template") or TEMPLATE
        stays = artists_folder(template, str(to).rpartition("/")[0])
    named = [c["names"] for c in found["chosen"]["changes"] if c.get("names")]
    artist = str(named[0].get("albumartist") or "") if named else ""
    return service.libraries.theirs(int(library["id"]), folder, stays, leaves, artist)


def apply_hooks(service: ApplyService, one: OneGo) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        """What the worker needs; with what was written of the album already when the curator
        stopped half way through it, to be put back first (decision 0104)."""
        records, images = service.undo.records(job["id"], folder)
        if records and since(service, job, [folder])[folder].later:
            # None that takes the album lets another in; a cover chosen by hand doesn't.
            return {"written_on": True}
        begun = {"begun": records, "images": images} if records else {}
        out = {**prepared(job, folder), **begun}
        if out.get("mode") in ("copy", "move"):
            # Into another folder, which is to be there: not its mount point alone (away.py).
            library = service.libraries.found(job["params"]["library"])
            assert library is not None
            home = service.libraries.landing(library)
            out |= {"home": home["folder"], "had": service.libraries.holds(home["id"])}
        return out

    def prepared(job: dict[str, Any], folder: str) -> dict[str, Any]:
        if job["params"].get("cover_only"):
            return _cover_only(service, job, folder)
        if job["params"].get("quarantine"):
            root = service.libraries.found(job["params"]["library"])
            return {"job": job["id"], "root": root["folder"]} if root else {"gone": True}
        library = service.libraries.found(job["params"]["library"])
        found = service.proposals.find(job["params"]["library"], folder)
        if library is None or found is None or found["state"] != "applying" or not found["chosen"]:
            return {"gone": True}
        landing = service.libraries.landing(library)
        copy = library["mode"] == "copy" and bool(library["copy_to"])
        if landing["id"] != library["id"]:
            hurt = service.marks(library["id"]).of(folder)
            found = {**found, "chosen": _without(found["chosen"], hurt)} if hurt else found
        # A watched folder's album moves into its library; folders put together stay in the
        # watched folder. From a folder the library's music comes from
        # (decision 0092), an album goes as its release is used, or when it is asked to: one
        # edited there by hand isn't identified by that, and stays.
        going = bool(
            job["params"].get("tags_only")
            or found["chosen"].get("place")
            or found["chosen"].get("loose")
        )
        move = (
            library["mode"] == "move"
            and bool(library["copy_to"])
            and found["chosen"].get("together") is None
            and (going or not library["source_for"])
        )
        album = service.libraries.album(library["id"], folder) or {}
        # A cover chosen by hand and written stays: no other is fetched over it (0064). One
        # that identifying found, as it did before decision 0098, is Covers' to look for. A
        # refresh has minded that already (decision 0131).
        again = fresh.asked(job["params"]) is not None
        kept = not again and (
            found["detail"].get("was") in ("sure", "picked")
            or (not found["chosen"].get("cover_path") and service.hand_cover(library["id"], folder))
        )
        if job["params"].get("tags_only") and not (copy or move):
            # Use (decision 0079): the release's tags only, each file where it is. A clean
            # copy or a watched folder's album is written whole, as it has to land somewhere.
            return {
                "job": job["id"],
                "library": library["id"],
                "root": library["folder"],
                "target": library["folder"],
                "mode": "inplace",
                "tags_only": True,
                "changes": [{**c, "path": None} for c in found["chosen"]["changes"]],
                "release": found["chosen"]["release"],
                "by_hand": bool(found["chosen"].get("by_hand")),
                "id3v23": (landing.get("id3") or ID3_DEFAULT) == "2.3",
            }
        if found["chosen"].get("loose"):
            # A folder of loose tracks, sorted out the way the user chose (decision 0097).
            return {
                "job": job["id"],
                "library": library["id"],
                "root": library["folder"],
                "target": library["copy_to"] if copy or move else library["folder"],
                "mode": "copy" if copy else "move" if move else "inplace",
                "changes": found["chosen"]["changes"],
                "loose": found["chosen"]["loose"],
                "id3v23": (landing.get("id3") or ID3_DEFAULT) == "2.3",
            }
        return {
            "job": job["id"],
            "library": library["id"],
            "root": library["folder"],
            "target": library["copy_to"] if copy or move else library["folder"],
            "mode": "copy" if copy else "move" if move else "inplace",
            # A copy comes into the library it lands in as it is written (decision 0092).
            "lands": landing["id"] != library["id"],
            # The files in the artist's folder there, such as a picture, go too (0104): copied
            # with the first of the artist's albums, moved with the last.
            "of_the_artist": copy and landing["id"] != library["id"],
            "theirs": _theirs(service, library, landing, found, folder, not copy),
            "others_left": folder in service.libraries.artists_hinted(library["id"]),
            "template": landing.get("template") or TEMPLATE,
            "place": found["chosen"].get("place"),
            # The same release there already: beside it, as asked or as the profile says.
            "beside": bool(job["params"].get("beside")) or service.apart(int(landing["id"])),
            "changes": found["chosen"]["changes"],
            # A Cover Art Archive cover only while its plugin is on; fanart.tv's and
            # TheAudioDB's follow the order of sources (Phase 15).
            "cover": None if kept else _cover(found["chosen"].get("cover"), service.covers()),
            # A folder with several albums: each one's own (decision 0079).
            "covers": None if kept else found["chosen"].get("covers"),
            "release": found["chosen"]["release"],
            # The job's own params come with these: a clean copy or a watched folder's album
            # is written whole, even when Use asked for its tags only (decision 0079).
            "tags_only": False,
            # A cover chosen by hand, and whether the changes were edited by hand (Phase 12).
            "cover_path": found["chosen"].get("cover_path"),
            "by_hand": bool(found["chosen"].get("by_hand")),
            "moves_only": found["chosen"].get("together") is not None,
            # None is made of what the tracks carry, where only tags are looked up again.
            "no_cover": again or bool(found["chosen"].get("tags")),
            "id3v23": (landing.get("id3") or ID3_DEFAULT) == "2.3",
            "cover_file": album.get("cover"),
            "user_agent": USER_AGENT,
            # An album of disc folders (decision 0076): their names inside the album's folder.
            "pieces": [p.rsplit("/", 1)[-1] for p in album.get("pieces") or []],
            # A folder holding two albums (decision 0077): each one's release, cover and files.
            "parts": [
                {
                    "release": part["release"],
                    "cover": None if kept else _cover(part.get("cover"), service.covers()),
                    "files": part["files"],
                }
                for part in found["chosen"].get("parts") or []
            ],
        }

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        library = job["params"]["library"]
        found = service.proposals.find(library, folder)
        if job["params"].get("cover_only"):
            return _cover_written(service, library, folder, found, outcome, detail)
        if job["params"].get("quarantine"):
            return _quarantined(service, job, folder, found, outcome, detail)
        was = (found or {}).get("detail", {}).get("was", "sure")
        if outcome != "done" or detail.get("state") != "applied":
            if outcome == "done" and detail.get("state") == "failed":
                service.undo.marked(detail.get("results", []))
            why, code = _why(detail)
            if found and (found["chosen"] or {}).get("loose"):
                service.book.not_written(library, folder, job["id"], why)
                return {"state": "not applied", "reason": why, "code": code}
            at = str(detail.get("at") or "") if isinstance(detail, dict) else ""
            if at and (source := service.libraries.found(library)) is not None:
                at = service.libraries.inside(source, at)
            action = job["params"].get("find")
            # Whether some of it stayed as it was written half way: Undo is offered for that.
            part = {"part": True} if isinstance(detail, dict) and detail.get("part") else {}
            if code == "there" and at and not part and _has_it(service, library, folder, at):
                # Nothing is left to do about it: it no longer stands among those not copied.
                service.libraries.hint(library, folder, "stay", True)
            if found and was == "edited" and ((found["chosen"] or {}).get("place") or action):
                # It stays where it was, as it was: nothing waits to be written (0092, 0107).
                back = {k: v for k, v in found["detail"].items() if k not in ("was", "at")}
                restore(service.proposals, {**found, "detail": back}, why)
                found_again(service.proposals.conn, library, folder, found["chosen"])
                if action == "rename" and code in _LASTING:
                    stays_named(service.proposals, service.libraries, library, folder, why)
            elif found:
                # It says why, among those not written, rather than among the sure (0105).
                service.proposals.set_state(
                    found["id"],
                    was,
                    {
                        **found["detail"],
                        "apply_error": why,
                        "apply_code": code,
                        "apply_at": at,
                        "apply_part": bool(part),
                    },
                )
            return {"state": "not applied", "reason": why, "code": code, "at": at, **part}
        if found and (found["chosen"] or {}).get("loose"):
            if not detail["went"] and detail["taken"]:
                service.book.not_written(library, folder, job["id"], TAKEN)
                return {"state": "not applied", "reason": TAKEN, "code": "there"}
            return _sorted(service, job, found, detail)
        seen = found["detail"].get("seen") if found else None
        chosen = (found or {}).get("chosen") or {}
        into = None
        copied = detail.get("copied")
        # Whether it gets a cover, and the one it had was the user's, for Undo.
        covered = bool(
            (detail.get("cover") and not detail.get("cover_of")) or detail.get("covered")
        )
        had = bool(covered or copied) and service.picked(library, folder)
        # Whether its files play goes with them, wherever they go (decision 0113).
        inner = [f"{folder}/{p}" if folder else p for p in detail.get("pieces") or []]
        played = service.libraries.rows(library, [folder, *inner])
        if detail.get("mode") == "move" or copied:
            # Moved from a watched folder, or a folder the library's music comes from: the
            # album, and its proposal, are the library's now. A copy is the library's too.
            source = service.libraries.found(library)
            if source is not None:
                into = service.libraries.landing(source)["id"]
                detail = {**detail, "to": service.libraries.inside(source, detail["to"])}
                for other in detail.get("also_to") or []:
                    to = service.libraries.inside(source, other["to"])
                    cover = cover_file(other["names"])
                    service.libraries.moved(into, to, to, other["files"], cover, was=played)
                for disc in detail.get("discs") or []:
                    to = service.libraries.inside(source, disc["folder"])
                    cover = cover_file(disc["names"])
                    service.libraries.moved(into, to, to, disc["files"], cover, was=played)
        if copied and into is not None:
            if not detail.get("discs"):
                cover = cover_file(copied["names"])
                service.libraries.moved(
                    into, detail["to"], detail["to"], copied["files"], cover, was=played
                )
        elif into is not None and into != library:
            # Other albums' folders its tracks came from (0078), read again.
            for read in detail.get("read") or []:
                service.libraries.keep(library, read["folder"], read["files"])
            service.libraries.carry(
                library,
                folder,
                into,
                detail["to"],
                detail["files"],
                cover_file(detail["names"]),
                inner,
            )
            if detail.get("discs"):  # the folder that holds them has no files of its own
                service.libraries.left(into, detail["to"], detail["files"])
            seen = _seen(service, into, detail["to"], detail)
        elif detail.get("tags_only"):
            # Use wrote tags only (decision 0079): each folder written in, read again.
            for read in detail.get("read") or []:
                service.libraries.keep(library, read["folder"], read["files"])
            seen = _seen(service, library, folder, detail)
        elif "files" in detail:  # in place: the album's folder is now its new one
            # Other folders it wrote in without moving anything, read again (decision 0079).
            for read in detail.get("read") or []:
                service.libraries.keep(library, read["folder"], read["files"])
            service.libraries.moved(
                library,
                folder,
                detail["to"],
                detail["files"],
                cover_file(detail["names"]),
                inner,
            )
            # The other albums of a folder holding two come in as just read (decision 0077).
            for other in detail.get("also_to") or []:
                if "files" in other:
                    to, files = other["to"], other["files"]
                    cover = cover_file(other["names"])
                    service.libraries.moved(library, to, to, files, cover, was=played)
            seen = _seen(service, library, detail["to"], detail)
            if chosen.get("together") is not None:
                # Another folder's files put with it change what the album is: the next match
                # takes it again.
                seen = ""
        if covered or copied:
            # Whose the cover is that it has now; that of an album not copied goes with it.
            at = detail["to"] if into is not None or "files" in detail else folder
            picked = _chosen_cover({"chosen": chosen}) if covered else had
            service.note_cover(library if into is None else into, at, picked)
        used_up = None
        # How many files it has, with those set aside as damaged: the library says of how many
        # it holds the rest (decision 0127).
        aside = service.marks(library).of(folder) if into is not None else ()
        went = (service.libraries.album(into, detail["to"]) if into and aside else None) or {}
        of = {"of": len(went.get("files") or []) + len(aside)} if went else {}
        if found:
            # Fields edited by hand stay edited when the album is matched again (0040).
            by_hand = (found.get("chosen") or {}).get("by_hand") or []
            hand = sorted(
                (set(found["detail"].get("hand") or []) | set(by_hand))
                # Those a refresh was told to write all the same are the release's again.
                - set(chosen.get("freed") or [])
            )
            # What Use left for Rename stays with the album until its files get their names.
            rest = found["detail"].get("for_rename")
            if detail.get("tags_only"):
                rest = left_by_use(chosen, found["candidates"])
            elif into is not None or any(c.get("path") for c in chosen.get("changes") or []):
                used_up, rest = rest, _still_left(rest, folder, detail) if into is None else None
            elif rest and set(chosen.get("told") or []) & set(rest.get("left") or []):
                # Files on no track whose tags the user gave: the album's now, with its names.
                told = set(chosen["told"])
                used_up = rest
                rest = {**rest, "left": [f for f in rest["left"] if f not in told]}
            gone = ("pre_edit", "before_edit", "was", "at", "for_rename", "hand", HELD_BY)
            kept = {
                **{k: v for k, v in found["detail"].items() if k not in gone},
                **({"for_rename": rest} if rest else {}),
                # What the album was before this was written, for Undo (decision 0082).
                standing.BEFORE: standing.before_write(found, was),
                "apply_error": None,
                "applied_by": job["id"],
                "from": folder,
                "seen": seen,
                # Its names and cover are left to Library's actions (decision 0079).
                "tags_only": bool(detail.get("tags_only")),
                **({"hand": hand} if hand else {}),
                **of,
            }
            if copied and into is not None:
                # The copy is the library's, known by the same release; the album it was made
                # of stays, and says so (decision 0092).
                seen = _seen(service, into, detail["to"], detail)
                service.proposals.keep(
                    into,
                    detail["to"],
                    "applied",
                    found["candidates"],
                    chosen,
                    {**kept, "seen": seen},
                    job["id"],
                )
                service.proposals.set_state(
                    found["id"],
                    "applied",
                    {**kept, "copied": detail["to"], "behind": detail.get("behind") or []},
                )
            else:
                service.proposals.move(
                    found["id"],
                    detail["to"] if "files" in detail else folder,
                    "applied",
                    kept,
                    library=into,
                )
        if into is None and "files" in detail and detail["to"] != folder:
            service.jobs.follow(library, folder, detail["to"], job["id"])
        if was == "edited" and not service.undo.can(job["id"], folder):
            _nothing_written(service, library, folder, job["id"])
        keep = ("from", "to", "written", "renamed", "moved", "cover", "cover_note", "pieces")
        # The music left in its old folder, which an Undo finds there again.
        stayed = {"stayed": detail["stayed"]} if "stayed" in detail else {}
        # What went with the tracks, and what copying took (0104).
        kinds = ("with", "cover_of", "took", "owners", "rest", "lists", "unread_lists", "covered")
        beside = {k: detail[k] for k in kinds if detail.get(k)}
        # How it was written, so Put back follows it after the library's mode changes; and
        # the folder it was put together into, whose own files Put back leaves (Phase 12).
        tags = detail.get("tags_only")
        how = (
            "copy"
            if copied or not ("files" in detail or tags)
            else "move"
            if into is not None
            else "inplace"
        )
        together = {"together": chosen["together"]} if chosen.get("together") is not None else {}
        moved = {"into": into} if into is not None else {}
        # The folders Use, or an edit renaming nothing, wrote in: Put back reads them again.
        read = {"read": [r["folder"] for r in detail.get("read") or []]} if "read" in detail else {}
        return {
            "state": "applied",
            "mode": how,
            # What was written, for the album's Changes (decision 0081).
            "what": written_what(chosen, bool(tags)),
            "wrote": written_all(chosen, bool(tags)),
            **{k: detail.get(k) for k in keep},
            **stayed,
            **({"split": True} if detail.get("also_to") else {}),
            **beside,
            **together,
            **moved,
            **read,
            # What of Use's it has used, for the next Rename once this one is undone.
            **({"for_rename": used_up} if used_up else {}),
            **({"picked": True} if covered and had else {}),
        }

    return Hooks(prepare=prepare, record=record, found=one.found)


def _still_left(
    rest: Mapping[str, Any] | None, folder: str, detail: Mapping[str, Any]
) -> dict[str, Any] | None:
    """What a Rename leaves of what Use left for it, where the album kept its folder: the files
    on no track of it, which are there as they were. Without it, the next Rename gave them the
    names of tracks."""
    if not rest or detail.get("to") != folder or "files" not in detail:
        return None
    named = {str(name) for name in detail.get("given") or []}
    left = [str(f["name"]) for f in detail["files"] if f["name"] not in named]
    if not (rest.get("parts") or rest.get("left")) or not left:
        return None
    return {"release": rest.get("release"), "strays": [], "parts": [], "left": left}


def _sorted(
    service: ApplyService, job: dict[str, Any], found: dict[str, Any], detail: dict[str, Any]
) -> dict[str, Any]:
    """A folder of loose tracks was written (decision 0097): the index follows its tracks to
    their folders, and Library shows the collection, or each artist's loose tracks. What is left
    of the folder, for the user chose nothing for it yet or a name was taken, stays in Identify
    and can be sorted out next (decision 0128); of a collection made where the folder is, it is
    a part."""
    library, folder = int(found["library"]), str(found["folder"])
    source = service.libraries.found(library)
    copies = bool(job["params"].get("copies"))
    lands = detail.get("mode") == "move" or copies
    into = service.libraries.landing(source)["id"] if source is not None and lands else library
    here_too = [str(here["folder"]) for here in detail.get("here") or []]
    played = service.libraries.rows(library, [folder, *here_too])
    for here in detail.get("here") or []:
        if here["files"]:
            cover = cover_file(here["names"])
            at = here["folder"]
            service.libraries.moved(library, at, at, here["files"], cover, was=played)
        else:
            service.libraries.left(library, here["folder"], [])
    each = service.proposals.found(found["id"]) or {}
    chosen = found["chosen"]["loose"]
    by_file = {c["file"]: c for c in found["chosen"]["changes"]}
    went: dict[str, str] = detail["went"]
    others = []
    collected: set[str] = set()  # what of the collection's folder songs went to, and how
    at = service.libraries.inside(source, folder) if source is not None and lands else folder
    for other in detail["also_to"]:
        to = service.libraries.inside(source, other["to"]) if source is not None else other["to"]
        others.append({"library": into, "folder": to, "kind": other["kind"]})
        cover = cover_file(other["names"])
        service.libraries.moved(into, to, to, other["files"], cover, was=played)
        if other["kind"] in ("together", "along"):
            collected.add(other["kind"])
            continue
        theirs = service.proposals.find(into, to)
        seen = _seen(service, into, to, detail)
        kept = {"seen": seen, "applied_by": job["id"], "sorted": True}
        if theirs is not None:
            if theirs["state"] in ("applied", "up to date"):
                # An album the library had, and more of its tracks: it needs no new look.
                service.proposals.set_state(
                    theirs["id"], theirs["state"], {**theirs["detail"], "seen": seen}
                )
        elif other["kind"] == "artist":
            loose: dict[str, Any] = {"way": "artist"}
            _collect(service, into, to, loose, kept, job["id"])
        elif (album := _album_of(each, other["release"])) is not None:
            # Known by its release, so that a later match doesn't take one track of an album
            # for an album not identified yet.
            mine = [
                f
                for part in chosen["parts"]
                if part["release"] == other["release"] and part["kind"] == other["kind"]
                for f in part["files"]
                if f in went
            ]
            release = {
                "release": other["release"],
                "cover": None,
                "changes": [by_file[f] for f in mine],
            }
            candidate = _candidate(album, other["release"], len(mine))
            service.proposals.keep(into, to, "applied", [candidate], release, kept, job["id"])
    if lands and collected:
        # Once, for the folder, though it holds disc folders; with those that went before.
        theirs = service.proposals.find(into, at)
        kept = {"seen": _seen(service, into, at, detail), "applied_by": job["id"], "sorted": True}
        if theirs is not None and not theirs["detail"].get("collection"):
            # An album of the library's in a folder of that name: it stays that.
            service.proposals.set_state(
                theirs["id"], theirs["state"], {**theirs["detail"], "seen": kept["seen"]}
            )
        else:
            before = ((theirs or {}).get("chosen") or {}).get("loose") or {}
            loose = {
                "way": "together" if "together" in collected else before.get("way", "along"),
                "name": chosen.get("name") or before.get("name"),
                "of": {**(before.get("of") or {}), **chosen["of"]},
                "parts": [
                    *(before.get("parts") or []),
                    *(p for p in chosen["parts"] if p["kind"] in ("together", "along")),
                ],
            }
            _collect(service, into, at, loose, kept, job["id"])
    was = {k: v for k, v in found["detail"].items() if k not in ("was", "at", HELD_BY)}
    asked = {j: fs for j, fs in (was.get("asked") or {}).items() if j != str(job["id"])}
    # Why another row wasn't written stays told with it (faults).
    base = {**was, "apply_error": None, "applied_by": job["id"], "from": folder}
    base["asked"] = asked or None
    # What went stays noted, for what is left of the folder to be sorted out next, and for an
    # Undo of either; and where the first of it went.
    base["done"] = {**(was.get("done") or {}), **dict.fromkeys(sorted(went), job["id"])}
    # And which album each went to as part of: a second file of a song needn't go to the same.
    went_as = dict.fromkeys(went, "")
    for part in chosen["parts"]:
        if part["kind"] in ("album", "single", "home"):
            key = (_album_of(each, part["release"]) or {}).get("group") or ""
            went_as.update({f: key for f in part["files"] if f in went})
    base["went_as"] = {**(was.get("went_as") or {}), **went_as}
    if copies:
        # As the files were then, to know them by when the folder is looked at again.
        now = service.libraries.as_read(library, folder)
        stamps = {f: now[f] for f in went if f in now}
        base["stamps"] = {**(was.get("stamps") or {}), **stamps}
    if copies and others:
        first = at if collected else others[0]["folder"]
        base["went_to"] = {**(was.get("went_to") or {}), str(job["id"]): first}
    if any(p["kind"] == "together" for p in chosen["parts"]) and not lands:
        # The folder is a collection of the library's now, with whatever else lies in it. Files
        # that come into it later are looked at on their own too.
        seen = _seen(service, library, folder, detail)
        kept = {**base, "added": True, "collection": True, "seen": seen}
        service.proposals.set_state(found["id"], "applied", kept)
        service.libraries.hint(library, folder, "loose", True)
    else:
        left = {str(f["name"]) for h in detail.get("here") or [] for f in h["files"]}
        # In the library's own folder, songs can go to the one they are in: they went, and stay.
        put = {f for f, to in went.items() if not lands and to.rpartition("/")[0] == folder}
        if put:
            base["put"] = sorted({*(was.get("put") or []), *put})
            of_artist = {f for p in chosen["parts"] if p["kind"] == "artist" for f in p["files"]}
            base["put_loose"] = bool(put & of_artist) or bool(was.get("put_loose"))
        holds = bool(left - {f.rsplit("/", 1)[-1] for f in base.get("put") or []})
        taken = len(detail["taken"]) + len(chosen.get("copies") or [])
        _what_is_left(service, found, each, base, taken, holds)
    # Where its songs lie together: the collection's folder, or the folder itself where that is
    # the library's. Of any other go nothing stays in one place, and the next one is no change
    # to it (trail.py).
    home = {"library": into, "folder": at} if collected or not lands else None
    return {
        "state": "applied",
        "mode": "copy" if copies else detail.get("mode") or "inplace",
        "what": "sort",
        "wrote": ["sort"],
        **{k: detail.get(k) for k in ("from", "to", "written", "renamed", "moved")},
        **({"owners": detail["owners"]} if detail.get("owners") else {}),
        **({"into": into} if into != library else {}),
        "taken": len(detail["taken"]),
        # The folders its tracks came from, for Undo to read again.
        **({"read": [h["folder"] for h in detail["here"]]} if "here" in detail else {}),
        # What Undo puts back in the index: where the tracks went, and what the row said.
        # And where each file went, to know what an Undo had to leave there.
        "loose": {
            "others": others,
            "home": home,
            "was": was,
            "went": {
                f: service.libraries.inside(source, to) if source is not None and lands else to
                for f, to in went.items()
            },
        },
    }


# What is kept of a folder of loose tracks of the songs that went (loose_rows.py).
_OF_GOES = ("done", "went_as", "went_to", "stamps", "put", "put_loose")
# What was said of it, and asked for: an Undo leaves that as it is.
_SAID = ("asked", "says", "said_before", "after", "faults")
# Why none of a row's files went.
TAKEN = "Files of these names are where they would go already, so none was written."


def _collect(
    service: ApplyService,
    library: int,
    folder: str,
    loose: Mapping[str, Any],
    detail: Mapping[str, Any],
    job: int,
) -> None:
    """A folder of loose tracks in the library, as a collection it shows; files that come into it
    later are looked at on their own too."""
    chosen: dict[str, Any] = {"release": None, "cover": None, "changes": [], "loose": loose}
    kept = {**detail, "added": True, "collection": True}
    service.proposals.keep(library, folder, "applied", [], chosen, kept, job)
    service.libraries.hint(library, folder, "loose", True)


def _what_is_left(
    service: ApplyService,
    found: Mapping[str, Any],
    each: Mapping[str, Any],
    detail: dict[str, Any],
    taken: int,
    holds: bool,
) -> None:
    """The folder of loose tracks once some of them went (detail["done"]): with the rest, still
    in Identify; or done with, as nothing of it is to do any more. taken: how many stayed as a
    file of that name is where they would have gone; holds: whether files stayed in it, where it
    isn't the collection itself."""
    library, folder = int(found["library"]), str(found["folder"])
    if "files" not in each:
        # Asked for by an earlier version: what it found doesn't say what the rest is.
        if holds:
            now = {**detail, "seen": "", "loose": {"again": True}}
            service.proposals.set_state(found["id"], "review", now)
        else:
            done_with(service, found, detail)
        return
    if not detail.get("went_to") and not holds and not detail.get("asked"):
        # Nothing lies in it any more, but for what belongs there (put).
        done_with(service, found, detail)
        if detail.get("put_loose"):
            service.libraries.hint(library, folder, "loose", True)
        return
    # Of one that was copied, whether all of it is done with is the next list's to say, by what
    # the library has then (LooseBook.keep_up).
    loose = service.book.summed(dict(found), detail)
    if taken:
        loose["taken"] = taken
    signed = _signed(service, library, folder, each, detail)
    service.proposals.set_state(found["id"], "review", {**detail, **signed, "loose": loose})


def _signed(
    service: ApplyService,
    library: int,
    folder: str,
    each: Mapping[str, Any],
    detail: Mapping[str, Any],
) -> dict[str, Any]:
    """What a folder of loose tracks says of its files as they are now: as they were found; or
    which of them changed, or came since what was found was (each), for the next match to take."""
    files = (service.libraries.album(library, folder) or {}).get("files") or []
    names = {str(f["name"]) for f in files}
    put = detail.get("put") or []
    away = {f: job for f, job in (detail.get("done") or {}).items() if f not in put}
    new = unseen_in(service.libraries, library, folder, each, away)
    changed = sorted({*new, *(names & {*(detail.get("changed") or [])})})
    if changed:
        return {"seen": "", "changed": changed}
    return {"seen": service.libraries.signature(library, folder), "changed": None}


def done_with(service: ApplyService, found: Mapping[str, Any], detail: Mapping[str, Any]) -> None:
    """Nothing is left to do with a folder of loose tracks: it went, or was copied (0092); or its
    songs are where they belong in it (put)."""
    more: dict[str, Any] = {"added": True}
    if detail.get("put"):
        library, folder = int(found["library"]), str(found["folder"])
        more["seen"] = service.libraries.signature(library, folder)
        # One artist's loose tracks; or an album, known by its files' tags.
        more["collection"] = bool(detail.get("put_loose"))
    if detail.get("went_to"):
        more["copied"] = list(detail["went_to"].values())[-1]
    service.proposals.set_state(found["id"], "applied", {**detail, **more})


def _album_of(each: Mapping[str, Any], release: str | None) -> dict[str, Any] | None:
    """The album a release is one of, of those found for a folder of loose tracks, or that the
    user looked for (laid.versions)."""
    for key, a in (each.get("albums") or {}).items():
        if release in a["releases"]:
            return {**a, "group": key}
    for key, looked in (each.get("versions") or {}).items():
        if release and (version := of_release(looked["versions"], release)) is not None:
            releases = {release: {"tracks": len(version["tracks"])}}
            return {**looked["album"], "group": key, "releases": releases}
    return None


def _candidate(album: Mapping[str, Any], release: str, files: int) -> dict[str, Any]:
    """An album loose tracks made, as a release a match found is kept."""
    tracks = int(album["releases"][release]["tracks"])
    return {
        **{k: album.get(k) for k in ("title", "artist", "year")},
        "release": release,
        "release_group": album["group"],
        "source": "MusicBrainz",
        "tracks": tracks,
        "missing_tracks": max(0, tracks - files),
        "distance": 0.0,
        "penalties": {},
        "acoustid": {"files": 0, "agree": 0},
        "files": [],
        "extra_files": [],
    }


def _where(service: ApplyService, others: list[dict[str, Any]]) -> list[dict[str, Any]]:
    roots = {lib["id"]: lib["folder"] for lib in service.libraries.all(counts=False)}
    return [{**o, "root": roots[o["library"]]} for o in others if o["library"] in roots]


def _unsorted(
    service: ApplyService,
    library: int,
    folder: str,
    of: int,
    applied: dict[str, Any],
    detail: dict[str, Any],
    still: bool,
) -> None:
    """Loose tracks put back (decision 0097): the folders they went to are as they were, and
    theirs waits in Identify, sorted out as it was found, less those that went another time and
    are where they went; still: once those that couldn't go back yet have."""
    home = applied["loose"].get("home") or {"library": library, "folder": folder}
    at = (int(home["library"]), str(home["folder"]))
    played = [
        row
        for other in detail.get("others") or []
        for row in service.libraries.rows(int(other["library"]), [str(other["folder"])])
    ]
    for other in detail.get("others") or []:
        there, to = int(other["library"]), str(other["folder"])
        if other["files"]:
            service.libraries.moved(there, to, to, other["files"], cover_file(other["names"]))
        else:
            service.libraries.left(there, to, [])
        if (there, to) != at:
            _given_back(service, there, to)
    # One that a version before decision 0128 moved went with its songs.
    found = service.proposals.find(library, folder) or service.proposals.find(*at)
    if at != (library, folder):
        if found is None or int(found["library"]) == library:
            _given_back(service, *at)
        elif not service.libraries.filled(*at):
            service.libraries.hint(*at, "loose", False)
    for read in detail.get("read") or []:
        if read["files"]:
            here = str(read["folder"])
            cover = cover_file(detail["names"]) if here == folder else None
            service.libraries.moved(library, here, here, read["files"], cover, was=played)
    if found is None or still:
        return
    each = service.proposals.found(found["id"]) or {}
    now = found["detail"]
    # Those it had to leave where they went, as they were changed there since, still went.
    there_now = {
        f"{o['folder']}/{f['name']}".lstrip("/")
        for o in detail.get("others") or []
        for f in o["files"]
    }
    went = applied["loose"].get("went") or {}
    stays = {f for f, to in went.items() if to in there_now} if isinstance(went, dict) else set()
    done = {f: job for f, job in (now.get("done") or {}).items() if job != of or f in stays}
    went_to = {job: to for job, to in (now.get("went_to") or {}).items() if job != str(of) or stays}
    went_as = {f: key for f, key in (now.get("went_as") or {}).items() if f in done}
    if at == (library, folder) and not done:
        service.libraries.hint(library, folder, "loose", False)
    was = applied["loose"]["was"]
    back = {
        **{k: v for k, v in was.items() if k not in (*_OF_GOES, *_SAID)},
        # What was said of it since, and asked for, holds.
        **{k: now[k] for k in _SAID if now.get(k)},
        **({"went_as": went_as} if went_as else {}),
        **({"done": done} if done else {}),
        **({"went_to": went_to} if went_to else {}),
        **({"stamps": now["stamps"]} if done and now.get("stamps") else {}),
        **({"put": put} if (put := [f for f in now.get("put") or [] if f in done]) else {}),
        **({"put_loose": True} if put and now.get("put_loose") else {}),
    }
    if "files" not in each:
        # Found by an earlier version: each song is looked at again first.
        back.update(loose={"again": True}, seen="")
    else:
        back["loose"] = service.book.summed({**found, "library": library, "folder": folder}, back)
        # What was found is of the files as they are again; unless the folder was identified
        # since, without those that are back in it now: the next match takes it.
        asked = {**back, "changed": now.get("changed")}
        back |= _signed(service, library, folder, each, asked)
    if found["state"] in ("applying", "working", "editing"):
        # Something else was asked for meanwhile, and comes to it: it finds these to do too.
        mine = {k: v for k, v in now.items() if k not in _OF_GOES}
        news = {k: back[k] for k in (*_OF_GOES, "loose", "changed") if k in back}
        service.proposals.set_state(found["id"], found["state"], {**mine, **news})
        return
    service.proposals.move(found["id"], folder, "review", back, library=library)


def _given_back(service: ApplyService, library: int, folder: str) -> None:
    """A folder of the library's that songs were taken out of again by an Undo: what made it goes
    with the last of them; an album that got one is as it was, without it."""
    theirs = service.proposals.find(library, folder)
    if theirs is None or service.libraries.filled(library, folder):
        if theirs is not None and theirs["state"] in ("applied", "up to date"):
            seen = service.libraries.signature(library, folder)
            service.proposals.set_state(
                theirs["id"], theirs["state"], {**theirs["detail"], "seen": seen}
            )
        return
    # Those a version before decision 0128 made say less of themselves.
    if theirs["detail"].get("sorted") or theirs["detail"].get("collection"):
        service.libraries.hint(library, folder, "loose", False)
        service.proposals.forget(theirs["id"])


def _without_it(
    service: ApplyService,
    found: Mapping[str, Any],
    of: int,
    applied: Mapping[str, Any],
    *,
    moved: Mapping[int, str] | None = None,
    rest: bool = True,
) -> dict[str, Any] | None:
    """An album's proposal without what a job wrote (standing.py); None where it is to have
    none."""
    library, folder = int(found["library"]), str(found["folder"])

    def alone() -> bool:
        return not any(
            w.job < of and not (w.result.get("cover_only") or w.result.get("quarantine"))
            for w in written_to(service, library, folder)
        )

    left = applied.get("for_rename") if rest else None
    pieces = service.libraries.discs(library).get(folder) or [folder]
    named = service.libraries.matched(library, pieces)
    return standing.undone(found, of, alone, named, left, moved)


def _nothing_written(service: ApplyService, library: int, folder: str, job: int) -> None:
    """An action that found the files as it would have them, such as the cover an album has
    already: there is nothing to undo, and the album is what it was before."""
    found = service.proposals.find(library, folder)
    if found is not None and found["state"] == "applied":
        _is_now(service, found, standing.undone(found, job, lambda: False), library, folder, None)


def _is_now(
    service: ApplyService,
    found: Mapping[str, Any],
    now: Mapping[str, Any] | None,
    library: int,
    folder: str,
    seen: str | None,
) -> None:
    """An album's proposal once a write to it is undone, and its folder."""
    if now is None:
        service.proposals.forget(found["id"])
        return
    detail = now["detail"] | ({"seen": seen} if seen is not None else {})
    service.proposals.move(found["id"], folder, now["state"], detail, library=library)
    if now["chosen"] != found["chosen"]:
        service.proposals.restore(found["id"], now["state"], now["chosen"], detail)


def _new_home(service: ApplyService, after: Since, folder: str) -> str:
    """The folder an album is in once a job's change is gone from under the later ones: its
    folder then, unless a later one gave it another."""
    home = folder
    for job, theirs in after.later:
        if (job, theirs) in after.others:
            continue
        to = str((service.jobs.result(job, theirs) or {}).get("to") or theirs)
        if to != theirs:
            home = to
    return home


def _notes(results: Sequence[Mapping[str, Any]]) -> list[str]:
    """What an Undo couldn't put back, in words: each file left as it is, and once for all
    those it is to try again."""
    said = [r["note"] for r in results if r["outcome"] == "left" and r["note"]]
    again = [r for r in results if r["outcome"] == AGAIN and r["note"]]
    empty = next((r["note"] for r in again if r.get("empty")), "")
    again = [r for r in again if not r.get("empty")]
    for why, n in Counter(r["note"] for r in again if not r.get("folder")).items():
        files, them = ("1 file", "it") if n == 1 else (f"{n} files", "them")
        said.append(f"{files} couldn’t be put back: {why}. Undo tries {them} again.")
    if again and all(r.get("folder") for r in again):
        said.append(f"its folder couldn’t be made again: {again[0]['note']}. Undo tries it again.")
    if empty and not again:
        said.append(f"an empty folder couldn’t be taken away: {empty}. Undo tries it again.")
    return said


def _came_to(results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    whole = all(r["outcome"] == "undone" for r in results)
    # What went back, but not byte for byte, as a file damaged before may.
    said = [r["note"] for r in results if r["outcome"] == "undone" and r["note"]]
    return {
        "state": "undone" if whole else "partly undone",
        "left": _notes(results),
        **({"said": said} if said else {}),
    }


def _taken_out(
    service: ApplyService, library: int, of: int, folder: str, detail: dict[str, Any]
) -> dict[str, Any]:
    """A job's change gone from under later ones (replay.py), their records kept as each file
    was done: what the later ones wrote is known by the folder it is in now."""
    service.undo.marked(detail["results"])
    job = service.jobs.get(of)
    assert job is not None
    before = detail["before"]
    now, home = before["now"], detail["to"]
    moved: dict[int, str] = {}
    if home == detail["home"]:
        at = folder
        for number, theirs in before["later"]:
            result = service.jobs.result(number, theirs) or {}
            to = str(result.get("to") or theirs)
            new = at if to == theirs else to
            if (at, new) != (theirs, to):
                service.undo.rehoused(number, theirs, at)
                service.jobs.rehoused(number, theirs, at, new)
                service.rehoused(number, theirs, at)
                moved[number] = at
            at = new
    if now != home:
        service.jobs.follow(library, now, home, of)
    service.libraries.moved(library, now, home, detail["files"], cover_file(detail["names"]))
    for read in detail["read"]:
        service.libraries.keep(library, read["folder"], read["files"])
    there = {home, *(read["folder"] for read in detail["read"])}
    for each in service.libraries.folders(library):
        if each not in there and each.startswith((f"{now}/", f"{home}/")):
            service.libraries.left(library, each, [])
    found = service.proposals.find(library, now)
    applied = service.jobs.result(of, folder) or {}
    if found is not None:
        whole = home == detail["home"]
        same = {**found, "folder": home}
        left = _without_it(service, same, of, applied, moved=moved, rest=whole)
        seen = service.libraries.signature(library, home)
        _is_now(service, found, left, library, home, seen)
    wrote = applied.get("wrote") or []
    found_again(service.proposals.conn, library, home, {w: True for w in wrote})
    return _came_to(detail["results"])


CLEARED = (
    "its undo records were cleared in Settings → Undo meanwhile, so its files stay as they are."
)
LATER = (
    "it was changed since then. Undo what was written to it later first: its Changes, on its "
    "page in Library, list that."
)


def _first(service: ApplyService, after: Since) -> str:
    """Why an album isn't put back while what was written since stands: of another album's, which
    its own Changes don't list, by that one's name."""
    if set(after.later) - set(after.others):
        return LATER
    job, folder = after.others[-1]
    result = service.jobs.result(job, folder) or {}
    name = str(result.get("to") or folder).rpartition("/")[2]
    return (
        f"“{name}” had some of the same files since then. Undo what was written to that one first: "
        "its Changes, on its page in Library, list that."
    )


def copied_from(
    service: ApplyService, library: Mapping[str, Any], job: int, folder: str
) -> dict[str, Any]:
    """Where the originals of a copy a job made of an album are, for undoing.originals: also in
    the folder the album has now, where it got another name since."""
    number = int(library["id"])
    found = service.proposals.find(number, folder)
    known = service.libraries.folders(number)
    folders = [folder]
    if found is None and folder not in known:
        to = (service.jobs.result(job, folder) or {}).get("to")
        folders += service.proposals.copied_as(number, str(to)) if to is not None else []
    changes = ((found or {}).get("chosen") or {}).get("changes") or []
    others = [str(c["folder"]) for c in changes if c.get("folder") is not None]
    discs = service.libraries.discs(number)
    return {
        "root": library["folder"],
        "had": bool(known),
        "folder": folder,
        "folders": [f for each in folders for f in (each, *(discs.get(each) or []))] + others,
    }


def undo_hooks(service: ApplyService) -> Hooks:
    def known(job: dict[str, Any], folder: str) -> dict[str, Any] | None:
        """Why an album isn't put back, where that shows as its turn comes: something else was
        written to it while the Undo was on others, or its records were cleared."""
        of = service.jobs.get(int(job["params"]["of"]))
        if of is None:
            return None
        if not service.undo.can(of["id"], folder):
            # Put back already, but for what follows, where a stop came in between.
            done = service.undo.begun_back(of["id"], folder)
            return None if done else {"state": "not undone", "left": [CLEARED]}
        after = since(service, of, [folder])[folder]
        if after.apart and not after.half:
            return None
        return {"state": "not undone", "left": [_first(service, after)]}

    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        of = service.jobs.get(int(job["params"]["of"]))
        after = since(service, of, [folder])[folder] if of is not None else None
        if after is not None and after.passed:
            service.undo.given_to(after.passed)
        records, images = service.undo.records(job["params"]["of"], folder)
        library = service.libraries.found(job["params"]["library"])
        # As the album was written; an apply from before ph-first-release by the library's mode.
        applied = service.jobs.result(job["params"]["of"], folder) or {}
        written = applied.get("mode")
        copied = written == "copy" or bool(undoing.copies(records))
        landing = service.libraries.landing(library) if library is not None else None
        given: dict[str, Any] = {
            "records": records,
            "images": images,
            "left_empty": service.undo.left_empty(records),
            "roots": [],
        }
        if library is not None and landing is not None:
            # The folders its files are in: one that isn't there is no folder without them. All
            # that was in the folder music comes from may have gone from it.
            away = landing["id"] != library["id"] and (copied or written == "move")
            had = not away or bool(service.libraries.folders(library["id"]))
            holds = service.libraries.holds(landing["id"])  # unless it really is empty
            given["roots"] = [(library["folder"], had), (landing["folder"], holds)]
        if library is not None and any(r["action"] == "copy" for r in records):
            # Also where it only has a picture of the artist's to take away, copied with another.
            given["copied"] = copied_from(service, library, job["params"]["of"], folder)
        if library is not None and not copied and not applied.get("loose"):
            # The folder it goes back to may be another album's now.
            given.update(
                home_root=library["folder"],
                stayed=applied.get("stayed"),
                back=service.undo.back(job["params"]["of"], folder),
            )
        if library is not None and after is not None and after.later:
            later: list[dict[str, Any]] = []
            for number, home in after.later:
                theirs, more = service.undo.records(number, home)
                later += theirs
                images.update(more)
            return {
                **given,
                "later": later,
                "root": library["folder"],
                "home": _new_home(service, after, folder),
                "now": after.now,
                "before": {
                    "now": after.now,
                    "later": [write for write in after.later if write not in after.others],
                },
            }
        in_place = library is not None and (written or library["mode"]) != "copy"
        return {
            **given,
            "root": library["folder"] if library and in_place else None,
            # Where it was written to: read again where an Undo got only so far.
            "written_to": f"{landing['folder']}/{applied['to']}"
            if landing is not None and applied.get("to") is not None
            else None,
            "also": applied.get("together"),
            # Use's folders, read again once its tags are put back (decision 0079).
            "read": applied.get("read"),
            # The folders loose tracks went to (decision 0097).
            **(
                {"others": _where(service, applied["loose"]["others"])}
                if applied.get("loose")
                else {}
            ),
        }

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        if outcome != "done" or "state" in detail:
            return detail
        if detail.get("stays"):
            return {"state": "not undone", "left": [detail["stays"]]}
        library, of = job["params"]["library"], job["params"]["of"]
        # Together: a stop in between would leave the album put back and still listed as it was.
        with whole(service.proposals.conn):
            now = folder
            if "home" in detail:
                came, now = _taken_out(service, library, of, folder, detail), detail["to"]
            else:
                came = _put_back(service, job, folder, detail)
            _cover_as_it_was(service, library, now, service.jobs.result(of, folder) or {}, came)
            return came

    return Hooks(prepare=prepare, record=record, known=known)


def _cover_as_it_was(
    service: ApplyService,
    library: int,
    folder: str,
    applied: Mapping[str, Any],
    came: Mapping[str, Any],
) -> None:
    """Whose the cover is that an album has once one is undone: by the last of its covers that
    still stands, else as it was before the one undone."""
    if came["state"] != "undone" or not _wrote_cover(applied):
        return
    service.note_cover(library, folder, False)
    covers = [w for w in written_to(service, library, folder) if _wrote_cover(w.result)]
    picked = service.picked(library, folder) if covers else bool(applied.get("picked"))
    service.note_cover(library, folder, picked)


def _has_it(service: ApplyService, library: int, folder: str, at: str) -> bool:
    """Whether the library has an album that couldn't go into it already, in the folder that was
    in its way (at): the same release, whole and no worse."""
    source = service.libraries.found(library) or {}
    home = int((service.libraries.landing(source) or {}).get("id", library)) if source else library
    there = (service.libraries.album(home, at) or {}).get("files") or []
    mine = (service.libraries.album(library, folder) or {}).get("files") or []
    found = service.proposals.find(library, folder) or {}

    def named(files: Sequence[Mapping[str, Any]]) -> set[str]:
        return {str((f.get("tags") or {}).get("mb_albumid") or "") for f in files}

    release = (found.get("chosen") or {}).get("release")
    wanted = {str(release)} if release else named(mine)
    same = len(wanted) == 1 and "" not in wanted and named(there) == wanted
    return home != library and same and twice.stands_in(there, mine)


def _put_back(
    service: ApplyService, job: dict[str, Any], folder: str, detail: dict[str, Any]
) -> dict[str, Any]:
    """An album put back as its records say: the index and its proposal follow it."""
    library, of = job["params"]["library"], job["params"]["of"]
    results = detail["results"]
    service.undo.marked(results)
    came = _came_to(results)
    applied = service.jobs.result(of, folder) or {}
    moved_to = applied.get("to", folder)
    # Moved from a watched folder: back out of the library, into the watched folder.
    into = applied.get("into") if applied.get("mode") == "move" else None
    copy_in = applied.get("into") if applied.get("mode") == "copy" else None
    # Something passing kept part of it from going back: it is still the album it was written
    # as, where that part is, until the next try.
    still = any(r["outcome"] == AGAIN for r in results)
    there = detail.get("there") or {}
    if still and copy_in is not None:
        service.libraries.left(int(copy_in), moved_to, there.get("files") or [])
        return came
    if applied.get("loose"):
        _unsorted(service, library, folder, of, applied, detail, still)
        return came
    if still and (there.get("files") or (moved_to == folder and into is None)):
        for read in detail.get("read") or []:
            service.libraries.keep(library, read["folder"], read["files"])
        if "files" in detail:
            home = into if into is not None else library
            if there.get("files"):
                cover = cover_file(there["names"])
                service.libraries.moved(home, moved_to, moved_to, there["files"], cover)
            if detail["files"]:
                service.libraries.keep(library, folder, detail["files"])
            found = service.proposals.find(home, moved_to)
            if found is not None and found["detail"].get("seen"):
                seen = service.libraries.signature(home, moved_to)
                service.proposals.set_state(
                    found["id"], found["state"], {**found["detail"], "seen": seen}
                )
        return came
    if applied.get("mode") == "inplace" and applied.get("to") not in (None, folder):
        service.jobs.follow(library, str(applied["to"]), folder, job["id"])
    for read in detail.get("read") or []:
        service.libraries.keep(library, read["folder"], read["files"])
    together = service.libraries.rows(library, [moved_to]) if "also_files" in detail else []
    back_in = detail.get("back") or []
    home = into if into is not None else library
    played = service.libraries.rows(home, [moved_to]) if back_in else []
    service.libraries.in_discs(home, moved_to, folder, back_in)
    if into is not None and "files" in detail:
        service.libraries.carry(
            into, moved_to, library, folder, detail["files"], cover_file(detail["names"])
        )
    elif "files" in detail:
        service.libraries.moved(
            library, moved_to, folder, detail["files"], cover_file(detail["names"])
        )
    for read in back_in:
        at, cover = str(read["folder"]), cover_file(read["names"])
        service.libraries.moved(library, at, at, read["files"], cover, was=played)
    if back_in and not detail["files"]:
        service.libraries.left(library, folder, [])  # it only holds its discs
    if "also_files" in detail:
        # The folder it was put together into keeps its own files.
        service.libraries.parted(
            library,
            moved_to,
            detail["also_files"],
            cover_file(detail["also_names"]),
            folder,
            together,
        )
    if copy_in is not None and all(r["outcome"] == "undone" for r in results):
        # The copy is gone, and what the library knew of it; the check that follows reads
        # a copy that changed since, which stayed.
        for gone in [moved_to, *(service.libraries.discs(int(copy_in)).get(moved_to) or [])]:
            service.libraries.left(int(copy_in), gone, [])
        theirs = service.proposals.find(int(copy_in), moved_to)
        if theirs is not None:
            service.proposals.forget(theirs["id"])
    home = next((n for n in (into, copy_in) if n is not None), library)
    for went in detail.get("went") or []:
        # By the records' own paths, as an older result says nothing of a second album: listed
        # still, an empty library was taken for a disk that is away.
        place = service.trail().named(str(went["at"]))
        if place is None or place in ((library, folder), (int(home), str(moved_to))):
            continue
        service.libraries.left(*place, went["files"])
        theirs = None if went["files"] else service.proposals.find(*place)
        if theirs is not None:
            service.proposals.forget(theirs["id"])
    if detail.get("missing"):
        # Nothing was deleted: the user did, or moved it by hand.
        why = f"its copy isn’t in {moved_to} any more: it was deleted or moved since."
        came = {"state": "not undone", "left": [why, *came["left"]]}
    found = service.proposals.find(
        into if into is not None else library, moved_to if "files" in detail else folder
    )
    # Putting back a cover chosen by hand, or files put in quarantine, leaves the album's
    # proposal as it is (0064, 0105).
    params = (service.jobs.get(of) or {}).get("params") or {}
    cover_only = bool(params.get("cover_only") or params.get("quarantine"))
    if found and "identify" in (applied.get("wrote") or []) and "for_rename" in found["detail"]:
        # Use undone, nothing of what it found is left for Rename.
        found["detail"].pop("for_rename")
        service.proposals.set_state(found["id"], found["state"], found["detail"])
    if applied.get("quarantine") and applied.get("mode") == "copy":
        # Files copied into quarantine, and gone from there: they are listed again.
        for name in params["names"].get(folder) or []:
            service.libraries.ignore(library, folder, name, False)
        service.proposals.told(library)
    # An album copied since is still that copy's original, whatever else of it is undone.
    copies = applied.get("mode") == "copy"
    if found and not cover_only and found["state"] in ("applied", *WAITS):
        kept = found["detail"]
        if copies:
            kept = {k: v for k, v in kept.items() if k not in ("copied", "behind")}
        same = {**found, "library": library, "folder": folder, "detail": kept}
        read_again = "files" in detail or detail.get("read") is not None or bool(kept.get("copied"))
        seen = service.libraries.signature(library, folder) if read_again else None
        _is_now(service, found, _without_it(service, same, of, applied), library, folder, seen)
        # Sound values or lyrics it wrote are gone: offered again by the next run (rc.20
        # findings).
        wrote = {w: True for w in applied.get("wrote") or []}
        found_again(service.proposals.conn, library, folder, wrote or found["chosen"])
    elif cover_only and found and "files" in detail and found["detail"].get("seen"):
        seen = service.libraries.signature(library, folder)
        service.proposals.set_state(found["id"], found["state"], {**found["detail"], "seen": seen})
    return came


APPLY_KEY = web.AppKey("apply", ApplyService)


def queue_apply(
    service: ApplyService,
    library: dict[str, Any],
    chosen: list[dict[str, Any]],
    after: int | None = None,
    tags_only: bool = False,
    quick: bool = False,
    place: int | None = None,
    beside: bool = False,
) -> int:
    """An apply job for these albums, whole, or in brief where only their tags are written;
    after: the match whose sure albums they are;
    tags_only: Use's, which writes the release's tags only (decision 0079); quick: written
    as soon as possible, as one album's changes the user asked to write now are;
    place: the job that worked out where they go in the library their folder is kept for
    (decision 0092), which Jobs shows it with;
    beside: into a folder beside the same release, where that is there already (0108)."""
    with whole(service.proposals.conn):  # a library's thousands would hold the screens up
        for found in chosen:
            # Where the album is shown while it is written: where it was (decision 0079).
            at = service.place_of(found)
            # What is written from Identify settles what the last look-up couldn't.
            settled = {"pick_error": None, "look_failed": None} if at == "identify" else {}
            now = {**found["detail"], **settled, "was": found["state"], "at": at}
            service.proposals.set_state(found["id"], "applying", now)
    folders = [f["folder"] for f in chosen]
    if after is None:
        stands(service.proposals, service.jobs, library["id"], folders)
    what = ordered(w for f in chosen for w in written_all(f.get("chosen") or {}, tags_only))
    away = library["mode"] in ("copy", "move") and bool(library["copy_to"])
    if away and len(folders) >= MANY and (tags_only or place is not None):
        queue = service.going_queue(library, folders)
    elif tags_only or quick:
        queue = service.write_queue(library, folders)
    else:
        queue = str(library["id"])
    return service.jobs.add(
        queue,
        "apply",
        folders,
        {
            "library": library["id"],
            "albums": len(chosen),
            # What it writes, which names the job wherever it shows (rc.21 findings).
            "what": what,
            # A watched folder's albums move into its library as they are written.
            **({"moves": True} if library["mode"] == "move" and library["copy_to"] else {}),
            **({"copies": True} if library["mode"] == "copy" and library["copy_to"] else {}),
            **({"place": library["mode"], "group": place} if place is not None else {}),
            **({"after": after} if after is not None else {}),
            **({"beside": True} if beside else {}),
            **({"tags_only": True} if tags_only else {}),
        },
    )


def write_waiting(service: ApplyService) -> Callable[[int, list[dict[str, Any]]], None]:
    """What an action found before decision 0107, waiting for a second go-ahead: written."""

    def write(library: int, waiting: list[dict[str, Any]]) -> None:
        if (home := service.libraries.found(library)) is not None:
            job = queue_apply(service, home, waiting)
            named = (service.jobs.get(job) or {}).get("name") or {"act": "Write", "what": "changes"}
            log.info("Job %d: %s, found before", job, said(named), extra={"job": job})

    return write


def undone_at(
    service: ApplyService,
) -> Callable[[dict[str, Any], str], list[tuple[str, str]]]:
    """The folders an album is in as an undo comes to it, by library: where what is undone put
    it, and what was written to it later moved it on to; and the one it goes back to."""

    def at(job: dict[str, Any], folder: str) -> list[tuple[str, str]]:
        here = [(str(job["library"]).split(":")[0], folder)]
        of = service.jobs.get(int(job["params"]["of"])) if job["kind"] == "undo" else None
        return here if of is None else since(service, of, [folder])[folder].places

    return at


def tidied(service: ApplyService) -> Callable[[Scheduler, dict[str, Any]], None]:
    """Told of each job that ended: what was put back is forgotten then, once for all its
    albums, and off the service's loop. After each album, all the records were read through
    (the review of release candidate 31)."""
    under_way: set[asyncio.Task[None]] = set()

    def finished(_scheduler: Scheduler, job: dict[str, Any]) -> None:
        if not service.undo.untidy or job["kind"] not in ("undo", "delete-copies"):
            return
        task = asyncio.create_task(asyncio.to_thread(service.undo.prune, service.undoing()))
        under_way.add(task)
        task.add_done_callback(under_way.discard)

    return finished


def _queue_apply(
    request: web.Request,
    service: ApplyService,
    library: dict[str, Any],
    chosen: list[dict[str, Any]],
) -> web.Response:
    if not chosen:
        return refuse("nothing", _nothing(service, library), 409)
    job = queue_apply(service, library, chosen)
    service.poke(request)
    return web.json_response({"job": service.jobs.get(job)}, status=202)


def _nothing(service: ApplyService, library: dict[str, Any]) -> str:
    """Why there is nothing to apply: nothing chosen waits in the preview, or what did is
    being applied already."""
    applying = service.proposals.counts(library["id"])[0].get("applying", 0)
    if applying:
        return (
            f"{applying} {'album is' if applying == 1 else 'albums are'} being applied already: "
            "see Jobs. Nothing else chosen waits to be written."
        )
    return "nothing chosen waits to be written. Reload the page: it may have changed."


def _changed(found: Mapping[str, Any]) -> bool:
    """Whether a folder's files changed since it was identified, so that Use all leaves it to
    be identified again; not one that was used already, and couldn't be written."""
    return bool(found["detail"].get("changed")) and not is_stuck(found)


def apply_sure(service: ApplyService) -> Callable[[Scheduler, dict[str, Any]], None]:
    """Told of each finished job: a match started with sure matches set to be applied
    (decision 0041) has the albums it chose without asking applied at once, in the same
    library's queue. Albums picked in review or edited by hand wait in the preview."""

    def finished(scheduler: Scheduler, job: dict[str, Any]) -> None:
        if job["kind"] != "match" or not job["params"].get("apply"):
            return
        library = service.libraries.found(int(job["params"]["library"]))
        if library is None:
            return
        # Those it was sure of itself: not one it failed for, whose release from before stays,
        # nor one the user used and took back meanwhile.
        matched = {
            u["subject"]
            for u in service.jobs.results(int(job["id"]))
            if (u["result"] or {}).get("state") == "sure"
        }
        chosen = [
            {**b, "library": library["id"]}
            for b in service.proposals.briefs(library["id"], ("sure",))
            if b["folder"] in matched and b["brief"].get("release") and not _changed(b)
        ]
        if chosen := service.free(library["id"], chosen):
            # As Use does: the release's tags only (decision 0079).
            queue_apply(service, library, chosen, after=int(job["id"]), tags_only=True)
            scheduler.poke()

    return finished


def use_picked(service: ApplyService) -> Callable[[Scheduler, dict[str, Any]], None]:
    """Told of each finished job: a release picked for Use (decision 0079) is written as
    soon as its pick ends, its tags only."""

    def finished(scheduler: Scheduler, job: dict[str, Any]) -> None:
        if job["kind"] != "pick" or not job["params"].get("use"):
            return
        library = service.libraries.found(int(job["params"]["library"]))
        if library is None:
            return
        picked = [
            found
            for unit in service.jobs.results(int(job["id"]))
            if (found := service.proposals.find(library["id"], unit["subject"]))
            and found["state"] == "picked"
        ]
        if picked := service.free(library["id"], picked):
            queue_apply(service, library, picked, tags_only=True)
            scheduler.poke()

    return finished


def edits_written(service: ApplyService) -> Callable[[Scheduler, dict[str, Any]], None]:
    """Told of each finished job: an edit asked to be written at once (decision 0079: one
    album, edited in Identify or Library) is written as soon as it is worked out."""

    def finished(scheduler: Scheduler, job: dict[str, Any]) -> None:
        if job["kind"] != "edit" or not job["params"].get("write"):
            return
        library = service.libraries.found(int(job["params"]["library"]))
        if library is None:
            return
        edited = [
            found
            for unit in service.jobs.results(int(job["id"]))
            if (found := service.proposals.find(library["id"], unit["subject"]))
            and found["state"] == "edited"
        ]
        if edited:
            place = int(job["id"]) if job["params"].get("place") else None
            beside = bool(job["params"].get("beside"))
            queue_apply(service, library, edited, quick=place is None, place=place, beside=beside)
            scheduler.poke()

    return finished


async def apply_preview(request: web.Request) -> web.Response:
    """Apply the albums ticked in the preview, or every album in it."""
    service = request.app[APPLY_KEY]
    body = await read_json(request, {"proposals": list}, optional=("proposals",))
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    wanted = body.get("proposals")
    chosen = [
        p
        for p in service.proposals.all(library["id"], PREVIEWED)
        if p["chosen"] and (wanted is None or p["id"] in wanted)
    ]
    return _queue_apply(request, service, library, chosen)


async def apply_one(request: web.Request) -> web.Response:
    service = request.app[APPLY_KEY]
    await read_json(request, {})
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    if found["state"] not in PREVIEWED or not found["chosen"]:
        return refuse("state", album_is(found["state"]), 409, state=found["state"])
    library = service.libraries.found(found["library"])
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    # One album's changes, shown in its sheet and written when the user said (0079).
    body_quick = request.query.get("now") == "1"
    if body_quick:
        job = queue_apply(service, library, [found], quick=True)
        service.poke(request)
        return web.json_response({"job": service.jobs.get(job)}, status=202)
    return _queue_apply(request, service, library, [found])


CHOOSE = "choose first what happens to the two copies."


async def _away(service: ApplyService, library: dict[str, Any]) -> str | None:
    """Why an album used now can't go where it is to go, moved or copied, if it can't."""
    if library["mode"] == "inplace" or not library["copy_to"]:
        return None
    return await asyncio.to_thread(service.libraries.why_not_into, library)


async def drop_edit(request: web.Request) -> web.Response:
    """An edit that couldn't be written, given up: the album waits as it did before it."""
    service = request.app[APPLY_KEY]
    await read_json(request, {})
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    if found["state"] != "edited" or not found["detail"].get("apply_error"):
        return refuse("state", album_is(found["state"]), 409, state=found["state"])
    said = ("apply_error", "apply_code", "apply_at")
    detail = {k: v for k, v in found["detail"].items() if k not in said}
    restore(service.proposals, {**found, "detail": detail}, None)
    found_again(service.proposals.conn, found["library"], found["folder"], found["chosen"])
    return web.json_response({"proposal": service.proposals.get(found["id"])})


async def use_release(request: web.Request) -> web.Response:
    """Use (decision 0079): the release an album in Identify is identified as, or another of
    its candidates or a pasted link, its tags written into the files at once."""
    service = request.app[APPLY_KEY]
    body = await read_json(
        request,
        {"release": str, "part": int, "pairs": dict, "said": dict},
        optional=("release", "part", "pairs", "said"),
    )
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    library = service.libraries.found(found["library"])
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if found["state"] in ("working", "editing", "applying"):
        return refuse("state", album_is(found["state"]), 409, state=found["state"])
    if service.place_of(found) != "identify":
        return refuse("state", "that album is in Library already. Reload the page.", 409)
    if why := await _away(service, library):
        return refuse("away", why, 409)
    if request.app[MATCH_KEY].is_loose(found):
        return refuse("loose", LOOSE, 409)
    if not await asyncio.to_thread(service.free, library["id"], [found]):
        return refuse("damaged", HELD, 409)
    part = body.get("part") or 0
    parts = (found["chosen"] or {}).get("parts") or []
    if part and part >= len(parts):
        return refuse("part", UNEXPECTED, 422)
    in_use = parts[part]["release"] if parts else (found["chosen"] or {}).get("release")
    candidates = parts[part]["candidates"] if part else found["candidates"]
    release = release_id(body["release"], candidates) if "release" in body else in_use
    if (found["detail"].get("pair") or {}).get("how") == "wait" and release == in_use:
        # Written, it would wait for the choice all the same: it said "Started" and did nothing.
        return refuse("choose", CHOOSE, 409)
    if "release" in body:
        if release is None:
            return not_a_release(body["release"])
        chosen = by_hand(body)
        if isinstance(chosen, str):
            return refuse("pairs", chosen, 422)
        if release != in_use or found["state"] not in USABLE or chosen.get("pairs"):
            # Another release than the one in use, or its files on other tracks: looked up
            # first, then written.
            matches = request.app[MATCH_KEY]
            return queue_pick(request, matches, found, release, part, use=True, by_hand=chosen)
    if found["state"] not in USABLE or not found["chosen"] or not in_use:
        return refuse("nothing", "that album has no release to use yet. Pick one first.", 409)
    job = queue_apply(service, library, [found], tags_only=True)
    service.poke(request)
    return web.json_response({"job": service.jobs.get(job)}, status=202)


async def use_many(request: web.Request) -> web.Response:
    """Use the releases of several albums in Identify at once (decision 0079): those sure
    of their release, or with one picked; the others are left as they are. One whose files
    changed since it was identified is left out, and counted (left_out)."""
    service = request.app[APPLY_KEY]
    body = await read_json(request, {"proposals": list, "beside": bool}, optional=("beside",))
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    wanted = {p for p in body["proposals"] if isinstance(p, int)}
    # None is read whole: their tags are all that is written, and there can be thousands.
    usable = [
        found
        for b in service.proposals.briefs(library["id"], USABLE)
        if b["id"] in wanted
        and b["brief"].get("release")
        and service.place_of(found := {**b, "library": library["id"]}) == "identify"
    ]
    chosen = [found for found in usable if not _changed(found)]
    # The damaged ones stay that are set aside, or that wait for a choice (decision 0127).
    free = await asyncio.to_thread(service.free, library["id"], chosen)
    if chosen and not free:
        return refuse(
            "damaged",
            "those albums are damaged, and are set aside or wait for your choice under Damaged, "
            "in Identify. Choose Copy anyway there for them to go.",
            409,
        )
    held, chosen = len(chosen) - len(free), free
    if usable and not chosen:
        return refuse(
            "changed",
            "their files changed since they were identified. Identify them again first.",
            409,
        )
    if not chosen and any(
        b["id"] in wanted and (b["detail"].get("pair") or {}).get("how") == "wait"
        for b in service.proposals.briefs(library["id"], ("review",))
    ):
        return refuse("choose", CHOOSE, 409)
    if not chosen:
        return refuse(
            "nothing", "none of those albums has a release to use now. Reload the page.", 409
        )
    if why := await _away(service, library):
        return refuse("away", why, 409)
    beside = bool(body.get("beside"))
    job = queue_apply(service, library, chosen, tags_only=True, beside=beside)
    service.poke(request)
    left_out = len(usable) - len(chosen) - held
    return web.json_response(
        {
            "job": service.jobs.get(job),
            "albums": len(chosen),
            "left_out": left_out,
            "held": held,
        },
        status=202,
    )


async def add_to_library(request: web.Request) -> web.Response:
    """An album edited by hand, with no release, added to Library (decision 0079)."""
    service = request.app[APPLY_KEY]
    await read_json(request, {})
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    if found["state"] != "applied" or service.place_of(found) != "identify":
        return refuse(
            "state", "only an album edited by hand waits to be added. Reload the page.", 409
        )
    service.proposals.set_state(found["id"], "applied", {**found["detail"], "added": True})
    stands(service.proposals, service.jobs, int(found["library"]), [found["folder"]])
    return web.json_response({"proposal": service.proposals.get(found["id"])})


def _wrote_to(service: ApplyService, of: dict[str, Any], folders: list[str]) -> list[str]:
    """What an apply wrote to these of its albums, which names the undo: one album undone
    alone may have had less written than the others. Results that don't say, the job does."""
    named = set(folders)
    found: set[str] = set()
    for unit in service.jobs.results(of["id"]):
        if unit["subject"] in named:
            result = unit["result"] or {}
            if result.get("mode") == "copy":
                # Whatever it was written with: the copy is deleted.
                found.add("copy")
                continue
            found.update(result.get("wrote") or ([result["what"]] if result.get("what") else []))
    return ordered(found) if found else service.jobs.writes(of)


async def undo_job(request: web.Request) -> web.Response:
    """Put back what an apply job changed: every album, or the one named."""
    service = request.app[APPLY_KEY]
    body = await read_json(request, {"folder": str}, optional=("folder",))
    of = service.jobs.get(int(request.match_info["job"]))
    if of is None or of["kind"] != "apply":
        return refuse("not found", NO_JOB, 404)
    return await put_back(request, of, body.get("folder"))


async def put_back(
    request: web.Request, of: dict[str, Any], folder: str | None = None
) -> web.Response:
    """What an apply job changed put back by a job of its own, or why it can't be."""
    service = request.app[APPLY_KEY]
    if of["state"] in ("queued", "running", "paused"):
        return refuse(
            "running", "that apply hasn’t finished yet. Put it back once it has finished.", 409
        )
    folders = service.undo.folders(of["id"])
    if folder is not None:
        folders = [f for f in folders if f == folder]
    if not folders:
        one = folder is not None
        return refuse(
            "nothing",
            (
                "that album was put back already, or its undo record was cleared in "
                "Settings → Undo."
                if one
                else "nothing from that apply can be put back: it was put back already, or "
                "its undo records were cleared in Settings → Undo."
            ),
            409,
        )

    def looked_at() -> tuple[dict[str, str], str]:
        """Those written to since, and what is to go first; and why the only copy of one album
        isn't deleted."""
        later: dict[str, str] = {}
        # Of one album alone, another of the same run may have been written on top of it.
        if folder is not None or service.undo.written_since(of["id"]):
            after = since(service, of, folders)
            later = {f: _first(service, after[f]) for f in folders if not after[f].apart}
        why = ""
        if folder is not None and not later:
            # Looked at whole as its turn comes; here only as far as a click can wait for.
            records = service.undo.records(of["id"], folders[0])[0]
            library = service.libraries.found(int(of["params"]["library"]))
            if library is not None and undoing.copies(records):
                why = undoing.only_copy(
                    records, copied_from(service, library, of["id"], folders[0])
                )
        return later, why

    later, why = await asyncio.to_thread(looked_at)
    folders = [f for f in folders if f not in later]
    if not folders:
        return refuse("later", next(iter(later.values())), 409)
    if why:
        return refuse("original", why, 409)
    params = {
        "library": of["params"]["library"],
        "of": of["id"],
        "albums": len(folders),
        "what": _wrote_to(service, of, folders),
        **({"cover_only": True} if of["params"].get("cover_only") else {}),
        **({"quarantine": True} if of["params"].get("quarantine") else {}),
    }
    # An action's queue is its own runs'; its Undo is what the user waits for.
    queue = f"{of['params']['library']}:you" if of["params"].get("find") else of["library"]
    job = service.jobs.add(queue, "undo", folders, params)
    service.poke(request)
    # later: albums changed since, left as they are until that is undone.
    return web.json_response({"job": service.jobs.get(job), "later": len(later)}, status=202)


async def undo_space(request: web.Request) -> web.Response:
    service = request.app[APPLY_KEY]

    def held() -> dict[str, Any]:
        jobs: dict[str, dict[str, int]] = {}
        for library in service.libraries.all(counts=False):
            jobs.update({str(k): v for k, v in service.undo.jobs(library["id"]).items()})
        return {**service.undo.space(), "jobs": jobs}

    # Its images change with its records alone.
    return await worked_out(request, held, lasting=True)


async def clear_undo(request: web.Request) -> web.Response:
    """Clear the undo records. Records of a job still running stay, and so do uploaded
    covers an album in the preview still needs."""
    service = request.app[APPLY_KEY]
    # First of all: what is written from here on stays.
    last = service.undo.newest()
    await read_json(request, {})
    # In a thread: thousands of records take a while, and the pages wait for none of them.
    await asyncio.to_thread(lambda: service.undo.clear(service.busy(), last))
    covers = service.proposals.uploads()
    kept = set().union(*(covers.get(state, set()) for state in (*IN_PREVIEW, "applying")))
    prune_uploads(request.app[UPLOADS_KEY], kept)
    return web.json_response(await asyncio.to_thread(service.undo.space))


def add_routes(app: web.Application) -> None:
    app.router.add_post(r"/api/libraries/{id:\d+}/apply", apply_preview)
    app.router.add_post(r"/api/proposals/{pid:\d+}/apply", apply_one)
    app.router.add_post(r"/api/proposals/{pid:\d+}/drop", drop_edit)
    app.router.add_post(r"/api/proposals/{pid:\d+}/use", use_release)
    app.router.add_post(r"/api/libraries/{id:\d+}/use", use_many)
    app.router.add_post(r"/api/proposals/{pid:\d+}/add", add_to_library)
    app.router.add_post(r"/api/jobs/{job:\d+}/undo", undo_job)
    app.router.add_get(r"/api/libraries/{id:\d+}/album/changes", album_changes)
    app.router.add_get("/api/undo", undo_space)
    app.router.add_post("/api/undo/clear", clear_undo)
