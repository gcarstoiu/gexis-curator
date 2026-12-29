# SPDX-License-Identifier: GPL-3.0-or-later
"""What is kept of a folder of loose tracks beside what was found for its songs (decision 0129):
its rows in Identify (piles.py), worked out anew when something was said of it, some of it went
or came back, or the library got songs it has too. Kept with its proposal, in detail:

- loose: the rows (piles.summed), how many of its files went, are damaged and set aside, or are on
  their way, and what they were worked out by (by);
- says: what the user said of it (piles.Says);
- asked: the jobs that are to write some of it, each with those files;
- done: the files that went, each with its job."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .choosing import there
from .damage import Marks
from .jobs import Jobs
from .library import Libraries
from .loose import Limits
from .piles import Piles, Shelf, Sound, piled, rows_of, summed
from .proposals import Proposals
from .twice import Track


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

    @property
    def missing(self) -> set[str]:
        return {str(t["recording"]) for a in self.lacking for t in a["missing"]}


@dataclass
class LooseBook:
    proposals: Proposals
    libraries: Libraries
    jobs: Jobs
    limits: Callable[[int], Limits]
    # The albums of a library that miss tracks, and where each of its albums is shown.
    lacking: Callable[[int], list[dict[str, Any]]]
    places: Callable[[int], dict[str, str]]
    # What of a folder is damaged and stays (decision 0127).
    marks: Callable[[int], Marks]
    # What each library has and lacks, with what it was read at.
    _shelves: dict[int, _Library] = field(default_factory=dict)
    # The recordings of each folder's songs, by its proposal and when that was changed last.
    _heard: dict[int, tuple[str, frozenset[str]]] = field(default_factory=dict)

    # What the library has ------------------------------------------------------------------

    def _there(self, library: Mapping[str, Any]) -> _Library:
        """What the library this one's music goes to has: of the albums Library shows."""
        home, number = int(self.libraries.landing(dict(library))["id"]), int(library["id"])
        mark = f"{self.libraries.summed(home)}|{self.proposals.counts(home)[1]}"
        kept = self._shelves.get(number)
        if kept is None or kept.mark != mark:
            places = self.places(home)
            of = {p: a for a, pieces in self.libraries.discs(home).items() for p in pieces}
            out: dict[str, set[str]] = {}
            for folder, recording, group in self.libraries.conn.execute(
                "SELECT folder, json_extract(tags, '$.mb_trackid'),"
                " json_extract(tags, '$.mb_releasegroupid') FROM files"
                " WHERE library_id = ? AND error IS NULL",
                (home,),
            ):
                if recording and places.get(of.get(folder, folder)) == "library":
                    out.setdefault(str(recording), set()).add(str(group or ""))
            shelf = {r: frozenset(groups) for r, groups in out.items()}
            kept = self._shelves[number] = _Library(mark, shelf, self._missing(library))
        return kept

    def _missing(self, library: Mapping[str, Any]) -> list[dict[str, Any]]:
        """The albums in the library this one's music goes to that miss tracks (homes_of). An
        album is named from the folder the files are written under (to): one outside it can't get
        any."""
        landing = self.libraries.landing(dict(library))
        target = Path(library.get("copy_to") or library["folder"])
        out = []
        for album in self.lacking(int(landing["id"])):
            at = Path(landing["folder"]) / album["folder"]
            if at.is_relative_to(target):
                relative = at.relative_to(target).as_posix()
                out.append({**album, "to": "" if relative == "." else relative})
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
        self, found: dict[str, Any], detail: Mapping[str, Any] | None = None
    ) -> Folder | None:
        """A folder of loose tracks, with its rows; None for one looked at by a version that
        didn't keep how each song was recognised. detail: what is to be kept of it."""
        each = self.proposals.found(found["id"])
        if not each or "files" not in each:
            return None
        detail = found["detail"] if detail is None else detail
        number, name = int(found["library"]), str(found["folder"])
        library = self.libraries.found(number)
        if library is None:
            return None
        done = dict(detail.get("done") or {})
        on = {f for files in self.asked(detail).values() for f in files}
        marked = self.marks(number).of(name)
        left = there(each, done)
        aside = [n for n in left if n in marked]
        names = [n for n in left if n not in marked and n not in on]
        sound, home = self._sound(number, name), self._there(library)
        piles = piled(
            each,
            self.limits(number),
            names,
            detail.get("says") or {},
            home.shelf,
            sound,
            home.lacking,
            [*done, *on],
        )
        return Folder(found, each, piles, sound, done, aside, on)

    def summed(
        self, found: dict[str, Any], detail: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        """What Identify's rows say of it."""
        detail = found["detail"] if detail is None else detail
        of = self.folder(found, detail)
        if of is None:
            return {"again": True}
        heard = {r for song in of.each["files"].values() for r in song["recordings"]}
        library = self.libraries.found(int(found["library"]))
        assert library is not None
        return {
            **summed(of.each, of.piles, detail.get("says") or {}),
            "went": len(of.done),
            "aside": len(of.aside),
            "on": len(of.asked),
            "by": self._by(library, heard),
        }

    def _by(self, library: Mapping[str, Any], heard: Collection[str]) -> list[Any]:
        """What the rows were worked out by, beside the folder itself: how many of its
        recordings the library has, and how many its albums miss; and the profile's limits."""
        home = self._there(library)
        have, miss = len(home.shelf.keys() & heard), len(home.missing.intersection(heard))
        return [have, miss, *self.limits(int(library["id"]))]

    def refresh(self, number: int) -> dict[str, Any]:
        """A folder's rows worked out again, and kept. Whatever is on it goes on."""
        self._heard.pop(number, None)
        loose: dict[str, Any] = {}
        for _ in range(3):
            found = self.proposals.get(number)
            if found is None or not (found["detail"] or {}).get("loose"):
                return {}
            loose = self.summed(found)
            if self.proposals.keep_rows(found, loose, self.asked(found["detail"])):
                break  # else something came to it meanwhile, and it is worked out once more
        return loose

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
        library has more or fewer of their songs by now, or a job of theirs is no more."""
        out = []
        for number, updated, loose, asked in self.proposals.loose(int(library["id"])):
            if loose.get("again"):
                continue
            if "piles" not in loose or (loose.get("on") and not self.asked({"asked": asked})):
                out.append(number)
                continue
            if self._by(library, self._of(number, updated)) != loose.get("by"):
                out.append(number)
        return out

    def keep_up(self, library: Mapping[str, Any]) -> None:
        """Every folder's rows as they are to be now."""
        for number in self.stale(library):
            self.refresh(number)

    def to_do(self, detail: Mapping[str, Any]) -> int:
        """How many rows Identify has to do of a folder."""
        return rows_of(detail.get("loose"))
