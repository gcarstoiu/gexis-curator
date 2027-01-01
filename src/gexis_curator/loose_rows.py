# SPDX-License-Identifier: GPL-3.0-or-later
"""What is kept of a mixed folder beside what was found for its songs (decisions 0129 and 0130):
its groups (piles.py), worked out anew when something was said of it, some of it went or came
back, or the library got songs it has too. Kept with its proposal, in detail:

- loose: the groups (piles.summed), how many of its files went, are damaged and set aside, or are on
  their way, and what they were worked out by (by);
- says: what the user said of it (piles.Says); said_before, that before the last thing said, where
  that can be taken back in one go;
- asked: the jobs that are to write some of it, each with those files;
- after: by the job that wrote a group, its files that didn't go: rest, those on no track of what
  it went as, single songs while it is written and since; twice, the second files of what went.
  An Undo gives both back to the group;
- faults: why a group wasn't written, by its key;
- came: of each job that wrote some of it, what came of each group asked for (came.py);
- done: the files that went, each with its job; and went_as, each with the album it went to as
  part of, or "" where it went elsewhere.

A folder some of which was copied is done with once nothing of it is to do. Only keep_up says
so, by what the library has at that moment: by what it had when it was read last, a song just
put back by an Undo was in it still, and was never shown again."""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import threading
import time
import zlib
from array import array
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path
from typing import Any

from . import __version__, came
from .alone import alone
from .choosing import there
from .damage import Marks
from .jobs import Jobs
from .laid import Sound
from .library import Libraries
from .loose import Limits
from .named import Names, Own
from .one_go import HELD_BY
from .piles import Piles, Shelf, piled, rows_of, summed
from .proposals import ROWS_OF, Proposals
from .twice import Track

# The row of a folder's single songs, among those of its albums.
LOOSE = "loose"
# A library that takes longer than this to read (seconds) isn't read again for so many times as
# long, however often it changes.
SLOW, SPARE = 0.1, 10
# What the groups are said by changed with decision 0130: those of another version are worked
# out anew, here and by that version, should the user go back to it. And what they are worked out
# by is read whole since 136: an album of the library that lacks tracks (_Library.concern).
FORM = 136
# What a folder's rows say when they couldn't be worked out, with the build that failed: another
# one tries again (the version alone is the same in every release candidate).
BROKEN = f"{os.environ.get('CURATOR_BUILD') or __version__}/{FORM}"
# How many folders' last rows are kept, one per proposal.
FOLDERS_KEPT = 16

log = logging.getLogger(__name__)


@dataclass
class Folder:
    """A folder of loose tracks as it is now."""

    found: dict[str, Any]
    each: dict[str, Any]
    piles: Piles
    sound: Sound
    # Its files that went, that are damaged and stay, and that a job is to write.
    done: dict[str, int]
    aside: list[str]
    asked: set[str]


def _sum(text: str) -> int:
    return zlib.crc32(text.encode())


def _sum_of(detail: Mapping[str, Any], asked: Collection[str]) -> int:
    """What is kept of a folder that its rows are made of, and the jobs on it, as one number: the
    same for what is at hand and for what was read, where each key is a text."""
    some = json.loads(json.dumps({k: v for k in ROWS_OF if (v := detail.get(k))}))
    return _sum(json.dumps([some, sorted(asked)], sort_keys=True))


@dataclass(frozen=True)
class _Heard:
    """What a folder's songs were recognised as, as far as its rows go by what the library has:
    their recordings; and the releases of their albums, as numbers, as there are thousands. rev:
    how often more was kept with it (Proposals.keep_found)."""

    recordings: frozenset[str]
    releases: Sequence[int]
    rev: int


def _heard_in(each: Mapping[str, Any]) -> _Heard:
    files, albums = each.get("files") or {}, each.get("albums") or {}
    return _Heard(
        frozenset(str(r) for song in files.values() for r in song["recordings"]),
        array("I", sorted({_sum(str(r)) for a in albums.values() for r in a["releases"]})),
        int(each.get("rev") or 0),
    )


@dataclass(frozen=True)
class _Library:
    """What a library has of music from elsewhere: mark, what it was read at; shelf, its
    recordings, each with the release groups its files name; lacking, its albums that miss
    tracks, with the folder of each under which files are written (to)."""

    mark: str
    shelf: Shelf
    lacking: list[dict[str, Any]]
    # When it was read, and how long that took, in seconds.
    at: float = 0.0
    took: float = 0.0

    @cached_property
    def _by_recording(self) -> dict[str, set[int]]:
        out: dict[str, set[int]] = {}
        for n, album in enumerate(self.lacking):
            for track in album["missing"]:
                out.setdefault(str(track["recording"]), set()).add(n)
        return out

    @cached_property
    def _by_release(self) -> dict[int, set[int]]:
        out: dict[int, set[int]] = {}
        for n, album in enumerate(self.lacking):
            out.setdefault(_sum(str(album["release"])), set()).add(n)
        return out

    def concern(self, heard: _Heard) -> list[dict[str, Any]]:
        """The albums that lack tracks and say what becomes of a folder's songs (piles.piled):
        those that lack one of them, and those of a release that one of their albums has."""
        on: set[int] = set()
        for recording in self._by_recording.keys() & heard.recordings:
            on |= self._by_recording[recording]
        if self._by_release:
            for release in heard.releases:
                on |= self._by_release.get(release) or set()
        return [self.lacking[n] for n in sorted(on)]


@dataclass
class LooseBook:
    proposals: Proposals
    libraries: Libraries
    jobs: Jobs
    limits: Callable[[int], Limits]
    # Where each of a library's albums is shown.
    places: Callable[[int], dict[str, str]]
    # What of a folder is damaged and stays (decision 0127).
    marks: Callable[[int], Marks]
    # What each library has and lacks, with what it was read at.
    _shelves: dict[int, _Library] = field(default_factory=dict)
    # What each folder's songs are, by its proposal and when that was changed last.
    _heard: dict[int, tuple[str, _Heard]] = field(default_factory=dict)
    # What each album of a library misses of its release, by its proposal and when that was
    # changed last: read from what was found for it, which is much.
    _misses: dict[int, tuple[str, dict[str, Any] | None]] = field(default_factory=dict)
    # The groups each job still to write is asked for, by job and folder, as the rows say them.
    _plans: dict[int, dict[str, list[dict[str, Any]]]] = field(default_factory=dict)
    # The last Folder worked out for each proposal, with all it was made of (_made_of).
    _folders: dict[int, tuple[tuple[Any, ...], Folder]] = field(default_factory=dict)
    # Held for a change of _plans or _folders and never while a folder is worked out: the list,
    # a folder's screen and a job each ask from a thread of their own.
    _kept: threading.Lock = field(default_factory=threading.Lock, repr=False)
    # While a pass over many folders goes on in a thread, the damage marks as they were read at
    # its start, by library: read once, not once for each of the folders.
    _pass: threading.local = field(default_factory=threading.local, repr=False)

    @contextlib.contextmanager
    def one_pass(self) -> Iterator[None]:
        """Within it, the damage marks and what a library has are read once, for every folder this
        thread works out (keep_up, and what asks for all the folders at once)."""
        outer = getattr(self._pass, "marks", None)
        if outer is None:
            self._pass.marks, self._pass.there = {}, {}
        try:
            yield
        finally:
            if outer is None:
                self._pass.marks = self._pass.there = None

    def _marks(self, library: int) -> Marks:
        """The damage marks of a library, as read when this thread's pass began, if one goes on."""
        kept: dict[int, Marks] | None = getattr(self._pass, "marks", None)
        if kept is None:
            return self.marks(library)
        if library not in kept:
            kept[library] = self.marks(library)
        return kept[library]

    # What the library has ------------------------------------------------------------------

    def _there(self, library: Mapping[str, Any], fresh: bool) -> _Library:
        """What the library this one's music goes to has: of the albums Library shows. fresh: read
        again where it has changed, in a thread: with 50,000 files that takes a moment. Else as
        it was read last, or as if it had nothing; the next list that is asked for puts the rows
        right (keep_up)."""
        home, number = int(self.libraries.landing(dict(library))["id"]), int(library["id"])
        kept = self._shelves.get(number)
        if not fresh:
            return kept or _Library("", {}, [])
        # Within a pass what the library has is looked at once (its mark is read for it).
        once: dict[int, _Library] | None = getattr(self._pass, "there", None)
        if once is not None and number in once:
            return once[number]
        found = self._read_there(library, home, number, kept)
        if once is not None:
            once[number] = found
        return found

    def _read_there(
        self, library: Mapping[str, Any], home: int, number: int, kept: _Library | None
    ) -> _Library:
        mark = f"{self.libraries.summed(home)}|{self.proposals.counts(home)[1]}"
        began = time.monotonic()
        if kept is not None and (kept.mark == mark or self._soon(kept, began)):
            return kept
        places = self.places(home)
        discs = self.libraries.discs(home)
        of = {p: a for a, pieces in discs.items() for p in pieces}
        shelf: dict[str, set[str]] = {}
        # Every folder with files in it, with the recordings these name.
        held: dict[str, set[str]] = {}
        for folder, recording, group in self.libraries.conn.execute(
            "SELECT folder, json_extract(tags, '$.mb_trackid'),"
            " json_extract(tags, '$.mb_releasegroupid') FROM files"
            " WHERE library_id = ? AND error IS NULL",
            (home,),
        ).fetchall():
            its = held.setdefault(folder, set())
            if recording and places.get(of.get(folder, folder)) == "library":
                shelf.setdefault(str(recording), set()).add(str(group or ""))
                its.add(str(recording))
        kept = _Library(
            mark,
            {r: frozenset(groups) for r, groups in shelf.items()},
            self._lacking(library, home, held, discs),
            began,
            time.monotonic() - began,
        )
        self._shelves[number] = kept
        return kept

    def _soon(self, kept: _Library, now: float) -> bool:
        """Whether a large library was read just now, while a job writes or undoes album after
        album: it isn't read again after each, and is once the job has ended."""
        if kept.took <= SLOW or now - kept.at >= kept.took * SPARE:
            return False
        writes = (
            "SELECT EXISTS (SELECT 1 FROM jobs WHERE state = 'running'"
            " AND kind IN ('apply', 'undo'))"
        )
        return bool(self.libraries.conn.execute(writes).fetchone()[0])

    def _missed(self, brief: Mapping[str, Any]) -> dict[str, Any] | None:
        """What an album in Library is, and the tracks of its release that had no file when it
        was identified."""
        number, updated = int(brief["id"]), str(brief["updated"])
        kept = self._misses.get(number)
        if kept is None or kept[0] != updated:
            full = self.proposals.get(number) or {}
            release = (full.get("chosen") or {}).get("release")
            shown: dict[str, Any] = next(
                (c for c in full.get("candidates") or [] if c["release"] == release), {}
            )
            # In the order of their numbers.
            missing = sorted(
                (t for t in shown.get("missing") or [] if t.get("recording")),
                key=lambda t: (t.get("disc") or 1, t.get("track") or 0),
            )
            out = {
                "folder": brief["folder"],
                "release": release,
                **{k: shown.get(k) for k in ("title", "artist", "year", "tracks")},
                "discs": max(
                    (t.get("disc") or 1 for t in (*missing, *(shown.get("files") or []))),
                    default=1,
                ),
                "missing": missing,
            }
            kept = self._misses[number] = (updated, out if missing else None)
        return kept[1]

    def _lacking(
        self,
        library: Mapping[str, Any],
        home: int,
        held: Mapping[str, Collection[str]],
        discs: Collection[str],
    ) -> list[dict[str, Any]]:
        """The albums in the library this one's music goes to that miss tracks (homes_of), by the
        recordings each folder there has. An album of disc folders, and a track one got since,
        are left out. An album is named from the folder the files are written under (to): one
        outside it can't get any."""
        landing = self.libraries.landing(dict(library))
        target = Path(library.get("copy_to") or library["folder"])
        out = []
        for brief in self.proposals.briefs(home, ("applied", "up to date")):
            folder = str(brief["folder"])
            if not (brief["brief"].get("chosen") or {}).get("missing_tracks") or folder in discs:
                continue
            at = Path(landing["folder"]) / folder
            album = self._missed(brief) if folder in held and at.is_relative_to(target) else None
            if album is None:
                continue
            missing = [t for t in album["missing"] if t["recording"] not in held[folder]]
            if missing:
                relative = at.relative_to(target).as_posix()
                out.append({**album, "missing": missing, "to": "" if relative == "." else relative})
        return out

    def _sound(
        self, library: int, folder: str, album: Mapping[str, Any] | None = None
    ) -> dict[str, tuple[int, ...]]:
        from .duplicates import is_silent

        out = {}
        for f in (album or self.libraries.album(library, folder) or {}).get("files") or []:
            extra = f.get("extra") or {}
            out[str(f["name"])] = Track(
                "",
                "",
                rate=int(extra.get("samplerate") or 0),
                depth=int(extra.get("bitdepth") or 0),
                kbps=round(int(extra.get("bitrate") or 0) / 1000),
                silent=bool(f.get("error")) or is_silent(f),
            ).good
        return out

    @staticmethod
    def _names(album: Mapping[str, Any] | None) -> Names:
        """What each file of a folder is called, and what its tags say, to find the tracks of
        an album among its files by their names."""

        def number(value: Any) -> int:
            try:
                return max(int(str(value).split("/")[0]), 0)
            except ValueError:
                return 0

        own = {}
        for f in (album or {}).get("files") or []:
            tags = f.get("tags") or {}
            own[str(f["name"])] = Own(
                str(tags.get("title") or ""),
                str(tags.get("artist") or ""),
                str(tags.get("albumartist") or ""),
                str(tags.get("album") or ""),
                number(tags.get("track")),
                number(tags.get("disc")),
                float(f.get("length") or 0),
            )
        return Names(own)

    # One folder ----------------------------------------------------------------------------

    def asked(self, detail: Mapping[str, Any]) -> dict[str, list[str]]:
        """The jobs still to write some of a folder, each with those files."""
        asked = detail.get("asked") or {}
        alive = self.jobs.alive() if asked else set()
        return {job: files for job, files in asked.items() if int(job) in alive}

    def _going(self, jobs: Collection[str], folder: str) -> list[dict[str, Any]]:
        """The groups of a folder these jobs are to write: each with how many files."""
        out: list[dict[str, Any]] = []
        for job in sorted(jobs, key=int):
            with self._kept:
                kept = self._plans.get(int(job))
            if kept is None:
                shown = self.jobs.get(int(job)) or {}
                sort = (shown.get("params") or {}).get("sort") or {}
                kept = {
                    f: came.going(spec.get("groups") or (), int(job)) for f, spec in sort.items()
                }
                with self._kept:
                    self._plans[int(job)] = kept
            out += kept.get(folder) or []
        with self._kept:
            for gone in [j for j in self._plans if str(j) not in jobs and len(self._plans) > 64]:
                del self._plans[gone]
        return out

    def folder(
        self,
        found: dict[str, Any],
        detail: Mapping[str, Any] | None = None,
        fresh: bool = False,
        home: _Library | None = None,
    ) -> Folder | None:
        """A folder of loose tracks, with its rows; None for one looked at by a version that
        didn't keep how each song was recognised. detail: what is to be kept of it; fresh: by
        what the library has now (_there); home: what that was read as for a pass over many.
        The last one worked out is given again while all it is made of is the same (_made_of):
        a choice on its screen asks for it several times."""
        detail = found["detail"] if detail is None else detail
        number, name = int(found["library"]), str(found["folder"])
        library = self.libraries.found(number)
        if library is None:
            return None
        home = home or self._there(library, fresh)
        marked = self._marks(number).of(name)
        made = self._made_of(found, detail, library, home, marked)
        with self._kept:
            kept = self._folders.get(int(found["id"]))
        if kept is not None and kept[0] == made:
            return replace(kept[1], found=found)
        of = self._worked_out(found, detail, library, home, marked)
        if of is not None:
            with self._kept:
                self._folders.pop(int(found["id"]), None)
                self._folders[int(found["id"])] = (made, of)
                while len(self._folders) > FOLDERS_KEPT:
                    self._folders.pop(next(iter(self._folders)), None)
        return of

    def _made_of(
        self,
        found: Mapping[str, Any],
        detail: Mapping[str, Any],
        library: Mapping[str, Any],
        home: _Library,
        marked: Collection[str],
    ) -> tuple[Any, ...]:
        """Everything a Folder is worked out from, as one value to compare: what was found for
        its songs (by how often it was written), its state and detail, the folder itself, the
        jobs that are still to write some of it, the library's files and the mark and shelf of
        the library its music goes to, the damage marks, and the profile's limits."""
        number = int(found["library"])
        try:
            text = json.dumps(detail, sort_keys=True, default=str)
        except TypeError:
            text = repr(detail)  # keys of two kinds: not sorted, so it may miss, never be stale
        said = hashlib.blake2b(text.encode(), digest_size=16).digest()
        asked = {job: sorted(files) for job, files in self.asked(detail).items()}
        return (
            int(found["id"]),
            self.proposals.found_rev.get(int(found["id"]), -1),
            number,
            str(found["folder"]),
            str(found["state"]),
            said,
            repr(sorted(asked.items())),
            self.libraries.summed(number),
            int(self.libraries.landing(dict(library))["id"]),
            home.mark,
            home.at,
            tuple(sorted(marked)),
            tuple(self.limits(number)),
        )

    def _worked_out(
        self,
        found: dict[str, Any],
        detail: Mapping[str, Any],
        library: Mapping[str, Any],
        home: _Library,
        marked: Collection[str],
    ) -> Folder | None:
        each = self.proposals.found(found["id"])
        if not each or "files" not in each:
            return None
        number, name = int(found["library"]), str(found["folder"])
        done, went_as = dict(detail.get("done") or {}), detail.get("went_as") or {}
        on = {f for files in self.asked(detail).values() for f in files}
        read = self.libraries.album(number, name)
        # Not a file that is gone since, as one another album took along as its own track.
        now = {str(f["name"]) for f in (read or {}).get("files") or ()}
        left = [n for n in there(each, done) if n in now or not now]
        aside = [n for n in left if n in marked]
        names = [n for n in left if n not in marked and n not in on]
        sound = self._sound(number, name, read)
        jobs = {*self.asked(detail), *(str(job) for job in done.values())}
        stayed = [a for job, a in (detail.get("after") or {}).items() if job in jobs]
        piles = piled(
            each,
            self.limits(number),
            names,
            detail.get("says") or {},
            home.shelf,
            sound,
            home.lacking,
            # What is on its way is another file of a song all the same, whatever it goes to.
            {**{f: went_as.get(f) for f in done}, **dict.fromkeys(on)},
            [f for a in stayed for f in a["rest"]],
            {f: goes for a in stayed for f, goes in a["twice"].items()},
            self._names(read),
        )
        return Folder(found, each, piles, sound, done, aside, on)

    def summed(
        self,
        found: dict[str, Any],
        detail: Mapping[str, Any] | None = None,
        fresh: bool = False,
        home: _Library | None = None,
    ) -> dict[str, Any]:
        """What Identify's rows say of it."""
        detail = found["detail"] if detail is None else detail
        of = self.folder(found, detail, fresh, home)
        if of is None:
            return {"again": True}
        heard = _heard_in(of.each)
        library = self.libraries.found(int(found["library"]))
        if library is None:
            return {}  # removed meanwhile: as for a folder that is gone
        before = detail.get("loose") or {}
        # How many stayed the last time, as a file of their name is where they would have gone.
        taken = before.get("taken") if before.get("went") == len(of.done) else None
        rows = summed(of.each, of.piles)
        faults = detail.get("faults") or {}
        # Why a group stays as another folder's goes holds while that one goes or went.
        twins = detail.get("twins") or {}
        held = self._twinned(int(found["library"]), twins)
        faults = {k: why for k, why in faults.items() if k not in twins or k in held}
        rows["piles"] = [{**p, "fault": faults.get(p["key"])} for p in rows["piles"]]
        if rows["loose"]:
            # Why the single songs didn't go is about those that were asked for.
            about = set(detail.get("fault_songs") or ())
            same = not about or not about.isdisjoint(of.piles.singles)
            rows["loose"]["fault"] = faults.get(LOOSE) if same else None
        return {
            **rows,
            **({"twinned": {k: twins[k] for k in sorted(held)}} if held else {}),
            **({"taken": taken} if taken else {}),
            "went": len(of.done),
            "aside": len(of.aside),
            # Of a folder that is done with, nothing is on its way.
            "on": 0 if found["state"] == "applied" else len(of.asked - self._stay(detail)),
            "going": []
            if found["state"] == "applied"
            else self._going(self.asked(detail), str(found["folder"])),
            "came": came.listed(detail),
            "by": self._by(
                library,
                str(found["folder"]),
                heard,
                _sum_of(detail, self.asked(detail)),
                fresh,
                home,
            ),
        }

    def kept(self, found: dict[str, Any], detail: Mapping[str, Any]) -> dict[str, Any]:
        """summed, for after files were written or put back: an error there doesn't make what
        was done look undone; the folder is kept as one whose groups couldn't be worked out."""

        def broken(_: Exception) -> dict[str, Any]:
            return {"again": True, "broken": BROKEN}

        return alone(
            lambda: self.summed(found, detail),
            broken,
            log,
            "A mixed folder's rows couldn't be worked out",
            found["library"],
            found["folder"],
        )

    def _stay(self, detail: Mapping[str, Any]) -> set[str]:
        """The second files of what is on its way, which stay where they are."""
        jobs = set(self.asked(detail))
        return {
            f for job, a in (detail.get("after") or {}).items() if job in jobs for f in a["twice"]
        }

    def _twinned(self, library: int, twins: Mapping[str, Any]) -> set[str]:
        """Of the groups that stay as another folder's of the same album goes (twins, by the group:
        that folder and the group there), those where it still goes or went."""
        held: set[str] = set()
        for key, (folder, other) in twins.items():
            theirs = self.proposals.find(library, str(folder))
            if theirs is None:
                continue
            now = theirs["detail"]
            going = any(g["key"] == other for g in self._going(self.asked(now), str(folder)))
            if going or any(c["key"] == other and c["went"] for c in came.listed(now)):
                held.add(key)
        return held

    def _by(
        self,
        library: Mapping[str, Any],
        folder: str,
        heard: _Heard,
        of: int,
        fresh: bool,
        home: _Library | None = None,
    ) -> list[Any]:
        """All the rows were worked out by: which of its recordings the library has, with their
        albums, the albums there that lack tracks and concern it, which of its files are damaged
        and stay, and which are there, as one number each; what is kept of it (_sum_of), and how
        often more was found for it; the profile's limits; and how they are said. What is missing
        here is missed for good where the curator is stopped before a row is worked out again."""
        home = home or self._there(library, fresh)
        have = sorted((r, *sorted(home.shelf[r])) for r in home.shelf.keys() & heard.recordings)
        miss = home.concern(heard)
        hurt = sorted(self._marks(int(library["id"])).of(folder))
        here = self.libraries.signature(int(library["id"]), folder)
        marks = [zlib.crc32(repr(each).encode()) for each in (have, miss, hurt, here)]
        return [FORM, *marks, of, heard.rev, *self.limits(int(library["id"]))]

    def refresh(
        self, number: int, fresh: bool = False, home: _Library | None = None
    ) -> dict[str, Any]:
        """A folder's rows worked out again, and kept. Whatever is on it goes on. home: what the
        library has, as read for a pass over many folders."""
        self._heard.pop(number, None)
        loose: dict[str, Any] = {}
        for _ in range(3):
            found = self.proposals.get(number)
            if found is None or not (found["detail"] or {}).get("loose"):
                return {}
            asked = self.asked(found["detail"])
            one = found

            def work(one: dict[str, Any] = one) -> dict[str, Any]:
                return self.summed(one, fresh=fresh, home=home)

            def broken(_: Exception) -> dict[str, Any]:
                return {"again": True, "broken": BROKEN}

            loose = alone(
                work,
                broken,
                log,
                "A mixed folder's rows couldn't be worked out",
                found["library"],
                found["folder"],
            )
            if not loose:
                return {}  # its library is gone: nothing is kept
            went_to = found["detail"].get("went_to")
            nothing = "piles" in loose and not rows_of(loose) and not asked
            over = None
            if fresh and nothing and went_to and found["state"] == "review":
                over = {"added": True, "copied": list(went_to.values())[-1]}
            if self.proposals.keep_rows(found, loose, asked, over):
                break  # else something came to it meanwhile, and it is worked out once more
        return loose

    def not_written(
        self,
        library: int,
        folder: str,
        job: int,
        why: str,
        groups: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]] | None:
        """What a job was to write of a folder wasn't written: its rows are listed again, and say
        why (faults, by the row) until they are asked for once more. groups: what came of each
        group asked for, where that is known by more than why; they are given back."""
        found = self.proposals.find(library, folder)
        if found is None:
            return None
        now = {k: v for k, v in found["detail"].items() if k not in ("was", "at", HELD_BY)}
        asked = dict(now.get("asked") or {})
        files = set(asked.pop(str(job), ()))
        detail = {**now, "asked": asked or None}
        state = "review" if found["state"] == "applying" else found["state"]
        of = self.folder(found, detail) if state == "review" else None
        if of is not None:
            rows = [r.key for r in of.piles.rows if files.intersection(r.names)]
            songs = files.intersection(of.piles.singles)
            rows += [LOOSE] if songs else []
            detail["faults"] = {**(now.get("faults") or {}), **dict.fromkeys(rows, why)}
            if songs:
                detail["fault_songs"] = sorted(songs)
        shown = (self.jobs.get(job) or {}).get("params") or {}
        wanted = ((shown.get("sort") or {}).get(folder) or {}).get("groups") or []
        made = None
        if wanted:
            made = groups if groups is not None else came.compared(wanted, {}, {}, ())
            if groups is None:
                made = [{**c, "why": why} for c in made]
            detail["came"] = {**(now.get("came") or {}), str(job): made}
            detail["faults"] = {
                **(detail.get("faults") or {}),
                **{c["key"]: c["why"] for c in made if c["why"]},
            }
            came.told(made, job, int(found["id"]))
        self.proposals.set_state(found["id"], state, detail)
        self.refresh(found["id"])
        return made

    # All of a library's --------------------------------------------------------------------

    def _of(self, number: int, updated: str) -> _Heard:
        kept = self._heard.get(number)
        if kept is None or kept[0] != updated:
            kept = self._heard[number] = (updated, _heard_in(self.proposals.found(number) or {}))
        return kept[1]

    def stale(self, library: Mapping[str, Any], home: _Library | None = None) -> list[int]:
        """The folders whose rows are to be worked out again: an earlier version kept none, the
        library has others of their songs by now, a damaged one is to go after all, or a job of
        theirs is no more; and those with nothing to do, to be done with."""

        def worked(_: Exception) -> bool:
            return True  # worked out once more, which keeps it as broken if it still is

        out = []
        for one in self.proposals.loose(int(library["id"])):

            def work(one: dict[str, Any] = one) -> bool:
                return self._stale(library, one, home)

            if alone(
                work,
                worked,
                log,
                "A mixed folder couldn't be looked at",
                library["id"],
                one["folder"],
            ):
                out.append(one["id"])
        return out

    def _stale(
        self, library: Mapping[str, Any], one: Mapping[str, Any], home: _Library | None
    ) -> bool:
        """Whether one folder's rows are to be worked out again (stale)."""
        number, loose, asked = one["id"], one["loose"], one["asked"]
        if loose.get("broken"):
            # Not again until the curator is another, or its form of the rows.
            return bool(loose["broken"] != BROKEN)
        if loose.get("again"):
            return False
        old = "piles" not in loose or self.asked({"asked": asked}) != asked
        if old or (one["over"] and not rows_of(loose) and not asked):
            return True
        heard = self._of(number, one["updated"])
        twinned = loose.get("twinned") or {}
        of = _sum_of(one["of"], self.asked({"asked": asked}))
        if self._by(library, one["folder"], heard, of, True, home) != loose.get("by"):
            return True
        return bool(twinned) and self._twinned(int(library["id"]), twinned) != set(twinned)

    def keep_up(self, library: Mapping[str, Any]) -> None:
        """Every folder's rows as they are to be now, told once when all are done."""
        # What the library has is read once for all the folders, not after each that is put right.
        home = self._there(library, True)
        with self.one_pass(), self.proposals.together():
            for number in self.stale(library, home):
                self.refresh(number, fresh=True, home=home)

    def to_do(self, detail: Mapping[str, Any]) -> int:
        """How many rows Identify has to do of a folder."""
        return rows_of(detail.get("loose"))
