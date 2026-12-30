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
- done: the files that went, each with its job; and went_as, each with the album it went to as
  part of, or "" where it went elsewhere.

A folder some of which was copied is done with once nothing of it is to do. Only keep_up says
so, by what the library has at that moment: by what it had when it was read last, a song just
put back by an Undo was in it still, and was never shown again."""

from __future__ import annotations

import time
import zlib
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .choosing import there
from .damage import Marks
from .jobs import Jobs
from .laid import Sound
from .library import Libraries
from .loose import Limits
from .one_go import HELD_BY
from .piles import Piles, Shelf, piled, rows_of, summed
from .proposals import Proposals
from .twice import Track

# The row of a folder's single songs, among those of its albums.
LOOSE = "loose"
# A library that takes longer than this to read (seconds) isn't read again for so many times as
# long, however often it changes.
SLOW, SPARE = 0.1, 10
# What the groups are said by changed with decision 0130: those of another version are worked
# out anew, here and by that version, should the user go back to it.
FORM = 130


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

    @property
    def missing(self) -> set[str]:
        return {str(t["recording"]) for a in self.lacking for t in a["missing"]}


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
    # The recordings of each folder's songs, by its proposal and when that was changed last.
    _heard: dict[int, tuple[str, frozenset[str]]] = field(default_factory=dict)
    # What each album of a library misses of its release, by its proposal and when that was
    # changed last: read from what was found for it, which is much.
    _misses: dict[int, tuple[str, dict[str, Any] | None]] = field(default_factory=dict)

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
        """Whether a large library was read just now, while a job writes album after album: it
        isn't read again after each, and is once the job has ended."""
        if kept.took <= SLOW or now - kept.at >= kept.took * SPARE:
            return False
        writes = "SELECT EXISTS (SELECT 1 FROM jobs WHERE state = 'running' AND kind = 'apply')"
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
            missing = [t for t in shown.get("missing") or [] if t.get("recording")]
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

    def _sound(self, library: int, folder: str) -> dict[str, tuple[int, ...]]:
        from .duplicates import is_silent

        out = {}
        for f in (self.libraries.album(library, folder) or {}).get("files") or []:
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

    # One folder ----------------------------------------------------------------------------

    def asked(self, detail: Mapping[str, Any]) -> dict[str, list[str]]:
        """The jobs still to write some of a folder, each with those files."""
        asked = detail.get("asked") or {}
        alive = self.jobs.alive() if asked else set()
        return {job: files for job, files in asked.items() if int(job) in alive}

    def folder(
        self,
        found: dict[str, Any],
        detail: Mapping[str, Any] | None = None,
        fresh: bool = False,
    ) -> Folder | None:
        """A folder of loose tracks, with its rows; None for one looked at by a version that
        didn't keep how each song was recognised. detail: what is to be kept of it; fresh: by
        what the library has now (_there)."""
        each = self.proposals.found(found["id"])
        if not each or "files" not in each:
            return None
        detail = found["detail"] if detail is None else detail
        number, name = int(found["library"]), str(found["folder"])
        library = self.libraries.found(number)
        if library is None:
            return None
        done, went_as = dict(detail.get("done") or {}), detail.get("went_as") or {}
        on = {f for files in self.asked(detail).values() for f in files}
        marked = self.marks(number).of(name)
        left = there(each, done)
        aside = [n for n in left if n in marked]
        names = [n for n in left if n not in marked and n not in on]
        sound, home = self._sound(number, name), self._there(library, fresh)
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
        )
        return Folder(found, each, piles, sound, done, aside, on)

    def summed(
        self,
        found: dict[str, Any],
        detail: Mapping[str, Any] | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        """What Identify's rows say of it."""
        detail = found["detail"] if detail is None else detail
        of = self.folder(found, detail, fresh)
        if of is None:
            return {"again": True}
        heard = {r for song in of.each["files"].values() for r in song["recordings"]}
        library = self.libraries.found(int(found["library"]))
        assert library is not None
        before = detail.get("loose") or {}
        # How many stayed the last time, as a file of their name is where they would have gone.
        taken = before.get("taken") if before.get("went") == len(of.done) else None
        rows = summed(of.each, of.piles)
        faults = detail.get("faults") or {}
        rows["piles"] = [{**p, "fault": faults.get(p["key"])} for p in rows["piles"]]
        if rows["loose"]:
            rows["loose"]["fault"] = faults.get(LOOSE)
        return {
            **rows,
            **({"taken": taken} if taken else {}),
            "went": len(of.done),
            "aside": len(of.aside),
            "on": len(of.asked),
            "by": self._by(library, str(found["folder"]), heard, fresh),
        }

    def _by(
        self, library: Mapping[str, Any], folder: str, heard: Collection[str], fresh: bool
    ) -> list[Any]:
        """What the rows were worked out by, beside the folder itself: which of its recordings
        the library has, with their albums, which its albums miss, and which of its files are
        damaged and stay, as one number each; the profile's limits; and how they are said."""
        home = self._there(library, fresh)
        have = sorted((r, *sorted(home.shelf[r])) for r in home.shelf.keys() & heard)
        miss = sorted(home.missing.intersection(heard))
        hurt = sorted(self.marks(int(library["id"])).of(folder))
        marks = [zlib.crc32(repr(each).encode()) for each in (have, miss, hurt)]
        return [FORM, *marks, *self.limits(int(library["id"]))]

    def refresh(self, number: int, fresh: bool = False) -> dict[str, Any]:
        """A folder's rows worked out again, and kept. Whatever is on it goes on."""
        self._heard.pop(number, None)
        loose: dict[str, Any] = {}
        for _ in range(3):
            found = self.proposals.get(number)
            if found is None or not (found["detail"] or {}).get("loose"):
                return {}
            loose, asked = self.summed(found, fresh=fresh), self.asked(found["detail"])
            went_to = found["detail"].get("went_to")
            nothing = "piles" in loose and not rows_of(loose) and not asked
            over = None
            if fresh and nothing and went_to and found["state"] == "review":
                over = {"added": True, "copied": list(went_to.values())[-1]}
            if self.proposals.keep_rows(found, loose, asked, over):
                break  # else something came to it meanwhile, and it is worked out once more
        return loose

    def not_written(self, library: int, folder: str, job: int, why: str) -> None:
        """What a job was to write of a folder wasn't written: its rows are listed again, and say
        why (faults, by the row) until they are asked for once more."""
        found = self.proposals.find(library, folder)
        if found is None:
            return
        now = {k: v for k, v in found["detail"].items() if k not in ("was", "at", HELD_BY)}
        asked = dict(now.get("asked") or {})
        files = set(asked.pop(str(job), ()))
        detail = {**now, "asked": asked or None}
        state = "review" if found["state"] == "applying" else found["state"]
        of = self.folder(found, detail) if state == "review" else None
        if of is not None:
            rows = [r.key for r in of.piles.rows if files.intersection(r.names)]
            rows += [LOOSE] if files.intersection(of.piles.singles) else []
            detail["faults"] = {**(now.get("faults") or {}), **dict.fromkeys(rows, why)}
        self.proposals.set_state(found["id"], state, detail)
        self.refresh(found["id"])

    # All of a library's --------------------------------------------------------------------

    def _of(self, number: int, updated: str) -> frozenset[str]:
        kept = self._heard.get(number)
        if kept is None or kept[0] != updated:
            files = (self.proposals.found(number) or {}).get("files") or {}
            kept = (updated, frozenset(r for s in files.values() for r in s["recordings"]))
            self._heard[number] = kept
        return kept[1]

    def stale(self, library: Mapping[str, Any]) -> list[int]:
        """The folders whose rows are to be worked out again: an earlier version kept none, the
        library has others of their songs by now, a damaged one is to go after all, or a job of
        theirs is no more; and those with nothing to do, to be done with."""
        out = []
        for one in self.proposals.loose(int(library["id"])):
            number, loose, asked = one["id"], one["loose"], one["asked"]
            if loose.get("again"):
                continue
            old = "piles" not in loose or self.asked({"asked": asked}) != asked
            if old or (one["over"] and not rows_of(loose) and not asked):
                out.append(number)
                continue
            heard = self._of(number, one["updated"])
            if self._by(library, one["folder"], heard, True) != loose.get("by"):
                out.append(number)
        return out

    def keep_up(self, library: Mapping[str, Any]) -> None:
        """Every folder's rows as they are to be now."""
        for number in self.stale(library):
            self.refresh(number, fresh=True)

    def to_do(self, detail: Mapping[str, Any]) -> int:
        """How many rows Identify has to do of a folder."""
        return rows_of(detail.get("loose"))
