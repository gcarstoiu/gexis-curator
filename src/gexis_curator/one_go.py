# SPDX-License-Identifier: GPL-3.0-or-later
"""Library's actions in one go (decision 0107): Covers, Clean up, Rename, Lyrics and Sound
each find something for an album and write it before the next is looked at. Start is the only
go-ahead, and Undo puts everything back.

An action is a job of the kind "apply" with its name as "find", on a queue of its own, so that
actions run beside each other. Each of its units finds first (as an "edit", "lyrics" or "sound"
unit does, jobs.FINDS) and writes then, on the same undo record. An album is held only while a
unit is on it; another job passes over it, and comes back.

Before, an action held all its albums from Start until the last was written: on George's
server, 2,517 albums for hours, during which nothing else could be found for them or written
(his findings on release candidate 29)."""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any

from .alone import alone
from .db import whole
from .job_names import said
from .jobs import FINDS, Jobs, Step
from .proposals import MatchService
from .settings import Settings

log = logging.getLogger(__name__)

# What of an album's record says which job has it.
HELD_BY = "held_by"
# An album in one of these is being worked on.
BUSY = ("working", "editing", "applying")
# What a find's unit comes to when there is something to write.
FOUND = ("edited", "proposed")


def start(
    jobs: Jobs,
    library: int,
    action: str,
    folders: Sequence[str],
    params: Mapping[str, Any] | None = None,
    now: bool = False,
) -> int:
    """A run of an action over these albums. now: one album, from its own panel, not behind a
    run of the same action."""
    assert action in FINDS
    return jobs.add(
        f"{library}:you" if now else f"{library}:{action}",
        "apply",
        list(dict.fromkeys(folders)),
        {
            **(params or {}),
            "library": library,
            "find": action,
            "what": [action],
            "albums": len(set(folders)),
            **({"now": True} if now else {}),
        },
    )


@dataclass
class OneGo:
    """What the scheduler asks of an album before, between and after the two halves."""

    matches: MatchService

    def held(self, job: Mapping[str, Any], folder: str) -> bool:
        """Whether something other than this job's units has the album now."""
        row = self.matches.proposals.conn.execute(
            f"SELECT state, json_extract(detail, '$.{HELD_BY}') FROM proposals"  # noqa: S608
            " WHERE library_id = ? AND folder = ?",
            (int(job["params"]["library"]), folder),
        ).fetchone()
        return row is not None and row[0] in BUSY and row[1] != job["id"]

    def coming(self, job: Mapping[str, Any], folder: str, still: Iterable[str]) -> str | None:
        """The queue of a job that runs, or waits to, and has the album, and so lets go of it
        by itself. Not one of a queue that stands still until this job goes on."""
        conn, library = self.matches.proposals.conn, int(job["params"]["library"])
        row = conn.execute(
            f"SELECT json_extract(detail, '$.{HELD_BY}') FROM proposals"  # noqa: S608
            " WHERE library_id = ? AND folder = ?",
            (library, folder),
        ).fetchone()
        by = conn.execute(
            "SELECT j.library FROM jobs j JOIN units u ON u.job_id = j.id WHERE j.state IN"
            " ('queued', 'running') AND j.library NOT IN (SELECT value FROM json_each(?))"
            " AND u.subject = ? AND u.state = 'pending'"
            " AND json_extract(j.params, '$.library') = ? AND (j.id = ? OR j.kind IN"
            " ('pick', 'edit', 'apply') AND json_extract(j.params, '$.find') IS NULL) LIMIT 1",
            (json.dumps(sorted(still)), folder, library, row[0] if row else None),
        ).fetchone()
        return str(by[0]) if by else None

    def there(self, job: Mapping[str, Any], folder: str) -> bool:
        """Whether the library still has the album, which may have been deleted, or have left
        by a job of another sort, since the action was started."""
        library = int(job["params"]["library"])
        known = self.matches.libraries.conn.execute(
            "SELECT 1 FROM folders WHERE library_id = ? AND folder = ?", (library, folder)
        ).fetchone()
        return known is not None or folder in self.matches.libraries.discs(library)

    def unwritten(self, job: Mapping[str, Any], folder: str) -> str | None:
        """Why an action leaves this album out: an edit of the user's couldn't be written, and
        waits for Try again or Drop it. The action wrote it along with its own, unasked."""
        if job["params"].get("find") not in FINDS:
            return None
        found = self.matches.proposals.find(int(job["params"]["library"]), folder)
        if found is None or found["state"] != "edited" or not found["detail"].get("apply_error"):
            return None
        return (
            "An edit of it couldn’t be written. Try it again or drop it first, on the album’s page."
        )

    def taken(self, job: Mapping[str, Any], folder: str) -> None:
        """An album one of this job's units is on from here, as the edits work it out."""
        library = int(job["params"]["library"])
        found = self.matches.proposals.find(library, folder)
        if found is None or found["state"] != "editing":
            self.matches.proposals.take_up(library, [folder])
        self._mark(library, folder, job["id"], "editing")

    def found(self, job: Mapping[str, Any], folder: str) -> bool:
        """Whether a unit cut short by a stop had found what it is to write."""
        found = self.matches.proposals.find(int(job["params"]["library"]), folder)
        if found is None or not found["chosen"]:
            return False
        if found["state"] == "applying":
            return bool(found["detail"].get(HELD_BY) == job["id"])
        if found["state"] == "edited" and self.matches.proposals.job_of(found["id"]) == job["id"]:
            self._writes(job, found)
            return True
        return False

    def then(self, job: dict[str, Any], folder: str, detail: Any) -> list[Step]:
        """What follows a find: writing it, where it found anything."""
        if not job["params"].get("find") or (detail or {}).get("state") not in FOUND:
            return []
        found = self.matches.proposals.find(int(job["params"]["library"]), folder)
        if found is None or found["state"] != "edited":
            return []
        self._writes(job, found)
        return [Step({**job, "kind": "apply"}, folder)]

    def _writes(self, job: Mapping[str, Any], found: dict[str, Any]) -> None:
        at = self.matches.place_of(found)
        self.matches.proposals.set_state(
            found["id"],
            "applying",
            {**found["detail"], "was": "edited", "at": at, HELD_BY: job["id"]},
        )

    def _mark(self, library: int, folder: str, job: int, state: str) -> None:
        self.matches.proposals.conn.execute(
            f"UPDATE proposals SET detail = json_set(detail, '$.{HELD_BY}', ?)"  # noqa: S608
            " WHERE library_id = ? AND folder = ? AND state = ?",
            (job, library, folder, state),
        )


def _left(_: Exception) -> None:
    """What is left as it was where one library's could not be taken up."""


def adopt(
    matches: MatchService, jobs: Jobs, write: Callable[[int, list[dict[str, Any]]], None]
) -> None:
    """What a version before 0107 left waiting, at the first start after it: albums that
    lyrics or a sound analysis were asked for, and that waited for something else, are looked
    up now; and what an action had found, waiting for a second go-ahead, is written. Not what
    couldn't be written: that waits until the user asks for it again. Nor what a cancelled job
    had found: that is given back (letting_go.py)."""
    conn = matches.proposals.conn
    asked: dict[tuple[int, str], list[str]] = defaultdict(list)
    for library, folder, action in conn.execute(
        "SELECT library_id, folder, action FROM asked ORDER BY created, folder"
    ).fetchall():
        asked[(int(library), str(action))].append(str(folder))

    def again(library: int, action: str, folders: list[str]) -> None:
        known = set(matches.libraries.albums_in(library))
        if action in FINDS and (there := [f for f in folders if f in known]):
            job = start(jobs, library, action, there)
            named = (jobs.get(job) or {}).get("name") or {"act": "Work on", "what": "albums"}
            log.info("Job %d: %s, asked for before", job, said(named), extra={"job": job})

    for (library, action), folders in asked.items():
        # One that can't be asked again is left, and the others are.
        alone(
            partial(again, library, action, folders),
            _left,
            log,
            "What was asked for before couldn't be asked again",
            library,
            action,
        )
    conn.execute("DELETE FROM asked")
    # Albums a run still going found something for are that run's to write.
    others = jobs.alive() | jobs.cancelled()
    left: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for (number,) in conn.execute(
        "SELECT id FROM proposals WHERE state = 'edited' ORDER BY library_id, folder"
    ).fetchall():
        found = matches.proposals.get(int(number))
        if (
            found
            and found["chosen"]
            and not found["detail"].get("apply_error")
            and matches.proposals.job_of(found["id"]) not in others
        ):
            left[int(found["library"])].append(found)
    for library, waiting in left.items():
        alone(
            partial(write, library, waiting),
            _left,
            log,
            "What an older version left waiting couldn't be written",
            library,
        )


# Noted once what an older version left waiting was taken up.
ADOPTED = "one_go.adopted"


def adopt_once(settings: Settings, *adopting: Callable[[], None]) -> None:
    """What a version before 0107 left is taken up at the first start after it, and never
    again: an edit that couldn't be written was, by itself, weeks later (rc.31 review)."""
    if settings.get(ADOPTED):
        return
    with whole(settings.conn):
        for adopt_from in adopting:
            adopt_from()
        settings.put(ADOPTED, True)
