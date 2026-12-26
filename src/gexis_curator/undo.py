# SPDX-License-Identifier: GPL-3.0-or-later
"""The undo record (M3; the wiki's Architecture page, section 3), kept by the service.

A worker hands over each record before it changes anything ('undo.keep'), and says
when the change is made ('undo.written'). A record holds what a file had around its
audio, as writing.py takes it apart; images are kept once each, by their SHA-256, in a
folder beside the database.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .db import whole

# Kept: handed over, the change not yet made. Written: made. Undone: put back.
# Left: undo found the file changed since, or gone, and left it as it was.
OPEN = ("kept", "written")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class UndoStore:
    def __init__(self, conn: sqlite3.Connection, images: Path) -> None:
        self.conn = conn
        self.images = images
        # How many records were added up, the last of them, and what they hold (_bytes).
        self._counted = (0, 0, 0)
        self._adding = threading.Lock()
        images.mkdir(mode=0o700, exist_ok=True)

    def keep(self, record: dict[str, Any]) -> int:
        """Keep a record, its images first; returns its number."""
        for digest, data in (record.get("images") or {}).items():
            self._image(digest, data)
        cursor = self.conn.execute(
            "INSERT INTO undo (job_id, library_id, folder, action, path_before, path_after,"
            " detail, head, tail, pages, images, state, created)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'kept', ?)",
            (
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
                _now(),
            ),
        )
        return int(cursor.lastrowid or 0)

    def keep_all(self, records: list[dict[str, Any]]) -> list[int]:
        """An album's records together, with one wait for the disk (decision 0110)."""
        for record in records:
            for digest, data in (record.get("images") or {}).items():
                self._image(digest, data)
        with whole(self.conn):
            return [self.keep({**record, "images": None}) for record in records]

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
        if note:
            row = self.conn.execute("SELECT detail FROM undo WHERE id = ?", (record,)).fetchone()
            detail = json.loads(row[0]) | {"note": note} if row else {"note": note}
            self.conn.execute(
                "UPDATE undo SET state = ?, detail = ?, changed = ? WHERE id = ?",
                (state, json.dumps(detail), _now(), record),
            )
        else:
            self.conn.execute(
                "UPDATE undo SET state = ?, changed = ? WHERE id = ?", (state, _now(), record)
            )

    def starting(self, record: int) -> None:
        """A file's old tags are about to be written into it (0106): a stop from here on may
        leave it half way, which is to be put right, not taken for someone else's change."""
        self.mark(record, "kept")

    def marked(self, results: list[dict[str, Any]]) -> None:
        """What putting records back came to, for each."""
        with whole(self.conn):
            for result in results:
                self.mark(result["id"], result["outcome"], result["note"] or None)

    def first(self, job: int) -> int | None:
        """A job's first record that can still be undone."""
        row = self.conn.execute(
            "SELECT MIN(id) FROM undo WHERE job_id = ? AND state IN ('kept', 'written')", (job,)
        ).fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def order(self, library: int, first: int) -> list[tuple[int, str]]:
        """Which job wrote to which folder of a library, from a record on, in the order they
        did, as far as it can still be undone."""
        return [
            (int(one), str(home))
            for one, home in self.conn.execute(
                "SELECT job_id, folder FROM undo WHERE library_id = ? AND state IN"
                " ('kept', 'written') AND id >= ? GROUP BY job_id, folder ORDER BY MIN(id)",
                (library, first),
            ).fetchall()
        ]

    def renewed(self, given: dict[str, Any]) -> None:
        """What became of a file's records as one job's change was taken from under the later
        ones (replay.py): kept together, so that no record tells of a file as it isn't."""
        for digest, data in (given.get("images") or {}).items():
            self._image(digest, data)
        with whole(self.conn):
            self.marked(given["results"])
            for record in given.get("renewed") or []:
                row = self.conn.execute(
                    "SELECT images FROM undo WHERE id = ?", (record["id"],)
                ).fetchone()
                uses = record.get("uses")
                self.conn.execute(
                    "UPDATE undo SET path_before = ?, path_after = ?, detail = ?, head = ?,"
                    " tail = ?, pages = ?, images = ?, state = ? WHERE id = ?",
                    (
                        record.get("path_before"),
                        record.get("path_after"),
                        json.dumps(record["detail"]),
                        record.get("head"),
                        record.get("tail"),
                        record.get("pages"),
                        json.dumps(uses) if isinstance(uses, list) else (row or ("[]",))[0],
                        record["state"],
                        record["id"],
                    ),
                )

    def rehoused(self, job: int, old: str, new: str) -> None:
        """What a job wrote to an album is under its folder's name now."""
        self.conn.execute(
            "UPDATE undo SET folder = ? WHERE job_id = ? AND folder = ?", (new, job, old)
        )

    def folders(self, job: int) -> list[str]:
        """The albums a job changed that can still be put back."""
        rows = self.conn.execute(
            "SELECT DISTINCT folder FROM undo WHERE job_id = ? AND state IN ('kept', 'written')"
            " ORDER BY folder",
            (job,),
        ).fetchall()
        return [row[0] for row in rows]

    def records(self, job: int, folder: str) -> tuple[list[dict[str, Any]], dict[str, bytes]]:
        """An album's open records, newest first, and the images they use."""
        rows = self.conn.execute(
            "SELECT id, action, path_before, path_after, detail, head, tail, pages, images,"
            " state FROM undo WHERE job_id = ? AND folder = ? AND state IN ('kept', 'written')"
            " ORDER BY id DESC",
            (job, folder),
        ).fetchall()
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
                    ),
                    row,
                    strict=True,
                )
            )
            record["detail"] = json.loads(record["detail"])
            record["uses"] = json.loads(record["uses"])
            for digest in record["uses"]:
                if digest not in images:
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
        images = sum(p.stat().st_size for p in self.images.iterdir() if not p.name.startswith("."))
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

    def prune(self) -> None:
        """Forget what was put back, and images no record uses any more."""
        self.conn.execute("DELETE FROM undo WHERE state = 'undone'")
        self._unused_images()

    def _unused_images(self) -> None:
        used: set[str] = set()
        for (uses,) in self.conn.execute("SELECT images FROM undo"):
            used.update(json.loads(uses))
        for path in self.images.iterdir():
            if path.name not in used and not path.name.startswith("."):
                with contextlib.suppress(OSError):
                    path.unlink()

    def clear(self, busy: set[int]) -> None:
        """Forget every record but those of jobs still running, and images no record uses."""
        self.conn.execute(
            "DELETE FROM undo WHERE job_id NOT IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(busy)),),
        )
        self._unused_images()
