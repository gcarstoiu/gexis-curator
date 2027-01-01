# SPDX-License-Identifier: GPL-3.0-or-later
"""A mixed folder's screen (decisions 0129 and 0130): what each group of its files holds, what
the user changes of it, and writing them, each asked for by itself and written by a job of its
own. And a library's own choice of what becomes of single tracks (decision 0097).

A group asked for is noted with its folder at once, and is no longer listed. Its job asks
MusicBrainz for what the release changes in the files, where that isn't known yet, and writes
it (jobs.FINDS, as Library's actions do), so that several can be asked for one after another."""

from __future__ import annotations

import asyncio
import copy
import logging
import re
import time
import zlib
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from aiohttp import web

from . import came, laid, wider
from .alone import alone
from .apply import APPLY_KEY, ApplyService
from .arranging import ALBUMS, TOGETHER, VARIOUS, WAYS, arranged, natural
from .body import NO_LIBRARY, NO_PROPOSAL, UNEXPECTED, album_is, read_json, refuse
from .choosing import Choices, there, unsure
from .counting import BROKEN_SAYS
from .damage import HELD
from .db import whole
from .finding import look_up
from .jobs import Hooks, Step, plain
from .loose import plain as plain_title
from .loose import release_of
from .loose_rows import LOOSE, Folder, LooseBook
from .matching import _MBID
from .one_go import HELD_BY, start
from .piles import (
    ALBUM,
    ASK,
    HOME,
    KEPT,
    OWN,
    Pile,
    album_of,
    could_be,
    marked,
    their_own,
    titled,
    under,
)
from .players import ID3_DEFAULT
from .proposals import TEMPLATE, MatchService

log = logging.getLogger(__name__)

# A group that stays as another folder's goes: the folder's proposal, the group's key, why, and
# the folder and the key of the group that goes.
Twin = tuple[int, str, str, tuple[str, str]]

NOT_SORTED = (
    "the tracks of that folder haven’t been looked at one by one yet. Identify the folder "
    "again first."
)
NOT_FOUND = "MusicBrainz has no album that song is on, so it can’t be filed. Choose another."
OTHER = "the folder has changed since this was opened. Close it and open it again."
WAITS = (
    "what is kept together here is one collection from then on, with all that is left in the "
    "folder. Use the albums in it first, or make them single songs, and take all of its songs."
)
NOTHING = "None of its songs fits what was chosen."
CHANGED = "Some of its files were changed, or are gone, since it was asked for."
# How many files are written beside what else the user waits for; more get a queue of their own,
# as copying them takes long.
QUICK = 100
# What the user can say of a file; None takes it back.
SAID = ("right", "asis", "left")
# A single song that is to stay while the others go.
STAY = "stay"
# How many of the albums a single song is on it can be told to go into.
ALBUMS_SHOWN = 6
# How long after the last request for a folder the versions of its next groups are asked for:
# the user is still choosing, and each choice would only make that work old.
AHEAD_AFTER = 2.0


@dataclass
class SortService:
    apply: ApplyService
    matches: MatchService
    book: LooseBook
    # The look-ups of an album's versions that go on now, by the folder's proposal and the
    # album: a second request for the same waits for that one. And, by proposal, the task that
    # asks for the versions of the groups after the one opened, in the background.
    looking: dict[tuple[int, str], asyncio.Future[tuple[int, str] | None]] = field(
        default_factory=dict
    )
    ahead: dict[int, asyncio.Future[None]] = field(default_factory=dict)
    # When each folder was last asked for a group (monotonic seconds).
    asked_at: dict[int, float] = field(default_factory=dict)

    # The versions of the groups after the one opened ----------------------------------------

    def look_ahead(
        self, request: web.Request, library: dict[str, Any], of: Folder, key: str
    ) -> None:
        """After a group was answered, in the background and on a worker of their own: the
        versions of the next two groups of the list that lack them, so that opening the next
        is at once. Nothing of it is told to the user."""
        number = of.found["id"]
        self.asked_at[number] = time.monotonic()
        if len(self.asked_at) > 64:
            del self.asked_at[next(iter(self.asked_at))]
        rows = of.piles.rows
        here = next((i for i, p in enumerate(rows) if p.key == key), None)
        if here is None or number in self.ahead:
            return
        done = of.each.get("versions") or {}
        later = (p.of for p in rows[here + 1 :] if p.kind in (ALBUM, ASK) and p.of not in done)
        wanted = list(dict.fromkeys(later))[:2]
        if not wanted:
            return
        task = asyncio.ensure_future(self._ahead(request, library, number, wanted))
        self.ahead[number] = task

        def over(done: asyncio.Future[None]) -> None:
            if self.ahead.get(number) is done:
                del self.ahead[number]

        task.add_done_callback(over)

    async def _ahead(
        self, request: web.Request, library: dict[str, Any], number: int, wanted: list[str]
    ) -> None:
        asked = False
        try:
            while (wait := AHEAD_AFTER - (time.monotonic() - self.asked_at[number])) > 0:
                await asyncio.sleep(wait)
            for album in wanted:
                of = await asyncio.to_thread(_again, self, number)
                if of is None or of.found["state"] not in ("review", "applying"):
                    return
                if album not in (of.each.get("versions") or {}):
                    asked = True
                    await _look(request, library, of, album, ahead=True)
        except Exception:
            log.debug("Versions asked ahead weren't read", exc_info=True)
        finally:
            # The rows are worked out once for all that was kept, not after each album.
            if asked:
                await asyncio.shield(asyncio.to_thread(self.book.refresh, number))

    async def stop(self) -> None:
        """The service stops: what is asked for ahead, and what waits for it, ends."""
        tasks: list[asyncio.Future[Any]] = [*self.ahead.values(), *self.looking.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # What a job is to write ----------------------------------------------------------------

    def spec(
        self,
        library: Mapping[str, Any],
        of: Folder,
        rows: Sequence[Mapping[str, Any]],
        songs: Collection[str],
        way: str,
    ) -> dict[str, Any] | str:
        """What becomes of the files of these rows, and of these single songs, which go this
        way; or why it can't be."""
        out: dict[str, Any] = {"albums": [], "singles": {}, "along": [], "homes": [], "twice": []}
        out |= {"rows": [str(r.get("key")) for r in rows], "songs": bool(songs), "after": {}}
        # What each group asked for is, to tell what came of it (came.py).
        out["groups"] = []
        files, says = of.each["files"], of.found["detail"].get("says") or {}
        for asked in rows:
            pile = of.piles.row(str(asked.get("key")))
            if pile is None or pile.kind == OWN:
                return OTHER
            # Its tracks may have become known since it was listed: the same files as the same
            # release are what was asked for.
            if asked.get("mark", marked(pile)) not in (marked(pile), marked(pile, pairs=False)):
                return OTHER
            title = titled(of.each, pile)
            names = [*pile.files]
            of_tracks: int | None = None
            if pile.kind == HOME:
                out["homes"].append(dict(pile.home or {}))
                names = [str(t["file"]) for t in (pile.home or {}).get("tracks") or []]
            elif pile.kind == KEPT:
                out["kept"] = True
                limits = self.apply.limits(int(library["id"]))
                right = says.get("right") or ()
                names = []
                for n in pile.files:
                    if n in files and (n in right or not unsure(files[n], limits)):
                        out["singles"][n] = [TOGETHER, files[n]["of"]]
                        names.append(n)
                    else:
                        # Not sure enough of: part of the folder that is kept, with its tags as
                        # they are, where the files are copied and where they lie.
                        out["along"].append(n)
                        names.append(n)
            elif not pile.files:
                return NOTHING
            else:
                out["albums"].append([pile.release, pile.files, pile.pairs()])
                of_tracks = pile.tracks(of.each)
                # On none of its tracks: single songs from here on.
                out["after"] = {
                    "rest": [*out["after"].get("rest", []), *pile.rest],
                    "twice": {**out["after"].get("twice", {}), **pile.twice},
                }
            whole = pile.kind in (ALBUM, ASK) and pile.whole(of.each)
            out["groups"].append(
                came.group(
                    pile.key,
                    pile.kind,
                    title.get("title"),
                    title.get("artist"),
                    names,
                    of_tracks,
                    whole,
                )
            )
            out["twice"] += pile.twice
        own = {f: key for pile in of.piles.rows for f, key in pile.own.items()}
        for n in songs:
            to = _went_to(of, n)
            if n in of.piles.ready or n in own:
                key = of.piles.ready.get(n) or own[n]
                out["singles"][n] = list(to) if to and to != STAY else [way, key]
            elif n in of.piles.asis:
                out["along"].append(n)
            else:
                return OTHER
        if songs:
            some = [n for n in songs if n in out["singles"] or n in out["along"]]
            out["groups"].append(came.group(came.SONGS, "songs", None, None, some, None, False))
        together = any(w == TOGETHER for w, _ in out["singles"].values())
        if together and not library["copy_to"]:
            # The folder is one collection from then on, with whatever is left in it.
            ready = set(of.piles.ready) - set(songs)
            if of.asked or len(of.piles.rows) > len(rows) or ready:
                return WAITS
        return out

    def ask(
        self,
        library: Mapping[str, Any],
        specs: Mapping[str, tuple[int, Any]],
        twins: Sequence[Twin] = (),
    ) -> int:
        """A job that writes them, by their folders, each with its proposal and what becomes of
        its files (spec); each is on its way from here. Not a folder
        something came to since it was read, which has these on their way already or is no more
        to be sorted out; 0 where that is all of them. twins: why some groups stay, told with
        the rest: a folder's faults and its asked files are kept in one write, and the lists of
        all are worked out once when the last is done."""
        with self.matches.proposals.together():
            job, told = self._ask(library, specs, twins)
            # Those of a folder that wasn't asked for, or that something came to meanwhile.
            self.told_twins([t for t in twins if t[0] not in told])
        return job

    def _ask(
        self,
        library: Mapping[str, Any],
        specs: Mapping[str, tuple[int, Any]],
        twins: Sequence[Twin],
    ) -> tuple[int, set[int]]:
        """ask, and the folders (by proposal) whose twins were told with what was asked."""
        told: set[int] = set()
        going = {
            folder: [
                *(f for _, fs, _ in spec["albums"] for f in fs),
                *spec["singles"],
                *spec["along"],
                *(t["file"] for h in spec["homes"] for t in h["tracks"]),
                *spec["twice"],
            ]
            for folder, (_, spec) in specs.items()
        }
        params: dict[str, Any] = {
            "rows": sum(len(s["albums"]) + len(s["homes"]) for _, s in specs.values()),
            "songs": sum(
                len(s["singles"]) + len(s["along"]) for _, s in specs.values() if not s.get("kept")
            ),
            # Folders kept together, each one collection, and their files.
            **(
                {
                    "kept": [
                        len(s["singles"]) + len(s["along"])
                        for _, s in specs.values()
                        if s.get("kept")
                    ]
                }
                if any(s.get("kept") for _, s in specs.values())
                else {}
            ),
            **({"moves": True} if library["mode"] == "move" and library["copy_to"] else {}),
            **({"copies": True} if library["mode"] == "copy" and library["copy_to"] else {}),
        }
        store = self.matches.proposals
        with whole(store.conn):
            now = {folder: store.get(number) for folder, (number, _) in specs.items()}
            specs = {f: s for f, s in specs.items() if self._still(now[f], going[f])}
            if not specs:
                return 0, told
            params["sort"] = {folder: spec for folder, (_, spec) in specs.items()}
            many = sum(len(going[folder]) for folder in specs) > QUICK
            job = start(self.apply.jobs, int(library["id"]), "sort", list(specs), params, not many)
            for folder in specs:
                found = now[folder]
                assert found is not None
                asked = {**self.book.asked(found["detail"]), str(job): sorted(going[folder])}
                spec = specs[folder][1]
                keys = {*(spec.get("rows") or []), *([LOOSE] if spec.get("songs") else [])}
                faults = found["detail"].get("faults") or {}
                faults = {k: why for k, why in faults.items() if k not in keys}
                if its := [t for t in twins if t[0] == found["id"]]:
                    told.add(found["id"])
                after = {**(found["detail"].get("after") or {}), str(job): spec.get("after")}
                detail = {**found["detail"], "asked": asked, "faults": faults or None}
                detail["after"] = {j: fs for j, fs in after.items() if fs} or None
                store.set_state(found["id"], found["state"], _with_twins(detail, its))
        for number, _ in specs.values():
            self.book.refresh(number)
        return job, told

    def firsts(
        self, of: Folder, seen: dict[str, tuple[str, str]], twins: list[Twin]
    ) -> list[dict[str, str]]:
        """The groups of a folder that are whole and go: one whose release goes from another
        folder of the same press already isn't asked for, and is told so (twins, by the folder's
        proposal and the group's key). seen: each release, with the folder and the group it
        goes from."""
        out = []
        for pile in of.piles.rows:
            if not pile.whole(of.each):
                continue
            folder = str(of.found["folder"])
            if pile.release and seen.setdefault(pile.release, (folder, pile.key))[0] != folder:
                from_, key = seen[pile.release]
                twins.append((int(of.found["id"]), pile.key, came.twin(from_), (from_, key)))
            else:
                out.append({"key": pile.key})
        return out

    def told_twins(self, twins: Sequence[Twin]) -> None:
        """Why a group stays that goes from another folder: said where it is, until that goes
        no more (loose_rows.LooseBook.twinned). Each folder in one write, and its rows worked out
        once, whatever the number of its groups."""
        store = self.matches.proposals
        said: dict[int, list[Twin]] = {}
        for twin in twins:
            said.setdefault(twin[0], []).append(twin)
        with store.together():
            for number, groups in said.items():
                with whole(store.conn):
                    found = store.get(number)
                    if found is None or found["state"] not in ("review", "applying"):
                        continue
                    detail = _with_twins(found["detail"], groups)
                    store.set_state(number, found["state"], detail)
                self.book.refresh(number)

    def keep_together(self, library: Mapping[str, Any], of: Folder) -> dict[str, Any] | None:
        """A folder of a library cleaned in place that is kept together as it is: it is a
        collection of the library's, with no job, as nothing is written. Its rows then; None
        where it changed meanwhile."""
        store = self.matches.proposals
        folder = str(of.found["folder"])
        with whole(store.conn):
            found = store.get(of.found["id"])
            if found is None or found["state"] != "review" or self.book.asked(found["detail"]):
                return None
            seen = self.apply.libraries.signature(int(library["id"]), folder)
            detail = {**found["detail"], "added": True, "collection": True, "seen": seen}
            store.set_state(found["id"], "applied", detail)
            self.apply.libraries.hint(int(library["id"]), folder, "loose", True)
        return store.known(int(library["id"]), folder).get("loose")

    def _still(self, found: Mapping[str, Any] | None, files: Collection[str]) -> bool:
        """Whether these files of a folder can be asked for as it is now."""
        if found is None or found["state"] not in ("review", "applying"):
            return False
        detail = found["detail"]
        on = {f for some in self.book.asked(detail).values() for f in some}
        return not {*(detail.get("done") or {}), *on}.intersection(files)

    # The job, folder by folder -------------------------------------------------------------

    def _spec(self, job: Mapping[str, Any], folder: str) -> dict[str, Any]:
        spec = dict((job["params"].get("sort") or {}).get(folder) or {})
        # One asked for by version 0.1.0-rc.36 doesn't say which track each file is.
        return {**spec, "albums": [[*a, None][:3] for a in spec.get("albums") or []]}

    def _at(self, job: Mapping[str, Any], folder: str) -> tuple[Any, Any, Any]:
        """The library, the folder's proposal while it still holds what was asked for, and what
        was found for its songs."""
        library = self.apply.libraries.found(int(job["params"]["library"]))
        found = self.matches.proposals.find(int(job["params"]["library"]), folder)
        each = self.matches.proposals.found(found["id"]) if found else None
        if library is None or found is None or found["state"] != "review":
            return library, None, None
        spec = self._spec(job, folder)
        files = {f for _, fs, _ in spec["albums"] for f in fs} | set(spec["singles"])
        done = found["detail"].get("done") or {}
        if not each or "files" not in each or not files <= {*there(each, done)}:
            return library, None, None
        return library, found, each

    def _lacking(self, spec: Mapping[str, Any], each: Mapping[str, Any]) -> dict[str, list[str]]:
        """The files whose tags by the release they go to aren't known yet, by the release: not as
        the track each is there."""
        at: dict[tuple[str, str], list[int]] = {}
        # Asked before, and on no track of it.
        none = {(r, f) for r, fs in (each.get("none") or {}).items() for f in fs}
        for release, changes in each["changes"].items():
            for c in changes:
                names = c.get("names") or {}
                spot = [int(names.get("disc") or 1), int(names.get("track") or 0)]
                at[(release, c["file"])] = spot
        out: dict[str, list[str]] = {}
        for release, files, pairs in spec["albums"]:
            lacks = [
                f
                for f in files
                if (pairs is None and (release, f) not in at and (release, f) not in none)
                or (pairs is not None and at.get((release, f)) != list(pairs[f]))
            ]
            if lacks:
                out.setdefault(str(release), []).extend(lacks)
        for file, (_, key) in spec["singles"].items():
            if key not in each["albums"]:
                continue  # an album found no more: nothing to look up for it
            release = release_of(each["albums"][key], file)
            if (release, file) not in at and (release, file) not in none:
                out.setdefault(release, []).append(file)
        return out

    def _pairs(self, spec: Mapping[str, Any]) -> dict[str, dict[str, list[int]]]:
        """Which track of its release each file is, where that is known, by the release."""
        out: dict[str, dict[str, list[int]]] = {}
        for release, _, pairs in spec["albums"]:
            if pairs is not None:
                out.setdefault(str(release), {}).update(pairs)
        return out

    def hooks(self) -> Hooks:
        def known(job: dict[str, Any], folder: str) -> Any:
            _, found, each = self._at(job, folder)
            if found is None:
                return {"gone": True}
            return None if self._lacking(self._spec(job, folder), each) else {}

        def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
            library, _, each = self._at(job, folder)
            spec = self._spec(job, folder)
            lacking = self._lacking(spec, each)
            return {
                **self.matches.params(library, folder),
                "root": library["folder"],
                "sort": None,
                "wanted": lacking,
                "pairs": self._pairs(spec),
                "songs": _heard(each, {f for fs in lacking.values() for f in fs}),
            }

        def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
            library, found, each = self._at(job, folder)
            number = int(job["params"]["library"])
            if outcome != "done":
                self.book.not_written(number, folder, job["id"], plain(str(detail)))
                return detail
            if found is None or detail.get("gone"):
                groups = self.book.not_written(number, folder, job["id"], CHANGED)
                return {
                    "state": "not applied",
                    "reason": CHANGED,
                    "code": "gone",
                    **({"groups": groups} if groups is not None else {}),
                }
            spec = self._spec(job, folder)
            if detail:
                asked, by_hand = self._lacking(spec, each), self._pairs(spec)
                # As the tracks the user gave them, they are for this once.
                of = {r: cs for r, cs in detail["changes"].items() if r not in by_hand}
                alone = {r: fs for r, fs in asked.items() if r not in by_hand}
                read = {r: ts for r, ts in (detail.get("lists") or {}).items() if r not in by_hand}
                known_now = _taken_up(each, {"changes": of, "lists": read}, alone)
                self.matches.proposals.keep_found(found["id"], known_now)
                each = _taken_up(each, detail, asked)
            chosen = self._arranged(library, found, each, spec)
            if not chosen["changes"]:
                said = self._left_over(spec, chosen)
                groups = self.book.not_written(number, folder, job["id"], NOTHING, said)
                return {
                    "state": "not applied",
                    "reason": NOTHING,
                    "code": "other",
                    **({"groups": groups} if groups is not None else {}),
                }
            self.matches.proposals.choose(found["id"], chosen)
            # Written from Identify, it settles what the last look-up couldn't.
            settled = {"pick_error": None, "look_failed": None}
            held = {"was": "review", "at": "identify", HELD_BY: job["id"]}
            now = {**found["detail"], **settled, **held}
            self.matches.proposals.set_state(found["id"], "applying", now)
            return {"state": "proposed"}

        def then(job: dict[str, Any], folder: str, detail: Any) -> list[Step]:
            ready = (detail or {}).get("state") == "proposed"
            return [Step({**job, "kind": "apply"}, folder)] if ready else []

        return Hooks(prepare=prepare, record=record, known=known, then=then)

    def _arranged(
        self,
        library: dict[str, Any],
        found: Mapping[str, Any],
        each: Mapping[str, Any],
        spec: Mapping[str, Any],
    ) -> dict[str, Any]:
        landing = self.apply.libraries.landing(library)
        forms, _ = self.matches.forms(library)
        joins, last = self._collection(library, found)
        albums, not_whole = self._on_tracks(each, spec)
        choices = Choices(
            [(r, fs) for r, fs, _ in albums],
            {f: (way, key) for f, (way, key) in spec["singles"].items()},
            list(spec["along"]),
            {},
        )
        usual = str(found["folder"]).rsplit("/", 1)[-1] or str(library["name"])
        chosen = arranged(
            each,
            choices,
            # What is kept together joins the collection others of the folder went to.
            joins or usual,
            str(found["folder"]),
            str(landing.get("template") or TEMPLATE),
            forms,
            (landing.get("id3") or ID3_DEFAULT) == "2.3",
            spec["homes"],
            last,
        )
        # Of these, the albums that weren't whole after all aren't written at all (came.py).
        chosen["loose"]["not_whole"] = not_whole
        return chosen

    def _on_tracks(
        self, each: Mapping[str, Any], spec: Mapping[str, Any]
    ) -> tuple[list[list[Any]], list[str]]:
        """The albums to write with the files that are each on a track of their own of the release
        by what its look-up said, where the user didn't open it and say; and the groups asked for
        as whole that aren't so, which go not at all."""
        by_files = {
            frozenset(g["files"]): g for g in spec.get("groups") or () if g["kind"] in (ALBUM, ASK)
        }
        out: list[list[Any]] = []
        not_whole: list[str] = []
        for release, files, pairs in spec["albums"]:
            if pairs is not None:
                out.append([release, files, pairs])
                continue
            at: dict[tuple[int, int], str] = {}
            for change in sorted(
                each["changes"].get(release) or (), key=lambda c: natural(c["file"])
            ):
                names = change.get("names") or {}
                at.setdefault(
                    (int(names.get("disc") or 1), int(names.get("track") or 0)), change["file"]
                )
            mine = [f for f in files if f in at.values()]
            asked = by_files.get(frozenset(files))
            if asked is not None and asked["whole"] and len(mine) < len(files):
                not_whole.append(asked["key"])
                continue
            out.append([release, mine, None])
        return out, not_whole

    def _left_over(
        self, spec: Mapping[str, Any], chosen: Mapping[str, Any]
    ) -> list[dict[str, Any]]:
        """What came of each group asked for where none of it is written: its files are on no track
        of the release, or it wasn't whole. None of a job an earlier version was asked for."""
        groups = spec.get("groups") or []
        stays = {f: (came.TRACKLESS, "") for g in groups for f in g["files"]}
        return came.compared(groups, {}, stays, chosen["loose"].get("not_whole") or ())

    def _collection(self, library: dict[str, Any], found: Mapping[str, Any]) -> tuple[str, int]:
        """What a collection some of the folder's songs went to before is called, and the highest
        number in it; with none, "" and 0."""
        landing = self.apply.libraries.landing(library)
        if landing["id"] == library["id"]:
            return "", 0  # the folder itself, whose files say their numbers
        at = self.apply.libraries.inside(library, str(found["folder"]))
        theirs = self.matches.proposals.find(landing["id"], at) or {}
        if not (theirs.get("detail") or {}).get("collection"):
            return "", 0
        files = (self.apply.libraries.album(landing["id"], at) or {}).get("files") or []
        tags = [t for f in files if (t := f.get("tags") or {}).get("album")]
        loose = (theirs.get("chosen") or {}).get("loose")
        name = str((loose or {}).get("name") or "")
        if loose is None:
            # One an earlier version copied is known by its files alone.
            names = Counter(str(t["album"]) for t in tags if t.get("albumartist") == VARIOUS)
            name = names.most_common(1)[0][0] if names else ""
        numbers = [int(t.get("track") or 0) for t in tags if t["album"] == name]
        return (name, max(numbers)) if numbers else ("", 0)


SORT_KEY = web.AppKey("sort", SortService)


def _heard(each: Mapping[str, Any], files: Collection[str]) -> dict[str, dict[str, Any]]:
    """The recordings these files were heard as; none for one no one knew."""
    known = each["files"]
    return {f: {"recordings": known[f]["recordings"] if f in known else []} for f in files}


def _taken_up(
    each: Mapping[str, Any], answer: Mapping[str, Any], asked: Mapping[str, Collection[str]]
) -> dict[str, Any]:
    """What was found for a folder, with what releases change in its files; and which of the
    files asked about (asked, by the release) are on none of their tracks."""
    changes, none = dict(each["changes"]), dict(each.get("none") or {})
    for release, cs in (answer.get("changes") or {}).items():
        came = {c["file"] for c in cs}
        changes[release] = [*(c for c in changes.get(release, []) if c["file"] not in came), *cs]
        none[release] = sorted({*none.get(release, ()), *asked.get(release, ())} - came)
    # The tracks of the releases it read: what an album's versions are made of until they are asked.
    lists = {**(each.get("lists") or {}), **(answer.get("lists") or {})}
    return {**each, "changes": changes, "none": none, **({"lists": lists} if lists else {})}


def _went_to(of: Folder, name: str) -> Any:
    """Where the user said a single song goes (says["to"]): not where that is an album found no
    more, or one the song isn't on now; it is a single song as any then."""
    to = ((of.found["detail"].get("says") or {}).get("to") or {}).get(name)
    return to if to in (None, STAY) or _is_to(of, [name], to) else None


def marked_songs(of: Folder, songs: Collection[str], way: str) -> int:
    """These single songs as they are shown: where each goes."""
    return zlib.crc32(repr([way, sorted((n, str(_went_to(of, n))) for n in songs)]).encode())


# Asked by the screens ----------------------------------------------------------------------


def _found(
    request: web.Request, done: bool = False
) -> tuple[dict[str, Any], Folder] | web.Response:
    """The folder asked about and its library; done: also one with nothing left to do."""
    service = request.app[SORT_KEY]
    found = service.matches.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    library = service.apply.libraries.found(found["library"])
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    # While a job writes some of it, the rest can be asked for too.
    mine = found["state"] == "applying" and found["detail"].get(HELD_BY)
    if found["state"] in ("working", "editing", "applying") and not mine:
        return refuse("state", album_is(found["state"]), 409, state=found["state"])
    if not service.matches.is_loose(found):
        return refuse("sorted", NOT_SORTED, 409)
    if found["state"] not in ("review", "applying") and not (
        done and found["detail"].get("copied")
    ):
        return refuse("state", "that folder is in Library already. Reload the page.", 409)
    if found["detail"]["loose"].get("broken"):
        return refuse("broken", BROKEN_SAYS, 409)

    def opened() -> Folder | Literal[False] | None:
        return service.book.folder(found, fresh=True)

    def unopened(_: Exception) -> Folder | Literal[False] | None:
        return False

    of = alone(
        opened,
        unopened,
        log,
        "A mixed folder couldn't be opened",
        found["library"],
        found["folder"],
    )
    if of is False:
        return refuse("broken", BROKEN_SAYS, 409)
    if of is None:
        return refuse("sorted", NOT_SORTED, 409)
    if found["folder"] in service.apply.marks(library["id"]).whole:
        return refuse("damaged", HELD, 409)
    return library, of


def _song(of: Folder, name: str) -> dict[str, Any]:
    """A single song as the lists show it: what it is, and the album it is from."""
    song = of.each["files"].get(name)
    if song is None:
        return {"file": name, "title": None, "artist": None, "album": None}
    key = of.piles.ready.get(name) or song["of"]
    return {
        "file": name,
        **{k: song.get(k) for k in ("title", "artist")},
        "album": (of.each["albums"].get(key) or {}).get("title"),
        "found": song["how"] == "found",
        # Its sound says one song, its own title another: both are told, and either is taken.
        "against": {"sound": song.get("title"), "tags": song["against"]}
        if song.get("against")
        else None,
    }


def _goes(of: Folder, name: str, key: str) -> dict[str, Any]:
    """A single song that can go: where the user said, if anywhere of its own; and the albums it
    is on, the one it is taken to be from first."""
    albums = of.each["albums"]
    on = [
        k
        for k, a in albums.items()
        if k != key and any(name in row["files"] for row in a["releases"].values())
    ]
    on.sort(key=lambda k: (albums[k]["second"], albums[k]["year"] or 9999, k))
    return {
        **_song(of, name),
        "album": albums[key]["title"],
        "to": _went_to(of, name),
        "albums": [
            {"album": k, "title": albums[k]["title"], "year": albums[k]["year"]}
            for k in [key, *on][:ALBUMS_SHOWN]
        ],
    }


def _singles(service: SortService, library: dict[str, Any], of: Folder) -> dict[str, Any]:
    landing, folder = service.apply.libraries.landing(library), str(of.found["folder"])
    files, says = of.each["files"], of.found["detail"].get("says") or {}

    def score(name: str) -> int | None:
        said = (files.get(name) or {}).get("score")
        return None if said is None else round(float(said) * 100)

    joins, _ = service._collection(library, of.found)
    ready, way = of.piles.ready, says.get("way") or landing["loose"]
    go = [n for n in (*ready, *of.piles.asis) if (says.get("to") or {}).get(n) != STAY]
    return {
        "way": way,
        "mark": marked_songs(of, go, way),
        "name": joins or folder.rsplit("/", 1)[-1] or library["name"],
        "songs": [
            {**_goes(of, n, ready[n]), "asis": False}
            if n in ready
            else {**_song(of, n), "asis": True, "to": None, "albums": []}
            for n in of.piles.singles
            if n in ready or n in of.piles.asis
        ],
        "look": [
            {**_song(of, n), "score": score(n), "stray": n in of.piles.stray}
            for n in sorted(of.piles.look, key=natural)
        ],
    }


def _listed(service: SortService, library: dict[str, Any], of: Folder) -> list[dict[str, Any]]:
    """Every file of the folder as it lies there, and what it was taken for."""
    piles = of.piles
    said: dict[str, tuple[str, str]] = {}
    for pile in piles.rows:
        title = str(titled(of.each, pile).get("title") or "")
        said |= {n: (pile.kind, title) for n in pile.files}
        said |= {n: ("rest", title) for n in pile.rest}
        said |= {n: ("twice", title) for n in pile.twice}
    said |= {n: ("loose", "") for n in (*piles.ready, *piles.asis)}
    said |= {n: ("look", "") for n in piles.look}
    said |= {n: ("twice", "") for n in piles.twice}
    said |= {n: ("already", "") for n in piles.already}
    said |= {n: ("left", "") for n in piles.left}
    said |= {n: ("aside", "") for n in of.aside}
    said |= {n: ("on", "") for n in of.asked}
    said |= {n: ("went", "") for n in of.done}
    files = (service.apply.libraries.album(library["id"], of.found["folder"]) or {}).get("files")
    names = {str(f["name"]): bool(f.get("error")) for f in files or []}
    return [
        {"file": n, "kind": kind, "title": title}
        for n in sorted(names, key=natural)
        for kind, title in [said.get(n) or ("unread" if names[n] else "new", "")]
    ]


async def _look(
    request: web.Request, library: dict[str, Any], of: Folder, key: str, ahead: bool = False
) -> web.Response | None:
    """The versions an album came out in, asked for once and kept with what was found for the
    folder; else why they can't be read now. A second request for the same album waits for the
    first, and is refused with the same words if that is."""
    service = request.app[SORT_KEY]
    at = (of.found["id"], key)
    task = service.looking.get(at)
    if task is None:
        task = asyncio.ensure_future(_look_once(request, library, of, key, ahead))
        service.looking[at] = task

        def over(done: asyncio.Future[tuple[int, str] | None]) -> None:
            if service.looking.get(at) is done:
                del service.looking[at]
            if not done.cancelled():
                done.exception()  # seen, whoever waited

        task.add_done_callback(over)
    refused = await asyncio.shield(task)
    if refused is None:
        return None
    return web.Response(status=refused[0], text=refused[1], content_type="application/json")


async def _look_once(
    request: web.Request, library: dict[str, Any], of: Folder, key: str, ahead: bool
) -> tuple[int, str] | None:
    """What _look asks for, once: None, or the refusal's status and text."""
    rows = (of.each["albums"].get(key) or {"releases": {}})["releases"]
    # An album that one of the folder's songs is on an unofficial release of is asked for in full.
    more = {"group": key, "known": sorted(rows), "unofficial": _unofficial(rows)}
    answer = await look_up(request, library, of.found["folder"], "versions", more, ahead)
    if isinstance(answer, web.Response):
        return answer.status, answer.text or ""
    service = request.app[SORT_KEY]
    kept = await asyncio.to_thread(_kept_versions, service, of, key, answer, not ahead)
    if kept:
        return None
    refused = refuse("state", OTHER, 409)
    return refused.status, refused.text or ""


def _unofficial(rows: Mapping[str, Mapping[str, Any]]) -> bool:
    """Whether one of the folder's songs is on a release that isn't official."""
    return any(row.get("official") is False and row.get("files") for row in rows.values())


def _kept_versions(
    service: SortService, of: Folder, key: str, answer: Mapping[str, Any], refresh: bool = True
) -> bool:
    """The versions of an album, kept with what was found for the folder, as it is by now:
    another album may have been asked about meanwhile. Its files are on other tracks now,
    perhaps, than the list says."""
    store = service.matches.proposals
    number = of.found["id"]
    with whole(store.conn):
        now = store.found(number)
        if not now or "files" not in now:
            return False
        store.keep_found(number, {**now, "versions": {**(now.get("versions") or {}), key: answer}})
    if refresh:
        service.book.refresh(number)
    return True


def _versions(of: Folder, pile: Pile) -> list[dict[str, Any]]:
    """The versions of the album a group is taken for, the best fit first: which tracks of each
    are there, how many files are on none, and its releases, what music files are made from
    first. far: one that has less than half of what another has. How well one fits is as the
    files were found, so that it stays in its place as the user puts them elsewhere."""
    groups = (of.found["detail"].get("says") or {}).get("groups") or {}
    claim = groups.get(pile.key) or {}
    tagged = {(of.each["files"].get(n) or {}).get("tagged") for n in pile.names}
    out, every = [], laid.known(of.each, pile.of) or []
    fits: dict[str, tuple[int, int]] = {}
    dates: dict[str, str] = {}
    for version in every:
        put = laid.puts_of(claim, version)
        lay = pile.lay(of.each, version, put, of.sound)
        found = pile.lay(of.each, version, {}, of.sound) if put else lay
        fits[version["id"]] = (sum(f is not None for f in found.on), len(found.rest))

        def first(r: Mapping[str, Any]) -> tuple[Any, ...]:
            digital = any(m in r["media"] for m in ("CD", "Digital Media"))
            return (r["release"] not in tagged, not digital, r["date"], r["release"])

        releases = sorted(version["releases"], key=first)
        said = Counter(r["says"] for r in releases if r["says"])
        dates[version["id"]] = min(r["date"] for r in releases)
        # What tells it from the others: what most of its releases are called. The one in view is
        # called by the release that is written, whichever others are known by now.
        written = next((r for r in releases if r["release"] == pile.release), None)
        out.append(
            {
                "id": version["id"],
                "on": [f is not None for f in lay.on],
                "rest": len(lay.rest),
                "says": written["says"]
                if written
                else said.most_common(1)[0][0]
                if said.total() * 2 >= len(releases)
                else "",
                "media": (written or releases[0])["media"],
                "only": laid.only_on(every, version),
                "date": (written or {"date": dates[version["id"]]})["date"],
                "releases": [
                    {k: r[k] for k in ("release", "date", "country", "media", "says")}
                    for r in releases
                ],
            }
        )
    most = max((has for has, _ in fits.values()), default=0)

    def order(v: Mapping[str, Any]) -> tuple[Any, ...]:
        has, rest = fits[v["id"]]
        return (-has, rest, len(v["on"]), dates[v["id"]], v["id"])

    return [{**v, "far": fits[v["id"]][0] * 2 < most} for v in sorted(out, key=order)]


class _Elsewhere:
    """The files of a folder that are in another group than this one, by what they are."""

    def __init__(self, of: Folder, pile: Pile) -> None:
        self.by_recording: dict[str, str] = {}
        self.by_title: dict[str, str] = {}
        self.under = {f: key for f, key in under(of.piles).items() if key != pile.key}
        for file in sorted(self.under, key=natural):
            song = of.each["files"].get(file)
            if song is None:
                continue
            for recording in song["recordings"]:
                self.by_recording.setdefault(str(recording), file)
            if title := plain_title(song.get("title")):
                self.by_title.setdefault(title, file)

    def find(self, track: Mapping[str, Any]) -> dict[str, str] | None:
        """A file that is this track, and the group it is in."""
        by_sound = (self.by_recording.get(r) for r in track["recordings"])
        file = next(filter(None, by_sound), None) or self.by_title.get(plain_title(track["title"]))
        return {"file": file, "under": self.under[file]} if file else None


def _seconds(pile: Pile, file: str | None) -> list[str]:
    """The second files of one that goes with a group."""
    return sorted((n for n, goes in pile.twice.items() if goes == file), key=natural)


def _tracks(of: Folder, pile: Pile) -> list[dict[str, Any]]:
    """Each track of a group's release, with the file on it and the second files of that; and
    where the folder has it elsewhere, for one that is missing."""
    assert pile.version is not None
    elsewhere = _Elsewhere(of, pile)
    spots = laid.spots(pile.version, pile.release)
    out = []
    titles = laid.titles(pile.version, pile.release)
    each = zip(pile.version["tracks"], spots, titles, pile.on, strict=True)
    for track, (disc, number), title, file in each:
        out.append(
            {
                "disc": disc,
                "track": number,
                "title": title,
                "artist": track["artist"],
                "file": file,
                "named": file is not None and file in pile.named,
                "twice": _seconds(pile, file),
                "near": elsewhere.find(track) if file is None else None,
            }
        )
    return out


def _opened(service: SortService, library: dict[str, Any], of: Folder, pile: Pile) -> Any:
    """A group as its screen shows it: what its files could be from, the versions of that, and
    the files beside the tracks."""
    groups = (of.found["detail"].get("says") or {}).get("groups") or {}
    claim = groups.get(pile.key) or {}
    out: dict[str, Any] = {
        "key": pile.key,
        "kind": pile.kind,
        "mark": marked(pile),
        "files": len(pile.names),
        **titled(of.each, pile),
        # Its album's other versions are still being read.
        "looking": pile.kind in (ALBUM, ASK) and pile.of not in (of.each.get("versions") or {}),
    }
    if pile.kind == KEPT:
        return {**out, "songs": [_song(of, n) for n in pile.files]}
    out["cards"] = could_be(of.each, pile, claim.get("more") or [], of.sound)
    # What an album in Library lacks can be that again.
    out["home"] = (claim.get("home") or {}).get("title")
    if pile.kind == HOME:
        home = pile.home or {}
        # With the second files of each, which stay.
        listed = [
            {**t, **_song(of, t["file"]), "twice": _seconds(pile, t["file"])}
            for t in home["tracks"]
        ]
        return {**out, "chosen": HOME, "own": None, "folder": home["folder"], "tracks": listed}
    out["own"] = their_own(of.each, pile)
    if pile.kind == OWN:
        # With the second files of each, which stay.
        songs = [
            {**_goes(of, n, key), "asis": False, "twice": _seconds(pile, n)}
            for n, key in pile.own.items()
        ]
        songs.sort(key=lambda s: natural(s["file"]))
        go = [s["file"] for s in songs if s["to"] != STAY]
        out["mark"] = marked_songs(of, go, ALBUMS)
        return {**out, "chosen": OWN, "way": ALBUMS, "songs": songs, "look": []}
    if pile.version is None:
        # No version is known yet, nor can be made of what identifying read.
        return {
            **{**out, "looking": True},
            **{"chosen": pile.of, "release": pile.release, "version": "", "versions": []},
            **{"tracks": [], "rest": [], "second": 0, "names": pile.names},
        }
    return {
        **out,
        "chosen": pile.of,
        "release": pile.release,
        "version": pile.version["id"],
        "versions": _versions(of, pile),
        "tracks": _tracks(of, pile),
        "rest": sorted(pile.rest, key=natural),
        "second": len(pile.twice),
    }


async def _read(
    request: web.Request, library: dict[str, Any], of: Folder, key: str, full: bool = False
) -> tuple[Folder, Pile] | web.Response:
    """A group of a folder, once a version of its album is known; full: once every version of
    it is, which MusicBrainz is asked for."""
    service = request.app[SORT_KEY]
    for _ in range(2):
        pile = of.piles.row(key)
        if pile is None:
            return refuse("row", OTHER, 409)
        if pile.kind in (HOME, KEPT, OWN):
            return of, pile
        looked = pile.of in (of.each.get("versions") or {})
        if pile.version is not None and (looked or not full):
            return of, pile
        refused = await _look(request, library, of, pile.of)
        if refused is not None:
            return refused
        now = await asyncio.to_thread(_again, service, of.found["id"])
        if now is None:
            return refuse("state", OTHER, 409)
        of = now
    return refuse("state", OTHER, 409)


def _again(service: SortService, number: int) -> Folder | None:
    """A folder as it is by now; None where it is gone or not to be sorted any more."""
    found = service.matches.proposals.get(number)
    return service.book.folder(found) if found else None


async def _group(
    request: web.Request, library: dict[str, Any], of: Folder, key: str, wait: bool = False
) -> Any:
    """A group as its screen shows it. wait: with every version of its album, which are asked
    of MusicBrainz if they aren't known; else at once, with what is known."""
    service = request.app[SORT_KEY]
    if wait:
        read = await _read(request, library, of, key, full=True)
        if isinstance(read, web.Response):
            return read
        of, pile = read
    elif (found := of.piles.row(key)) is None:
        return refuse("row", OTHER, 409)
    else:
        pile = found
    shown = await asyncio.to_thread(_opened, service, library, of, pile)
    service.look_ahead(request, library, of, key)
    return shown


def _could_go(of: Folder, pile: Pile, at: int) -> list[dict[str, Any]]:
    """Every file of the folder still to do, for a track of a group's release: first what is that
    song, by its sound or by what it is called, then the single songs, then the other files of
    the group, then what is in another group; each with the track it is on (on, counted from 0),
    or the group it is in (under). Among these, a name with a word of the title in it first."""
    assert pile.version is not None
    track = pile.version["tracks"][at]
    words = wider.words(track["title"]) or [track["title"]]
    where = under(of.piles)
    on = {f: t for t, f in enumerate(pile.on) if f is not None}
    fits: set[str] = set()
    if pile.by_name is not None:
        spots = laid.spots(pile.version, pile.release)
        album = album_of(of.each, pile.of)
        fits = {
            f for _, f, _ in pile.by_name.on(list(where), {at: track}, spots, album, pile.files)
        }

    def rank(file: str) -> tuple[Any, ...]:
        alike = str(words[0]).casefold() in file.casefold()
        same = file in fits or laid.is_it(of.each, file, track)
        mine = where[file] == pile.key
        likely = (
            0 if same else 1 if where[file] == "" else 2 if file in pile.rest else 3 if mine else 4
        )
        return (on.get(file) != at, likely, not alike, natural(file))

    return [
        {"file": f, "on": on.get(f), "under": where[f], "second": f in pile.twice}
        for f in sorted(where, key=rank)
    ]


async def show(request: web.Request) -> web.Response:
    """What a group of a folder holds (?row=), by its key; with ?track=, the files that could be
    on that track of its release. Or the single songs; or every file of the folder."""
    row, at = request.query.get("row", ""), request.query.get("track")
    # Every file of a folder that is done with too: one left out can be listed again.
    said = await asyncio.to_thread(_found, request, row == "files")
    if isinstance(said, web.Response):
        return said
    library, of = said
    service = request.app[SORT_KEY]
    if row == LOOSE:
        return web.json_response(await asyncio.to_thread(_singles, service, library, of))
    if row == "files":
        listed = await asyncio.to_thread(_listed, service, library, of)
        return web.json_response({"files": listed})
    if at is not None:
        read = await _read(request, library, of, row)
        if isinstance(read, web.Response):
            return read
        of, pile = read
        if pile.version is None or not re.fullmatch(r"\d{1,4}", at) or int(at) >= len(pile.on):
            return refuse("row", OTHER, 409)
        return web.json_response({"files": await asyncio.to_thread(_could_go, of, pile, int(at))})
    shown = await _group(request, library, of, row, request.query.get("versions") == "1")
    if isinstance(shown, web.Response):
        return shown
    # With what the list says by now: opened for the first time, a group can be another.
    now = await asyncio.to_thread(
        service.matches.proposals.known, int(library["id"]), str(of.found["folder"])
    )
    return web.json_response({**shown, "loose": now.get("loose")})


def _asked(
    service: SortService, library: Mapping[str, Any], folder: str, number: int, spec: Any
) -> tuple[int, Any]:
    """A folder's groups asked for, in a thread: the job, and what the folder's row says now."""
    job = service.ask(library, {folder: (number, spec)})
    known = service.matches.proposals.known
    return job, known(int(library["id"]), folder).get("loose") if job else None


def _may_have(loose: Mapping[str, Any], what: str) -> bool:
    """Whether a folder has something for a press over all of them, by its rows, which the press
    was counted from; one whose rows don't say is looked at."""
    if "piles" not in loose:
        return True
    if what == "albums":
        return any(pile.get("whole", True) for pile in loose["piles"])
    return bool((loose["loose"] or {}).get("ready"))


def _with_twins(detail: Mapping[str, Any], twins: Sequence[Twin]) -> dict[str, Any]:
    """What is kept of a folder, with why these groups of it stay."""
    if not twins:
        return dict(detail)
    whys = {key: why for _, key, why, _ in twins}
    sources = {key: list(source) for _, key, _, source in twins}
    return {
        **detail,
        "faults": {**(detail.get("faults") or {}), **whys},
        "twins": {**(detail.get("twins") or {}), **sources},
    }


def _kept_of(spec: Mapping[str, Any]) -> dict[str, int] | None:
    """Of a folder that is kept together: how many of its files get the collection's tags, and
    how many stay as they are as they weren't recognised; None for a spec of anything else."""
    if "kept" not in spec:
        return None
    return {"tagged": len(spec["singles"]), "as_is": len(spec["along"])}


def _started(
    request: web.Request,
    job: int,
    left: int = 0,
    loose: Mapping[str, Any] | None = None,
    kept: Mapping[str, int] | None = None,
    same: int = 0,
) -> web.Response:
    """left: how many folders had to be left out; loose: what the folder's row says from now
    on, so that the screen needn't read every folder; same: how many albums stay, as the same
    ones go from another folder."""
    if not job:
        return refuse("choice", OTHER, 409)
    service = request.app[SORT_KEY]
    service.apply.poke(request)
    shown = service.apply.jobs.get(job) or {}
    # What goes where is the job's alone, and long.
    shown["params"] = {k: v for k, v in (shown.get("params") or {}).items() if k != "sort"}
    more: dict[str, Any] = {} if loose is None else {"loose": loose}
    more |= {} if kept is None else {"kept": kept}
    more |= {"same": same} if same else {}
    return web.json_response({"job": shown, "left": left, **more}, status=202)


async def write(request: web.Request) -> web.Response:
    """Write some of a folder's groups, each as it was shown (mark); and some of its single songs,
    one way for all but those told another."""
    body = await read_json(
        request,
        {"rows": list, "songs": list, "way": str, "mark": int},
        optional=("rows", "songs", "way", "mark"),
    )
    rows, songs = body.get("rows") or [], body.get("songs") or []
    if not all(isinstance(r, dict) for r in rows) or not all(isinstance(s, str) for s in songs):
        return refuse("rows", UNEXPECTED, 422)
    said = await asyncio.to_thread(_found, request)
    if isinstance(said, web.Response):
        return said
    library, of = said
    service = request.app[SORT_KEY]
    way = body.get("way") or service.apply.libraries.landing(library)["loose"]
    if way not in WAYS or not (rows or songs):
        return refuse("way", UNEXPECTED, 422)
    if songs and body.get("mark", known := marked_songs(of, songs, way)) != known:
        return refuse("choice", OTHER, 409)
    spec = service.spec(library, of, rows, songs, way)
    if isinstance(spec, str):
        return refuse("edition" if spec == WAITS else "choice", spec, 409)
    folder = str(of.found["folder"])
    kept = _kept_of(spec)
    if kept and not library["copy_to"] and not (spec["albums"] or spec["homes"] or spec["singles"]):
        # Nothing would be written: the folder is simply kept together, and in Library.
        now = await asyncio.to_thread(service.keep_together, library, of)
        if now is None:
            return refuse("choice", OTHER, 409)
        return web.json_response({"job": None, "left": 0, "loose": now, "kept": kept})
    job, loose = await asyncio.to_thread(
        _asked, service, library, folder, int(of.found["id"]), spec
    )
    return _started(request, job, 0, loose, kept)


async def write_all(request: web.Request) -> web.Response:
    """Every album of a library's mixed folders of which every track is there; or every single
    song that was recognised, but for those told to stay."""
    service = request.app[SORT_KEY]
    body = await read_json(request, {"what": str, "way": str}, optional=("way",))
    library = service.apply.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    way = body.get("way") or service.apply.libraries.landing(library)["loose"]
    if body["what"] not in ("albums", "songs") or way not in WAYS:
        return refuse("what", UNEXPECTED, 422)

    left: list[str] = []
    twins: list[Twin] = []

    def gather() -> dict[str, tuple[int, Any]]:
        out: dict[str, tuple[int, Any]] = {}
        held = service.apply.marks(library["id"]).whole
        seen: dict[str, tuple[str, str]] = {}
        for one in service.matches.proposals.loose(library["id"]):
            if not _may_have(one["loose"], body["what"]):
                continue
            found = service.matches.proposals.get(one["id"])
            if found is None or found["folder"] in held or not service.matches.is_loose(found):
                continue
            if (of := service.book.folder(found, fresh=True)) is None:
                continue
            says = found["detail"].get("says") or {}
            to = says.get("to") or {}
            rows = service.firsts(of, seen, twins) if body["what"] == "albums" else []
            songs = [f for f in (*of.piles.ready, *of.piles.asis) if to.get(f) != STAY]
            rows, songs = (rows, []) if body["what"] == "albums" else ([], songs)
            its = body.get("way") or says.get("way") or way
            spec = service.spec(library, of, rows, songs, its) if rows or songs else ""
            if isinstance(spec, dict):
                # Not the folder as it was worked out: hundreds of them are much to hold.
                out[str(found["folder"])] = (int(found["id"]), spec)
            elif spec:
                left.append(spec)
        return out

    def ask() -> int | None:
        """The job; None where nothing goes."""
        # What holds for all the folders is read once.
        with service.book.one_pass():
            if specs := gather():
                return service.ask(library, specs, twins)
            service.told_twins(twins)
            return None

    job = await asyncio.to_thread(ask)
    if job is None:
        why = left[0] if left else "nothing there can go now. Reload the page."
        return refuse("edition" if left else "nothing", why, 409)
    return _started(request, job, len(left), same=len(twins))


def _now_said(
    service: SortService, of: Folder
) -> tuple[dict[str, Any], dict[str, Any]] | web.Response:
    """A folder as it is by now, as a job may have written some of it meanwhile, and what the
    user said of it, to be changed."""
    found = service.matches.proposals.get(of.found["id"])
    # While one group of it is written, others are chosen.
    if found is None or found["state"] not in ("review", "applying", of.found["state"]):
        return refuse("state", OTHER, 409)
    # A copy: what is kept is compared with it.
    return found, copy.deepcopy(found["detail"].get("says") or {})


def _set_said(
    service: SortService,
    found: dict[str, Any],
    says: Mapping[str, Any],
    back: Mapping[str, Any] | None = None,
) -> None:
    """What the user says of a folder, kept. back: what was said before, where it can be taken
    back in one go. In one transaction with what was read to work it out."""
    detail = {**found["detail"], "says": {k: v for k, v in says.items() if v} or None}
    detail["said_before"] = back
    state = "review" if found["state"] == "applied" else found["state"]
    if state != found["state"]:
        # Something is to do in it again.
        detail = {k: v for k, v in detail.items() if k not in ("copied", "added")}
    service.matches.proposals.set_state(found["id"], state, detail)


def _forgotten_by(claim: dict[str, Any], file: str) -> None:
    """A file the user put into a group from another is not the group's any more: it goes back to
    what it was found to be."""
    claim["files"] = [f for f in claim["files"] if f != file]
    claim["from"].pop(file, None)
    for put in (claim.get("puts") or {}).values():
        for at in [t for t, f in put.items() if f == file]:
            del put[at]


def _only_of(says: dict[str, Any], files: Collection[str], key: str) -> None:
    """These files are of one group from here on, and of no other."""
    for other, claim in (says.get("groups") or {}).items():
        if other != key:
            claim["files"] = [f for f in claim["files"] if f not in files]
    for claim in (says.get("groups") or {}).values():
        for put in (claim.get("puts") or {}).values():
            for at in [t for t, f in put.items() if f in files]:
                del put[at]
    for what in ("single", "asis", "left"):
        says[what] = [f for f in says.get(what) or [] if f not in files]


async def choose(request: web.Request) -> web.Response:
    """What the user says a group's files are (row): the album they are from, one of those it could
    be or any other that was looked for (album), each from its own (OWN), or none: single songs
    (single); the release of it; or the file that is a track of that, counted from 0, and none
    (track, file). Nothing is written. The group as it is then, and what the folder's list says."""
    body = await read_json(
        request,
        {"row": str, "album": str, "release": str, "track": int, "file": object, "single": bool},
        optional=("album", "release", "track", "file", "single"),
    )
    album, at, file = body.get("album"), body.get("track"), body.get("file")
    if isinstance(at, bool) or not (file is None or isinstance(file, str)):
        return refuse("choice", UNEXPECTED, 422)
    if not {"album", "release", "track", "single"} & body.keys():
        return refuse("choice", UNEXPECTED, 422)
    said = await asyncio.to_thread(_found, request)
    if isinstance(said, web.Response):
        return said
    library, of = said
    service, key = request.app[SORT_KEY], body["row"]
    pile = of.piles.row(key)
    if pile is None or pile.kind == KEPT:
        return refuse("row", OTHER, 409)
    # Whatever has to be asked of MusicBrainz first: nothing is kept where it doesn't answer.
    reuse = True
    if "release" in body or at is not None:
        # A release that isn't among the versions known yet needs all of them; a track, one.
        known = laid.known(of.each, pile.of) or []
        full = "release" in body and laid.of_release(known, body["release"]) is None
        read = await _read(request, library, of, key, full)
        if isinstance(read, web.Response):
            return read
        of = read[0]
    elif album not in (None, OWN, HOME) and laid.album(of.each, album) is None:
        # One that was found for the folder is kept at once; its versions come after.
        if not _MBID.fullmatch(album):
            return refuse("album", UNEXPECTED, 422)
        refused = await _look(request, library, of, album)
        if refused is not None:
            return refused
        reuse = False  # what was found for the folder has more now
    # From here on in one go, by the folder as it is by now: another window may have changed it.
    kept = await asyncio.to_thread(_chosen, service, of, body, reuse)
    if isinstance(kept, web.Response):
        return kept
    loose, names, shown = kept
    if shown:
        return web.json_response({"loose": loose, "row": None, "files": names})
    again = await asyncio.to_thread(_again, service, of.found["id"])
    if again is None:
        return refuse("state", OTHER, 409)
    if again.piles.row(key) is None:
        # Nothing of it is to do that way, as the library has all its songs.
        return web.json_response({"loose": loose, "row": None, "files": names})
    shown_row = await _group(request, library, again, key)
    if isinstance(shown_row, web.Response):
        return shown_row
    return web.json_response({"loose": loose, "row": shown_row})


def _chosen(
    service: SortService, was: Folder, body: Mapping[str, Any], reuse: bool
) -> web.Response | tuple[dict[str, Any], list[str], bool]:
    """A choice of choose, kept: read, worked out and kept in one transaction. The folder's rows
    then, the files of the group, and whether that was all (the group's files are single songs)."""
    key, album, at, file = body["row"], body.get("album"), body.get("track"), body.get("file")
    with whole(service.matches.proposals.conn):
        now = _now_said(service, was)
        if isinstance(now, web.Response):
            return now
        found, says = now
        # As it was read, unless something came to it meanwhile.
        same = (found["state"], found["detail"]) == (was.found["state"], was.found["detail"])
        as_it_is = was if same and reuse else service.book.folder(found)
        pile = as_it_is.piles.row(key) if as_it_is else None
        if as_it_is is None or pile is None or pile.kind == KEPT:
            return refuse("row", OTHER, 409)
        of, before = as_it_is, copy.deepcopy(says)
        names = pile.names
        groups = says.setdefault("groups", {})
        claim = groups.setdefault(key, {"files": [], "kind": pile.kind})
        if pile.kind == HOME:
            home = pile.home or {}
            claim["home"] = {k: home.get(k) for k in ("title", "artist", "year")}
        puts = copy.deepcopy(claim.get("puts") or {})
        _only_of(says, names, key)
        claim["files"] = sorted({*claim["files"], *names})
        if puts:
            claim["puts"] = puts  # its own files stay where they were put
        if body.get("single"):
            del groups[key]
            says["single"] = sorted({*says["single"], *names})
            _set_said(service, found, says, before)
        else:
            if album == HOME and "home" in claim:
                del groups[key]  # as it was found: what that album in Library lacks
            elif album is not None:
                if album != OWN and laid.album(of.each, album) is None:
                    return refuse("album", OTHER, 409)
                known = {
                    c["album"] for c in could_be(of.each, pile, claim.get("more") or [], of.sound)
                }
                if album not in (OWN, *known):
                    claim["more"] = [*(claim.get("more") or []), album]
                claim["album"], claim["release"] = None if album == key else album, None
            elif (release := body.get("release")) is not None:
                every = laid.known(of.each, pile.of)
                if not every or laid.of_release(every, release) is None:
                    return refuse("release", OTHER, 409)
                claim["release"] = release
            else:
                if at is None or pile.version is None or not 0 <= at < len(pile.on):
                    return refuse("track", OTHER, 409)
                if file is not None and file not in under(of.piles):
                    return refuse("file", OTHER, 409)
                # The release stays, though another may fit better now.
                claim["release"] = pile.release
                was_on = pile.on[at]
                if file is not None:
                    # Where it was, to give it back where the track is said to have none.
                    origin = under(of.piles).get(file, "")
                    if origin != key:
                        claim.setdefault("from", {})[file] = origin
                    _only_of(says, [file], key)
                    for stayed in (found["detail"].get("after") or {}).values():
                        stayed["rest"] = [f for f in stayed["rest"] if f != file]
                        stayed["twice"].pop(file, None)
                    claim["files"] = sorted({*claim["files"], file})
                elif was_on is not None and claim.get("from", {}).get(was_on) is not None:
                    _forgotten_by(claim, was_on)
                # Where the puts of this version are kept already, else under its own id.
                puts_at = next(
                    (
                        r["release"]
                        for r in pile.version["releases"]
                        if claim.get("puts", {}).get(r["release"])
                    ),
                    pile.version["id"],
                )
                put = claim.setdefault("puts", {}).setdefault(puts_at, {})
                # Of files of the group put on another track, the track each was on to begin with.
                began = claim.setdefault("began", {}).setdefault(puts_at, {})
                # The track is said to have none: the file it was put on goes back.
                if (
                    file is None
                    and was_on is not None
                    and put.get(str(at)) == was_on
                    and (home := began.pop(was_on, None)) is not None
                ):
                    put[str(home)] = was_on
                if file is not None and file in pile.on and pile.on.index(file) != at:
                    put[str(pile.on.index(file))] = pile.on[at]  # they swap
                    if began.setdefault(file, pile.on.index(file)) == at:
                        del began[file]  # back where it began
                put[str(at)] = file
            _set_said(service, found, says, before)
    return service.book.refresh(found["id"]), names, bool(body.get("single"))


async def say(request: web.Request) -> web.Response:
    """What the user says of a folder: of files, that an unsure one is right, goes as it is, or is
    left where it is (files, as), or of all files of a group (row), or where these single songs
    go (files, to): a way and the album they are taken to be from, or that they stay; where all
    single songs go (way); that the folder stays together (together); that nothing was said of
    it (again); or that the last thing said wasn't (back). Nothing is written."""
    body = await read_json(
        request,
        {
            **{"files": list, "row": str, "as": object, "to": object, "way": str},
            **{"together": bool, "again": bool, "back": bool},
        },
        optional=("files", "row", "as", "to", "way", "together", "again", "back"),
    )
    said = await asyncio.to_thread(_found, request, True)
    if isinstance(said, web.Response):
        return said
    library, of = said
    return await asyncio.to_thread(_say, request.app[SORT_KEY], library, of, body)


def _say(
    service: SortService, library: Mapping[str, Any], of: Folder, body: Mapping[str, Any]
) -> web.Response:
    """What say asks, read, worked out and kept in one transaction, in a thread."""
    with whole(service.matches.proposals.conn):
        kept = _said(service, library, of, body)
    if isinstance(kept, web.Response):
        return kept
    found, more = kept
    return web.json_response({"loose": service.book.refresh(found["id"]), **more})


def _said(
    service: SortService, library: Mapping[str, Any], of: Folder, body: Mapping[str, Any]
) -> web.Response | tuple[dict[str, Any], dict[str, Any]]:
    """What the user says, kept; the folder and what the answer says besides its rows."""
    now = _now_said(service, of)
    if isinstance(now, web.Response):
        return now
    found, says = now
    files = body.get("files")
    if body.get("back"):
        was = found["detail"].get("said_before")
        if was is None:
            return refuse("back", OTHER, 409)
        _set_said(service, found, was)
        return found, {}
    if body.get("again"):
        _set_said(service, found, {}, says)
        return found, {}
    if "together" in body:
        says["together"] = body["together"]
    if (way := body.get("way")) is not None:
        if way not in WAYS:
            return refuse("way", UNEXPECTED, 422)
        says["way"] = way
    if files is not None and not all(isinstance(f, str) for f in files):
        return refuse("files", UNEXPECTED, 422)
    if (key := body.get("row")) is not None:
        if (pile := of.piles.row(key)) is None:
            return refuse("row", OTHER, 409)
        files = pile.names
    if files is not None and not set(files) <= {*there(of.each)}:
        return refuse("files", OTHER, 409)
    if files is not None and "to" in body:
        to = body["to"]
        if to not in (None, STAY) and not _is_to(of, files, to):
            return refuse("to", UNEXPECTED, 422)
        kept_to = {f: t for f, t in (says.get("to") or {}).items() if f not in files}
        says["to"] = kept_to if to is None else {**kept_to, **dict.fromkeys(files, to)}
    elif files is not None:
        how = body.get("as")
        if how not in (*SAID, None) or (how == "asis" and not library["copy_to"]):
            return refuse("as", UNEXPECTED, 422)
        for each in SAID:
            says[each] = [f for f in says.get(each) or [] if f not in files]
        if how is not None:
            says[how] = sorted({*says[how], *files})
    _set_said(service, found, says)
    # The files too, by which it is taken back.
    return found, {"files": files}


def _is_to(of: Folder, files: Collection[str], to: Any) -> bool:
    """Whether these songs can go there: a way, and an album each of them is on."""
    if not isinstance(to, list) or len(to) != 2 or to[0] not in WAYS or not isinstance(to[1], str):
        return False
    album = of.each["albums"].get(to[1])
    on = {f for row in (album or {"releases": {}})["releases"].values() for f in row["files"]}
    return bool(album) and set(files) <= on


async def find_song(request: web.Request) -> web.Response:
    """The songs by the names typed for a file no one recognised."""
    body = await read_json(request, {"file": str, "title": str, "artist": str})
    title, artist = body["title"].strip(), body["artist"].strip()
    if not wider.words(title):
        return refuse("empty", "type the song’s title.", 422)
    said = await asyncio.to_thread(_found, request)
    if isinstance(said, web.Response):
        return said
    library, of = said
    folder = str(of.found["folder"])
    # Of an album of disc folders each file is named by its disc's; its length is its own.
    album = await asyncio.to_thread(request.app[APPLY_KEY].libraries.album, library["id"], folder)
    long = next(
        (f["length"] for f in (album or {}).get("files") or [] if f["name"] == body["file"]), None
    )
    typed = {"title": title, "artist": artist, "length": long}
    answer = await look_up(request, library, folder, "songs", typed)
    return answer if isinstance(answer, web.Response) else web.json_response(answer)


async def name_song(request: web.Request) -> web.Response:
    """Which song a file is, as the user says; null takes that back. Kept with what was found
    for the folder: nothing is written."""
    body = await read_json(request, {"file": str, "recording": object})
    said = await asyncio.to_thread(_found, request)
    if isinstance(said, web.Response):
        return said
    library, of = said
    file, recording = body["file"], body["recording"]
    song = of.each["files"].get(file)
    named = file in of.piles.ready and song is not None and song["how"] == "found"
    if file not in (*of.piles.look, *of.piles.asis) and not named:
        return refuse("file", OTHER, 409)
    known: dict[str, Any] | None = None
    if recording is not None:
        if not isinstance(recording, str) or not _MBID.fullmatch(recording):
            return refuse("recording", UNEXPECTED, 422)
        more = {"file": file, "recording": recording, "known": list(of.each["albums"])}
        answer = await look_up(request, library, of.found["folder"], "song", more)
        if isinstance(answer, web.Response):
            return answer
        if file not in answer["files"]:
            return refuse("nothing", NOT_FOUND, 409)
        known = answer
    kept = await asyncio.to_thread(_named, request.app[SORT_KEY], of, file, known)
    if kept is None:
        return refuse("state", OTHER, 409)
    return web.json_response({"loose": kept})


def _named(service: SortService, of: Folder, file: str, known: dict[str, Any] | None) -> Any:
    """A song named for a file, kept with what was found for the folder, as it is by now:
    another song may have been named meanwhile. None where that can't be."""
    number, store = of.found["id"], service.matches.proposals
    with whole(store.conn):
        now, each = store.get(number), store.found(number)
        was = (of.each["files"].get(file) or {}).get("recordings")
        if (
            now is None
            or now["state"] not in ("review", "applying")
            or not each
            or ((each.get("files") or {}).get(file) or {}).get("recordings") != was
            or file not in there(each, now["detail"].get("done") or {})
        ):
            return None
        each = _forgotten(each, file)
        if known is not None:
            _taken_in(each, known, file)
        store.keep_found(number, each)
        says = {
            k: [f for f in v if f != file] if k in SAID else v
            for k, v in (now["detail"].get("says") or {}).items()
        }
        store.set_state(number, now["state"], {**now["detail"], "says": says})
    return service.book.refresh(number)


def _forgotten(each: dict[str, Any], file: str) -> dict[str, Any]:
    """What was found for a folder, without what was for this file."""
    albums = {
        key: {
            **album,
            "releases": {
                r: {**row, "files": [f for f in row["files"] if f != file]}
                for r, row in album["releases"].items()
            },
        }
        for key, album in each["albums"].items()
    }
    return {
        "files": {f: s for f, s in each["files"].items() if f != file},
        "albums": albums,
        "changes": {r: [c for c in cs if c["file"] != file] for r, cs in each["changes"].items()},
        "versions": each.get("versions") or {},
        "none": {r: [f for f in fs if f != file] for r, fs in (each.get("none") or {}).items()},
        "unknown": sorted({*each["unknown"], file}),
        "lists": each.get("lists") or {},
        "called": {r: [f for f in fs if f != file] for r, fs in (each.get("called") or {}).items()},
    }


def _taken_in(each: dict[str, Any], answer: Mapping[str, Any], file: str) -> None:
    """What was found for one file, among that of the folder's others."""
    each["files"][file] = {**answer["files"][file], "how": "found", "score": None}
    each["unknown"] = [f for f in each["unknown"] if f != file]
    for key, album in answer["albums"].items():
        known = each["albums"].setdefault(key, {**album, "releases": {}})
        for release, row in album["releases"].items():
            files = (known["releases"].get(release) or {"files": []})["files"]
            known["releases"][release] = {**row, "files": [*files, *row["files"]]}
    for release, changes in answer["changes"].items():
        each["changes"].setdefault(release, []).extend(changes)


async def set_way(request: web.Request) -> web.Response:
    """What becomes of a library's single tracks, unless the user chooses another way for some."""
    service = request.app[APPLY_KEY]
    body = await read_json(request, {"way": str})
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if (way := body["way"]) not in WAYS:
        return refuse("way", UNEXPECTED, 422)
    service.libraries.set_loose(library["id"], way)
    log.info("Loose tracks: %s", way, extra={"library": library["id"]})
    return web.json_response({"library": service.libraries.found(library["id"])})


def add_routes(app: web.Application) -> None:
    async def stop(ended: web.Application) -> None:
        if SORT_KEY in ended:
            await ended[SORT_KEY].stop()

    app.on_shutdown.append(stop)
    app.router.add_get(r"/api/proposals/{pid:\d+}/sort", show)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort", write)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort/choose", choose)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort/say", say)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort/songs", find_song)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort/song", name_song)
    app.router.add_post(r"/api/libraries/{id:\d+}/sort", write_all)
    app.router.add_post(r"/api/libraries/{id:\d+}/loose", set_way)
