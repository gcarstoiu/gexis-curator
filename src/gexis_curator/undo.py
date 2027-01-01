# SPDX-License-Identifier: GPL-3.0-or-later
"""The undo record (M3; the wiki's Architecture page, section 3), kept by the service.

A worker hands over each record before it changes anything ('undo.keep'), and says
when the change is made ('undo.written'). A record holds what a file had around its
audio, as writing.py takes it apart; images are kept once each, by their SHA-256, in a
folder beside the database. What was written to an album is found by its files' own paths
(trail.py).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import threading
import time
from collections import Counter, defaultdict, deque
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .db import whole
from .listing import AUDIO

# Kept: handed over, the change not yet made. Written: made. Undone: put back.
# Left: undo found the file changed since, or gone, and left it as it was. Next: a later
# record of a file as it will be once an earlier job's change is gone from under it, kept
# before the file is touched (replay.py).
OPEN = ("kept", "written")
# What putting a record back came to where something passing kept it from that, such as a full
# disk: the record stays as it is, with what failed, and Undo stays offered.
AGAIN = "again"
# Where a record's file was as it began, and where it left it: each has an index.
FIRST = "COALESCE(path_before, path_after)"
LAST = "COALESCE(path_after, path_before)"

# How many records are deleted at a time.
STEP = 200


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _up_to(folder: str, tops: Collection[str]) -> list[str]:
    """A folder, and those it is in as far as one of these, if it is in one."""
    each = [folder, *map(str, Path(folder).parents)]
    top = next((n for n, at in enumerate(each) if at in tops), 0)
    return each[: top + 1]


# The setting that has the last number a question before an Undo named.
TOLD = "undo_told"


class UndoStore:
    def __init__(self, conn: sqlite3.Connection, images: Path) -> None:
        self.conn = conn
        self.images = images
        # How many records were added up, the last of them, and what they hold (_bytes).
        self._counted = (0, 0, 0)
        self._adding = threading.Lock()
        # The images of records being kept now, and those of records kept since a tidying
        # began: none of them goes, whatever the tidying read before (tidied).
        self._guard = threading.Lock()
        self._keeping: Counter[str] = Counter()
        self._since: set[str] | None = None
        # Whether records went since the last tidying; one tidying at a time, given up as the
        # service stops: what is left goes with the next.
        self.untidy = False
        self._tidying = threading.Lock()
        # The last number given to a record: that of one that went is given to no other, as
        # whoever deletes some goes by numbers noted before.
        self._numbering = threading.Lock()
        # Over a restart, that holds up to the last number a question before an Undo named (told):
        # what is written after it is never taken for what there was then.
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (TOLD,)).fetchone()
        self._last = self._told = int(row[0]) if row else 0
        self.stopping = threading.Event()
        images.mkdir(mode=0o700, exist_ok=True)

    @contextlib.contextmanager
    def _kept(self, *records: dict[str, Any]) -> Iterator[None]:
        """Records being kept, their images first: those stay from here until the records
        that name them can be read by anyone."""
        images = {k: v for r in records for k, v in (r.get("images") or {}).items()}
        used = {*images, *(str(u) for r in records for u in r.get("uses") or ())}
        with self._guard:
            self._keeping.update(used)
        try:
            for digest, data in images.items():
                self._image(digest, data)
            yield
        finally:
            with self._guard:
                if self._since is not None:
                    self._since |= used
                self._keeping -= Counter(used)

    def keep(self, record: dict[str, Any]) -> int:
        """Keep a record, its images first; returns its number."""
        with self._kept(record):
            return self._added(record, "kept")

    def newest(self) -> int:
        """The number of the last record kept."""
        with self._numbering:
            row = self.conn.execute("SELECT COALESCE(MAX(id), 0) FROM undo").fetchone()
            self._last = max(self._last, int(row[0]))
            return self._last

    def seen(self) -> int:
        """The number of the last record that can be read now: of one being kept, which newest()
        may count already, a question asked now knows nothing."""
        return int(self.conn.execute("SELECT COALESCE(MAX(id), 0) FROM undo").fetchone()[0])

    def told(self, seen: int) -> None:
        """A number is given out as the last there was: none after it is ever that one or less."""
        with self._numbering:
            if seen > self._told:
                self.conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (TOLD, str(seen))
                )
                self._told = seen

    def _number(self) -> int:
        self.newest()
        with self._numbering:
            self._last += 1
            return self._last

    def _added(self, record: dict[str, Any], state: str) -> int:
        number = self._number()
        self.conn.execute(
            "INSERT INTO undo (id, job_id, library_id, folder, action, path_before, path_after,"
            " detail, head, tail, pages, images, state, created)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                number,
                record["job"],
                record["library"],
                record["folder"],
                record["action"],
                record.get("path_before"),
                record.get("path_after"),
                json.dumps(record.get("detail") or {}),
                record.get("head"),
                record.get("tail"),
                record.get("pages"),
                json.dumps(sorted(record.get("uses") or [])),
                state,
                _now(),
            ),
        )
        return number

    def keep_all(self, records: list[dict[str, Any]]) -> list[int]:
        """An album's records together, with one wait for the disk (decision 0110)."""
        with self._kept(*records), whole(self.conn):
            return [self._added(record, "kept") for record in records]

    def _image(self, digest: str, data: bytes) -> None:
        path = self.images / digest
        if path.exists():
            return
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("an image's checksum doesn't match it")
        temp = path.with_name(f".{digest}.new")
        with temp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)

    def written(self, update: dict[str, Any]) -> None:
        """The change is made: where the file is now, and what it is."""
        row = self.conn.execute("SELECT detail FROM undo WHERE id = ?", (update["id"],)).fetchone()
        if row is None:
            raise ValueError(f"no undo record {update['id']}")
        detail = json.loads(row[0]) | (update.get("detail") or {})
        self.conn.execute(
            "UPDATE undo SET state = 'written', path_after = COALESCE(?, path_after),"
            " detail = ?, changed = ? WHERE id = ?",
            (update.get("path_after"), json.dumps(detail), _now(), update["id"]),
        )

    def written_all(self, updates: list[dict[str, Any]]) -> None:
        with whole(self.conn):
            for update in updates:
                self.written(update)

    def mark(self, record: int, state: str, note: str | None = None) -> None:
        """What became of a record. One to be tried again (AGAIN) stays as it is, and says
        what kept it from being put back, and when."""
        if note:
            row = self.conn.execute("SELECT detail FROM undo WHERE id = ?", (record,)).fetchone()
            said = {"again": {"why": note, "when": _now()}} if state == AGAIN else {"note": note}
            detail = json.dumps((json.loads(row[0]) if row else {}) | said)
            self.conn.execute("UPDATE undo SET detail = ? WHERE id = ?", (detail, record))
        if state != AGAIN:
            self.conn.execute(
                "UPDATE undo SET state = ?, changed = ? WHERE id = ?", (state, _now(), record)
            )
            self.untidy = self.untidy or state == "undone"

    def starting(self, record: int) -> None:
        """A file's old tags are about to be written into it (0106): a stop from here on may
        leave it half way, which is to be put right, not taken for someone else's change."""
        self.mark(record, "kept")

    def making(self, given: dict[str, Any]) -> None:
        """Where a worker is about to copy files of an album to, each with what it is of: kept
        with the job's unit for as long as that isn't done (Jobs.kept_with). Until a file is there
        whole it has a hidden name, and no record. first: those told of before are all there."""
        whose = (given["job"], given["folder"])
        row = self.conn.execute(
            "SELECT result FROM units WHERE job_id = ? AND subject = ? AND state = 'pending'", whose
        ).fetchone()
        kept = json.loads(row[0]) if row and row[0] else {}
        before = [] if given.get("first") else kept.get("making") or []
        self.conn.execute(
            "UPDATE units SET result = ? WHERE job_id = ? AND subject = ? AND state = 'pending'",
            (json.dumps({**kept, "making": [*before, *given["files"]]}), *whose),
        )

    def going(self, records: list[int]) -> None:
        """The files these say were made are about to be deleted, one after the other."""
        with whole(self.conn):
            self.conn.executemany(
                "UPDATE undo SET detail = json_set(detail, '$.going', json('true')) WHERE id = ?",
                [(record,) for record in records],
            )

    def across(self, record: int) -> None:
        """A file is about to go from one disk to another, or between two mounts: a stop may
        leave it in both places, the same in each."""
        row = self.conn.execute("SELECT detail FROM undo WHERE id = ?", (record,)).fetchone()
        detail = json.dumps(json.loads(row[0]) | {"across": True})
        self.conn.execute("UPDATE undo SET detail = ? WHERE id = ?", (detail, record))

    def marked(self, results: list[dict[str, Any]]) -> None:
        """What putting records back came to, for each. A folder a job made, or a file of the
        artist's, where other albums are still: whoever leaves it last takes it away (stays:
        the folder; of: what a file is a copy of, where its record didn't say)."""
        with whole(self.conn):
            for result in results:
                if not result.get("handed"):
                    self.mark(result["id"], result["outcome"], result["note"] or None)
            for result in results:
                if result.get("stays"):
                    folds = bool(result.get("folds"))
                    self._handed_on(result["id"], str(result["stays"]), folds)
                elif result.get("went"):
                    self._made_again(result["id"])
                if result.get("of"):
                    # The album it goes to came from another folder, perhaps another artist's.
                    self.conn.execute(
                        "UPDATE undo SET detail = json_set(detail, '$.of', ?) WHERE id = ?",
                        (result["of"], result["id"]),
                    )

    def left_empty(self, records: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, int]]:
        """The rights of the folders these records' files were in, as the last album to leave
        each had them kept: another album goes back into it first, perhaps."""
        folders = {
            str(folder)
            for r in records
            if r["path_before"] and r["action"] != "folder"
            for folder in Path(r["path_before"]).parents
        }
        rows = self.conn.execute(
            f"SELECT path_before, json_extract(detail, '$.was') FROM undo WHERE {FIRST} IN"  # noqa: S608
            " (SELECT value FROM json_each(?)) AND action = 'folder' AND path_before IS NOT NULL"
            " AND state IN ('kept', 'written') AND json_extract(detail, '$.was') IS NOT NULL"
            " ORDER BY id",
            (json.dumps(sorted(folders)),),
        ).fetchall()
        return {str(folder): json.loads(was) for folder, was in rows}

    def given_to(self, records: Mapping[int, tuple[int, str]]) -> None:
        """Records of files that another album took along since, to what was written to that
        one: they go back, or go, with it (by job and folder)."""
        with whole(self.conn):
            for record, (job, folder) in records.items():
                row = self.conn.execute(
                    "SELECT job_id, library_id, folder FROM undo WHERE job_id = ? AND folder = ?"
                    " LIMIT 1",
                    (job, folder),
                ).fetchone()
                if row is not None:
                    self._now_of(record, row)

    def _made_again(self, record: int) -> None:
        """A folder a job made, which is gone: where another album had left it, that one's Undo
        makes it again, and has its record to take it away then."""
        first = FIRST.replace("path", "o.path")
        row = self.conn.execute(
            f"SELECT o.job_id, o.library_id, o.folder FROM undo o, undo r WHERE r.id = ?"  # noqa: S608
            f" AND {first} = r.path_after AND o.action = 'folder' AND o.path_before IS NOT NULL"
            " AND o.state IN ('kept', 'written') AND json_extract(o.detail, '$.made') = 0"
            " AND COALESCE(o.path_after, o.path_before) = o.path_before"
            " AND (o.job_id != r.job_id OR o.folder != r.folder) ORDER BY o.id DESC LIMIT 1",
            (record,),
        ).fetchone()
        if row is not None:
            self._now_of(record, row)
            return
        [at] = self.conn.execute("SELECT path_after FROM undo WHERE id = ?", (record,)).fetchone()
        self._handed_on(record, str(at), by=FIRST)

    def _now_of(self, record: int, write: Sequence[Any]) -> None:
        """A record that is another write's from here on: a job, its library and the folder."""
        self.conn.execute(
            "UPDATE undo SET state = 'written', job_id = ?, library_id = ?, folder = ?,"
            " created = COALESCE((SELECT MIN(o.created) FROM undo o WHERE o.job_id = ? AND"
            " o.folder = ? AND o.id != undo.id), created) WHERE id = ?",
            (*write, write[0], write[2], record),
        )

    def _handed_on(self, record: int, folder: str, folds: bool = False, by: str = LAST) -> bool:
        """A folder's record goes to another album in it that can still be undone, one of the
        same job where there is one; that of a file of the artist's to another there: a copied
        one's to a copy if one is, a moved one's to one that left the same folder. folds: it has
        other capitals now, and its disk doesn't tell them apart: whatever the others' records
        call it, it is theirs. by: FIRST, for one that was in that folder. Whether one is."""
        first, end = f"{folder.rstrip('/')}/", f"{folder.rstrip('/')}0"  # "0" follows "/"
        path, was = by.replace("path", "o.path"), FIRST.replace("path", "o.path")
        if folds:  # one by one, as no index is of that
            first, end, path = first.lower(), end.lower(), f"lower({path})"
        old = self.conn.execute(
            "SELECT path_before FROM undo WHERE id = ? AND action = 'move'", (record,)
        ).fetchone()
        left = f"{os.path.dirname(old[0])}/" if old and old[0] else ""
        row = self.conn.execute(
            f"SELECT o.job_id, o.library_id, o.folder FROM undo o, undo r WHERE r.id = ?"  # noqa: S608
            f" AND {path} >= ? AND {path} < ?"
            " AND o.state IN ('kept', 'written') AND o.action != 'folder' AND o.id != r.id"
            " AND (r.action = 'folder' OR json_extract(o.detail, '$.of_the_artist') IS NULL)"
            " ORDER BY r.action = 'copy' AND o.action = 'copy' DESC,"
            " r.action != 'folder' AND o.action IN ('move', 'tags') DESC,"
            f" substr({was}, 1, ?) = ? DESC, o.job_id = r.job_id DESC, o.id DESC LIMIT 1",
            (record, first, end, len(left), left),
        ).fetchone()
        if row is not None:
            self._now_of(record, row)
        return row is not None

    def without(self, job: int, library: int, folder: str) -> None:
        """What a write says of an album that was deleted is forgotten; what it says of files
        and folders that are still there for others, such as the artist's picture, is theirs."""
        with whole(self.conn):
            rows = self.conn.execute(
                "SELECT id, action, path_before, path_after, json_extract(detail, '$.made') FROM"
                " undo WHERE job_id = ? AND library_id = ? AND folder = ?"
                " AND state IN ('kept', 'written')",
                (job, library, folder),
            ).fetchall()
            others = []
            for record, action, before, after, made in rows:
                at = str(after or before)
                if action == "folder" and not made and before == at:
                    others.append((record, str(before), FIRST))  # one it left empty
                elif action == "folder" and made and os.path.isdir(at):
                    others.append((record, at, LAST))
                elif action in ("move", "copy") and os.path.lexists(at):
                    others.append((record, os.path.dirname(at), LAST))
            self.conn.execute(
                "DELETE FROM undo WHERE job_id = ? AND library_id = ? AND folder = ?"
                " AND id NOT IN (SELECT value FROM json_each(?))",
                (job, library, folder, json.dumps([record for record, _, _ in others])),
            )
            # Those of its own that nobody is there for go too, once all are asked for. Fan art
            # in a folder of its own is the artist's too, whose folder the album was in.
            files = [str(a or b) for _, kind, b, a, _ in rows if kind != "folder"]
            music = [f for f in files if os.path.splitext(f)[1].lower() in AUDIO]
            albums = {os.path.dirname(f) for f in music}
            tops = {os.path.dirname(album) for album in albums}
            away = {
                record: any(self._handed_on(record, near, by=by) for near in _up_to(at, tops))
                for record, at, by in others
            }
            self.conn.executemany(
                "DELETE FROM undo WHERE id = ?", [(r,) for r, theirs in away.items() if not theirs]
            )

    def coming(self, given: dict[str, Any]) -> None:
        """A file is about to be put as it is without one job's change (mine), under later
        ones: what the later records then say of it (renewed), and how to know the file by
        then, kept before it is touched. A stop from here on is put right by came() or by
        beginning anew."""
        mine, renewed = [int(i) for i in given["mine"]], given.get("renewed") or []
        with self._kept({**given, "uses": None}, *renewed), whole(self.conn):
            detail = self._forgotten(mine[0])
            rows = []
            for record in renewed:
                # One of a write that had none, as the file wasn't there then: in the place of
                # one of this job's (take), or a new one.
                like, whose = record.get("new"), record["id"]
                job, library, folder, images = self.conn.execute(
                    "SELECT job_id, library_id, folder, images FROM undo WHERE id = ?",
                    (like or whose,),
                ).fetchone()
                uses = record.get("uses")
                whose = record["take"] if like else whose
                as_it_is = {"for": whose, "as": record["state"], "by": mine[0]}
                new = {
                    **record,
                    "job": job,
                    "library": library,
                    "folder": folder,
                    "detail": {**record["detail"], "next": as_it_is},
                    "uses": uses if isinstance(uses, list) else json.loads(images),
                }
                rows.append(self._added(new, "next"))
            detail["next"] = {"rows": rows, **{k: given.get(k) for k in ("sha", "at", "began")}}
            self.conn.execute(
                "UPDATE undo SET detail = ? WHERE id = ?", (json.dumps(detail), mine[0])
            )

    def _forgotten(self, record: int) -> dict[str, Any]:
        """A record's detail, without what an earlier try kept to come."""
        row = self.conn.execute("SELECT detail FROM undo WHERE id = ?", (record,)).fetchone()
        detail: dict[str, Any] = json.loads(row[0])
        for old in (detail.pop("next", None) or {}).get("rows") or []:
            self.conn.execute("DELETE FROM undo WHERE id = ? AND state = 'next'", (old,))
        return detail

    def came(self, mine: list[int]) -> list[int]:
        """The file is as coming() said: its later records are those kept then, and this
        job's own are done with, which the end of the album marks (done: the names the file
        had before and after it). Until then they are of the file as the first later one found
        it, so that what came after is found by them still (trail.py). Gives those of its own
        records that a later write has from here on."""
        handed = []
        with whole(self.conn):
            row = self.conn.execute("SELECT detail FROM undo WHERE id = ?", (mine[0],)).fetchone()
            coming = json.loads(row[0]).get("next") or {}
            for number in coming.get("rows") or []:
                kept = self.conn.execute(
                    "SELECT detail FROM undo WHERE id = ?", (number,)
                ).fetchone()
                if kept is None:
                    continue
                detail = json.loads(kept[0])
                it = detail.pop("next")
                if it["for"] is None or it["for"] in mine:
                    handed += [int(it["for"])] if it["for"] is not None else []
                    self._stands(number, it["for"], detail)
                    continue
                self.conn.execute(
                    "UPDATE undo SET (path_before, path_after, detail, head, tail, pages, images,"
                    " state) = (SELECT path_before, path_after, ?, head, tail, pages, images, ?"
                    " FROM undo WHERE id = ?) WHERE id = ?",
                    (json.dumps(detail), it["as"], number, it["for"]),
                )
            for number in coming.get("rows") or []:
                self.conn.execute("DELETE FROM undo WHERE id = ? AND state = 'next'", (number,))
            for record in (r for r in mine if r not in handed):
                detail = self._forgotten(record)
                began = coming.get("began") if coming.get("at") else None  # else it is gone
                was = self.conn.execute(
                    "SELECT path_before, path_after FROM undo WHERE id = ?", (record,)
                ).fetchone()
                self.conn.execute(
                    "UPDATE undo SET detail = ?, path_before = COALESCE(?, path_before),"
                    " path_after = COALESCE(?, path_after) WHERE id = ?",
                    (json.dumps({**detail, "done": list(was)}), began, began, record),
                )
        return handed

    def stood(self, records: Collection[int]) -> bool:
        """Whether each of these was made by an Undo, of what a later write would have done to a
        file that is there again (_stands): that write itself wrote nothing more."""
        found = self.conn.execute(
            "SELECT COUNT(*) FROM undo WHERE id IN (SELECT value FROM json_each(?))"
            " AND json_extract(detail, '$.stood')",
            (json.dumps(sorted(records)),),
        ).fetchone()
        return int(found[0]) == len(records)

    def _stands(self, number: int, instead: int | None, detail: dict[str, Any]) -> None:
        """A later write's record of what is there again, as old as the rest of that write: in
        the place of another, which is done with, so that it stands before what came later."""
        self.conn.execute(
            "UPDATE undo SET state = 'written', detail = ?, created = COALESCE((SELECT"
            " MIN(o.created) FROM undo o WHERE o.job_id = undo.job_id AND"
            " o.folder = undo.folder AND o.id != undo.id), created) WHERE id = ?",
            (json.dumps({**detail, "stood": True}), number),
        )
        if instead is not None:
            self.conn.execute("DELETE FROM undo WHERE id = ?", (instead,))
            self.conn.execute("UPDATE undo SET id = ? WHERE id = ?", (instead, number))

    def passed_on(self, given: dict[str, Any]) -> None:
        """Records of the folders a job had left empty, to a later write that left the album's
        folder then (to), in place of those it says so of (for)."""
        with whole(self.conn):
            for record in given["records"]:
                self.conn.execute(
                    "UPDATE undo SET (job_id, library_id, folder, created) = (SELECT o.job_id,"
                    " o.library_id, o.folder, o.created FROM undo o WHERE o.id = ?) WHERE id = ?",
                    (given["to"], record),
                )
            for record in given["for"]:
                self.mark(record, "undone")

    def rehoused(self, job: int, old: str, new: str) -> None:
        """What a job wrote to an album is under its folder's name now."""
        self.conn.execute(
            "UPDATE undo SET folder = ? WHERE job_id = ? AND folder = ?", (new, job, old)
        )

    def moved_on(self, records: list[dict[str, Any]]) -> None:
        """Records of files that went along with an album that has its old folder back."""
        with whole(self.conn):
            self.conn.executemany(
                "UPDATE undo SET path_before = iif(path_before IS NULL, NULL, ?),"
                " path_after = iif(path_after IS NULL, NULL, ?) WHERE id = ?",
                [(r.get("path_before"), r.get("path_after"), r["id"]) for r in records],
            )

    def folders(self, job: int) -> list[str]:
        """The albums a job changed that can still be put back, the last written first: one may
        have the folder another had before."""
        rows = self.conn.execute(
            # By library: all of it is in that index, and none of the kept bytes is read.
            "SELECT folder FROM undo WHERE library_id IN (SELECT id FROM libraries)"
            " AND state IN ('kept', 'written') AND +job_id = ?"
            " GROUP BY folder ORDER BY MAX(id) DESC",
            (job,),
        ).fetchall()
        return [row[0] for row in rows]

    def about(self, job: int, folder: str) -> tuple[str, dict[str, str] | None]:
        """When a job wrote to an album; and, where an Undo of it got only so far, when that
        was and why."""
        when, tried = self.conn.execute(
            "SELECT MIN(created), MAX(json_extract(detail, '$.again')) FROM undo WHERE job_id = ?"
            " AND folder = ? AND state IN ('kept', 'written')",
            (job, folder),
        ).fetchone()
        return str(when), json.loads(tried) if tried else None

    def copied(self, job: int, folder: str, only: Collection[int] | None = None) -> int:
        """How many files an Undo of a copy deletes; only: of these records."""
        which = " AND id IN (SELECT value FROM json_each(?))" if only is not None else ""
        given = (job, folder, *([json.dumps(sorted(only))] if only is not None else []))
        return int(
            self.conn.execute(
                "SELECT COUNT(*) FROM undo WHERE job_id = ? AND folder = ? AND action = 'copy'"  # noqa: S608
                " AND state IN ('kept', 'written')"
                f" AND json_extract(detail, '$.of_the_artist') IS NULL{which}",
                given,
            ).fetchone()[0]
        )

    def back(self, job: int, folder: str) -> list[str]:
        """Where the files of an album were that an Undo put back before it got no further."""
        return [
            str(row[0])
            for row in self.conn.execute(
                "SELECT path_before FROM undo WHERE job_id = ? AND folder = ? AND"
                " state = 'undone' AND path_before IS NOT NULL",
                (job, folder),
            )
        ]

    def can(self, job: int, folder: str, only: Collection[int] | None = None) -> bool:
        """Whether what a job wrote to an album can still be undone; only: of these records."""
        return self._any("+state IN ('kept', 'written')", job, folder, only)

    def _any(self, state: str, job: int, folder: str, only: Collection[int] | None) -> bool:
        which = " AND id IN (SELECT value FROM json_each(?))" if only is not None else ""
        given = (job, folder, *([json.dumps(sorted(only))] if only is not None else []))
        return (
            self.conn.execute(
                f"SELECT 1 FROM undo WHERE job_id = ? AND folder = ? AND {state}{which} LIMIT 1",  # noqa: S608
                given,
            ).fetchone()
            is not None
        )

    def written_since(self, job: int) -> bool:
        """Whether another job wrote anything since one began to that can still be undone."""
        first = self.conn.execute("SELECT MIN(id) FROM undo WHERE job_id = ?", (job,)).fetchone()[0]
        return (
            first is not None
            and self.conn.execute(
                "SELECT 1 FROM undo WHERE id > ? AND job_id != ?"
                " AND +state IN ('kept', 'written') LIMIT 1",
                (first, job),
            ).fetchone()
            is not None
        )

    def begun_back(self, job: int, folder: str, only: Collection[int] | None = None) -> bool:
        """Whether some of an album's records were put back, and not yet forgotten."""
        return self._any("state = 'undone'", job, folder, only)

    def outline(self, job: int, folder: str) -> list[dict[str, Any]]:
        """An album's open records without their bytes: number, action, paths, whether a
        folder was made by the job, and whether it is a file of the artist's."""
        rows = self.conn.execute(
            "SELECT id, action, path_before, path_after, json_extract(detail, '$.made'),"
            " json_extract(detail, '$.of_the_artist') IS NOT NULL FROM undo"
            " WHERE job_id = ? AND folder = ? AND state IN ('kept', 'written') ORDER BY id",
            (job, folder),
        ).fetchall()
        keys = ("id", "action", "before", "after", "made", "artist")
        return [dict(zip(keys, row, strict=True)) for row in rows]

    def bare(
        self, job: int, folder: str, only: Collection[int] | None = None
    ) -> list[dict[str, Any]]:
        """An album's open records, newest first, without the bytes they keep: what an Undo is
        looked at by before it begins. only: of these."""
        rows = self.conn.execute(
            "SELECT id, action, path_before, path_after, detail, state, job_id, folder FROM undo"
            " WHERE job_id = ? AND folder = ? AND state IN ('kept', 'written') ORDER BY id DESC",
            (job, folder),
        ).fetchall()
        keys = ("id", "action", "path_before", "path_after", "detail", "state", "job", "folder")
        return [
            {**dict(zip(keys, row, strict=True)), "detail": json.loads(row[4])}
            for row in rows
            if only is None or row[0] in only
        ]

    def wrote_into(self, paths: Iterable[str]) -> dict[str, list[tuple[str, str, str]]]:
        """Of these files, those that whole files were written to, whatever became of that:
        each time the audio's checksum before, and the file's before and after."""
        out: dict[str, list[tuple[str, str, str]]] = {}
        for path in paths:
            # Either name: one that was renamed with it may have its old one back.
            rows = self.conn.execute(
                "SELECT detail FROM undo WHERE id IN ("
                "SELECT id FROM undo WHERE COALESCE(path_before, path_after) = ?1 UNION "
                "SELECT id FROM undo WHERE COALESCE(path_after, path_before) = ?1)"
                " AND action = 'tags' ORDER BY id",
                (path,),
            ).fetchall()
            found = [json.loads(row[0]) for row in rows]
            keys = ("digest", "sha_before", "sha_after")
            if each := [
                (d[keys[0]], d[keys[1]], d[keys[2]]) for d in found if all(map(d.get, keys))
            ]:
                out[path] = each
        return out

    def goes_back(self, job: int) -> dict[str, int]:
        """How many files an Undo gives back their place, of each album a job moved."""
        return {
            str(folder): int(n)
            for folder, n in self.conn.execute(
                "SELECT folder, COUNT(DISTINCT path_before) FROM undo WHERE job_id = ?"
                " AND state IN ('kept', 'written') AND action IN ('tags', 'move')"
                " AND json_extract(detail, '$.of_the_artist') IS NULL GROUP BY folder",
                (job,),
            ).fetchall()
        }

    def sources(self, records: Collection[int]) -> list[tuple[str | None, str | None]]:
        """Where each of these records' files were (a copy's: its original), and where they went."""
        rows = self.conn.execute(
            "SELECT COALESCE(path_before, json_extract(detail, '$.of')), path_after FROM undo"
            " WHERE id IN (SELECT value FROM json_each(?)) AND action != 'folder'",
            (json.dumps(sorted(records)),),
        ).fetchall()
        return [(row[0], row[1]) for row in rows]

    def records(
        self, job: int, folder: str, only: Collection[int] | None = None
    ) -> tuple[list[dict[str, Any]], dict[str, bytes]]:
        """An album's open records, newest first, and the images they use; only: of these."""
        rows = self.conn.execute(
            "SELECT id, action, path_before, path_after, detail, head, tail, pages, images,"
            " state, job_id, folder FROM undo WHERE job_id = ? AND folder = ?"
            " AND state IN ('kept', 'written')"
            " ORDER BY id DESC",
            (job, folder),
        ).fetchall()
        if only is not None:
            rows = [row for row in rows if row[0] in only]
        records, images = [], {}
        for row in rows:
            record = dict(
                zip(
                    (
                        "id",
                        "action",
                        "path_before",
                        "path_after",
                        "detail",
                        "head",
                        "tail",
                        "pages",
                        "uses",
                        "state",
                        "job",
                        "folder",
                    ),
                    row,
                    strict=True,
                )
            )
            record["detail"] = json.loads(record["detail"])
            record["uses"] = json.loads(record["uses"])
            for digest in record["uses"]:
                if digest not in images:
                    # One that isn't there keeps its own record from being put back, no other.
                    with contextlib.suppress(OSError):
                        images[digest] = (self.images / digest).read_bytes()
            records.append(record)
        return records, images

    def jobs(self, library: int) -> dict[int, dict[str, int]]:
        """For each job with changes, its albums that can still be put back."""
        rows = self.conn.execute(
            "SELECT job_id, COUNT(DISTINCT folder) FROM undo WHERE library_id = ?"
            " AND state IN ('kept', 'written') GROUP BY job_id",
            (library,),
        ).fetchall()
        return {job: {"albums": albums} for job, albums in rows}

    def albums(self, library: int) -> dict[tuple[int, str], str]:
        """Each job and album folder that can still be put back, with when it was written."""
        rows = self.conn.execute(
            "SELECT job_id, folder, MIN(created) FROM undo WHERE library_id = ?"
            " AND state IN ('kept', 'written') GROUP BY job_id, folder",
            (library,),
        ).fetchall()
        return {(int(job), str(folder)): str(created) for job, folder, created in rows}

    def space(self) -> dict[str, int]:
        """What undo holds on disk: the records' bytes and the images', and how many
        albums can still be put back."""
        records = self._bytes()
        albums = self.conn.execute(
            "SELECT COUNT(DISTINCT job_id || ':' || folder) FROM undo"
            " WHERE state IN ('kept', 'written')"
        ).fetchone()[0]
        images = 0
        for path in self.images.iterdir():
            if not path.name.startswith("."):
                with contextlib.suppress(OSError):  # one removed meanwhile counts nothing
                    images += path.stat().st_size
        return {"bytes": records + images, "albums": int(albums)}

    def _bytes(self) -> int:
        """What the records hold. A record keeps its size, so only those added since the last
        time are read, unless some went: reading them all took 2 to 6 seconds each time a job
        moved on (George's log of 24 December 2026)."""
        with self._adding:
            count, last, held = self._counted
            now, top = self.conn.execute(
                "SELECT COUNT(*), COALESCE(MAX(id), 0) FROM undo"
            ).fetchone()
            size = (
                "SELECT COUNT(*), COALESCE(SUM(LENGTH(detail) + COALESCE(LENGTH(head), 0)"
                " + COALESCE(LENGTH(tail), 0) + COALESCE(LENGTH(pages), 0)), 0) FROM undo"
                " WHERE id > ? AND id <= ?"
            )
            new, added = self.conn.execute(size, (last, top)).fetchone()
            if now != count + new:
                held, (_, added) = 0, self.conn.execute(size, (0, top)).fetchone()
            self._counted = (int(now), int(top), int(held) + int(added))
            return self._counted[2]

    def prune(self, undoing: Collection[int] = ()) -> None:
        """Forget what was put back, and images no record uses any more: once, as an Undo or
        whatever else forgot records has ended, and in a thread. Records are kept all the
        while: the images of any of them stay (_kept). undoing: the jobs an Undo is under way
        of, whose records say how far it is."""
        with self._tidying:
            self._tidied(set(undoing))

    def _tidied(self, undoing: set[int]) -> None:
        self.untidy = False
        with self._guard:
            self._since = set()
        try:
            self._forget([[n] for n in self._undone(undoing)])
            self._unused_images()
        finally:
            with self._guard:
                self._since = None

    def ended(self) -> None:
        """Wait for a tidying under way, once the service is stopping."""
        with self._tidying:
            pass

    def _undone(self, undoing: set[int]) -> list[int]:
        """What was put back; but for an album that isn't back whole, whose next try is to
        know what is (back)."""
        return [
            int(number)
            for (library,) in self.conn.execute(
                "SELECT DISTINCT library_id FROM undo ORDER BY library_id"
            ).fetchall()
            for number, job in self.conn.execute(
                "SELECT id, job_id FROM undo u WHERE library_id = ? AND state = 'undone' AND"
                " NOT EXISTS (SELECT 1 FROM undo o WHERE o.job_id = u.job_id AND"
                " o.folder = u.folder AND +o.state IN ('kept', 'written'))",
                (library,),
            ).fetchall()
            if job not in undoing
        ] + [
            # What was to come of a file whose Undo was given up, or cleared.
            int(number)
            for (number,) in self.conn.execute(
                "SELECT id FROM undo n WHERE n.library_id IN (SELECT id FROM libraries)"
                " AND n.state = 'next' AND NOT EXISTS (SELECT 1 FROM undo j WHERE"
                " j.id = json_extract(n.detail, '$.next.by') AND j.state IN ('kept', 'written'))"
            ).fetchall()
        ]

    def _forget(self, records: Iterable[list[int]], but: Collection[int] = ()) -> None:
        """Records deleted, some at a time: whatever else is to be kept waits for each. What
        belongs together goes at once. but: none of these jobs', whatever was noted."""
        left = deque(records)
        spared = json.dumps(sorted(but))
        while left and not self.stopping.is_set():
            some: list[int] = []
            while left and len(some) < STEP:
                some += left.popleft()
            began = time.monotonic()
            self.conn.execute(
                "DELETE FROM undo WHERE id IN (SELECT value FROM json_each(?))"
                " AND job_id NOT IN (SELECT value FROM json_each(?))",
                (json.dumps(some), spared),
            )
            if left:
                time.sleep(min(time.monotonic() - began, 0.2))

    def _unused_images(self) -> None:
        there = [p for p in self.images.iterdir() if not p.name.startswith(".")]
        if not there:
            return
        used: set[str] = set()
        for uses in {row[0] for row in self.conn.execute("SELECT images FROM undo")}:
            used.update(json.loads(uses))
        for path in there:
            if self.stopping.is_set():
                return
            if path.name in used:
                continue
            with self._guard:
                if path.name in self._keeping or path.name in (self._since or ()):
                    continue
                with contextlib.suppress(OSError):
                    path.unlink()

    def clear(self, busy: Collection[int], upto: int | None = None) -> None:
        """Forget every record there was when Clear was pressed (upto: newest() then) but those
        of these jobs, and images no record uses. An album goes whole or not at all: one that
        was being written then keeps all of its records, though its job has ended since. In a
        thread, as prune, and one after the other."""
        last = self.newest() if upto is None else upto
        with self._tidying:
            albums: dict[tuple[int, str], list[int]] = defaultdict(list)
            for number, job, folder in self.conn.execute(
                "SELECT id, job_id, folder FROM undo"
                " WHERE job_id NOT IN (SELECT value FROM json_each(?)) ORDER BY id",
                (json.dumps(sorted(busy)),),
            ).fetchall():
                albums[(int(job), str(folder))].append(int(number))
            self._forget((of for of in albums.values() if of[-1] <= last), busy)
            self._tidied(set(busy))
