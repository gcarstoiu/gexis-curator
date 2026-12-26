# SPDX-License-Identifier: GPL-3.0-or-later
"""Folders whose capitals changed on a disk that doesn't tell them apart (the band, The Band).
Rename corrects those of an album's folder and of the artist's folder it is in, where the
artist's other albums are too; to the index, which goes by names, those would be gone and
others there, not identified. A check carries over what is known of them: on such a disk both
names are the one folder."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterable, Iterator, Mapping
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


def _history(conn: sqlite3.Connection, library: int, names: Mapping[str, str], mine: str) -> None:
    """What was written to albums in these folders, whatever they were called then: Undo knows
    an album by its files' own paths and by the folders its jobs named (trail.py), and what
    was written before would seem to be of others. Not the record of the folder's own change:
    that is what gives it its old capitals back."""
    [root] = conn.execute("SELECT folder FROM libraries WHERE id = ?", (library,)).fetchone()

    def renamed(what: str) -> str:
        return f"iif(substr({what}, 1, :n) = :was, :new || substr({what}, :n + 1), {what})"

    def told(key: str) -> str:
        return f"json_replace({{}}, '{key}', {renamed(f"json_extract({{}}, '{key}')")})"

    for was, new in _steps(names):
        inside = {"was": f"{was}/", "new": f"{new}/", "n": len(was) + 1, "library": library}
        conn.execute(
            f"UPDATE undo SET folder = {renamed('folder')}"  # noqa: S608
            " WHERE library_id = :library AND substr(folder, 1, :n) = :was",
            inside,
        )
        conn.execute(
            f"UPDATE units SET subject = {renamed('subject')}"  # noqa: S608
            f" WHERE {mine} AND substr(subject, 1, :n) = :was",
            inside,
        )
        for key in ("$.from", "$.to"):
            conn.execute(
                f"UPDATE units SET result = {told(key).replace('{}', 'result')}"  # noqa: S608
                f" WHERE {mine} AND json_type(result) = 'object'"
                f" AND substr(json_extract(result, '{key}'), 1, :n) = :was",
                inside,
            )
        top = str(root).rstrip("/")
        paths = {"was": f"{top}/{was}/", "new": f"{top}/{new}/", "n": len(top) + len(was) + 2}
        detail = f"iif(json_extract(detail, '$.to') IS NULL, detail, {told('$.to')})"
        conn.execute(
            f"UPDATE undo SET path_before = {renamed('path_before')},"  # noqa: S608
            f" path_after = {renamed('path_after')}, detail = {detail.replace('{}', 'detail')}"
            f" WHERE id IN (SELECT id FROM undo WHERE {FIRST} >= :was AND {FIRST} < :end"
            f" UNION SELECT id FROM undo WHERE {LAST} >= :was AND {LAST} < :end)",
            {**paths, "end": f"{top}/{was}0"},  # "0" follows "/"
        )


def carried(conn: sqlite3.Connection, library: int, names: Mapping[str, str]) -> None:
    """What is kept of these folders, by any name they had, is under their new one."""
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
        mine = "job_id IN (SELECT id FROM jobs WHERE json_extract(params, '$.library') = ?)"
        _history(conn, library, names, mine.replace("?", ":library"))
        conn.execute(
            "UPDATE units SET subject = (SELECT new FROM temp.respelled WHERE old = subject)"  # noqa: S608
            f" WHERE {mine} AND subject IN (SELECT old FROM temp.respelled)",
            (library,),
        )
        for key in ("$.from", "$.to"):
            conn.execute(
                "UPDATE units SET result = json_replace(result, ?1,"  # noqa: S608
                " (SELECT new FROM temp.respelled WHERE old = json_extract(result, ?1)))"
                f" WHERE {mine.replace('?', '?2')} AND json_type(result) = 'object'"
                " AND json_extract(result, ?1) IN (SELECT old FROM temp.respelled)",
                (key, library),
            )
