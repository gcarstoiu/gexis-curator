# SPDX-License-Identifier: GPL-3.0-or-later
"""Folders whose capitals changed on a disk that doesn't tell them apart (the band, The Band).
Rename corrects those of an album's folder and of the artist's folder it is in, where the
artist's other albums are too; to the index, which goes by names, those would be gone and
others there, not identified. A check carries over what is known of them: on such a disk both
names are the one folder."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from .db import whole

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
    """The folders of the index that are listed with other capitals now, and the folders they
    are in: each with its new name. Asks the disk only where a name went and one came."""
    there, had = set(found), set(known)
    came = {folder.casefold(): folder for folder in there - had}
    out: dict[str, str] = {}
    for old in had - there if came else ():
        new = came.get(old.casefold())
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
