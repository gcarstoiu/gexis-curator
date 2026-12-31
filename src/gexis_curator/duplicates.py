# SPDX-License-Identifier: GPL-3.0-or-later
"""Releases a library holds more than once, and deleting a copy (decision 0087), the
service's side: which folders are copies of one release, which copy to keep, what the other
would lose, and the plan a worker deletes by (deleting.py).

Copies are folders of one MusicBrainz release holding the same tracks: in Library by the
release their files name, in Identify by the one they are sure of or the user picked. Two
folders with different tracks of a release are its discs (0076), not copies.

The screens send which copy goes, which stays, whether what only the first has moves, and a
mark of what they were shown. The plan is made here, from the disk, and made again before
the job is queued: with another mark nothing is queued. It is kept with the job, so after a
restart only what the user was shown can go.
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
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any

from aiohttp import web

from . import job_names, trail
from .alone import alone
from .answers import worked_out
from .applying import cover_name, dimensions
from .away import away
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .checks import LOSSLESS, TRACKS, disc_of, track_of
from .deleting import (
    GONE,
    MUSIC,
    Refused,
    Survey,
    embedded_front,
    open_folder,
    outcome,
    parts_of,
    sha_in,
    survey,
)
from .hear import CLEARLY, HARDLY
from .jobs import FINDS, MANY, SCHEDULER_KEY, Hooks, Jobs
from .library import Libraries
from .listing import COVER_NAMES, IMAGES, left_out
from .proposals import MatchService
from .undo import UndoStore

log = logging.getLogger(__name__)

KIND = "delete-copies"
# A track stands in for another of its release unless it is shorter by more than this, in
# seconds: a file cut short isn't a copy of the whole one.
SHORTER = 10.0
# Files that say something of their own copy's files only: a rip's log and playlist, the
# lyrics beside a track, sums. They go with the copy and aren't offered to the other.
OWN = frozenset(
    {
        ".accurip", ".cue", ".ffp", ".log", ".lrc", ".m3u", ".m3u8", ".md5", ".nfo", ".pls",
        ".sfv", ".sha1", ".sha256", ".st5", ".wvc",
    }
)  # fmt: skip
# Files a system leaves in folders, and an artist's picture the curator writes beside an album.
JUNK = frozenset({"thumbs.db", "desktop.ini", "folder.db", "albumart.db"})
ARTIST = re.compile(r"artist\.(jpe?g|png|nfo)", re.IGNORECASE)

# Why a copy can't be deleted, or be the one kept, now: the rest of a sentence about it.
BUSY = {
    "edited": "is being written now. Wait for it to finish.",
    "editing": "is being edited now. Wait for it to finish.",
    "applying": "is being written now. Wait for it to finish.",
    "working": "is being looked up now. Wait for it to finish.",
    "job": "is being looked up, analysed or written now. Wait for it to finish.",
    "deleting": "is being deleted already.",
}
COULDNT = "couldn’t be compared with its other copies. Its files are as they were."
STALE = "changed since the last check. Check the library again."
SILENT = "has a track that doesn’t play, found since it was shown. Look at them again."
UNSURE = "has a file that couldn’t be read, found since it was shown. Look at them again."
AGAIN = "changed since it was identified. Identify it again."
OTHERS = "holds music that is on no track of the release. Move it out first."
UNREAD_AUDIO = "holds audio the curator can’t read. Move it out first."
ROOT = "isn’t in a folder of its own."
ODD = "holds something that is neither a file nor a folder."

# Why a library doesn't offer it, as the rest of a sentence.
NOT_OFFERED = {
    "copy": "this library builds a clean copy and never touches its originals.",
    "watched": "a watched folder’s albums move into its library. Copies are deleted there.",
    "readonly": "the library’s folder is read-only for the curator.",
}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except TypeError, ValueError:
        return 0


# What is kept of an album beside its files.
OF_ALBUMS = (
    "sound",
    "lyrics",
    "asked",
    "ignored",
    "folder_hints",
    "kept_copies",
    "damage_marks",
)


def is_silent(f: Mapping[str, Any]) -> bool:
    """Whether a file is known not to play, whether the user left it or not: it stops early, or is
    damaged. Not one with another checksum, which plays; nor one of which that was found before
    it was changed, or that is to be looked at again."""
    wrong = f.get("wrong") or {}
    # One that is clearly heard to be damaged (hear.py) counts as one that doesn't play here.
    plays = wrong.get("plays") and wrong.get("grade", HARDLY) < CLEARLY
    plays = plays or wrong.get("kind") in ("checksum", "disk")
    return bool(wrong and not plays and not wrong.get("unheard") and f.get("looked", True))


def _is_unsure(f: Mapping[str, Any]) -> bool:
    """Whether the disk, or the file's rights, kept it from being read: that says nothing of
    the file, which may be whole."""
    if f.get("error"):
        return "[Errno " in str(f["error"])
    return (f.get("wrong") or {}).get("kind") == "disk"


@dataclass
class Copy:
    """One folder of a release, from the index and what was found for it."""

    folder: str
    place: str
    release: str
    pieces: list[str] = field(default_factory=list)
    # Its tracks: (disc, number) to the recording it names and its length.
    tracks: dict[tuple[int, int], tuple[str, float]] = field(default_factory=dict)
    # The audio files that are the release's; those on no track of it; those not readable.
    files: list[str] = field(default_factory=list)
    others: list[str] = field(default_factory=list)
    broken: list[str] = field(default_factory=list)
    # The release's that are known not to play, by their place on it: not among its tracks.
    silent: dict[tuple[int, int], str] = field(default_factory=dict)
    # Those of which it isn't known, as the disk failed for them.
    unsure: list[str] = field(default_factory=list)
    formats: list[str] = field(default_factory=list)
    lossless: bool = False
    depth: int = 0
    rate: int = 0
    kbps: int = 0
    # Whether its files name the release themselves; else its match does.
    tagged: bool = True
    state: str | None = None
    # How it was identified: sure, or picked by the user, whatever a pair made of it (0075).
    how: str | None = None
    # The match it was identified by was made on other files than it has now.
    changed: bool = False
    about: dict[str, Any] = field(default_factory=dict)
    # Why it can't be told from the others, where the curator couldn't compare it.
    couldnt: str = ""

    @property
    def leaves(self) -> list[str]:
        return [p.rsplit("/", 1)[-1] for p in self.pieces]

    def rank(self) -> tuple[Any, ...]:
        """Which copy to keep: every track first, then lossless, then the higher
        resolution or bit rate; then one in Library already."""
        return (
            len(self.tracks),
            self.lossless,
            (self.depth, self.rate) if self.lossless else (0, 0),
            0 if self.lossless else self.kbps,
            self.place == "library",
        )

    def lacks(self, other: Copy) -> list[tuple[int, int]]:
        """The other copy's tracks this one doesn't have: by their place on the release,
        the recording each names, and one cut short doesn't stand in for a whole one."""
        out = []
        for spot, (recording, length) in other.tracks.items():
            mine = self.tracks.get(spot)
            if (
                mine is None
                or (recording and mine[0] and recording != mine[0])
                or (length and mine[1] and mine[1] < length - SHORTER)
            ):
                out.append(spot)
        return sorted(out)


def suggested(copies: Sequence[Copy]) -> dict[str, str]:
    """The copies to delete, each with the one kept in its place: the best copy is kept,
    and any whose every track a kept copy has can go. Copies are given best first. One with
    files the disk failed for neither goes nor has another go for it."""
    return _stood_in([c for c in copies if not c.unsure])


def _stood_in(copies: Sequence[Copy]) -> dict[str, str]:
    """The copies another could stand in for, as far as their files are known."""
    kept: list[Copy] = []
    out: dict[str, str] = {}
    for copy in copies:
        instead = next((k for k in kept if not k.lacks(copy)), None)
        if instead is None:
            kept.append(copy)
        else:
            out[copy.folder] = instead.folder
    return out


@dataclass
class Release:
    """A release in more than one folder: its copies, best first, and which could go."""

    release: str
    copies: list[Copy]
    delete: dict[str, str]
    total: int
    about: dict[str, Any]
    # The user chose to keep them all (Keep both).
    kept: bool = False
    # Its copies couldn't be compared: nothing of it is suggested, and none can go.
    couldnt: bool = False

    def copy(self, folder: str) -> Copy | None:
        return next((c for c in self.copies if c.folder == folder), None)

    def among(self) -> dict[str, str]:
        """The copies to delete among those shown in one place, Library or Identify, each
        with the one kept there."""
        out: dict[str, str] = {}
        if self.couldnt:
            return out
        for place in ("library", "identify"):
            out.update(suggested([c for c in self.copies if c.place == place]))
        return out

    def beside(self, copy: Copy) -> Copy | None:
        """The copy in Library a folder in Identify is compared with: the best of those one
        of the two could stand in for."""
        if copy.place != "identify":
            return None
        return next(
            (
                c
                for c in self.copies
                if c.place == "library" and not (c.lacks(copy) and copy.lacks(c))
            ),
            None,
        )


def _uncompared(release: str, members: Mapping[str, str], _error: Exception) -> Release:
    """A release whose copies couldn't be compared: each folder is listed, says so, and none
    can be deleted or kept for another."""
    copies = [Copy(f, p, release, couldnt=COULDNT) for f, p in sorted(members.items())]
    about = {"title": copies[0].folder.rsplit("/", 1)[-1]}
    return Release(release, copies, {}, 0, about, couldnt=True)


@dataclass
class Disk:
    """What a copy's folder holds now, beyond what the check read."""

    found: Survey
    stale: bool
    # What isn't music, nor about its own files alone: path to size.
    extras: dict[str, int]
    cover: dict[str, Any] | None
    # Those about its own files alone, which go with it: a rip's log, lyrics beside a track.
    own: list[str] = field(default_factory=list)

    @property
    def bytes(self) -> int:
        return sum(int(f["size"]) for f in self.found.files)


def _free(name: str, taken: set[str]) -> str:
    """A name nothing there has, whatever its capitals: "booklet (2).pdf"."""
    path = PurePosixPath(name)
    new, n = name, 2
    while new.casefold() in taken:
        new = str(path.with_name(f"{path.stem} ({n}){path.suffix}"))
        n += 1
    return new


class KeptCopies:
    """The copies the user chose to keep beside each other, by release and folder
    (schema 27)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def all(self, library: int) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for release, folder in self.conn.execute(
            "SELECT release, folder FROM kept_copies WHERE library_id = ?", (library,)
        ):
            out.setdefault(str(release), set()).add(str(folder))
        return out

    def keep(self, library: int, release: str, folders: Sequence[str]) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO kept_copies (library_id, release, folder, created)"
            " VALUES (?, ?, ?, ?)",
            [(library, release, f, _now()) for f in folders],
        )

    def forget(self, library: int, release: str) -> None:
        self.conn.execute(
            "DELETE FROM kept_copies WHERE library_id = ? AND release = ?", (library, release)
        )


INTERRUPTED = "interrupted"


class Deletions:
    """Each copy asked to be deleted: its plan, how far it got, and what came of it
    (schema 27)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def add(self, job: int, library: int, plans: Sequence[Mapping[str, Any]]) -> None:
        self.conn.executemany(
            "INSERT INTO deletions (job_id, library_id, folder, keep, plan, phase, created)"
            " VALUES (?, ?, ?, ?, ?, '', ?)",
            [(job, library, p["folder"], p["keep"], json.dumps(p), _now()) for p in plans],
        )

    def find(self, job: int, folder: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT id, plan, phase, result FROM deletions WHERE job_id = ? AND folder = ?",
            (job, folder),
        ).fetchone()
        if row is None:
            return None
        return {
            "id": int(row[0]),
            "plan": json.loads(row[1]) if row[1] else None,
            "phase": str(row[2]),
            "result": json.loads(row[3]) if row[3] else None,
        }

    def note(self, update: Mapping[str, Any]) -> None:
        """How far a worker got with one, said before it goes on ('deleting.note')."""
        done = self.conn.execute(
            "UPDATE deletions SET phase = ? WHERE id = ? AND plan IS NOT NULL",
            (str(update["phase"]), int(update["row"])),
        )
        if done.rowcount != 1:
            raise ValueError(f"no deletion {update['row']}")

    def ended(self, row: int, result: Mapping[str, Any]) -> None:
        """What came of one, kept before anything else is, so a stop just then can't lose it."""
        self.conn.execute("UPDATE deletions SET result = ? WHERE id = ?", (json.dumps(result), row))

    def spent(self, row: int, result: Mapping[str, Any]) -> None:
        """All that follows from one is done: its plan goes. The newest 500 are kept."""
        self.conn.execute(
            "UPDATE deletions SET result = ?, plan = NULL WHERE id = ?", (json.dumps(result), row)
        )
        self.conn.execute(
            "DELETE FROM deletions WHERE plan IS NULL AND id <= (SELECT MAX(id) FROM deletions)"
            " - 500"
        )

    def dropped(self, row: int) -> None:
        self.conn.execute("UPDATE deletions SET plan = NULL WHERE id = ?", (row,))

    def abandoned(self) -> list[tuple[int, int, str, int, bool]]:
        """Those not done with whose job runs no more: the job, the library, the folder, the
        row, and whether its turn had come."""
        return self.conn.execute(
            "SELECT d.job_id, d.library_id, d.folder, d.id,"
            " d.phase != '' OR d.result IS NOT NULL FROM deletions d"
            " LEFT JOIN jobs j ON j.id = d.job_id"
            " WHERE d.plan IS NOT NULL"
            " AND COALESCE(j.state, '') NOT IN ('queued', 'running', 'paused')"
        ).fetchall()

    def interrupted(self, library: int) -> list[tuple[int, str]]:
        """The deletes of a library not known to have ended (a folder not there while the
        library's own may be away): the job and the folder."""
        return [
            (int(job), str(folder))
            for job, folder in self.conn.execute(
                "SELECT job_id, folder FROM deletions WHERE library_id = ? AND plan IS NOT NULL"
                " AND json_extract(result, '$.state') = ?",
                (library, INTERRUPTED),
            )
        ]

    def of(self, job: int) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT folder, keep, result FROM deletions WHERE job_id = ? ORDER BY id", (job,)
        ).fetchall()
        out = []
        for folder, keep, kept in rows:
            result = json.loads(kept) if kept else None
            if result:
                result.pop("left", None)
            out.append({"folder": folder, "keep": keep, "result": result})
        return out

    def waiting(self, library: int) -> dict[str, str]:
        """The folders jobs not ended yet are to delete, each with the one it keeps."""
        rows = self.conn.execute(
            "SELECT d.folder, d.keep FROM deletions d JOIN jobs j ON j.id = d.job_id"
            " WHERE d.library_id = ? AND d.result IS NULL"
            " AND j.state IN ('queued', 'running', 'paused')",
            (library,),
        ).fetchall()
        return {str(folder): str(keep) for folder, keep in rows}


@dataclass
class DuplicateService:
    matches: MatchService
    libraries: Libraries
    jobs: Jobs
    undo: UndoStore
    marks: KeptCopies
    deletions: Deletions
    _cache: dict[int, tuple[str, list[Release]]] = field(default_factory=dict)

    # ── Which are copies ─────────────────────────────────────────────────────

    def not_offered(self, library: Mapping[str, Any]) -> str:
        """Why nothing can be deleted in a library, by its name in NOT_OFFERED; or ''."""
        if library.get("watched_for"):
            return "watched"
        if library["mode"] != "inplace":
            return "copy"
        return "" if os.access(library["folder"], os.W_OK) else "readonly"

    def releases(self, library: int) -> list[Release]:
        """Every release in more than one folder, those the user keeps so too. From the
        index and what was found, kept until either changes."""
        conn = self.libraries.conn
        read = conn.execute(
            "SELECT COUNT(*), MAX(read_at) FROM files WHERE library_id = ?", (library,)
        ).fetchone()
        marks = conn.execute(
            "SELECT COUNT(*), MAX(created), MAX(rowid) FROM kept_copies WHERE library_id = ?",
            (library,),
        ).fetchone()
        mark = f"{self.matches.proposals.counts(library)[1]}|{self.libraries.summed(library)}"
        key = f"{mark}|{read}|{marks}"
        kept = self._cache.get(library)
        if kept is None or kept[0] != key:
            kept = (key, self._releases(library))
            self._cache[library] = kept
        return kept[1]

    def _releases(self, library: int) -> list[Release]:
        named: dict[str, set[str]] = {}
        for folder, release in self.libraries.conn.execute(
            "SELECT folder, json_extract(tags, '$.mb_albumid') FROM files WHERE library_id = ?"
            " AND error IS NULL GROUP BY 1, 2",
            (library,),
        ):
            if release:
                named.setdefault(str(folder), set()).add(str(release))
        discs = self.libraries.discs(library)
        places = self.matches.places(library)
        found: dict[str, dict[str, str]] = {}
        for folder, place in places.items():
            if place == "library":
                for piece in discs.get(folder) or [folder]:
                    for release in named.get(piece, ()):
                        found.setdefault(release, {})[folder] = "library"
        briefs = {b["folder"]: b for b in self.matches.proposals.briefs(library)}
        for folder, brief in briefs.items():
            release = self._identified(brief)
            if release and places.get(folder) == "identify":
                found.setdefault(release, {})[folder] = "identify"
        marks = self.marks.all(library)
        out = []
        for release, members in found.items():
            if len(members) < 2:
                continue
            # One release that can't be compared is listed as such, and nothing of it can go.
            some = alone(
                partial(self._compared, library, release, members, briefs, discs, marks),
                partial(_uncompared, release, members),
                log,
                "Copies of a release couldn't be compared",
                library,
                release,
                *members,
            )
            if some is not None:
                out.append(some)
        out.sort(key=lambda r: (str(r.about["title"]).casefold(), r.release))
        return out

    def _compared(
        self,
        library: int,
        release: str,
        members: Mapping[str, str],
        briefs: Mapping[str, Mapping[str, Any]],
        discs: Mapping[str, list[str]],
        marks: Mapping[str, set[str]],
    ) -> Release | None:
        """One release's copies, compared; None where no copy of it is left to show."""
        made = [
            self._copy(library, f, p, release, briefs.get(f), discs) for f, p in members.items()
        ]
        copies = sorted((c for c in made if c is not None), key=lambda c: c.folder.casefold())
        copies.sort(key=lambda c: c.rank(), reverse=True)
        delete, alike = suggested(copies), _stood_in(copies)
        taking = {*delete, *delete.values(), *alike, *alike.values()}
        copies = [c for c in copies if c.folder in taking]
        if not copies:
            return None
        total, about = self._about(copies)
        chosen = marks.get(release, set())
        return Release(release, copies, delete, total, about, {c.folder for c in copies} <= chosen)

    @staticmethod
    def _identified(brief: Mapping[str, Any]) -> str | None:
        """The MusicBrainz release a folder in Identify is sure of, or the user picked; one
        waiting with, or left beside, another copy (0075) too. Not a folder holding two
        albums (0077), nor one with tracks in other folders (0078)."""
        paired = bool((brief.get("detail") or {}).get("pair"))
        if brief["state"] not in ("sure", "picked", "left") and not (
            brief["state"] == "review" and paired
        ):
            return None
        kept = brief.get("brief") or {}
        if kept.get("parts") or kept.get("pulls"):
            return None
        source = (kept.get("chosen") or {}).get("source") or "MusicBrainz"
        release = kept.get("release")
        return str(release) if release and source == "MusicBrainz" else None

    def _copy(
        self,
        library: int,
        folder: str,
        place: str,
        release: str,
        brief: Mapping[str, Any] | None,
        discs: Mapping[str, list[str]],
    ) -> Copy | None:
        album = self.libraries.album(library, folder)
        if album is None:
            return None
        copy = Copy(folder, place, release, list(discs.get(folder) or []))
        copy.state = brief["state"] if brief else None
        copy.how = ((brief or {}).get("detail") or {}).get("pair_was") or copy.state
        spots: dict[str, tuple[int, int]] = {}
        recordings: dict[str, str] = {}
        if place == "identify":
            copy.tagged = False
            full = self.matches.proposals.find(library, folder) or {}
            used: Mapping[str, Any] = next(
                (c for c in full.get("candidates") or [] if c["release"] == release), {}
            )
            for f in used.get("files") or []:
                if f.get("track") is not None:  # one hidden before the first has number 0
                    spots[str(f["file"])] = (_int(f.get("disc")) or 1, _int(f["track"]))
                    recordings[str(f["file"])] = str(f.get("recording") or "")
            seen = (full.get("detail") or {}).get("seen")
            copy.changed = bool(seen) and seen != self.libraries.signature(library, folder)
            copy.about = {k: used.get(k) for k in ("title", "artist", "year", "media", "tracks")}
        else:
            for f in album["files"]:
                tags = f["tags"]
                if tags.get("mb_albumid") == release:
                    at = (disc_of(tags) or 1, track_of(tags))
                    # Without its number, what it is a copy of isn't known; one of a disc may
                    # have number 0, hidden before the first.
                    if not at[1] and (tags.get("track") != 0 or at in spots.values()):
                        return None
                    spots[f["name"]] = at
                    recordings[f["name"]] = str(tags.get("mb_trackid") or "")
        rates, depths, bits, formats = [], [], [], []
        for f in album["files"]:
            if _is_unsure(f) and (f.get("error") or f["name"] in spots):
                copy.unsure.append(f["name"])
            if f.get("error"):
                copy.broken.append(f["name"])
                continue
            spot = spots.get(f["name"])
            if spot is None:
                copy.others.append(f["name"])
                continue
            copy.files.append(f["name"])
            length = float(f.get("length") or 0)
            if is_silent(f):
                copy.silent.setdefault(spot, f["name"])
            elif spot not in copy.tracks or length > copy.tracks[spot][1]:
                copy.tracks[spot] = (recordings.get(f["name"], ""), length)
            extra = f.get("extra") or {}
            formats.append(str(f.get("format") or "").upper())
            rates.append(_int(extra.get("samplerate")))
            depths.append(_int(extra.get("bitdepth")))
            bits.append(_int(extra.get("bitrate")))
        if not copy.files:
            return None
        # A track of which another file plays is there.
        copy.silent = {s: name for s, name in copy.silent.items() if s not in copy.tracks}
        copy.formats = sorted({f for f in formats if f})
        copy.lossless = all(f in LOSSLESS for f in formats)
        copy.depth, copy.rate = min(depths), min(rates)
        copy.kbps = round(sum(bits) / len(bits) / 1000)
        if place == "library":
            first = next(f["tags"] for f in album["files"] if f["name"] == copy.files[0])
            copy.about = {
                "title": first.get("album"),
                "artist": first.get("albumartist") or first.get("artist"),
                "year": first.get("year"),
                "said": {
                    d: max(
                        min(_int(f["tags"].get("tracktotal")), TRACKS)
                        for f in album["files"]
                        if f["name"] in spots and spots[f["name"]][0] == d
                    )
                    for d in {s[0] for s in spots.values()}
                },
            }
        return copy

    @staticmethod
    def _about(copies: Sequence[Copy]) -> tuple[int, dict[str, Any]]:
        """How many tracks the release has, as far as is known, and what it is called."""
        spots = {s for c in copies for s in (*c.tracks, *c.silent)}
        total = max((_int(c.about.get("tracks")) for c in copies), default=0)
        if not total:
            by_disc = {d: max(n for e, n in spots if e == d) for d in {s[0] for s in spots}}
            if len(by_disc) == 1:
                # Of one disc, the files' own total; of several it may be each disc's or all.
                said = max(max((c.about.get("said") or {0: 0}).values()) for c in copies)
                by_disc = {d: max(n, said) for d, n in by_disc.items()}
            total = sum(by_disc.values())
        about: dict[str, Any] = {}
        for key in ("title", "artist", "year", "media"):
            about[key] = next((c.about[key] for c in copies if c.about.get(key)), None)
        about["title"] = about["title"] or copies[0].folder.rsplit("/", 1)[-1]
        return max(total, len(spots)), about

    # ── Whether one can go now ───────────────────────────────────────────────

    def working(self, library: int) -> tuple[set[str], set[str]]:
        """The folders something still works on, and of those, the ones being written: a job
        not ended has them to do. A check only reads; and one of Library's actions holds an
        album only while it is on it (decision 0107), which the delete waits for."""
        reading: set[str] = set()
        writing: set[str] = set()
        queues = [str(library), f"{library}:you", f"{library}:copy"]
        for subject, kinds in self.jobs.pending_subjects(queues).items():
            mine = set(kinds) - {"scan", "report", KIND, *FINDS}
            if mine:
                reading.add(subject)
            if mine & {"apply", "undo", "album-artist"}:
                writing.add(subject)
        return reading, writing

    def why_not(
        self, copy: Copy, reading: set[str], waiting: Mapping[str, str], going: str = ""
    ) -> str:
        """Why a copy can't be deleted now, as the rest of a sentence about it; or ''.
        going: the folder a job is deleting now, which waits for itself."""
        if copy.couldnt:
            return copy.couldnt
        if copy.folder != going and copy.folder in waiting:
            return BUSY["deleting"]
        if copy.state in ("edited", "editing", "applying", "working"):
            return BUSY[str(copy.state)]
        if {copy.folder, *copy.pieces} & reading:
            return BUSY["job"]
        if copy.changed:
            return AGAIN
        try:
            parts_of(copy.folder)
        except Refused:
            return ROOT
        return OTHERS if copy.others else ""

    def not_keepable(self, copy: Copy, writing: set[str], waiting: Mapping[str, str]) -> str:
        """Why another copy can't be deleted in this one's favour now; or ''."""
        if copy.couldnt:
            return copy.couldnt
        if copy.folder in waiting:
            return BUSY["deleting"]
        if copy.state in ("editing", "applying", "working"):
            return BUSY[str(copy.state)]
        if {copy.folder, *copy.pieces} & writing:
            return BUSY["job"]
        return AGAIN if copy.changed else ""

    def kept_in_identify(self, library: int) -> set[str]:
        """The folders in Identify the user keeps beside a copy in Library: no longer to do."""
        if not self.marks.all(library):
            return set()
        return {
            c.folder
            for r in self.releases(library)
            if r.kept and any(c.place == "library" for c in r.copies)
            for c in r.copies
            if c.place == "identify"
        }

    # ── What is on the disk ──────────────────────────────────────────────────

    def disk(self, root: Path, library: int, copy: Copy) -> Disk:
        """A copy's folder as it is now, against what the last check read of it."""
        found = survey(root, copy.folder, copy.leaves)
        now = {f["path"]: (f["size"], f["mtime_ns"]) for f in found.files}
        read = {}
        for piece in copy.pieces or [copy.folder]:
            before = f"{piece.rsplit('/', 1)[-1]}/" if copy.pieces else ""
            read.update(
                {before + n: seen for n, seen in self.libraries.indexed(library, piece).items()}
            )
        stale = {p: now[p] for p in found.audio} != read
        stems = {
            str(PurePosixPath(p).with_suffix("")).casefold() for p in (*found.audio, *found.unread)
        } | {p.casefold() for p in (*found.audio, *found.unread)}
        # A cover the curator can't measure is one more file only this copy may have.
        covers = {p for p in self._covers(copy, found) if self._measured(root / copy.folder / p)}
        extras = {}
        own = []
        for f in found.files:
            path = PurePosixPath(f["path"])
            name, end = path.name, path.suffix.lower()
            if (
                f["link"]
                or not f["size"]
                or end in MUSIC
                or any(left_out(part) for part in path.parts)
                or name.casefold() in JUNK
                or f["path"] in covers
            ):
                continue
            words = end == ".txt" and str(path.with_suffix("")).casefold() in stems
            if end in OWN or ARTIST.fullmatch(name) or words:
                own.append(f["path"])
            else:
                extras[f["path"]] = int(f["size"])
        return Disk(found, stale, extras, self._cover(root, copy, found), sorted(own))

    @staticmethod
    def _measured(path: Path) -> bool:
        with contextlib.suppress(OSError):
            return dimensions(path.read_bytes()) is not None
        return False

    @staticmethod
    def _covers(copy: Copy, found: Survey) -> list[str]:
        """The files named as a cover, beside the music."""
        beside = {"", *copy.leaves}
        return [
            f["path"]
            for f in found.files
            if not f["link"]
            and f["path"].rpartition("/")[0] in beside
            and PurePosixPath(f["path"]).stem.lower() in COVER_NAMES
            and PurePosixPath(f["path"]).suffix.lower() in IMAGES
        ]

    @classmethod
    def _cover(cls, root: Path, copy: Copy, found: Survey) -> dict[str, Any] | None:
        """The largest front cover a copy has, as a file or inside its first track."""
        here = root / copy.folder
        best: dict[str, Any] | None = None
        offered: list[tuple[str | None, str | None]] = [(p, None) for p in cls._covers(copy, found)]
        for path, inside in [*offered, (None, copy.files[0])]:
            data: bytes | None = None
            with contextlib.suppress(OSError):
                data = (here / path).read_bytes() if path else embedded_front(here / str(inside))
            size = dimensions(data) if data else None
            if data and size and (best is None or min(size) > int(best["px"])):
                best = {
                    "px": min(size),
                    "from": path,
                    "inside": inside,
                    "name": cover_name(data),
                    "sha": hashlib.sha256(data).hexdigest(),
                }
        return best

    def lost(self, root: Path, copy: Copy, mine: Disk, other: Copy, theirs: Disk) -> dict[str, Any]:
        """What deleting one copy in another's favour loses: tracks, files the other hasn't
        in any folder or under any name, and a larger cover; and what of it can move."""
        same: dict[int, list[str]] = {}
        for path, size in theirs.extras.items():
            same.setdefault(size, []).append(path)
        only: list[str] = []
        unreadable: list[str] = []
        here = there = -1  # a folder gone meanwhile: nothing can be compared, all counts as lost
        try:
            here = open_folder(root, copy.folder)
            there = open_folder(root, other.folder)
        except OSError:
            for opened in (here, there):
                if opened >= 0:
                    os.close(opened)
            here = there = -1
        try:
            for path, size in mine.extras.items():
                alike = same.get(size) or []
                if alike and here >= 0:
                    try:
                        if sha_in(here, path) in {sha_in(there, p) for p in alike}:
                            continue
                    except OSError:
                        unreadable.append(path)  # no proof it is the same: it counts as different
                only.append(path)
        finally:
            if here >= 0:
                os.close(here)
                os.close(there)
        cover = mine.cover
        larger = bool(cover and cover["px"] > (theirs.cover or {"px": 0})["px"])
        moved = [*only, *([cover["from"]] if larger and cover and cover["from"] else [])]
        sizes = {f["path"]: int(f["size"]) for f in mine.found.files}
        return {
            "tracks": len(other.lacks(copy)),
            "extras": only,
            "unreadable": unreadable,
            "cover": {"px": cover["px"], "kept": (theirs.cover or {}).get("px")}
            if larger and cover
            else None,
            "move": {"files": len(moved), "bytes": sum(sizes[p] for p in moved)},
        }

    # ── The plan ─────────────────────────────────────────────────────────────

    def plan(
        self,
        library: Mapping[str, Any],
        folder: str,
        keep: str,
        move: bool,
        undoable: Collection[str] = (),
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """What deleting one copy in another's favour takes, from the disk as it is now: the
        plan a worker follows, and what the user is shown of it. Refused if it can't be.
        undoable: the copies with something written to them that can still be undone."""
        number, root = int(library["id"]), Path(library["folder"])
        found = next(
            (
                r
                for r in self.releases(number)
                if (r.copy(folder) is not None and r.copy(keep) is not None)
            ),
            None,
        )
        if found is None or folder == keep:
            raise Refused("isn’t one of two copies any more. Look at them again.")
        copy, other = found.copy(folder), found.copy(keep)
        assert copy is not None and other is not None
        reading, writing = self.working(number)
        waiting = self.deletions.waiting(number)
        why = self.why_not(copy, reading, waiting)
        if why:
            raise Refused(why)
        why = self.not_keepable(other, writing, waiting)
        if why:
            raise Refused(f"can’t go yet: the copy kept {why}")
        try:
            mine = self.disk(root, number, copy)
        except Refused as error:
            raise Refused(f"can’t be deleted: {error}") from error
        except FileNotFoundError as error:
            raise Refused(f"can’t be deleted: {GONE}") from error
        try:
            theirs = self.disk(root, number, other)
        except (OSError, Refused) as error:
            raise Refused("can’t go: the copy kept isn’t there any more.") from error
        if mine.stale:
            raise Refused(STALE)
        if theirs.stale:
            raise Refused(f"can’t go yet: the copy kept {STALE}")
        if mine.found.odd:
            raise Refused(ODD)
        if mine.found.unread:
            raise Refused(UNREAD_AUDIO)
        lost = self.lost(root, copy, mine, other, theirs)
        if lost["unreadable"]:
            # Not known to be anywhere else, and not to be moved: never deleted with the copy.
            first = lost["unreadable"][0]
            more = len(lost["unreadable"]) - 1
            raise Refused(
                f"can’t be deleted yet: {first}{f' and {more} more' if more else ''} can’t be"
                f" read, so it isn’t known whether {'it is' if not more else 'they are'} in the"
                " copy kept. This copy can be deleted once"
                f" {'it' if not more else 'they'} can be read."
            )
        moves, cover = self._moves(root, copy, mine, other, theirs, lost) if move else ([], None)
        seen = {f["path"]: f for f in theirs.found.files}
        plan: dict[str, Any] = {
            "folder": folder,
            "keep": keep,
            "release": found.release,
            "tagged": copy.tagged,
            "kept_tagged": other.tagged,
            "pieces": copy.leaves,
            "keep_pieces": other.leaves,
            "keep_place": other.place,
            "files": mine.found.files,
            "dirs": mine.found.dirs,
            "leave": mine.found.leave,
            "locked": mine.found.locked,
            "kept": [
                {
                    "path": name,
                    "size": seen[name]["size"],
                    "mtime_ns": seen[name]["mtime_ns"],
                }
                for name in sorted(other.files)
            ],
            "move": bool(moves or cover),
            "readable": sorted(mine.extras),
            "moves": moves,
            "cover": cover,
            "keep_silent": sorted(other.silent.values()),
            "keep_unsure": other.unsure,
        }
        mark = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
        gone_with = {m["from"] for m in moves} | ({cover["from"]} if cover else set())
        # Those that move and those marked read-only aren't deleted, so aren't counted.
        stays = gone_with | set(mine.found.locked)
        going_files = [f for f in mine.found.files if f["path"] not in stays]
        return plan, {
            "folder": folder,
            "keep": keep,
            "place": copy.place,
            "files": len(going_files),
            "bytes": sum(int(f["size"]) for f in going_files),
            "links": sum(1 for f in going_files if f["link"]),
            "leave": mine.found.leave,
            "locked": mine.found.locked,
            "broken": copy.broken,
            "silent": sorted(copy.silent.values()),
            "unsure": copy.unsure,
            "keep_silent": plan["keep_silent"],
            "keep_unsure": plan["keep_unsure"],
            "own": mine.own,
            "lost": lost,
            "moves": [m["from"] for m in moves],
            "cover": bool(cover),
            "aside": [a["to"] for a in cover["aside"]] if cover else [],
            "written": folder in undoable,
            "mark": mark,
        }

    def _moves(
        self,
        root: Path,
        copy: Copy,
        mine: Disk,
        other: Copy,
        theirs: Disk,
        lost: Mapping[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        """Where each file only this copy has goes in the one kept, under a name nothing
        there has; and its larger cover, the smaller one there kept under another name."""
        held = {f["path"].casefold() for f in theirs.found.files}
        held |= {d.casefold() for d in (*theirs.found.dirs, *theirs.found.leave)}
        folders = {d.casefold() for d in theirs.found.dirs} | {p.casefold() for p in other.leaves}
        here = open_folder(root, copy.folder)
        moves = []
        try:
            for path in lost["extras"]:
                steps = path.split("/")
                if len(steps) > 1 and steps[0] in copy.leaves and steps[0] not in other.leaves:
                    steps = steps[1:]  # a disc folder the copy kept doesn't have
                inside = ["/".join(steps[:n]).casefold() for n in range(1, len(steps))]
                if any(i in held and i not in folders for i in inside):
                    steps = steps[-1:]
                to = _free("/".join(steps), held)
                held.add(to.casefold())
                try:
                    moves.append({"from": path, "to": to, "sha": sha_in(here, path)})
                except OSError as error:
                    raise Refused(f"can’t be deleted yet: {path} can’t be read.") from error
            cover = None
            if lost["cover"] and mine.cover:
                name = str(mine.cover["name"])
                aside = []
                for f in theirs.found.files:
                    at = PurePosixPath(f["path"])
                    if (
                        len(at.parts) == 1
                        and at.stem.lower() == "cover"
                        and at.suffix.lower() in IMAGES
                    ):
                        new = _free(f"{at.stem} (before){at.suffix}", held)
                        held.add(new.casefold())
                        aside.append({"from": f["path"], "to": new})
                cover = {
                    "from": mine.cover["from"],
                    "inside": mine.cover["inside"],
                    "to": name,
                    "sha": mine.cover["sha"],
                    "aside": aside,
                }
        finally:
            os.close(here)
        return moves, cover

    # ── What was written to one, which goes with it ──────────────────────────

    def written(
        self, library: int, folders: Iterable[str]
    ) -> dict[str, list[tuple[int, str, list[str]]]]:
        """For each folder, the writes that can still be undone there, newest first: the job,
        the folder the album was in then, and what was written; by its files' own paths
        (trail.py)."""
        out: dict[str, list[tuple[int, str, list[str]]]] = {}
        for folder, writes in self._writes(library, folders).items():
            out[folder] = []
            for write in writes:
                wrote = write.result.get("wrote") or [write.result.get("what") or "changes"]
                out[folder].append((write.job, write.folder, [str(w) for w in wrote]))
        return out

    def _writes(self, library: int, folders: Iterable[str]) -> dict[str, list[trail.Write]]:
        found = trail.of(self.libraries, self.jobs, self.undo)
        discs, asked = self.libraries.discs(library), list(folders)
        if len(asked) > MANY:
            found.ahead()
        return {f: found.written(library, [f, *discs.get(f, [])]) for f in asked}

    def undoable(self, library: Mapping[str, Any], folders: Collection[str]) -> set[str]:
        """Those of these folders to whose files something was written that can still be undone."""
        return {f for f, writes in self._writes(int(library["id"]), folders).items() if writes}

    def forget(self, library: Mapping[str, Any], folder: str, pieces: Sequence[str]) -> None:
        """Everything the curator kept for a folder whose copy was deleted: its undo records,
        what waited, what was found and asked for, and the user's marks. What it kept for
        any other folder stays, that of another album written in one go with it too."""
        number, conn = int(library["id"]), self.libraries.conn
        for write in self._writes(number, [folder])[folder]:
            if trail.alone(write):
                self.undo.without(write.job, write.library, write.folder)
            conn.executemany("DELETE FROM undo WHERE id = ?", [(r,) for r in write.mine])
        self.undo.untidy = True  # its images go as the job ends
        for name in (folder, *pieces):
            found = self.matches.proposals.find(number, name)
            if found:
                self.matches.proposals.forget(found["id"])
            for table in OF_ALBUMS:
                conn.execute(
                    f"DELETE FROM {table} WHERE library_id = ? AND folder = ?",  # noqa: S608
                    (number, name),
                )
        self.libraries.touched(number)

    def told(self, library: int) -> None:
        """The marks changed: who counts what is to do counts again, and the screens too."""
        self.matches.proposals.touched(library)


DUPLICATES_KEY = web.AppKey("duplicates", DuplicateService)


# ── The job ──────────────────────────────────────────────────────────────────


def _files(n: int) -> str:
    return f"{n} {'file' if n == 1 else 'files'}"


def delete_hooks(service: DuplicateService) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        """The plan the user confirmed, if what the curator knows still allows it; what is
        on the disk is the worker's to look at, just before."""
        number = int(job["params"]["library"])
        library = service.libraries.found(number)
        row = service.deletions.find(job["id"], folder)
        if row is not None and row["result"] is not None:
            # The service stopped after it ended, before the job said so.
            return {"came": row["result"]}
        if library is None or row is None or row["plan"] is None:
            return {"refused": "its plan isn’t there any more, so nothing was deleted."}
        plan = row["plan"]
        out = {"root": library["folder"], "row": row["id"], "phase": row["phase"], "plan": plan}
        why = _still(service, library, plan)
        return {**out, "refused": why} if why else out

    def record(job: dict[str, Any], folder: str, came: str, detail: Any) -> Any:
        number = int(job["params"]["library"])
        library = service.libraries.found(number)
        row = service.deletions.find(job["id"], folder)
        if library is None or row is None:
            return detail
        plan = row["plan"]
        told = row["result"]
        if told is not None and told.get("state") == INTERRUPTED:
            told = None  # not known then; looked at again now
        stopped = told is None and (came != "done" or not isinstance(detail, dict))
        if told is not None:
            detail = told
        elif stopped:
            # The worker itself ended: what became of the copy is on the disk.
            if plan is not None and row["phase"] == "deleting":
                detail = outcome(Path(library["folder"]), plan, {}, "the curator’s worker stopped.")
            else:
                detail = {
                    "state": "refused",
                    "reason": "the curator’s worker stopped before anything was deleted."
                    + (
                        " Files it had copied into the folder kept may still be there."
                        if row["phase"] == "moving"
                        else ""
                    ),
                }
        detail = dict(detail)
        unproven = (
            detail.get("state") == "deleted"
            and detail.get("gone")
            and plan is not None
            and not _proves_gone(service, library, plan)
        )
        if unproven:
            # Not there is no proof of deleted while the library's own folder may be away. Its
            # plan stays: the start of the service looks at it again.
            said = (
                "the library’s folder wasn’t all there to look at, so it isn’t known whether"
                " the copy was deleted. Is its disk or share connected? Nothing was forgotten;"
                " the curator looks at it again once the library is back."
            )
            service.deletions.ended(row["id"], {"state": INTERRUPTED, "reason": said})
            return f"Interrupted: {said}"
        # Whether the copy kept still waits in Identify.
        detail.setdefault("waits", bool(plan) and plan["keep_place"] == "identify")
        service.deletions.ended(row["id"], detail)
        left = detail.pop("left", {})
        if detail["state"] != "refused" and plan is not None:
            pieces = [f"{folder}/{p}" for p in plan["pieces"]]
            service.forget(library, folder, pieces)
            for name in pieces or [folder]:
                files = left.get(name.rsplit("/", 1)[-1] if pieces else "") or []
                service.libraries.left(number, name, files)
        service.deletions.spent(row["id"], detail)
        gone, stays = int(detail.get("deleted") or 0), len(detail.get("stays") or [])
        if stopped:
            return f"{detail['reason']} {_files(gone)} deleted, {stays} left."
        if stays and not detail["reason"]:
            detail["reason"] = f"{_files(stays)} couldn’t be deleted"
        keep = ("state", "deleted", "bytes", "gone", "reason")
        return {**{k: detail.get(k) for k in keep}, "stays": stays}

    return Hooks(prepare=prepare, record=record, once=True)


def _proves_gone(
    service: DuplicateService, library: Mapping[str, Any], plan: Mapping[str, Any]
) -> bool:
    """Whether a copy's folder not being there is the copy deleted: the library's own folder is
    there, and holds what the index says of other folders: at least half of a sample of them
    (one the user renamed or removed since the last check mustn't make every delete unknown).
    Where this was the library's only album, there is nothing of the index to hold: the folder
    is a mounted disk of its own (another device than the one it is in), or the folder this
    copy was in is there; otherwise it isn't known."""
    root = Path(library["folder"])
    others = [
        f
        for f in service.libraries.folders(int(library["id"]))
        if f != plan["folder"] and not f.startswith(f"{plan['folder']}/")
    ]
    if away(root, bool(others)) is not None:
        return False
    if not others:
        parent = str(plan["folder"]).rpartition("/")[0]
        try:
            mounted = root.stat().st_dev != root.parent.stat().st_dev
        except OSError:
            return False
        return mounted or bool(parent and (root / parent).is_dir())
    sample = others[:: max(1, len(others) // 40)][:40]
    return 2 * sum((root / f).is_dir() for f in sample) >= len(sample)


def _still(service: DuplicateService, library: Mapping[str, Any], plan: Mapping[str, Any]) -> str:
    """Why a copy can't be deleted after all, by what the curator knows just before."""
    number = int(library["id"])
    reason = service.not_offered(library)
    if reason:
        return NOT_OFFERED[reason]
    found = next((r for r in service.releases(number) if r.release == plan["release"]), None)
    copy = found.copy(plan["folder"]) if found else None
    other = found.copy(plan["keep"]) if found else None
    if copy is None or other is None:
        return "the two aren’t copies of one release any more."
    reading, writing = service.working(number)
    waiting = service.deletions.waiting(number)
    why = service.why_not(copy, reading, waiting, going=copy.folder)
    if why:
        return f"this copy {why}"
    why = service.not_keepable(other, writing, waiting)
    if not why and set(other.silent.values()) - set(plan.get("keep_silent", other.silent.values())):
        why = SILENT
    if not why and set(other.unsure) - set(plan.get("keep_unsure", other.unsure)):
        why = UNSURE
    return f"the copy kept {why}" if why else ""


def only(told: Callable[[Any, dict[str, Any]], None]) -> Callable[[Any, dict[str, Any]], None]:
    """The same, told of a delete alone: cancelled, it may have deleted some copies."""

    def stopped(scheduler: Any, job: dict[str, Any]) -> None:
        if job["kind"] == KIND:
            told(scheduler, job)

    return stopped


def recover(service: DuplicateService) -> None:
    """As the service starts: a copy a cancelled job was on when it stopped is told as it is
    on the disk, and the plans of those whose turn never came go. Nothing is deleted."""
    hooks = delete_hooks(service)
    libraries = set()
    for job, library, folder, row, begun in service.deletions.abandoned():
        if begun and hooks.record:
            of = {"id": job, "params": {"library": library}}
            hooks.record(of, folder, "failed", "The worker stopped.")
            libraries.add(library)
        else:
            service.deletions.dropped(row)
    for library in libraries:
        service.matches.pairs(library)
        service.told(library)


def again(service: DuplicateService, queue: str) -> None:
    """After a library's check: deletes that were not known to have ended, as its folder wasn't
    all there, are looked at again."""
    try:
        number = int(queue.split(":")[0])
    except ValueError:
        return
    hooks = delete_hooks(service)
    found = service.deletions.interrupted(number)
    for job, folder in found:
        if hooks.record:
            hooks.record({"id": job, "params": {"library": number}}, folder, "failed", "")
    if found:
        service.matches.pairs(number)
        service.told(number)


def copies_deleted(service: DuplicateService) -> Callable[[Any, dict[str, Any]], None]:
    """Told of each finished job: once copies were deleted, those left of a pair in
    Identify wait there as they did before it (decision 0075)."""

    def finished(_scheduler: Any, job: dict[str, Any]) -> None:
        if job["kind"] == "scan":
            again(service, str(job["library"]))
        if job["kind"] == KIND:
            service.matches.pairs(int(job["params"]["library"]))
            service.told(int(job["params"]["library"]))

    return finished


# ── What the screens ask ─────────────────────────────────────────────────────


def _library(request: web.Request) -> tuple[DuplicateService, dict[str, Any] | None]:
    service = request.app[DUPLICATES_KEY]
    return service, service.libraries.found(int(request.match_info["id"]))


def _shown(service: DuplicateService, library: Mapping[str, Any], detail: bool) -> dict[str, Any]:
    number, root = int(library["id"]), Path(library["folder"])
    reason = service.not_offered(library)
    if reason:
        why = NOT_OFFERED[reason]
        return {"offered": False, "reason": reason, "why": why, "releases": [], "kept": []}
    found = service.releases(number)
    reading, writing = service.working(number)
    waiting = service.deletions.waiting(number)
    open_ones = [r for r in found if not r.kept]
    history = (
        service.written(number, [c.folder for r in open_ones for c in r.copies]) if detail else {}
    )
    pairs = {b["folder"]: b for b in service.matches.proposals.briefs(number)} if detail else {}

    def shown_release(r: Release) -> dict[str, Any]:
        disks: dict[str, Disk | None] = {}
        for c in r.copies if detail else ():
            try:
                if c.couldnt:
                    raise Refused(c.couldnt)
                disks[c.folder] = service.disk(root, number, c)
            except OSError, Refused:
                disks[c.folder] = None
        copies = []
        among = r.among()
        for c in r.copies:
            beside = r.beside(c)
            why = service.why_not(c, reading, waiting)
            keepable = service.not_keepable(c, writing, waiting)
            one: dict[str, Any] = {
                "folder": c.folder,
                "place": c.place,
                # Which could go, and the one kept for it: of all, and of those in one place.
                "instead": r.delete.get(c.folder),
                "among": among.get(c.folder),
                "beside": beside.folder if beside else None,
                "formats": c.formats,
                "lossless": c.lossless,
                "depth": c.depth,
                "rate": c.rate,
                "kbps": c.kbps,
                "tracks": len(c.tracks),
                "missing": _missing(r, c),
                "silent": sorted(c.silent.values()),
                "unsure": c.unsure,
                "how": c.how if c.place == "identify" else None,
                # Whether it couldn't be compared with the others: it is listed, and can't go.
                "couldnt": bool(c.couldnt),
            }
            if detail:
                disk = disks.get(c.folder)
                if disk is None or disk.stale:
                    why, keepable = why or STALE, keepable or STALE
                elif disk.found.unread or disk.found.odd:
                    why = why or (UNREAD_AUDIO if disk.found.unread else ODD)
                one["disk"] = (
                    {
                        "files": len(disk.found.files),
                        "bytes": disk.bytes,
                        "cover": (disk.cover or {}).get("px"),
                        "extras": sorted(disk.extras),
                        "own": disk.own,
                    }
                    if disk
                    else None
                )
                one["wrote"] = _wrote(history.get(c.folder) or [])
                one["against"] = {
                    o.folder: service.lost(root, c, disk, o, theirs)
                    for o in r.copies
                    if o is not c and disk and (theirs := disks.get(o.folder)) is not None
                }
                pair = (pairs.get(c.folder) or {}).get("detail", {}).get("pair") or {}
                one["pair"] = {"how": pair.get("how"), "best": bool(pair.get("best"))}
                one["to"] = ((pairs.get(c.folder) or {}).get("brief") or {}).get("to") or []
            copies.append({**one, "why": why, "unkeepable": keepable})
        return {"release": r.release, **r.about, "tracks": r.total, "copies": copies}

    def unshown(r: Release) -> Callable[[Exception], dict[str, Any]]:
        """Its folders are listed, and none can go."""

        def stand(_: Exception) -> dict[str, Any]:
            copies: list[dict[str, Any]] = [
                {
                    "folder": c.folder,
                    "place": c.place,
                    "instead": None,
                    "among": None,
                    "beside": None,
                    "formats": [],
                    "lossless": False,
                    "depth": 0,
                    "rate": 0,
                    "kbps": 0,
                    "tracks": 0,
                    "missing": [],
                    "silent": [],
                    "unsure": [],
                    "how": None,
                    "couldnt": True,
                    "why": COULDNT,
                    "unkeepable": COULDNT,
                }
                for c in r.copies
            ]
            return {"release": r.release, **r.about, "tracks": r.total, "copies": copies}

        return stand

    releases = [
        alone(
            partial(shown_release, r),
            unshown(r),
            log,
            "Copies couldn't be shown",
            number,
            r.release,
            *(c.folder for c in r.copies),
        )
        for r in open_ones
    ]

    kept = [
        {"release": r.release, "title": r.about["title"], "folders": [c.folder for c in r.copies]}
        for r in found
        if r.kept
    ]
    return {"offered": True, "reason": "", "why": "", "releases": releases, "kept": kept}


def _missing(release: Release, copy: Copy) -> list[list[int]]:
    """The tracks a copy hasn't, as far as the release's are known: [disc, number]. Those that
    don't play are there, and named (silent)."""
    spots = {s for c in release.copies for s in (*c.tracks, *c.silent)}
    if len({d for d, _ in spots}) == 1:
        disc = next(iter(spots))[0]
        first = 0 if (disc, 0) in spots else 1  # a track hidden before the first
        spots |= {(disc, n) for n in range(first, first + release.total)}
    return [list(s) for s in sorted(spots - set(copy.tracks) - set(copy.silent))]


def _wrote(history: Sequence[tuple[int, str, list[str]]]) -> list[str]:
    return sorted({w for _, _, wrote in history for w in wrote})


async def show_duplicates(request: web.Request) -> web.Response:
    """The library's releases in more than one folder; with ?detail=1, what each copy's
    folder holds and what deleting it would lose, read from the disk."""
    service, library = _library(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    detail = request.query.get("detail") == "1"
    return await worked_out(request, lambda: _shown(service, library, detail))


async def keep_copies(request: web.Request) -> web.Response:
    """Keep both: these copies aren't listed again, until a check finds another; or, off,
    they are."""
    service, library = _library(request)
    body = await read_json(request, {"release": str, "on": bool})
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    number = int(library["id"])
    found = next((r for r in service.releases(number) if r.release == body["release"]), None)
    if found is None:
        return refuse(
            "changed", "those copies aren’t there as they were shown. Look at them again.", 409
        )
    if body["on"]:
        service.marks.keep(number, found.release, [c.folder for c in found.copies])
    else:
        service.marks.forget(number, found.release)
    service.told(number)
    return web.json_response({"copies": len(found.copies)})


class _Bad(Exception):
    """What the screen sent isn't a list of copies."""


def _items(body: Mapping[str, Any], marked: bool) -> list[dict[str, Any]]:
    shape: dict[str, type] = {"folder": str, "keep": str, "move": bool}
    if marked:
        shape["mark"] = str
    items = body["items"]
    if not items or len(items) > 5000:
        raise _Bad
    for item in items:
        if not isinstance(item, dict) or set(item) != set(shape):
            raise _Bad
        if any(not isinstance(item[k], kind) for k, kind in shape.items()):
            raise _Bad
    going = [i["folder"] for i in items]
    if len(set(going)) != len(going) or set(going) & {i["keep"] for i in items}:
        # Each copy once, and none kept that another item deletes.
        raise _Bad
    return [dict(i) for i in items]


def _plan_of(
    service: DuplicateService,
    library: Mapping[str, Any],
    item: Mapping[str, Any],
    undoable: Collection[str],
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """One copy's plan and what is shown of it, or why there is none."""
    try:
        return service.plan(library, item["folder"], item["keep"], item["move"], undoable)
    except (Refused, OSError) as error:
        why = str(error) if isinstance(error, Refused) else "can’t be read from the disk now."
        return None, {"folder": item["folder"], "keep": item["keep"], "why": why}


def _not_planned(
    item: Mapping[str, Any], _error: Exception
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """A copy whose plan failed for its own reasons: it isn't deleted, and says so."""
    return None, {"folder": item["folder"], "keep": item["keep"], "why": COULDNT}


def _planned(
    service: DuplicateService, library: Mapping[str, Any], items: Sequence[Mapping[str, Any]]
) -> list[tuple[dict[str, Any] | None, dict[str, Any]]]:
    """Each copy's plan and what is shown of it, or why there is none."""
    undoable = service.undoable(library, [str(item["folder"]) for item in items])
    out: list[tuple[dict[str, Any] | None, dict[str, Any]]] = []
    for item in items:
        out.append(
            alone(
                partial(_plan_of, service, library, item, undoable),
                partial(_not_planned, item),
                log,
                "A copy couldn't be planned",
                item["folder"],
            )
        )
    return out


async def plan_deletion(request: web.Request) -> web.Response:
    """What deleting these copies takes, said before the user confirms: nothing is touched."""
    service, library = _library(request)
    body = await read_json(request, {"items": list})
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    reason = service.not_offered(library)
    if reason:
        return refuse(reason, NOT_OFFERED[reason], 409)
    try:
        items = _items(body, marked=False)
    except _Bad:
        return refuse("items", UNEXPECTED, 422)
    plans = await asyncio.to_thread(_planned, service, library, items)
    return web.json_response({"items": [shown for _, shown in plans]})


async def delete_copies(request: web.Request) -> web.Response:
    """Delete these copies from disk: only with the user's confirmation, and only if each is
    still exactly as it was shown."""
    service, library = _library(request)
    body = await read_json(request, {"items": list, "confirmed": bool})
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if body["confirmed"] is not True:
        return refuse(
            "unconfirmed",
            "the box that says you understand wasn’t ticked, so nothing was deleted.",
            422,
        )
    reason = service.not_offered(library)
    if reason:
        return refuse(reason, NOT_OFFERED[reason], 409)
    try:
        items = _items(body, marked=True)
    except _Bad:
        return refuse("items", UNEXPECTED, 422)
    plans = await asyncio.to_thread(_planned, service, library, items)
    changed = sum(
        1
        for item, (plan, shown) in zip(items, plans, strict=True)
        if plan is None or shown.get("mark") != item["mark"]
    )
    if changed:
        what = "a copy" if changed == 1 else f"{changed} copies"
        return refuse(
            "changed",
            f"{what} changed since you were shown {'it' if changed == 1 else 'them'}, so "
            "nothing was deleted. Look at them again.",
            409,
            items=[shown for _, shown in plans],
        )
    number = int(library["id"])
    # Nothing between here and the job being queued lets another request in.
    waiting = service.deletions.waiting(number)
    if any(i["folder"] in waiting or i["keep"] in waiting for i in items):
        return refuse(
            "running", "one of these copies is being deleted already. It carries on in Jobs.", 409
        )
    job = service.jobs.add(
        str(number),
        KIND,
        [i["folder"] for i in items],
        {"library": number, "albums": len(items)},
    )
    service.deletions.add(job, number, [plan for plan, _ in plans if plan is not None])
    asked = service.jobs.get(job)
    name = job_names.said(asked["name"]) if asked else "delete copies"
    log.info("Job %d confirmed: %s", job, name, extra={"job": job, "library": number})
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": asked}, status=202)


async def deleted_copies(request: web.Request) -> web.Response:
    """What came of a delete job, copy by copy: what went, what moved, and what stays and
    why."""
    service, library = _library(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    number = int(request.match_info["job"])
    job = service.jobs.get(number)
    if job is None or job["kind"] != KIND or job["params"].get("library") != library["id"]:
        return refuse("not found", "that job isn’t there any more. Reload the page.", 404)
    # Cancelled, it still finishes the copy it is on.
    ended = (
        job["state"] not in ("queued", "running", "paused")
        and number not in request.app[SCHEDULER_KEY].current
    )
    return web.json_response(
        {"ended": ended, "state": job["state"], "copies": service.deletions.of(number)}
    )


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/duplicates", show_duplicates)
    app.router.add_post(r"/api/libraries/{id:\d+}/duplicates/keep", keep_copies)
    app.router.add_post(r"/api/libraries/{id:\d+}/duplicates/plan", plan_deletion)
    app.router.add_post(r"/api/libraries/{id:\d+}/duplicates/delete", delete_copies)
    app.router.add_get(r"/api/libraries/{id:\d+}/duplicates/deleted/{job:\d+}", deleted_copies)
