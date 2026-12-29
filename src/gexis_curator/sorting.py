# SPDX-License-Identifier: GPL-3.0-or-later
"""Identify's rows of a folder of loose tracks (decision 0129): what each holds, what the user
says of them, and writing them, each asked for by itself and written by a job of its own. And a
library's own choice of what becomes of single tracks (decision 0097).

A row asked for is noted with its folder at once, and is no longer listed. Its job asks
MusicBrainz for what the release changes in the files, where that isn't known yet, and writes
it (jobs.FINDS, as Library's actions do), so that several can be asked for one after another."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from aiohttp import web

from . import wider
from .apply import APPLY_KEY, ApplyService
from .arranging import ALBUMS, ARTIST, TOGETHER, VARIOUS, WAYS, arranged, goes, natural
from .body import NO_LIBRARY, NO_PROPOSAL, UNEXPECTED, album_is, read_json, refuse
from .choosing import Choices, there, unsure
from .damage import HELD
from .db import whole
from .finding import look_up
from .jobs import Hooks, Step, plain
from .loose import release_of
from .loose_rows import LOOSE, Folder, LooseBook
from .matching import _MBID
from .one_go import HELD_BY, start
from .piles import ALBUM, HOME, KEPT, Pile, cards, on_release, tracks
from .players import ID3_DEFAULT
from .proposals import TEMPLATE, MatchService

log = logging.getLogger(__name__)

NOT_SORTED = (
    "the tracks of that folder haven’t been looked at one by one yet. Identify the folder "
    "again first."
)
NOT_FOUND = "MusicBrainz has no album that song is on, so it can’t be filed. Choose another."
OTHER = "the folder has changed since this was opened. Close it and open it again."
WAITS = (
    "what is kept together here is one collection from then on, with all that is left in the "
    "folder. Use or take apart the albums in it first, and take all of its songs."
)
NOTHING = "None of its songs fits what was chosen."
CHANGED = "Some of its files were changed, or are gone, since it was asked for."
# The rows that are written with all others, when asked for all at once: the album is sure.
SURE = (ALBUM, HOME, KEPT)
# How many files are written beside what else the user waits for; more get a queue of their own,
# as copying them takes long.
QUICK = 100
# What the user can say of a file; None takes it back.
SAID = ("right", "asis", "left")


@dataclass
class SortService:
    apply: ApplyService
    matches: MatchService
    book: LooseBook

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
        out |= {"rows": list(rows), "songs": bool(songs)}
        files = of.each["files"]
        for asked in rows:
            pile = of.piles.row(str(asked.get("key")))
            if pile is None:
                return OTHER
            if (release := asked.get("release")) is not None and pile.release:
                if release not in {c["release"] for c in cards(of.each, pile)}:
                    return OTHER
                pile = on_release(pile, of.each, str(release), of.sound)
            if pile.kind == HOME:
                out["homes"].append(dict(pile.home or {}))
            elif pile.kind == KEPT:
                limits = self.apply.limits(int(library["id"]))
                right = (of.found["detail"].get("says") or {}).get("right") or ()
                for n in pile.files:
                    if n in files and (n in right or not unsure(files[n], limits)):
                        out["singles"][n] = [TOGETHER, files[n]["of"]]
                    elif library["copy_to"]:
                        out["along"].append(n)
            else:
                out["albums"].append([pile.release, pile.files])
            out["twice"] += pile.twice
        for n in songs:
            if n in of.piles.ready:
                out["singles"][n] = [way, of.piles.ready[n]]
            elif n in of.piles.asis:
                out["along"].append(n)
            else:
                return OTHER
        together = any(w == TOGETHER for w, _ in out["singles"].values())
        if together and not library["copy_to"]:
            # The folder is one collection from then on, with whatever is left in it.
            ready = set(of.piles.ready) - set(songs)
            if of.asked or len(of.piles.rows) > len(rows) or ready:
                return WAITS
        return out

    def ask(self, library: Mapping[str, Any], specs: Mapping[str, tuple[Folder, Any]]) -> int:
        """A job that writes them, by their folders; each is on its way from here. Not a folder
        something came to since it was read, which has these on their way already or is no more
        to be sorted out; 0 where that is all of them."""
        going = {
            folder: [
                *(f for _, fs in spec["albums"] for f in fs),
                *spec["singles"],
                *spec["along"],
                *(t["file"] for h in spec["homes"] for t in h["tracks"]),
                *spec["twice"],
            ]
            for folder, (_, spec) in specs.items()
        }
        params: dict[str, Any] = {
            "rows": sum(len(s["albums"]) + len(s["homes"]) for _, s in specs.values()),
            "songs": sum(len(s["singles"]) + len(s["along"]) for _, s in specs.values()),
            **({"moves": True} if library["mode"] == "move" and library["copy_to"] else {}),
            **({"copies": True} if library["mode"] == "copy" and library["copy_to"] else {}),
        }
        store = self.matches.proposals
        with whole(store.conn):
            now = {folder: store.get(of.found["id"]) for folder, (of, _) in specs.items()}
            specs = {f: s for f, s in specs.items() if self._still(now[f], going[f])}
            if not specs:
                return 0
            params["sort"] = {folder: spec for folder, (_, spec) in specs.items()}
            many = sum(len(going[folder]) for folder in specs) > QUICK
            job = start(self.apply.jobs, int(library["id"]), "sort", list(specs), params, not many)
            for folder in specs:
                found = now[folder]
                assert found is not None
                asked = {**self.book.asked(found["detail"]), str(job): sorted(going[folder])}
                keys = {str(r.get("key")) for r in specs[folder][1].get("rows") or []}
                keys |= {LOOSE} if specs[folder][1].get("songs") else set()
                faults = found["detail"].get("faults") or {}
                faults = {k: why for k, why in faults.items() if k not in keys}
                detail = {**found["detail"], "asked": asked, "faults": faults or None}
                store.set_state(found["id"], found["state"], detail)
        for of, _ in specs.values():
            self.book.refresh(of.found["id"])
        return job

    def _still(self, found: Mapping[str, Any] | None, files: Collection[str]) -> bool:
        """Whether these files of a folder can be asked for as it is now."""
        if found is None or found["state"] not in ("review", "applying"):
            return False
        detail = found["detail"]
        on = {f for some in self.book.asked(detail).values() for f in some}
        return not {*(detail.get("done") or {}), *on}.intersection(files)

    # The job, folder by folder -------------------------------------------------------------

    def _spec(self, job: Mapping[str, Any], folder: str) -> dict[str, Any]:
        return dict((job["params"].get("sort") or {}).get(folder) or {})

    def _at(self, job: Mapping[str, Any], folder: str) -> tuple[Any, Any, Any]:
        """The library, the folder's proposal while it still holds what was asked for, and what
        was found for its songs."""
        library = self.apply.libraries.found(int(job["params"]["library"]))
        found = self.matches.proposals.find(int(job["params"]["library"]), folder)
        each = self.matches.proposals.found(found["id"]) if found else None
        if library is None or found is None or found["state"] != "review":
            return library, None, None
        spec = self._spec(job, folder)
        files = {f for _, fs in spec["albums"] for f in fs} | set(spec["singles"])
        done = (found["detail"].get("done") or {}).keys()
        if not each or "files" not in each or not files <= each["files"].keys() - done:
            return library, None, None
        return library, found, each

    def _lacking(self, spec: Mapping[str, Any], each: Mapping[str, Any]) -> dict[str, list[str]]:
        """The files whose tags by the release they go to aren't known yet, by the release."""
        wanted = {str(release): list(files) for release, files in spec["albums"]}
        for file, (_, key) in spec["singles"].items():
            wanted.setdefault(release_of(each["albums"][key], file), []).append(file)
        have = {(r, c["file"]) for r, cs in each["changes"].items() for c in cs}
        # Asked before, and on no track of it.
        have |= {(r, f) for r, fs in (each.get("none") or {}).items() for f in fs}
        lacking = {r: [f for f in fs if (r, f) not in have] for r, fs in wanted.items()}
        return {r: fs for r, fs in lacking.items() if fs}

    def hooks(self) -> Hooks:
        def known(job: dict[str, Any], folder: str) -> Any:
            _, found, each = self._at(job, folder)
            if found is None:
                return {"gone": True}
            return None if self._lacking(self._spec(job, folder), each) else {}

        def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
            library, _, each = self._at(job, folder)
            lacking = self._lacking(self._spec(job, folder), each)
            songs = {
                f: {"recordings": each["files"][f]["recordings"]}
                for fs in lacking.values()
                for f in fs
            }
            return {
                **self.matches.params(library, folder),
                "root": library["folder"],
                "sort": None,
                "wanted": lacking,
                "songs": songs,
            }

        def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
            library, found, each = self._at(job, folder)
            number = int(job["params"]["library"])
            if outcome != "done":
                self.book.not_written(number, folder, job["id"], plain(str(detail)))
                return detail
            if found is None or detail.get("gone"):
                self.book.not_written(number, folder, job["id"], CHANGED)
                return {"state": "not applied", "reason": CHANGED, "code": "gone"}
            if detail:
                each = _taken_up(each, detail, self._lacking(self._spec(job, folder), each))
                self.matches.proposals.keep_found(found["id"], each)
            chosen = self._arranged(library, found, each, self._spec(job, folder))
            if not chosen["changes"]:
                self.book.not_written(number, folder, job["id"], NOTHING)
                return {"state": "not applied", "reason": NOTHING, "code": "other"}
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
        choices = Choices(
            [(r, fs) for r, fs in spec["albums"]],
            {f: (way, key) for f, (way, key) in spec["singles"].items()},
            list(spec["along"]),
            {},
        )
        usual = str(found["folder"]).rsplit("/", 1)[-1] or str(library["name"])
        return arranged(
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


def _taken_up(
    each: Mapping[str, Any], answer: Mapping[str, Any], asked: Mapping[str, Collection[str]]
) -> dict[str, Any]:
    """What was found for a folder, with what releases change in its files and their tracks; and
    which of the files asked about (asked, by the release) are on none of them."""
    changes, none = dict(each["changes"]), dict(each.get("none") or {})
    for release, cs in (answer.get("changes") or {}).items():
        came = {c["file"] for c in cs}
        changes[release] = [*(c for c in changes.get(release, []) if c["file"] not in came), *cs]
        none[release] = sorted({*none.get(release, ()), *asked.get(release, ())} - came)
    lists = {**(each.get("lists") or {}), **(answer.get("lists") or {})}
    return {**each, "changes": changes, "lists": lists, "none": none}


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
    of = service.book.folder(found, fresh=True)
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
    }


def _singles(service: SortService, library: dict[str, Any], of: Folder) -> dict[str, Any]:
    landing = service.apply.libraries.landing(library)
    template, folder = str(landing.get("template") or TEMPLATE), str(of.found["folder"])
    files = of.each["files"]

    def to(name: str) -> dict[str, str | None]:
        return {way: goes(of.each, name, way, folder, template) for way in (ALBUMS, ARTIST)}

    def score(name: str) -> int | None:
        said = (files.get(name) or {}).get("score")
        return None if said is None else round(float(said) * 100)

    joins, _ = service._collection(library, of.found)
    ready = [n for n in of.piles.singles if n in of.piles.ready or n in of.piles.asis]
    return {
        "way": landing["loose"],
        "name": joins or folder.rsplit("/", 1)[-1] or library["name"],
        "songs": [
            {**_song(of, n), "asis": n in of.piles.asis, "to": to(n) if n in files else {}}
            for n in ready
        ],
        "look": [
            {**_song(of, n), "score": score(n), "stray": n in of.piles.stray}
            for n in sorted(of.piles.look, key=natural)
        ],
    }


def _listed(service: SortService, library: dict[str, Any], of: Folder) -> list[dict[str, Any]]:
    """Every file of the folder as it lies there, and what it was taken for."""
    piles, albums = of.piles, of.each["albums"]
    said: dict[str, tuple[str, str]] = {}

    def called(pile: Pile) -> str:
        if pile.home is not None:
            return str(pile.home.get("title") or "")
        return str(albums[pile.key]["title"]) if pile.key in albums else ""

    for pile in piles.rows:
        said |= {n: (pile.kind, called(pile)) for n in pile.files}
        said |= {n: ("twice", called(pile)) for n in pile.twice}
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


async def _row(request: web.Request, library: dict[str, Any], of: Folder, pile: Pile) -> Any:
    """An album's row opened: the releases it could be, and the tracks of the one asked for
    beside the folder's files."""
    service, each = request.app[SORT_KEY], of.each
    out: dict[str, Any] = {"key": pile.key, "kind": pile.kind, "name": of.found["folder"]}
    if pile.kind == KEPT:
        return {**out, "songs": [_song(of, n) for n in pile.files]}
    if pile.home is not None:
        listed = [{**t, **_song(of, t["file"]), "twice": []} for t in pile.home["tracks"]]
        about = {k: pile.home.get(k) for k in ("title", "artist", "year", "folder")}
        return {**out, **about, "cards": [], "tracks": listed}
    could = cards(each, pile)
    asked = request.query.get("release")
    if asked and asked != pile.release:
        if asked not in {c["release"] for c in could}:
            return refuse("choice", OTHER, 409)
        pile = on_release(pile, each, asked, of.sound)
    listed_now = tracks(each, pile)
    if listed_now is None:
        songs = {f: {"recordings": each["files"][f]["recordings"]} for f in pile.files}
        more: dict[str, Any] = {"wanted": {pile.release: pile.files}, "songs": songs}
        answer = await look_up(request, library, of.found["folder"], "song-tags", more)
        if isinstance(answer, web.Response):
            return answer
        now = service.matches.proposals.found(of.found["id"])
        if not now or any(f not in now.get("files", {}) for f in pile.files):
            return refuse("state", OTHER, 409)
        each = _taken_up(now, answer, more["wanted"])
        service.matches.proposals.keep_found(of.found["id"], each)
        listed_now = tracks(each, pile)
    album = each["albums"][pile.key]
    return {
        **out,
        **{k: album[k] for k in ("title", "artist", "year")},
        "release": pile.release,
        "cards": could,
        "tracks": listed_now or [],
        # What they are as single tracks.
        "songs": [_apart(of, n) for n in sorted(pile.files, key=natural)],
    }


def _apart(of: Folder, name: str) -> dict[str, Any]:
    """A song of an album as a single track: of its own album, where that one is a compilation."""
    song = of.each["files"][name]
    own = of.each["albums"].get(song.get("own") or song["of"]) or {}
    return {**_song(of, name), "album": own.get("title")}


async def show(request: web.Request) -> web.Response:
    """What a row holds (?row=): an album, by its key; the loose tracks; or every file of the
    folder."""
    row = request.query.get("row", "")
    # Every file of a folder that is done with too: one left out can be listed again.
    said = await asyncio.to_thread(_found, request, row == "files")
    if isinstance(said, web.Response):
        return said
    library, of = said
    service = request.app[SORT_KEY]
    if row == "loose":
        return web.json_response(await asyncio.to_thread(_singles, service, library, of))
    if row == "files":
        listed = await asyncio.to_thread(_listed, service, library, of)
        return web.json_response({"files": listed})
    pile = of.piles.row(row)
    if pile is None:
        return refuse("row", OTHER, 409)
    shown = await _row(request, library, of, pile)
    return shown if isinstance(shown, web.Response) else web.json_response(shown)


def _started(request: web.Request, job: int, left: int = 0) -> web.Response:
    """left: how many folders had to be left out."""
    if not job:
        return refuse("choice", OTHER, 409)
    service = request.app[SORT_KEY]
    service.apply.poke(request)
    shown = service.apply.jobs.get(job) or {}
    # What goes where is the job's alone, and long.
    shown["params"] = {k: v for k, v in (shown.get("params") or {}).items() if k != "sort"}
    return web.json_response({"job": shown, "left": left}, status=202)


async def write(request: web.Request) -> web.Response:
    """Write some of a folder's rows, each as the release named or the best of it; and some of
    its single songs, one way for all of these."""
    body = await read_json(
        request, {"rows": list, "songs": list, "way": str}, optional=("rows", "songs", "way")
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
    spec = service.spec(library, of, rows, songs, way)
    if isinstance(spec, str):
        return refuse("edition" if spec == WAITS else "choice", spec, 409)
    return _started(request, service.ask(library, {str(of.found["folder"]): (of, spec)}))


async def write_all(request: web.Request) -> web.Response:
    """Every album of a library's mixed folders that is sure, each as its best release; or every
    single song that was recognised."""
    service = request.app[SORT_KEY]
    body = await read_json(request, {"what": str, "way": str}, optional=("way",))
    library = service.apply.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    way = body.get("way") or service.apply.libraries.landing(library)["loose"]
    if body["what"] not in ("albums", "songs") or way not in WAYS:
        return refuse("what", UNEXPECTED, 422)

    left: list[str] = []

    def gather() -> dict[str, tuple[Folder, Any]]:
        out: dict[str, tuple[Folder, Any]] = {}
        held = service.apply.marks(library["id"]).whole
        for one in service.matches.proposals.loose(library["id"]):
            found = service.matches.proposals.get(one["id"])
            if found is None or found["folder"] in held or not service.matches.is_loose(found):
                continue
            if (of := service.book.folder(found, fresh=True)) is None:
                continue
            rows = [{"key": r.key} for r in of.piles.rows if r.kind in SURE]
            songs = [] if body["what"] == "albums" else [*of.piles.ready, *of.piles.asis]
            rows = rows if body["what"] == "albums" else []
            spec = service.spec(library, of, rows, songs, way) if rows or songs else ""
            if isinstance(spec, dict):
                out[str(found["folder"])] = (of, spec)
            elif spec:
                left.append(spec)
        return out

    specs = await asyncio.to_thread(gather)
    if not specs:
        why = left[0] if left else "nothing there can go now. Reload the page."
        return refuse("edition" if left else "nothing", why, 409)
    return _started(request, service.ask(library, specs), len(left))


async def say(request: web.Request) -> web.Response:
    """What the user says of a folder: that an album is none, and its songs are loose tracks
    (album, loose); of files, that an unsure one is right, goes as it is, or is left where it is
    (files, as), or of all files of an album's row (row); or that the folder stays together
    (together). Nothing is written."""
    body = await read_json(
        request,
        {"album": str, "loose": bool, "files": list, "row": str, "as": object, "together": bool},
        optional=("album", "loose", "files", "row", "as", "together"),
    )
    said = await asyncio.to_thread(_found, request, True)
    if isinstance(said, web.Response):
        return said
    library, of = said
    service = request.app[SORT_KEY]
    # As it is by now: a job may have written some of it meanwhile.
    found = service.matches.proposals.get(of.found["id"])
    if found is None or found["state"] != of.found["state"]:
        return refuse("state", OTHER, 409)
    says = {k: v for k, v in (found["detail"].get("says") or {}).items() if v}
    if "together" in body:
        says["together"] = body["together"]
    if (key := body.get("album")) is not None:
        if key not in of.each["albums"]:
            return refuse("album", OTHER, 409)
        others = [k for k in says.get("loose") or [] if k != key]
        says["loose"] = [*others, key] if body.get("loose", True) else others
    files = body.get("files")
    if (key := body.get("row")) is not None:
        if (pile := of.piles.row(key)) is None:
            return refuse("row", OTHER, 409)
        files = pile.names
    if files is not None:
        how = body.get("as")
        if how not in (*SAID, None) or (how == "asis" and not library["copy_to"]):
            return refuse("as", UNEXPECTED, 422)
        if not set(files) <= {*there(of.each)}:
            return refuse("files", OTHER, 409)
        for each in SAID:
            says[each] = [f for f in says.get(each) or [] if f not in files]
        if how is not None:
            says[how] = sorted({*says[how], *files})
    detail = {**found["detail"], "says": {k: v for k, v in says.items() if v} or None}
    state = "review" if found["state"] == "applied" else found["state"]
    if state != found["state"]:
        # Something is to do in it again.
        detail = {k: v for k, v in detail.items() if k not in ("copied", "added")}
    store = service.matches.proposals
    store.set_state(found["id"], state, detail)
    # The files too, by which it is taken back.
    return web.json_response({"loose": service.book.refresh(found["id"]), "files": files})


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
    files = (request.app[APPLY_KEY].libraries.album(library["id"], folder) or {}).get("files")
    long = next((f["length"] for f in files or [] if f["name"] == body["file"]), None)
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
    service, number = request.app[SORT_KEY], of.found["id"]
    # As it is by now: another song may have been named meanwhile.
    now, each = service.matches.proposals.get(number), service.matches.proposals.found(number)
    was = (song or {}).get("recordings")
    if (
        now is None
        or now["state"] not in ("review", "applying")
        or not each
        or ((each.get("files") or {}).get(file) or {}).get("recordings") != was
        or file not in there(each, now["detail"].get("done") or {})
    ):
        return refuse("state", OTHER, 409)
    each = _forgotten(each, file)
    if known is not None:
        _taken_in(each, known, file)
    service.matches.proposals.keep_found(number, each)
    says = {
        k: [f for f in v if f != file] if k in SAID else v
        for k, v in (now["detail"].get("says") or {}).items()
    }
    service.matches.proposals.set_state(number, now["state"], {**now["detail"], "says": says})
    return web.json_response({"loose": service.book.refresh(number)})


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
        "lists": each.get("lists") or {},
        "none": {r: [f for f in fs if f != file] for r, fs in (each.get("none") or {}).items()},
        "unknown": sorted({*each["unknown"], file}),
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
    each["lists"] |= answer.get("lists") or {}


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
    app.router.add_get(r"/api/proposals/{pid:\d+}/sort", show)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort", write)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort/say", say)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort/songs", find_song)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort/song", name_song)
    app.router.add_post(r"/api/libraries/{id:\d+}/sort", write_all)
    app.router.add_post(r"/api/libraries/{id:\d+}/loose", set_way)
