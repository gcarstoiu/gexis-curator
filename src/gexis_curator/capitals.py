# SPDX-License-Identifier: GPL-3.0-or-later
"""Folders whose capitals changed on a disk that doesn't tell them apart (the band, The Band).
Rename corrects those of an album's folder and of the artist's folder it is in, where the
artist's other albums are too; to the index, which goes by names, those would be gone and
others there, not identified. A check carries over what is known of them: on such a disk both
names are the one folder."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path

from .db import whole
from .undo import FIRST, LAST
from .writing import alike

# Every table that knows an album by its folder.
_TABLES = (
    "folders",
    "files",
    "ignored",
    "sound",
    "lyrics",
    "asked",
    "folder_hints",
    "kept_copies",
    "damage_marks",
    "proposals",
    "undo",
)


def _is_one(one: Path, other: Path) -> bool:
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def changed(known: Iterable[str], found: Iterable[str], root: Path) -> dict[str, str]:
    """The folders of the index that are listed with other capitals now, or their accents stored
    the other way, and the folders they are in: each with its new name. Asks the disk only where
    a name went and one came."""
    there, had = set(found), set(known)
    came = {alike(folder): folder for folder in there - had}
    out: dict[str, str] = {}
    for old in had - there if came else ():
        new = came.get(alike(old))
        if new is None or not _is_one(root / old, root / new):
            continue
        olds, news = old.split("/"), new.split("/")
        if len(olds) != len(news):
            continue
        for n in range(1, len(olds) + 1):
            one, other = "/".join(olds[:n]), "/".join(news[:n])
            if one != other:
                out[one] = other
    return out


def _steps(names: Mapping[str, str]) -> Iterator[tuple[str, str]]:
    """Each folder whose own name changed, by the name it has once those above it are done."""
    for old in sorted(names, key=lambda name: name.count("/")):
        above, _, leaf = old.rpartition("/")
        now = f"{names.get(above, above)}/{leaf}" if above else leaf
        if now != names[old]:
            yield now, names[old]


def _now(names: Mapping[str, str]) -> Callable[[str], str]:
    """A folder's name now, whatever it was called when it was in one of these: the album's
    own, or one it had before its last rename."""
    steps = [(f"{was}/", f"{new}/") for was, new in _steps(names)]

    def now(folder: str) -> str:
        folder = names.get(folder, folder)
        for was, new in steps:
            if folder.startswith(was):
                folder = new + folder[len(was) :]
        return folder

    return now


def _written(conn: sqlite3.Connection, library: int, now: Callable[[str], str]) -> None:
    """The folders a library's jobs name, for its albums' Changes and their Undo: all read once,
    as thousands of albums have many jobs, and those written that changed."""
    renamed = []
    for job, seq, *folders in conn.execute(
        "SELECT job_id, seq, subject, json_extract(result, '$.from'), json_extract(result, '$.to')"
        " FROM units WHERE job_id IN"
        " (SELECT id FROM jobs WHERE json_extract(params, '$.library') = ?)",
        (library,),
    ):
        new = [now(f) if isinstance(f, str) else f for f in folders]
        if new != folders:
            renamed.append((*new, job, seq))
    conn.executemany(
        "UPDATE units SET subject = ?, result = iif(json_type(result) = 'object',"
        " json_replace(result, '$.from', ?, '$.to', ?), result) WHERE job_id = ? AND seq = ?",
        renamed,
    )


def _history(conn: sqlite3.Connection, library: int, names: Mapping[str, str]) -> None:
    """What was written to albums in these folders, whatever they were called then: Undo knows
    an album by its files' own paths and by the folders its jobs named (trail.py), and what
    was written before would seem to be of others. Not the record of the folder's own change:
    that is what gives it its old capitals back."""
    [root] = conn.execute("SELECT folder FROM libraries WHERE id = ?", (library,)).fetchone()

    def renamed(what: str) -> str:
        return f"iif(substr({what}, 1, :n) = :was, :new || substr({what}, :n + 1), {what})"

    to = "json_extract(detail, '$.to')"
    detail = f"iif({to} IS NULL, detail, json_replace(detail, '$.to', {renamed(to)}))"
    for was, new in _steps(names):
        # "0" follows "/": all that begins with the folder's name, by the index.
        conn.execute(
            "UPDATE undo SET folder = :new || substr(folder, :n + 1)"
            " WHERE folder >= :was AND folder < :end AND library_id = :library",
            {
                **{"was": f"{was}/", "new": f"{new}/", "end": f"{was}0", "n": len(was) + 1},
                "library": library,
            },
        )
        old, now = (f"{str(root).rstrip('/')}/{folder}" for folder in (was, new))
        conn.execute(
            f"UPDATE undo SET path_before = {renamed('path_before')},"  # noqa: S608
            f" path_after = {renamed('path_after')}, detail = {detail}"
            f" WHERE id IN (SELECT id FROM undo WHERE {FIRST} >= :was AND {FIRST} < :end"
            f" UNION SELECT id FROM undo WHERE {LAST} >= :was AND {LAST} < :end)",
            {"was": f"{old}/", "new": f"{now}/", "end": f"{old}0", "n": len(old) + 1},
        )
    _written(conn, library, _now(names))


def carried(conn: sqlite3.Connection, library: int, names: Mapping[str, str]) -> None:
    """What is kept of these folders, by any name they had, is under their new one. In a
    thread: a second's work, where the records are many."""
    with whole(conn):
        conn.execute("CREATE TEMP TABLE IF NOT EXISTS respelled (old TEXT PRIMARY KEY, new TEXT)")
        conn.execute("DELETE FROM temp.respelled")
        conn.executemany("INSERT INTO temp.respelled VALUES (?, ?)", list(names.items()))
        for table in _TABLES:
            conn.execute(
                f"UPDATE OR REPLACE {table} SET folder ="  # noqa: S608
                " (SELECT new FROM temp.respelled WHERE old = folder)"
                " WHERE library_id = ? AND folder IN (SELECT old FROM temp.respelled)",
                (library,),
            )
        # The lists show the change by the newest of these.
        conn.execute(
            "UPDATE proposals SET updated = ? WHERE library_id = ?"
            " AND folder IN (SELECT new FROM temp.respelled)",
            (datetime.now(UTC).isoformat(timespec="seconds"), library),
        )
        # What its jobs wrote, for its Changes and their Undo.
        _history(conn, library, names)
