# SPDX-License-Identifier: GPL-3.0-or-later
"""Proposals: what matching found for each album, and what the user chose (Phase 5;
roadmap M2, M4, M6; the wiki's Architecture page, section 3).

A match job runs over every album not matched yet, and those a busy service
made fail before. Each album's proposal keeps its ranked candidates and why,
and its state:

- sure: chosen without asking, waiting in Identify for the user to use it (decision 0079),
  or its tags written as soon as the match ends where the setting says so (decision 0041)
- review: waiting for the user to pick, paste a link or skip
- picked: chosen by the user; its tags are written next (Use, decision 0079)
- up to date: its tags already are what the chosen release gives
- skipped, failed (a service didn't answer; tried again next time), empty
- working: a pick or a pasted link is being looked up

A pick runs on a second worker for the library, so it doesn't wait behind a
long match, and its requests count as ones the user waits for.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import itertools
import json
import logging
import math
import os
import re
import sqlite3
import statistics
import threading
import time
from collections import Counter
from collections.abc import (
    Awaitable,
    Callable,
    Collection,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import dataclass, replace
from dataclasses import field as dataclass_field
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Any

from aiohttp import web

from . import beside, profiles
from .alone import alone
from .answers import worked_out
from .arranging import settled
from .body import (
    LOOSE,
    NO_LIBRARY,
    NO_PROFILE,
    NO_PROPOSAL,
    UNEXPECTED,
    album_is,
    read_json,
    refuse,
    why_held,
)
from .checks import LOSSLESS, describe
from .choosing import there
from .counting import BROKEN_SAYS, COULDNT_SAYS, stands_as, tally
from .db import once_over, whole
from .jobs import SCHEDULER_KEY, Hooks, Jobs, plain, vanished
from .keys import KeyService
from .library import Libraries, disc_groups
from .loose import Limits
from .matching import FIELDS, LEFT_ALONE, NAMING, path_for
from .outside import USER_AGENT
from .piles import said_since
from .plugins import PluginService
from .settings import Settings, asked
from .sources import used

if TYPE_CHECKING:
    from .loose_rows import LooseBook

log = logging.getLogger(__name__)

# The distance below which a match is chosen without asking: a setting (decision 0041),
# 0.04 by default (0007, beets' strong match), at most 0.25, where beets' medium
# recommendation ends (beets 2.15.0, config_default.yaml: medium_rec_thresh).
THRESHOLD = 0.04
HIGHEST = 0.25
THRESHOLD_KEY = "match.threshold"
# What a sure match does: waits in the preview (the default, 0021), or is applied as soon
# as the match ends (0041).
SURE = ("preview", "apply")
SURE_KEY = "match.sure"
# Two albums that would be renamed into one folder, copies of one release (decision 0075):
# leave one where it is (the default), keep them apart, or wait for the user.
SAME = ("leave", "apart", "wait")
# A fourth choice until decision 0122, which put both into one folder. Rename kept them apart
# all the same (0108), which is what a profile or a choice from before means now.
TOGETHER = "together"
SAME_KEY = "match.same_folder"
# What a profile says of loose tracks (decision 0128): the limits of loose.Limits, in order.
LIMIT_KEYS = ("loose.files", "loose.share", "loose.sure")
# Why a match takes an album, in the order a plan names them: "again" for albums the user
# chose to match again, from the Library page (Phase 12).
REASONS = ("new", "changed", "failed", "skipped", "again")
# The naming template as the approved design shows it (a library profile, Settings → Profiles).
TEMPLATE = "%albumartist%/%year% - %album%/%track% %title%"
IN_PREVIEW = ("sure", "picked", "edited")
# A proposal still holding what a sound or lyrics run found for its album: waiting to be
# written, or being written. Once neither, what was found was written, undone or
# discarded (rc.20 findings).
WAITS = ("edited", "editing", "applying")


def as_it_waits(found: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """An album as it is before an action's finds are put on it: what Discard goes back to.
    Where another action's finds wait already, what it was before those is kept too: Undo,
    once both are written, goes back to that (decision 0082)."""
    if found is None:
        return None
    before = {"state": found["state"], "chosen": found["chosen"]}
    if found["state"] == "edited":
        before["pre_edit"] = (found.get("detail") or {}).get("pre_edit")
    return before


def found_again(
    conn: sqlite3.Connection, library: int, folder: str, chosen: Mapping[str, Any] | None
) -> None:
    """What a sound or lyrics run found for an album, its writing undone or its proposal
    discarded: kept, and proposed again by the next run the user starts, never by itself
    (rc.20 findings). Any other change written or discarded leaves it as it is."""
    if (chosen or {}).get("sound"):
        conn.execute(
            "UPDATE sound SET state = 'again' WHERE library_id = ? AND folder = ?"
            " AND state = 'proposed'",
            (library, folder),
        )
    if (chosen or {}).get("lyrics"):
        conn.execute(
            "UPDATE lyrics SET state = 'again' WHERE library_id = ? AND folder = ?"
            " AND state = 'proposed'",
            (library, folder),
        )


# What is kept of a mixed folder that its rows are made of, beside what was found for it.
ROWS_OF = ("says", "done", "after", "went_as", "faults", "fault_songs", "twins", "came")
_ROWS_OF = ", ".join(f"'{k}', json_extract(detail, '$.{k}')" for k in ROWS_OF)

# What the Preview page holds and applies: what Library's actions found (decision 0079).
PREVIEWED = ("edited",)
# The states whose release Use writes (decision 0079).
USABLE = ("sure", "picked", "edited")
# Where an album is shown (decision 0079): Identify holds the albums not identified yet,
# Library the rest. These states keep an album in Identify: what a match found waits there
# for Use, a pick or a match is under way, or nothing was found.
IDENTIFYING = ("sure", "review", "picked", "working", "skipped", "failed", "empty", "left")


def is_stuck(found: Mapping[str, Any] | None) -> bool:
    """Whether an album whose release was used couldn't be written (decision 0105): it says
    so, and why, rather than being among the sure ones again."""
    return bool(
        found and found["state"] in USABLE and (found.get("detail") or {}).get("apply_error")
    )


# States in which an album is being looked up, edited or written.
UNDER_WAY = ("working", "editing", "applying")
# The newest match that is to leave an album alone, in its detail: the user picked a release
# for it, used one or edited it after that match was asked for, and before it came to it.
SPARED = "spared"
# The words typed for a written album whose look-up failed; and what a look-up that failed
# leaves in an album's detail, gone once one goes well.
SINCE = "said_since"
_FAILED = ("error", "look_failed", SINCE)
# A folder of Identify whose release was found, or is to be picked: what a check finds new or
# changed in it since is told.
FOUND = ("sure", "review", "picked")


def place(found: Mapping[str, Any] | None, matched: bool) -> str:
    """'identify' or 'library' for an album: its proposal (None if it was never matched)
    and whether its files name a MusicBrainz release. While an album is written, it stays
    where it was when the writing was asked for; while it is edited, where it was before."""
    if found is None:
        return "library" if matched else "identify"
    state, detail = found["state"], found.get("detail") or {}
    if state in IDENTIFYING:
        return "identify"
    if state == "applying":
        at = detail.get("at")
        if at in ("identify", "library"):
            return str(at)
        return "identify" if detail.get("was") in IDENTIFYING else "library"
    if state in ("editing", "edited"):
        before = detail.get("pre_edit") or {}
        rest = {k: v for k, v in detail.items() if k != "pre_edit"}
        if before.get("state") in (None, "editing", "edited"):
            # No proposal before, or an edit on top of another: what it was is unknown.
            chosen = before.get("chosen") or found.get("chosen") or found.get("brief") or {}
            known = matched or chosen.get("release") or rest.get("added")
            return "library" if known else "identify"
        was = {"state": before["state"], "chosen": before.get("chosen"), "detail": rest}
        return place(was, matched)
    if state == "applied":
        # A proposal in full, or as the lists keep it (its brief).
        release = (found.get("chosen") or {}).get("release") or (found.get("brief") or {}).get(
            "release"
        )
        # Written by hand with no release: it stays in Identify until the user adds it. Copied
        # (decision 0092), it is the copy that waits there, in the library; the album it was
        # copied from is in the library as far as that folder goes.
        known = release or detail.get("added") or detail.get("copied") or matched
        return "library" if known else "identify"
    return "library"


# The states whose chosen release a change of players reshapes: not yet applied.
RESHAPED = ("sure", "picked", "edited", "up to date")
DONE = (
    "left",
    "sure",
    "picked",
    "up to date",
    "skipped",
    "review",
    "working",
    "empty",
    "applying",
    "applied",
    "editing",
    "edited",
)
# A MusicBrainz ID, with what its link says it is of: a release, its album (a release group),
# a recording and so on; nothing for an ID alone.
_RELEASE = re.compile(
    r"(?:([a-z-]+)/)?([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


_LINK = re.compile(r"https?://\S{1,300}")


NOT_A_RELEASE = (
    "that isn’t a MusicBrainz release, or a link to one such as https://musicbrainz.org/release/…."
)


ALBUM_LINK = (
    "that is the link of an album with several releases. Open one of its releases on "
    "MusicBrainz and paste that link."
)


def not_a_release(text: str) -> web.Response:
    """Why nothing can be looked up by what was pasted (release_id)."""
    found = _RELEASE.search(text.lower())
    if found and found.group(1) == "release-group":
        return refuse("album link", ALBUM_LINK, 422)
    return refuse("link", NOT_A_RELEASE, 422)


def release_id(text: str, candidates: Sequence[Mapping[str, Any]] = ()) -> str | None:
    """The release to look up: a MusicBrainz release ID, from its link or alone; one of
    the album's candidates, from whichever source; or another source's link, which the
    worker hands to every switched-on source (Phase 10). None if it is none of these."""
    text = text.strip()
    found = _RELEASE.search(text.lower())
    if found and found.group(1) in (None, "release"):
        return found.group(2)
    if found and (found.group(1) == "release-group" or "musicbrainz.org/" in text.lower()):
        return None  # an album's, a recording's or an artist's
    if any(c.get("release") == text for c in candidates):
        return text
    return text if _LINK.fullmatch(text) else None


# A proposal whole, as the store reads it from its two tables, and how it is given.
WHOLE = (
    "SELECT p.id, p.library_id, p.folder, p.state, p.updated, p.detail, x.kept, x.candidates,"
    " x.chosen FROM proposals p JOIN proposal_parts x ON x.id = p.id"
)
_GIVEN = ("id", "library", "folder", "state", "updated", "detail", "kept", "candidates", "chosen")
# What of a proposal's detail is large, or can be, and stands apart with its candidates and
# changes (decision 0100): what AcoustID heard of each file and how well, and what the album had
# before an edit, a pick or a pair. The lists get a mark in its place, with the little they need
# of it.
LARGE = ("heard", "scores", "pre_edit", "before", "before_edit", "before_pick", "pair_chosen")
MARK = "_kept"
# The mark of an album being edited: its changes from before are those the store still has.
AS_IT_IS = "_as_it_is"


def _marked(key: str, large: Mapping[str, Any]) -> dict[str, Any]:
    """What the lists get in place of a large part."""
    if key in ("heard", "scores"):
        return {MARK: True}
    if key == "pair_chosen":
        return {MARK: True, "release": large.get("release"), "to": destinations(_part(large, 0))}
    chosen = large.get("chosen")
    return {
        MARK: True,
        "state": large.get("state"),
        "chosen": {"release": chosen.get("release")} if chosen else None,
    }


def _apart(detail: Any) -> tuple[Any, dict[str, Any], list[str]]:
    """A proposal's detail as the lists get it; its large parts; and those it only has the
    mark of, as one from a list does, which stay as they are kept."""
    if not isinstance(detail, Mapping):
        return detail, {}, []
    light, large, same = dict(detail), {}, []
    for key in LARGE:
        value = detail.get(key)
        if not isinstance(value, Mapping) or not value:
            continue
        if value.get(MARK):
            same.append(key)
        else:
            large[key], light[key] = value, _marked(key, value)
    return light, large, same


def _apart_now(how: Any) -> Any:
    """A choice for two copies, as it counts now (decision 0122)."""
    return "apart" if how == TOGETHER else how


def _quiet(_library: int | None = None) -> None:
    """A store's change, told to no one: until the service wires it (events.py)."""


class Proposals:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        # Told of each library whose proposals change (events.py).
        self.changed: Callable[[int | None], None] = _quiet
        # How many changes since the service started: two in one second are told apart.
        self.changes = 0
        # How often what was found for each folder of loose tracks was written in this process:
        # a folder worked out from it is kept while this is the same (loose_rows).
        self.found_rev: dict[int, int] = {}
        # The libraries whose changes a thread holds back until it has done (together).
        self._quiet = threading.local()

    def touched(self, library: int) -> None:
        """Something the lists read beside the proposals changed: the copies the user keeps."""
        self._told(library)

    def told(self, library: int) -> None:
        """The lists changed by something other than a proposal, such as a file no longer
        listed among those that can't be read."""
        self._told(library)

    def _told(self, library: int | None) -> None:
        held: set[int | None] | None = getattr(self._quiet, "held", None)
        if held is not None:
            held.add(library)
            return
        self.changes += 1
        if not once_over(self.conn, (id(self), library), partial(self._tell, library)):
            self.changed(library)

    def _counted(self) -> None:
        """A change no one is told of, which the lists' marks count."""

        def count() -> None:
            self.changes += 1

        count()
        once_over(self.conn, (id(self), "counted"), count)

    def _tell(self, library: int | None) -> None:
        self.changes += 1
        self.changed(library)

    @contextlib.contextmanager
    def together(self) -> Iterator[None]:
        """Many folders are changed one after the other: what they come to is told once, to
        each library, when the last is done. Every telling makes each open page read its lists
        again, and with a hundred folders that is a hundred times. Inside one already, the
        outer one tells."""
        if getattr(self._quiet, "held", None) is not None:
            yield
            return
        self._quiet.held = set()
        try:
            yield
        finally:
            held, self._quiet.held = self._quiet.held, None
            for library in sorted(held, key=lambda n: -1 if n is None else n):
                self._told(library)

    def _of(self, proposal: int) -> int | None:
        """The library a proposal belongs to."""
        row = self.conn.execute(
            "SELECT library_id FROM proposals WHERE id = ?", (proposal,)
        ).fetchone()
        return int(row[0]) if row else None

    def keep(
        self,
        library: int,
        folder: str,
        state: str,
        candidates: list[Any],
        chosen: Any,
        detail: Any,
        job: int | None,
        found: Mapping[str, Any] | None = None,
    ) -> None:
        """found: what was found for each track of a folder of loose ones (decision 0097)."""
        light, large, same = _apart(detail)
        with whole(self.conn):
            row = self.conn.execute(
                "INSERT INTO proposals (library_id, folder, state, job_id, updated, brief, detail)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (library_id, folder) DO UPDATE SET state = excluded.state,"
                " job_id = excluded.job_id, updated = excluded.updated, brief = excluded.brief,"
                " detail = excluded.detail RETURNING id",
                (
                    library,
                    folder,
                    state,
                    job,
                    _now(),
                    json.dumps(_brief(candidates, chosen)),
                    json.dumps(light),
                ),
            ).fetchone()
            self.conn.execute(
                "INSERT INTO proposal_parts (id, candidates, chosen, sorted, kept)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET"
                " candidates = excluded.candidates, chosen = excluded.chosen,"
                " sorted = excluded.sorted, kept = excluded.kept",
                (
                    row[0],
                    json.dumps(candidates),
                    json.dumps(chosen) if chosen is not None else None,
                    json.dumps(found) if found is not None else None,
                    self._kept(int(row[0]), large, same),
                ),
            )
            self._found_anew(int(row[0]))
        self._told(library)

    def _kept(self, proposal: int, large: dict[str, Any], same: list[str]) -> str | None:
        """The large parts of a detail to keep: those given, and those only marked in it."""
        if same:
            row = self.conn.execute(
                "SELECT kept FROM proposal_parts WHERE id = ?", (proposal,)
            ).fetchone()
            old = json.loads(row[0]) if row and row[0] else {}
            large = {**large, **{k: old[k] for k in same if k in old}}
        return json.dumps(large) if large else None

    def _detail(self, proposal: int, detail: Any) -> str:
        """An album's detail written: its large parts to their place, only where they are not
        there already. Gives what the lists get."""
        light, large, same = _apart(detail)
        had = self.conn.execute("SELECT detail FROM proposals WHERE id = ?", (proposal,)).fetchone()
        before = json.loads(had[0]) if had and had[0] else {}
        marked = {k for k in LARGE if isinstance(before, dict) and before.get(k)}
        if large or marked - set(same):
            self.conn.execute(
                "UPDATE proposal_parts SET kept = ? WHERE id = ?",
                (self._kept(proposal, large, same), proposal),
            )
        return json.dumps(light)

    def take_up(self, library: int, folders: Sequence[str]) -> None:
        """These albums are being edited from here, and what each waited with is kept for it:
        all at once, as thousands one by one would hold the screens up, and none read whole:
        their changes from before stay where they are until the edit writes its own."""
        with whole(self.conn):
            for folder in folders:
                row = self.conn.execute(
                    "SELECT id, state, detail, brief FROM proposals"
                    " WHERE library_id = ? AND folder = ?",
                    (library, folder),
                ).fetchone()
                if row is None:
                    self.keep(library, folder, "editing", [], None, {"pre_edit": None}, None)
                    continue
                proposal, state, text, brief = row
                detail = json.loads(text) if text else {}
                if state == "edited" or brief is None:
                    found = self.get(proposal) or {}
                    detail = {**found["detail"], "pre_edit": as_it_waits(found)}
                    self.set_state(proposal, "editing", detail)
                    continue
                release = json.loads(brief).get("release")
                before = {
                    MARK: True,
                    AS_IT_IS: True,
                    "state": state,
                    "chosen": {"release": release},
                }
                self.conn.execute(
                    "UPDATE proposals SET state = 'editing', detail = ?, updated = ? WHERE id = ?",
                    (json.dumps({**detail, "pre_edit": before}), _now(), proposal),
                )
        self._told(library)

    def found(self, proposal: int) -> dict[str, Any] | None:
        """What was found for each track of a folder of loose ones (decision 0097)."""
        row = self.conn.execute(
            "SELECT sorted FROM proposal_parts WHERE id = ?", (proposal,)
        ).fetchone()
        return dict(json.loads(row[0])) if row and row[0] else None

    def keep_found(self, proposal: int, found: Mapping[str, Any]) -> None:
        """What was found for each track, with more of it now (decision 0128). How often is kept
        with it (rev): a folder's rows say which they were worked out from, as the service may be
        stopped before they are worked out again."""
        with whole(self.conn):
            row = self.conn.execute(
                "SELECT json_extract(sorted, '$.rev') FROM proposal_parts WHERE id = ?", (proposal,)
            ).fetchone()
            more = {**found, "rev": int(row[0] or 0) + 1 if row else 1}
            self.conn.execute(
                "UPDATE proposal_parts SET sorted = ? WHERE id = ?", (json.dumps(more), proposal)
            )
            self._found_anew(proposal)

    def _found_anew(self, proposal: int) -> None:
        def count() -> None:
            self.found_rev[proposal] = self.found_rev.get(proposal, 0) + 1

        count()
        once_over(self.conn, (id(self), "found", proposal), count)

    def choose(self, proposal: int, chosen: Mapping[str, Any]) -> None:
        """What is to be written for a folder sorted out."""
        with whole(self.conn):
            self.conn.execute(
                "UPDATE proposals SET brief = ?, updated = ? WHERE id = ?",
                (json.dumps(_brief([], chosen)), _now(), proposal),
            )
            self._chosen(proposal, chosen)
        self._told(self._of(proposal))

    def _chosen(self, proposal: int, chosen: Any) -> None:
        self.conn.execute(
            "UPDATE proposal_parts SET chosen = ? WHERE id = ?",
            (json.dumps(chosen) if chosen is not None else None, proposal),
        )

    def counts(self, library: int) -> tuple[dict[str, int], str]:
        """How many proposals are in each state, and a mark that changes whenever one
        does: what the screens ask for while a run goes on (Phase 8)."""
        counts: dict[str, int] = {}
        latest, total, top = "", 0, 0
        for state, count, updated, highest in self.conn.execute(
            "SELECT state, COUNT(*), MAX(updated), MAX(id) FROM proposals"
            " WHERE library_id = ? GROUP BY state",
            (library,),
        ):
            counts[state] = count
            latest, total, top = max(latest, updated or ""), total + count, max(top, highest)
        return counts, f"{latest}|{total}|{top}|{self.changes}|" + ",".join(
            f"{k}:{v}" for k, v in sorted(counts.items())
        )

    def briefs(self, library: int, states: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        """Every proposal of a library, or those in these states, as the lists show it, from
        its kept summary; one written before the summary was kept gets it now."""
        marks = f" AND state IN ({', '.join('?' * len(states))})" if states else ""
        rows = self.conn.execute(
            "SELECT id, folder, state, detail, brief, updated, job_id FROM proposals"  # noqa: S608
            f" WHERE library_id = ?{marks} ORDER BY folder",
            (library, *states),
        ).fetchall()
        out = []
        fresh: list[tuple[str, int]] = []
        for pid, folder, state, detail, brief, updated, job in rows:
            if brief is None or json.loads(brief).get("v") != BRIEF_V:
                full = self.get(pid) or {}
                made = _brief(full.get("candidates") or [], full.get("chosen"))
                fresh.append((json.dumps(made), pid))
            else:
                made = json.loads(brief)
            out.append(
                {
                    "id": pid,
                    "folder": folder,
                    "state": state,
                    "detail": json.loads(detail) if detail else {},
                    "brief": made,
                    "updated": updated,
                    "job": job,
                }
            )
        if fresh:
            self.conn.executemany("UPDATE proposals SET brief = ? WHERE id = ?", fresh)
        return out

    def get(self, proposal: int) -> dict[str, Any] | None:
        row = self.conn.execute(f"{WHOLE} WHERE p.id = ?", (proposal,)).fetchone()
        return self._shown(row) if row else None

    def states(self, library: int) -> dict[str, str]:
        """Each proposal's state, by its album's folder."""
        return dict(
            self.conn.execute(
                "SELECT folder, state FROM proposals WHERE library_id = ?", (library,)
            ).fetchall()
        )

    def known(self, library: int, folder: str) -> dict[str, Any]:
        """What the lists get of a folder's detail: read for each folder a job is on, where
        the rest of its proposal isn't needed."""
        row = self.conn.execute(
            "SELECT detail FROM proposals WHERE library_id = ? AND folder = ?", (library, folder)
        ).fetchone()
        return dict(json.loads(row[0]) or {}) if row and row[0] else {}

    def standing(self, library: int, folder: str) -> tuple[str | None, int]:
        """An album's state, None without a proposal; and the newest match that is to leave
        it alone (SPARED), 0 for none."""
        row = self.conn.execute(
            f"SELECT state, json_extract(detail, '$.{SPARED}') FROM proposals"  # noqa: S608
            " WHERE library_id = ? AND folder = ?",
            (library, folder),
        ).fetchone()
        return (str(row[0]), int(row[1] or 0)) if row else (None, 0)

    def mark(self, library: int, marks: Mapping[str, Any], key: str) -> None:
        """One thing in the detail of each of these albums, by their folders, and no more of
        them read or written."""
        with whole(self.conn):
            self.conn.executemany(
                "UPDATE proposals SET detail = json_set(detail, '$.' || ?, json(?))"
                " WHERE library_id = ? AND folder = ?",
                [(key, json.dumps(value), library, folder) for folder, value in marks.items()],
            )
        self._counted()

    def job_of(self, proposal: int) -> int | None:
        """The job that found an album's proposal, if one did."""
        row = self.conn.execute("SELECT job_id FROM proposals WHERE id = ?", (proposal,)).fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def find(self, library: int, folder: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            f"{WHOLE} WHERE p.library_id = ? AND p.folder = ?", (library, folder)
        ).fetchone()
        return self._shown(row) if row else None

    def copied_as(self, library: int, to: str) -> list[str]:
        """The folders of a library's albums of which this one, in the library, is the copy."""
        return [
            str(row[0])
            for row in self.conn.execute(
                "SELECT folder FROM proposals WHERE library_id = ?"
                " AND json_extract(detail, '$.copied') = ?",
                (library, to),
            )
        ]

    def all(
        self, library: int, states: tuple[str, ...] = (), only: Collection[int] | None = None
    ) -> list[dict[str, Any]]:
        """Every proposal of a library whole, or those in these states, or only these: with
        thousands of albums, ask for no more than are needed, and for briefs or states where
        those do."""
        marks = f" AND state IN ({', '.join('?' * len(states))})" if states else ""
        found = self.conn.execute(
            f"SELECT id FROM proposals WHERE library_id = ?{marks} ORDER BY folder",  # noqa: S608
            (library, *states),
        ).fetchall()
        each = (self.get(int(row[0])) for row in found if only is None or row[0] in only)
        return [p for p in each if p is not None]

    def uploads(self) -> dict[str, set[str]]:
        """The covers uploaded for any library's albums, by where each album stands: the rest
        of what a proposal holds isn't read, as every library's together is large."""
        found: dict[str, set[str]] = {}
        for state, path in self.conn.execute(
            "SELECT DISTINCT p.state, json_extract(x.chosen, '$.cover_path') FROM proposals p"
            " JOIN proposal_parts x ON x.id = p.id WHERE x.chosen IS NOT NULL"
        ):
            if path:
                found.setdefault(str(state), set()).add(str(path))
        return found

    def set_state(self, proposal: int, state: str, detail: Any = None) -> None:
        if detail is None:
            self.conn.execute(
                "UPDATE proposals SET state = ?, updated = ? WHERE id = ?",
                (state, _now(), proposal),
            )
        else:
            with whole(self.conn):
                self.conn.execute(
                    "UPDATE proposals SET state = ?, detail = ?, updated = ? WHERE id = ?",
                    (state, self._detail(proposal, detail), _now(), proposal),
                )
        self._told(self._of(proposal))

    def loose(self, library: int) -> list[dict[str, Any]]:
        """The folders of loose tracks still in Identify: each one's number and folder, when it
        changed last, what its rows say, the jobs asked to write some of it, and what else is
        kept of it that its rows are made of (ROWS_OF, loose_rows.py)."""
        return [
            {
                "id": int(number),
                "folder": str(folder),
                "updated": str(updated),
                "loose": json.loads(loose),
                "asked": json.loads(asked) if asked else {},
                "of": json.loads(of),
                # Some of it was copied, and no job is on it: it can be done with.
                "over": bool(over),
            }
            for number, folder, updated, loose, asked, of, over in self.conn.execute(
                "SELECT id, folder, updated, json_extract(detail, '$.loose'),"  # noqa: S608
                f" json_extract(detail, '$.asked'), json_object({_ROWS_OF}), state = 'review'"
                " AND json_extract(detail, '$.went_to') IS NOT NULL"
                " FROM proposals WHERE library_id = ?"
                " AND state IN ('review', 'applying') AND json_extract(detail, '$.loose')"
                " IS NOT NULL ORDER BY folder",
                (library,),
            ).fetchall()
        ]

    def loose_folders(self, library: int) -> list[tuple[str, dict[str, Any]]]:
        """What the rows of each folder of loose tracks say, by the folder."""
        return [
            (str(folder), json.loads(loose))
            for folder, loose in self.conn.execute(
                "SELECT folder, json_extract(detail, '$.loose') FROM proposals WHERE"
                " library_id = ? AND state IN ('review', 'applying')"
                " AND json_extract(detail, '$.loose')"
                " IS NOT NULL AND NOT EXISTS (SELECT 1 FROM folder_hints h WHERE"
                " h.library_id = proposals.library_id AND h.folder = proposals.folder"
                " AND h.hint = 'whole')",
                (library,),
            ).fetchall()
        ]

    def keep_rows(
        self,
        found: Mapping[str, Any],
        loose: Mapping[str, Any],
        asked: Mapping[str, Any],
        over: Mapping[str, Any] | None = None,
    ) -> bool:
        """What the rows of a folder of loose tracks say, worked out from it as it was (found);
        not where something came to it meanwhile. over: what more is kept of one that is done
        with, as nothing of it is to do."""
        with whole(self.conn):
            row = self.conn.execute(
                "SELECT state, detail FROM proposals WHERE id = ?", (found["id"],)
            ).fetchone()
            state, now = (row[0], json.loads(row[1])) if row and row[1] else ("", {})
            was = json.loads(json.dumps(found["detail"]))
            same = all(
                now.get(k) == was.get(k) for k in ("done", "asked", "says", "after", "loose")
            )
            if state != found["state"] or not same:
                return False
            detail = {**now, "loose": loose, "asked": asked or None, **(over or {})}
            self.conn.execute(
                "UPDATE proposals SET state = ?, detail = ?, updated = ? WHERE id = ?",
                ("applied" if over else state, json.dumps(detail), _now(), found["id"]),
            )
        self._told(self._of(found["id"]))
        return True

    def shaping(self, library: int) -> list[int]:
        """The albums whose changes follow the names and forms their library now gives: those
        not written yet, and those a job was asked to write or edit that waits until they do.
        One of Library's actions is on others, and works out what it writes as it comes."""
        marks = ", ".join("?" * len(RESHAPED))
        return [
            int(row[0])
            for row in self.conn.execute(
                f"SELECT id FROM proposals WHERE library_id = ? AND (state IN ({marks})"  # noqa: S608
                " OR state IN ('working', 'editing', 'applying')"
                " AND json_extract(detail, '$.held_by') IS NULL)",
                (library, *RESHAPED),
            ).fetchall()
        ]

    def reshape(
        self,
        library: int,
        forms: dict[str, dict[str, str]],
        v23: bool,
        template: str | None = None,
        only: Sequence[int] | None = None,
    ) -> int:
        """Albums not applied yet take the artist form their library's players now give
        (Phase 7), and with a template the names it gives (ph-first-release), worked out from what
        each file was matched with: no new requests. A sure album whose files then need
        nothing is up to date, and the reverse. only: some of them (shaping). Worked out before
        its turn to write is taken, and written only on what it was worked out from."""
        changed, waiting = 0, list(self.shaping(library) if only is None else only)
        for _ in range(3):  # an album that changed meanwhile is worked out once more
            made = [
                one for i in waiting if (one := self._reshaped(i, forms, v23, template)) is not None
            ]
            if not made:
                break
            waiting = []
            with whole(self.conn):
                for proposal, was, before, state, brief, chosen in made:
                    done = self.conn.execute(
                        "UPDATE proposals SET state = ?, updated = ?, brief = ? WHERE id = ? AND"
                        " state = ? AND (SELECT chosen FROM proposal_parts x WHERE x.id = ?) = ?",
                        (state, _now(), brief, proposal, was, proposal, before),
                    )
                    if done.rowcount:
                        self._chosen(proposal, chosen)
                        changed += 1
                    else:
                        waiting.append(proposal)
            if not waiting:
                break
        if changed:
            self._told(library)
        return changed

    def _reshaped(
        self, proposal: int, forms: dict[str, dict[str, str]], v23: bool, template: str | None
    ) -> tuple[int, str, str, str, str, dict[str, Any]] | None:
        """One album's changes in the forms and by the names given, with what they were made
        from: its state and what it had; None where nothing changes."""
        row = self.conn.execute(
            "SELECT p.folder, p.state, x.candidates, x.chosen FROM proposals p"
            " JOIN proposal_parts x ON x.id = p.id WHERE p.id = ? AND x.chosen IS NOT NULL",
            (proposal,),
        ).fetchone()
        if row is None:
            return None
        folder, was, candidates, before = row
        chosen = json.loads(before)
        changes = [profiles.reshaped(c, forms, v23, FIELDS) for c in chosen["changes"]]
        if template is not None:
            changes = [_renamed(c, folder, template) for c in changes]
        if changes == chosen["changes"]:
            return None
        chosen, state = {**chosen, "changes": changes}, str(was)
        if state in ("sure", "up to date"):
            state = _state({"state": "sure", "chosen": chosen})
        brief = json.dumps(_brief(json.loads(candidates), chosen))
        return proposal, was, before, state, brief, chosen

    def restore(self, proposal: int, state: str, chosen: Any, detail: Any) -> None:
        """An album back to how it waited before an edit (Phase 12)."""
        found = self.get(proposal)
        candidates = found["candidates"] if found else []
        brief = json.dumps(_brief(candidates, chosen))
        with whole(self.conn):
            self.conn.execute(
                "UPDATE proposals SET state = ?, detail = ?, updated = ?, brief = ? WHERE id = ?",
                (state, self._detail(proposal, detail), _now(), brief, proposal),
            )
            self._chosen(proposal, chosen)
        self._told(self._of(proposal))

    def forget(self, proposal: int) -> None:
        """An album that had no proposal before an edit goes back to having none."""
        library = self._of(proposal)
        self.conn.execute("DELETE FROM proposals WHERE id = ?", (proposal,))
        self._told(library)

    def move(
        self, proposal: int, folder: str, state: str, detail: Any, library: int | None = None
    ) -> None:
        """The album's folder changed (applied in place, or put back): its proposal follows;
        into another library, for an album moved there from a watched folder."""
        was = self._of(proposal)
        if library is None:
            library = was
        with whole(self.conn):
            self.conn.execute(
                "DELETE FROM proposals WHERE folder = ? AND id != ? AND library_id = ?",
                (folder, proposal, library),
            )
            self.conn.execute(
                "UPDATE proposals SET library_id = ?, folder = ?, state = ?, detail = ?,"
                " updated = ? WHERE id = ?",
                (library, folder, state, self._detail(proposal, detail), _now(), proposal),
            )
        self._told(library)
        if was != library:
            self._told(was)

    @staticmethod
    def _shown(row: tuple[Any, ...]) -> dict[str, Any]:
        out = dict(zip(_GIVEN, row, strict=True))
        out["candidates"] = json.loads(out["candidates"])
        out["chosen"] = json.loads(out["chosen"]) if out["chosen"] else None
        detail = out["detail"] = json.loads(out["detail"]) if out["detail"] else {}
        kept = json.loads(text) if (text := out.pop("kept")) else {}
        for key in [k for k in LARGE if isinstance(detail.get(k), dict) and detail[k].get(MARK)]:
            mark = detail.pop(key)
            if mark.get(AS_IT_IS):
                detail[key] = {"state": mark["state"], "chosen": out["chosen"]}
            elif key in kept:
                detail[key] = kept[key]
        return out


def stands(proposals: Proposals, jobs: Jobs, library: int, folders: Collection[str]) -> None:
    """What the user just did to these folders by hand stands: a match asked for before that,
    which hasn't come to them yet, leaves them alone. It took a pick, a release used and typed
    titles for its own to replace. One asked for later looks them up as any other."""
    coming = proposals.conn.execute(
        "SELECT u.subject, MAX(u.job_id) FROM units u WHERE u.state = 'pending' AND u.job_id IN"
        # With one just cancelled, whose folders in progress still end.
        " (SELECT id FROM jobs WHERE library = ? AND kind = 'match' AND state != 'finished'"
        " ORDER BY id DESC LIMIT 5) GROUP BY u.subject",
        (str(library),),
    ).fetchall()
    mine = set(folders)
    if marks := {str(folder): int(job) for folder, job in coming if folder in mine}:
        proposals.mark(library, marks, SPARED)


def _renamed(change: dict[str, Any], folder: str, template: str) -> dict[str, Any]:
    """One file's change named by the template; one matched before ph-first-release carries no
    names and keeps its path."""
    names = change.get("names")
    if names is None:
        return change
    old = f"{folder}/{change['file']}" if folder else change["file"]
    # As the match named it: another sort's ending was put right there (mend.py).
    asked = (change.get("path") or {}).get("to") or change["file"]
    new = path_for(template, names, os.path.splitext(asked)[1].lower())
    return {**change, "path": {"from": old, "to": new} if new != old else None}


def keep_hand(
    chosen: dict[str, Any] | None,
    hand: Sequence[str],
    files: Sequence[Mapping[str, Any]],
    folder: str,
    template: str,
) -> dict[str, Any] | None:
    """What a match would change, less the fields edited by hand and applied (Claude's
    call in 0040): those keep the files' values, and the names are made from them."""
    if not chosen or not hand:
        return chosen
    now = {f["name"]: f["tags"] for f in files}
    changes = []
    for change in chosen["changes"]:
        kept = {**change, "tags": [t for t in change["tags"] if t["field"] not in hand]}
        if any(f in hand for f in ("artist", "albumartist")):
            kept.pop("credit", None)
        if change.get("names") is not None:
            names = dict(change["names"])
            for field in hand:
                if field in NAMING:
                    value = now.get(change["file"], {}).get(field)
                    if value in (None, "", 0):
                        names.pop(field, None)
                    else:
                        names[field] = value
            kept = _renamed({**kept, "names": names}, folder, template)
        changes.append(kept)
    return {**chosen, "changes": changes}


def _state(result: dict[str, Any]) -> str:
    """'sure' becomes 'up to date' when the chosen release would change nothing."""
    state = str(result["state"])
    chosen = result.get("chosen")
    if (
        state == "sure"
        and chosen
        and not any(f["tags"] or f["path"] for f in chosen["changes"])
        and not chosen.get("cover")
    ):
        return "up to date"
    return state


def _printed(_library: dict[str, Any]) -> tuple[dict[str, dict[str, str]], bool]:
    return {}, False


@dataclass(frozen=True)
class Standing:
    """What each album of a library counts as, by its folder (verdicts, counting.stand), how many
    each chip counts (counting.tally), what it was made from (mark, ground) and when."""

    mark: tuple[Any, ...]
    rows: dict[str, dict[str, Any]]
    count: Counter[str]
    ground: _Ground
    at: float = 0.0
    took: float = 0.0


# A library that took this many times as long to count as it took, isn't counted again at once.
SPARE = 10


def best_first(
    copies: Sequence[dict[str, Any]], quality: Mapping[Any, tuple[int, int]]
) -> list[dict[str, Any]]:
    """Copies of one release, the one to keep first: one written already, else the one with
    more of the release's tracks (a whole album before a part of it), then lossless, then the
    higher bit rate."""
    return sorted(copies, key=lambda m: (not m["written"], -len(m["tracks"]), *quality[m["id"]]))


@dataclass
class MatchService:
    proposals: Proposals
    libraries: Libraries
    jobs: Jobs
    keys: KeyService
    plugins: PluginService
    # The form each tag family's artist tags take, and whether MP3s are ID3v2.3: from the
    # player service (players.py), set when the app is made. Without it, as printed.
    forms: Callable[[dict[str, Any]], tuple[dict[str, dict[str, str]], bool]] = _printed
    # The MusicBrainz server beets asks: None for the public one, else a mirror's host and
    # scheme (mirror.py, Phase 11). Set when the app is made.
    server: Callable[[], dict[str, Any] | None] = lambda: None
    # Matching's own settings (decision 0041); without them, the defaults.
    settings: Settings | None = None
    # The folders in Identify the user keeps beside a copy in Library, which are no longer to
    # do (duplicates.py, decision 0087); set when the app is made.
    keeps: Callable[[int], set[str]] = lambda _library: set()
    # Whether the cover an album has was chosen or uploaded by hand (apply.py); set the same way.
    picked: Callable[[int, str], bool] = lambda _library, _folder: False
    # The albums with damaged files, and what happens to them (damage.py, decision 0127).
    damaged: Callable[[int], Mapping[str, Any]] = lambda _library: {}
    # A mark that changes with anything that changes what is damaged, or what happens to it.
    damage_mark: Callable[[int], str] = lambda _library: ""
    # What is kept of folders of loose tracks (loose_rows.py); set the same way.
    book: LooseBook | None = None
    # What each library's albums count as, with all it was made of (standing).
    _standing: dict[int, Standing] = dataclass_field(default_factory=dict)
    # Re-entered: counting an album whose copy waits in the library its music goes to counts that.
    _standing_lock: threading.RLock = dataclass_field(default_factory=threading.RLock)
    # What each match about to end found in other albums' folders (as_it_ends, gather).
    gathered: dict[int, dict[str, dict[str, Any]]] = dataclass_field(default_factory=dict)
    # Each library's facts for Home, with what they were read at (albums.library_facts).
    facts: dict[int, tuple[str, dict[str, Any]]] = dataclass_field(default_factory=dict)
    # What AcoustID said of a folder's files before it stayed away, until the folder's result
    # is kept: by library and folder (heard_so_far).
    so_far: dict[tuple[int, str], tuple[dict[str, Any], dict[str, float]]] = dataclass_field(
        default_factory=dict
    )

    # The look-ups that were taken up again because a file went meanwhile: by job and folder.
    vanished: set[tuple[int, str]] = dataclass_field(default_factory=set)

    def store(self, library: int) -> Settings | None:
        """The settings a library's matches follow: its profile's (decision 0070)."""
        return self.settings.of_library(library) if self.settings is not None else None

    def same(self, library: int) -> str:
        """What becomes of two copies of one release for one folder (decision 0075)."""
        store = self.store(library)
        return SAME[0] if store is None else str(store.get(SAME_KEY, SAME[0]))

    def threshold(self, library: int) -> float:
        store = self.store(library)
        return THRESHOLD if store is None else float(store.get(THRESHOLD_KEY, THRESHOLD))

    def limits(self, library: int) -> Limits:
        """What a library's profile says of loose tracks (decision 0128)."""
        store = self.store(library)
        if store is None:
            return Limits()
        return Limits(*(store.get(k, d) for k, d in zip(LIMIT_KEYS, Limits(), strict=True)))

    def applies(self, library: int) -> bool:
        """Whether a library's sure matches are applied as soon as a match ends."""
        store = self.store(library)
        return store is not None and store.get(SURE_KEY, SURE[0]) == "apply"

    def on(self) -> bool:
        """Whether anything can be identified: the MusicBrainz plugin is switched on."""
        return any(p.id == "musicbrainz" and self.plugins.on(p) for p in self.plugins.scan()[0])

    def params(self, library: dict[str, Any], folder: str) -> dict[str, Any]:
        """What a match or pick unit needs: the keys travel to the worker only, never to a log."""
        on = {p.id for p in self.plugins.scan()[0] if self.plugins.on(p)}
        user_key = self.keys.keys.get("acoustid")
        # Names follow the library the files are written to ([0023]), and so do players.
        landing = self.libraries.landing(library)
        forms, v23 = self.forms(library)
        # An album of disc folders (decision 0076): read from each, named from its folder.
        pieces = self.libraries.discs(library["id"]).get(folder) or []
        return {
            # Files that can't be read and are left as they are (Phase 12): not matched.
            "skip": sorted(self.left(library["id"], folder)),
            "pieces": [p.rsplit("/", 1)[-1] for p in pieces],
            # Those that don't play, by which one of two copies is the better.
            "silent": self.silent(library["id"], folder),
            # A folder holding two albums matched as one, as the user chose (decision 0077).
            "whole": folder in self.libraries.hinted(library["id"], "whole"),
            # A folder the user says holds several albums: identified song by song.
            "several": folder in self.libraries.hinted(library["id"], "several"),
            # Loose tracks kept together before (decision 0097): each looked at on its own.
            **self._collection(library["id"], folder),
            "limits": self.limits(library["id"]),
            "forms": forms,
            "v23": v23,
            "user_agent": USER_AGENT,
            "template": landing.get("template") or TEMPLATE,
            "threshold": self.threshold(library["id"]),
            "acoustid": {"app": self.keys.app_key, "user": user_key}
            if "acoustid" in on and user_key and self.keys.app_key
            else None,
            "musicbrainz": self.server(),
            # Switched-on sources from plugin folders, asked after MusicBrainz (Phase 10).
            "sources": [s for s in self.plugins.running("metadata_source") if not s["builtin"]],
        }

    def left(self, library: int, folder: str) -> set[str]:
        """An album's files left as they are (Phase 12), named from its folder; in one of disc
        folders each is named by its disc's (decision 0076)."""
        ignored = self.libraries.ignored(library)
        pieces = self.libraries.discs(library).get(folder) or []
        if not pieces:
            return ignored.get(folder, set())
        return {f"{p.rsplit('/', 1)[-1]}/{n}" for p in pieces for n in ignored.get(p, set())}

    def silent(self, library: int, folder: str) -> list[str]:
        """The files of an album that are known not to play, which count as missing where one
        of two copies is the better (duplicates.py)."""
        from .duplicates import is_silent

        files = (self.libraries.album(library, folder) or {}).get("files") or []
        return [str(f["name"]) for f in files if not f.get("error") and is_silent(f)]

    def pieces(self, library: int, folder: str) -> list[str]:
        """An album's disc folders, by their names inside its own (decision 0076)."""
        return [p.rsplit("/", 1)[-1] for p in self.libraries.discs(library).get(folder) or []]

    def cover_sources(self, library: int) -> dict[str, Any]:
        """Where a cover is looked for: the user's order of sources (Phase 15, 0044), with
        their keys; the Cover Art Archive only while its plugin is on."""
        keys = {name: self.keys.keys.get(name) for name in ("fanart", "theaudiodb")}
        order = used(self.store(library), "cover", {k: bool(v) for k, v in keys.items()})
        return {
            "cover_order": [s for s in order if s != "caa" or self.plugins.is_on("caa")],
            "keys": keys,
        }

    def before(self, library: int, folder: str) -> dict[str, Any]:
        """What the last look-up left of a folder, while its files are as they were then:
        the names the user typed for it (said, decision 0102), and what AcoustID told of its
        files (heard); and whether it failed (failed). Once a release or an edit was written the
        files say themselves what they are: a few words typed to find it were all it was
        compared with, and it was no sure match. Undone, they count again. Only words typed
        since for a try that failed are for the next (SINCE)."""
        detail = self.proposals.known(library, folder)
        words = self._words(library, folder, detail)
        typed = detail.get(words) if words == "said" or detail.get("look_failed") else None
        kept = {k: v for k, v in (("said", typed), ("heard", detail.get("heard"))) if v}
        if not kept or detail.get("seen") != self.libraries.signature(library, folder):
            return {}
        if "heard" in kept:
            whole = (self.proposals.find(library, folder) or {}).get("detail") or {}
            kept.update(heard=whole.get("heard") or {}, scores=whole.get("scores") or {})
        return {**kept, "failed": bool(detail.get("look_failed") or detail.get("error"))}

    def _words(self, library: int, folder: str, detail: Mapping[str, Any]) -> str:
        """Where a folder's detail has the words typed to find its release: once that was
        written, apart from those it was found by, which are for an Undo."""
        state = self.proposals.standing(library, folder)[0]
        if state == "working":
            state = detail.get("asked_in")
        return SINCE if state in ("applied", "up to date") else "said"

    def heard_so_far(self, told: Mapping[str, Any]) -> None:
        """A worker hands over what AcoustID said of a folder's files before it stayed away."""
        self.so_far[(int(told["library"]), str(told["folder"]))] = (
            dict(told["heard"]),
            dict(told.get("scores") or {}),
        )

    def kept_for_next(self, library: int, folder: str, said: Mapping[str, Any]) -> dict[str, Any]:
        """What a look-up that failed leaves for the next try, for the folder's detail: the names
        typed for it, before or now (said), and what AcoustID did say of its files."""
        before = self.before(library, folder)
        names = {**before.get("said", {}), **said}
        now, scored = self.so_far.pop((library, folder), ({}, {}))
        heard, scores = {**before.get("heard", {}), **now}, {**before.get("scores", {}), **scored}
        words = self._words(library, folder, self.proposals.known(library, folder))
        kept = {k: v for k, v in ((words, names), ("heard", heard), ("scores", scores)) if v}
        if not kept:
            return {}
        nothing = dict.fromkeys((words, "heard", "scores"))
        return {**nothing, **kept, "seen": self.seen(library, folder)}

    def seen(self, library: int, folder: str) -> str | None:
        """A folder's files as the index has them now, as one mark; None for one not in it."""
        return self.libraries.signature(library, folder)

    def noticed(self, library: int, folder: str, names: Sequence[str]) -> None:
        """Files a check found new or changed (never the curator's own writing, which the index
        has already): where their folder was identified before, its row says so, and Use all
        leaves it out. One whose writing failed says that; its files were put back."""
        parent, _, leaf = folder.rpartition("/")
        album = next(
            (f for f in (folder, parent) if self.proposals.standing(library, f)[0] in FOUND), None
        )
        if album is None:
            return
        pieces = [folder] if album == folder else self.libraries.discs(library).get(album) or []
        if folder not in pieces:
            return
        detail = self.proposals.known(library, album)
        if detail.get("apply_error"):
            return
        new = names if album == folder else [f"{leaf}/{n}" for n in names]
        there = {
            n if album == folder else f"{p.rsplit('/', 1)[-1]}/{n}"
            for p in pieces
            for n in self.libraries.indexed(library, p)
        }
        changed = sorted({*(detail.get("changed") or []), *new} & there)
        if detail.get("seen") and detail["seen"] == self.seen(library, album):
            # The very files it was identified by: they were away, as with a disk that
            # wasn't connected, and are back.
            changed = []
        if changed != (detail.get("changed") or []):
            self.proposals.mark(library, {album: changed}, "changed")
            self.proposals.told(library)

    def _collection(self, library: int, folder: str) -> dict[str, Any]:
        """Whether a folder is loose tracks kept together, and the release each was from."""
        if folder not in self.libraries.hinted(library, "loose"):
            return {}
        found = self.proposals.find(library, folder) or {}
        of = ((found.get("chosen") or {}).get("loose") or {}).get("of") or {}
        return {"loose": True, "loose_of": {f: said[2] for f, said in of.items()}}

    def settled(self, library: int, folder: str, each: Mapping[str, Any]) -> dict[str, Any] | None:
        """A collection in Library looked at again, with nothing to change: its proposal, to
        stay as it was; None for any other."""
        found = self.proposals.find(library, folder)
        home = self.libraries.found(library)
        if home is None or found is None or not found["detail"].get("collection"):
            return None
        forms, v23 = self.forms(home)
        template = str(self.libraries.landing(home).get("template") or TEMPLATE)
        limits = self.limits(library)
        same = settled(each, found["chosen"] or {}, limits, folder, template, forms, v23)
        return found if same else None

    def gone(self, library: int, folder: str, each: Mapping[str, Any] | None) -> dict[str, Any]:
        """Loose tracks looked at again of which some were copied into the library before
        (decision 0128): those aren't to be copied once more, though their files are here."""
        before = self.proposals.known(library, folder)
        home = self.libraries.found(library) or {}
        if not each or not before.get("done") or home.get("mode") != "copy":
            return {}
        found = self.proposals.find(library, folder) or {}
        was = (self.proposals.found(found["id"]) if found else None) or {}

        def songs(of: Mapping[str, Any], name: str) -> set[str]:
            return set(((of.get("files") or {}).get(name) or {}).get("recordings") or [])

        now, then = self.libraries.as_read(library, folder), before.get("stamps") or {}

        def the_same(name: str) -> bool:
            """Not another song saved under the name of one that went: the file is as it was
            then; or it was changed since, by its tags perhaps, and is known as the same."""
            if name in then and now.get(name) == then[name]:
                return True
            return bool(songs(each, name) & songs(was, name))

        here = set(there(each))
        done = {f: job for f, job in before["done"].items() if f in here and the_same(f)}
        if not done:
            return {}
        return {
            "done": done,
            **{k: before[k] for k in ("went_to", "went_as", "stamps") if before.get(k)},
        }

    def reasons(self, library: dict[str, Any]) -> dict[str, str]:
        """What a match takes (Phase 8, M13), and why: albums with no proposal yet (new),
        those whose last look-up failed (failed), those skipped in review (skipped, asked
        again, as beets' incremental_skip_later does), and those whose files changed since
        they were matched or written (changed). Albums being written are left alone."""
        # Only state and checksum are needed: the kept summaries, not every change.
        known = {p["folder"]: p for p in self.proposals.briefs(library["id"])}
        seen = self.libraries.signatures(library["id"])
        out: dict[str, str] = {}
        for folder in self.albums(library["id"]):
            if folder not in seen:  # an album of disc folders (decision 0076)
                seen[folder] = self.libraries.signature(library["id"], folder) or ""
            found = known.get(folder)
            if found is None:
                out[folder] = "new"
            elif found["state"] == "skipped":
                out[folder] = "skipped"
            elif found["state"] not in DONE:
                out[folder] = "failed"
            elif found["state"] in ("working", "editing", "applying"):
                continue
            elif found["detail"].get("look_failed"):
                out[folder] = "failed"
            elif found["detail"].get("seen") not in (None, seen.get(folder)):
                out[folder] = "changed"
        return out

    def matchable(self, library: dict[str, Any]) -> list[str]:
        return list(self.reasons(library))

    def albums(self, library: int) -> list[str]:
        """The library's albums by their folders (Libraries.albums_in)."""
        return self.libraries.albums_in(library)

    def is_loose(self, found: Mapping[str, Any]) -> bool:
        """Whether an album's folder holds loose tracks (decision 0097), and the user hasn't
        said that it is one album."""
        if not (found.get("detail") or {}).get("loose"):
            return False
        return found["folder"] not in self.libraries.hinted(int(found["library"]), "whole")

    def gathering(self, library: int) -> dict[str, dict[str, Any]]:
        """The albums with tracks in other albums' folders (decision 0078), and for each:
        the files, the release to match them on, and what AcoustID heard of them."""
        briefs = self.proposals.briefs(library)
        live = [b for b in briefs if b["state"] in ("sure", "picked", "review")]

        def used(b: dict[str, Any]) -> dict[str, Any]:
            return b["brief"].get("chosen") or b["brief"].get("top") or {}

        giving = [b for b in live if b["brief"].get("extra")]
        # Loose tracks may give one, and get none: no release is theirs to miss tracks of
        # (decision 0097), and they were offered the compilation one of them is on.
        loose = {b["folder"] for b in live if self.is_loose({**b, "library": library})}
        wanting = [b for b in live if used(b).get("missing_tracks") and b["folder"] not in loose]
        if not giving or not wanting:
            return {}
        leave = self.libraries.hinted(library, "leave")
        # A track is one album's: those another has already aren't offered again.
        has: dict[str, list[str]] = {}
        tried: dict[str, list[str]] = {}
        for b in live:
            gathered = gathered_of(b, used(b).get("release"))
            tried[b["folder"]] = gathered.get("left") or []
            if b["folder"] not in leave:
                has[b["folder"]] = paths_of(gathered) or paths_of({"files": b["brief"]["pulls"]})
        albums = []
        for b in {x["id"]: x for x in giving + wanting}.values():
            full = self.proposals.get(b["id"]) or {}
            release = (full.get("chosen") or {}).get("release")
            cands = full.get("candidates") or []
            shown = next((c for c in cands if c["release"] == release), cands[0] if cands else {})
            files = (self.libraries.album(library, b["folder"]) or {}).get("files") or []
            extra = shown.get("extra_files") or []
            if b["folder"] in loose:
                # A file of a mixed folder that went already, or is on its way, is no one's to pull.
                detail = full.get("detail") or {}
                gone = {
                    *(detail.get("done") or {}),
                    *(f for fs in (detail.get("asked") or {}).values() for f in fs),
                }
                extra = [f for f in extra if f not in gone]
            albums.append(
                {
                    "folder": b["folder"],
                    "release": shown.get("release"),
                    "title": shown.get("title"),
                    "artist": shown.get("artist"),
                    "extra": extra,
                    "missing": shown.get("missing") or [],
                    "heard": (full.get("detail") or {}).get("heard") or {},
                    "tags": {f["name"]: f["tags"] for f in files},
                    "leave": b["folder"] in leave or b["folder"] in loose,
                    "tried": tried[b["folder"]],
                }
            )
        by = {a["folder"]: a for a in albums}
        out = {}
        for folder, new in strays(albums, {p for each in has.values() for p in each}).items():
            # With those it has already, as it is matched with all of them.
            paths = has.get(folder, []) + new
            heard = dict(by[folder]["heard"])
            for path in paths:
                home, _, name = path.rpartition("/")
                if name in (by.get(home) or {}).get("heard", {}):
                    heard[path] = by[home]["heard"][name]
            out[folder] = {"extra": paths, "release": by[folder]["release"], "heard": heard}
        return out

    def pairs(self, library: int, only: Collection[str] | None = None) -> None:
        """Copies of one release that would be renamed into one folder (decision 0075), as
        the library's profile says, or as the user chose for them: the better copy moves
        and the other is left where it is (leave), the other gets a folder named after its
        format (apart), or both wait in Review (wait). The better copy: one written there
        already, else the one with more tracks, then lossless, then the higher bit rate. What
        a pair changed is put back first, so a copy no longer paired waits as it did.

        Told of after every pick, on the service's own thread, where every page waits for
        it: which albums share a folder is read from their briefs, and only those are read
        whole. All of them were, some seconds with George's 1,131 (rc.27 findings). only: the
        folders that were looked up; the pairs of others are as they were, and working them out
        after every pick took a second with 1,600 albums."""
        mode = self.same(library)
        near: dict[tuple[str, Any], list[dict[str, Any]]] = {}
        for b in self.proposals.briefs(library):
            detail, brief = b["detail"], b["brief"]
            kept = b["state"] in ("sure", "picked", "left", "applied", "up to date")
            if not kept and not (b["state"] == "review" and detail.get("pair")):
                continue
            bound, release = brief.get("to") or [], brief.get("release")
            if moved := detail.get("pair_chosen"):
                bound = moved["to"] if moved.get(MARK) else destinations(_part(moved, 0))
                release = moved.get("release")
            if release:
                where = bound[0] if bound and bound[0] is not None else b["folder"]
                near.setdefault((where.casefold(), release), []).append(b)
        if only is not None:
            # Those a folder is in now, and those it was in before.
            of = set(only)
            near = {
                k: each
                for k, each in near.items()
                if any(
                    b["folder"] in of
                    or not of.isdisjoint((b["detail"].get("pair") or {}).get("with") or ())
                    for b in each
                )
            }
        if any(len(each) > 1 for each in near.values()):
            # Not with a copy that is gone, or in a recycle bin, as a check found: it is kept
            # for as long as it may come back. One written has gone on, out of a folder that
            # albums move out of.
            here = set(self.albums(library))
            moves = (self.libraries.found(library) or {}).get("mode") == "move"
            gone_on = ("applied", "up to date") if moves else ()
            near = {
                k: [b for b in each if b["folder"] in here or b["state"] in gone_on]
                for k, each in near.items()
            }
        alike = [(b, len(each) > 1) for each in near.values() for b in each]
        members: list[dict[str, Any]] = []
        for b, several in alike:
            detail = b["detail"]
            if not several and not any(k.startswith("pair") for k in detail):
                continue
            full = self.proposals.get(b["id"]) or {}
            detail = full.get("detail") or {}
            chosen = detail.get("pair_chosen") or full.get("chosen")
            if not chosen or not chosen.get("release"):
                continue
            to = destinations(_part(chosen, 0))
            used: dict[str, Any] = next(
                (c for c in full.get("candidates") or [] if c["release"] == chosen["release"]), {}
            )
            members.append(
                {
                    "id": b["id"],
                    "folder": b["folder"],
                    "state": detail.get("pair_was") or b["state"],
                    "chosen": chosen,
                    "detail": {k: v for k, v in detail.items() if not k.startswith("pair")},
                    "choice": _apart_now(detail.get("pair_choice")),
                    "written": b["state"] in ("applied", "up to date"),
                    "where": (to[0] if to and to[0] is not None else b["folder"]).casefold(),
                    "tracks": {
                        (f.get("disc") or 1, f.get("track")) for f in used.get("files") or []
                    },
                    "paired": any(k.startswith("pair") for k in detail),
                    "now": (b["state"], full.get("chosen"), detail),
                }
            )
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for m in members:
            groups.setdefault((m["where"], m["chosen"]["release"]), []).append(m)
        settled: set[int] = set()
        for group in groups.values():
            # Copies hold the same tracks; discs of one release don't (decision 0076).
            copies = [
                m for m in group if any(m is not o and m["tracks"] & o["tracks"] for o in group)
            ]
            if len(copies) < 2 or all(m["written"] for m in copies):
                continue
            # One pair that can't be worked out is left as it was, and the others are paired.
            alone(
                partial(self._pair, library, copies, mode),
                lambda _: None,
                log,
                "Copies of a release couldn't be paired",
                library,
                *(m["folder"] for m in copies),
            )
            settled.update(m["id"] for m in copies)
        for m in members:
            if m["paired"] and m["id"] not in settled and not m["written"]:
                self._waits(m, m["state"], m["chosen"], m["detail"])

    def _waits(self, m: dict[str, Any], state: str, chosen: Any, detail: Any) -> None:
        """How a copy waits from now on: written only where that is new, as each write has
        every list worked out again."""
        if (state, chosen, detail) != m["now"]:
            self.proposals.restore(m["id"], state, chosen, detail)

    def _pair(self, library: int, copies: list[dict[str, Any]], mode: str) -> None:
        choice = next((m["choice"] for m in copies if m["choice"]), None) or mode
        quality = {m["id"]: self._quality(library, m) for m in copies}
        ranked = best_first(copies, quality)
        best = ranked[0]
        for m in copies:
            if m["written"]:
                continue
            others = [o["folder"] for o in copies if o is not m]
            pair = {"with": others, "how": choice, "best": m is best, "mode": mode}
            detail = {**m["detail"], "pair": pair, "pair_was": m["state"]}
            if m["choice"]:
                detail["pair_choice"] = m["choice"]
            chosen, state = m["chosen"], m["state"]
            if choice == "wait":
                state = "review"
            elif m is not best and choice == "leave":
                state = "left"
            elif m is not best and choice == "apart":
                detail["pair_chosen"] = chosen
                chosen = self._moved_apart(library, m, best, ranked)
            self._waits(m, state, chosen, detail)

    def _quality(self, library: int, m: dict[str, Any]) -> tuple[int, int]:
        """Lossless first, then the higher bit rate: lower sorts first."""
        album = self.libraries.album(library, m["folder"]) or {}
        files = [f for f in album.get("files") or [] if not f.get("error")]
        lossless = bool(files) and all(
            str(f.get("format") or "").upper() in LOSSLESS for f in files
        )
        rates = [int((f.get("extra") or {}).get("bitrate") or 0) for f in files]
        return (0 if lossless else 1, -(sum(rates) // max(len(rates), 1)))

    def _moved_apart(
        self,
        library: int,
        m: dict[str, Any],
        best: dict[str, Any],
        ranked: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """A copy's changes kept apart: its folder named after its format, with a number where
        another copy that is kept apart has that format too, else numbered by its rank."""

        def formats_of(copy: dict[str, Any]) -> set[str]:
            album = self.libraries.album(library, copy["folder"]) or {}
            return {str(f.get("format") or "").upper() for f in album.get("files") or []}

        best_formats = formats_of(best)
        place = ranked.index(m) + 1
        own = formats_of(m)
        if len(own) == 1 and (kind := next(iter(own))) and kind not in best_formats:
            # The copies before it that are named by the same format.
            before = [o for o in ranked[1 : place - 1] if formats_of(o) == own]
            mark = f" ({kind})" if not before else f" ({kind} {len(before) + 1})"
        else:
            mark = f" ({place})"
        changes = []
        for change in m["chosen"].get("changes") or []:
            path = change.get("path")
            if not path:
                changes.append(change)
                continue
            folder, _, name = path["to"].rpartition("/")
            to = f"{folder}{mark}/{name}" if folder else name
            changes.append({**change, "path": {**path, "to": to}})
        return {**m["chosen"], "changes": changes}

    def named_releases(self, library: int) -> dict[str, bool]:
        """Whether each album's files name a MusicBrainz release, by the album's folder; an
        album of disc folders when every disc's do (decision 0076)."""
        flags = self.libraries.releases(library)
        discs = self.libraries.discs(library)
        return {
            folder: all(flags.get(p, False) for p in discs.get(folder) or [folder])
            for folder in self.albums(library)
        }

    def copies_now(
        self, library: int, briefs: Iterable[Mapping[str, Any]]
    ) -> dict[str, str | None]:
        """Where the copy of each album of a folder an album's music comes from is in the
        library now, by the album's folder; None where it is gone. The folder a copy was
        made into is kept once (detail["copied"]): where that folder isn't in the library any
        more, the album there that names the same release is taken for the copy, as after a
        rename in the app or on the disk. One statement for the whole list: the library's
        albums are read once, and its releases only if a copy is missing."""
        asked = {
            str(b["folder"]): b
            for b in briefs
            if b["detail"].get("copied")
            and not any(k in b["detail"] for k in ("went_to", "loose", "put"))
        }
        source = self.libraries.found(library)
        if not asked or source is None:
            return {}
        home = int(self.libraries.landing(source)["id"])
        if home == library:
            return {f: str(b["detail"]["copied"]) for f, b in asked.items()}
        here = set(self.libraries.albums_in(home))
        out: dict[str, str | None] = {
            f: str(b["detail"]["copied"]) for f, b in asked.items() if b["detail"]["copied"] in here
        }
        gone = sorted(f for f in asked if f not in out)
        if gone:
            taken, own = set(out.values()), self.libraries.release_ids(library)
            by_release: dict[str, list[str]] = {}
            for folder, release in self.libraries.release_ids(home).items():
                if folder not in taken and folder in here:
                    by_release.setdefault(release, []).append(folder)
            for each in gone:
                names = asked[each]["brief"].get("release") or own.get(each)
                same = by_release.get(str(names)) if names else None
                out[each] = same.pop(0) if same else None
        return out

    def after_copy(self, library: int, briefs: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
        """The music that came into the folder an album was copied from after it was copied,
        by the album's folder: its files now that it hadn't then (detail["went"]). One count
        for the whole list; an album is read only where it has more files than it had."""
        went = {
            str(b["folder"]): b["detail"]["went"]
            for b in briefs
            if b["detail"].get("copied") and b["detail"].get("went") is not None
        }
        if not went:
            return {}
        counts = dict(
            self.libraries.conn.execute(
                "SELECT folder, COUNT(*) FROM files WHERE library_id = ? AND error IS NULL"
                " GROUP BY folder",
                (library,),
            )
        )
        discs = self.libraries.discs(library)
        out: dict[str, list[str]] = {}
        for folder, names in went.items():
            if sum(counts.get(p, 0) for p in discs.get(folder) or [folder]) <= len(names):
                continue
            album = self.libraries.album(library, folder) or {}
            new = sorted(
                f["name"]
                for f in album.get("files") or []
                if not f.get("error") and f["name"] not in set(names)
            )
            if new:
                out[folder] = new
        return out

    def waiting_copy(self, library: int, folder: str) -> tuple[int, str] | None:
        """The copy of an album of a folder an album's music comes from that waits in the
        library's Identify, as the album was edited by hand: the library and the folder it
        is in. None where there is none: it is in Library, or never was edited so."""
        found = self.proposals.find(library, folder)
        if found is None or found["state"] != "applied" or not found["detail"].get("copied"):
            return None
        source = self.libraries.found(library)
        if source is None or not source.get("source_for"):
            return None
        asked = {
            "folder": folder,
            "detail": found["detail"],
            "brief": {"release": (found.get("chosen") or {}).get("release")},
        }
        where = self.copies_now(library, [asked]).get(folder)
        home = int(self.libraries.landing(source)["id"])
        copy = self.proposals.find(home, where) if where else None
        if where is None or copy is None or copy["state"] != "applied":
            return None
        return (home, where) if self.place_of(copy) == "identify" else None

    def place_of(self, found: Mapping[str, Any]) -> str:
        """Where one album is shown now (decision 0079), its files' state read from the index."""
        library, folder = int(found["library"]), str(found["folder"])
        pieces = self.libraries.discs(library).get(folder) or [folder]
        return place(found, self.libraries.matched(library, pieces))

    def places(self, library: int) -> dict[str, str]:
        """Where each album of the library is shown, by its folder (decision 0079). Of what
        each counts as where that is known, and never counted for this: the counting asks what
        is kept beside a copy in Library, which asks for the places."""
        kept = self._standing.get(library)
        if kept is not None and kept.mark == self.standing_mark(library):
            return {f: str(v["place"]) for f, v in kept.rows.items()}
        briefs = {p["folder"]: p for p in self.proposals.briefs(library)}
        return {
            folder: place(briefs.get(folder), named)
            for folder, named in self.named_releases(library).items()
        }

    def _jobs_of(self, library: int) -> tuple[str, str, str]:
        return (str(library), f"{library}:", f"{library};")

    def standing_mark(self, library: int) -> tuple[Any, ...]:
        """All the library's albums are made of, cheaply read: its proposals and its folders, and
        those of the library its music goes to, the files left as they are, the hints, what is
        damaged, its jobs, and the settings. As long as it is the same, so is what each album
        counts as and what its row says; read on the loop, it is no more than a few small
        queries."""
        found = self.libraries.found(library)
        home = int(self.libraries.landing(dict(found))["id"]) if found else library
        # In each state, one that was cancelled or paused too; of any of the library's queues.
        ended = self.jobs.conn.execute(
            "SELECT state, COUNT(*), MAX(id), MAX(finished) FROM jobs"
            " WHERE library = ? OR library >= ? AND library < ? GROUP BY state ORDER BY state",
            self._jobs_of(library),
        ).fetchall()
        # Exactly what they are: the folders and files, as one text each.
        fingerprints = tuple(
            self.libraries.conn.execute(sql, (library,)).fetchone()[0]
            for sql in (
                "SELECT group_concat(folder || char(0) || name, char(1)) FROM"
                " (SELECT folder, name FROM ignored WHERE library_id = ? ORDER BY folder, name)",
                "SELECT group_concat(folder || char(0) || hint, char(1)) FROM"
                " (SELECT folder, hint FROM folder_hints WHERE library_id = ?"
                " ORDER BY folder, hint)",
            )
        )
        return (
            tuple(tuple(row) for row in ended),
            self.proposals.counts(library)[1],
            # Whose copies wait there to be added.
            self.proposals.counts(home)[1],
            fingerprints,
            self.libraries.summed(library),
            self.libraries.summed(home),
            self.damage_mark(library),
            # What the user set: the libraries, how each works, the profiles, with the names they
            # give, their limits, and what happens to two copies of one release, and the rest.
            self.threshold(library),
            *(
                repr(self.libraries.conn.execute(sql).fetchall())
                for sql in (
                    "SELECT * FROM libraries ORDER BY id",
                    "SELECT * FROM library_profiles ORDER BY id",
                    "SELECT * FROM settings ORDER BY key",
                )
            ),
        )

    def _running(self, library: int) -> bool:
        return bool(
            self.jobs.conn.execute(
                "SELECT EXISTS (SELECT 1 FROM jobs WHERE state = 'running'"
                " AND (library = ? OR library >= ? AND library < ?))",
                self._jobs_of(library),
            ).fetchone()[0]
        )

    def standing(self, library: int, exact: bool = False) -> Standing:
        """What each album of the library counts as (counting.py), with what the lists need of
        it: worked out once, by whoever asks first, for all that ask while nothing it is made of
        changes (standing_mark). While a job of the library runs and changes it all the time,
        what was worked out is good for ten times as long as that took, and is worked out once
        more when the job has ended; exact: not so, for what must be as it is now."""
        mark = self.standing_mark(library)
        kept = self._standing.get(library)
        if kept is not None and kept.mark == mark:
            return kept
        with self._standing_lock:
            kept = self._standing.get(library)
            if kept is not None and (
                kept.mark == mark
                or (
                    not exact
                    and kept.mark[0] == mark[0]
                    and time.monotonic() - kept.at < SPARE * kept.took
                    and self._running(library)
                )
            ):
                return kept
            began, mark = time.monotonic(), self.standing_mark(library)
            made = self._worked_out(library, mark)
            made = replace(made, at=began, took=time.monotonic() - began)
            self._standing[library] = made
            return made

    def _worked_out(self, library: int, mark: tuple[Any, ...]) -> Standing:
        found = self.libraries.found(library)
        goes = found["mode"] if found and found["source_for"] else None
        briefs = {p["folder"]: p for p in self.proposals.briefs(library)}
        ground = _Ground(self, library, goes, briefs, light=True)
        rows = {folder: ground.verdict(folder) for folder in self.albums(library)}
        return Standing(mark, rows, tally(rows.values()), ground)

    def to_identify(self, library: int, changed: str = "") -> int:
        """How many albums Identify holds, for Waiting for you: what Home says to identify, and
        those set aside or waiting for a choice (decision 0127)."""
        count = self.standing(library).count
        return count["todo"] + count["decide"] + count["aside"]

    def album_of(self, library: int) -> dict[str, str]:
        """Each disc folder joined into an album, and that album's folder (0076)."""
        return {p: album for album, pieces in self.libraries.discs(library).items() for p in pieces}

    def settle(self, library: int) -> None:
        """Forget what was found for folders that make albums another way now (0076): a
        disc folder matched on its own before its album's discs were joined, or an album
        of disc folders the user chose to match each on its own. Albums being looked up
        or written, and those written, keep theirs."""
        albums = set(self.albums(library))
        for found in self.proposals.briefs(library):
            if found["folder"] in albums or found["state"] in (
                "working",
                "editing",
                "applying",
                "applied",
            ):
                continue
            if self.libraries.may_come_back(library, found["folder"]):
                continue
            self.proposals.forget(found["id"])

    def chosen(self, library: dict[str, Any], folders: Sequence[str]) -> dict[str, str]:
        """Albums the user chose to match, "again" where something was found for them
        before: those the index holds, apart from any being looked up or written."""
        known = set(self.albums(library["id"]))
        album_of = self.album_of(library["id"])
        states = {p["folder"]: p["state"] for p in self.proposals.briefs(library["id"])}
        busy = {f for f, s in states.items() if s in ("working", "editing", "applying")}
        # A disc folder chosen is its album's (decision 0076).
        chosen = dict.fromkeys(album_of.get(f, f) for f in folders)
        return {
            f: "again" if f in states else "new" for f in chosen if f in known and f not in busy
        }

    def kept(
        self, library: int, folder: str, chosen: dict[str, Any] | None, hand: Sequence[str]
    ) -> dict[str, Any] | None:
        """A match's changes for an album edited by hand: those fields kept (keep_hand)."""
        if not hand or not chosen:
            return chosen
        found = self.libraries.found(library)
        album = self.libraries.album(library, folder)
        if found is None or album is None:
            return chosen
        template = self.libraries.landing(found).get("template") or TEMPLATE
        return keep_hand(chosen, hand, album["files"], folder, template)

    def _pace(self, library: int) -> float | None:
        """Seconds a folder took in the library's last match of at least ENOUGH of them, apart
        from the look at tracks found elsewhere that follows one by itself (0078)."""
        row = self.jobs.conn.execute(
            "SELECT id, started FROM jobs j WHERE library = ? AND kind = 'match'"
            " AND state = 'finished' AND started IS NOT NULL"
            " AND json_extract(params, '$.extras') IS NULL"
            " AND (SELECT COUNT(*) FROM units WHERE job_id = j.id) >= ? ORDER BY id DESC LIMIT 1",
            (str(library), ENOUGH),
        ).fetchone()
        if row is None:
            return None
        ends = self.jobs.conn.execute(
            "SELECT finished FROM units WHERE job_id = ? AND finished IS NOT NULL"
            " ORDER BY finished",
            (row[0],),
        ).fetchall()
        return pace([str(row[1]), *(str(end[0]) for end in ends)])

    def plan(self, library: dict[str, Any], folders: Sequence[str] | None = None) -> dict[str, Any]:
        """What a match would do, said before it starts (George, 16 December 2026): how
        many albums and why, which services, and roughly how long. With folders, only
        those albums, matched again."""
        reasons = self.reasons(library) if folders is None else self.chosen(library, folders)
        why = {r: sum(1 for v in reasons.values() if v == r) for r in REASONS}
        params = self.params(library, "")
        sources = ["MusicBrainz", *(s["name"] for s in params["sources"])]
        # The pace: the library's last match of some size, else Finding 007's measured pace
        # against the public MusicBrainz (14 s of requests and 0.5 s of the curator's own work
        # an album, and 2.7 s more for AcoustID's lookups); a mirror unmeasured gives none.
        last = self._pace(library["id"])
        each: float | None
        basis: str | None
        if last is not None:
            each, basis = last, "last"
        elif params["musicbrainz"] is None:
            each, basis = (17.2 if params["acoustid"] else 14.5), "measured"
        else:
            each, basis = None, None
        checked = any(
            j["library"] == str(library["id"]) and j["kind"] == "scan" and j["state"] == "finished"
            for j in self.jobs.all()
        )
        return {
            "checked": checked,
            "albums": len(reasons),
            "reasons": why,
            "sources": sources,
            "mirror": params["musicbrainz"] is not None,
            "acoustid": params["acoustid"] is not None,
            "seconds": round(each * len(reasons)) if each is not None else None,
            "basis": basis,
            # Whether its sure matches are applied when it ends, not left in the preview.
            "applies": self.applies(library["id"]),
        }


# How many folders a match has for its pace to say what the next takes.
ENOUGH = 10


def pace(times: Sequence[str]) -> float | None:
    """Seconds a unit took, from when a job started and each of its units ended. A gap many
    times longer than the usual one is a pause, a night perhaps, and no work."""
    at = [datetime.fromisoformat(t) for t in times]
    gaps = [(b - a).total_seconds() for a, b in itertools.pairwise(at)]
    if not gaps:
        return None
    longest = max(60.0, 10 * statistics.median(gaps))
    return statistics.mean(g for g in gaps if g <= longest)


def unseen_in(
    libraries: Libraries,
    library: int,
    folder: str,
    each: Mapping[str, Any],
    done: Mapping[str, int],
) -> list[str]:
    """The files in a folder of loose tracks that what was found for it says nothing of (each):
    put back by an Undo since, or saved under the name of one that went away (done)."""
    known = set(there(each))
    if (libraries.found(library) or {}).get("mode") != "copy":
        known -= done.keys()
    files = (libraries.album(library, folder) or {}).get("files") or []
    left = libraries.ignored(library).get(folder, set())
    names = [str(f["name"]) for f in files if not f.get("error")]
    return [n for n in names if n not in known and n not in left]


def _hand(service: MatchService, library: int, folder: str) -> list[str]:
    found = service.proposals.find(library, folder)
    return list((found or {}).get("detail", {}).get("hand") or [])


def _on(found: Mapping[str, Any], release: str | None) -> bool:
    """Whether an album is on this release, or on none yet."""
    return (found["chosen"] or {}).get("release") in (None, release)


def _went_well(detail: Mapping[str, Any]) -> dict[str, Any]:
    """An album's detail kept by a look-up that went well: without what a failed one left."""
    return {k: v for k, v in detail.items() if k not in _FAILED}


def _its_copy(detail: Mapping[str, Any]) -> dict[str, Any]:
    """What links an album to the copy made of it, which looking at it again keeps: the files
    it had then are what tells the music that came after."""
    return {k: detail[k] for k in ("copied", "went", "behind") if detail.get(k) is not None}


def match_hooks(service: MatchService) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        library = service.libraries.found(job["params"]["library"])
        if library is None:
            return {}
        state, spared = service.proposals.standing(library["id"], folder)
        gone = service.seen(library["id"], folder) is None
        if gone or job["id"] <= spared or state in UNDER_WAY:
            return {"leave": True}
        params = service.params(library, folder)
        # The threshold the match started with, though the setting changes meanwhile.
        if "threshold" in job["params"]:
            params["threshold"] = job["params"]["threshold"]
        before = service.before(library["id"], folder)
        # Looked for by the names the user corrected, now or before (decision 0102).
        params["said"] = {**before.get("said", {}), **(job["params"].get("said") or {})}
        # Matched again with its tracks from other folders, on its release (decision 0078).
        extras = job["params"].get("extras")
        if extras:
            params["extra"] = extras.get(folder) or []
            params["release"] = (job["params"].get("releases") or {}).get(folder)
            params["heard"] = (job["params"].get("heard") or {}).get(folder) or {}
            picked = service.proposals.find(library["id"], folder) if state == "picked" else None
            params["picked"] = picked is not None and _on(picked, params["release"])
        elif params["acoustid"]:
            # Identified again: only the files it didn't know are asked about (decision 0102);
            # after a try that failed, only those it hadn't come to.
            heard = before.get("heard") or {}
            tried = before.get("failed")
            params["heard"] = {name: known for name, known in heard.items() if known or tried}
            params["scores"] = before.get("scores") or {}
        return params

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        library = job["params"]["library"]
        state, spared = service.proposals.standing(library, folder)
        if job["id"] <= spared or service.seen(library, folder) is None:
            # As the user left it; or it went into the library meanwhile, or from the disk.
            service.so_far.pop((library, folder), None)
            return {"state": LEFT_ALONE} if outcome == "done" else detail
        gathered = bool(job["params"].get("extras"))
        if gathered:
            service.so_far.pop((library, folder), None)
        if outcome == "done" and (
            detail.get("state") == LEFT_ALONE or (state in UNDER_WAY and not gathered)
        ):
            # Something else is on it, such as one of Library's actions, which its result would
            # take the album from: it is looked up again once that is done (again).
            return {"state": "waiting"}
        before = service.proposals.find(library, folder) if gathered else None
        came: dict[str, Any] = {}
        if gathered:
            on = (job["params"].get("releases") or {}).get(folder)
            # Still on the release its tracks were found for, not on one picked since.
            waits = before is not None and before["state"] in FOUND and _on(before, on)
            if waits and outcome == "done":
                came = came_in(detail, job["params"]["extras"].get(folder) or [], on)
                known = gathered_of(before, came["release"]).get("left") or []
                came["left"] = sorted({*came["left"], *known})
                if not came["files"] and before is not None:
                    # None of them fits after all: it waits as it did, and isn't asked again.
                    kept = {**_went_well(before["detail"]), "gathered": came}
                    service.proposals.set_state(before["id"], before["state"], kept)
            if not waits or not came.get("files"):
                # Its tracks couldn't be gathered: it waits as it did (decision 0078).
                return {"state": before["state"] if before else "failed"}
        if outcome != "done":
            why = plain(str(detail))
            if vanished(str(detail)):
                # A file went while the folder was looked at: it is looked at once more, its files
                # listed and read anew, and only then told.
                why = "A file of it was moved or deleted while it was looked at."
                detail = why
                if (job["id"], folder) not in service.vanished and state not in UNDER_WAY:
                    service.vanished.add((job["id"], folder))
                    return {"state": "waiting"}
            if state not in UNDER_WAY:
                failed(job, folder, why)
            return detail
        typed: dict[str, Any] = {}
        said = {**service.before(library, folder).get("said", {}), **job["params"].get("said", {})}
        if said:
            typed = {"said": said, "seen": service.libraries.signature(library, folder)}
        extra = {k: detail.get(k) for k in ("acoustid", "files", "recordings", "heard", "scores")}
        extra.update(typed)
        if detail.get("said"):
            extra["said"] = detail["said"]
        if detail.get("loose"):
            extra["loose"] = detail["loose"]
        extra["seen"] = service.libraries.signature(library, folder)
        extra |= _its_copy(service.proposals.known(library, folder))
        each = detail.get("sorted")
        same = service.settled(library, folder, each) if each else None
        if same is not None:
            # Loose tracks kept together, and nothing new in them (decision 0097).
            # What was found before it was written stays, for after an Undo.
            kept = {**_went_well(same["detail"]), "seen": extra["seen"]}
            first = service.proposals.found(same["id"])
            service.proposals.keep(
                library, folder, "applied", [], same["chosen"], kept, job["id"], first
            )
            return {"state": "up to date"}
        if each and detail.get("loose"):
            extra |= service.gone(library, folder, each)
            # What the user said of it holds, what an album's files are from, or which songs are
            # right; and what a job is still to write of it is on its way.
            known = service.proposals.known(library, folder)
            extra |= said_since(known, extra.get("done") or {})
            extra |= {"asked": known["asked"]} if known.get("asked") else {}
            # Songs an Undo put back into the folder while it was being looked at: files that
            # were known before. Not any other, or one no one can read would ask for ever.
            old = service.proposals.find(library, folder) or {}
            was = (service.proposals.found(old["id"]) if old else None) or {}
            groups = ((extra.get("says") or {}).get("groups") or {}).items()
            looked = {
                k for key, c in groups for k in (c.get("album") or key, *(c.get("more") or []))
            }
            # The albums the user chose for some of it, which are none a song was found by.
            kept = {k: v for k, v in (was.get("versions") or {}).items() if k in looked}
            each |= {"versions": kept} if kept else {}
            told = (old.get("detail") or {}).get("told") or []
            back = [f for f in (old.get("detail") or {}).get("changed") or [] if f not in told]
            back += there(was) if "files" in was else []
            unseen = unseen_in(service.libraries, library, folder, each, extra.get("done") or {})
            if late := sorted({*back} & {*unseen}):
                extra |= {"seen": "", "changed": late, "told": late}
        chosen, hand = detail.get("chosen"), _hand(service, library, folder)
        if hand:
            extra["hand"] = hand
            chosen = service.kept(library, folder, chosen, hand)
        state = _state({**detail, "chosen": chosen})
        candidates = detail.get("candidates", [])
        if before is not None:
            # The release it was matched to, now with its tracks from other folders, first;
            # the other releases its match found stay; a release picked stays picked.
            candidates = candidates[:1] + [
                c for c in before["candidates"] if c["release"] != candidates[0]["release"]
            ]
            if before["state"] == "picked" and chosen:
                state = "picked"
            extra.update(
                {k: v for k, v in before["detail"].items() if k in ("before_pick", "hand")}
            )
            extra["gathered"] = came
        service.proposals.keep(
            library, folder, state, candidates, chosen, extra, job["id"], detail.get("sorted")
        )
        if each and detail.get("loose") and service.book is not None:
            now = service.proposals.find(library, folder)
            assert now is not None
            service.book.refresh(now["id"])
        return {"state": state}

    def failed(job: dict[str, Any], folder: str, why: str) -> None:
        """A look-up that failed changes nothing: the album keeps its release, the others found
        and the fields edited by hand (0040), says that it failed, and is tried again. One that
        had nothing yet is a failed one."""
        library = job["params"]["library"]
        kept = service.kept_for_next(library, folder, job["params"].get("said") or {})
        found = service.proposals.find(library, folder)
        detail = {**(found["detail"] if found else {}), **kept}
        if (
            found
            and found["state"] != "failed"
            and (
                found["candidates"]
                or found["chosen"]
                or found["detail"].get("loose")
                or found["state"] in ("applied", "up to date")
            )
        ):
            now = {**detail, "look_failed": why}
            service.proposals.set_state(found["id"], found["state"], now)
        else:
            now = {**detail, "error": why}
            service.proposals.keep(library, folder, "failed", [], None, now, job["id"])

    def again(job: dict[str, Any], folder: str) -> bool:
        state, spared = service.proposals.standing(job["params"]["library"], folder)
        return state not in UNDER_WAY and job["id"] > spared

    return Hooks(prepare=prepare, record=record, again=again)


def together_no_more(service: MatchService) -> None:
    """As the service starts: a profile that put two copies of one release together keeps them
    apart from now on, and copies that waited to go into one folder do too (decision 0122)."""
    conn = service.proposals.conn
    if service.settings is not None:
        for (profile,) in conn.execute(
            "SELECT id FROM library_profiles WHERE json_extract(settings, ?) = ?",
            (f'$."{SAME_KEY}"', TOGETHER),
        ).fetchall():
            if (store := service.settings.of_profile(int(profile))) is not None:
                store.put(SAME_KEY, _apart_now(TOGETHER))
    for (library,) in conn.execute(
        "SELECT DISTINCT library_id FROM proposals WHERE state IN ('sure', 'picked', 'left')"
        " AND json_extract(detail, '$.pair.how') = ?",
        (TOGETHER,),
    ).fetchall():
        service.pairs(int(library))


def as_it_ends(service: MatchService) -> Callable[[Any, dict[str, Any]], Awaitable[None]]:
    """What comes after a match's or a pick's last folder, before the job counts as finished.
    Copies of one release that would be renamed into one folder follow Same new folder
    (decision 0075); then, after a match, the tracks found in other albums' folders are looked
    for (gather), in a thread, as that takes a while with thousands of folders."""

    async def ends(_scheduler: Any, job: dict[str, Any]) -> None:
        if job["kind"] not in ("match", "pick") or job["params"].get("library") is None:
            return
        library = int(job["params"]["library"])
        service.pairs(library, service.jobs.subjects(int(job["id"])))
        if job["kind"] == "match" and not job["params"].get("extras"):
            service.gathered[int(job["id"])] = await asyncio.to_thread(service.gathering, library)

    return ends


def gather(service: MatchService) -> Callable[[Any, dict[str, Any]], None]:
    """Told of each finished job: once a match ends, an album's tracks found in other
    albums' folders (decision 0078) are gathered into it, by matching it again with them
    on the release it was matched to, in the same library's queue."""

    def finished(scheduler: Any, job: dict[str, Any]) -> None:
        if job["kind"] != "match" or job["params"].get("extras"):
            return
        library = service.libraries.found(int(job["params"]["library"]))
        if library is None:
            return
        found = service.gathered.pop(int(job["id"]), None)
        if not found:
            return
        service.jobs.add(
            str(library["id"]),
            "match",
            list(found),
            {
                "library": library["id"],
                "root": library["folder"],
                "threshold": service.threshold(library["id"]),
                "apply": False,
                "extras": {q: f["extra"] for q, f in found.items()},
                "releases": {q: f["release"] for q, f in found.items()},
                "heard": {q: f["heard"] for q, f in found.items()},
                "group": job["params"].get("group", job["id"]),
            },
        )
        scheduler.poke()

    return finished


def identify_after(service: MatchService) -> Callable[[Any, dict[str, Any]], None]:
    """Told of each finished job: a new library's first check, started with Load and
    identify (rc.21 findings), is followed by identifying its folders, whether or not a
    browser is open. Those whose files name a MusicBrainz release already are in Library
    (decision 0079), and stay there."""

    def finished(scheduler: Any, job: dict[str, Any]) -> None:
        if job["kind"] != "scan" or not job["params"].get("identify"):
            return
        library = service.libraries.found(int(job["params"]["library"]))
        if library is None:
            return
        extra = {"library": library["id"], "job": job["id"]}
        if not service.on():
            log.warning(
                "Library %d wasn't identified: MusicBrainz is off", library["id"], extra=extra
            )
            return
        places = service.places(library["id"])
        folders = [f for f in service.matchable(library) if places.get(f) == "identify"]
        if not folders:
            log.info("Library %d has no folder left to identify", library["id"], extra=extra)
            return
        service.jobs.add(
            str(library["id"]),
            "match",
            folders,
            {
                "library": library["id"],
                "root": library["folder"],
                "threshold": service.threshold(library["id"]),
                "apply": service.applies(library["id"]),
                # Shown with the check it follows.
                "group": job["id"],
            },
        )
        scheduler.poke()

    return finished


# What of an album's detail a release looked up for it settles.
_BY_PICK = ("asked_in", "changed", "changed_all")
# What pairing left on an album, which another release picked for it ends: pairs() would put
# its state back as it was before, and the pick, which Use writes, would not be there.
_PAIRED = ("pair", "pair_was", "pair_chosen")
# Why a release picked wasn't looked up, as the rest of a sentence.
NO_SUCH = "there is no release by that link"


def _in_words(why: str | None) -> str | None:
    """Why a service gave no answer, as the middle of a sentence and without the numbers and
    the address in it; one kept by an earlier version said only "not found"."""
    if not why:
        return None
    if re.search(r"\b(?:429|50[0234])\b", why):
        its = "/ws/2/" in why or "MusicBrainz" in why
        return f"{'MusicBrainz' if its else 'the service'} is busy"
    return NO_SUCH if why == "not found" else why.strip().rstrip(".")


def pick_hooks(service: MatchService) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        library = service.libraries.found(job["params"]["library"])
        if library is None:
            return {}
        params = service.params(library, folder)
        # What AcoustID told the match, while the album's files are as the match read them.
        found = service.proposals.find(library["id"], folder)
        before = service.before(library["id"], folder)
        if params["acoustid"] and before.get("heard"):
            params["heard"] = before["heard"]
        params["said"] = {**before.get("said", {}), **(job["params"].get("said") or {})}
        # Its tracks found in other folders are shown as its own, and come with it (0078).
        if folder not in service.libraries.hinted(library["id"], "leave"):
            params["extra"] = paths_of(gathered_of(found, job["params"].get("release")))
        return params

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        library = job["params"]["library"]
        found = service.proposals.find(library, folder)
        if found is None:
            return detail
        if outcome != "done" or detail.get("state") != "picked":
            why = NO_SUCH if outcome == "done" else plain(str(detail))
            # Nothing else takes a folder being looked up: it is as it was when that was asked.
            was = found["detail"].get("asked_in") or "review"
            back = {k: v for k, v in found["detail"].items() if k != "asked_in"}
            if was != "picked":
                back.pop("before_pick", None)  # no pick to undo
            typed = service.kept_for_next(library, folder, {}) if outcome != "done" else {}
            service.proposals.set_state(found["id"], was, {**back, **typed, "pick_error": why})
            # The reason is the unit's own where the pick failed (jobs.unit_finished).
            return {"state": was, "error": why, "reason": why}
        candidates = found["candidates"]
        if not any(c["release"] == detail["candidate"]["release"] for c in candidates):
            candidates = [*candidates, detail["candidate"]]
        extra = {
            **{k: v for k, v in found["detail"].items() if k not in (*_BY_PICK, *_PAIRED)},
            **dict.fromkeys(("error", "pick_error", "look_failed", "apply_error")),
            "seen": service.libraries.signature(library, folder),
            **({"heard": detail["heard"]} if detail.get("heard") is not None else {}),
        }
        before = service.before(library, folder).get("said", {})
        if said := {**before, **(job["params"].get("said") or {})}:
            extra["said"] = said
        chosen = service.kept(library, folder, detail["chosen"], extra.get("hand") or [])
        part = job["params"].get("part")
        was = found["chosen"] or {}
        if part is not None and was.get("parts"):
            # One album of a folder holding two (decision 0077): its part, the other kept.
            new: dict[str, Any] = chosen or detail["chosen"]
            parts = [dict(p) for p in was["parts"]]
            mine = set(parts[part]["files"])
            listed = parts[part]["candidates"]
            if not any(c["release"] == detail["candidate"]["release"] for c in listed):
                listed = [*listed, detail["candidate"]]
            parts[part] = {
                **parts[part],
                "release": new["release"],
                "cover": new.get("cover"),
                "files": [c["file"] for c in new["changes"]],
                "candidates": listed,
            }
            if part:
                candidates = found["candidates"]
            chosen = {
                **was,
                "release": parts[0]["release"],
                "cover": parts[0]["cover"],
                "changes": [c for c in was["changes"] if c["file"] not in mine] + new["changes"],
                "parts": parts,
            }
        service.proposals.keep(library, folder, "picked", candidates, chosen, extra, job["id"])
        return {"state": "picked"}

    return Hooks(prepare=prepare, record=record)


MATCH_KEY = web.AppKey("matching", MatchService)


CANDIDATE = ("release", "source", "title", "artist", "year", "distance", "acoustid")
# What the folders view shows of the release a row uses (decision 0073).
SHOWN = (*CANDIDATE, "country", "tracks", "media", "missing_tracks")
# The kept summary's make: one kept before it is made again when read.
BRIEF_V = 3


def _brief(candidates: list[Any], chosen: Any) -> dict[str, Any]:
    """What the lists need of a proposal's candidates and chosen changes."""
    top = candidates[0] if candidates else None
    picked = next(
        (c for c in candidates if chosen and c["release"] == chosen["release"]),
        None,
    )
    used = picked or top
    return {
        "v": BRIEF_V,
        # Candidates matched before Phase 10 have no source: they are MusicBrainz's.
        "top": {k: top.get(k, "MusicBrainz" if k == "source" else None) for k in SHOWN}
        if top
        else None,
        "release": chosen["release"] if chosen else None,
        "chosen": {k: picked.get(k, "MusicBrainz" if k == "source" else None) for k in SHOWN}
        if picked
        else None,
        # Where its files go (None: they stay where they are), most files first; the files
        # on the release in use, and those on no track of it, which stay (decision 0072).
        "to": destinations(_part(chosen, 0)),
        # The other albums of a folder holding two (decision 0077): each one's release,
        # where it goes, and how many of the folder's files are its.
        "parts": [
            {
                "release": {
                    k: _used(part).get(k, "MusicBrainz" if k == "source" else None) for k in SHOWN
                },
                "to": destinations(_part(chosen, n)),
                "mapped": len(part["files"]),
            }
            for n, part in enumerate((chosen or {}).get("parts") or [])
            if n
        ],
        "mapped": len(used.get("files") or []) if used else 0,
        # Those clearly another recording than the track they are on, which keep it from sure.
        "odd": list(used.get("odd") or []) if used else [],
        # Of those, the files left out of what is written, which stay where they are.
        "strangers": list(used.get("stays") or []) if used else [],
        # Of the files that fit no track, those that are another file's track again: its number.
        "copies": dict(used.get("copies") or {}) if used else {},
        "extra": (list(used.get("extra_files") or []) if used else [])
        # In a folder holding two albums, the files that fit neither (decision 0077).
        + [
            name
            for part in ((chosen or {}).get("parts") or [])[1:]
            for name in _used(part).get("extra_files") or []
        ],
        # Its tracks found in other albums' folders, which come with it (decision 0078).
        "pulls": [
            {
                "folder": c["folder"],
                "file": c["file"],
                "track": next(
                    (
                        f.get("track")
                        for f in (used.get("files") or [])
                        if f.get("file") == f"{c['folder']}/{c['file']}"
                    ),
                    None,
                )
                if used
                else None,
            }
            for c in (chosen.get("changes") or [] if chosen else [])
            if "folder" in c
        ],
        "changed_files": sum(
            1
            for f in chosen["changes"]
            if f["tags"] or f["path"] or f.get("sidecars") or f.get("drop")
        )
        if chosen
        else 0,
        "cover": bool(chosen and chosen.get("cover")),
        # Its changes came from the sound analysis (Phase 16), with none made by hand.
        "sound": bool(chosen and chosen.get("sound") and not chosen.get("by_hand")),
        # Lyrics found on LRCLIB wait in it (Phase 17).
        "lyrics": bool(chosen and chosen.get("lyrics")),
    }


def _plain(text: Any) -> str:
    return re.sub(r"\W+", "", str(text or "")).casefold()


def gathered_of(found: Mapping[str, Any] | None, release: Any) -> dict[str, Any]:
    """What was gathered for an album from other folders (decision 0078), while it is on the
    release it was gathered for: its files there, and those that fit no track after all."""
    gathered = ((found or {}).get("detail") or {}).get("gathered") or {}
    return dict(gathered) if release and gathered.get("release") == release else {}


def paths_of(gathered: Mapping[str, Any]) -> list[str]:
    """The files gathered, by their place in the library."""
    each = gathered.get("files") or []
    return [f"{f['folder']}/{f['file']}" if f["folder"] else f["file"] for f in each]


def came_in(detail: Mapping[str, Any], paths: Sequence[str], release: Any) -> dict[str, Any]:
    """Which of the files an album was matched again with are on a track of the release. The
    others are no files of its folder, and aren't listed as such."""
    first: dict[str, Any] = next(iter(detail.get("candidates") or []), {})
    on = {f["file"]: f.get("track") for f in first.get("files") or []}
    if first.get("extra_files"):
        first["extra_files"] = [f for f in first["extra_files"] if f not in paths]
    return {
        "release": first.get("release") or release,
        "files": [
            {"folder": p.rpartition("/")[0], "file": p.rpartition("/")[2], "track": on[p]}
            for p in paths
            if p in on
        ],
        "left": [p for p in paths if p not in on],
    }


def strays(albums: Sequence[Mapping[str, Any]], held: Collection[str] = ()) -> dict[str, list[str]]:
    """Tracks of an album stored in another album's folder (decision 0078): files on no
    track of their own folder's release that fit a track another album has no file for.
    By what AcoustID heard of them where it was asked, else by their tags: the album and
    its artist, and the track's title. Each album: its folder, the files on no track
    (extra), what AcoustID heard (heard), their tags (tags), the tracks it has no file
    for (missing: title, recording), its release's title and artist, and whether the user
    chose to leave its tracks where they are (leave), and the files that fit none of them
    when it was matched with them (tried). held: the files another album has already. Gives
    each album the files it gets, by their place in the library."""
    out: dict[str, list[str]] = {}
    taken = set(held)
    # Each file on no track, in order, and where to find it by what it could be on: every
    # album was held against every other, some seconds with thousands of them.
    loose: list[tuple[str, str]] = []
    heard_as: dict[Any, list[int]] = {}
    tagged_as: dict[tuple[str, str, str], list[int]] = {}
    for other in albums:
        for name in other.get("extra") or []:
            at, home = len(loose), other["folder"]
            loose.append((home, f"{home}/{name}" if home else name))
            if heard := (other.get("heard") or {}).get(name):
                for recording in set(heard):
                    heard_as.setdefault(recording, []).append(at)
                continue
            tags = (other.get("tags") or {}).get(name) or {}
            artist = _plain(tags.get("albumartist") or tags.get("artist"))
            key = (_plain(tags.get("album")), artist, _plain(tags.get("title")))
            tagged_as.setdefault(key, []).append(at)

    def gets(album: Mapping[str, Any]) -> None:
        missing = album.get("missing") or []
        if album.get("leave") or not missing:
            return
        of = (_plain(album.get("title")), _plain(album.get("artist")))
        fits: set[int] = set()
        for recording in {m["recording"] for m in missing if m.get("recording")}:
            fits.update(heard_as.get(recording, ()))
        for title in {_plain(m.get("title")) for m in missing}:
            fits.update(tagged_as.get((*of, title), ()))
        tried = set(album.get("tried") or ())
        for at in sorted(fits):
            home, path = loose[at]
            if home != album["folder"] and path not in taken and path not in tried:
                out.setdefault(album["folder"], []).append(path)
                taken.add(path)

    for album in albums:
        # One album whose tracks can't be looked for gets none moved to it, and the others do.
        alone(
            partial(gets, album),
            lambda _: None,
            log,
            "An album's tracks in other folders couldn't be looked for",
            album.get("folder") or "",
        )
    return out


def _part(chosen: Any, n: int) -> Any:
    """The changes of one album of a folder holding two (decision 0077); else all of them."""
    parts = (chosen or {}).get("parts")
    if not parts:
        return chosen
    files = set(parts[n]["files"])
    return {**chosen, "changes": [c for c in chosen["changes"] if c["file"] in files]}


def _used(part: Mapping[str, Any]) -> dict[str, Any]:
    """The release one album of a folder holding two uses, among its candidates."""
    candidates = part.get("candidates") or []
    return next((c for c in candidates if c["release"] == part["release"]), {})


def destinations(chosen: Any) -> list[str | None]:
    """The folders a proposal's changes put its files in, most files first; None for
    files whose name doesn't change."""
    if not chosen:
        return []
    counted: dict[str | None, int] = {}
    for change in chosen.get("changes") or []:
        to = change.get("path") and change["path"].get("to")
        where = to.rsplit("/", 1)[0] if to and "/" in to else ("" if to else None)
        counted[where] = counted.get(where, 0) + 1
    return sorted(counted, key=lambda w: -counted[w])


def run_action(job: Mapping[str, Any] | None, brief: Mapping[str, Any]) -> tuple[str, bool]:
    """Which of Library's actions found an album's waiting changes (decision 0081), from
    its job, else from what waits; and whether it was asked for that one album alone."""
    params = (job or {}).get("params") or {}
    kind = (job or {}).get("kind")
    alone = bool(params.get("now"))
    if kind in ("sound", "lyrics"):
        # What it found was discarded, and what the other had found on it still waits.
        other = "lyrics" if kind == "sound" else "sound"
        return other if brief.get(other) and brief.get(kind) is False else str(kind), alone
    if kind == "edit":
        if params.get("rename"):
            return "rename", alone
        if params.get("clean"):
            return "clean", alone
        if params.get("find_cover"):
            return "covers", alone
        return "edit", alone
    if brief.get("sound"):
        return "sound", alone
    if brief.get("lyrics"):
        return "lyrics", alone
    # Found by a job that isn't one of the actions, as before decision 0079: files moving
    # make it a rename.
    if brief.get("to"):
        return "rename", alone
    return "edit", alone


def _summary(proposal: dict[str, Any], names: dict[str, Any]) -> dict[str, Any]:
    named = names.get(proposal["folder"], {})
    return {
        "id": proposal["id"],
        "folder": proposal["folder"],
        "state": proposal["state"],
        "title": named.get("title") or proposal["folder"],
        "artist": named.get("artist") or "",
        "files": named.get("files", 0),
        **proposal["brief"],
        # Why it wasn't found or picked, or why writing it was refused (decision 0081).
        "error": proposal["detail"].get("error")
        or proposal["detail"].get("pick_error")
        or proposal["detail"].get("apply_error"),
        # Waiting with a copy bound for the same folder (decision 0075).
        "pair": proposal["detail"].get("pair"),
    }


async def start_match(request: web.Request) -> web.Response:
    """Match new music: every album without a proposal yet, in the library's worker; or
    the albums chosen on the Library page, matched again (Phase 12)."""
    service = request.app[MATCH_KEY]
    body = await read_json(
        request,
        {"folders": list, "names": bool, "artist": str},
        optional=("folders", "names", "artist"),
    )
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if not service.on():
        return refuse(
            "no source",
            "the MusicBrainz plugin is switched off, so nothing can be identified. Switch it on "
            "in Plugins.",
            409,
        )
    busy = [
        j
        for j in service.jobs.runnable()
        if j["library"] == str(library["id"]) and j["kind"] == "match"
    ]
    if busy:
        return refuse(
            "running",
            "this library's folders are being identified already. It carries on in Jobs; start "
            "again once it ends.",
            409,
            job=busy[0]["id"],
        )
    chosen = body.get("folders")
    if chosen is not None and not all(isinstance(f, str) for f in chosen):
        return refuse("folders", UNEXPECTED, 422)
    service.settle(library["id"])
    folders = (
        service.matchable(library) if chosen is None else list(service.chosen(library, chosen))
    )
    if chosen is not None and not folders:
        return refuse(
            "nothing",
            why_held(
                service.proposals.states(library["id"]),
                set(service.libraries.folders(library["id"])),
                chosen,
                review_held=False,
            ),
            409,
        )
    # The settings it starts with hold for the whole match (decision 0041): the threshold,
    # and whether its sure matches are applied when it ends (apply.apply_sure).
    job = service.jobs.add(
        str(library["id"]),
        "match",
        folders,
        {
            "library": library["id"],
            "root": library["folder"],
            "threshold": service.threshold(library["id"]),
            "apply": service.applies(library["id"]),
            # A recipe's steps left out (decision 0071): no cover looked for, no new names.
            **({"names": False} if body.get("names") is False else {}),
            # Their artist's name as the user corrected it, for the search (decision 0102).
            **({"said": {"artist": body["artist"].strip()}} if body.get("artist") else {}),
        },
    )
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job)}, status=202)


async def match_plan(request: web.Request) -> web.Response:
    """The plan for Match new music (GET), or for the albums chosen to match again (POST)."""
    service = request.app[MATCH_KEY]
    folders = None
    if request.method == "POST":
        body = await read_json(request, {"folders": list})
        if not all(isinstance(f, str) for f in body["folders"]):
            return refuse("folders", UNEXPECTED, 422)
        folders = body["folders"]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    # In a thread: it reads the names and sizes of every file (rc.27 findings).
    return web.json_response(await asyncio.to_thread(service.plan, library, folders))


async def show_matching(request: web.Request) -> web.Response:
    """Matching's settings (decision 0041): a profile's with ?profile= (decision 0070)."""
    service = request.app[MATCH_KEY]
    store = asked(service.settings, request.query)
    if store is None and service.settings is not None:
        return refuse("not found", NO_PROFILE, 404)
    threshold = THRESHOLD if store is None else float(store.get(THRESHOLD_KEY, THRESHOLD))
    sure = SURE[0] if store is None else store.get(SURE_KEY, SURE[0])
    same = SAME[0] if store is None else store.get(SAME_KEY, SAME[0])
    return web.json_response({"threshold": threshold, "sure": sure, "same": same})


async def change_matching(request: web.Request) -> web.Response:
    """Change the threshold, what sure matches do, or both; used from the next match."""
    service = request.app[MATCH_KEY]
    body = await read_json(
        request,
        {"threshold": object, "sure": str, "same": str},
        optional=("threshold", "sure", "same"),
    )
    if service.settings is None:
        return refuse(
            "not found", "the Identify settings can’t be changed just now. Try again.", 404
        )
    if "threshold" in body:
        value = body["threshold"]
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
            or not 0 <= value <= HIGHEST
        ):
            return refuse(
                "threshold", "the score needed goes from 75% to 100%.", 422, highest=HIGHEST
            )
    if "sure" in body and body["sure"] not in SURE:
        return refuse("sure", UNEXPECTED, 422)
    if "same" in body and body["same"] not in SAME:
        return refuse("same", UNEXPECTED, 422)
    store = asked(service.settings, request.query)
    if store is None:
        return refuse("not found", NO_PROFILE, 404)
    if "threshold" in body:
        store.put(THRESHOLD_KEY, round(float(body["threshold"]), 3))
    if "sure" in body:
        store.put(SURE_KEY, body["sure"])
    if "same" in body:
        store.put(SAME_KEY, body["same"])
        # Albums waiting now follow it at once (decision 0075).
        for library in service.libraries.all(counts=False):
            if service.settings.of_library(library["id"]) is not None:
                service.pairs(library["id"])
    return await show_matching(request)


async def list_proposals(request: web.Request) -> web.Response:
    service = request.app[MATCH_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    counts, changed = service.proposals.counts(library["id"])
    if request.query.get("counts"):
        # How many albums Identify holds, for Waiting for you (decision 0079).
        identify = await asyncio.to_thread(service.to_identify, library["id"], changed)
        return web.json_response({"counts": counts, "changed": changed, "identify": identify})
    # The screens show the changes an action found and hasn't written (decision 0081): only
    # those are asked for, as the rest are thousands (0094).
    states = tuple(s for s in request.query.get("states", "").split(",") if s)
    return await worked_out(request, lambda: _listed(service, library["id"], states), lasting=True)


def _listed(service: MatchService, library: int, states: tuple[str, ...] = ()) -> dict[str, Any]:
    """Every proposal of a library, or those in these states, in brief, with their counts."""
    counts, changed = service.proposals.counts(library)
    briefs = service.proposals.briefs(library, states)
    names = service.libraries.named(library) if briefs else {}
    shown = [_summary(p, names) for p in briefs]
    # What found an album's waiting changes, and which action that was (decision 0081):
    # Library groups them by it, as the sheet that started it.
    jobs: dict[int, dict[str, Any] | None] = {}
    for row, p in zip(shown, briefs, strict=True):
        if p["state"] == "edited":
            job = p.get("job")
            if job is not None and job not in jobs:
                jobs[job] = service.jobs.get(job)
            row["job"] = job
            row["action"], row["alone"] = run_action(jobs.get(job) if job else None, p["brief"])
    return {
        "counts": counts,
        "changed": changed,
        "proposals": shown,
        # What still runs on these albums, which the preview says before applying (0066).
        "running": service.jobs.coming(library),
        "identify": service.to_identify(library, changed),
    }


async def folder_matches(request: web.Request) -> web.Response:
    """Library → Folders (decision 0073): every album of the library, by its folder, with
    the release it uses or would use, where its files go, and the files that stay. How many
    stand as what goes with them, and alone with ?counts=1 (decision 0140)."""
    service = request.app[MATCH_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if request.query.get("counts"):
        return web.json_response(await asyncio.to_thread(_standing_now, service, library["id"]))
    goes = library["mode"] if library["source_for"] else None
    return await worked_out(
        request,
        lambda: {
            **_matched(service, library["id"], goes, False),
            **_standing_now(service, library["id"]),
        },
        lasting=True,
        # What it puts right is in the answer, and doesn't make the answer old.
        prelude=lambda: _kept_up(service, library["id"]),
        mark=lambda: service.standing_mark(library["id"]),
    )


def _standing_now(service: MatchService, library: int) -> dict[str, Any]:
    """How many of a library's folders stand as what, and how many wait in Identify."""
    rows = service.standing(library).rows.values()
    return {"identify": service.to_identify(library), "counts": Counter(stands_as(r) for r in rows)}


def _in_doubt(found: Mapping[str, Any] | None) -> bool:
    """Whether a folder's files changed since it was identified, and it still waits for Use;
    one that was used and couldn't be written says that instead."""
    return bool(
        found
        and found["state"] in FOUND
        and (found.get("detail") or {}).get("changed")
        and not is_stuck(found)
    )


def twins(
    service: MatchService,
    source: int,
    briefs: Mapping[str, Mapping[str, Any]],
    only: Collection[str] | None = None,
) -> dict[str, str]:
    """The albums of a library whose music goes into another that has their release already, in
    a folder: each with that folder; only these. Not an album that was copied: its copy is
    there."""
    library = service.libraries.found(source)
    if library is None or not library["copy_to"]:
        return {}
    home = int(service.libraries.landing(library)["id"])
    if home == source:
        return {}
    where: dict[str, str] = {}
    for held, named_release in sorted(service.libraries.release_ids(home).items()):
        where.setdefault(named_release, held)
    if not where:
        return {}
    named = service.libraries.release_by_folder(source)
    out = {}
    for folder in sorted({*briefs, *named} if only is None else only):
        found = briefs.get(folder) or {}
        if (found.get("detail") or {}).get("copied"):
            continue
        mine = (
            found["brief"].get("release")
            if found.get("state") in (*USABLE, "review", "left")
            else None
        )
        release = mine or named.get(folder)
        if release in where and _whole_there(service, source, folder, home, where[str(release)]):
            out[folder] = where[str(release)]
    return out


def _tracks_of(service: MatchService, library: int, folder: str) -> list[dict[str, str]]:
    """What the index has of an album's files, as beside.py tells tracks apart."""
    album = service.libraries.album(library, folder) or {}
    return [
        beside.said_by(f["tags"], f.get("format"), folder.rpartition("/")[2])
        for f in album.get("files") or ()
        if not f.get("error")
    ]


def _whole_there(service: MatchService, source: int, folder: str, home: int, there: str) -> bool:
    """Whether every track of an album is in the folder of the library it goes into that has its
    release: where some aren't, it goes there, or waits for the user's choice if some are."""
    mine = _tracks_of(service, source, folder)
    return not mine or beside.how_many_there(mine, _tracks_of(service, home, there)) == len(mine)


class _Ground:
    """What a library says of its albums, read once for all of them: the one decision of where an
    album is, what it came to and what it counts as (counting.py) that Identify's rows and the
    numbers share. light: not what the library's folder holds of an album that stayed, which
    only the row says."""

    def __init__(
        self,
        service: MatchService,
        library: int,
        goes: str | None,
        briefs: Mapping[str, Mapping[str, Any]],
        light: bool = False,
    ) -> None:
        self.service, self.library, self.goes, self.briefs = service, library, goes, briefs
        self.light = light
        libraries = service.libraries
        self.whole = libraries.hinted(library, "whole")
        # Whether each album's files name a release: with its state, where it is shown (0079).
        self.releases = service.named_releases(library)
        self.keeps = service.keeps(library)
        self.damaged = service.damaged(library)
        self.stayed = service.jobs.stayed(library) if goes else {}
        self.stay = libraries.hinted(library, "stay")
        self.copies = service.copies_now(library, briefs.values()) if goes else {}
        # The albums whose release the library they go into has already, in a folder.
        self.twin = twins(service, library, briefs) if goes else {}
        self.home = int((libraries.landing(libraries.found(library) or {}) or {}).get("id", 0))
        self._homes: dict[str, str] | None = None

    def stuck(
        self, found: Mapping[str, Any] | None, folder: str, going: bool
    ) -> dict[str, Any] | None:
        """Why an album asked to be written, or to go into the library, wasn't (0105); and
        what the one in its folder there is, if one is (0108)."""
        why = self._why_not(found, folder, going)
        if why and why["at"] and not self.light:
            named = self.service.libraries.album(self.home, why["at"])
            files = [f for f in (named or {}).get("files") or [] if not f.get("error")]
            formats = sorted({str(f.get("format") or "").upper() for f in files} - {""})
            why["there"] = {"files": len(files), "formats": formats}
        return why

    def _why_not(
        self, found: Mapping[str, Any] | None, folder: str, going: bool
    ) -> dict[str, Any] | None:
        if is_stuck(found):
            detail = (found or {})["detail"]
            return {
                "why": detail["apply_error"],
                "code": detail.get("apply_code") or "other",
                "at": detail.get("apply_at") or "",
                **({"part": True} if detail.get("apply_part") else {}),
            }
        if not going or folder not in self.stayed or (found and found["state"] in UNDER_WAY):
            return None
        return dict(zip(("why", "code", "at"), self.stayed[folder], strict=True))

    def verdict(self, folder: str) -> dict[str, Any]:
        """What the screens need of an album to tell what it is (counting.stand), and what it
        came to. One that can't be worked out is listed as failed, with its name and why
        (couldnt), and doesn't take the other albums with it."""

        def stood(_: Exception) -> dict[str, Any]:
            found = self.briefs.get(folder)
            return {
                "proposal": found["id"] if found else None,
                "state": "failed",
                "place": "identify",
                "goes": None,
                "stuck": None,
                "copied": None,
                "copy_gone": False,
                "copy_waits": False,
                "hand": False,
                "loose": None,
                "named": False,
                "release": None,
                "pair": None,
                "keeps": False,
                "stays": False,
                "whole": False,
                "in_library": None,
                "damage": None,
                "couldnt": COULDNT_SAYS,
            }

        return alone(
            lambda: self._verdict(folder),
            stood,
            log,
            "An album's state couldn't be worked out",
            self.library,
            folder,
        )

    def _verdict(self, folder: str) -> dict[str, Any]:
        found = self.briefs.get(folder)
        brief = (found or {}).get("brief") or {}
        detail = (found or {}).get("detail") or {}
        where = place(found, self.releases.get(folder, False))
        # Where its copy is in the library now, if one was made; gone, it is ready again.
        copied, gone = detail.get("copied"), False
        if self.goes and copied and folder in self.copies:
            copied = self.copies[folder]
            gone = copied is None
        # Edited by hand and copied: its copy waits in the library's Identify to be added.
        waits = False
        if (
            self.goes
            and copied
            and found
            and found["state"] == "applied"
            and not brief.get("release")
        ):
            if self._homes is None:
                self._homes = self.service.places(self.home)
            waits = self._homes.get(copied) == "identify"
        hurt = self.damaged.get(folder)
        return {
            "proposal": found["id"] if found else None,
            "state": found["state"] if found else "new",
            # Identify or Library, and an album written by hand with no release, which stays in
            # Identify until the user adds it (decision 0079).
            "place": where,
            # Identified and still to go into the library, moved or copied; and the album its
            # copy is there (decision 0092).
            "goes": self.goes if where == "library" and not copied else None,
            "stuck": self.stuck(found, folder, where == "library" and not copied),
            "copied": copied,
            # Its copy was made and is no longer in the library: it can be copied again.
            "copy_gone": gone,
            "copy_waits": waits,
            "hand": bool(found and found["state"] == "applied" and not brief.get("release")),
            # Single tracks of many albums (decision 0097): of how many, where known.
            "loose": detail.get("loose") if folder not in self.whole else None,
            "named": self.releases.get(folder, False),
            "release": brief.get("chosen") or brief.get("top"),
            # Two copies of one release bound for one folder (decision 0075).
            "pair": detail.get("pair"),
            # Kept beside a copy in Library, as the user chose (decision 0087).
            "keeps": folder in self.keeps,
            "stays": folder in self.stay,
            "whole": folder in self.whole,
            # Where the library has its release already, so that it would stay (0108).
            "in_library": self.twin.get(folder),
            # Its damaged files, what happens to it, and how many of them are set aside
            # (decision 0127); there is nothing to choose where nothing goes anywhere.
            # Why it couldn't be worked out, if it couldn't (verdict).
            "couldnt": None,
            "damage": {
                "files": len(hurt.files),
                "worst": hurt.worst,
                "how": hurt.how if self.goes else None,
                "aside": len(hurt.names) if self.goes else 0,
            }
            if hurt is not None
            else None,
        }


def _kept_up(service: MatchService, library: int) -> None:
    """The rows of the library's mixed folders put right, as the list is asked for."""
    if service.book is not None and (here := service.libraries.found(library)) is not None:
        service.book.keep_up(here)


# A folder of Library → Folders that couldn't be listed: all its keys, and its state as failed.
BLANK_ROW: dict[str, Any] = {
    **dict.fromkeys(("title", "artist", "folder"), ""),
    **dict.fromkeys(
        ("titled", "stays", "keeps", "whole", "hand", "copy_gone", "copy_waits", "named"), False
    ),
    **{
        k: []
        for k in (
            "unread", "broken", "formats", "after", "to", "extra", "odd", "strangers", "pulls",
            "gives", "parts", "pieces", "piece_files",
        )
    },
    "year": None, "files": 0, "candidates": False, "mapped": 0, "copies": {},
    "sound": {"asked": False, "known": 0}, "pick_failed": None, "look_failed": None,
    "changed": 0, "changed_all": False, "undo": False, "apart": None, "leave": False,
    "chose": False, "error": COULDNT_SAYS, "proposal": None, "state": "failed",
    "place": "identify", "goes": None, "stuck": None, "copied": None, "loose": None,
    "release": None, "pair": None, "in_library": None, "damage": None, "couldnt": COULDNT_SAYS,
}  # fmt: skip


def _matched(
    service: MatchService, library: int, goes: str | None = None, keep: bool = True
) -> dict[str, Any]:
    """goes: how an album goes into the library its folder is kept for (decision 0092). keep:
    the mixed folders' rows are put right first (_kept_up), unless that was done before."""
    if keep:
        _kept_up(service, library)
    names = service.libraries.named(library)
    briefs = {p["folder"]: p for p in service.proposals.briefs(library)}
    discs = service.libraries.discs(library)
    # Disc folders the user chose to match each on its own, by the album's folder (0076).
    apart = {
        piece: held
        for held, pieces in disc_groups(service.libraries.folders(library), ()).items()
        if held in service.libraries.hinted(library, "apart")
        for piece in pieces
    }
    leave = service.libraries.hinted(library, "leave")
    ground = _Ground(service, library, goes, briefs)
    ignored = service.libraries.ignored(library)
    # The files that don't play, by folder: those that can't be read, and the others.
    silent: dict[str, list[tuple[bool, str]]] = {}
    for f in service.libraries.wrong(library):
        wrong = f["wrong"] or {}
        if f["name"] not in ignored.get(f["folder"], ()) and not (
            wrong.get("left") or wrong.get("small")
        ):
            silent.setdefault(f["folder"], []).append((f["unread"], f["name"]))

    def listed(pieces: Sequence[str], discs: bool, unread: bool) -> list[str]:
        return [
            f"{p.rsplit('/', 1)[-1]}/{name}" if discs else name
            for p in pieces
            for kind, name in silent.get(p, ())
            if kind == unread
        ]

    # Music that came into a folder after it was copied.
    came = service.after_copy(library, briefs.values()) if goes else {}

    def row_of(folder: str) -> dict[str, Any]:
        pieces = discs.get(folder) or []
        each = [names.get(p) or {} for p in pieces] if pieces else [names.get(folder) or {}]
        named = {
            **each[0],
            "files": sum(n.get("files", 0) for n in each),
            "formats": sorted({f for n in each for f in n.get("formats") or []}),
        }
        found = briefs.get(folder)
        brief = (found or {}).get("brief") or {}
        detail = (found or {}).get("detail") or {}
        verdict = ground.verdict(folder)
        return {
            "folder": folder,
            "title": named.get("title") or "",
            # Whether its files say so: the folder's name stands in where they don't.
            "titled": bool(named.get("titled", True)),
            "artist": named.get("artist") or "",
            "year": named.get("year"),
            "files": named.get("files", 0),
            # Those that can't be read, which identifying leaves out, but for any the user
            # said to leave as they are (rc.27 findings).
            "unread": listed(pieces or [folder], bool(pieces), unread=True),
            # And those that can be read, and stop early or are damaged (decision 0113).
            "broken": listed(pieces or [folder], bool(pieces), unread=False),
            "formats": named.get("formats") or [],
            **verdict,
            # Its files that came into its folder after it was copied.
            "after": came.get(folder, []),
            "candidates": bool(brief.get("top")),
            "to": [folder if w is None else w for w in brief.get("to") or []],
            "mapped": brief.get("mapped", 0),
            "extra": brief.get("extra") or [],
            "odd": brief.get("odd") or [],
            # Whether AcoustID was asked, and how many of its files it knew.
            "sound": {
                "asked": bool(detail.get("acoustid")),
                "known": detail.get("recordings") or 0,
            },
            "strangers": brief.get("strangers") or [],
            # Of the files on no track, those that are a second copy of one: which.
            "copies": brief.get("copies") or {},
            # Why it wasn't found, written or edited, the last time it was tried.
            "error": detail.get("error")
            or detail.get("apply_error")
            or detail.get("edit_error")
            or (BROKEN_SAYS if (detail.get("loose") or {}).get("broken") else None)
            or verdict.get("couldnt"),
            # Why the release picked last wasn't looked up, or the folder not looked at again:
            # it is as it was before.
            "pick_failed": _in_words(detail.get("pick_error")),
            "look_failed": _in_words(detail.get("look_failed")),
            # How many of its files a check found new or changed since it was identified.
            "changed": len(detail.get("changed") or []) if _in_doubt(found) else 0,
            # These are all of them, as which changed can't be told (changed_before.py).
            "changed_all": bool(detail.get("changed_all")) and _in_doubt(found),
            "undo": bool(detail.get("before_pick")),
            # An album of disc folders: its discs; a disc matched on its own: its album's.
            "pieces": pieces,
            "piece_files": [n.get("files", 0) for n in each] if pieces else [],
            "apart": apart.get(folder),
            # Its tracks in other albums' folders, and the files of other albums it
            # holds (decision 0078); whether the user chose to leave them.
            "pulls": brief.get("pulls")
            or gathered_of(found, (brief.get("top") or {}).get("release")).get("files")
            or [],
            "gives": [],
            "leave": folder in leave,
            "parts": [
                {**part, "to": [folder if w is None else w for w in part["to"]]}
                for part in brief.get("parts") or []
            ],
            "chose": bool(detail.get("pair_choice")),
        }

    def unread(folder: str) -> Callable[[Exception], dict[str, Any]]:
        """Not left out of the list: the folder is there, and says it couldn't be read."""

        def row(_: Exception) -> dict[str, Any]:
            blank = copy.deepcopy(BLANK_ROW)
            return {**blank, "folder": folder, "title": folder}

        return row

    rows = []
    for folder in sorted(service.albums(library), key=lambda f: f.casefold()):
        rows.append(
            alone(
                partial(row_of, folder),
                unread(folder),
                log,
                "A folder couldn't be listed",
                library,
                folder,
            )
        )
    at = {r["folder"]: r for r in rows}
    for row in rows:
        row["stands"] = stands_as(row)
        for pull in row["pulls"]:
            if pull["folder"] in at:
                at[pull["folder"]]["gives"].append(
                    {
                        "to": row["folder"],
                        "title": (row["release"] or {}).get("title") or row["title"],
                        "file": pull["file"],
                        "track": pull["track"],
                        "into": row["to"][0] if row["to"] else row["folder"],
                    }
                )
    return {"rows": rows, "threshold": service.threshold(library)}


async def folder_hint(request: web.Request) -> web.Response:
    """How a library's folders make albums, as the user chose (decision 0076): disc folders
    matched each on its own (apart), or joined again. What was found for them before is
    forgotten, and the albums they make now are matched by the next match."""
    service = request.app[MATCH_KEY]
    body = await read_json(
        request, {"folder": str, "folders": list, "hint": str, "on": bool}, optional=("folders",)
    )
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    folder, hint, on = body["folder"], body["hint"], body["on"]
    if hint in ("leave", "whole", "several"):
        # An album's tracks in other folders left where they are, or gathered again (0078):
        # the next match of the album says what it is then.
        if folder not in service.albums(library["id"]):
            return refuse("folder", UNEXPECTED, 422)
        service.libraries.hint(library["id"], folder, hint, on)
        if on and hint in ("whole", "several"):
            # One album, or several: the user has said the one, and so not the other.
            service.libraries.hint(
                library["id"], folder, "several" if hint == "whole" else "whole", False
            )
        return web.json_response({"folders": [folder]})
    if hint == "stay":
        # An album that couldn't go into the library left where it is, and no longer listed
        # among those that couldn't, such as another copy of one there (decision 0105).
        # Several at once, such as all of which a copy is there.
        folders = body.get("folders") or [folder]
        if not {str(f) for f in folders} <= set(service.albums(library["id"])):
            return refuse("folder", UNEXPECTED, 422)
        for each in folders:
            service.libraries.hint(library["id"], str(each), hint, on)
        service.proposals.told(library["id"])
        return web.json_response({"folders": folders})
    joined = disc_groups(service.libraries.folders(library["id"]), ())
    if hint != "apart" or folder not in joined:
        return refuse("folder", UNEXPECTED, 422)
    busy = [
        p
        for p in service.proposals.briefs(library["id"])
        if p["folder"] in (folder, *joined[folder])
        and p["state"] in ("working", "editing", "applying")
    ]
    if busy:
        return refuse("busy", album_is(busy[0]["state"]), 409, state=busy[0]["state"])
    service.libraries.hint(library["id"], folder, hint, on)
    service.settle(library["id"])
    # What the next match takes for them: each disc folder, or the album they make.
    return web.json_response({"folders": joined[folder] if on else [folder]})


async def show_proposal(request: web.Request) -> web.Response:
    service = request.app[MATCH_KEY]
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    album = service.libraries.album(found["library"], found["folder"])
    return web.json_response(
        {
            "proposal": found,
            "album": describe(album) if album else None,
            "cover_file": album["cover"] if album else None,
            "files": [
                {"name": f["name"], "tags": f["tags"], "length": f["length"], "images": f["images"]}
                for f in (album or {}).get("files", [])
            ],
        }
    )


def queue_pick(
    request: web.Request,
    service: MatchService,
    found: dict[str, Any],
    release: str,
    part: int = 0,
    use: bool = False,
    by_hand: Mapping[str, Any] | None = None,
) -> web.Response:
    """Look up a release for an album; use: written as soon as it is found (decision 0079);
    by_hand: the names it was found by, and the files paired with its tracks (0102)."""
    library = service.libraries.found(found["library"])
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    # What it was before the first pick since its match, for Undo in Library → Folders
    # (decision 0073); a pick picked again keeps the first.
    detail = {**found["detail"], "pick_error": None, "asked_in": found["state"]}
    if not detail.get("before_pick") and found["state"] in ("sure", "review", "skipped"):
        detail = {**detail, "before_pick": {"state": found["state"], "chosen": found["chosen"]}}
    service.proposals.set_state(found["id"], "working", detail)
    stands(service.proposals, service.jobs, library["id"], [found["folder"]])
    params: dict[str, Any] = {
        "library": library["id"],
        "root": library["folder"],
        "release": release,
        **({"use": True} if use else {}),
        **(by_hand or {}),
    }
    parts = (found["chosen"] or {}).get("parts") or []
    if parts:
        # One album of a folder holding two: picked on its files only (decision 0077).
        params.update(part=part, only=parts[part]["files"])
    job = service.jobs.add(f"{library['id']}:you", "pick", [found["folder"]], params)
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response(
        {"proposal": service.proposals.get(found["id"]), "job": service.jobs.get(job)}, status=202
    )


async def pick_candidate(request: web.Request) -> web.Response:
    """Use this release for the album: one of its candidates, or a pasted MusicBrainz link."""
    service = request.app[MATCH_KEY]
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    body = await read_json(request, {"release": str, "part": int}, optional=("part",))
    part = body.get("part") or 0
    parts = (found["chosen"] or {}).get("parts") or []
    if part and part >= len(parts):
        return refuse("part", UNEXPECTED, 422)
    candidates = parts[part]["candidates"] if part else found["candidates"]
    release = release_id(body["release"], candidates)
    if release is None:
        return not_a_release(body["release"])
    if service.is_loose(found):
        return refuse("loose", LOOSE, 409)
    if found["state"] == "working":
        return refuse("working", album_is("working"), 409)
    return queue_pick(request, service, found, release, part)


async def skip_album(request: web.Request) -> web.Response:
    service = request.app[MATCH_KEY]
    await read_json(request, {})
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    service.proposals.set_state(found["id"], "skipped")
    return web.json_response({"proposal": service.proposals.get(found["id"])})


async def keep_id(request: web.Request) -> web.Response:
    """Keep the MusicBrainz release an album's files name, after it was looked up all the same:
    what was found is forgotten, and it can go into the library as it is."""
    service = request.app[MATCH_KEY]
    await read_json(request, {})
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    if found["state"] not in IDENTIFYING or found["state"] == "working":
        return refuse("state", "that album isn’t waiting in Identify now. Reload the page.", 409)
    if not service.named_releases(found["library"]).get(found["folder"]):
        return refuse("no id", "not every file of that album has a MusicBrainz ID.", 409)
    service.proposals.forget(found["id"])
    service.pairs(found["library"])
    return web.json_response({"folder": found["folder"]})


async def undo_pick(request: web.Request) -> web.Response:
    """Undo a pick from Library → Folders: the album uses what it did before it (decision
    0073), the best fit again or no release in Review."""
    service = request.app[MATCH_KEY]
    await read_json(request, {})
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    before = found["detail"].get("before_pick")
    if found["state"] != "picked" or not before:
        return refuse("state", "that album has no release picked to undo. Reload the page.", 409)
    # A match still to come to it looks it up after all.
    gone = ("before_pick", "pick_error", SPARED)
    detail = {k: v for k, v in found["detail"].items() if k not in gone}
    service.proposals.restore(found["id"], before["state"], before["chosen"], detail)
    service.pairs(found["library"])
    return web.json_response({"proposal": service.proposals.get(found["id"])})


async def choose_pair(request: web.Request) -> web.Response:
    """What happens to two copies of one release bound for one folder, chosen for them while
    Same new folder waits for the user (decision 0075); "wait" undoes the choice."""
    service = request.app[MATCH_KEY]
    body = await read_json(request, {"how": str})
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    pair = found["detail"].get("pair")
    # A copy left as it is can always be copied beside the other.
    only_left = body["how"] == "apart" and found["state"] == "left"
    if body["how"] not in SAME or not pair or (pair.get("mode") != "wait" and not only_left):
        return refuse("pair", UNEXPECTED, 422)
    library = found["library"]
    for b in service.proposals.briefs(library):
        if b["id"] == found["id"] or b["folder"] in pair["with"]:
            detail = dict(b["detail"])
            if body["how"] == "wait":
                detail.pop("pair_choice", None)
            else:
                detail["pair_choice"] = body["how"]
            service.proposals.set_state(b["id"], b["state"], detail)
    if body["how"] != "wait":
        stands(service.proposals, service.jobs, library, [found["folder"], *pair["with"]])
    service.pairs(library)
    return web.json_response({"proposal": service.proposals.get(found["id"])})


def _not_back(state: str) -> str:
    """Why an album can’t go back to Review, from where it stands."""
    if state in ("review", "failed", "working"):
        return "that album is in Identify already."
    if state == "applied":
        return "that album has been applied: put it back from Jobs first."
    if state in ("edited", "editing"):
        return "that album is being written now: see Jobs."
    return album_is(state)


async def back_to_review(request: web.Request) -> web.Response:
    """Choose another release: the album leaves the preview and waits in review again."""
    service = request.app[MATCH_KEY]
    await read_json(request, {})
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    if found["state"] not in ("sure", "picked", "up to date", "skipped"):
        return refuse("state", _not_back(found["state"]), 409, state=found["state"])
    service.proposals.set_state(found["id"], "review")
    return web.json_response({"proposal": service.proposals.get(found["id"])})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/matching", show_matching)
    app.router.add_post("/api/matching", change_matching)
    app.router.add_post(r"/api/libraries/{id:\d+}/match", start_match)
    app.router.add_get(r"/api/libraries/{id:\d+}/match/plan", match_plan)
    app.router.add_post(r"/api/libraries/{id:\d+}/match/plan", match_plan)
    app.router.add_get(r"/api/libraries/{id:\d+}/proposals", list_proposals)
    app.router.add_get(r"/api/libraries/{id:\d+}/matches", folder_matches)
    app.router.add_post(r"/api/libraries/{id:\d+}/hints", folder_hint)
    app.router.add_get(r"/api/proposals/{pid:\d+}", show_proposal)
    app.router.add_post(r"/api/proposals/{pid:\d+}/pick", pick_candidate)
    app.router.add_post(r"/api/proposals/{pid:\d+}/unpick", undo_pick)
    app.router.add_post(r"/api/proposals/{pid:\d+}/keep-id", keep_id)
    app.router.add_post(r"/api/proposals/{pid:\d+}/pair", choose_pair)
    app.router.add_post(r"/api/proposals/{pid:\d+}/skip", skip_album)
    app.router.add_post(r"/api/proposals/{pid:\d+}/review", back_to_review)
