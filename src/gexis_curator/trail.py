# SPDX-License-Identifier: GPL-3.0-or-later
"""Which writes an album's files went through, by the files' own paths in the undo records.

An album was known by its folder's name: two albums taken out of one folder, a track of one
that lies in another's folder, and an album put where another was before were each mistaken
for something else, and an Undo in the wrong order lost old tags (the review of release
candidate 31). A write is an album's when it wrote to a file that is, or came to be, one of
its own; or when it was a write to the album's folder, while the album was in it, as a new
cover is.

The same path may have been one file's after another's: a file that came to it has it until
it goes on, and then the one from before may have it again, once what took that away was
undone. A few files' records are looked up one by one, each in an index, so that it takes a
moment however much was ever written.

All of it is read as it was at one moment (db.at_once): an album is written to while its page
is open. And no record is followed twice, whatever the records say.

A folder beside the tracks, as of scans, goes along whole, by one record: what lies in it,
such as a cue sheet with a record of its own, is followed through that (_through)."""

from __future__ import annotations

import os
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from heapq import heappop, heappush
from typing import Any

from .db import at_once
from .jobs import Jobs
from .library import Libraries
from .listing import AUDIO
from .undo import FIRST, LAST, UndoStore

# The records that say where a file went; a new cover or lyrics file says only where it is.
_CARRY = frozenset({"tags", "move", "copy"})
_ALL = 1 << 62  # after any record
_ROW = (
    f"SELECT id, job_id, library_id, folder, action, {FIRST}, {LAST}, path_before IS NULL,"  # noqa: S608
    # Not by the state's index: each of these is found by its file, or its album.
    " state = 'kept' FROM undo WHERE +state IN ('kept', 'written') AND action != 'folder' AND "
)

Home = tuple[int, str]  # a library, and an album's folder in it


@dataclass(frozen=True)
class Row:
    id: int
    job: int
    library: int
    folder: str
    action: str
    first: str  # where the file was
    last: str  # and is since
    made: bool  # there was none before
    open: bool = False  # whether its change may be half made
    whole: bool = False  # of a folder that went whole, as it is for one file in it

    def through(self, path: str, coming: bool = False) -> Row:
        """The move of a folder, as one of a file in it that has this path before it, or, if
        it is coming, since."""
        inside = path[len(self.last if coming else self.first) :]
        first, last = f"{self.first}{inside}", f"{self.last}{inside}"
        return replace(self, first=first, last=last, whole=True)

    @property
    def write(self) -> tuple[int, str]:
        return self.job, self.folder

    @cached_property  # asked of each row many times over, where thousands of albums are
    def carries(self) -> bool:
        """Whether it says where a music file went."""
        return self.action in _CARRY and os.path.splitext(self.last)[1].lower() in AUDIO

    @cached_property
    def moves(self) -> bool:
        return self.made or os.path.dirname(self.first) != os.path.dirname(self.last)


@dataclass
class Write:
    """What one job wrote to one album folder, as far as it can still be undone."""

    job: int
    library: int
    folder: str
    rows: list[Row]
    result: Mapping[str, Any]
    # Of these, the ones about the album asked for, or about the files that were followed:
    # another's may be among them, where a folder was taken apart.
    mine: set[int] = field(default_factory=set)
    # Whether it was written to the album by its folder, rather than to one of its files alone.
    own: bool = True

    @property
    def began(self) -> int:
        """Its first record; not one handed on to it since, as an artist's picture is."""
        return next((r.id for r in self.rows if r.carries), self.rows[0].id)

    @property
    def copies(self) -> bool:
        # Not one that has a copied picture of the artist's to take away, handed on to it.
        copied = any(r.action == "copy" and r.carries for r in self.rows)
        return self.result.get("mode") == "copy" or copied

    @property
    def stays(self) -> bool:
        """Whether the folder it was asked for stays that album's: the original of a copy, a
        folder of loose tracks, one that a file of was put in quarantine; or one the album was
        only to leave, as the write failed or was cut off half way."""
        other = self.result.get("loose") or self.result.get("quarantine")
        return bool(self.copies or other or self.result.get("state") != "applied")

    @property
    def renames(self) -> bool:
        """Whether it gave its album another folder, by what it came to: its records say so no
        more while it is being undone (UndoStore.came)."""
        to = self.result.get("to")
        return self.result.get("mode") == "inplace" and to not in (None, self.folder)

    @property
    def several(self) -> bool:
        """Whether it took several albums out of its folder, or may have."""
        return any(self.result.get(k) for k in ("loose", "split", "groups"))


@dataclass
class After:
    """What became of an album since a job wrote to it: what was written to it, in order;
    where its files are, and the folders they are in."""

    writes: list[Write] = field(default_factory=list)
    files: dict[str, Row] = field(default_factory=dict)
    homes: set[Home] = field(default_factory=set)
    half: bool = False  # whether any change, the job's own or a later one, is half made
    begun: bool = False  # whether the job's own is
    # Whether another album had its old folder since, and left it: taken back there from under
    # what came later, it would seem to have been in it all the while, and the records of the
    # two couldn't be told apart.
    crossed: bool = False


@dataclass(frozen=True)
class Part:
    """One album of a write that several albums came from, to be undone alone: its folder; the
    records to take back with it; and of these, the records of its own files."""

    home: Home
    records: frozenset[int]
    own: frozenset[int]


@dataclass
class _Place:
    """The files that had one path, one after another: what was written next to each, and
    before; and the last of the one that has it now."""

    next: dict[int, Row] = field(default_factory=dict)
    prev: dict[int, Row] = field(default_factory=dict)
    now: Row | None = None


def _inside(folder: str, of: str) -> bool:
    return folder == of or not of or folder.startswith(f"{of}/")


class Trail:
    """What the records say, as they are when it is made. roots: each library's folder;
    result: what a job's album came to."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        roots: Mapping[int, str],
        result: Callable[[int, str], Any],
    ) -> None:
        self.conn = conn
        self.roots = {n: "" if root == "/" else root.rstrip("/") for n, root in roots.items()}
        self.result = result
        # The records of each file, album and write asked for, in order.
        self._first: dict[str, list[Row]] = {}
        self._last: dict[str, list[Row]] = {}
        self._home: dict[Home, list[Row]] = {}
        self._job: dict[tuple[int, str], list[Row]] = {}
        self._came: dict[tuple[int, str], Mapping[str, Any]] = {}
        self._places: dict[str, _Place] = {}
        self._ends: dict[tuple[int, str], tuple[int, int]] = {}
        self._all = False
        # Whether a later write that took several albums out of a folder is one to these files only
        # where it took one of them, whoever's folder it was: so that, of such a write, only the
        # albums asked about need to go.
        self.parts = False

    def ahead(self) -> None:
        """All of them read at once, where thousands of albums are asked for."""
        first, last = defaultdict(list), defaultdict(list)
        home, job = defaultdict(list), defaultdict(list)
        for row in self._rows("id > 0 ORDER BY id", ()):
            first[row.first].append(row)
            last[row.last].append(row)
            home[(row.library, row.folder)].append(row)
            job[(row.job, row.folder)].append(row)
        self._first, self._last, self._home, self._job = first, last, home, job
        self._all = True

    def _rows(self, where: str, given: Sequence[Any]) -> list[Row]:
        return [Row(*row) for row in self.conn.execute(_ROW + where, given)]

    def _kept[K](self, kept: dict[K, list[Row]], key: K, where: str, *given: Any) -> list[Row]:
        if key not in kept and not self._all:
            kept[key] = self._rows(f"{where} ORDER BY id", given)
        return kept.get(key) or []

    def _from(self, path: str) -> list[Row]:
        return self._kept(self._first, path, f"{FIRST} = ?", path)

    def _to(self, path: str) -> list[Row]:
        return self._kept(self._last, path, f"{LAST} = ?", path)

    def _at(self, path: str) -> _Place:
        """Which files had a path, by the records that say so, in the order they were kept."""
        if (known := self._places.get(path)) is not None:
            return known
        out = self._places[path] = _Place()
        given = [*self._from(path), *self._to(path)]
        for folder in _above(path) if _goes_whole(path) else ():
            # Its records, where one took the folder along with all that was in it.
            given += [r.through(path) for r in self._from(folder) if r.action == "move"]
            given += [r.through(path, True) for r in self._to(folder) if r.action == "move"]
        rows = {r.id: r for r in given if not (r.whole and r.first == r.last)}
        began: dict[tuple[int, str], int] = {}
        for row in rows.values():
            began[row.write] = min(row.id, began.get(row.write, row.id))
        # One write may give a file the name another of its files had: that one goes first.
        ordered = sorted(rows.values(), key=lambda r: (began[r.write], r.last == path, r.id))
        there: list[Row] = []  # the last of each file that came to the path and hasn't left
        for row in ordered:
            top = there[-1] if there else None
            comes = row.last == path and (row.made or row.first != path)
            if top is not None and comes and row.made and top.action not in _CARRY:
                comes = False  # a cover made anew where one was
            if comes or top is None:
                if row.last == path:
                    there.append(row)
                continue
            out.next[top.id], out.prev[row.id] = row, top
            there.pop()
            if row.last == path:
                there.append(row)
        out.now = there[-1] if there else None
        return out

    def _of(self, home: Home) -> list[Row]:
        """The records of what was written to an album by this folder."""
        where = "folder = ? AND library_id = ?"
        return self._kept(self._home, home, where, home[1], home[0])

    def _write(self, job: int, folder: str) -> Write:
        key = (job, folder)
        rows = self._kept(self._job, key, "job_id = ? AND folder = ?", job, folder)
        if key not in self._came:
            found = self.result(job, folder)
            self._came[key] = found if isinstance(found, dict) else {}
        return Write(job, rows[0].library if rows else 0, folder, rows, self._came[key])

    def _when(self, row: Row) -> int:
        """When a record's write was, by its number: one that came to an older write since, as
        that of a cover an Undo brought back, says nothing of what was written after it."""
        if (ends := self._ends.get(row.write)) is None:
            rows = self._write(*row.write).rows
            music = [r.id for r in rows if r.carries]
            ends = (min(row.id, rows[0].id) if rows else row.id, music[-1] if music else 0)
            self._ends[row.write] = ends
        first, last = ends
        return min(row.id, last) if last else first

    def _newest(self, home: Home, before: int) -> list[Row]:
        """The last record of what was written to an album by this folder, before a write."""
        found: list[Row] = []
        top = 0
        for row in reversed(self._of(home)):
            if row.id <= top:
                break  # none is newer than its number
            if top < (at := self._when(row)) < before:
                found, top = [row], at
        return found

    def path(self, home: Home) -> str:
        root = self.roots.get(home[0], "")
        return f"{root}/{home[1]}" if home[1] else root

    def named(self, folder: str) -> Home | None:
        """The library a folder on the disk is in, and what that calls it."""
        held = [(len(root), n) for n, root in self.roots.items() if _inside(folder, root)]
        if not held:
            return None
        length, library = max(held)
        return library, folder[length + 1 :]

    def where(self, write: Write) -> set[Home]:
        """The folders a write left its album in, or its albums; not the folder of another
        album that a track of it lies in."""
        out: set[Home] = set()
        subject = self.path((write.library, write.folder))
        for row in write.rows:
            stays = _inside(os.path.dirname(row.first), subject)
            home = self.named(os.path.dirname(row.last))
            if row.carries and (row.moves or stays) and home is not None:
                out.add(home)
        result = write.result
        if loose := result.get("loose"):
            places = [loose["home"]] if loose.get("home") else []
            return out | {
                (int(o["library"]), str(o["folder"])) for o in (*places, *loose["others"])
            }
        if result.get("to") is not None and not (write.copies and result.get("into") is None):
            out.add((int(result.get("into") or write.library), str(result["to"])))
        return out or {(write.library, write.folder)}

    def _left_in(self, write: Write, now: Home) -> set[Home]:
        """The folder a write left one of its albums in, by that one's files: later writes are
        followed from there. Of disc folders, the one that holds them too. now: the folder the
        album has, where no file says."""
        at = {os.path.dirname(r.last) for r in write.rows if r.carries}
        above = {os.path.dirname(p) for p in at}
        if len(at) > 1 and len(above) == 1:
            at |= above
        return {home for p in at if (home := self.named(p)) is not None} or {now}

    # ── What came after ─────────────────────────────────────────────────────────────────

    def after(self, job: int, folder: str, only: Part | None = None) -> After:
        """What was written to an album since a job wrote to it, followed through every place
        its files had. only: one album of a write that several came from; what was written
        to the others is none of its."""
        with at_once(self.conn):
            return self._after(job, folder, only)

    def _after(self, job: int, folder: str, only: Part | None = None) -> After:
        first = self._write(job, folder)
        if only is not None:
            first = replace(first, rows=[r for r in first.rows if r.id in only.own])
        out = After()
        if not first.rows:
            return out
        for step in _steps(first.rows):
            out.files.update({r.last: r for r in step})
        left = self._left_in(first, only.home) if only is not None else self.where(first)
        homes = dict.fromkeys(left, first.began)
        # The writes that are the album's; and those of another that came to a folder it had.
        seen, others = {(job, folder)}, set[tuple[int, str]]()
        # What comes next of each file (0: its path, and its record), and in each folder (1:
        # since when, and how far it was looked through), the nearest first. A folder of loose
        # tracks has thousands of files: only those a write was about are looked at again.
        ahead: list[tuple[int, int, Any, int, int]] = []

        def look(paths: Iterable[str]) -> None:
            for path in paths:
                at = out.files[path].id
                if (then := self._at(path).next.get(at)) is not None:
                    heappush(ahead, (then.id, 0, path, at, 0))

        def look_in(home: Home, at: int, n: int) -> None:
            rows = self._of(home)
            while n < len(rows) and (
                rows[n].write in seen or rows[n].write in others or self._when(rows[n]) <= at
            ):
                n += 1
            if n < len(rows):
                heappush(ahead, (rows[n].id, 1, home, at, n))

        inside = _Inside(out.files)
        look(out.files)
        for home, at in homes.items():
            look_in(home, at, 0)
        while ahead:
            _, by_folder, of, at, n = heappop(ahead)
            if by_folder:
                if homes.get(of) != at:
                    continue  # the album left it, or came to it once more
                nearest = self._of(of)[n]
                if nearest.write in seen or nearest.write in others:
                    look_in(of, at, n)
                    continue
            else:
                if of not in out.files or out.files[of].id != at:
                    continue
                nearest = self._at(of).next[at]
                if nearest.write in seen:
                    continue
            write = self._write(*nearest.write)
            touched = self._on(write.rows, out.files, inside)
            write.mine |= {out.files[path].id for path in touched}
            write.own = (write.library, write.folder) in homes
            # A copy of it is no change to it: only one of the copy's own files is.
            elsewhere = write.copies or (self.parts and write.several)
            if not touched and (elsewhere or self._anothers(write, seen, first.began)):
                others.add(nearest.write)
                if by_folder:
                    look_in(of, at, n)
                continue
            seen.add(nearest.write)
            out.writes.append(write)
            look(touched)
            if write.own and (write.renames or any(r.carries and r.moves for r in write.rows)):
                if not write.stays:
                    for home in [h for h in homes if self._part_of(h, write)]:
                        homes.pop(home)
                if not write.copies and not write.result.get("quarantine"):
                    homes.update(dict.fromkeys(self.where(write), self._when(write.rows[-1])))
                    for home in self.where(write):
                        look_in(home, homes[home], 0)
            if by_folder and homes.get(of) == at:
                look_in(of, at, n)
        out.begun = any(r.open for r in first.rows)
        out.half = out.begun or any(r.open for w in out.writes for r in w.rows)
        # Not of what lies beside the tracks, as the artist's picture does.
        tracks = [path for path, row in out.files.items() if row.carries]
        out.homes = {*homes, *(h for p in tracks if (h := self.named(os.path.dirname(p))))}
        out.crossed = bool(out.writes) and self._crossed(first, seen)
        return out

    def passed(
        self, job: int, folder: str, others: Collection[tuple[int, str]]
    ) -> dict[int, tuple[int, str]] | None:
        """The files beside an album's tracks that another album took along since, such as the
        artist's picture: by the record of each, whose they are now (others). None where one of
        them did more to it than that."""
        with at_once(self.conn):
            out = {}
            for row in self._write(job, folder).rows:
                then = self._at(row.last).next.get(row.id)
                if then is None or then.write not in others:
                    continue
                if row.carries or then.action != "move":
                    return None
                out[row.id] = then.write
            return out

    def _on(self, rows: Sequence[Row], files: dict[str, Row], inside: _Inside) -> set[str]:
        """These files as a write left them; where those are that it was about."""
        touched = set[str]()
        for step in _steps(rows):
            each = [r for r in step if r.first in files]
            each += [r.through(p) for r in step if r.action == "move" for p in inside.of(r.first)]
            here = [
                r
                for r in each
                if (after := self._at(r.first).next.get(files[r.first].id)) is not None
                and after.id == r.id
            ]
            for row in here:
                files.pop(row.first, None)
                inside.gone(row.first)
            files.update({r.last: r for r in here})
            for row in here:
                inside.came(row.last)
            touched = {p for p in touched if p in files} | {r.last for r in here}
        return touched

    def _anothers(self, write: Write, known: set[tuple[int, str]], since: int) -> bool:
        """Whether a write to a folder the album had was to another one, which came there
        since: by what its files went through; or, of a cover alone, by what came there."""

        def came(row: Row) -> bool:
            return row.carries and row.moves and row.id > since and row.write not in known

        carried = [r for r in write.rows if r.carries and not r.made]
        if not carried:
            there = self._in((write.library, write.folder), LAST)
            return any(came(r) and r.id < write.began for r in there)
        for row in carried:
            was, seen = row, {row.id}
            while (one := self._at(was.first).prev.get(was.id)) is not None and one.id not in seen:
                if came(one):
                    return True
                was = one
                seen.add(one.id)
        return False

    def _crossed(self, first: Write, known: set[tuple[int, str]]) -> bool:
        subject = self.path((first.library, first.folder))
        old = {os.path.dirname(r.first) for r in first.rows if r.carries and r.moves}
        return any(
            r.carries and r.moves and r.id > first.began and r.write not in known
            for folder in old
            if _inside(folder, subject) and (home := self.named(folder)) is not None
            for r in self._in(home, FIRST)
        )

    def _part_of(self, home: Home, write: Write) -> bool:
        return home[0] == write.library and _inside(home[1], write.folder)

    # ── What came before ────────────────────────────────────────────────────────────────

    def written(self, library: int, folders: Sequence[str]) -> list[Write]:
        """What was written to the album in a folder now, or in these: its disc folders; the
        newest first. Followed back through every place its files had, and no further: what
        another album had there before is that one's."""
        with at_once(self.conn):
            return self._written(library, folders)

    def _written(self, library: int, folders: Sequence[str]) -> list[Write]:
        files: dict[str, Row] = {}
        for folder in folders:
            for path in {r.last for r in self._in((library, folder), LAST)}:
                if (now := self._at(path).now) is not None:
                    files[path] = now
        homes: dict[Home, int] = {(library, folder): _ALL for folder in folders}
        asked = set(homes)
        seen: dict[tuple[int, str], Write] = {}
        out: list[Write] = []
        used = set[tuple[int, str]]()  # the records the files were followed through
        while True:
            there = list(files.values())
            for home, before in homes.items():
                there += self._newest(home, before)
            if not there:
                return out
            newest = max(there, key=self._when)
            key = newest.write
            write = seen.get(key) or self._write(*key)
            again = key in seen
            seen[key] = write
            here = self._back(write, files, used)
            for path in [p for p, row in files.items() if row.id == newest.id]:
                files.pop(path)  # a record that is of nothing here: never asked for again
            write.mine |= {r.id for r in here if not r.whole}
            home = (write.library, write.folder)
            by_folder = homes.get(home, 0) > write.began
            if by_folder:
                homes[home] = write.began
            if again:
                its = (newest.library, newest.folder)
                if homes.get(its, 0) > self._when(newest):  # a record handed on to it since
                    homes[its] = self._when(newest)
                continue
            carried = [r for r in here if r.carries]
            left = not write.stays and any(
                r.carries and r.moves and not self._part_of(self._named_or(r.last), write)
                for r in write.rows
            )
            if by_folder and left and not carried:
                # It took another album out of here: what is older is that one's too.
                for each in [h for h in homes if self._part_of(h, write)]:
                    homes.pop(each)
                continue
            if home not in asked and not carried and (write.copies or write.result.get("loose")):
                # Another album, taken out of the folder this one came from, or copied from it.
                continue
            write.own = by_folder
            # A file beside the tracks alone, such as the artist's picture that came with
            # another album, doesn't make a write this album's.
            if carried or by_folder or (here and not any(r.carries for r in write.rows)):
                out.append(write)
            came = [r for r in carried if r.moves]
            subject = self.path(home)
            if any(r.made or _inside(os.path.dirname(r.first), subject) for r in came):
                if not (write.result.get("loose") or "together" in write.result):
                    for each in self.where(write):
                        homes.pop(each, None)
                homes[home] = write.began
                for row in came:
                    was = None if row.made else self.named(os.path.dirname(row.first))
                    if was is not None and self._part_of(was, write):
                        homes[was] = write.began

    def _named_or(self, path: str) -> Home:
        return self.named(os.path.dirname(path)) or (0, path)

    def _in(self, home: Home, which: str) -> list[Row]:
        """The records of files that were in this folder (FIRST), or came to be in it (LAST)."""
        start = f"{self.path(home)}/"
        return self._rows(
            f"{which} >= ? AND {which} < ? AND instr(substr({which}, ?), '/') = 0 ORDER BY id",
            (start, f"{start[:-1]}0", len(start) + 1),  # "0" follows "/"
        )

    def _back(self, write: Write, files: dict[str, Row], used: set[tuple[int, str]]) -> list[Row]:
        """The records of a write about these files; each is where it was before then. used:
        those followed already, and none is twice."""
        out = []
        inside = _Inside(files)
        for step in reversed(_steps(write.rows)):
            each = [r for r in step if r.last in files]
            for row in (r for r in step if r.action == "move"):
                each += [row.through(p, True) for p in inside.of(row.last)]
            here = [r for r in each if files[r.last].id == r.id]
            for row in here:
                inside.gone(row.last)
                files.pop(row.last)
            used |= {(r.id, r.last) for r in here}
            for row in here:
                was = self._at(row.first).prev.get(row.id)
                if was is not None and (was.id, was.last) not in used:
                    files[was.last] = was
                    inside.came(was.last)
            out += here
        return out


def _goes_whole(path: str) -> bool:
    """Whether a file may lie in a folder that went whole: none with music in it does."""
    return os.path.splitext(path)[1].lower() not in AUDIO


def _above(path: str) -> Iterator[str]:
    """The folders a path is in, the innermost first."""
    while (folder := os.path.dirname(path)) != path:
        yield (path := folder)


class _Inside:
    """Which files lie in a folder, however deep: of those that may go with it."""

    def __init__(self, files: Iterable[str]) -> None:
        self._of: dict[str, set[str]] = defaultdict(set)
        for path in files:
            self.came(path)

    def came(self, path: str) -> None:
        for folder in _above(path) if _goes_whole(path) else ():
            self._of[folder].add(path)

    def gone(self, path: str) -> None:
        for folder in _above(path) if _goes_whole(path) else ():
            self._of[folder].discard(path)

    def of(self, folder: str) -> list[str]:
        return list(self._of.get(folder) or ())


def _steps(rows: Sequence[Row]) -> list[list[Row]]:
    """What one write did: the files it gave names to, at once, as one may get the name
    another of them had; and then one by one what it did beside them, such as a cover."""
    named = [r for r in rows if r.action in _CARRY]
    return [named, *([r] for r in rows if r.action not in _CARRY)]


def of(libraries: Libraries, jobs: Jobs, undo: UndoStore) -> Trail:
    """The trail of what the service has written."""
    roots = {lib["id"]: str(lib["folder"]) for lib in libraries.all(counts=False)}
    return Trail(undo.conn, roots, jobs.result)


def alone(write: Write) -> bool:
    """Whether all of a write is about the album asked for: then it goes with it, as when a
    copy is deleted. Of a folder that was taken apart, only its own files' records do."""
    if write.result.get("quarantine"):
        return write.own
    others = any(r.carries and r.id not in write.mine for r in write.rows)
    return not others and bool(write.mine or not write.copies)
