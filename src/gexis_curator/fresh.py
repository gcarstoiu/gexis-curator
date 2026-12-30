# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh (decision 0131): what the curator finds asked for again, also where it is there
already: covers, artist pictures, biographies, lyrics, release tags and sound. Each sort is a
job of its own, one of Library's actions told to look afresh (params["refresh"], asked), so
that they go on side by side and are undone each by itself; all of one refresh share a group.

What a refresh came to is kept apart from the database, for a while: what was there and what
is there now, side by side, and what the sources have in place of what the user chose or typed,
which stays. It is there to be looked at, and can be deleted at any time."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import logging
import os
import sqlite3
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from aiohttp import web

log = logging.getLogger(__name__)

# What a refresh kept is there this long (seconds), and its pictures.
KEPT_FOR = 30 * 24 * 3600.0
# The longer side of a small picture, twice what it is shown at.
SIDE = 240
# A picture is larger than another from this many times its pixels on.
LARGER = 1.2
# How many bits of 64 two small pictures may differ in and show the same.
ALIKE = 6


class Asked(NamedTuple):
    """What a job was told: which refresh it is of; mine, whether what the user chose or typed
    gives way too."""

    group: str
    mine: bool


def asked(params: Mapping[str, Any]) -> Asked | None:
    """Whether a job, or a unit of it, looks afresh; None for one of Library's actions as
    they are otherwise."""
    said = params.get("refresh")
    return Asked(str(said["group"]), bool(said.get("mine"))) if said else None


def by_hand(found: Mapping[str, Any] | None) -> list[str]:
    """The fields of an album edited by hand, as its proposal says."""
    if found is None:
        return []
    waits = (found.get("chosen") or {}).get("by_hand") or []
    return sorted({*((found.get("detail") or {}).get("hand") or []), *waits})


# What a find says of an album or an artist -------------------------------------------------


def row(field: str, was: Any, to: Any) -> dict[str, str]:
    """One thing that is another now: what it is, and what it was; "" where there was none."""
    return {"field": field, "was": _said(was), "to": _said(to)}


def _said(value: Any) -> str:
    if isinstance(value, list | tuple):
        return ", ".join(_said(v) for v in value)
    return "" if value is None else str(value)


def entry(
    topic: str,
    rows: Sequence[Mapping[str, str]] = (),
    *,
    source: str = "",
    before: str | None = None,
    after: str | None = None,
    n: int = 1,
) -> dict[str, Any]:
    """What a refresh changes of an album or an artist, undone in one go. topic: cover, picture,
    background, bio, lyrics, tags or sound; source: who has it; before and after: small pictures
    of both (small); n: how many it counts as, as of lyrics each track is one."""
    return {
        "topic": topic,
        "rows": list(rows),
        "source": source,
        "before": before,
        "after": after,
        "n": n,
    }


def came(
    changes: Sequence[Mapping[str, Any]] = (),
    kept: Sequence[Mapping[str, Any]] = (),
    same: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """What a find puts under "fresh" in its result. changes: what is to be written (entry);
    kept: what the sources have in place of what the user chose or typed, which stays; same: by
    the topic, how many were looked at and are as they were."""
    return {"changes": list(changes), "kept": list(kept), "same": dict(same or {})}


# Pictures ---------------------------------------------------------------------------------


def _opened(data: bytes) -> Any:
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as image:
        image.load()
        return ImageOps.exif_transpose(image).convert("RGB")


def pixels(data: bytes) -> int:
    """How many pixels a picture has; 0 for what isn't one."""
    try:
        image = _opened(data)
    except Exception:  # whatever Pillow raises for a broken file
        return 0
    return int(image.width * image.height)


def _print(data: bytes) -> list[bool]:
    """How a picture's brightness goes from left to right, in 8 rows of 8 steps."""
    image = _opened(data).convert("L").resize((9, 8))
    each = image.tobytes()
    return [each[9 * y + x] < each[9 * y + x + 1] for y in range(8) for x in range(8)]


def takes_its_place(there: bytes | None, new: bytes) -> bool:
    """Whether a picture found takes the place of the one there is: never a smaller one, nor
    the same again unless it is larger."""
    many = pixels(new)
    if not many:
        return False
    had = pixels(there) if there else 0
    if not there or not had:
        return True
    if hashlib.sha256(there).digest() == hashlib.sha256(new).digest():
        return False
    apart = sum(a != b for a, b in zip(_print(there), _print(new), strict=True))
    return many >= had * LARGER if apart <= ALIKE else many >= had


def small(folder: Path | str, data: bytes) -> str | None:
    """A small picture kept to be shown beside another, in the folder given (Store.pictures);
    its name, or None for what isn't one."""
    try:
        image = _opened(data)
    except Exception:
        return None
    image.thumbnail((SIDE, SIDE))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=82)
    made = out.getvalue()
    name = hashlib.sha256(made).hexdigest() + ".jpg"
    path = Path(folder) / name
    try:
        if not path.exists():
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fresh = path.with_name(f".{name}.{os.getpid()}")
            fresh.write_bytes(made)
            fresh.replace(path)
    except OSError:
        return None
    return name


def said_of(data: bytes | None) -> str:
    """A picture in words: "1400 × 1400"."""
    if not data:
        return ""
    try:
        image = _opened(data)
    except Exception:
        return ""
    return f"{image.width} × {image.height}"


# What refreshes came to -------------------------------------------------------------------


class Store:
    """What each refresh found, by its job and the album's folder or the artist's MusicBrainz ID."""

    def __init__(self, folder: Path) -> None:
        self.pictures = folder / "pictures"
        try:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._open(folder / "fresh.db")
        except (OSError, sqlite3.Error) as error:
            # Nothing else needs it: the curator starts, and keeps them until it stops.
            log.warning("What refreshes come to can't be kept in %s: %s", folder, error)
            self._open(":memory:")

    def _open(self, path: Path | str) -> None:
        self.conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS came (job INTEGER, subject TEXT, at REAL, said TEXT,"
            " PRIMARY KEY (job, subject))"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, library INTEGER, at REAL,"
            " said TEXT)"
        )

    def keep_run(self, name: str, library: int, said: Mapping[str, Any]) -> None:
        """A refresh: what of, and its jobs by what each looks for."""
        self.conn.execute(
            "INSERT INTO runs VALUES (?, ?, ?, ?) ON CONFLICT (name) DO UPDATE SET"
            " said = excluded.said",
            (name, library, time.time(), json.dumps(said)),
        )

    def run(self, name: str) -> tuple[int, dict[str, Any]] | None:
        row = self.conn.execute("SELECT library, said FROM runs WHERE name = ?", (name,)).fetchone()
        return (int(row[0]), json.loads(row[1])) if row else None

    def last(self, library: int) -> str | None:
        """A library's latest refresh."""
        row = self.conn.execute(
            "SELECT name FROM runs WHERE library = ? ORDER BY at DESC LIMIT 1", (library,)
        ).fetchone()
        return str(row[0]) if row else None

    def note(self, job: int, subject: str, said: Mapping[str, Any]) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO came VALUES (?, ?, ?, ?)",
            (job, subject, time.time(), json.dumps(said)),
        )

    def rehoused(self, job: int, old: str, new: str) -> None:
        """An album a finished job wrote is known by another folder now (Jobs.rehoused)."""
        self.conn.execute(
            "UPDATE OR REPLACE came SET subject = ? WHERE job = ? AND subject = ?", (new, job, old)
        )

    def of(self, job: int) -> dict[str, dict[str, Any]]:
        """What a job found, by the subject, in the order it did."""
        rows = self.conn.execute("SELECT subject, said FROM came WHERE job = ? ORDER BY at", (job,))
        return {str(subject): json.loads(said) for subject, said in rows.fetchall()}

    def tidy(self, now: float | None = None) -> None:
        """What is older than a refresh is shown for goes, and its pictures with it."""
        old = (now or time.time()) - KEPT_FOR
        self.conn.execute("DELETE FROM came WHERE at < ?", (old,))
        self.conn.execute("DELETE FROM runs WHERE at < ?", (old,))
        with contextlib.suppress(OSError):
            for path in _files(self.pictures):
                if path.stat().st_mtime < old:
                    path.unlink(missing_ok=True)


FRESH_KEY = web.AppKey("fresh", Store)


def _files(folder: Path) -> Iterable[Path]:
    return list(folder.iterdir()) if folder.is_dir() else []


def taken_out(store: Store | None, job: Mapping[str, Any], subject: str, detail: Any) -> Any:
    """A find's result without what it said of the refresh, which is kept: for the hooks that
    record it (Hooks.record), first thing."""
    if not isinstance(detail, dict) or "fresh" not in detail:
        return detail
    if store is not None and asked(job["params"]) is not None:
        store.note(int(job["id"]), subject, detail["fresh"])
    return {k: v for k, v in detail.items() if k != "fresh"}
