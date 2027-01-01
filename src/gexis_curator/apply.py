# SPDX-License-Identifier: GPL-3.0-or-later
"""Applying the preview and undoing it, the service's side (Phase 6; M2, M3).

Apply and undo are jobs in the library's own queue, one album per unit, so they never
run beside a match of the same library. The undo record is the UndoStore's; workers hand
records over through the slot socket ('undo.keep', 'undo.written') before each change.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import time
from collections import OrderedDict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import cache, partial
from itertools import islice, takewhile
from pathlib import Path
from typing import Any

from aiohttp import web

from . import beside, fresh, job_names, laid, standing, trail, twice, undoing
from .alone import aalone, alone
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
from .came import DAMAGED, GONE, HAVE, NAMES, TRACKLESS, compared, folder_of, told
from .came import faults as faults_after
from .damage import HELD, Marks
from .db import at_once, whole
from .editing import UPLOADS_KEY, left_by_use, prune_uploads, restore, stays_named
from .finding import by_hand
from .job_names import ordered, said
from .jobs import MANY, SCHEDULER_KEY, Hooks, Jobs, Scheduler, Step, disk_said, plain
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
    twins,
    unseen_in,
)
from .trail import After, Part, Trail, Write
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


# The later writes a question named, of each folder asked about (Before.name).
Names = Mapping[str, Sequence[Sequence[Any]]]
# How many questions are remembered.
ASKED = 20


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
    # The files the curator wrote into an artist's folder of a library (by the folder, from its
    # root), each as written, for an Undo that takes the folder away. Set the same way.
    curators: Callable[[int, str], list[dict[str, str]]] = field(default=lambda _l, _f: [])
    curators_gone: Callable[[int, str, bool], None] = field(default=lambda _l, _f, _d: None)
    # Whether the curator's records list a file of an artist's as written (by library and name).
    listed: Callable[[int, str], bool] = field(default=lambda _l, _n: True)
    # One at a time begins the Undos that were kept for a job (undo_asked).
    asking: asyncio.Lock = field(default_factory=asyncio.Lock)
    # What the last questions before an Undo said, by what was asked and the last record there
    # was then (question): nothing else is undone with it.
    told: OrderedDict[tuple[Any, ...], Along] = field(default_factory=OrderedDict)
    # The last record there was at each question since the service was started, remembered or not.
    said_then: set[int] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.jobs.undone_first = self.under_an_undo

    def free(self, library: int, chosen: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Those of these albums that aren't held back as damaged."""
        whole = self.marks(library).whole
        return [found for found in chosen if found["folder"] not in whole]

    def busy(self) -> set[int]:
        """The jobs whose records are needed: those that write, or are to; and those an Undo
        that isn't done yet is of, with what was written on top of them since."""
        needed: set[int] = set()
        for number, kind, params in self.jobs.conn.execute(
            "SELECT id, kind, params FROM jobs WHERE (state IN ('queued', 'running', 'paused')"
            " OR json_type(params, '$.undo_asked') IS NOT NULL) AND kind IN ('apply', 'undo')"
        ).fetchall():
            needed.add(int(number))
            given = json.loads(params)
            asked = given.get("undo_asked") or {}
            for one in (asked, *(asked.get("items") or ())):
                # An Undo kept for it: what was named then is to go with it.
                for named in ((one.get("along") or {}).get("named") or {}).values():
                    needed.update(int(job) for job, *_ in named)
            of = self.jobs.get(int(given["of"])) if kind == "undo" else None
            if of is None:
                continue
            left = [folder for _, folder in self.jobs.left_to_do(int(number))]
            needed.add(int(of["id"]))
            only, along = part_of(given), given.get("along")
            with at_once(self.proposals.conn):
                way = _Way.of(self, len(left))
                for folder in left:
                    needed.update(job for job, _ in way.since(of, folder, only).later)
                    if along is not None:
                        needed.update(b.write.job for b in way.first(of, folder, only))
        return needed | self.jobs.undoing_first()

    def undoing(self) -> set[int]:
        """The jobs an Undo is under way of, and those whose writes it undoes with that."""
        rows = self.jobs.conn.execute(
            "SELECT json_extract(params, '$.of') FROM jobs WHERE kind = 'undo'"
            " AND state IN ('queued', 'running', 'paused')"
        ).fetchall()
        return {int(row[0]) for row in rows} | self.jobs.undoing_first()

    def under_an_undo(
        self,
        library: int,
        queue: str,
        on: Mapping[tuple[str, str], int],
        folders: Collection[str],
    ) -> set[str]:
        """Which of these albums an Undo that undoes what came later too comes to before a job
        that is added to this queue now: one that goes before it there, by the writes the album
        went through; or one that is on it (on: by library and folder)."""
        waits = dict[tuple[int, str], int]()
        jobs = set[int]()
        for job, of, subject, before in self.jobs.conn.execute(
            "SELECT j.id, json_extract(j.params, '$.of'), u.subject, j.library = ? FROM jobs j"
            " JOIN units u ON u.job_id = j.id WHERE j.kind = 'undo' AND u.state = 'pending' AND"
            " j.state IN ('queued', 'running', 'paused')"
            " AND json_extract(j.params, '$.along') IS NOT NULL",
            (queue,),
        ).fetchall():
            jobs.add(int(job))
            if before:
                waits[(int(of), str(subject))] = int(job)
        out = {f for f in folders if on.get((str(library), f)) in jobs}
        if waits:
            with at_once(self.proposals.conn):
                each = self.trail()
                out |= {
                    f
                    for f in folders
                    if any(k in waits for k in _keys(written_to(self, library, f, each)))
                }
        return out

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


def _keys(writes: Iterable[Write]) -> list[tuple[int, str]]:
    return [(write.job, write.folder) for write in writes]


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
    return disk_said(str(detail)) or (str(detail), "other")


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


def _with_others(
    service: ApplyService, library: int, chosen: Mapping[str, Any]
) -> set[tuple[str, str]]:
    """The album's tracks that lie in other albums' folders (decision 0078) and went into the
    library with those since it was identified, or are on their way: each goes once. None where
    that would leave nothing of the album."""
    changes = chosen.get("changes") or ()
    far = [(str(c["folder"]), str(c["file"])) for c in changes if "folder" in c]
    out: set[tuple[str, str]] = set()
    for home in {folder for folder, _ in far}:
        other = service.proposals.find(library, home)
        detail = (other or {}).get("detail") or {}
        if other is None:
            continue
        if "done" in detail or "asked" in detail:  # a mixed folder's songs, each its own
            went = {*(detail.get("done") or {})}
            went |= {f for fs in (detail.get("asked") or {}).values() for f in fs}
        elif detail.get("copied") or other["state"] == "applying":
            theirs = (other["chosen"] or {}).get("changes") or ()
            went = {str(c["file"]) for c in theirs if "folder" not in c}
        else:
            continue
        out |= {(at, name) for at, name in far if at == home and name in went}
    return out if len(out) < len(changes) else set()


def _without(chosen: Mapping[str, Any], names: Collection[str]) -> dict[str, Any]:
    """What was chosen for an album, less its damaged files that are set aside; not a file of
    the same name that comes from another folder."""
    its = [c for c in chosen["changes"] if "folder" in c or c["file"] not in names]
    out = {**chosen, "changes": its}
    if loose := chosen.get("loose"):
        parts = [{**p, "files": [f for f in p["files"] if f not in names]} for p in loose["parts"]]
        out["loose"] = {**loose, "parts": [p for p in parts if p["files"]]}
    return out


def _moved(how: str, wrote: list[str]) -> list[str]:
    """An album taken into another library by moving it is called a move in its Changes,
    whatever else was written with it (its new names are part of the move)."""
    if how != "move" or wrote[0] in ("sort", "move"):
        return wrote
    return ["move", *(w for w in wrote if w not in ("rename", "identify", "changes"))]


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


def written_to(
    service: ApplyService, library: int, folder: str, each: Trail | None = None
) -> list[Write]:
    """What was written to an album that can still be undone, newest first: to its files,
    wherever they were then, or to its folder while it was in it (trail.py). An album of disc
    folders is known by the folder holding them."""
    pieces = service.libraries.discs(library).get(folder) or []
    return (each or service.trail()).written(library, [folder, *pieces])


def album_part(
    service: ApplyService,
    of: Mapping[str, Any],
    unit: str,
    library: int,
    folder: str,
    each: Trail | None = None,
) -> Part:
    """The records of one album, of what a job wrote to a folder that several albums came out
    of: those of its own files, the folders the job made on the way to it, and the artist's
    files copied with it (they stay while another album of the artist's is there). A part
    without records: nothing of the job is in that album any more."""
    home = (library, folder)
    number = int(of["id"])
    shown = written_to(service, library, folder, each)
    write = next((w for w in shown if (w.job, w.folder) == (number, unit)), None)
    open_ = service.undo.outline(number, unit)
    held = {int(r["id"]) for r in open_}
    own = frozenset(write.mine & held) if write is not None else frozenset()
    if not own:
        return Part(home, frozenset(), frozenset())
    last = [str(r["after"] or r["before"]) for r in open_ if r["id"] in own]
    first = [str(r["before"] or r["after"]) for r in open_ if r["id"] in own]
    records = set(own)
    for r in open_:
        if r["id"] in own:
            continue
        before, after = r["before"], r["after"]
        if r["action"] == "folder":
            # Made on the way to it; or one the job emptied, its files from here (not one
            # that only had other capitals).
            at = str(after or before)
            using = first if after is None and before else last
            if any(path.startswith(f"{at}/") for path in using):
                records.add(int(r["id"]))
        elif (
            r["artist"]
            and after
            and any(path.startswith(f"{os.path.dirname(after)}/") for path in last)
        ):
            records.add(int(r["id"]))
    return Part(home, frozenset(records), own)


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
        # Of a write that took several albums out of one folder, what is this album's: Undo
        # takes that back alone.
        # The mixed folder's own Changes are of all it still has of that write, as its Undo takes
        # them all: no album's, so nothing in them is shared or sorted out of anywhere.
        itself = bool(result.get("loose")) and (write.library, write.folder) == (library, folder)
        shared = (
            bool(result.get("loose"))
            and not itself
            and any(r.carries and r.id not in write.mine for r in write.rows)
        )
        only = write.mine if shared else None
        if here := sum(1 for r in write.rows if r.carries and (only is None or r.id in only)):
            entry["here"] = here
        if shared:
            entry["shared"] = True
        if result.get("loose") and not itself:
            # Out of a mixed folder: its Undo names the album, though it is the last of them.
            entry["sorted"] = True
        if entry["what"] in ("copy", "move", "sort") or write.copies:
            entry["from"] = at
        if write.copies and not result.get("quarantine"):
            # Undone, files are deleted: always called a copy, whatever it was written with.
            entry |= {"what": "copy", "wrote": ["copy"]}
            entry["copy"] = {
                "files": service.undo.copied(write.job, write.folder, only),
                "from": at,
            }
        elif write.copies:  # out of a folder the curator doesn't change
            entry["aside"] = {
                "files": service.undo.copied(write.job, write.folder, only),
                "from": at,
            }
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


def part_of(params: Mapping[str, Any]) -> Part | None:
    """The one album of a job's albums that an Undo is of, by its parameters; None where it is
    of the whole job."""
    album = params.get("album")
    if not album:
        return None
    return Part(
        (int(album["library"]), str(album["folder"])),
        frozenset(album["records"]),
        frozenset(album["own"]),
    )


def since(
    service: ApplyService,
    of: Mapping[str, Any],
    folders: Sequence[str],
    only: Part | None = None,
    along: bool = False,
) -> dict[str, Since]:
    """What was written to each of these albums since a job wrote to it, followed through
    every place its files had. only: one album of the job's, and what was written to it. along:
    for an Undo that what came later goes with."""
    with at_once(service.proposals.conn):
        way = _Way.of(service, len(folders), along)
        return {folder: way.since(of, folder, only) for folder in folders}


@dataclass(frozen=True)
class Before:
    """A later write that is to be undone before an earlier one can be; of one that took several
    albums out of a folder, the part that is of this album alone."""

    write: Write
    part: Part | None = None
    alone: bool = False  # whether it was to that album and no other (_Way._only_ours)

    @property
    def key(self) -> tuple[int, str]:
        return self.write.job, self.write.folder

    @property
    def name(self) -> list[Any]:
        """What tells it from others: its job, its folder, and which records it is, where that
        isn't all of them."""
        own = sorted(self.part.own) if self.part is not None else None
        return [self.write.job, self.write.folder, own]

    def is_of(self, write: Mapping[str, Any]) -> bool:
        """Whether it is this write, or what is left of it, by what a step keeps of one."""
        own = (write.get("album") or {}).get("own")
        mine = self.part.own if self.part is not None else None
        apart = own is not None and mine is not None and not mine & set(own)
        return self._is(write["job"], write["folder"]) and not apart

    def _is(self, job: int, folder: str) -> bool:
        """Whether that is this write, by the folder its album had then (Jobs.rehoused)."""
        called = (self.write.folder, *(self.write.result.get("was") or ()))
        return job == self.write.job and folder in called

    def is_in(self, named: Iterable[Sequence[Any]]) -> bool:
        """Whether it is one of these, or a part of one (name)."""
        mine = self.part.own if self.part is not None else None
        return any(
            self._is(job, folder) and (own is None or (mine is not None and mine <= set(own)))
            for job, folder, own in named
        )


@dataclass(frozen=True)
class Along:
    """What the user was told would be undone with an album, as an Undo was asked about: the last
    undo record there was then, and the later writes named, by the folder asked about; and which
    albums were said to stay, with why: of those, no later write was named. units: those of the
    job they were asked about by."""

    seen: int
    named: Names
    stays: Mapping[str, str] = field(default_factory=dict)
    units: Mapping[str, int] = field(default_factory=dict)

    def allows(self, service: ApplyService, folder: str, before: Before) -> bool:
        """Whether a later write may go with the album: named, and not written to again since."""
        named = before.is_in(self.named.get(folder) or ())
        return named and not _wrote_again(service, before, self.seen)

    def kept(self) -> dict[str, Any]:
        named = {k: list(v) for k, v in self.named.items()}
        stays, units = dict(self.stays), dict(self.units)
        return {"seen": self.seen, "named": named, "stays": stays, "units": units}

    @classmethod
    def of(cls, kept: Mapping[str, Any]) -> Along:
        units = dict(kept.get("units") or {})
        return cls(int(kept["seen"]), dict(kept["named"]), dict(kept["stays"]), units)

    def now(self, called: Mapping[str, str]) -> Along:
        """The same of the folders these albums have now (Jobs.now_called)."""

        def each[T](kept: Mapping[str, T]) -> dict[str, T]:
            return {called.get(f, f): of for f, of in kept.items()}

        return Along(self.seen, each(self.named), each(self.stays), each(self.units))


def _wrote_again(service: ApplyService, before: Before, seen: int) -> bool:
    """Whether a later write has records since (seen) that it wrote itself: another Undo, in
    between, may have given it some (UndoStore.stood)."""
    since = [r.id for r in before.write.rows if r.id > seen]
    return bool(since) and not service.undo.stood(since)


class _Way:
    """What was written to albums since a job wrote to them, weighed for its Undo: whether the
    job's change can be taken from under that (replay.py), and what of it has to be undone first
    where it can't. Of one reading of the records, whose moment the caller holds (db.at_once)."""

    def __init__(self, service: ApplyService, each: Trail) -> None:
        self.service, self.each = service, each
        self._after: dict[tuple[int, str, Part | None], After] = {}
        self._itself: dict[tuple[int, str], bool] = {}
        self._jobs: dict[int, dict[str, Any] | None] = {}
        self._kept_for: dict[int, int | None] = {}
        self._used: dict[tuple[int, str], bool] = {}

    @classmethod
    def of(cls, service: ApplyService, albums: int, along: bool = True) -> _Way:
        each = service.trail()
        each.parts = along
        if albums > MANY:
            each.ahead()
        return cls(service, each)

    def job(self, number: int) -> dict[str, Any] | None:
        if number not in self._jobs:
            self._jobs[number] = self.service.jobs.get(number)
        return self._jobs[number]

    def after(self, of: Mapping[str, Any], folder: str, only: Part | None) -> After:
        key = (int(of["id"]), folder, only)
        if key not in self._after:
            self._after[key] = self.each.after(*key)
        return self._after[key]

    def _by_itself(self, job: int, folder: str) -> bool:
        if (job, folder) not in self._itself:
            self._itself[(job, folder)] = _by_itself(self.service, job, folder)
        return self._itself[(job, folder)]

    def source_for(self, library: int) -> int | None:
        """The library a folder's music is for, if it is for one."""
        if library not in self._kept_for:
            found = self.service.libraries.found(library) or {}
            self._kept_for[library] = found.get("source_for")
        return self._kept_for[library]

    def now(self, of: Mapping[str, Any], folder: str, at: tuple[int, str]) -> tuple[int, str]:
        """The folder an album has now that a job left in one (at), by what was written since."""
        for write in self.after(of, folder, None).writes:
            if (write.library, write.folder) == at and write.result.get("mode") == "inplace":
                at = (write.library, str(write.result.get("to") or write.folder))
        return at

    def held(self, before: Before) -> list[tuple[str, str]]:
        """Every folder the Undo of a later write works in, by library."""
        write, theirs = before.write, self.job(before.write.job)
        homes = set[tuple[int, str]]()
        if theirs is not None and not before.alone:
            homes = self.after(theirs, write.folder, None).homes
        here = {(write.library, write.folder), *self.each.where(write), *homes}
        return [(str(library), folder) for library, folder in here]

    def _weighed(
        self,
        of: Mapping[str, Any],
        folder: str,
        only: Part | None,
        writes: Sequence[Write],
    ) -> tuple[bool, bool, dict[int, tuple[int, str]] | None]:
        """Whether a job's change can be taken from under these later writes; whether one of them
        or it is half made; and, where they are another album's alone that took something along,
        what goes to those (Trail.passed)."""
        number, own = int(of["id"]), int(of["params"]["library"])
        after = self.after(of, folder, only)
        if (number, folder) not in self._used:
            result = self.service.jobs.result(number, folder) or {}
            # Taking back the release an album was identified by is more than its tags.
            self._used[(number, folder)] = "identify" in (result.get("wrote") or [])
        apart = not writes or (
            all(w.library == own and self._by_itself(w.job, w.folder) for w in writes)
            and not self._used[(number, folder)]
            and not after.crossed
            and self._by_itself(number, folder)
        )
        half = after.begun or any(r.open for w in writes for r in w.rows)
        passed = None
        if writes and not apart and not half and only is None and not any(w.own for w in writes):
            passed = self.each.passed(number, folder, [(w.job, w.folder) for w in writes])
        return apart, half, passed

    def since(self, of: Mapping[str, Any], folder: str, only: Part | None) -> Since:
        number, own = int(of["id"]), int(of["params"]["library"])
        result = self.service.jobs.result(number, folder) or {}
        landed = [only.home] if only is not None else _places(own, self.source_for(own), result)
        after = self.after(of, folder, only)
        now = (landed or [(own, folder)])[0][1]
        for write in after.writes:
            if write.own and write.result.get("mode") == "inplace":
                now = str(write.result.get("to") or write.folder)
        apart, half, passed = self._weighed(of, folder, only, after.writes)
        later = [(w.job, w.folder) for w in after.writes]
        others = [(w.job, w.folder) for w in after.writes if not w.own]
        here = {(str(own), folder), *((str(lib), at) for lib, at in after.homes)}
        if passed is not None:
            later, apart, others = [], True, []
        half = bool(later) and half
        return Since(now, later, apart, half, sorted(here), others, passed or {})

    def first(
        self,
        of: Mapping[str, Any],
        folder: str,
        only: Part | None = None,
        gone: dict[tuple[int, str], set[int] | None] | None = None,
        under: tuple[tuple[int, str], ...] = (),
    ) -> Iterator[Before]:
        """What has to be undone before a job's change to an album can be, in its turn: of what was
        written to the album since the last first, and before each what stands in its own way.
        None where the change can go from under all of it. gone: what is undone by then, all of a
        write or these records of it."""
        gone = {} if gone is None else gone
        told = set[tuple[int, str]]()
        after = self.after(of, folder, only)
        while left := [
            w for w in after.writes if (w.job, w.folder) not in told and not _is_gone(w, gone)
        ]:
            apart, half, passed = self._weighed(of, folder, only, left)
            if (apart or passed is not None) and not half:
                return
            # Another album's, such as one that took along the artist's picture, only where they
            # still stand in the way with this album's own gone.
            last = max([w for w in left if w.own] or left, key=lambda w: w.began)
            key = (last.job, last.folder)
            told.add(key)
            theirs = self.job(last.job)
            for part in self._parts(last, after):
                alone = part is None and self._only_ours(last, after)
                if theirs is not None and key not in under and not alone:
                    yield from self.first(theirs, last.folder, part, gone, (*under, key))
                yield Before(last, part, alone)
                so_far = gone.get(key, set())
                gone[key] = None if part is None or so_far is None else so_far | part.records

    def _only_ours(self, write: Write, after: After) -> bool:
        """Whether a later write was to this album alone: then whatever came after it was written
        to this album too, and is gone before it."""
        return (
            write.own
            and all(w.own for w in after.writes)
            and all(
                r.id in write.mine or (r.action in ("cover", "file") and not r.carries)
                for r in write.rows
            )
        )

    def _parts(self, write: Write, after: After) -> list[Part | None]:
        """What of a later write goes: all of it, or, where it took several albums out of one
        folder, what of it is of these files' albums alone."""
        music = {r.id for r in write.rows if r.carries}
        mine = music & write.mine
        theirs = self.job(write.job)
        if not write.several or theirs is None or not mine or mine == music:
            return [None]
        parts: list[Part | None] = []
        own = set[int]()
        for library, at in sorted(after.homes):
            part = album_part(self.service, theirs, write.folder, library, at, self.each)
            if part.own & mine and not part.own & own:
                parts.append(part)
                own |= part.own
        return parts if mine <= own else [None]


def _is_gone(write: Write, gone: Mapping[tuple[int, str], set[int] | None]) -> bool:
    records = gone.get((write.job, write.folder), set())
    return records is None or (
        bool(records) and (write.mine or {r.id for r in write.rows}) <= records
    )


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
        begun: dict[str, Any] = {"begun": records, "images": images} if records else {}
        if (making := service.jobs.making(job["id"], folder)) is not None:
            begun["making"] = making  # and what was being copied has no record yet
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
        used = job["params"].get("tags_only") and found["chosen"].get("release")
        if used and not found["chosen"].get("changes") and not found["chosen"].get("loose"):
            # Each file is clearly another song than its track (matching._strangers).
            return {"none_fits": True}
        landing = service.libraries.landing(library)
        copy = library["mode"] == "copy" and bool(library["copy_to"])
        if landing["id"] != library["id"]:
            hurt = service.marks(library["id"]).of(folder)
            found = {**found, "chosen": _without(found["chosen"], hurt)} if hurt else found
            if gone := _with_others(service, library["id"], found["chosen"]):
                its = [
                    c
                    for c in found["chosen"]["changes"]
                    if (c.get("folder"), c["file"]) not in gone
                ]
                found = {**found, "chosen": {**found["chosen"], "changes": its}}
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
            # The folders of the library it lands in that name the same release already: it
            # goes beside them, or stays, not into another folder of its own.
            "elsewhere": service.libraries.naming(
                int(landing["id"]), str(found["chosen"].get("release") or "")
            )
            if (copy or move or found["chosen"].get("place")) and not found["chosen"].get("parts")
            else [],
            # Folders whose files name no release, and say they are this album's.
            "like": _like(
                service, landing, found, copy or move or bool(found["chosen"].get("place"))
            ),
            # The same release there already: beside it, as asked or as the profile says.
            # Or the user chose to copy it beside the other (the pair's choice, apart).
            "beside": bool(job["params"].get("beside"))
            or service.apart(int(landing["id"]))
            or (found["detail"].get("pair_choice") == "apart"),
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
                groups = service.book.not_written(library, folder, job["id"], why)
                return {
                    "state": "not applied",
                    "reason": why,
                    "code": code,
                    **({"groups": groups} if groups is not None else {}),
                }
            at = str(detail.get("at") or "") if isinstance(detail, dict) else ""
            if at and (source := service.libraries.found(library)) is not None:
                at = service.libraries.inside(source, at)
            action = job["params"].get("find")
            # Whether some of it stayed as it was written half way: Undo is offered for that.
            part = {"part": True} if isinstance(detail, dict) and detail.get("part") else {}
            if code == "there" and at and not part and _has_it(service, library, folder, at):
                # Nothing is left to do about it: it no longer stands among those not copied.
                service.libraries.hint(library, folder, "stay", True)
            if found and found["state"] != "applying":
                pass  # another job wrote it meanwhile: it waits for nothing any more
            elif found and was == "edited" and ((found["chosen"] or {}).get("place") or action):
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
            if not detail["went"] and (detail["taken"] or detail.get("held")):
                lands = detail.get("mode") == "move" or bool(job["params"].get("copies"))
                groups = _came(service, job, found, detail, lands)
                groups = service.book.not_written(library, folder, job["id"], TAKEN, groups)
                return {
                    "state": "not applied",
                    "reason": TAKEN,
                    "code": "there",
                    **({"groups": groups} if groups is not None else {}),
                }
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
                # The files it had when it was copied: music that comes after is told of.
                album = service.libraries.album(library, folder) or {}
                service.proposals.set_state(
                    found["id"],
                    "applied",
                    {
                        **kept,
                        "copied": detail["to"],
                        "behind": detail.get("behind") or [],
                        "went": sorted(
                            f["name"] for f in album.get("files") or [] if not f.get("error")
                        ),
                    },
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
        if job["params"].get("find") == "covers" and not covered:
            # Covers asked for, and none was written: it says why, and is not counted among
            # the albums written (decision 0131).
            note = str(detail.get("cover_note") or "")
            return {
                "state": "nothing",
                "code": "none",
                "reason": note or "No cover could be written for it.",
            }
        return {
            "state": "applied",
            "mode": how,
            # What was written, for the album's Changes (decision 0081).
            "what": (wrote := _moved(how, written_all(chosen, bool(tags))))[0],
            "wrote": wrote,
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
            def part_files(o: Mapping[str, Any] = other) -> list[str]:
                return [
                    f
                    for part in chosen["parts"]
                    if part["release"] == o["release"] and part["kind"] == o["kind"]
                    for f in part["files"]
                ]

            mine = [f for f in part_files() if f in went]
            release = {
                "release": other["release"],
                "cover": None,
                "changes": [by_file[f] for f in mine],
            }
            # Those whose names were taken are in the album already, as it is.
            there = {*mine, *(f for f in part_files() if f in set(detail["taken"]))}
            had = {
                (int((by_file[f].get("names") or {}).get("disc") or 1), int(n))
                for f in there
                if f in by_file and (n := (by_file[f].get("names") or {}).get("track"))
            }
            lacks = laid.missing_of(each, album["group"], other["release"], had)
            candidate = _candidate(album, other["release"], len(mine), lacks)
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
    groups = _came(service, job, found, detail, lands)
    if groups is not None:
        # What came of each group asked for, and where one didn't go whole, why (faults).
        base["came"] = {**(was.get("came") or {}), str(job["id"]): groups}
        base["faults"] = faults_after(was.get("faults") or {}, groups) or None
        told(groups, int(job["id"]), int(found["id"]))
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
        # Of a folder that is done with nothing is on its way, as its row said while it was.
        if kept.get("loose"):
            kept["loose"] = {**kept["loose"], "on": 0, "going": []}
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
        **({"groups": groups} if groups is not None else {}),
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


def _came(
    service: ApplyService,
    job: Mapping[str, Any],
    found: Mapping[str, Any],
    detail: Mapping[str, Any],
    lands: bool,
) -> list[dict[str, Any]] | None:
    """What came of each group the job was asked to write of a folder (sorting.spec), by what went
    and what stayed, and why; None for a job asked for by a version that didn't keep them."""
    folder = str(found["folder"])
    asked = ((job["params"].get("sort") or {}).get(folder) or {}).get("groups")
    if not asked:
        return None
    source = service.libraries.found(int(found["library"]))
    chosen = found["chosen"]["loose"]
    by_file = {c["file"]: c for c in found["chosen"]["changes"]}

    def at(path: str) -> str:
        return service.libraries.inside(source, path) if source is not None and lands else path

    went = {f: at(to) for f, to in detail["went"].items()}
    hurt = set(service.marks(int(found["library"])).of(folder))
    stays: dict[str, tuple[str, str]] = {}
    taken, copies = set(detail["taken"]), set(chosen.get("copies") or ())
    had, gone = set(detail.get("had") or ()), set(detail.get("gone") or ())
    for f in (f for g in asked for f in g["files"] if f not in went):
        change = by_file.get(f) or {}
        if f in gone:
            stays[f] = (GONE, "")
        elif f in taken:
            to = (change.get("path") or {}).get("to") or f"{folder}/{f}"
            stays[f] = (HAVE if f in had else NAMES, at(folder_of(str(to))))
        elif f in hurt:
            stays[f] = (DAMAGED, "")
        elif f not in by_file or f in copies:
            stays[f] = (TRACKLESS, "")
    for held in detail.get("held") or []:
        stays.update({f: (held["why"], at(held["folder"])) for f in held["files"]})
    return compared(asked, went, stays, chosen.get("not_whole") or ())


# What is kept of a folder of loose tracks of the songs that went (loose_rows.py).
_OF_GOES = ("done", "went_as", "went_to", "stamps", "put", "put_loose", "came")
# What was said of it, and asked for: an Undo leaves that as it is.
_SAID = ("asked", "says", "said_before", "after", "faults", "twins", "fault_songs")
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
    loose = service.book.kept(dict(found), detail)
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
    for key in each.get("versions") or {}:
        if (looked := laid.looked(each, key)) is None or not isinstance(looked.get("album"), dict):
            continue
        if release and (version := of_release(looked["versions"], release)) is not None:
            releases = {release: {"tracks": len(version["tracks"])}}
            return {**looked["album"], "group": key, "releases": releases}
    return None


def _candidate(
    album: Mapping[str, Any],
    release: str,
    files: int,
    lacks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """An album loose tracks made, as a release a match found is kept. lacks: its tracks that no
    file is on, where those are known: so that what it misses is offered as for any album."""
    tracks = int(album["releases"][release]["tracks"])
    missing = max(0, tracks - files) if lacks is None else len(lacks)
    return {
        **{k: album.get(k) for k in ("title", "artist", "year")},
        "release": release,
        "release_group": album["group"],
        "source": "MusicBrainz",
        "tracks": tracks,
        "missing_tracks": missing,
        **({} if lacks is None else {"missing": lacks}),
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
    only: Part | None = None,
) -> None:
    """Loose tracks put back (decision 0097): the folders they went to are as they were, and
    theirs waits in Identify, sorted out as it was found, less those that went another time, or
    couldn't go back yet, and are where they went. only: one album's files of those the job
    sorted out: the others stay as they went."""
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
            given_back(service, there, to)
    # One that a version before decision 0128 moved went with its songs.
    found = service.proposals.find(library, folder) or service.proposals.find(*at)
    if at != (library, folder):
        if found is None or int(found["library"]) == library:
            given_back(service, *at)
        elif not service.libraries.filled(*at):
            service.libraries.hint(*at, "loose", False)
    for read in detail.get("read") or []:
        if read["files"]:
            here = str(read["folder"])
            cover = cover_file(detail["names"]) if here == folder else None
            service.libraries.moved(library, here, here, read["files"], cover, was=played)
    if found is None:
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
    album_dirs: set[str] = set()  # the folders of this album, as its files' destinations name them
    album: set[str] | None = None
    if only is not None and isinstance(went, dict):
        album = _names_of(service, library, folder, only)
        stays |= set(went) - album
        album_dirs = {str(went[f]).rpartition("/")[0] for f in album if f in went}
    done = {f: job for f, job in (now.get("done") or {}).items() if job != of or f in stays}
    # Of the albums this job took out of the folder that stay, where one of them went.
    rest = sorted(
        {str(went[f]).rpartition("/")[0] for f, j in done.items() if j == of and f in went}
        if isinstance(went, dict) and album is not None
        else ()
    )
    went_to = {
        job: to if job != str(of) or (stays and to not in album_dirs) else rest[0]
        for job, to in (now.get("went_to") or {}).items()
        if job != str(of) or (stays and to not in album_dirs) or rest
    }
    went_as = {f: key for f, key in (now.get("went_as") or {}).items() if f in done}
    asked_for = (((service.jobs.get(of) or {}).get("params") or {}).get("sort") or {}).get(folder)
    came, again = _came_without(now.get("came"), of, album, (asked_for or {}).get("groups") or ())
    # What is back says no more why it didn't go.
    faults = {k: v for k, v in (now.get("faults") or {}).items() if k not in again}
    if at == (library, folder) and not done:
        service.libraries.hint(library, folder, "loose", False)
    was = applied["loose"]["was"]
    stamps = {f: v for f, v in (now.get("stamps") or {}).items() if f in done}
    back = {
        **{k: v for k, v in was.items() if k not in (*_OF_GOES, *_SAID)},
        # What was said of it since, and asked for, holds.
        **{k: now[k] for k in _SAID if now.get(k) and k != "faults"},
        **({"faults": faults} if faults else {}),
        **({"came": came} if came else {}),
        **({"went_as": went_as} if went_as else {}),
        **({"done": done} if done else {}),
        **({"went_to": went_to} if went_to else {}),
        **({"stamps": stamps} if stamps else {}),
        **({"put": put} if (put := [f for f in now.get("put") or [] if f in done]) else {}),
        **({"put_loose": True} if put and now.get("put_loose") else {}),
    }
    if "files" not in each:
        # Found by an earlier version: each song is looked at again first.
        back.update(loose={"again": True}, seen="")
    else:
        back["loose"] = service.book.kept({**found, "library": library, "folder": folder}, back)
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


def _names_of(service: ApplyService, library: int, folder: str, only: Part) -> set[str]:
    """The files of a folder that one album's records are about, by their names in it as they
    were found."""
    source = service.libraries.found(library) or {}
    root = f"{str(source.get('folder') or '').rstrip('/')}/{folder}".rstrip("/")
    return {
        before.removeprefix(f"{root}/")
        for before, _ in service.undo.sources(only.records)
        if before and before.startswith(f"{root}/")
    }


def _came_without(
    came: Any, job: int, album: Collection[str] | None, asked: Sequence[Mapping[str, Any]]
) -> tuple[dict[str, list[dict[str, Any]]], set[str]]:
    """What a folder says came of what was asked for from it, less what an Undo of a job took
    back: all of that job's, or the files of one album (album); and the groups that are back
    whole, by their keys. asked: the groups the job was asked for, with their files."""
    files = {str(g["key"]): set(g["files"]) for g in asked}
    out: dict[str, list[dict[str, Any]]] = {}
    again: set[str] = set()
    for number, groups in (came if isinstance(came, dict) else {}).items():
        if number != str(job):
            out[number] = groups
            continue
        left = []
        for g in groups:
            n = g["went"] if album is None else len(files.get(str(g["key"]), set()) & {*album})
            if album is None or (n and n >= g["went"]):
                again.add(str(g["key"]))
            else:
                # Of the single songs, those of one album are back in the list.
                left.append({**g, "asked": g["asked"] - n, "went": g["went"] - n})
        if left:
            out[number] = left
    return out, again


def given_back(service: ApplyService, library: int, folder: str) -> None:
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


def _listed_names(names: Sequence[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else names[0]


def _notes(results: Sequence[Mapping[str, Any]]) -> list[str]:
    """What an Undo couldn't put back, in words: each file left as it is, and once for all
    those it is to try again."""
    said = [r["note"] for r in results if r["outcome"] == "left" and r["note"]]
    again = [r for r in results if r["outcome"] == AGAIN and r["note"]]
    empty = next((r["note"] for r in again if r.get("empty")), "")
    again = [r for r in again if not r.get("empty")]
    for why in dict.fromkeys(r["note"] for r in again if not r.get("folder")):
        named = [
            str(r.get("file") or "") for r in again if r["note"] == why and not r.get("folder")
        ]
        n, them = len(named), "it" if len(named) == 1 else "them"
        files = "1 file" if n == 1 else f"{n} files"
        if n <= 3 and all(named):
            # Which of the album's files, where they are few.
            files = f"{_listed_names(sorted(named))} ({files})" if n > 1 else named[0]
        said.append(f"{files} couldn’t be put back: {why}. Undo tries {them} again.")
    if again and all(r.get("folder") for r in again):
        said.append(f"its folder couldn’t be made again: {again[0]['note']}. Undo tries it again.")
    if empty and not again:
        said.append(f"an empty folder couldn’t be taken away: {empty}. Undo tries it again.")
    return said


# What is said of a file that isn't where its record says: deleted since, or moved.
_GONE = re.compile(
    r"^.+? (?:isn’t there any more|is gone(?:, so [^:]*)?)"
    r": it was deleted or moved since\.$"
)


# And of one in the place of a copy that is the user's own (applying._weighed).
_OTHER = re.compile(r"^(.+?) is other music than its original in (.+), so it stays\.$", re.DOTALL)


def _others_together(notes: Sequence[str]) -> list[str]:
    """Notes of files that are other music than their originals, said once for each folder."""
    found: dict[str, list[str]] = {}
    for name, where in (m.groups() for m in map(_OTHER.match, notes) if m):
        found.setdefault(where, []).append(name)
    out = [n for n in notes if not _OTHER.match(n)]
    for where, names in found.items():
        many = len(names) > 1
        files = _listed_names(sorted(names)) if len(names) <= 3 else f"{len(names)} files"
        are, theirs, they = ("are", "their originals", "they stay") if many else _ONE_OTHER
        out.append(f"{files} {are} other music than {theirs} in {where}, so {they}.")
    return out


_ONE_OTHER = ("is", "its original", "it stays")


def _together(notes: Sequence[str]) -> list[str]:
    """Notes of files that are gone, said once with their number where there are several: a
    copy deleted by hand is one sentence, not one for each file. So are those of other music."""
    notes = _others_together(notes)
    gone = [n for n in notes if _GONE.match(n)]
    if len(gone) < 2:
        return list(notes)
    one = f"{len(gone)} files aren’t there any more: they were deleted or moved since."
    return [one if n is gone[0] else n for n in notes if n is gone[0] or not _GONE.match(n)]


def _came_to(results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    whole = all(r["outcome"] == "undone" for r in results)
    # What went back, but not byte for byte, as a file damaged before may.
    said = _together([r["note"] for r in results if r["outcome"] == "undone" and r["note"]])
    return {
        "state": "undone" if whole else "partly undone",
        "left": _together(_notes(results)),
        **({"said": said} if said else {}),
    }


def _kept_later(came: dict[str, Any], kept: Mapping[str, Sequence[str]]) -> dict[str, Any]:
    """An Undo that took this job's change from under later ones is whole; where a later change
    gave a tag another value, that one stays, and it is said in which files, so that nobody
    looks for the value of before: undoing the later change puts it back."""
    if not kept:
        return came
    n = len(kept)
    files = _listed_names(sorted(kept)) if n <= 3 else f"{n} files"
    why = (
        f"{files} keep{'s' if n == 1 else ''} a tag value that a later change gave "
        f"{'it' if n == 1 else 'them'}, which stays. Undo that change to have what it was before."
    )
    return {**came, "said": [*came.get("said", []), why]}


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
    return _kept_later(_came_to(detail["results"]), detail.get("kept") or {})


CLEARED = (
    "its undo records were cleared in Settings → Undo meanwhile, so its files stay as they are."
)
ALREADY = "It was undone already."
AGAIN_SINCE = "it was changed again after you were asked. Undo it once more."
LATER = (
    "it was changed since then. Undo what was written to it later first: its Changes, on its "
    "page in Library, list that."
)


def _since_named(service: ApplyService, after: Since) -> str:
    """What was written to an album since, as its Changes name it: "edits and covers"."""
    wrote: set[str] = set()
    for job, theirs in after.later:
        if (job, theirs) not in after.others:
            result = service.jobs.result(job, theirs) or {}
            wrote.update(result.get("wrote") or ([result["what"]] if result.get("what") else []))
    return job_names.written(wrote)


def _stay(service: ApplyService, after: Since) -> str:
    """Why an album of a run stays as it is while the rest goes back: what was written to it
    since, as its Changes name it, which is to be undone first."""
    if set(after.later) - set(after.others):
        return (
            f"it was changed since then: {_since_named(service, after)} were written to it. "
            "Undo those first: they are listed above this one in its Changes."
        )
    return _first(service, after)


def _first(service: ApplyService, after: Since, only: Part | None = None) -> str:
    """Why an album isn't put back while what was written since stands: of another album's, which
    its own Changes don't list, by that one's name. only: one album of a job's several, whose
    Changes list what stands in the way."""
    if set(after.later) - set(after.others):
        if only is not None:
            return (
                f"it was changed since then: {_since_named(service, after)} were written to it. "
                "Undo those first: they are listed above this one in its Changes."
            )
        return LATER
    ours = {at for _, at in after.places} | {after.now}
    for job, folder in reversed(after.others):
        result = service.jobs.result(job, folder) or {}
        # Never the album itself, under the name a rename gave it.
        if not {folder, str(result.get("to") or folder)} & ours:
            break
    else:
        return LATER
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
        if of is None or job["params"].get("look"):
            return None
        only = _its_album(service, job, folder)
        ids = only.records if only is not None else None
        if not service.undo.can(of["id"], folder, ids):
            if not service.undo.begun_back(of["id"], folder, ids):
                return {"state": "not undone", "left": [CLEARED]}
            if "goes_with" not in job and not _began(service, job):
                return {"state": "undone", "left": [], "said": [ALREADY]}
            return None  # put back, but for what follows, where a stop came in between
        after = since(service, of, [folder], only, _with_later(job))[folder]
        if after.apart and not after.half:
            return None
        return {"state": "not undone", "left": [_first(service, after, only)]}

    def first(
        job: dict[str, Any], folder: str, went: Sequence[tuple[Step, str, Any]]
    ) -> Step | dict[str, Any] | None:
        """What was written to an album later goes before it, where the user was asked and said
        so (along): the next of it, or why the album stays."""
        return _next_first(service, job, folder, went)

    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        of = service.jobs.get(int(job["params"]["of"]))
        only = _its_album(service, job, folder)
        ids = only.records if only is not None else None
        with_later = _with_later(job)
        after = since(service, of, [folder], only, with_later)[folder] if of is not None else None
        look = bool(job["params"].get("look"))

        def kept(job: int, folder: str, only: Any = None) -> tuple[Any, dict[str, bytes]]:
            """Records, and the pictures they keep: none for who only looks."""
            if look:
                return service.undo.bare(job, folder, only), {}
            return service.undo.records(job, folder, only)

        if after is not None and after.passed and not look:
            service.undo.given_to(after.passed)
        if "goes_with" in job:
            # Told before any of it is undone: a stop that came after it finds it here.
            service.jobs.begins_first(job["id"], job["unit"], job["goes_with"])
        elif "unit" in job and not look:
            service.jobs.begins(job["id"], job["unit"])
        records, images = kept(job["params"]["of"], folder, ids)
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
        if landing is not None:
            given["curators"] = _curators_in(service, landing, records)
            given["took"] = _taken_by_itself(service, landing, records)
        if library is not None and any(r["action"] == "copy" for r in records):
            # Also where it only has a picture of the artist's to take away, copied with another.
            given["copied"] = copied_from(service, library, job["params"]["of"], folder)
            given["wrote"] = service.undo.wrote_into(
                str(r["path_after"]) for r in undoing.copies(records)
            )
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
                theirs, more = kept(number, home)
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
        if job["params"].get("look"):
            return {"state": "can"}
        library, of = job["params"]["library"], job["params"]["of"]
        # Together: a stop in between would leave the album put back and still listed as it was.
        with whole(service.proposals.conn):
            now = folder
            if "home" in detail:
                came, now = _taken_out(service, library, of, folder, detail), detail["to"]
            else:
                came = _put_back(service, job, folder, detail)
            _cover_as_it_was(service, library, now, service.jobs.result(of, folder) or {}, came)
            if detail.get("stopped") and came["state"] != "undone":
                # Given up on half way: why, for all of it, and whether any of it is back.
                ids = (job["params"].get("album") or {}).get("records")
                some = service.undo.begun_back(of, folder, ids)
                state = "partly undone" if some else "not undone"
                came = {**came, "state": state, "left": [detail["stopped"]]}
            if "goes_with" in job and came["state"] in BACK:
                notes = [f"{job['called']}: {n}" for n in (*came["left"], *came.get("said", []))]
                service.jobs.went_first(job["id"], job["unit"], _told_of(job["goes_with"]), notes)
            return came

    return Hooks(prepare=prepare, record=record, known=known, first=first)


def _began(service: ApplyService, job: Mapping[str, Any]) -> bool:
    """Whether an Undo was on its album before, when the service was stopped: what is back is
    its own doing."""
    return "unit" not in job or bool(
        service.jobs.kept_with(int(job["id"]), int(job["unit"])).get("began")
    )


def _its_album(service: ApplyService, job: Mapping[str, Any], folder: str) -> Part | None:
    """The one album an Undo is of, where it is of one: by the folder it has as its turn comes
    (Jobs.follow), and with the records that came to it since it was asked for, as an artist's
    folder that another album left to it."""
    part = part_of(job["params"])
    if part is None or "goes_with" in job:
        return part
    now = service.jobs.get(int(job["id"]))
    part = (part_of(now["params"]) if now is not None else None) or part
    if (of := service.jobs.get(int(job["params"]["of"]))) is None:
        return part
    found = album_part(service, of, folder, *part.home)
    return replace(part, records=part.records | found.records) if found.own & part.own else part


def _with_later(job: Mapping[str, Any]) -> bool:
    """Whether a job undoes what came later too; or is a step of one that does."""
    return job["params"].get("along") is not None or "goes_with" in job


# What an Undo of an album comes to where anything of it went back.
BACK = ("undone", "partly undone")


def _told_of(write: Mapping[str, Any]) -> dict[str, Any]:
    """A later write undone with an album, as the Undo's result says it (also)."""
    album = write.get("album")
    at = {"album": {k: album[k] for k in ("library", "folder")}} if album else {}
    return {k: write[k] for k in ("job", "library", "folder")} | at


def _going_first(
    service: ApplyService, job: Mapping[str, Any], write: Mapping[str, Any]
) -> Step | None:
    """The Undo of a later write, as a step of the Undo of an album it was written to."""
    of = service.jobs.get(int(write["job"]))
    if of is None:
        return None
    wrote = (service.jobs.result(of["id"], write["folder"]) or {}).get("wrote")
    params = {
        "library": of["params"]["library"],
        "of": of["id"],
        "what": wrote or service.jobs.writes(of),
        **({"album": write["album"]} if write.get("album") else {}),
        **_as_it_was_written(of),
    }
    return Step(
        {
            **job,
            "library": f"{params['library']}:you",
            "params": params,
            "name": job_names.named("undo", params, 1),
            "subject": write["folder"],
            "goes_with": dict(write),
            "called": _dated(of),
        },
        str(write["folder"]),
    )


def _as_it_was_written(of: Mapping[str, Any]) -> dict[str, Any]:
    """What an Undo says of itself by the job it is of."""
    return {k: True for k in ("cover_only", "quarantine") if of["params"].get(k)}


def _next_first(
    service: ApplyService,
    job: dict[str, Any],
    folder: str,
    went: Sequence[tuple[Step, str, Any]],
) -> Step | dict[str, Any] | None:
    """What goes before the Undo of an album is done, where what was written to it later is to
    be undone with it: the next step of that; why the album stays; or None, once nothing is in
    its way. Looked at again each time, as what goes changes what is left. Nothing is undone that
    wasn't named as the user was asked (jobs.may_go_first), nor before the album itself is known
    to be able to go (look)."""
    along = service.jobs.along(int(job["id"]))
    of = service.jobs.get(int(job["params"]["of"]))
    if along is None or of is None:
        return None
    only = _its_album(service, job, folder)
    with at_once(service.proposals.conn):
        kept = service.jobs.kept_with(int(job["id"]), int(job["unit"]))
        way = _Way.of(service, 1)
        each = way.first(of, folder, only)
        ahead = list(each) if not went else list(islice(each, 1))
        if not went and (half := kept.get("now")) and _half_told(service, half, ahead):
            return _going_first(service, job, half)
        if went and (why := _stood(service, went, ahead[0] if ahead else None)):
            return {"state": "not undone", "left": [why]}
        if not ahead:
            return None
        named = kept.get("named") or ()
        if any(not b.is_in(named) or _wrote_again(service, b, along) for b in ahead):
            return {"state": "not undone", "left": [AGAIN_SINCE]}
        if why := _still_writing(way, ahead):
            return {"state": "not undone", "left": [why]}
        if not went:
            params = {**job["params"], "look": True}
            look = {**job, "params": params, "subject": folder, "after": _each_library(ahead)}
            return Step(look, folder)
        write, part = ahead[0].write, ahead[0].part
        album = {} if part is None else {"album": _album(part)}
        its = {"job": write.job, "library": write.library, "folder": write.folder, **album}
        step = _going_first(service, job, its)
        return step or {"state": "not undone", "left": [LATER]}


def _each_library(ahead: Iterable[Before]) -> list[dict[str, Any]]:
    """One of these later writes for each library they work in, as the Undo of it: a look needs
    their folders to be there too (letting_go.missing)."""
    out = {}
    for write in (before.write for before in ahead):
        params = {"library": write.library, "of": write.job}
        undo = {"kind": "undo", "library": str(write.library), "params": params}
        out[write.library, write.result.get("into")] = {**undo, "subject": write.folder}
    return list(out.values())


def _still_writing(way: _Way, ahead: Iterable[Before]) -> str:
    """Why an album stays while one of these later writes isn't done with it, as its job is paused
    half way through the album: that job would write what was taken from under it once more."""
    for before in ahead:
        of = way.job(before.write.job)
        if of is None or of["state"] not in UNDER_WAY:
            continue
        _, unit = way.service.jobs.unit_of(*before.key) or (0, "")
        if unit == "pending":
            return f"{_dated(of)} isn’t done with it yet. Undo it once more when that is."
    return ""


def _dated(job: Mapping[str, Any]) -> str:
    """A job by what it did and its day: “Look up lyrics” of 1 January."""
    return f"“{act_of(job)}” of {_day(str(job.get('started') or job.get('created') or ''))}"


def _half_told(service: ApplyService, write: Mapping[str, Any], ahead: Iterable[Before]) -> bool:
    """Whether a stop came after the files of a later write were back, and before what follows
    from that was kept, such as the folder the album has again: nothing of it stands in the way
    any more, and its Undo is still to be ended."""
    ids = (write.get("album") or {}).get("records")
    of = int(write["job"]), str(write["folder"])
    if any(before.is_of(write) for before in ahead):
        return False  # its turn comes
    return service.undo.can(*of, ids) or service.undo.begun_back(*of, ids)


def _stood(
    service: ApplyService, went: Sequence[tuple[Step, str, Any]], then: Before | None
) -> str:
    """Why an album stays, by what the last step before its own Undo came to, if it does: it
    couldn't go back itself, or what was written to it later couldn't. then: what would be next."""
    step, outcome, detail = went[-1]
    said = detail if outcome == "done" and isinstance(detail, dict) else {}
    left = " ".join(str(x) for x in said.get("left") or []) or plain(
        str(detail if not said else "")
    )
    state = said.get("state")
    write = step.job.get("goes_with")
    if write is None:  # the look at the album itself
        return "" if state == "can" else left or "It couldn’t be looked at first."
    if state in BACK:
        same = then is not None and then.is_of(write)
        tried = sum(1 for s, _, _ in went if s.job.get("goes_with") == write)
        if not same or (state == "undone" and tried < 2):
            return ""
    made = service.jobs.get(int(write["job"])) or {"name": {"act": "Write", "what": "changes"}}
    return f"{_dated(made)} couldn’t be undone: {left or 'no reason was given.'}"


def act_of(job: Mapping[str, Any]) -> str:
    """What a job did, as a name by itself: "Look up lyrics"."""
    act = job_names.brief(job["name"])
    return act[:1].upper() + act[1:]


def _day(stamp: str) -> str:
    """The day of a time, as a person is told it; with its year where that is another one."""
    try:
        at = datetime.fromisoformat(stamp).astimezone()
    except ValueError:
        return "an earlier day"
    year = "" if at.year == datetime.now().astimezone().year else f" {at.year}"
    return f"{at.day} {at:%B}{year}"


def _album(part: Part) -> dict[str, Any]:
    """One album of a job's several, as an Undo of it alone has it in its parameters (part_of)."""
    return {
        "library": part.home[0],
        "folder": part.home[1],
        "records": sorted(part.records),
        "own": sorted(part.own),
    }


def _curators_in(
    service: ApplyService, landing: Mapping[str, Any], records: Sequence[Mapping[str, Any]]
) -> dict[str, list[dict[str, str]]]:
    """The curator's own files in the folders an album's change made, by folder: the artist's
    picture and biography, which an Undo takes away with the last album that is in it."""
    root, out = Path(landing["folder"]), {}
    for record in records:
        if record["action"] != "folder" or not record["detail"].get("made"):
            continue
        at = Path(str(record["path_after"] or ""))
        if (
            at != root
            and root in at.parents
            and (files := service.curators(int(landing["id"]), at.relative_to(root).as_posix()))
        ):
            out[str(at)] = files
    return out


def _taken_by_itself(
    service: ApplyService, landing: Mapping[str, Any], records: Sequence[Mapping[str, Any]]
) -> list[int]:
    """The records of an artist's files that a Rename moved with a folder and that are gone from
    both places, though the curator's records no longer list them: the curator took them away
    itself, as a refresh undone does, so there is nothing of them left to put back."""
    from .artists import stands_for

    out = []
    for record in records:
        before, after = record["path_before"], record["path_after"]
        if record["action"] != "move" or not before or not after:
            continue
        if stands_for(Path(after).name) is None or Path(after).name != Path(before).name:
            continue
        gone = not os.path.lexists(before) and not os.path.lexists(after)
        if gone and not service.listed(int(landing["id"]), Path(after).name):
            out.append(int(record["id"]))
    return out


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
    return home != library and same and _every_track(there, mine) and twice.stands_in(there, mine)


def _like(
    service: ApplyService, landing: Mapping[str, Any], found: Mapping[str, Any], away: bool
) -> list[str]:
    """The folders of the library an album goes into that may be this album without naming its
    release: those that say it is of the same album and artist."""
    chosen = found["chosen"]
    if not away or chosen.get("parts") or not chosen.get("release"):
        return []
    its: Mapping[str, Any] = next(
        (c for c in found.get("candidates") or [] if c.get("release") == chosen["release"]), {}
    )
    if not (its.get("title") and its.get("artist")):
        return []
    return service.libraries.like(int(landing["id"]), str(its["title"]), str(its["artist"]))


def _every_track(there: Sequence[Mapping[str, Any]], mine: Sequence[Mapping[str, Any]]) -> bool:
    """Whether every track of the files is among those there: by disc and number, or recording.
    Where some are, and some aren't, the album doesn't stay."""

    def said(files: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
        return [beside.said_by(f.get("tags") or {}, f.get("format"), "") for f in files]

    return bool(mine) and beside.how_many_there(said(mine), said(there)) == len(mine)


def _when(stamp: str) -> str:
    """A time as a person is told it: the day and the minute, by the clock of the machine."""
    try:
        at = datetime.fromisoformat(stamp).astimezone()
    except ValueError:
        return stamp
    return f"{at.day} {at:%B %Y} at {at:%H:%M}"


def _and_deleted_as_copies(
    service: ApplyService,
    came: dict[str, Any],
    applied: Mapping[str, Any],
    library: int,
    moved_to: str,
) -> dict[str, Any]:
    """What an Undo of copies says of an album whose copy isn't there because Duplicates
    deleted it as a copy of another: so, and when, and which one stays. A copy deleted by
    hand is told otherwise (not_there)."""
    into = applied.get("into") if applied.get("mode") == "copy" else None
    places = [(int(into if into is not None else library), moved_to)] if into is not None else []
    places += [
        (int(other["library"]), str(other["folder"]))
        for other in (applied.get("loose") or {}).get("others") or []
    ]
    said = []
    for number, at in places:
        found = service.libraries.found(number)
        kept = service.jobs.deleted_as_copy(number, at)
        if kept is None or found is None or os.path.lexists(Path(found["folder"]) / at):
            continue
        said.append(
            f"{at} was deleted as a copy of {kept[0]} on {_when(kept[1])}, so there was nothing of "
            f"it to put back. {kept[0]} stays."
        )
    return {**came, "said": [*came.get("said", []), *said]} if said else came


def _curators_went(
    service: ApplyService, library: int, folders: Sequence[str], deleted: Collection[str]
) -> None:
    """The artist's folders that an Undo took away with the artist's last album: the curator's
    records of what a refresh brought there go (artists.curators_gone). deleted: those whose
    files the curator had written it deleted, where others went along into another folder."""
    home = service.libraries.found(library)
    landing = service.libraries.landing(home) if home is not None else None
    for at in folders:
        if landing is not None and Path(landing["folder"]) in Path(at).parents:
            service.curators_gone(
                int(landing["id"]),
                Path(at).relative_to(landing["folder"]).as_posix(),
                at in deleted,
            )


def _put_back(
    service: ApplyService, job: dict[str, Any], folder: str, detail: dict[str, Any]
) -> dict[str, Any]:
    """An album put back as its records say: the index and its proposal follow it."""
    library, of = job["params"]["library"], job["params"]["of"]
    results = detail["results"]
    service.undo.marked(results)
    came = _came_to(results)
    deleted = detail.get("curators_went") or []
    _curators_went(service, library, detail.get("curators_gone") or [], deleted)
    applied = service.jobs.result(of, folder) or {}
    moved_to = applied.get("to", folder)
    came = _and_deleted_as_copies(service, came, applied, library, moved_to)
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
        only = _its_album(service, job, folder) if job["params"].get("album") else None
        _unsorted(service, library, folder, of, applied, detail, only)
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
            kept = {k: v for k, v in kept.items() if k not in ("copied", "behind", "went")}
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
            # Where it can't be told, it is shown in Library, which only says where it is shown.
            at = alone(
                partial(service.place_of, found),
                lambda _: "library",
                log,
                "Where an album is shown couldn't be told",
                library["id"],
                found["folder"],
            )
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
        if of is None:
            return here
        if job["params"].get("along") is None:
            return since(service, of, [folder], along="goes_with" in job)[folder].places
        # What was written to it later goes back too, by way of every folder that had it: all of
        # them are held from the start, as another album could be written to in one else.
        with at_once(service.proposals.conn):
            way = _Way.of(service, 1)
            out = dict.fromkeys(way.since(of, folder, None).places)
            for before in way.first(of, folder, part_of(job["params"])):
                out.update(dict.fromkeys(way.held(before)))
        return list(out)

    return at


def tidied(service: ApplyService) -> Callable[[Scheduler, dict[str, Any]], None]:
    """Told of each job that ended: what was put back is forgotten then, once for all its
    albums, and off the service's loop. After each album, all the records were read through
    (the review of release candidate 31)."""
    under_way: set[asyncio.Task[None]] = set()

    def finished(_scheduler: Scheduler, job: dict[str, Any]) -> None:
        if not service.undo.untidy or job["kind"] not in ("undo", "delete-copies"):
            return
        task = asyncio.create_task(
            aalone(
                partial(asyncio.to_thread, service.undo.prune, service.undoing()),
                lambda _: None,
                log,
                "What was put back couldn't be forgotten",
                job["id"],
            )
        )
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
    # Pressed twice, both waited above: by now it may be on its way.
    now = service.proposals.get(found["id"])
    if now is None or now["state"] != found["state"]:
        state = now["state"] if now is not None else "none"
        return refuse("state", album_is(state), 409, state=state)
    part = body.get("part") or 0
    parts = (found["chosen"] or {}).get("parts") or []
    if part and part >= len(parts):
        return refuse("part", UNEXPECTED, 422)
    in_use = parts[part].get("release") if parts else (found["chosen"] or {}).get("release")
    candidates = (parts[part].get("candidates") or []) if part else found["candidates"]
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
    # One album that can't be told about is left out and said, and the others go on.
    couldnt: list[str] = []
    # Of those, the albums that were otherwise usable: they aren't "changed since" either.
    usable_not_told: list[str] = []

    def told(work: Callable[[], bool], b: Mapping[str, Any], otherwise: bool) -> bool:
        def stand(_: Exception) -> bool:
            couldnt.append(str(b["folder"]))
            if otherwise:
                usable_not_told.append(str(b["folder"]))
            return otherwise

        return alone(
            work, stand, log, "An album couldn't be told about", library["id"], b["folder"]
        )

    def in_identify(b: Mapping[str, Any]) -> bool:
        return service.place_of({**b, "library": library["id"]}) == "identify"

    usable = [
        {**b, "library": library["id"]}
        for b in service.proposals.briefs(library["id"], USABLE)
        if b["id"] in wanted
        and b["brief"].get("release")
        and told(partial(in_identify, b), b, False)
    ]
    chosen = [found for found in usable if not told(partial(_changed, found), found, True)]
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
        if len(usable_not_told) == len(usable):
            return refuse(
                "couldnt",
                "the curator couldn’t work out whether they can be used. Their files are as they "
                "were. Identify them again, or use them one by one.",
                409,
            )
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
    # Those the library has the release of, in a folder of another name, stay there, unless
    # asked to go beside it: they are counted, and said once for all of them. Their turn comes
    # with the others', which settles them: a copy that is no better is to do no longer, and of
    # a better one the user is asked (_has_it).
    twin = {}
    if not beside:
        by_folder = {c["folder"]: c for c in chosen}
        twin = twins(request.app[MATCH_KEY], library["id"], by_folder, set(by_folder))
    left_out = len(usable) - len(chosen) - held - len(usable_not_told)
    # The waits are over: what each album is now is looked at again, and the job asked for in
    # the same go (nothing waits between), or two windows pressed together ask for each album
    # twice, and the second job finds the albums of the first written already.
    now = {b["id"] for b in service.proposals.briefs(library["id"], USABLE)}
    asked = len(chosen)
    chosen = [found for found in chosen if found["id"] in now]
    going = asked - len(chosen)
    if not chosen:
        return refuse(
            "going",
            f"{'that album is' if going == 1 else f'those {going} albums are'} "
            f"on {'its' if going == 1 else 'their'} way already.",
            409,
            going=going,
        )
    there = sum(1 for found in chosen if found["folder"] in twin)
    job = queue_apply(service, library, chosen, tags_only=True, beside=beside)
    service.poke(request)
    return web.json_response(
        {
            "job": service.jobs.get(job),
            "albums": len(chosen) - there,
            "left_out": left_out,
            # Left out as they couldn't be looked at: said by the screen, not left out unsaid.
            "couldnt": len(couldnt),
            "held": held,
            "going": going,
            "there": there,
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
    # An album of a folder an album's music comes from, edited by hand and copied: it is the
    # copy, in the library's Identify, that is added.
    waiting = request.app[MATCH_KEY].waiting_copy(int(found["library"]), str(found["folder"]))
    if waiting is not None:
        found = service.proposals.find(*waiting) or found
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
    """Put back what an apply job changed: every album, or the one named. along: the question's
    "seen", where what came later goes with it, as the question named it."""
    service = request.app[APPLY_KEY]
    shape: dict[str, type] = {"folder": str, "album": dict, "along": int}
    body = await read_json(request, shape, optional=tuple(shape))
    of = service.jobs.get(int(request.match_info["job"]))
    if of is None or of["kind"] != "apply":
        return refuse("not found", NO_JOB, 404)
    album = body.get("album")
    if album is not None and (
        body.get("folder") is None
        or type(album.get("library")) is not int
        or not isinstance(album.get("folder"), str)
    ):
        return refuse("album", UNEXPECTED, 422)
    along = body.get("along")
    if along is not None and (type(along) is not int or along < 0):
        return refuse("along", UNEXPECTED, 422)
    return await put_back(request, of, body.get("folder"), album, along)


async def undo_question(request: web.Request) -> web.Response:
    """What an Undo of a job would do, of every album or the one named, as the same Undo asked
    for would name it: nothing is changed by it."""
    service, query = request.app[APPLY_KEY], request.query
    of = service.jobs.get(int(request.match_info["job"]))
    if of is None or of["kind"] != "apply":
        return refuse("not found", NO_JOB, 404)
    folder, library, at = query.get("folder"), query.get("library"), query.get("album")
    album = None
    if library is not None or at is not None:
        if folder is None or at is None or re.fullmatch(r"[0-9]{1,18}", library or "") is None:
            return refuse("album", UNEXPECTED, 422)
        album = {"library": int(library or 0), "folder": at}
    try:
        return web.json_response(await question(service, of, folder, album))
    except CantUndo as cant:
        return refuse(cant.error, str(cant), cant.status)


def _albums_left(
    service: ApplyService,
    each: Trail,
    of: Mapping[str, Any],
    folder: str,
    result: Mapping[str, Any],
) -> list[tuple[int, str]] | None:
    """The folders a job left the albums of one of its folders in, of those that something of it
    is still in; None where its result doesn't say which they were."""
    library = int(of["params"]["library"])
    source_for = (service.libraries.found(library) or {}).get("source_for")
    if result.get("groups"):
        places = [
            (_went(library, source_for, result), str(g["to"]))
            for g in result["groups"]
            if g.get("to")
        ]
    else:
        places = _places(library, source_for, result)
    if not places:
        return None
    open_ = service.undo.outline(int(of["id"]), folder)
    lies = [str(r["after"] or r["before"]) for r in open_ if r["action"] != "folder"]
    return [place for place in places if any(p.startswith(f"{each.path(place)}/") for p in lies)]


def _albums_in(service: ApplyService, of: Mapping[str, Any], folders: Collection[str]) -> int:
    """How many albums an Undo of these folders takes back, where the job's results say which
    they were: several of a folder sorted out of, not that one folder. Those that nothing of
    the job is left in count no more."""
    each = service.trail()
    total = 0
    for unit in service.jobs.results(of["id"]):
        if unit["subject"] in folders:
            left = _albums_left(service, each, of, unit["subject"], unit["result"] or {})
            total += 1 if left is None else len(left)
    return max(total, 1)


class CantUndo(Exception):
    """An Undo that can't be made now: its code, which the screens read, and why in words."""

    def __init__(self, error: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.error, self.status = error, status


UNDER_WAY = ("queued", "running", "paused")
# Why nothing can be put back: of one album, of all a job wrote, and of one of several albums.
ALBUM_BACK = "that album was put back already, or its undo record was cleared in Settings → Undo."
ALL_BACK = (
    "nothing from that apply can be put back: it was put back already, or its undo records were "
    "cleared in Settings → Undo."
)
NOT_IN_IT = (
    "nothing of that job is in this album any more: it was put back already, or its undo records "
    "were cleared in Settings → Undo."
)
LOOKED = "Whether an album can go back couldn't be told"


def _asked_for(
    service: ApplyService,
    of: Mapping[str, Any],
    folder: str | None,
    album: Mapping[str, Any] | None,
) -> tuple[list[str], Part | None, _Way]:
    """The folders of a job an Undo is asked for, by what can still be put back; the one album
    of them where it is of that alone; and what weighs them. CantUndo where nothing of it is
    left."""
    folders = service.undo.folders(of["id"])
    if folder is not None:
        folders = [f for f in folders if f == folder]
    going = of["state"] in UNDER_WAY
    if not folders and not going:
        raise CantUndo("nothing", ALBUM_BACK if folder is not None else ALL_BACK)
    way = _Way.of(service, len(folders))
    if album is None or not folders:
        return folders, None, way
    home = int(album["library"]), str(album["folder"])
    part = album_part(service, of, folders[0], *home, way.each)
    if not part.records and not going:
        raise CantUndo("nothing", NOT_IN_IT)
    return (folders if part.records else []), part, way


def _question_key(
    of: Mapping[str, Any], folder: str | None, album: Mapping[str, Any] | None, seen: int
) -> tuple[Any, ...]:
    at = (int(album["library"]), str(album["folder"])) if album is not None else None
    return int(of["id"]), folder, at, seen


def _asked_then(
    service: ApplyService,
    of: Mapping[str, Any],
    folder: str | None,
    album: Mapping[str, Any] | None,
    seen: int,
) -> Along:
    """What a question before an Undo named that isn't remembered, as after a restart: what stands
    in the way now and was written by then (seen). Of one asked before the service was started,
    nothing that was written since: its number may have been another's (UndoStore.at_start)."""
    with at_once(service.proposals.conn):
        now = service.undo.seen()
        if seen not in service.said_then:
            now = min(now, service.undo.at_start)
        folders, part, way = _asked_for(service, of, folder, album)
        each = {f: [b.name for b in way.first(of, f, part)] for f in folders}
    return Along(min(seen, now), {f: names for f, names in each.items() if names})


def _asked_by(
    service: ApplyService,
    of: Mapping[str, Any],
    folder: str | None,
    album: Mapping[str, Any] | None,
    seen: int | None,
) -> tuple[str | None, Along | None]:
    """The album an Undo is asked for, and what the question before it named, by the folders
    they have now: another Undo may have ended since the screen was drawn."""
    number = int(of["id"])
    told = service.told.get(_question_key(of, folder, album, seen)) if seen is not None else None
    if told is not None:
        called = service.jobs.now_called(number, told.units)
        return (called.get(folder, folder) if folder is not None else None), told.now(called)
    if folder is not None and not service.undo.can(number, folder):
        folder = service.jobs.called_since(number, folder)
    if seen is None:
        return folder, None
    return folder, _asked_then(service, of, folder, album, seen)


def album_now(
    service: ApplyService, of: dict[str, Any], folder: str, at: tuple[int, str]
) -> tuple[int, str]:
    """The folder an album has now that a job took out of a folder and left in one (at)."""
    with at_once(service.proposals.conn):
        return _Way.of(service, 1).now(of, folder, at)


async def question(
    service: ApplyService,
    of: dict[str, Any],
    folder: str | None,
    album: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """What an Undo of what a job wrote would do, before it is asked for: what goes back, how
    many, what was written to it later and goes first, and what can't go. Nothing is changed by
    it. Its "seen" goes with the Undo (along), which then undoes nothing that isn't named here.
    CantUndo where there is nothing to put back, as of the Undo itself."""
    return await asyncio.to_thread(_question, service, of, folder, album)


# How many albums a question names of those whose later changes go too, and of those that stay.
LISTED = 200
# How long a question of many albums looks for the originals of their copies (seconds): a disk
# may take its time over each, and every album is looked at whole as its turn comes.
LOOKS = 3.0


def _question(
    service: ApplyService,
    of: dict[str, Any],
    folder: str | None,
    album: Mapping[str, Any] | None,
) -> dict[str, Any]:
    with at_once(service.proposals.conn):
        seen = service.undo.seen()
        service.said_then.add(seen)
        folders, part, way = _asked_for(service, of, folder, album)
        first = {f: list(way.first(of, f, part)) for f in folders}
    if folder is not None and folders and (why := _only_copy(service, of, folders[0], part)):
        raise CantUndo("original", why)
    stays = {f: why for f in folders if (why := _still_writing(way, first[f]))}
    stays |= _staying(service, of, [f for f in folders if f not in stays], part)
    goes = [f for f in folders if f not in stays]
    named = {f: [b.name for b in first[f]] for f in goes if first[f]}
    units = service.jobs.units_named(int(of["id"]), folders)
    service.told[_question_key(of, folder, album, seen)] = Along(seen, named, stays, units)
    while len(service.told) > ASKED:
        with contextlib.suppress(KeyError):  # another question made room meanwhile
            service.told.popitem(last=False)
    results = {u["subject"]: u["result"] or {} for u in service.jobs.results(int(of["id"]))}
    how = _how(of, [results.get(f) or {} for f in goes or folders])
    albums = (1 if part is not None else _albums_in(service, of, goes)) if goes else 0
    later, more = _later_told(service, way, [first[f] for f in goes])
    source = service.libraries.found(int(of["params"]["library"])) or {}
    came_from = Path(str(source.get("folder") or "")).name
    if how == "sort" and all((results.get(f) or {}).get("into") is None for f in goes):
        # Sorted out where it is: back into the folder itself.
        came_from = (goes[0].rpartition("/")[2] or came_from) if len(goes) == 1 else ""
    when = service.undo.about(int(of["id"]), goes[0])[0] if len(goes) == 1 else None
    return {
        "how": how,
        "albums": albums,
        "title": _title_of(service, way, of, goes or [folder or ""], part, results)
        if albums == 1 or (folder is not None and not goes)
        else None,
        "files": _files_of(service, of, goes, part, how),
        "from": came_from or None if how != "back" else None,
        "what": _wrote_to(service, of, goes or folders),
        # Whether tags were typed for it, which go with a copy.
        "typed": "edit" in (of["params"].get("what") or []),
        "when": when or of.get("started") or of["created"],
        "later": later,
        "more": more,
        "stays": [
            {"title": _title_of(service, way, of, [f], None, results), "why": why}
            for f, why in islice(stays.items(), LISTED)
        ],
        "seen": seen,
    }


def _how(of: Mapping[str, Any], results: Sequence[Mapping[str, Any]]) -> str:
    """What an Undo does: deletes copies (of quarantined files: aside), moves albums or sorted
    songs back, or gives files back what they had."""
    params = of["params"]
    modes = {str(r.get("mode")) for r in results if r.get("mode")}
    if not modes:  # nothing of it is written yet
        modes = {m for m, key in (("copy", "copies"), ("move", "moves")) if params.get(key)}
    if "copy" in modes:
        return "aside" if params.get("quarantine") else "copy"
    if any(r.get("loose") for r in results):
        return "sort"
    return "move" if "move" in modes else "back"


def _files_of(
    service: ApplyService,
    of: Mapping[str, Any],
    folders: Sequence[str],
    part: Part | None,
    how: str,
) -> int | None:
    """How many files an Undo deletes, or moves back; None for one that does neither."""
    number = int(of["id"])
    if how == "back":
        return None
    if how in ("copy", "aside"):
        ids = part.records if part is not None else None
        return sum(service.undo.copied(number, f, ids) for f in folders)
    if part is not None:
        return len({before for before, _ in service.undo.sources(part.own) if before})
    back = service.undo.goes_back(number)
    return sum(back.get(f, 0) for f in folders)


def _staying(
    service: ApplyService, of: Mapping[str, Any], folders: Sequence[str], part: Part | None
) -> dict[str, str]:
    """Which of these albums can't go back at all, and why, as far as that shows in a moment: a
    copy whose original is gone, or an old folder that is another album's now; not where that
    album goes back by the same Undo, before it (in this order)."""
    from . import replay

    out: dict[str, str] = {}
    library = service.libraries.found(int(of["params"]["library"]))
    if library is None:
        return out
    root, until = Path(library["folder"]), time.monotonic() + LOOKS
    written_since = service.undo.written_since(int(of["id"]))
    before: dict[str, list[dict[str, Any]]] = {}  # the records of those that go back before

    def now_of(folder: str, records: list[dict[str, Any]]) -> Callable[[dict[str, Any]], str]:
        if not written_since:
            return undoing.where_now
        writes = since(service, of, [folder], part, along=True)[folder].later
        theirs = [r for job, at in writes for r in service.undo.bare(job, at)]
        return replay.now_of(records, theirs) if writes else undoing.where_now

    @cache
    def leaves(folder: str) -> set[str]:
        """Where the music is that goes back with an album."""
        records = before[folder]
        now = now_of(folder, records)
        return {now(r) for r in records if undoing.goes_back(r)}

    def in_the_way(folder: str, records: list[dict[str, Any]]) -> Path | None:
        back, leave = service.undo.back(int(of["id"]), folder), set[str]()
        stayed = (service.jobs.result(int(of["id"]), folder) or {}).get("stayed")
        given = records, root / folder, stayed, back, now_of(folder, records)
        while (way := undoing.in_the_way(*given, leave)) is not None:
            looked = takewhile(lambda _: time.monotonic() < until, reversed(before))
            others = (f for f in looked if str(way) in leaves(f))
            if (goes := next(others, None)) is None:
                return way
            leave |= leaves(goes)
        return None

    def look(folder: str) -> str:
        ids = part.records if part is not None else None
        records = service.undo.bare(int(of["id"]), folder, ids)
        if undoing.copies(records):
            known = [str(r["detail"].get("of") or "") for r in records if r["action"] == "copy"]
            there = all(os.path.isfile(path) for path in known)
            return "" if there else _only_copy(service, of, folder, part)
        loose = (service.jobs.result(int(of["id"]), folder) or {}).get("loose")
        if not loose and (root / folder).is_dir() and (way := in_the_way(folder, records)):
            return undoing.taken(way, folder)
        before[folder] = records
        return ""

    for folder in folders:
        if len(folders) > 1 and time.monotonic() > until:
            break
        # One that can't be looked at now says so as its turn comes.
        if why := alone(partial(look, folder), lambda _: "", log, LOOKED, int(of["id"]), folder):
            out[folder] = why
    return out


def _title_of(
    service: ApplyService,
    way: _Way,
    of: Mapping[str, Any],
    folders: Sequence[str],
    part: Part | None,
    results: Mapping[str, Mapping[str, Any]],
) -> str:
    """What an album of a job is called: by the folder it has now, else the one it had; or, of
    a folder that several came out of, that folder."""
    folder, here = folders[0], (int(of["params"]["library"]), folders[0])
    if part is not None:
        return _called(service, [part.home])[0]
    left = _albums_left(service, way.each, of, folder, results.get(folder) or {})
    if left is not None and len(set(left)) > 1:
        return _last_of(folder)
    return _called(service, [*(way.now(of, folder, at) for at in left or ()), here])[0]


def _called(service: ApplyService, homes: Sequence[tuple[int, str]]) -> tuple[str, str | None]:
    """An album's title and artist as the screens show them, by the first of these folders it is
    found in; else the folder's own name."""
    for library, folder in homes:
        named = alone(
            partial(service.libraries.named_one, library, folder),
            lambda _: None,
            log,
            "An album couldn't be named",
            library,
            folder,
        )
        if named and named.get("title"):
            return str(named["title"]), named.get("artist") or None
    return _last_of(homes[0][1]), None


def _last_of(folder: str) -> str:
    return folder.rstrip("/").rpartition("/")[2] or "The library’s own folder"


def _later_told(
    service: ApplyService, way: _Way, each: Iterable[Sequence[Before]]
) -> tuple[list[dict[str, Any]], int]:
    """What was written later to the albums an Undo is asked of, and goes first, by the album it
    was written to, each newest first; and how many albums more than are listed."""
    found: dict[tuple[int, str], dict[tuple[int, str], Write]] = {}
    for before in each:
        # By the folder each album had then, and was given by each write since.
        at: dict[tuple[int, str], dict[tuple[int, str], Write]] = {}
        for one in sorted(before, key=lambda b: b.write.began):
            write = one.write
            so_far = {**at.pop((write.library, write.folder), {}), one.key: write}
            homes = {one.part.home} if one.part is not None else way.each.where(write)
            for home in sorted(homes):
                at[home] = {**at.get(home, {}), **so_far}
        for home, writes in at.items():
            found[home] = {**found.get(home, {}), **writes}
    acts: dict[int, str] = {}
    out = []
    for home, writes in islice(found.items(), LISTED):
        title, artist = _called(service, [home])
        told = []
        for write in sorted(writes.values(), key=lambda w: -w.began):
            if write.job not in acts:
                acts[write.job] = act_of(
                    way.job(write.job) or {"name": {"act": "Write", "what": "changes"}}
                )
            when = service.undo.about(write.job, write.folder)[0]
            told.append({"job": write.job, "act": acts[write.job], "when": when})
        out.append({"title": title, "artist": artist, "writes": told})
    return out, max(len(found) - LISTED, 0)


async def put_back(
    request: web.Request,
    of: dict[str, Any],
    folder: str | None = None,
    album: Mapping[str, Any] | None = None,
    along: int | None = None,
) -> web.Response:
    """What an apply job changed put back by a job of its own, or why it can't be. album: of
    the albums the job wrote to a folder, this one alone ({"library", "folder"}). along: what was
    written to an album since goes first, as far as the question before named it ("seen", there);
    without it, an album whose later changes can't stay is left as it is. Of a job that is still
    under way the service keeps the request, and puts back what is written once it is
    (keep_undo)."""
    service = request.app[APPLY_KEY]
    try:
        folder, asked = await asyncio.to_thread(_asked_by, service, of, folder, album, along)
        if of["state"] in UNDER_WAY:
            began = await keep_undo(request, service, of, folder, album, asked)
            if began is None:
                shown = service.jobs.get(of["id"])
                return web.json_response({"job": shown, "later": 0, "stays": []}, status=202)
            job, later, stays = began
        else:
            job, later, stays = await begin_undo(service, of, folder, album, asked)
    except CantUndo as cant:
        return refuse(cant.error, str(cant), cant.status)
    service.poke(request)
    # later: albums changed since, left as they are until that is undone, each named by its
    # folder, with what is to be undone first (stays).
    return web.json_response(
        {"job": service.jobs.get(job), "later": later, "stays": stays}, status=202
    )


async def keep_undo(
    request: web.Request,
    service: ApplyService,
    of: dict[str, Any],
    folder: str | None,
    album: Mapping[str, Any] | None,
    along: Along | None = None,
) -> tuple[int, int, list[dict[str, str]]] | None:
    """An Undo asked for of a job that hasn't ended. The whole job: it is stopped, and what it
    has written is put back once the album it is on is written (at once where it waits or is
    paused). One album: where that is written already, put back now; where it isn't begun, it
    is left out of the job; where the job is on it, put back once it is written. Returns the
    Undo begun, or None where it is kept for later."""
    number, scheduler = int(of["id"]), request.app[SCHEDULER_KEY]
    asked = service.jobs.undo_asked(number)
    if folder is None:
        asked["all"] = True
        asked.pop("along", None)
        if along is not None:
            asked["along"] = along.kept()
        service.jobs.keep_undo(number, asked)
        await scheduler.change(number, "cancel")
        return None
    unit = service.jobs.unit_of(number, folder)
    if unit is not None and unit[1] == "pending":
        if album is None and folder not in scheduler.current.get(number, ()):
            why = "It was put back before it was written."
            service.jobs.unit_finished(number, unit[0], "done", {"state": "nothing", "reason": why})
            scheduler.poke()
            return None
        item = {"folder": folder, **({"album": dict(album)} if album is not None else {})}
        others = [
            i
            for i in asked.get("items", [])
            if (i["folder"], i.get("album")) != (folder, item.get("album"))
        ]
        if along is not None:
            item["along"] = along.kept()
        asked["items"] = [*others, item]
        service.jobs.keep_undo(number, asked)
        return None
    return await begin_undo(service, of, folder, album, along)


async def undo_asked(service: ApplyService, number: int) -> None:
    """The Undos kept for a job, begun for what is written now: all of it once the job has
    stopped, an album once its unit is done. Asked again at each unit's end, at the job's
    stop, and at the service's start."""
    async with service.asking:
        of = service.jobs.get(number)
        asked = service.jobs.undo_asked(number)
        if of is None or of["kind"] != "apply" or not asked:
            return
        ended = of["state"] in ("cancelled", "finished")
        now: list[dict[str, Any]] = []
        later: list[dict[str, Any]] = []
        if asked.get("all") and ended:
            now.append({"along": asked.get("along")})
        for item in asked.get("items", []):
            unit = service.jobs.unit_of(number, item["folder"])
            (now if ended or unit is None or unit[1] != "pending" else later).append(item)
        for item in now:
            try:
                along = Along.of(item["along"]) if item.get("along") else None
                if along is not None:
                    along = along.now(service.jobs.now_called(number, along.units))
                await begin_undo(service, of, item.get("folder"), item.get("album"), along)
            except CantUndo as cant:
                log.info("Job %d: an Undo kept for it came to nothing: %s", number, cant)
            except Exception:
                log.exception("Job %d: an Undo kept for it couldn't be begun", number)
        keep: dict[str, Any] = {k: asked[k] for k in ("all", "along") if k in asked and not ended}
        service.jobs.keep_undo(number, {**keep, "items": later} if keep or later else None)


async def begin_undo(
    service: ApplyService,
    of: dict[str, Any],
    folder: str | None,
    album: Mapping[str, Any] | None,
    along: Along | None = None,
) -> tuple[int, int, list[dict[str, str]]]:
    """The job that puts back what an apply job wrote, and how many albums it leaves as they
    are for what was written on top of them, each named with what is to be undone first;
    CantUndo where there is nothing to put back. along: that goes first, as it was named."""
    folders = service.undo.folders(of["id"])
    if folder is not None:
        folders = [f for f in folders if f == folder]
    if not folders:
        raise CantUndo("nothing", ALBUM_BACK if folder is not None else ALL_BACK)

    part = None
    if album is not None:
        part = await asyncio.to_thread(
            album_part, service, of, folders[0], int(album["library"]), str(album["folder"])
        )
        if not part.records:
            raise CantUndo("nothing", NOT_IN_IT)

    named: dict[str, str] = {}

    def looked_at() -> tuple[dict[str, str], str]:
        """Those written to since, and what is to go first; and why the only copy of one album
        isn't deleted."""
        later: dict[str, str] = {}
        # Of one album alone, another of the same run may have been written on top of it.
        since_then = folder is not None or service.undo.written_since(of["id"])
        if along is not None:
            # Said to stay, it does, whatever became possible since; and why is as it was said.
            later = {f: along.stays[f] for f in folders if f in along.stays}
            named.update(later)
        if along is not None and since_then:
            with at_once(service.proposals.conn):
                way = _Way.of(service, len(folders))
                for f in (f for f in folders if f not in later):
                    if not all(along.allows(service, f, b) for b in way.first(of, f, part)):
                        later[f] = named[f] = AGAIN_SINCE
        elif since_then:
            after = since(service, of, folders, part)
            later = {f: _first(service, after[f], part) for f in folders if not after[f].apart}
            named.update({f: _stay(service, after[f]) for f in later})
        why = ""
        if folder is not None and not later:
            # Looked at whole as its turn comes; here only as far as a click can wait for.
            why = _only_copy(service, of, folders[0], part)
        return later, why

    later, why = await asyncio.to_thread(looked_at)
    stays = [{"folder": f, "why": named.get(f, w)} for f, w in later.items()]
    began: list[int] = []
    refused: CantUndo | None = None
    if later and part is None:
        # A folder taken apart: the albums nothing was written to since go back, the others stay;
        # not of one that was said to stay.
        some = [f for f in later if along is None or f not in along.stays]
        for f, (clean, rest) in (
            await asyncio.to_thread(_by_album, service, of, some, along)
        ).items():
            stays = [s for s in stays if s["folder"] != f] + rest
            for there in clean:
                try:
                    job, _, _ = await begin_undo(service, of, f, there, along)
                except CantUndo as cant:
                    # As its original is gone: the others go all the same.
                    stays.append({"folder": str(there["folder"]), "why": str(cant)})
                    refused = refused or cant
                else:
                    began.append(job)
            later.pop(f)
            folders = [other for other in folders if other != f]  # its albums have theirs
    folders = [f for f in folders if f not in later]
    if not folders and began:
        return began[0], len(stays), stays
    if not folders:
        raise refused or CantUndo("later", next(iter(later.values())))
    if why:
        raise CantUndo("original", why)
    params = {
        "library": of["params"]["library"],
        "of": of["id"],
        "albums": len(folders),
        "what": _wrote_to(service, of, folders),
        **(
            {"album": _album(part)}
            if part is not None
            else {"groups": _albums_in(service, of, folders)}
        ),
        **_as_it_was_written(of),
        **({"along": along.seen} if along is not None else {}),
        # A message is sent of it where one was of what it takes back (messages.told).
        **({} if str(of["library"]).endswith(":you") else {"tell": True}),
    }
    # Its Undo is what the user waits for: on the queue for that, beside the library's long jobs
    # (hours of copying), and only for work on its own albums (the scheduler holds each album).
    library = of["params"]["library"]
    queue = f"{library}:you"
    waits = _behind(service, library, [*folders, *([str(album["folder"])] if album else [])])
    if waits:
        params["waits"] = waits
    # Pressed twice: the job the first press made is the answer to the second (no await since
    # looking, so none can be queued in between).
    for waiting in service.jobs.unfinished():
        its = waiting["params"]
        same = all(its.get(k) == params.get(k) for k in ("of", "album", "groups"))
        same = same and (its.get("along") is None) == (along is None)
        # Of these albums, not of others of the same run.
        if (
            waiting["kind"] == "undo"
            and same
            and service.jobs.subjects(int(waiting["id"])) == set(folders)
        ):
            if along is not None:
                service.jobs.may_go_first(int(waiting["id"]), along.named, along.seen)
            return int(waiting["id"]), len(stays), stays
    with whole(service.proposals.conn):
        number = service.jobs.add(queue, "undo", folders, params)
        if along is not None:
            service.jobs.may_go_first(number, along.named, along.seen)
    return number, len(stays), stays


def _only_copy(service: ApplyService, of: Mapping[str, Any], folder: str, part: Part | None) -> str:
    """Why the copy a job made of an album would stay, as far as a few reads of its files tell,
    each found where later writes took it; '' where it would go, or none was made."""
    records = service.undo.bare(int(of["id"]), folder, part.records if part is not None else None)
    library = service.libraries.found(int(of["params"]["library"]))
    if library is None or not undoing.copies(records):
        return ""
    again = None
    if writes := since(service, of, [folder], part, along=True)[folder].later:
        from . import replay

        theirs = [r for job, at in writes for r in service.undo.bare(job, at)]
        records, again = replay.beneath(records, theirs)
    of_it = copied_from(service, library, int(of["id"]), folder)
    return undoing.only_copy(records, of_it, again=again)


def _by_album(
    service: ApplyService,
    of: Mapping[str, Any],
    folders: Sequence[str],
    along: Along | None = None,
) -> dict[str, tuple[list[dict[str, Any]], list[dict[str, str]]]]:
    """Of folders that a job took apart into several albums and that something was written to
    since: the albums of it that nothing was written to since, which can go back by themselves,
    and the others, each with what is to be undone first. Only where some can go back. along:
    those go back too whose later writes are all named there."""
    out: dict[str, tuple[list[dict[str, Any]], list[dict[str, str]]]] = {}
    for folder in folders:
        result = service.jobs.result(int(of["id"]), folder) or {}
        if not (result.get("split") or result.get("loose") or result.get("groups")):
            continue  # one album, though a track of it was in another album's folder
        clean: list[dict[str, Any]] = []
        rest: list[dict[str, str]] = []
        places = since(service, of, [folder])[folder].places
        for library, at in dict.fromkeys(places):
            part = album_part(service, of, folder, int(library), at)
            if not part.records:
                continue
            after = since(service, of, [folder], part)[folder]
            goes = after.apart
            if along is not None:
                with at_once(service.proposals.conn):
                    way = _Way.of(service, 1).first(of, folder, part)
                    goes = all(along.allows(service, folder, b) for b in way)
            if goes:
                clean.append({"library": int(library), "folder": at})
            elif along is not None:
                rest.append({"folder": at, "why": AGAIN_SINCE})
            else:
                rest.append({"folder": at, "why": _first(service, after, part)})
        if clean and rest:
            out[folder] = (clean, rest)
    return out


def _behind(service: ApplyService, library: int, folders: Collection[str]) -> list[str]:
    """What else is under way on these albums just now, in words (a Rename of 3 albums): an
    Undo of them goes on once it has ended."""
    marks = ", ".join("?" * len(folders))
    rows = service.jobs.conn.execute(
        "SELECT DISTINCT j.id FROM jobs j JOIN units u ON u.job_id = j.id"  # noqa: S608
        " WHERE (j.library = ? OR j.library LIKE ?) AND j.state IN ('queued', 'running', 'paused')"
        f" AND u.state = 'pending' AND u.subject IN ({marks}) ORDER BY j.id",
        (str(library), f"{library}:%", *folders),
    ).fetchall()
    out: list[str] = []
    for (number,) in rows:
        job = service.jobs.get(int(number))
        if job is not None and isinstance(job.get("name"), dict):
            out.append(said(job["name"]))
    return list(dict.fromkeys(out))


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
    app.router.add_get(r"/api/jobs/{job:\d+}/undo", undo_question)
    app.router.add_get(r"/api/libraries/{id:\d+}/album/changes", album_changes)
    app.router.add_get("/api/undo", undo_space)
    app.router.add_post("/api/undo/clear", clear_undo)
