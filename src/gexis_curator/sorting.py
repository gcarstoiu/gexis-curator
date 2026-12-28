# SPDX-License-Identifier: GPL-3.0-or-later
"""Sort out (decisions 0097 and 0128): what a folder of loose tracks holds, the albums and
editions its songs can be from, a song found by hand, and writing what the user chose; and a
library's own choice of way."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any, NamedTuple

from aiohttp import web

from . import wider
from .apply import APPLY_KEY, ApplyService, done_with, queue_apply
from .arranging import ALBUMS, ARTIST, TOGETHER, VARIOUS, WAYS, arranged, goes, homes_of
from .body import NO_LIBRARY, NO_PROPOSAL, UNEXPECTED, album_is, read_json, refuse
from .choosing import (
    Choices,
    by_default,
    compilations,
    editions,
    members,
    same_as,
    summary,
    there,
    unsure,
)
from .damage import HELD
from .finding import look_up
from .loose import Limits, release_of
from .matching import _MBID
from .players import ID3_DEFAULT
from .proposals import MATCH_KEY, TEMPLATE

log = logging.getLogger(__name__)

NOT_SORTED = (
    "the tracks of that folder haven’t been looked at one by one yet. Identify the folder "
    "again first."
)
NAME = "write a name for the collection, of at most 200 characters."
NOT_FOUND = "MusicBrainz has no album that song is on, so it can’t be filed. Choose another."
OTHER = "the folder has changed since this was opened. Close it and open it again."
WAITS = (
    "what is kept together here is one collection from then on. Choose the edition of each album "
    "first, or untick it."
)
# How many editions are asked for in one go: MusicBrainz's own servers answer one question a
# second, and what came is kept, for the next try to go on from.
AT_ONCE = 10


class _Folder(NamedTuple):
    """The folder asked about: its library and proposal, what was found for each of its songs,
    the profile's limits, and those of its files still to be sorted out; but for the damaged
    ones set aside, and those of songs that went before, as another file of theirs did."""

    service: ApplyService
    library: dict[str, Any]
    found: dict[str, Any]
    each: dict[str, Any]
    limits: Limits
    names: list[str]
    aside: list[str]
    same: list[str]

    @property
    def done(self) -> dict[str, int]:
        """The files that went before, each with the job it went with."""
        return dict(self.found["detail"].get("done") or {})


def _found(request: web.Request) -> _Folder | web.Response:
    service = request.app[APPLY_KEY]
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    library = service.libraries.found(found["library"])
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if found["state"] in ("working", "editing", "applying"):
        return refuse("state", album_is(found["state"]), 409, state=found["state"])
    each = service.proposals.found(found["id"])
    # One kept by an earlier version doesn't say how each song was recognised.
    if not each or "files" not in each or not request.app[MATCH_KEY].is_loose(found):
        return refuse("sorted", NOT_SORTED, 409)
    if found["state"] != "review":
        return refuse("state", "that folder is in Library already. Reload the page.", 409)
    marks = service.marks(library["id"])
    if found["folder"] in marks.whole:
        return refuse("damaged", HELD, 409)
    done = found["detail"].get("done") or {}
    left = there(each, done)
    aside = marks.of(found["folder"])
    same = same_as(each, [n for n in left if n not in aside], done)
    names = [n for n in left if n not in aside and n not in same]
    limits = service.limits(library["id"])
    held = [n for n in left if n in aside]
    return _Folder(service, library, found, each, limits, names, held, same)


def _collection(of: _Folder) -> tuple[str, int]:
    """What a collection some of the folder's songs went to before is called, and the highest
    number in it; with none, "" and 0."""
    landing = of.service.libraries.landing(of.library)
    if landing["id"] == of.library["id"]:
        return "", 0  # the folder itself, whose files say their numbers
    at = of.service.libraries.inside(of.library, of.found["folder"])
    theirs = of.service.proposals.find(landing["id"], at) or {}
    if not (theirs.get("detail") or {}).get("collection"):
        return "", 0
    files = (of.service.libraries.album(landing["id"], at) or {}).get("files") or []
    tags = [t for f in files if (t := f.get("tags") or {}).get("album")]
    loose = (theirs.get("chosen") or {}).get("loose")
    name = str((loose or {}).get("name") or "")
    if loose is None:
        # One an earlier version copied is known by its files alone.
        names = Counter(str(t["album"]) for t in tags if t.get("albumartist") == VARIOUS)
        name = names.most_common(1)[0][0] if names else ""
    numbers = [int(t.get("track") or 0) for t in tags if t["album"] == name]
    return (name, max(numbers)) if numbers else ("", 0)


def _usual(of: _Folder) -> str:
    """What a new collection is called unless the user says otherwise: its folder."""
    return str(of.found["folder"]).rsplit("/", 1)[-1] or str(of.library["name"])


def _homes(request: web.Request, of: _Folder) -> list[dict[str, Any]]:
    """The albums in Library that miss tracks of the folder. An album is named from the folder
    the files are written under: one outside it can't get any."""
    landing = of.service.libraries.landing(of.library)
    sure = [n for n in of.names if n in of.each["files"] and not _unsure(of, n)]
    out = []
    for home in homes_of(of.each, sure, request.app[MATCH_KEY].lacking(landing["id"])):
        to = Path(landing["folder"]) / home["folder"]
        target = Path(of.library["copy_to"] or of.library["folder"])
        if to.is_relative_to(target):
            relative = to.relative_to(target).as_posix()
            out.append({**home, "to": "" if relative == "." else relative})
    return out


def _unsure(of: _Folder, name: str) -> bool:
    return unsure(of.each["files"][name], of.limits)


def _arranged(
    request: web.Request,
    of: _Folder,
    choices: Choices,
    name: str,
    homes: list[dict[str, Any]],
    last: int = 0,
) -> dict[str, Any]:
    landing = of.service.libraries.landing(of.library)
    forms, _ = request.app[MATCH_KEY].forms(of.library)
    template = str(landing.get("template") or TEMPLATE)
    v23 = (landing.get("id3") or ID3_DEFAULT) == "2.3"
    folder = of.found["folder"]
    return arranged(of.each, choices, name, folder, template, forms, v23, homes, last)


def _shown(request: web.Request, of: _Folder) -> dict[str, Any]:
    each, limits, files = of.each, of.limits, of.each["files"]
    landing = of.service.libraries.landing(of.library)
    template = str(landing.get("template") or TEMPLATE)
    offered = compilations(each, limits, of.names)
    known = [n for n in of.names if n in files]
    tagged = {files[n].get("tagged") for n in known}
    # Of an album too few songs can be from to be listed, the editions aren't sent: of hundreds
    # of well-known songs that was most of it.
    most = Counter(k for n in known for k in {files[n]["of"], files[n].get("own")} if k)
    listed = {c["album"] for c in offered}
    listed |= {k for k, count in most.items() if count >= limits.files}
    numbers: dict[tuple[str, ...], int] = {}
    songs = []
    for name in known:
        song, folder = files[name], of.found["folder"]
        songs.append(
            {
                "file": name,
                **{k: song.get(k) for k in ("title", "artist", "year", "how", "of", "own")},
                "score": None if song["score"] is None else round(song["score"] * 100),
                "unsure": _unsure(of, name),
                "to": {way: goes(each, name, way, folder, template) for way in (ALBUMS, ARTIST)},
                # The same number for two files of one song.
                "song": numbers.setdefault(tuple(song["recordings"]), len(numbers)),
            }
        )
    here = {}
    for key in most.keys() | listed:
        album = each["albums"][key]
        its = editions(each, key, members(each, key, offered, known)) if key in listed else []
        here[key] = {
            **{k: album[k] for k in ("title", "artist", "year", "kinds")},
            "editions": [
                {
                    "release": r,
                    **{k: v for k, v in album["releases"][r].items() if k != "official"},
                    # Whether tags of its songs name this very edition.
                    "tagged": r in tagged,
                }
                for r in its
            ],
        }
    joins, _ = _collection(of)
    return {
        "folder": of.found["folder"],
        "name": joins or _usual(of),
        "joins": bool(joins),
        "way": landing["loose"],
        "ask": landing["loose_ask"],
        "limits": limits._asdict(),
        "songs": songs,
        "albums": here,
        "compilations": offered,
        "homes": _homes(request, of),
        "unknown": [n for n in of.names if n not in files],
        "aside": len(of.aside),
        "same": len(of.same),
        "went": len(of.done),
        # Whether the rest can be left where it is for good: some of the folder was copied.
        "ends": bool(of.found["detail"].get("went_to")),
        # Whether what is written goes into another folder: moved there, or copied.
        "lands": of.library["mode"] if of.library["copy_to"] else None,
    }


async def show(request: web.Request) -> web.Response:
    """What a folder of loose tracks holds, and what can become of each of its songs."""
    of = _found(request)
    if isinstance(of, web.Response):
        return of
    # The library’s incomplete albums are read for it: in a thread, as there can be many.
    return web.json_response(await asyncio.to_thread(_shown, request, of))


def _said(body: Mapping[str, Any], of: _Folder) -> Choices | str:
    """What the user chose, as Choices; or why it can't be written."""
    albums, singles, along = body["albums"], body["singles"], body["along"]
    stay = body["stay"]
    named: list[str] = []
    chosen = Choices([], {}, list(along), {})
    of_release = {r: a for a in of.each["albums"].values() for r in a["releases"]}
    for each in albums:
        release, files = each.get("release"), each.get("files")
        if release not in of_release or not isinstance(files, list) or not files:
            return OTHER
        if not set(files) <= set(of_release[release]["releases"][release]["files"]):
            return OTHER
        chosen.albums.append((release, files))
        named += files
    for file, how in singles.items():
        if not isinstance(how, dict) or how.get("way") not in WAYS:
            return UNEXPECTED
        song = of.each["files"].get(file) or {}
        if how.get("album") not in (song.get("of"), song.get("own")) or not how.get("album"):
            return OTHER
        chosen.singles[file] = (how["way"], how["album"])
        named.append(file)
    if any(f not in of.names for f in (*named, *along, *stay)):
        return OTHER
    if any(f in of.each["files"] for f in along):
        return OTHER
    if len({*named, *along, *stay}) != len(named) + len(along) + len(stay):
        return UNEXPECTED
    if along and not of.library["copy_to"]:
        return UNEXPECTED  # they are where they would go
    return chosen


async def _with_editions(
    request: web.Request, of: _Folder, choices: Choices
) -> web.Response | None:
    """The tags of the releases chosen, asked for where identifying didn't need them, and kept;
    or why they can't be had."""
    albums, files = of.each["albums"], of.each["files"]
    wanted = {release: list(names) for release, names in choices.albums}
    for file, (_, key) in choices.singles.items():
        wanted.setdefault(release_of(albums[key], file), []).append(file)
    have = {(r, c["file"]) for r, changes in of.each["changes"].items() for c in changes}
    lacking = {r: [f for f in names if (r, f) not in have] for r, names in wanted.items()}
    todo = [(r, names) for r, names in lacking.items() if names]
    for at in range(0, len(todo), AT_ONCE):
        some = dict(todo[at : at + AT_ONCE])
        songs = {f: {"recordings": files[f]["recordings"]} for fs in some.values() for f in fs}
        more = {"wanted": some, "songs": songs}
        answer = await look_up(request, of.library, of.found["folder"], "song-tags", more)
        if isinstance(answer, web.Response):
            return answer
        now = _now(of, songs)
        if now is None:
            return refuse("state", OTHER, 409)
        for release, changes in answer["changes"].items():
            came = {c["file"] for c in changes}
            kept = [c for c in now["changes"].get(release, []) if c["file"] not in came]
            now["changes"][release] = [*kept, *changes]
        of.service.proposals.keep_found(of.found["id"], now)
        of.each["changes"] = now["changes"]
    return None


def _now(of: _Folder, songs: Collection[str]) -> dict[str, Any] | None:
    """What was found for the folder as it is kept now, after something else was asked: another
    song may have been named meanwhile. None where it is no longer to be sorted out, or was
    identified again and these songs aren't what they were."""
    found = of.service.proposals.get(of.found["id"])
    each = of.service.proposals.found(of.found["id"])
    if found is None or found["state"] != "review" or not each or "files" not in each:
        return None
    if (found["detail"].get("done") or {}) != of.done:
        return None
    was = {f: (of.each["files"].get(f) or {}).get("recordings") for f in songs}
    now = {f: (each["files"].get(f) or {}).get("recordings") for f in songs}
    return each if was == now else None


async def write(request: web.Request) -> web.Response:
    """Write a folder of loose tracks as chosen. Without a choice, by the library's way and the
    profile's limits: an album of several editions waits then, as do the songs that are unsure."""
    body = await read_json(
        request,
        {
            "way": str,
            "name": str,
            "albums": list,
            "singles": dict,
            "along": list,
            "stay": list,
            "homes": list,
        },
        optional=("way", "name", "albums", "singles", "along", "stay", "homes"),
    )
    of = _found(request)
    if isinstance(of, web.Response):
        return of
    landing = of.service.libraries.landing(of.library)
    way = body.get("way") or landing["loose"]
    if way not in WAYS:
        return refuse("way", UNEXPECTED, 422)
    if "albums" in body:
        said = _said({"singles": {}, "along": [], "stay": [], **body}, of)
        if isinstance(said, str):
            return refuse("choice", said, 409 if said == OTHER else 422)
        choices = said
    else:
        choices = by_default(of.each, of.limits, of.names, way)
    ways = {w for w, _ in choices.singles.values()} | {way}
    if choices.waits and TOGETHER in ways and not of.library["copy_to"]:
        return refuse("edition", WAITS, 409)
    if ways != {landing["loose"]} and not landing["loose_ask"]:
        return refuse(
            "way", "the library’s setting says what becomes of loose tracks. Reload the page.", 409
        )
    # What is kept together joins the collection others of the folder went to, by its name.
    joins, last = _collection(of)
    name = joins or " ".join((body.get("name") or _usual(of)).split())
    if not name or len(name) > 200:
        return refuse("name", NAME, 422)
    homes = await asyncio.to_thread(_homes, request, of)
    if (asked := body.get("homes")) is not None:
        homes = [h for h in homes if h["folder"] in asked]
    if (refused := await _with_editions(request, of, choices)) is not None:
        return refused
    service, found = of.service, of.found
    if _now(of, [f for _, fs in choices.albums for f in fs] + list(choices.singles)) is None:
        # Something else came to it while MusicBrainz was asked.
        return refuse("state", OTHER, 409)
    chosen = _arranged(request, of, choices, name, homes, last)
    chosen["loose"]["stay"] = list(body.get("stay") or [])
    if not chosen["changes"]:
        return refuse(
            "nothing", "none of its songs fits what was chosen. Nothing was written.", 409
        )
    service.proposals.choose(found["id"], chosen)
    fresh = service.proposals.get(found["id"])
    assert fresh is not None
    job = queue_apply(service, of.library, [fresh], quick=True)
    service.poke(request)
    return web.json_response({"job": service.jobs.get(job)}, status=202)


async def find_song(request: web.Request) -> web.Response:
    """The songs by the names typed for a file no one recognised."""
    body = await read_json(request, {"file": str, "title": str, "artist": str})
    title, artist = body["title"].strip(), body["artist"].strip()
    if not wider.words(title):
        return refuse("empty", "type the song’s title.", 422)
    of = _found(request)
    if isinstance(of, web.Response):
        return of
    # Of an album of disc folders each file is named by its disc's; its length is its own.
    files = (of.service.libraries.album(of.library["id"], of.found["folder"]) or {}).get("files")
    long = next((f["length"] for f in files or [] if f["name"] == body["file"]), None)
    typed = {"title": title, "artist": artist, "length": long}
    answer = await look_up(request, of.library, of.found["folder"], "songs", typed)
    return answer if isinstance(answer, web.Response) else web.json_response(answer)


async def name_song(request: web.Request) -> web.Response:
    """Which song a file no one recognised is, as the user says; null takes that back. Kept with
    what was found for the folder: nothing is written."""
    body = await read_json(request, {"file": str, "recording": object})
    of = _found(request)
    if isinstance(of, web.Response):
        return of
    file, recording = body["file"], body["recording"]
    song = of.each["files"].get(file)
    if file not in of.names or (song is not None and song["how"] != "found"):
        return refuse("file", OTHER, 409)
    known: dict[str, Any] | None = None
    if recording is not None:
        if not isinstance(recording, str) or not _MBID.fullmatch(recording):
            return refuse("recording", UNEXPECTED, 422)
        more = {"file": file, "recording": recording, "known": list(of.each["albums"])}
        answer = await look_up(request, of.library, of.found["folder"], "song", more)
        if isinstance(answer, web.Response):
            return answer
        if file not in answer["files"]:
            return refuse("nothing", NOT_FOUND, 409)
        known = answer
    # As it is by now: another song may have been named meanwhile.
    if (each := _now(of, [file])) is None:
        return refuse("state", OTHER, 409)
    each = _forgotten(each, file)
    if known is not None:
        _taken_in(each, known, file)
    service, number = of.service, of.found["id"]
    now = service.proposals.get(number)
    assert now is not None
    service.proposals.keep_found(number, each)
    said = {k: v for k, v in now["detail"]["loose"].items() if k in ("went", "stayed")}
    left = [n for n in there(each, of.done) if n not in (*of.aside, *of.same)]
    loose = {**summary(each, of.limits, left), **said}
    service.proposals.set_state(number, "review", {**now["detail"], "loose": loose})
    again = _found(request)
    if isinstance(again, web.Response):
        return again
    return web.json_response(await asyncio.to_thread(_shown, request, again))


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


async def leave_rest(request: web.Request) -> web.Response:
    """What is left of a folder some of whose songs were copied stays where it is for good: the
    folder is done with, as one copied whole is."""
    await read_json(request, {})
    of = _found(request)
    if isinstance(of, web.Response):
        return of
    if not of.found["detail"].get("went_to"):
        return refuse("state", OTHER, 409)
    done_with(of.service, of.found, of.found["detail"])
    return web.json_response({"left": len(of.names) + len(of.aside) + len(of.same)})


async def set_way(request: web.Request) -> web.Response:
    """What becomes of a library's folders of loose tracks, and whether to ask for each."""
    service = request.app[APPLY_KEY]
    body = await read_json(request, {"way": str, "ask": bool}, optional=("way", "ask"))
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    way, ask = body.get("way", library["loose"]), body.get("ask", library["loose_ask"])
    if way not in WAYS:
        return refuse("way", UNEXPECTED, 422)
    service.libraries.set_loose(library["id"], way, ask)
    log.info("Loose tracks: %s, ask %s", way, ask, extra={"library": library["id"]})
    return web.json_response({"library": service.libraries.found(library["id"])})


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/proposals/{pid:\d+}/sort", show)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort", write)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort/songs", find_song)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort/song", name_song)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort/rest", leave_rest)
    app.router.add_post(r"/api/libraries/{id:\d+}/loose", set_way)
