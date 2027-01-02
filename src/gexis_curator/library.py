# SPDX-License-Identifier: GPL-3.0-or-later
"""Libraries, the folders they can be, and the index of their files (Phase 4;
the wiki's Architecture page, section 3).

A library is a folder inside one mounted into the container (decision 0040). A scan
walks it, which only
reads each folder's listing and every file's size and time, and hands the
folders whose files are new or changed to the library's worker to read. Later
scans compare size and time with the index, so they read only what changed
(M13). An album is a folder holding audio files.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from aiohttp import web

from . import capitals, plays
from .alone import alone
from .along import has_the_name, is_its_own
from .answers import worked_out
from .away import away, says
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .checks import BUILT_IN, describe
from .db import once_over, relaxed, whole
from .jobs import SCHEDULER_KEY, Hooks, Jobs
from .listing import Listing, Passed, Unlisted, left_out, still_there
from .loose import plain
from .plugins import PluginService
from .scan import NAMED_BY, READ_VERSION, TRIED

# Tags that name an album, its artists or its tracks: what the log blanks (decision 0061).
_NAME_TAGS = frozenset(
    {"title", "artist", "albumartist", "album", "artist_sort", "albumartist_sort", "composer"}
)

log = logging.getLogger(__name__)
LIBRARY_COULDNT = "The curator couldn’t read this library. Its files are as they were."
# What happens to a library's files: written where they are, or its albums go into another
# folder, moved or copied (decision 0092).
MODES = ("inplace", "copy", "move")
# The setting that holds the highest number of a library removed.
LAST = "libraries.last"
# What first start has asked so far (first_start.py), until the first library is added.
FIRST = "first.start"
# The setting that lists the libraries removed whose rows are still going (removing.py).
LEAVING = "libraries.leaving"
# The hint about a folder that it is an artist's, with whose, by the letters of the name, noted
# as the first of the albums leaves it; and that it is none's, as those in it were by several,
# which its last albums don't say any more.
ARTISTS = "artist "
MIXED = "several artists"
# That its album's cover was chosen or uploaded by hand (decision 0131).
PICKED = "picked cover"
# What the folder a library's music comes from is called; the screens name it by its path.
_OLD = " (old folder)"
# Mount points that are the system's, not the user's.
_SYSTEM = (
    "/proc",
    "/sys",
    "/dev",
    "/etc",
    "/run",
    "/boot",
    "/usr",
    "/var",
    "/tmp",  # noqa: S108 - a mount point to leave out, not a file to write
    "/app",
    "/lib",
    "/bin",
    "/sbin",
    "/opt",
    "/snap",
)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _unescape(field: str) -> str:
    """mountinfo writes spaces and the like as octal escapes, such as \\040."""
    out, i = [], 0
    while i < len(field):
        if field[i] == "\\" and field[i + 1 : i + 4].isdigit():
            out.append(chr(int(field[i + 1 : i + 4], 8)))
            i += 4
        else:
            out.append(field[i])
            i += 1
    return "".join(out)


def mounted_folders(
    mountinfo: Path, exclude: Iterable[Path], system: Iterable[str] = _SYSTEM
) -> list[Path]:
    """Folders mounted into the container by the user: every mount point that is a
    folder, apart from the root, the system's and the curator's own (/config)."""
    try:
        lines = mountinfo.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    skip = [p.resolve() for p in exclude]
    found = []
    for line in lines:
        fields = line.split()
        if len(fields) < 5:
            continue
        point = Path(_unescape(fields[4]))
        text = str(point)
        if text == "/" or any(text == s or text.startswith(s + "/") for s in system):
            continue
        if any(point == s or s in point.parents or point in s.parents for s in skip):
            continue
        if point.is_dir() and point not in found:
            found.append(point)
    return sorted(found)


def _real(path: Path | str) -> Path:
    return Path(os.path.realpath(path))


def mount_of(path: Path, mounts: Iterable[Path]) -> Path | None:
    """The mounted folder a resolved path is in, or None."""
    for mount in mounts:
        real = _real(mount)
        if path == real or real in path.parents:
            return real
    return None


def lies_in(path: Path, folders: Iterable[Path]) -> bool:
    """Whether a file really is in one of these folders: a link in the music can point to any
    file the curator can read, its own data included, and a picture shown gives it away."""
    return mount_of(_real(path), folders) is not None


def resolve(text: str, mounts: Sequence[Path]) -> tuple[Path, Path] | None:
    """A folder the screens sent, links resolved, and the mount it is in; None when it
    is outside every mount, in a folder left out by its name, or not an absolute path."""
    if not text.startswith("/") or "\x00" in text:
        return None
    real = _real(text)
    mount = mount_of(real, mounts)
    if mount is None:
        return None
    if any(left_out(part) for part in real.relative_to(mount).parts):
        return None
    return real, mount


def library_fault(folder: Path, libraries: Iterable[Mapping[str, Any]]) -> tuple[str, str]:
    """Why a resolved folder can't be a library, and which library is in the way:
    ('', '') when it can be."""
    for library in libraries:
        home = _real(library["folder"])
        if folder == home:
            return "taken", str(library["name"])
        if home in folder.parents:
            return "inside", str(library["name"])
        if folder in home.parents:
            return "holds", str(library["name"])
    return "", ""


# Why a folder can't be a library, or watched, in words, with the library it clashes with.
FOLDER_TAKEN = {
    "taken": lambda name: f"that folder is the {name} library already.",
    "inside": lambda name: f"that folder is inside the {name} library. Choose one outside it.",
    "holds": lambda name: f"that folder holds the {name} library. Choose one beside it.",
}


def copy_fault(copy_to: Path, folder: Path | None) -> str:
    """Why a resolved folder can't take a library's copies (decision 0004): it must be
    writable and outside the library's own folder."""
    if not os.access(copy_to, os.W_OK):
        return "readonly"
    if folder is not None and (copy_to == folder or folder in copy_to.parents):
        return "own"
    return ""


def destination(
    copy_to: Path, folder: Path | None, libraries: Iterable[Mapping[str, Any]]
) -> tuple[str, dict[str, Any] | None]:
    """Whether the albums of a folder can go into another, moved or copied: why not ('' when
    they can), and the library that is in the way, or that the other folder is or lies in,
    where they come in (0023). The folder they come from may lie inside the other."""
    fault = copy_fault(copy_to, folder)
    if fault:
        return fault, None
    for library in libraries:
        home = _real(library["folder"])
        if home == folder:
            continue
        if copy_to == home or home in copy_to.parents:
            only_comes = library.get("source_for") or library.get("watched_for")
            return "taken" if only_comes else "", dict(library)
        if copy_to in home.parents:
            return "holds", dict(library)
    return "", None


def library_name(folder: Path, taken: Iterable[str] = ()) -> str:
    """The folder's name, capitalised; numbered when another library has it."""
    name = folder.name or str(folder)
    name = name[:1].upper() + name[1:]
    used = set(taken)
    if name not in used:
        return name
    n = 2
    while f"{name} {n}" in used:
        n += 1
    return f"{name} {n}"


# beets 2.15.0's markers of a folder that holds one disc of an album (importer/tasks.py,
# _MULTIDISC_MARKERS and MULTIDISC_PATTERNS): a name such as CD1, Disc 2 or Vinyl 3.
_DISC = tuple(
    re.compile(rf"^(.*{marker}[\W_]*)\d", re.IGNORECASE)
    for marker in (r"dis[ck]", r"cd", r"cassette", r"digital\s+media", r"vinyl")
)


def _natural(name: str) -> list[Any]:
    """A name's sort key with its numbers as numbers: Disc 2 before Disc 10."""
    return [int(t) if t.isdecimal() else t.casefold() for t in re.split(r"(\d+)", name)]


def disc_groups(
    folders: Iterable[str], apart: Iterable[str] = (), joined: Collection[str] = ()
) -> dict[str, list[str]]:
    """Folders that are the discs of one album (decision 0076): two or more folders with
    audio inside one that has none of its own, all named alike with a disc's number, as
    beets' importer joins them; by the album's folder, discs in order. A folder the user
    chose to match each on its own (apart) is left as it is. joined: folders that are one though
    a single disc of them is left (0129)."""
    known, left = set(folders), set(apart)
    inside: dict[str, list[str]] = {}
    for folder in known:
        parent, _, leaf = folder.rpartition("/")
        inside.setdefault(parent, []).append(leaf)
    out: dict[str, list[str]] = {}
    for parent, leaves in inside.items():
        # The library's own folder is no album's: its disc folders stay albums of their own.
        if not parent or parent in known or parent in left:
            continue
        if len(leaves) < 2 and parent not in joined:
            continue
        leaves.sort(key=_natural)
        for marker in _DISC:
            first = marker.match(leaves[0])
            if first is None:
                continue
            alike = re.compile(rf"^{re.escape(first[1])}\d", re.IGNORECASE)
            if all(alike.match(leaf) for leaf in leaves):
                out[parent] = [f"{parent}/{leaf}" for leaf in leaves]
                break
    return out


# How many of what a walk had to leave out, of each sort, are kept to be told.
MOST = 1000
# What the empty column holds where the library's folder isn't there at all (1: it is empty).
GONE = 2
# How many rows of a walk are kept at a time, between which the screens are answered.
STEP = 400


@dataclass(frozen=True)
class Compared:
    """What a walk found different from the index: files gone, by folder; folders gone;
    folders new, or with another cover file; and the folders with files to read."""

    gone: list[tuple[str, str]]
    left: list[str]
    covers: list[tuple[str, str | None]]
    read: list[str]

    def step(self, start: int, end: int) -> Compared:
        return Compared(self.gone[start:end], self.left[start:end], self.covers[start:end], [])


# The columns a library's or its profile's settings are written to; none other is named in
# the statements built from them.
WRITTEN = frozenset({"players", "favour", "template", "id3"})


# A folder of the index that has been read: one with a summary, or with files to make it of.
_READ = (
    "(named IS NOT NULL OR EXISTS (SELECT 1 FROM files WHERE files.library_id ="
    " folders.library_id AND files.folder = folders.folder))"
)


# What a summary kept by an earlier version may lack: without these it is worked out again.
_SUMMED = ("unlyriced", "albumartists", "mbartists", "credits", "played", "titled")


def _assigned(values: dict[str, Any]) -> str:
    if not values or not set(values) <= WRITTEN:
        raise ValueError(f"not a library setting: {sorted(set(values) - WRITTEN)}")
    return ", ".join(f"{k} = ?" for k in values)


def _quiet(_library: int | None = None) -> None:
    """A store's change, told to no one: until the service wires it (events.py)."""


# From which version of reading (scan.READ_VERSION) a file was looked at for whether it plays.
HEARD = 6

# The files a check reads again though they haven't changed: those read before READ_VERSION,
# and those the disk failed for ("[Errno 5] Input/output error"), which may be well now. One
# such failure kept a file unreadable for as long as nothing changed it (decision 0105).
# And those that couldn't be read before the curator learned to open more of them (mend.py).
_AGAIN = (
    "COALESCE((error IS NULL AND read_v < ?) OR (error IS NOT NULL AND"
    f" (error LIKE '%[Errno %' OR read_v < {TRIED})), 0)"
)


# A mark of some files, which changes with any of them.
_FILES = "COUNT(*) || ' ' || SUM(size) || ' ' || SUM(mtime_ns % 1000000007)"


# A file that doesn't play, or can't be read (decision 0113), but for those that play all the
# same, and those the user said to leave; and what an earlier version said of one isn't told
# until this one has looked at it.
_WRONG = (
    f"((error IS NOT NULL OR (wrong IS NOT NULL AND read_v >= {HEARD}))"
    " AND COALESCE(json_extract(wrong, '$.plays'),"
    " json_extract(wrong, '$.left'), 0) = 0)"
)


def _of_discs(folder: str, discs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """An album of disc folders (0076): its files named from the album's folder, CD1/…."""
    files = [
        {**f, "name": f"{disc['folder'].rsplit('/', 1)[-1]}/{f['name']}"}
        for disc in discs
        for f in disc["files"]
    ]
    return {
        "folder": folder,
        "cover": next((d["cover"] for d in discs if d["cover"]), None),
        "files": files,
        "pieces": [d["folder"] for d in discs],
    }


def _renamed(old: Sequence[Mapping[str, Any]], new: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """An album's files by their names before and now: a file only renamed has its size and time,
    one written has its number and title, or is alone in being as long."""

    def length(f: Mapping[str, Any]) -> tuple[Any, float]:
        return f.get("format"), round(float(f.get("length") or 0), 1)

    def numbered(f: Mapping[str, Any]) -> tuple[Any, ...]:
        tags = f.get("tags") or {}
        return *length(f), tags.get("disc"), tags.get("track"), tags.get("title")

    before = {str(f["name"]): f for f in old}
    now = {str(f["name"]): f for f in new}
    out: dict[str, str] = {}
    marks: tuple[Callable[[Mapping[str, Any]], Any], ...] = (
        lambda f: (f["size"], f["mtime_ns"]),
        lambda f: (f["name"], length(f)),
        numbered,
        length,
    )
    for mark in marks:
        here: dict[Any, list[str]] = {}
        for name, f in now.items():
            here.setdefault(mark(f), []).append(name)
        there: dict[Any, list[str]] = {}
        for name, f in before.items():
            there.setdefault(mark(f), []).append(name)
        for key, names in there.items():
            if len(names) == 1 and len(found := here.get(key, [])) == 1:
                out[names[0]] = found[0]
                del before[names[0]], now[found[0]]
    return out


class Libraries:
    """The libraries and the index of their files, in the database."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        # Told when a library is added, changed or removed, and when a report is kept
        # (events.py).
        self.changed: Callable[[int | None], None] = _quiet
        # Told of each folder whose files were just read, or written, by its library.
        self.read_in: Callable[[int, str], None] = lambda _library, _folder: None
        # Told of each folder's files that a check found new or changed (proposals.noticed).
        self.noticed: Callable[[int, str, list[str]], None] = lambda *_: None
        self.reported: Callable[[int | None], None] = _quiet
        # How often each library's folders or their summaries have changed since the start,
        # and what was worked out from them at a count: asked for by every screen, over and
        # over while a library loads (rc.23 findings).
        self.stamps: dict[int, int] = {}
        # The same, for changes to which folders there are, or to the hints about them.
        self.shapes: dict[int, int] = {}
        self._folders: dict[int, tuple[int, list[str]]] = {}
        # Libraries the user removed (removing.py): gone for everyone who asks, while their
        # rows go a step at a time; kept, so that a restart carries on with them.
        kept = conn.execute("SELECT value FROM settings WHERE key = ?", (LEAVING,)).fetchone()
        self.leaving: set[int] = {int(i) for i in json.loads(kept[0])} if kept else set()
        self._discs: dict[int, tuple[int, dict[str, list[str]]]] = {}
        self._credited: dict[int, tuple[int, list[dict[str, Any]]]] = {}
        self._counts: dict[int, tuple[int, dict[str, int]]] = {}
        self._summing = threading.RLock()
        # The albums a job is on now, by library and folder: the scheduler's own list.
        self.on: Mapping[tuple[str, str], int] = {}
        # The folders a look at a watched folder found that aren't read yet (watch.look).
        self.arriving: dict[int, set[str]] = {}
        # The libraries whose checks let albums go, until what waits for those is looked at.
        self.forgot: set[int] = set()

    def touched(self, library: int, shape: bool = True) -> None:
        """A library's folders, their summaries or the hints about them changed; shape: more
        than what is in a folder that was there."""
        self._stamped(library, shape)
        once_over(self.conn, (id(self), library, shape), partial(self._stamped, library, shape))

    def _stamped(self, library: int, shape: bool) -> None:
        self.stamps[library] = self.stamps.get(library, 0) + 1
        if shape:
            self.shapes[library] = self.shapes.get(library, 0) + 1

    def add(
        self,
        folder: Path,
        mode: str,
        copy_to: Path | None,
        players: list[str],
        profile: int | None = None,
        name: str | None = None,
    ) -> int:
        """A library; with a profile, how its files are written is the profile's
        (decision 0070) and players aren't read."""
        taken = [str(r[0]) for r in self.conn.execute("SELECT name FROM libraries") if r[0]]
        # A number is never used again: a page still open on a library that was removed, and
        # what the log says of it, would take the new one for it (decision 0091).
        last = self.conn.execute("SELECT value FROM settings WHERE key = ?", (LAST,)).fetchone()
        newest = self.conn.execute("SELECT COALESCE(MAX(id), 0) FROM libraries").fetchone()[0]
        cursor = self.conn.execute(
            "INSERT INTO libraries (id, name, folder, mode, copy_to, players, created, profile_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                max(int(newest), int(last[0]) if last else 0) + 1,
                name or library_name(folder, taken),
                str(folder),
                mode,
                str(copy_to) if copy_to else None,
                json.dumps(players),
                _now(),
                profile,
            ),
        )
        self.conn.execute("DELETE FROM settings WHERE key = ?", (FIRST,))
        self.changed(int(cursor.lastrowid or 0))
        return int(cursor.lastrowid or 0)

    # A library's row with what its profile sets in place of its own columns (decision
    # 0070); a library without a profile (a watched folder) keeps its own.
    _ROW = (
        "SELECT l.id, l.name, l.folder,"
        " l.mode, l.copy_to,"
        " CASE WHEN p.id IS NULL THEN l.players ELSE p.players END, l.created,"
        " CASE WHEN p.id IS NULL THEN l.template ELSE p.template END,"
        " CASE WHEN p.id IS NULL THEN l.id3 ELSE p.id3 END,"
        " CASE WHEN p.id IS NULL THEN l.favour ELSE p.favour END,"
        " l.watched_for, l.every, l.source_for, l.loose, l.empty, p.id, p.name"
        " FROM libraries l LEFT JOIN library_profiles p ON p.id = l.profile_id"
    )

    def first(self) -> bool:
        """Whether no library was ever added: first start asks for one (decision 0093)."""
        return not self.conn.execute(
            "SELECT EXISTS (SELECT 1 FROM libraries)"
            " OR EXISTS (SELECT 1 FROM settings WHERE key = ?)",
            (LAST,),
        ).fetchone()[0]

    def all(self, counts: bool = True) -> list[dict[str, Any]]:
        """Every library; without its counts, which read the whole index, when they
        aren't needed."""
        rows = self.conn.execute(self._ROW + " ORDER BY l.id").fetchall()
        # One library's row that can't be read stands as itself, saying so, beside the others.
        return [
            alone(
                partial(self._shown, row, counts),
                partial(_unread_library, row, counts),
                log,
                "A library couldn't be read",
                row[0],
            )
            for row in rows
            if row[0] not in self.leaving
        ]

    def get(self, library: int) -> dict[str, Any] | None:
        row = self.conn.execute(self._ROW + " WHERE l.id = ?", (library,)).fetchone()
        return self._shown(row) if row and row[0] not in self.leaving else None

    def found(self, library: int) -> dict[str, Any] | None:
        """get, without the counts, which go through every file's row: asked for once and
        more for each album an action comes to, whose files change them each time."""
        row = self.conn.execute(self._ROW + " WHERE l.id = ?", (library,)).fetchone()
        return self._shown(row, counts=False) if row and row[0] not in self.leaving else None

    def profile_of(self, library: int) -> int | None:
        row = self.conn.execute(
            "SELECT profile_id FROM libraries WHERE id = ?", (library,)
        ).fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def users(self, profile: int) -> list[int]:
        """The libraries that use a profile."""
        return [
            int(r[0])
            for r in self.conn.execute(
                "SELECT id FROM libraries WHERE profile_id = ? ORDER BY id", (profile,)
            )
        ]

    def _write(self, library: int, values: dict[str, Any]) -> None:
        """How a library's files are written: on its profile when it has one, so every
        library that uses the profile changes with it; else on its own row."""
        profile = self.profile_of(library)
        if profile is None:
            self.conn.execute(
                f"UPDATE libraries SET {_assigned(values)} WHERE id = ?",  # noqa: S608
                (*values.values(), library),
            )
            self.changed(library)
            return
        self.write_profile(profile, values)

    def write_profile(self, profile: int, values: dict[str, Any]) -> None:
        self.conn.execute(
            f"UPDATE library_profiles SET {_assigned(values)} WHERE id = ?",  # noqa: S608
            (*values.values(), profile),
        )
        for each in self.users(profile):
            self.changed(each)

    def set_profile(self, library: int, profile: int) -> None:
        """The profile a library uses: how its files are written, never where."""
        self.conn.execute("UPDATE libraries SET profile_id = ? WHERE id = ?", (profile, library))
        self.changed(library)

    def _shown(self, row: tuple[Any, ...], counts: bool = True) -> dict[str, Any]:
        library = dict(
            zip(
                (
                    "id",
                    "name",
                    "folder",
                    "mode",
                    "copy_to",
                    "players",
                    "created",
                    "template",
                    "id3",
                    "favour",
                    "watched_for",
                    "every",
                    "source_for",
                    "loose",
                    "empty",
                    "profile_id",
                    "profile_name",
                ),
                row,
                strict=True,
            )
        )
        library["players"] = json.loads(library["players"])
        # What becomes of a folder's single tracks unless the user says otherwise (0097, 0129).
        library["loose"] = library["loose"] or "albums"
        # Its last check found nothing where it had albums: they are kept, and nothing goes
        # into it, until one finds its music again or the user says that it is empty.
        # empty is kept as 2 where the folder isn't there at all (gone).
        library["gone"] = library["empty"] == GONE
        library["empty"] = bool(library["empty"])
        profile_id, profile_name = library.pop("profile_id"), library.pop("profile_name")
        library["profile"] = (
            {"id": profile_id, "name": profile_name} if profile_id is not None else None
        )
        if not counts:
            return library
        # "stale": files the next check reads once more, kept before this version kept
        # more about each file; its sheet says so (rc.10 findings).
        library["counts"] = self._counted(library["id"])
        return library

    def _counted(self, library: int) -> dict[str, int]:
        """What a library holds: counted again only when its files have changed, as every
        request about a library looks it up."""
        stamp = self.stamps.get(library, 0)
        kept = self._counts.get(library)
        if kept is None or kept[0] != stamp:
            files, size, stale, wrong = self.conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(size), 0),"  # noqa: S608
                f" COALESCE(SUM(read_v < ? AND error IS NULL), 0), COALESCE(SUM({_WRONG}), 0)"
                " FROM files WHERE library_id = ?",
                (READ_VERSION, library),
            ).fetchone()
            counts = {
                # As Library lists them: disc folders as one album (0076).
                "albums": len(self.albums_in(library)),
                "files": files,
                "bytes": size,
                "stale": stale,
                # Those that don't play (decision 0113), which the loading page counts too.
                "wrong": wrong,
            }
            kept = self._counts[library] = (stamp, counts)
        return dict(kept[1])

    def set_players(self, library: int, players: list[str], favour: str | None) -> None:
        self._write(library, {"players": json.dumps(players), "favour": favour})

    def set_id3(self, library: int, id3: str) -> None:
        self._write(library, {"id3": id3})

    def set_template(self, library: int, template: str | None) -> None:
        """The naming template; None for the default."""
        self._write(library, {"template": template})

    def set_loose(self, library: int, way: str) -> None:
        """What becomes of its single tracks (decision 0097)."""
        self.conn.execute("UPDATE libraries SET loose = ? WHERE id = ?", (way, library))
        self.changed(library)

    def set_mode(self, library: int, mode: str, copy_to: Path | None) -> None:
        """What happens to a library's files, and where its copies go: its own, never its
        profile's (decision 0090)."""
        self.conn.execute(
            "UPDATE libraries SET mode = ?, copy_to = ? WHERE id = ?",
            (mode, str(copy_to) if copy_to else None, library),
        )
        self.changed(library)

    def formats(self, library: int) -> list[str]:
        """The formats its files are in, as mediafile names them."""
        rows = self.conn.execute(
            "SELECT DISTINCT format FROM files WHERE library_id = ? AND format IS NOT NULL",
            (library,),
        ).fetchall()
        return sorted(str(r[0]) for r in rows)

    def indexed(self, library: int, folder: str) -> dict[str, tuple[int, int]]:
        rows = self.conn.execute(
            "SELECT name, size, mtime_ns FROM files WHERE library_id = ? AND folder = ?",
            (library, folder),
        ).fetchall()
        return {name: (size, mtime) for name, size, mtime in rows}

    def _again(self, library: int) -> str:
        """The files the next check reads once more; with those read before what the library's
        names are made from was kept of them, where they ask for that (scan.NAMED_BY)."""
        home = self.found(library)
        template = str((self.landing(home).get("template") if home else "") or "")
        if not any(f"%{field}%" in template for field in NAMED_BY):
            return _AGAIN
        return f"({_AGAIN} OR (error IS NULL AND json_extract(extra, '$.naming') IS NULL))"

    def compared(
        self, library: int, found: Mapping[str, Listing], passed: Passed | None = None
    ) -> Compared:
        """The index beside a walk, and what the walk had to leave out. Only reads, so any
        thread can run it: a library of 100,000 files takes a while (rc.23 findings)."""
        passed = passed or Passed()
        known: dict[str, dict[str, tuple[int, int]]] = {}
        stale = set()
        for folder, name, size, mtime, old in self.conn.execute(
            f"SELECT folder, name, size, mtime_ns, {self._again(library)} FROM files"  # noqa: S608
            " WHERE library_id = ?",
            (READ_VERSION, library),
        ):
            known.setdefault(folder, {})[name] = (size, mtime)
            if old:
                stale.add(folder)
        nothing: dict[str, tuple[int, int]] = {}
        covers = dict(
            self.conn.execute(
                "SELECT folder, cover FROM folders WHERE library_id = ?", (library,)
            ).fetchall()
        )
        missed = {
            folder: [n for n in names if folder not in found or n not in found[folder].files]
            for folder, names in known.items()
        }
        missed = {folder: names for folder, names in missed.items() if names}
        left = [folder for folder in covers if folder not in found]
        there = self._there(library, {*missed, *left}, passed)
        gone = []
        for folder, names in missed.items():
            stay = there.get(folder, ())
            gone += [(folder, name) for name in names if stay is not None and name not in stay]
        return Compared(
            gone=gone,
            left=[f for f in left if (stay := there.get(f, ())) is not None and not stay],
            covers=[
                (folder, listing.cover)
                for folder, listing in found.items()
                if folder not in covers or covers[folder] != listing.cover
            ],
            read=[
                folder
                for folder, listing in found.items()
                if folder in stale
                or any(known.get(folder, nothing).get(n) != v for n, v in listing.files.items())
            ]
            # A folder with albums that couldn't be listed is tried once more, and says why.
            + [
                folder
                for folder in (*passed.shut, *passed.unsaid)
                if folder not in found
                and any(k == folder or k.startswith(f"{folder}/") for k in known)
            ],
        )

    def _there(
        self, library: int, missed: set[str], passed: Passed
    ) -> dict[str, Collection[str] | None]:
        """Of the folders that a walk didn't find, or not whole, those that aren't gone all the
        same, with the files still in them; None for all it had. An album renamed or moved in
        since the walk went by is there, and was forgotten with all that was known of it."""
        if not missed:
            return {}
        row = self.conn.execute("SELECT folder FROM libraries WHERE id = ?", (library,)).fetchone()
        skip = self.nested({"id": library, "folder": row[0]})
        there = still_there(Path(row[0]), missed, skip)
        # Asked after the disk: one a job is on is on its way, and its end tells where it is.
        on = [folder for _, folder in list(self.on)]
        for folder in missed:
            if passed.keeps(folder) or any(
                folder == at or folder.startswith(f"{at}/") for at in on
            ):
                there[folder] = None
        return there

    def _brought(self, library: int, step: Compared) -> None:
        """One step of bringing the index in line with a walk."""
        with whole(self.conn):
            self.conn.executemany(
                "DELETE FROM files WHERE library_id = ? AND folder = ? AND name = ?",
                [(library, folder, name) for folder, name in step.gone],
            )
            self.conn.executemany(
                "UPDATE folders SET named = NULL WHERE library_id = ? AND folder = ?",
                [(library, folder) for folder in dict.fromkeys(f for f, _ in step.gone)],
            )
            self.conn.executemany(
                "DELETE FROM folders WHERE library_id = ? AND folder = ?",
                [(library, folder) for folder in step.left],
            )
            now = _now()
            self.conn.executemany(
                "INSERT INTO folders (library_id, folder, cover, added) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (library_id, folder) DO UPDATE SET cover = excluded.cover",
                [(library, folder, cover, now) for folder, cover in step.covers],
            )
        if step.left:
            self.forgot.add(library)
        self.touched(library)

    def plan(
        self, library: int, found: Mapping[str, Listing], compared: Compared | None = None
    ) -> list[str]:
        """Bring the index in line with a walk: forget what is gone, keep each folder's
        cover file, and return the folders with files to read."""
        compared = compared or self.compared(library, found)
        self._brought(library, compared)
        return compared.read

    async def planned(
        self,
        library: int,
        found: Mapping[str, Listing],
        passed: Passed | None = None,
        emptied: bool = False,
    ) -> list[str]:
        """plan(), for a check: compared in a thread, and kept a step at a time, with room
        between them for what the screens ask. A walk that found nothing where there were
        albums changes nothing, unless the user said that it is empty (emptied)."""
        passed = passed or Passed()
        had = [] if found or emptied else self.folders(library)
        # A watched folder is empty whenever its albums went into the library.
        watched = (self.found(library) or {}).get("watched_for")
        if had and not watched and not any(map(passed.keeps, had)):
            albums = len(self.albums_in(library))
            self.looked(library, passed, empty=True)
            raise Unlisted(
                "The library’s folder is empty. Is its disk or share connected? Everything known "
                f"of its {albums:,} {'album' if albums == 1 else 'albums'} is kept."
            )
        root = Path(str((self.found(library) or {}).get("folder")))
        names = await asyncio.to_thread(capitals.changed, self.folders(library), found, root)
        if names:
            await asyncio.to_thread(capitals.carried, self.conn, library, names)
            self.touched(library)
        compared = await asyncio.to_thread(self.compared, library, found, passed)
        most = max(len(compared.gone), len(compared.left), len(compared.covers))
        for at in range(0, most, STEP):
            with relaxed(self.conn):
                self._brought(library, compared.step(at, at + STEP))
            await asyncio.sleep(0)
        self.looked(library, passed)
        return compared.read

    def looked(self, library: int, passed: Passed, empty: bool = False) -> None:
        """What a walk of the library came to, but for what it found."""
        told = {
            k: dict(list(v.items())[:MOST]) if isinstance(v, dict) else v[:MOST]
            for k, v in asdict(passed).items()
        }
        said = json.dumps(told) if passed != Passed() else None
        before = self.conn.execute(
            "SELECT empty, passed FROM libraries WHERE id = ?", (library,)
        ).fetchone()
        if before is None or (int(before[0]), before[1]) == (int(empty), said):
            return
        self.conn.execute(
            "UPDATE libraries SET empty = ?, passed = ? WHERE id = ?", (int(empty), said, library)
        )
        self.changed(library)

    async def missing(self, library: int) -> None:
        """A check couldn't list the library's folder: if it isn't there (or can't be read), the
        library says it is gone, and what is known of its albums is kept as it is."""
        root = str((self.found(library) or {}).get("folder"))
        if await asyncio.to_thread(away, root, True) != "gone":
            return
        row = self.conn.execute("SELECT empty FROM libraries WHERE id = ?", (library,)).fetchone()
        if row is not None and row[0] != GONE:
            self.conn.execute("UPDATE libraries SET empty = ? WHERE id = ?", (GONE, library))
            self.changed(library)

    def passed(self, library: int) -> Passed:
        """What the library's last check had to leave out."""
        row = self.conn.execute("SELECT passed FROM libraries WHERE id = ?", (library,)).fetchone()
        return Passed(**json.loads(row[0])) if row and row[0] else Passed()

    def may_come_back(self, library: int, folder: str) -> bool:
        """Whether what waits for an album that the index doesn't have is to be kept: a watched
        folder is also empty while its disk isn't connected, and then its albums come back one
        by one. Until another is read there, or while this one is on its way."""
        if not (self.found(library) or {}).get("watched_for"):
            return False
        coming = self.arriving.get(library, set())
        return not self.holds(library) or any(
            c == folder or c.startswith(f"{folder}/") for c in coming
        )

    def why_not_into(self, library: dict[str, Any], out: bool = True) -> str | None:
        """Why nothing can go into the library an album of this one lands in, or out of this
        one (out), as the rest of a sentence. Asks the disk: not on the service's loop."""
        home = self.landing(library)
        for one in (home, *([library] if out and library["id"] != home["id"] else [])):
            why = away(one["folder"], self.holds(one["id"]))
            if why or one["empty"]:
                said = (
                    says(why)
                    if why
                    else "the last check found the library’s folder empty. Check it again first."
                )
                # Where its music comes from isn't what the user knows as the library.
                mine = "the library’s folder" if one is home else "the folder its music comes from"
                return said.replace("the library’s folder", mine)
        return None

    def holds(self, library: int) -> bool:
        """Whether the index has any file of a library."""
        return bool(
            self.conn.execute(
                "SELECT EXISTS (SELECT 1 FROM files WHERE library_id = ?)", (library,)
            ).fetchone()[0]
        )

    def stale(self, library: int, folder: str | None = None) -> set[str]:
        """Folders with files read before the scan's READ_VERSION, or that the disk failed
        for; or, for one folder, those files' names: they are read once more."""
        if folder is None:
            rows = self.conn.execute(
                "SELECT DISTINCT folder FROM files WHERE library_id = ?"  # noqa: S608
                f" AND {self._again(library)}",
                (library, READ_VERSION),
            )
        else:
            rows = self.conn.execute(
                "SELECT name FROM files WHERE library_id = ? AND folder = ?"  # noqa: S608
                f" AND {self._again(library)}",
                (library, folder, READ_VERSION),
            )
        return {str(r[0]) for r in rows}

    def keep(
        self,
        library: int,
        folder: str,
        files: list[dict[str, Any]],
        was: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        """What was read of a folder's files, and its summary (named) with it: worked out
        when the screens next asked, a library being loaded was summed up again and again
        while they waited (rc.23 findings). was: the rows of files that these were, elsewhere."""
        there = self._has_files(library, folder)
        self._kept(library, folder, files, [*self.rows(library, [folder]), *was])
        self.touched(library, shape=not there)
        self.read_in(library, folder)

    def _has_files(self, library: int, folder: str) -> bool:
        return (
            self.conn.execute(
                "SELECT 1 FROM files WHERE library_id = ? AND folder = ? LIMIT 1", (library, folder)
            ).fetchone()
            is not None
        )

    def rows(self, library: int, folders: Iterable[str]) -> list[dict[str, Any]]:
        """What the index has of these folders' files, for plays.carried: whether each plays
        goes with it when it is written, renamed, moved or copied."""
        columns = (
            *("folder", "name", "format", "length", "size", "mtime_ns"),
            *("wrong", "played", "read_at"),
        )
        return [
            dict(zip((*columns, "looked"), row, strict=True))
            for folder in folders
            for row in self.conn.execute(
                f"SELECT {', '.join(columns)}, read_v >= ? FROM files"  # noqa: S608
                " WHERE library_id = ? AND folder = ?",
                (HEARD, library, folder),
            )
        ]

    def as_read(self, library: int, folder: str) -> dict[str, str]:
        """The size and the time of an album's files as last read, by their names in it: one
        that is as it was then has the same."""
        out = {}
        for at in [folder, *(self.discs(library).get(folder) or [])]:
            inner = f"{at.rsplit('/', 1)[-1]}/" if at != folder else ""
            for f in self.rows(library, [at]):
                out[f"{inner}{f['name']}"] = f"{f['size']} {f['mtime_ns']}"
        return out

    def _kept(
        self,
        library: int,
        folder: str,
        files: list[dict[str, Any]],
        was: Sequence[Mapping[str, Any]],
    ) -> None:
        with whole(self.conn):
            self.conn.executemany(
                "INSERT INTO files (library_id, folder, name, size, mtime_ns, format, length, tags,"
                " images, front, error, read_at, extra, read_v, wrong, played)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (library_id, folder, name) DO UPDATE SET size = excluded.size,"
                " mtime_ns = excluded.mtime_ns, format = excluded.format, length = excluded.length,"
                " tags = excluded.tags, images = excluded.images, front = excluded.front,"
                " error = excluded.error, read_at = excluded.read_at, extra = excluded.extra,"
                " read_v = excluded.read_v, wrong = excluded.wrong, played = excluded.played",
                [
                    (
                        library,
                        folder,
                        f["name"],
                        f["size"],
                        f["mtime_ns"],
                        f.get("format"),
                        f.get("length"),
                        json.dumps(f.get("tags", {})),
                        f.get("images", 0),
                        int(bool(f.get("front"))),
                        f.get("error"),
                        _now(),
                        json.dumps(f["extra"]) if f.get("extra") is not None else None,
                        # What came from elsewhere is looked at by the next check.
                        int(f.get("read_v") or 1) if known.looked or f.get("error") else HEARD - 1,
                        json.dumps(known.wrong) if known.wrong else None,
                        known.played,
                    )
                    for f, known in zip(files, plays.carried(files, was), strict=True)
                ],
            )
            self._mended(library, folder, files, was)
            self._summed_one(library, folder)

    def _mended(
        self,
        library: int,
        folder: str,
        files: Sequence[Mapping[str, Any]],
        was: Sequence[Mapping[str, Any]],
    ) -> None:
        """Files left out of their album at the user's word, with another in their place since
        that nothing is wrong with, are the album's again."""
        before = {w["name"]: (w["size"], w["mtime_ns"]) for w in was if w["folder"] == folder}
        well = [
            (library, folder, f["name"])
            for f in files
            # Just looked at, not only written by the curator.
            if "wrong" in f
            and not f["wrong"]
            and "error" not in f
            and before.get(f["name"]) != (f["size"], f["mtime_ns"])
        ]
        self.conn.executemany(
            "DELETE FROM ignored WHERE library_id = ? AND folder = ? AND name = ?", well
        )

    def _summed_one(self, library: int, folder: str) -> None:
        """One folder's summary, made from its files as the index has them."""
        album = next(iter(self.albums(library, only=folder)), None)
        self.conn.execute(
            "UPDATE folders SET named = ? WHERE library_id = ? AND folder = ?",
            (json.dumps(describe(album)) if album else None, library, folder),
        )

    def heard(self, library: int, folder: str, files: Sequence[Mapping[str, Any]]) -> int:
        """What playing a folder's files from beginning to end came to (decision 0113), and for
        how many of them that could be kept: none where the folder was renamed meanwhile. One
        the user said to leave stays so while the same is wrong with it."""
        now = _now()
        before = {r["name"]: r["wrong"] for r in self.rows(library, [folder])}
        there = [f for f in files if f["name"] in before]
        if not there:
            return 0
        with whole(self.conn):
            for f in there:
                wrong = f["wrong"]
                kept = json.loads(before.get(f["name"]) or "null") or {}
                if wrong and kept.get("left") and kept.get("why") == wrong["why"]:
                    wrong = {**wrong, "left": True}
                self.conn.execute(
                    "UPDATE files SET wrong = ?, played = ? WHERE library_id = ? AND folder = ?"
                    " AND name = ?",
                    (json.dumps(wrong) if wrong else None, now, library, folder, f["name"]),
                )
            self._summed_one(library, folder)
        self.touched(library, shape=False)
        return len(there)

    def let_be(self, library: int, folder: str, name: str, on: bool) -> None:
        """A file that doesn't play, no longer told of; or told of again. It stays its album's,
        unlike one that can't be read (ignore)."""
        self.conn.execute(
            "UPDATE files SET wrong = CASE WHEN ? THEN json_set(wrong, '$.left', json('true'))"
            " ELSE json_remove(wrong, '$.left') END"
            " WHERE library_id = ? AND folder = ? AND name = ? AND wrong IS NOT NULL",
            (int(on), library, folder, name),
        )
        self._summed_one(library, folder)
        self.touched(library, shape=False)

    def moved(
        self,
        library: int,
        gone: str,
        folder: str,
        files: list[dict[str, Any]],
        cover: str | None,
        pieces: Sequence[str] = (),
        was: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        """An album moved (applied, or put back by undo): its old folder leaves the
        index, and its new one comes in as just read. Files left as they are follow it.
        Disc folders joined into the album (pieces) leave the index too; the check that
        follows an apply reads what stayed in them. was: the rows of files that came from
        elsewhere (rows)."""
        was = [*self.rows(library, dict.fromkeys((gone, folder, *pieces))), *was]
        was = self._but_seen_since(was, gone, folder)
        same = gone == folder and not pieces and bool(files) and self._has_files(library, folder)
        with whole(self.conn):
            first = self._added(library, (gone, *pieces))
            self._sound_follows(library, gone, pieces, files)
            for piece in pieces:
                for table in ("files", "folders"):
                    self.conn.execute(
                        f"DELETE FROM {table} WHERE library_id = ? AND folder = ?",  # noqa: S608
                        (library, piece),
                    )
            if gone != folder:
                self._follow(library, gone, library, folder, files)
            for old in {gone, folder}:
                self.conn.execute(
                    "DELETE FROM files WHERE library_id = ? AND folder = ?", (library, old)
                )
                self.conn.execute(
                    "DELETE FROM folders WHERE library_id = ? AND folder = ?", (library, old)
                )
            self.conn.execute(
                "INSERT INTO folders (library_id, folder, cover, added) VALUES (?, ?, ?, ?)",
                (library, folder, cover, first or _now()),
            )
            self._kept(library, folder, files, was)
        # Written in where it is, as most albums are, it leaves the library's folders alone.
        self.touched(library, shape=not same)
        self.read_in(library, folder)

    def _but_seen_since(
        self, was: list[Mapping[str, Any]], gone: str, folder: str
    ) -> list[Mapping[str, Any]]:
        """These rows without those of the album's new folder that a check read since the job
        that moves it there began: of the same files, they say less than what was known."""
        froms = {gone, *(str(w["folder"]) for w in was)}
        job = next((job for (_, at), job in list(self.on.items()) if at in froms), None)
        began = self.conn.execute(
            "SELECT started FROM jobs WHERE id = ? AND started IS NOT NULL", (job,)
        ).fetchone()
        if began is None or froms == {folder}:
            return was

        def says(w: Mapping[str, Any]) -> bool:
            return bool(w["played"] or (plays.wrong_of(w["wrong"]) or {}).get("left"))

        return [w for w in was if w["folder"] != folder or w["read_at"] < began[0] or says(w)]

    def parted(
        self,
        library: int,
        folder: str,
        files: list[dict[str, Any]],
        cover: str | None,
        put_back: str,
        was: Sequence[Mapping[str, Any]],
    ) -> None:
        """An album folder with its own files as just read, after another's put together with it
        (Phase 12) went back to theirs (put_back). was: what was known of them all (rows). It
        came into the library when the two together had."""
        added = self._added(library, [put_back])
        with whole(self.conn):
            self.moved(library, folder, folder, files, cover, was=was)
            if added:
                self.conn.execute(
                    "UPDATE folders SET added = ? WHERE library_id = ? AND folder = ?",
                    (added, library, folder),
                )

    def left(self, library: int, folder: str, files: list[dict[str, Any]]) -> None:
        """A folder whose copy was deleted (decision 0087) leaves the index, or stays with
        the audio still in it, as just read."""
        was = self.rows(library, [folder]) if files else []
        for table in ("files", "folders") if not files else ("files",):
            self.conn.execute(
                f"DELETE FROM {table} WHERE library_id = ? AND folder = ?",  # noqa: S608
                (library, folder),
            )
        if not files:
            self.conn.execute(
                "DELETE FROM folder_hints WHERE library_id = ? AND folder = ? AND hint = ?",
                (library, folder, PICKED),
            )
        self.touched(library)
        if files:
            self.keep(library, folder, files, was)

    def unread(self, library: int, folder: str) -> list[str]:
        """The files of a folder that couldn't be read when it was last checked."""
        rows = self.conn.execute(
            "SELECT name FROM files WHERE library_id = ? AND folder = ? AND error IS NOT NULL"
            " ORDER BY name",
            (library, folder),
        )
        return [str(row[0]) for row in rows]

    def wrong(
        self, library: int, folders: Iterable[str] | None = None, unlooked: bool = False
    ) -> list[dict[str, Any]]:
        """Every file that doesn't play, or couldn't be read when it was last checked, with what
        is wrong with it as far as that is known; or those of some folders. unlooked: with those
        only an earlier version judged, which isn't told before they are looked at again."""
        rows = self.conn.execute(
            "SELECT folder, name, size, mtime_ns, length, error, wrong, played,"
            " error IS NOT NULL OR read_v >= ? FROM files"
            " WHERE library_id = ? AND (error IS NOT NULL OR wrong IS NOT NULL)"
            " ORDER BY folder, name",
            (HEARD, library),
        )
        only = None if folders is None else set(folders)
        return [
            {
                "folder": str(folder),
                "name": str(name),
                "size": size,
                "mtime_ns": mtime,
                "length": length or 0,
                "error": error,
                "unread": error is not None,
                "wrong": plays.wrong_of(wrong),
                "played": played,
                # Not so where what was found is to be looked at again.
                "looked": bool(looked),
            }
            for folder, name, size, mtime, length, error, wrong, played, looked in rows
            if (looked or unlooked) and (only is None or folder in only)
        ]

    def release_ids(self, library: int) -> dict[str, str]:
        """The release each album's files name, by the album's folder, where they do; an
        album of disc folders by its first disc."""
        named = self.named(library)
        firsts = {album: pieces[0] for album, pieces in self.discs(library).items()}
        found = {f: (named.get(firsts.get(f, f)) or {}).get("release") for f in [*named, *firsts]}
        return {folder: str(release) for folder, release in found.items() if release}

    def naming(self, library: int, release: str) -> list[str]:
        """The albums of a library whose files name this release, by their folders: an album
        of disc folders by the folder that holds them."""
        if not release:
            return []
        query = (
            "SELECT folder FROM folders WHERE library_id = ?"  # noqa: S608
            f" AND {_READ} AND json_extract(named, '$.release') = ?"
        )
        found = [str(r[0]) for r in self.conn.execute(query, (library, release)).fetchall()]
        if self.conn.execute(
            f"SELECT 1 FROM folders WHERE library_id = ? AND named IS NULL AND {_READ} LIMIT 1",  # noqa: S608
            (library,),
        ).fetchone():
            # Some are not summed up yet: all are, first.
            self.named(library)
            found = [str(r[0]) for r in self.conn.execute(query, (library, release)).fetchall()]
        album = {p: a for a, pieces in self.discs(library).items() for p in pieces}
        return sorted({album.get(f, f) for f in found})

    def like(self, library: int, title: str, artist: str) -> list[str]:
        """The albums of a library whose files name no release, and say they are of this album
        and artist (compared as loose.plain does), by their folders."""
        rows = self.conn.execute(
            "SELECT folder, json_extract(named, '$.title'), json_extract(named, '$.artist')"  # noqa: S608
            f" FROM folders WHERE library_id = ? AND {_READ} AND json_extract(named, '$.titled')"
            " AND COALESCE(json_extract(named, '$.release'), '') = ''",
            (library,),
        ).fetchall()
        wanted = (plain(title), plain(artist))
        return sorted(str(f) for f, t, a in rows if (plain(t), plain(a)) == wanted)

    def refused(self, library: int) -> list[str]:
        """The files that couldn't be opened, by their place in the library."""
        return [
            f"{folder}/{name}" if folder else str(name)
            for folder, name in self.conn.execute(
                "SELECT folder, name FROM files WHERE library_id = ? AND error LIKE '%[Errno %'"
                " ORDER BY folder, name",
                (library,),
            )
        ]

    def errors(self, library: int) -> list[tuple[str, str]]:
        """What the reader said of each file that couldn't be read, by the file's name."""
        return [
            (str(name), str(error))
            for name, error in self.conn.execute(
                "SELECT name, error FROM files WHERE library_id = ? AND error IS NOT NULL",
                (library,),
            )
        ]

    def theirs(
        self, library: int, folder: str, stays: str = "", leaves: bool = True, artist: str = ""
    ) -> list[tuple[str, bool]]:
        """The folders an album is in that can be its artist's, the nearest first, each with
        whether it is known to be: every album in it is by the same artist, two at least, or it
        has the artist's name (decision 0104); its own folder too, where its tracks lie in the
        artist's. With one album in it a file called as an artist's says so, which the worker
        looks for. Of several only the outermost is the artist's (applying._artists_old), and one
        with the artist's name before any without: the others are a box set's, or an album's with
        its copies, or a genre's. What else is in it goes with the last album that leaves
        (applying._with_the_artist): as others leave before it, it is noted whose it was. stays:
        the artist's folder it is to have; nothing in that is an older one. leaves: whether the
        album goes from there, and isn't copied. artist: whose it is to be, which may be written
        with its names, and the index have another's still."""
        if stays and (folder == stays or folder.startswith(f"{stays}/")):
            return []
        out: list[tuple[str, bool]] = []
        whose, mixed = self.artists_hinted(library), self.hinted(library, MIXED)
        noted, by = "", plain(artist)
        own = False  # whether the folder found last has the artist's name
        at = folder
        while at:
            artists, albums = self._artists_in(library, at)
            leaf = at.rpartition("/")[2]
            # The discs of one album are in its folder, not in the artist's; so is a second
            # version of it.
            several = len(albums) > 1 and at not in self.discs(library)
            if "" in albums and several:
                its = self.named_one(library, at) or {}
                said = {"album": its.get("title"), "albumartist": its.get("artist")}
                several = not is_its_own(leaf, [said])
            if len(artists) == 1:
                [(was, name)] = artists.items()
                by = by or was
                named = has_the_name(leaf, name) or has_the_name(leaf, artist)
                anothers = at in whose and by not in whose[at]
                if (at in mixed or anothers) and not has_the_name(leaf, artist or name):
                    if leaves and at not in mixed:
                        self.hint(library, at, MIXED, True)
                    break
                known = several or at in whose or named
                if named:
                    # It goes before one around it that hasn't the name, such as a genre's.
                    out, own = [(at, True)], True
                elif known or at != folder:
                    # Around one with the name, only by a file called as an artist's.
                    out.append((at, known and not own))
                noted = at if several else noted
            elif artists or at != folder:
                if leaves and artists and at not in mixed:
                    self.hint(library, at, MIXED, True)
                break  # of several artists, and so is every folder above it
            at = at.rpartition("/")[0]
        if leaves and noted and noted not in whose:
            self.hint(library, noted, f"{ARTISTS}{by}", True)
        return out

    def artists_hinted(self, library: int) -> dict[str, set[str]]:
        """The folders known to be an artist's, with whose."""
        out: dict[str, set[str]] = {}
        for folder, hint in self.conn.execute(
            "SELECT folder, hint FROM folder_hints WHERE library_id = ? AND hint LIKE ?",
            (library, f"{ARTISTS}%"),
        ):
            out.setdefault(str(folder), set()).add(str(hint)[len(ARTISTS) :])
        return out

    def _artists_in(self, library: int, folder: str) -> tuple[dict[str, str], set[str]]:
        """The artists of the albums in a folder, as far as one is told from several, each by its
        name's letters alone; and the folders in it that are theirs, "" for itself."""
        given = (library, folder, f"{folder}/", f"{folder}0")
        there = "library_id = ? AND (folder = ? OR (folder > ? AND folder < ?))"
        named = self.conn.execute(
            f"SELECT DISTINCT json_extract(named, '$.artist') FROM folders WHERE {there}"  # noqa: S608
            " AND named IS NOT NULL LIMIT 20",
            given,
        ).fetchall()
        many = self.conn.execute(
            f"SELECT folder FROM folders WHERE {there} LIMIT 20",  # noqa: S608
            given,
        ).fetchall()
        start = len(folder) + 1
        albums = {str(at)[start:].split("/")[0] for (at,) in many}
        return {plain(name): str(name) for (name,) in named if plain(name)}, albums

    def ignored(self, library: int) -> dict[str, set[str]]:
        """Files that can't be read and are left as they are, by album folder."""
        found: dict[str, set[str]] = {}
        for folder, name in self.conn.execute(
            "SELECT folder, name FROM ignored WHERE library_id = ?", (library,)
        ):
            found.setdefault(folder, set()).add(name)
        return found

    def untold(self, library: int) -> dict[str, set[str]]:
        """Files that don't play and are no longer told of, at the user's choice: those ignored,
        and those that can be read (let_be)."""
        found = self.ignored(library)
        for f in self.wrong(library, unlooked=True):
            if (f["wrong"] or {}).get("left"):
                found.setdefault(f["folder"], set()).add(f["name"])
        return found

    def ignore(self, library: int, folder: str, name: str, on: bool) -> None:
        if on:
            self.conn.execute(
                "INSERT OR IGNORE INTO ignored (library_id, folder, name, created)"
                " VALUES (?, ?, ?, ?)",
                (library, folder, name, _now()),
            )
        else:
            self.conn.execute(
                "DELETE FROM ignored WHERE library_id = ? AND folder = ? AND name = ?",
                (library, folder, name),
            )

    def landing(self, library: dict[str, Any]) -> dict[str, Any]:
        """The library whose settings written files follow (0023): its own, or for a watched
        folder's albums, and for a folder a library's music comes from, that library's: without
        its counts, as it is asked for with every album written."""
        home = library.get("source_for") or library.get("watched_for")
        return (self.found(int(home)) if home else None) or library

    def inside(self, library: Mapping[str, Any], to: str) -> str:
        """A folder an album was moved or copied to, as the library it lands in names it: the
        copies may go to a folder inside that library's own (0023)."""
        home = self.landing(dict(library))
        if home["id"] == library["id"] or not library["copy_to"]:
            return to
        under = Path(library["copy_to"]).relative_to(home["folder"]).as_posix()
        return to if under == "." else f"{under}/{to}" if to else under

    def sources(self, library: int) -> list[dict[str, Any]]:
        """The folders a library's music comes from (decision 0092), without their counts."""
        return [lib for lib in self.all(counts=False) if lib.get("source_for") == library]

    def nested(self, library: Mapping[str, Any]) -> list[str]:
        """Other libraries' folders inside this one's, which a check of it leaves out: the
        folder its music comes from may be one."""
        home = Path(library["folder"])
        return [
            lib["folder"]
            for lib in self.all(counts=False)
            if lib["id"] != library["id"] and home in Path(lib["folder"]).parents
        ]

    def bring(self, library: int, mode: str, copy_to: Path, into: int | None) -> int:
        """A library's music goes into another folder from now on (decision 0092): that folder
        is the library, with its name and its profile, or one there already (into), and the
        folder it has now is where its albums come from. Nothing is read or written."""
        was = self.get(library)
        assert was is not None
        profile = was["profile"]["id"] if was["profile"] else None
        home = into
        self.conn.execute(
            "UPDATE libraries SET name = ? WHERE id = ?", (f"{was['name']}{_OLD}", library)
        )
        if home is None:
            home = self.add(copy_to, "inplace", None, was["players"], profile, was["name"])
        self.conn.execute(
            "UPDATE libraries SET mode = ?, copy_to = ?, source_for = ?, profile_id = NULL"
            " WHERE id = ?",
            (mode, str(copy_to), home, library),
        )
        landed = self.get(home)
        assert landed is not None
        self.conn.execute(
            "UPDATE libraries SET watched_for = ?, copy_to = ? WHERE watched_for = ?",
            (home, landed["folder"], library),
        )
        self.changed(library)
        self.changed(home)
        return home

    def made_for(self, home: Mapping[str, Any], library: Mapping[str, Any]) -> bool:
        """Whether a library was made of the folder this one's albums go into, and only for
        them: not one that was there already, nor one with music from elsewhere too."""
        alone = len(self.sources(int(home["id"]))) == 1
        return alone and bool(library["name"] == f"{home['name']}{_OLD}")

    def unbring(self, library: int, home: int) -> None:
        """The other way: the folder its music came from is the library again, as nothing went
        to the other one, which goes; its watched folder's albums go into it again."""
        gone, was = self.get(home), self.get(library)
        assert gone is not None and gone["profile"] is not None and was is not None
        self.conn.execute(
            "UPDATE libraries SET watched_for = ?, copy_to = ? WHERE watched_for = ?",
            (library, was["folder"], home),
        )
        self.remove(home)
        self.conn.execute(
            "UPDATE libraries SET mode = 'inplace', copy_to = NULL, source_for = NULL,"
            " name = ?, profile_id = ? WHERE id = ?",
            (gone["name"], gone["profile"]["id"], library),
        )
        self.changed(library)

    def watcher(self, library: int) -> dict[str, Any] | None:
        """The library made of the folder watched for this one, if it has one."""
        row = self.conn.execute(
            "SELECT id FROM libraries WHERE watched_for = ?", (library,)
        ).fetchone()
        return self.get(int(row[0])) if row else None

    def watch(self, library: int, target: int, every: int) -> None:
        self.conn.execute(
            "UPDATE libraries SET watched_for = ?, every = ? WHERE id = ?", (target, every, library)
        )
        self.changed(library)

    def remove(self, library: int) -> None:
        """A library and everything kept for it on rows of its own: a watched folder turned
        off, or a library the user removed (removing.py, decision 0091)."""
        self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET"
            " value = MAX(CAST(value AS INTEGER), CAST(excluded.value AS INTEGER))",
            (LAST, str(library)),
        )
        self.conn.execute("DELETE FROM libraries WHERE id = ?", (library,))
        if library in self.leaving:
            self._leaving(self.leaving - {library})
        self.touched(library)
        self.changed(library)

    def _leaving(self, which: set[int]) -> None:
        self.leaving = which
        self.conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (LEAVING, json.dumps(sorted(which))),
        )

    def leave(self, gone: Iterable[int]) -> None:
        """Libraries the user removed: gone from here on for everyone, their folders, names
        and profile free at once, though their rows take a while to go (removing.py)."""
        ids = list(gone)
        self._leaving(self.leaving | set(ids))
        for library in ids:
            self.conn.execute(
                "UPDATE libraries SET folder = ?, name = '', profile_id = NULL,"
                " watched_for = NULL, source_for = NULL WHERE id = ?",
                (f"removed:{library}", library),
            )
            self.touched(library)
            self.changed(library)

    def _added(self, library: int, folders: Iterable[str]) -> str | None:
        """When an album first came in, which stays with it (the Library page's Recently added):
        the first of its disc folders, where it was in several."""
        found = [
            self.conn.execute(
                "SELECT added FROM folders WHERE library_id = ? AND folder = ?", (library, folder)
            ).fetchone()
            for folder in folders
        ]
        return min((str(row[0]) for row in found if row and row[0]), default=None)

    def _sound_follows(
        self, library: int, gone: str, pieces: Sequence[str], files: Sequence[Mapping[str, Any]]
    ) -> None:
        """What the sound analysis found for an album is kept by its files' names: those they
        have now, as they are about to be known by them. Under the old ones, nothing of it was
        written again after an Undo, and the album counted as done."""
        row = self.conn.execute(
            "SELECT result FROM sound WHERE library_id = ? AND folder = ?", (library, gone)
        ).fetchone()
        found = json.loads(row[0]) if row else {}
        if not found.get("tracks"):
            return
        old = [
            {**f, "name": f"{piece.rsplit('/', 1)[-1]}/{f['name']}" if piece != gone else f["name"]}
            for piece in dict.fromkeys((gone, *pieces))
            for f in self._as_known(library, piece)
        ]
        names = _renamed(old, files)
        tracks = {names.get(name, name): track for name, track in found["tracks"].items()}
        if tracks.keys() != found["tracks"].keys():
            self.conn.execute(
                "UPDATE sound SET result = ? WHERE library_id = ? AND folder = ?",
                (json.dumps({**found, "tracks": tracks}), library, gone),
            )

    def in_discs(
        self, library: int, gone: str, folder: str, discs: Sequence[Mapping[str, Any]]
    ) -> None:
        """An album goes back to its disc folders: what the sound analysis found for it is by
        its files' names from the folder that holds them (_sound_follows)."""
        inside = [d for d in discs if str(d["folder"]).rpartition("/")[0] == folder]
        files = [
            {**f, "name": f"{str(d['folder']).rpartition('/')[2]}/{f['name']}"}
            for d in inside
            for f in d["files"]
        ]
        if files:
            self._sound_follows(library, gone, (), files)

    def _as_known(self, library: int, folder: str) -> list[dict[str, Any]]:
        columns = ("name", "size", "mtime_ns", "format", "length", "tags")
        rows = self.conn.execute(
            f"SELECT {', '.join(columns)} FROM files WHERE library_id = ? AND folder = ?",  # noqa: S608
            (library, folder),
        )
        found = [dict(zip(columns, row, strict=True)) for row in rows]
        return [{**f, "tags": _kept_dict(f["tags"]) or {}} for f in found]

    def _follow(
        self, library: int, gone: str, into: int, folder: str, files: list[dict[str, Any]]
    ) -> None:
        """What was found for a moved album, what it was asked for, and that the user keeps it
        beside another copy (0087), goes to its new folder, and of the files left as they
        are, those that went with it: audio files on no track stay put (0072)."""
        for table in ("sound", "lyrics", "asked", "kept_copies"):
            self.conn.execute(
                f"UPDATE OR REPLACE {table} SET library_id = ?, folder = ?"  # noqa: S608
                " WHERE library_id = ? AND folder = ?",
                (into, folder, library, gone),
            )
        self.conn.execute(
            "UPDATE OR REPLACE folder_hints SET library_id = ?, folder = ?"
            " WHERE library_id = ? AND folder = ? AND hint = ?",
            (into, folder, library, gone, PICKED),
        )
        self.conn.executemany(
            "UPDATE OR REPLACE ignored SET library_id = ?, folder = ?"
            " WHERE library_id = ? AND folder = ? AND name = ?",
            [(into, folder, library, gone, f["name"]) for f in files],
        )
        if into == library:
            # The files written there for the artist shown with it are the curator's still (0080).
            was, now = (f'"folder": {json.dumps(f)}' for f in (gone, folder))
            self.conn.execute(
                "UPDATE album_artists SET written = replace(written, ?, ?)"
                " WHERE library_id = ? AND instr(written, ?)",
                (was, now, library, was),
            )

    def carry(
        self,
        library: int,
        gone: str,
        into: int,
        folder: str,
        files: list[dict[str, Any]],
        cover: str | None,
        pieces: Sequence[str] = (),
    ) -> None:
        """An album moved into another library (a watched folder's, applied; or put back):
        it leaves this library's index for that one's, with what was found for it, and so do
        the disc folders it was made of (pieces)."""
        was = self.rows(library, dict.fromkeys((gone, *pieces)))
        with whole(self.conn):
            first = self._added(library, (gone, *pieces))
            self._sound_follows(library, gone, pieces, files)
            for piece in pieces:
                for table in ("files", "folders"):
                    self.conn.execute(
                        f"DELETE FROM {table} WHERE library_id = ? AND folder = ?",  # noqa: S608
                        (library, piece),
                    )
            self._follow(library, gone, into, folder, files)
            self.conn.execute(
                "DELETE FROM files WHERE library_id = ? AND folder = ?", (library, gone)
            )
            self.conn.execute(
                "DELETE FROM folders WHERE library_id = ? AND folder = ?", (library, gone)
            )
            self.conn.execute(
                "DELETE FROM files WHERE library_id = ? AND folder = ?", (into, folder)
            )
            self.conn.execute(
                "DELETE FROM folders WHERE library_id = ? AND folder = ?", (into, folder)
            )
            self.conn.execute(
                "INSERT INTO folders (library_id, folder, cover, added) VALUES (?, ?, ?, ?)",
                (into, folder, cover, first or _now()),
            )
        self.touched(library)
        self.keep(into, folder, files, was)

    def albums(self, library: int, only: str | None = None) -> list[dict[str, Any]]:
        """The index as the report's checks read it: every album (folder), its cover
        file and its files; or only one album's, read without the rest (Phase 8)."""
        if only is None:
            covers = dict(
                self.conn.execute(
                    "SELECT folder, cover FROM folders WHERE library_id = ?", (library,)
                ).fetchall()
            )
            rows = self.conn.execute(
                "SELECT folder, name, format, length, tags, images, front, error, extra, wrong,"
                " played, read_v >= ? FROM files"
                " WHERE library_id = ? ORDER BY folder, name",
                (HEARD, library),
            )
        else:
            covers = dict(
                self.conn.execute(
                    "SELECT folder, cover FROM folders WHERE library_id = ? AND folder = ?",
                    (library, only),
                ).fetchall()
            )
            rows = self.conn.execute(
                "SELECT folder, name, format, length, tags, images, front, error, extra, wrong,"
                " played, read_v >= ? FROM files"
                " WHERE library_id = ? AND folder = ? ORDER BY name",
                (HEARD, library, only),
            )
        albums: dict[str, dict[str, Any]] = {}
        for folder, name, fmt, length, tags, images, front, error, extra, *known in rows:
            wrong, played, looked = known
            kept_tags = _kept_dict(tags)
            album = albums.setdefault(
                folder, {"folder": folder, "cover": covers.get(folder), "files": []}
            )
            album["files"].append(
                {
                    "name": name,
                    "format": fmt,
                    "length": length,
                    "tags": kept_tags if kept_tags is not None else {},
                    "images": images,
                    "front": bool(front),
                    # Tags that can't be read from the index make a file one that can't be read.
                    "error": error or (UNREAD_TAGS if kept_tags is None else None),
                    "extra": _kept_dict(extra) if extra else None,
                    "wrong": plays.wrong_of(wrong),
                    "played": played,
                    # Not so where what is wrong with it is to be looked at again.
                    "looked": bool(looked),
                }
            )
        return list(albums.values())

    def signatures(self, library: int, only: str | None = None) -> dict[str, str]:
        """Each album's files as the index last read them (names, sizes, times), as one
        checksum: a match keeps it, and a later run matches the album again only if it
        has changed (Phase 8, M13)."""
        if only is None:
            rows = self.conn.execute(
                "SELECT folder, name, size, mtime_ns FROM files WHERE library_id = ?"
                " ORDER BY folder, name",
                (library,),
            )
        else:
            rows = self.conn.execute(
                "SELECT folder, name, size, mtime_ns FROM files"
                " WHERE library_id = ? AND folder = ? ORDER BY name",
                (library, only),
            )
        found: dict[str, Any] = {}
        for folder, name, size, mtime in rows:
            found.setdefault(folder, hashlib.sha256()).update(f"{name}\0{size}\0{mtime}\n".encode())
        return {folder: digest.hexdigest() for folder, digest in found.items()}

    def signature(self, library: int, folder: str) -> str | None:
        found = self.signatures(library, only=folder).get(folder)
        pieces = self.discs(library).get(folder) if found is None else None
        if not pieces:
            return found
        # An album of disc folders: their files, as one checksum.
        digest = hashlib.sha256()
        for piece in pieces:
            digest.update(f"{piece}\0{self.signatures(library, only=piece).get(piece)}\n".encode())
        return digest.hexdigest()

    def discs(self, library: int) -> dict[str, list[str]]:
        """The library's albums made of disc folders, by the album's folder (0076)."""
        stamp = self.shapes.get(library, 0)
        kept = self._discs.get(library)
        if kept is None or kept[0] != stamp:
            # A folder of loose tracks is one until nothing of it is to do: with the songs of one
            # of its two discs gone, the other was taken for a folder no one had looked at.
            joined = {
                str(row[0])
                for row in self.conn.execute(
                    "SELECT folder FROM proposals WHERE library_id = ? AND state IN"
                    " ('review', 'applying') AND json_extract(detail, '$.loose') IS NOT NULL",
                    (library,),
                ).fetchall()
            }
            apart = self.hinted(library, "apart")
            kept = (stamp, disc_groups(self.folders(library), apart, joined))
            self._discs[library] = kept
        return {album: list(pieces) for album, pieces in kept[1].items()}

    def albums_in(self, library: int) -> list[str]:
        """The library's albums by their folders: each folder holding audio, but disc
        folders joined into the folder that holds them (decision 0076)."""
        discs = self.discs(library)
        joined = {p for pieces in discs.values() for p in pieces}
        return sorted([f for f in self.folders(library) if f not in joined] + list(discs))

    def hinted(self, library: int, hint: str) -> set[str]:
        """The folders the user gave a hint about how they make albums (0076 to 0078)."""
        rows = self.conn.execute(
            "SELECT folder FROM folder_hints WHERE library_id = ? AND hint = ?", (library, hint)
        ).fetchall()
        return {str(r[0]) for r in rows}

    def hint(self, library: int, folder: str, hint: str, on: bool) -> None:
        if on:
            self.conn.execute(
                "INSERT OR IGNORE INTO folder_hints (library_id, folder, hint, created)"
                " VALUES (?, ?, ?, ?)",
                (library, folder, hint, _now()),
            )
        else:
            self.conn.execute(
                "DELETE FROM folder_hints WHERE library_id = ? AND folder = ? AND hint = ?",
                (library, folder, hint),
            )
        self.touched(library)
        self.changed(library)

    def named_one(self, library: int, folder: str) -> dict[str, Any] | None:
        """One album's summary, as named gives it, without reading the rest."""
        row = self.conn.execute(
            "SELECT named FROM folders WHERE library_id = ? AND folder = ?", (library, folder)
        ).fetchone()
        kept = json.loads(row[0]) if row and row[0] else None
        if kept is not None and all(k in kept for k in _SUMMED):
            return dict(kept)
        album = self.album(library, folder)
        return describe(album) if album else None

    def named(self, library: int) -> dict[str, dict[str, Any]]:
        """Each album's name as the screens show it (checks.describe), kept with its
        folder; those not worked out since their files were last read are, now."""
        found, missing, kept = self._summaries(library)
        if missing:
            # Several pages open at once ask together: the first makes them, and the others
            # read what it kept. Each made them all, and four waited for each other's writes
            # until the database gave up on them (George's log of 24 December 2026).
            with self._summing:
                found, missing, kept = self._summaries(library)
                if missing:
                    found.update(self._summed_up(library, missing, kept))
        return {folder: named for folder, named in found.items() if named is not None}

    def release_by_folder(self, library: int) -> dict[str, str | None]:
        """The release each folder's files name, by folder, as its kept summary says: read where
        it is kept, not every summary whole, which with thousands of albums takes a moment each
        time. Those not made yet are, first."""
        if self.conn.execute(
            f"SELECT 1 FROM folders WHERE library_id = ? AND named IS NULL AND {_READ} LIMIT 1",  # noqa: S608
            (library,),
        ).fetchone():
            self.named(library)
        return {
            str(folder): release
            for folder, release in self.conn.execute(
                "SELECT folder, json_extract(named, '$.release') FROM folders"  # noqa: S608
                f" WHERE library_id = ? AND named IS NOT NULL AND {_READ}",
                (library,),
            )
        }

    def _summaries(
        self, library: int
    ) -> tuple[dict[str, dict[str, Any] | None], list[str], dict[str, str | None]]:
        """Each folder's summary as kept, those to be made (again), and the text of each."""
        # A folder a check has found and not read yet has no summary, nor files to make one of.
        kept: dict[str, str | None] = dict(
            self.conn.execute(
                f"SELECT folder, named FROM folders WHERE library_id = ? AND {_READ}",  # noqa: S608
                (library,),
            ).fetchall()
        )
        found = {folder: json.loads(named) if named else None for folder, named in kept.items()}
        # Names kept before the Library's filters (decision 0053), or before its lyrics
        # filters (rc.10 findings), lack what they read: worked out again.
        # Nor what Rename's count reads of an album credited to several artists (rc.19),
        # nor their MusicBrainz artists (decision 0080), nor whom it credits (rc.23).
        missing = [
            f for f, named in found.items() if named is None or any(k not in named for k in _SUMMED)
        ]
        return found, missing, kept

    def _summed_up(
        self, library: int, missing: Sequence[str], kept: Mapping[str, str | None]
    ) -> dict[str, dict[str, Any]]:
        """These folders' summaries, made from the index and kept."""
        # Many at once (after a scan) are read in one pass of the index.
        albums = (
            {a["folder"]: a for a in self.albums(library)}
            if len(missing) > 100
            else {f: a for f in missing if (a := self.album(library, f))}
        )
        fresh = {f: describe(albums[f]) for f in missing if f in albums}
        # Not over one made meanwhile, from files read since these were.
        self.conn.executemany(
            "UPDATE folders SET named = ? WHERE library_id = ? AND folder = ? AND named IS ?",
            [(json.dumps(n), library, f, kept[f]) for f, n in fresh.items()],
        )
        return fresh

    def fingerprints(self, library: int, folders: Sequence[str] = ()) -> dict[str, str]:
        """A mark of each folder's files, or of these folders', which changes with any of them."""
        only = " AND folder IN (SELECT value FROM json_each(?))" if folders else ""
        given = (library, json.dumps(list(folders))) if folders else (library,)
        rows = self.conn.execute(
            f"SELECT folder, {_FILES} FROM files WHERE library_id = ?{only} GROUP BY folder",  # noqa: S608
            given,
        )
        return {str(folder): str(mark) for folder, mark in rows}

    def told(self, library: int, answers: Mapping[str, tuple[str, Mapping[str, Any]]]) -> None:
        """What Rename would make of these folders' albums (naming.py), kept with each one's
        summary: not where its files are others by now than those it was worked out from."""
        rows = [
            (json.dumps(answer), library, folder, mark)
            for folder, (mark, answer) in answers.items()
        ]
        for at in range(0, len(rows), STEP):  # with room between them for what a job writes
            with whole(self.conn):
                self.conn.executemany(
                    "UPDATE folders SET named = json_set(named, '$.naming', json(?))"  # noqa: S608
                    " WHERE library_id = ? AND folder = ? AND named IS NOT NULL"
                    f" AND (SELECT {_FILES} FROM files WHERE files.library_id = folders.library_id"
                    " AND files.folder = folders.folder) = ?",
                    rows[at : at + STEP],
                )

    def asking(self, library: int, names: Sequence[str]) -> dict[str, list[str]]:
        """The folders whose albums' names ask for each of these, by the answers kept (told)."""
        out: dict[str, list[str]] = {name: [] for name in names}
        asks = "COALESCE(json_extract(named, '$.naming.asks'), json_extract(named, '$.naming.to'))"
        marks = ", ".join("?" * len(out))
        for folder, name in self.conn.execute(
            f"SELECT folder, {asks} FROM folders WHERE library_id = ?"  # noqa: S608
            f" AND named IS NOT NULL AND {asks} IN ({marks})",
            (library, *out),
        ):
            out[str(name)].append(str(folder))
        return out

    def credited(self, library: int) -> list[dict[str, Any]]:
        """Each folder's artists as its files credit them, in order, and the release they
        name (checks.credits, checks.release_of), from its summary."""
        stamp = self.stamps.get(library, 0)
        kept = self._credited.get(library)
        if kept is None or kept[0] != stamp:
            rows = [
                {
                    "folder": folder,
                    "credits": [(str(mbid), str(name)) for mbid, name in named["credits"]],
                    "release": named["release"],
                }
                for folder, named in sorted(self.named(library).items())
            ]
            kept = (stamp, rows)
            self._credited[library] = kept
        # The asker's own: what is kept is never handed out.
        return [{**row, "credits": list(row["credits"])} for row in kept[1]]

    def known(self, library: int) -> dict[str, str]:
        """What MusicBrainz calls the library's artists, those looked up."""
        rows = self.conn.execute(
            "SELECT mbid, json_extract(detail, '$.facts.name') FROM artists WHERE library_id = ?",
            (library,),
        )
        return {str(mbid): str(name) for mbid, name in rows if name}

    def releases(self, library: int) -> dict[str, bool]:
        """Whether each folder's files all name a MusicBrainz release, read from the kept
        summaries without loading them whole (decision 0079); folders not summed up yet are
        first."""
        query = (
            "SELECT folder, named IS NULL, json_extract(named, '$.matched') FROM folders"  # noqa: S608
            f" WHERE library_id = ? AND {_READ}"
        )
        rows = self.conn.execute(query, (library,)).fetchall()
        if any(missing for _, missing, _ in rows):
            self.named(library)
            rows = self.conn.execute(query, (library,)).fetchall()
        return {str(folder): bool(matched) for folder, _, matched in rows}

    def summed(self, library: int) -> str:
        """A mark that changes when the library's folders or their summaries do."""
        return str(self.stamps.get(library, 0))

    def matched(self, library: int, folders: Sequence[str]) -> bool:
        """Whether every file of these folders names a MusicBrainz release, from their kept
        summaries (decision 0079): one album, or the disc folders it is made of."""
        if not folders:
            return False
        for folder in folders:
            row = self.conn.execute(
                "SELECT named FROM folders WHERE library_id = ? AND folder = ?", (library, folder)
            ).fetchone()
            named = json.loads(row[0]) if row and row[0] else None
            if named is None:
                album = self.album(library, folder)
                named = describe(album) if album else {}
            if not named.get("matched"):
                return False
        return True

    def cover_of(self, library: int, folder: str) -> tuple[bool, str | None]:
        """Whether the library holds this folder, and its cover file."""
        row = self.conn.execute(
            "SELECT cover FROM folders WHERE library_id = ? AND folder = ?", (library, folder)
        ).fetchone()
        return row is not None, row[0] if row else None

    def covers(self, library: int) -> dict[str, tuple[str | None, str | None]]:
        """Each album folder's cover file and when it first came in."""
        return {
            folder: (cover, added)
            for folder, cover, added in self.conn.execute(
                "SELECT folder, cover, added FROM folders WHERE library_id = ?", (library,)
            )
        }

    def folders(self, library: int) -> list[str]:
        """Every album folder the index holds, in order."""
        stamp = self.shapes.get(library, 0)
        kept = self._folders.get(library)
        if kept is None or kept[0] != stamp:
            rows = self.conn.execute(
                "SELECT DISTINCT folder FROM files WHERE library_id = ? ORDER BY folder", (library,)
            ).fetchall()
            kept = (stamp, [str(r[0]) for r in rows])
            self._folders[library] = kept
        return list(kept[1])

    def filled(self, library: int, folder: str) -> bool:
        """Whether a folder has files of its own, or in disc folders inside it: other albums in
        it, as in an artist's folder, are no files of its."""
        known = self.folders(library)
        if folder in known:
            return True
        inside = f"{folder}/"
        leaves = [f[len(inside) :] for f in known if folder and f.startswith(inside)]
        return any("/" not in leaf and any(m.match(leaf) for m in _DISC) for leaf in leaves)

    def called(self, library: int, folders: Iterable[str]) -> dict[str, str]:
        """Albums as a job's report names them: artist and title, where their files say."""
        out = {}
        for folder in folders:
            row = self.conn.execute(
                "SELECT named ->> '$.artist', named ->> '$.title' FROM folders"
                " WHERE library_id = ? AND folder = ?",
                (library, folder),
            ).fetchone()
            if row and row[1]:
                out[folder] = " · ".join(str(part) for part in row if part)
        return out

    def titles(self, library: int, folders: list[str]) -> list[str]:
        """Each album's title as the screens show it, else its folder: for a job's progress."""
        out = []
        for folder in folders:
            row = self.conn.execute(
                "SELECT named FROM folders WHERE library_id = ? AND folder = ?", (library, folder)
            ).fetchone()
            named = json.loads(row[0]) if row and row[0] else {}
            if row and not named:
                # Just written: its name is worked out again only as a list asks for it.
                named = self.named_one(library, folder) or {}
            out.append(str(named.get("title") or folder.rsplit("/", 1)[-1] or folder))
        return out

    def album(self, library: int, folder: str) -> dict[str, Any] | None:
        found = self.albums(library, only=folder)
        if found:
            return found[0]
        pieces = self.discs(library).get(folder)
        if not pieces:
            return None
        return _of_discs(folder, [d for p in pieces for d in self.albums(library, only=p)])

    def joined(self, library: int) -> list[dict[str, Any]]:
        """albums(), with those made of disc folders joined into one each (0076)."""
        rows = {a["folder"]: a for a in self.albums(library)}
        for folder, pieces in self.discs(library).items():
            if found := [rows.pop(p) for p in pieces if p in rows]:
                rows[folder] = _of_discs(folder, found)
        return list(rows.values())

    def number(self, library: int, folder: str) -> int | None:
        """The album's number, as the log names it (decision 0061): its folder's row,
        which a check keeps while the folder stays where it is."""
        row = self.conn.execute(
            "SELECT rowid FROM folders WHERE library_id = ? AND folder = ?", (library, folder)
        ).fetchone()
        return int(row[0]) if row else None

    def by_number(self, library: int, number: int) -> str | None:
        row = self.conn.execute(
            "SELECT folder FROM folders WHERE library_id = ? AND rowid = ?", (library, number)
        ).fetchone()
        return str(row[0]) if row else None

    def names(self, library: int, folder: str) -> list[str]:
        """What an album is called anywhere, so the log can blank it: its folder and the
        folder's parts, and its files' artists, album and titles."""
        parts = [p for p in folder.split("/") if p]
        found = [folder, *parts, *(q for p in parts for q in p.split(" - "))]
        rows = []
        for one in self.discs(library).get(folder) or [folder]:
            rows += self.conn.execute(
                "SELECT name, tags FROM files WHERE library_id = ? AND folder = ?", (library, one)
            ).fetchall()
        for name, tags in rows:
            found.append(str(name))
            with contextlib.suppress(ValueError, TypeError):
                for key, value in json.loads(tags).items():
                    if key in _NAME_TAGS and isinstance(value, str):
                        found.append(value)
        return found

    def keep_report(self, library: int, job: int, report: dict[str, Any]) -> None:
        """Keep the report, and the 20 before it for comparing."""
        self.conn.execute(
            "INSERT INTO reports (library_id, job_id, created, report) VALUES (?, ?, ?, ?)",
            (library, job, _now(), json.dumps(report)),
        )
        self.conn.execute(
            "DELETE FROM reports WHERE library_id = ? AND id NOT IN"
            " (SELECT id FROM reports WHERE library_id = ? ORDER BY id DESC LIMIT 21)",
            (library, library),
        )
        self.reported(library)

    def reports(self, library: int, count: int = 2) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, created, report FROM reports WHERE library_id = ? ORDER BY id DESC LIMIT ?",
            (library, count),
        ).fetchall()
        return [{"id": rid, "created": created, **json.loads(text)} for rid, created, text in rows]


LIBRARIES_KEY = web.AppKey("libraries", Libraries)


def report_hooks(
    libraries: Libraries,
    plugins: PluginService,
    lengths: Callable[[int], Mapping[str, Mapping[str, float]]] = lambda _library: {},
) -> Hooks:
    """The report unit gets the whole index and the switched-on report_check plugins;
    its report is kept. lengths: how long each album's release says its recordings are."""

    def prepare(job: dict[str, Any], _subject: str) -> dict[str, Any]:
        library = job["params"]["library"]
        meant, albums = lengths(library), libraries.joined(library)
        for album in albums:
            if album["folder"] in meant:
                album["lengths"] = meant[album["folder"]]
        known = libraries.known(library)
        return {"albums": albums, "plugins": plugins.running("report_check"), "known": known}

    def record(job: dict[str, Any], _subject: str, outcome: str, detail: Any) -> Any:
        if outcome != "done":
            return detail
        libraries.keep_report(job["params"]["library"], job["id"], detail)
        return {
            "sections": len(detail["sections"]),
            "findings": sum(len(s["findings"]) for s in detail["sections"]),
        }

    return Hooks(prepare=prepare, record=record, whole=True)


def scan_hooks(libraries: Libraries) -> Hooks:
    """A check first lists the library's folders, in its worker, which gives it its units;
    then each unit reads one folder's new or changed files, which join the index."""

    async def listed(job: dict[str, Any], found: Mapping[str, Listing], said: Any) -> list[str]:
        params = job["params"]
        return await libraries.planned(
            params["library"], found, said["passed"], bool(params.get("emptied"))
        )

    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        library = job["params"]["library"]
        return {
            "known": libraries.indexed(library, folder),
            "stale": sorted(libraries.stale(library, folder)),
        }

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        if outcome != "done":
            return detail
        library, files = job["params"]["library"], detail["files"]
        had = libraries.indexed(library, folder)
        libraries.keep(library, folder, files)
        if new := [f["name"] for f in files if had.get(f["name"]) != (f["size"], f["mtime_ns"])]:
            libraries.noticed(library, folder, new)
        return {
            "read": len(files),
            "unreadable": sum(1 for f in files if "error" in f),
            "wrong": sum(1 for f in files if f.get("wrong") and not f["wrong"].get("plays")),
        }

    async def unlisted(job: dict[str, Any]) -> None:
        await libraries.missing(job["params"]["library"])

    return Hooks(prepare=prepare, record=record, listed=listed, unlisted=unlisted)


def _no_players() -> list[str]:
    return []


def _as_is(library: dict[str, Any]) -> dict[str, Any]:
    return library


@dataclass
class LibraryService:
    libraries: Libraries
    jobs: Jobs
    # The folders mounted into the container, found when the service starts.
    folders: list[Path]
    # The player profiles a library can tick, and what the screens are told about its
    # players: both from the player service (players.py), set when the app is made.
    players: Callable[[], list[str]] = _no_players
    shown: Callable[[dict[str, Any]], dict[str, Any]] = _as_is
    # The library profiles (library_profiles.py, decision 0070), set when the app is made.
    profiles: Any = None
    # Whether folders can be identified: the MusicBrainz plugin is on; set when the app is made.
    identifies: Callable[[], bool] = lambda: True

    def offered(self) -> list[dict[str, Any]]:
        """The mounted folders, and whether each is a library already."""
        libraries = self.libraries.all(counts=False)
        return [
            {
                "path": str(f),
                "writable": os.access(f, os.W_OK),
                "library": library_fault(_real(f), libraries)[0] == "taken",
            }
            for f in self.folders
        ]


UNREAD_TAGS = "Its tags can’t be read from what the curator kept. Check the library again."


def _kept_dict(text: str | None) -> dict[str, Any] | None:
    """What the index kept of a file as a record; None where it can't be read as one."""
    try:
        found = json.loads(text or "")
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def _id_or_none(row: tuple[Any, ...], at: int) -> int | None:
    """A number a library's row holds, or None where it holds none."""
    try:
        return int(row[at]) if row[at] is not None else None
    except IndexError, TypeError, ValueError:
        return None


def _unread_library(row: tuple[Any, ...], counts: bool, _error: Exception) -> dict[str, Any]:
    """A library whose row can't be read: its number and name, empty, and that it couldn't be."""
    library: dict[str, Any] = {
        "id": row[0],
        "name": str(row[1] or ""),
        "folder": str(row[2] or ""),
        "mode": str(row[3] or "inplace"),
        "copy_to": None,
        "players": [],
        "created": row[6] if isinstance(row[6], str) else None,
        "template": None,
        "id3": None,
        "favour": None,
        # Whose folder it is stays known, or the screens would list it as a library of its own.
        "watched_for": _id_or_none(row, 10),
        "every": _id_or_none(row, 11),
        "source_for": _id_or_none(row, 12),
        "loose": "albums",
        "gone": False,
        "empty": False,
        "profile": None,
        "error": LIBRARY_COULDNT,
    }
    if counts:
        library["counts"] = {"albums": 0, "files": 0, "bytes": 0, "stale": 0, "wrong": 0}
    return library


def _unshown_library(library: dict[str, Any], _error: Exception) -> dict[str, Any]:
    """What a library is as the service keeps it, where what the screens add to it failed."""
    return {**library, "error": LIBRARY_COULDNT}


async def list_folders(request: web.Request) -> web.Response:
    return web.json_response({"folders": request.app[SERVICE_KEY].offered()})


async def list_libraries(request: web.Request) -> web.Response:
    service = request.app[SERVICE_KEY]
    every = service.libraries.all()
    # A watched folder's library names the one it is watched for; that one, its watch.
    watches = {
        int(lib["watched_for"]): {
            "folder": lib["folder"],
            "every": lib["every"],
            "library": lib["id"],
            # Its files that can't be opened, which hold their albums up.
            "unopened": service.libraries.refused(lib["id"]),
        }
        for lib in every
        if lib.get("watched_for")
    }
    shown = []
    for lib in every:
        out = alone(
            partial(service.shown, lib),
            partial(_unshown_library, lib),
            log,
            "A library couldn't be shown",
            lib["id"],
        )
        if lib["id"] in watches:
            out["watch"] = watches[lib["id"]]
        shown.append(out)
    return web.json_response({"libraries": shown, "first": service.libraries.first()})


async def add_library(request: web.Request) -> web.Response:
    """A library from a folder inside a mounted one, chosen by browsing (first start, or
    New library; decision 0040). What happens to its files, and where copies go, is the
    library's own (0090). With a profile (0070), how they are written is the profile's;
    without one, a profile is made from the players given, named after the library."""
    service = request.app[SERVICE_KEY]
    body = await read_json(
        request,
        {
            "folder": str,
            "mode": str,
            "copy_to": object,
            "players": list,
            "profile": int,
            "name": str,
            "load": str,
        },
        optional=("players", "profile", "name", "copy_to", "load"),
    )
    # What follows by itself (rc.21 findings): its files read, then its folders identified.
    load = body.get("load")
    if load not in (None, "load", "identify"):
        return refuse("load", UNEXPECTED, 422)
    profile = None
    if "profile" in body:
        if service.profiles is None or (profile := service.profiles.get(body["profile"])) is None:
            return refuse("not found", "that profile no longer exists. Reload the page.", 404)
        body["players"] = profile["players"]
    elif "players" not in body:
        return refuse("players", UNEXPECTED, 422)
    named = body.get("name", "").strip() or None
    if named is not None:
        taken = {str(lib["name"]).casefold() for lib in service.libraries.all(counts=False)}
        if len(named) > 60 or named.casefold() in taken:
            return refuse(
                "name",
                "another library has that name, or it is longer than 60 characters. "
                "Choose another.",
                409,
            )
    found = resolve(body["folder"], service.folders)
    if found is None or not found[0].is_dir():
        return refuse(
            "folder",
            "that folder can’t be used: it must be inside a mounted folder, and no system’s own, "
            "such as a recycle bin.",
            422,
        )
    folder = found[0]
    fault, name = library_fault(folder, service.libraries.all(counts=False))
    if fault:
        return refuse(fault, FOLDER_TAKEN[fault](name), 409, library=name)
    if body["mode"] not in MODES:
        return refuse("mode", UNEXPECTED, 422)
    # A folder mounted read-only can only build a clean copy.
    if body["mode"] != "copy" and not os.access(folder, os.W_OK):
        return refuse(
            "readonly",
            "that folder is mounted read-only, so the library can only build a clean copy.",
            422,
        )
    copy_to, into = None, None
    if body["mode"] != "inplace":
        # 0004: they go to a folder the service may write, outside the library's own.
        target, into, refused = chosen_destination(service, body.get("copy_to"), folder)
        if refused is not None:
            return refused
        copy_to = target
    players = body["players"]
    known = service.players()
    if not players or any(p not in known for p in players) or len(set(players)) != len(players):
        return refuse("players", "choose at least one player that reads the library.", 422)
    if into is not None:
        # Into a library there already, whose profile it follows (0023).
        profile = into["profile"]
    elif profile is None and service.profiles is not None:
        taken_names = [str(lib["name"]) for lib in service.libraries.all(counts=False)]
        made = service.profiles.make(
            service.profiles.free_name(named or library_name(folder, taken_names)),
            players,
        )
        profile = service.profiles.get(made)
    library = service.libraries.add(
        folder, "inplace", None, players, profile["id"] if profile else None, named
    )
    log.info("Library %d added: %s", library, body["mode"], extra={"library": library})
    home = library
    if copy_to is not None:
        # The other folder is the library, and this one is where its albums come from (0092).
        home = service.libraries.bring(
            library, body["mode"], copy_to, int(into["id"]) if into is not None else None
        )
        log.info(
            "Library %d: its albums come from library %d", home, library, extra={"library": home}
        )
    job = None
    if load is not None:
        identify = {"identify": True} if load == "identify" else {}
        for each in dict.fromkeys((home, library)):
            if each == home and into is not None:
                continue  # read already
            found_one = service.libraries.get(each)
            assert found_one is not None
            job = service.jobs.get(queue_check(service, found_one, {"load": True, **identify}))
        if SCHEDULER_KEY in request.app:
            request.app[SCHEDULER_KEY].poke()
    added = service.libraries.get(home)
    return web.json_response(
        {
            "library": service.shown(added) if added else None,
            # The library its folder is, when its albums go into another (0092).
            "source": library if home != library else None,
            "job": job,
            "identifies": load == "identify" and service.identifies(),
        },
        status=201,
    )


def chosen_destination(
    service: LibraryService, asked: Any, folder: Path | None, leave_out: int | None = None
) -> tuple[Path | None, dict[str, Any] | None, web.Response | None]:
    """The folder a library's albums are to go into, as asked for: the folder, the library it
    is or lies in, if one, and why it is refused, if it is. leave_out: a library that is no
    longer one once this is chosen."""
    target = resolve(asked, service.folders) if isinstance(asked, str) else None
    if target is None or not target[0].is_dir():
        fault, there = "own", None
    else:
        others = [lib for lib in service.libraries.all(counts=False) if lib["id"] != leave_out]
        fault, there = destination(target[0], folder, others)
    if fault in ("taken", "holds") and there is not None:
        name = str(there["name"])
        return None, None, refuse(fault, FOLDER_TAKEN[fault](name), 409, library=name)
    if fault or target is None:
        return (
            None,
            None,
            refuse(
                "copy_to",
                "albums can’t go to that folder: it must be one the curator can write, outside "
                "the library’s own. Choose another.",
                422,
            ),
        )
    return target[0], there, None


def queue_check(
    service: LibraryService, library: dict[str, Any], params: Mapping[str, Any] | None = None
) -> int:
    """A check of a library: its folders listed, what is new or changed there read, then the
    health report, in the same library's turn, so it reads the index just made; Jobs shows
    it in the check's group (rc.11 findings). It is queued at once: listing a large library
    takes minutes, and New library waited for it (rc.23 findings)."""
    queue, base = str(library["id"]), {"library": library["id"], "root": library["folder"]}
    inside = service.libraries.nested(library)
    job = service.jobs.add(
        queue,
        "scan",
        [],
        {**base, "listing": True, **({"skip": inside} if inside else {}), **(params or {})},
    )
    if not library.get("source_for"):
        # The health report is of the library, never of the folder its music comes from.
        service.jobs.add(queue, "report", ["report"], {**base, "group": job})
    return job


# Jobs whose end may have changed a library's files, and the outcomes saying they did.
_WROTE = {
    "apply": ("applied",),
    "undo": ("undone", "partly undone"),
    "artist-files": ("written", "removed", "undone"),
    "album-artist": ("written", "removed"),
    "delete-copies": ("deleted", "partly deleted"),
}


def check_after(
    service: LibraryService, soon: Callable[[int], None]
) -> Callable[[Any, dict[str, Any]], None]:
    """Told of each finished job: one that wrote into a library has that library checked
    again, so Home and the health report stay current without a check started by hand
    (decision 0065), and so has the library a copy or a move wrote into. A watched folder
    is looked at by its own watch instead (soon), which waits for albums still arriving."""

    def done(scheduler: Any, job: dict[str, Any]) -> None:
        said = _WROTE.get(job["kind"])
        outcomes = job.get("outcomes") or {}
        # An Undo may have taken later writes back and then left the album as it is.
        if not said or not (any(outcomes.get(k) for k in said) or job.get("also")):
            return
        head = str(job["library"]).split(":")[0]
        library = service.libraries.get(int(head)) if head.isdigit() else None
        if library is None:
            return
        landing = service.libraries.landing(library)
        # A copy leaves the folder it came from as it was.
        mine = [] if library["mode"] == "copy" else [library]
        for each in [*mine, *([landing] if landing["id"] != library["id"] else [])]:
            if each.get("watched_for"):
                soon(int(each["id"]))
            else:
                _check(service, scheduler, each, job["id"])

    return done


def _check(service: LibraryService, scheduler: Any, library: dict[str, Any], after: int) -> None:
    """Check one library after the job that wrote into it, in that job's group, unless a
    check already waits to run there."""
    queue = str(library["id"])
    if any(kind == "scan" and state == "queued" for kind, state in service.jobs.pending(queue)):
        return
    queue_check(service, library, {"group": after})
    scheduler.poke()


async def start_scan(request: web.Request) -> web.Response:
    """Check the library: list it, then read what is new or changed, in its worker."""
    service = request.app[SERVICE_KEY]
    await read_json(request, {})
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    busy = [
        j
        for j in service.jobs.runnable()
        if j["library"] == str(library["id"]) and j["kind"] in ("scan", "report")
    ]
    if busy:
        return refuse(
            "running",
            "a check of this library is already under way. It carries on in Jobs.",
            409,
            job=busy[0]["id"],
        )
    job = queue_check(service, library)
    pending = {j["library"] for j in service.jobs.runnable() if j["kind"] == "scan"}
    for source in service.libraries.sources(library["id"]):
        # The folders its music comes from too, while they are there (0092).
        if str(source["id"]) not in pending and Path(source["folder"]).is_dir():
            queue_check(service, source, {"group": job})
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job)}, status=202)


async def emptied(request: web.Request) -> web.Response:
    """The user says that a library whose last check found nothing really is empty: checked
    once more, and what was known of its albums forgotten if there is still nothing."""
    service = request.app[SERVICE_KEY]
    await read_json(request, {})
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if not library["empty"]:
        return refuse("changed", "a check found its music again. Reload the page.", 409)
    job = queue_check(service, library, {"emptied": True})
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job)}, status=202)


def _listing(report: dict[str, Any]) -> dict[str, Any]:
    """A report with only the albums it lists something about, by what the screens call
    them: every album of a large library made it several times as long."""
    listed = {f["album"] for s in report["sections"] for f in s["findings"]}
    named = {
        folder: {k: album.get(k) for k in ("title", "artist", "files", "formats")}
        for folder, album in report["albums"].items()
        if folder in listed
    }
    return {**report, "albums": named}


async def show_report(request: web.Request) -> web.Response:
    """The latest health report, and the one before it for comparing."""
    service = request.app[SERVICE_KEY]
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)

    def latest() -> dict[str, Any]:
        reports = service.libraries.reports(library["id"])
        now = standing(service.libraries, library["id"], reports[0]) if reports else None
        return {
            "report": _listing(now) if now else None,
            "previous": _listing(_named(reports[1])) if len(reports) > 1 else None,
        }

    return await worked_out(request, latest, lasting=True)


# Each built-in check's name and note as they are now: a report kept from before a rename
# shows them too, without a new check (rc.10 findings).
_NAMED = {c.section: (c.title, c.about) for c in BUILT_IN}


def _named(report: dict[str, Any]) -> dict[str, Any]:
    sections = [
        {**s, "title": _NAMED[s["section"]][0], "about": _NAMED[s["section"]][1]}
        if s.get("source") == "built in" and s["section"] in _NAMED
        else s
        for s in report["sections"]
    ]
    return {**report, "sections": sections}


def standing(libraries: Libraries, library: int, report: dict[str, Any]) -> dict[str, Any]:
    """A report as it stands: its checks as they were, but for the files that don't play, and
    those that play though they are damaged, which are those known of now (decision 0113), as a
    health check finds them after it and they can be put in quarantine; those the user said to
    leave as they are, in a section of their own."""
    report = _named(report)
    album_of = {p: album for album, pieces in libraries.discs(library).items() for p in pieces}
    ignored = libraries.untold(library)
    told: list[dict[str, Any]] = []
    left: list[dict[str, Any]] = []
    flaws: list[dict[str, Any]] = []
    for f in libraries.wrong(library):
        wrong = f["wrong"] or {}
        if wrong.get("plays") and not wrong.get("small"):
            continue
        album = album_of.get(f["folder"], f["folder"])
        disc = "" if album == f["folder"] else f["folder"].rsplit("/", 1)[-1] + "/"
        name = disc + f["name"]
        found = {
            "album": album,
            "file": name,
            "message": f"{name}: {wrong.get('why') or f['error']}",
        }
        if f["name"] in ignored.get(f["folder"], ()):
            left.append(found)
        else:
            (flaws if wrong.get("small") else told).append(found)
    now = {"unreadable": told, "flaws": flaws}
    sections = [{**s, "findings": now.get(s["section"], s["findings"])} for s in report["sections"]]
    if flaws and all(s["section"] != "flaws" for s in sections):
        # A report from before those that play had a section.
        title, about = _NAMED["flaws"]
        section = {"section": "flaws", "title": title, "about": about, "source": "built in"}
        places = (n for n, s in enumerate(sections, 1) if s["section"] == "unreadable")
        at = next(places, len(sections))
        sections.insert(at, {**section, "findings": flaws, "error": None})
    if left:
        sections.append(
            {
                "section": "ignored",
                "title": "Albums with files left as they are",
                "about": "Files that don’t play or are damaged, no longer flagged at your choice. "
                "Identifying and editing skip those that can’t be read.",
                "source": "built in",
                "findings": left,
                "error": None,
            }
        )
    albums = dict(report["albums"])
    for folder in {f["album"] for f in (*told, *left, *flaws)} - albums.keys():
        if (named := libraries.named_one(library, folder)) is not None:
            albums[folder] = named
    outside = _left_out(libraries.passed(library))
    return {**report, "sections": sections, "albums": albums, "outside": outside}


def _kept_there(folder: str) -> str:
    name = folder.rsplit("/", 1)[-1].lower()
    if "snapshot" in name or name == ".zfs":
        return "snapshots"
    return "older versions" if name == ".stversions" else "a recycle bin"


def _left_out(passed: Passed) -> list[dict[str, Any]]:
    """What the last check had to leave out, of which it knows no album: beside the report's
    sections, which are about albums."""
    shut = {**passed.shut, **passed.unsaid}
    told = [
        (
            "shut",
            "Folders that can’t be read",
            "The curator isn’t allowed to open them, or the disk doesn’t give them. What is known "
            "of their albums is kept as it was.",
            [(folder or "The library’s own folder", why) for folder, why in sorted(shut.items())],
        ),
        (
            "illegible",
            "Names that can’t be read",
            "Folders and files whose names were written in an old character set. They are left "
            "out until they are renamed.",
            [(name, "Rename this one") for name in sorted(passed.names)],
        ),
        (
            "bins",
            "Left out",
            f"{len(passed.bins):,} {'folder was' if len(passed.bins) == 1 else 'folders were'} "
            "left out: recycle bins and snapshots.",
            [(name, _kept_there(name)) for name in sorted(passed.bins)],
        ),
    ]
    return [
        {
            "section": section,
            "title": title,
            "about": about,
            "found": [{"name": name, "why": why} for name, why in found],
        }
        for section, title, about, found in told
        if found
    ]


SERVICE_KEY = web.AppKey("library_service", LibraryService)


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/folders", list_folders)
    app.router.add_get("/api/libraries", list_libraries)
    app.router.add_post("/api/libraries", add_library)
    app.router.add_post(r"/api/libraries/{id:\d+}/scan", start_scan)
    app.router.add_post(r"/api/libraries/{id:\d+}/emptied", emptied)
    app.router.add_get(r"/api/libraries/{id:\d+}/report", show_report)
