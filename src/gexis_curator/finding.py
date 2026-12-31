# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding a folder's release by hand (decision 0102): the artist and the album as the user
types them, the albums MusicBrainz has by those names or everything the artist has made, and
an album's editions set against the folder's files, the best fit first. Nothing is written,
and nothing is kept until the user uses one.

The three units run in a worker of their own, outside any job (Scheduler.ask): what the user
asks here goes ahead of what a job asks.
"""

from __future__ import annotations

import asyncio
import json
import zlib
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from aiohttp import web

from . import loose, matching, wider
from .body import NO_ALBUM, NO_LIBRARY, UNEXPECTED, read_json, refuse
from .jobs import SCHEDULER_KEY, plain
from .loose import PAGE, Asked, Group, plainest
from .proposals import MATCH_KEY, MatchService, place
from .slots import SlotClient

# How many albums a search shows, and how many pages of an artist's releases are read: 1,000
# of them, where a few artists have more.
SHOWN = 10
PAGES = 10
# How many pages of an album's editions, 500 tracks each: what identifying reads by itself is
# less (wider.EDITION_PAGES).
EDITION_PAGES = 6
# How many others of the same name are named.
NAMESAKES = 3
# What an artist is known by that is no album of theirs to find: the pages of MusicBrainz leave
# these out too. An album searched for by its name is found whatever its status.
_UNOFFICIAL = "bootleg OR promotion OR pseudo-release OR cancelled OR withdrawn OR expunged"
# How many files' recordings are asked for the artist they are by.
LISTENED = 3
# How long an answer is waited for: a busy MusicBrainz is asked again every 30 seconds.
PATIENCE = 90.0

# The worker's side ------------------------------------------------------------------------


def _title(group: Group, releases: Mapping[str, Mapping[str, Any]], files: int) -> dict[str, Any]:
    """An album as the lists show it."""
    each = list(group["releases"].values())
    counts = Counter(int(r["tracks"]) for r in each)
    fits = files in counts
    dates = [r["date"] for r in each if r["date"] != "9999"]
    first = releases[next(iter(group["releases"]))]
    return {
        "group": group["group"],
        "title": group["title"],
        "artist": wider.credited(first),
        "year": int(min(dates)[:4]) if dates and min(dates)[:4].isdigit() else None,
        "type": group["type"],
        "second": list((first.get("release-group") or {}).get("secondary-types") or []),
        "editions": len(each),
        "tracks": files if fits else counts.most_common(1)[0][0],
        "fits": fits,
    }


def _by_name(ask: Asked, artist: str, album: str, files: int) -> dict[str, Any]:
    """The albums by these names: as they are spelled, else nearly so."""

    def asked(close: bool) -> list[Mapping[str, Any]]:
        found = ask.get("release", query=wider.named(artist, album, close), limit=PAGE)
        return list(found.get("releases") or [])

    def near(release: Mapping[str, Any]) -> float:
        return wider.alike(release.get("title"), album)

    releases = asked(False)
    if not releases or max(near(r) for r in releases) < wider.ALIKE:
        have = {r["id"] for r in releases}
        releases += [r for r in asked(True) if r["id"] not in have]
    best: dict[str, float] = {}
    for r in releases:
        key = str((r.get("release-group") or {}).get("id"))
        same = wider.alike(wider.credited(r), artist) if artist else 1.0
        best[key] = max(best.get(key, 0.0), round(min(near(r), same), 1))
    of = {str(r["id"]): r for r in releases}
    albums = loose.groups_of(releases)

    def order(key: str) -> tuple[Any, ...]:
        shown = any(r["tracks"] == files for r in albums[key]["releases"].values())
        # Then as an album is best known, and of namesakes the one with the most editions.
        return (-best[key], not shown, plainest(albums[key])[:3], -len(albums[key]["releases"]))

    ranked = sorted(albums, key=order)
    return {
        "albums": [_title(albums[key], of, files) for key in ranked[:SHOWN]],
        "more": max(0, len(ranked) - SHOWN),
    }


def _artists(ask: Asked, name: str) -> list[dict[str, Any]]:
    """The artists of a name, the likeliest first: those called just that, or once known so."""
    for close in (False, True):
        who = " AND ".join(wider.words(name, close))
        found = ask.get("artist", query=f"artist:({who}) OR alias:({who})", limit=25)
        rows = found.get("artists") or []
        if rows:
            break

    def called(row: Mapping[str, Any]) -> int:
        if loose.plain(row.get("name")) == loose.plain(name):
            return 0
        others = {loose.plain(a.get("name")) for a in row.get("aliases") or []}
        return 1 if loose.plain(name) in others else 2

    rows = sorted(rows, key=lambda r: (called(r), -int(r.get("score") or 0)))
    return [
        {"id": str(r["id"]), "name": r["name"], "about": r.get("disambiguation") or ""}
        for r in rows
    ]


def _by_artist(ask: Asked, name: str, chosen: str | None, files: int) -> dict[str, Any]:
    """Every album of an artist: those with as many tracks as the folder has files first."""
    artists = _artists(ask, name)
    if not artists:
        return {"albums": [], "more": 0, "artist": None, "others": []}
    artist = next((a for a in artists if a["id"] == chosen), artists[0])
    namesakes = [a for a in artists if loose.plain(a["name"]) == loose.plain(artist["name"])]
    query = f"arid:{artist['id']} AND NOT status:({_UNOFFICIAL})"
    releases: list[Mapping[str, Any]] = []
    total = 0
    for _ in range(PAGES):
        found = ask.get("release", query=query, limit=PAGE, offset=len(releases))
        some = found.get("releases") or []
        releases += some
        total = int(found.get("count") or 0)
        if not some or len(releases) >= total:
            break
    if len(releases) < total and files:
        # Not every one was read: those that fit the folder are asked for.
        have = {r["id"] for r in releases}
        found = ask.get("release", query=f"{query} AND tracks:{files}", limit=PAGE)
        releases += [r for r in found.get("releases") or [] if r["id"] not in have]
    of = {str(r["id"]): r for r in releases}
    albums = loose.groups_of(releases)
    shown = {key: _title(album, of, files) for key, album in albums.items()}

    def order(key: str) -> tuple[Any, ...]:
        if shown[key]["fits"]:
            return (0, plainest(albums[key]), shown[key]["year"] or 9999)
        return (1, shown[key]["year"] or 9999, shown[key]["title"])

    return {
        "artist": artist,
        "others": [a for a in namesakes if a["id"] != artist["id"]][:NAMESAKES],
        "albums": [shown[key] for key in sorted(albums, key=order)],
        # Editions beyond those read, of an artist who has more than a thousand.
        "more": 0,
        "unread": max(0, total - len(releases)),
    }


def _asked(params: Mapping[str, Any], slots: SlotClient) -> Asked:
    matching.setup(
        slots, params["user_agent"], params.get("sources", ()), params.get("musicbrainz")
    )
    return matching._musicbrainz(params)


def search(_subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """The albums by an artist and an album's name, or every album of the artist."""
    ask = _asked(params, slots)
    artist, album, files = params["artist"], params["album"], int(params["files"])
    if not wider.words(album):
        return _by_artist(ask, artist, params.get("by"), files)
    return _by_name(ask, artist, album, files)


def editions(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """An album's editions, the one that fits the folder's files best first."""
    ask = _asked(params, slots)
    items = matching._items(
        Path(params["root"]), subject, params.get("skip", ()), params.get("pieces", ())
    )
    if not items:
        raise matching.Failed("None of its files can be read.")
    heard = params.get("heard") or {}
    folder = matching._Folder(items, heard, subject, params.get("said"))
    listed, total = wider.editions(ask, params["group"], EDITION_PAGES)
    about = {str(r["id"]): r for r in listed}

    def order(match: Any) -> tuple[Any, ...]:
        release = about[str(match.info.album_id)]
        date = release.get("date") or "9999"
        return (round(float(match.distance), 4), release.get("status") != "Official", date)

    matches = sorted(folder.editions(listed), key=order)
    return {
        "editions": [matching.describe(m, heard) for m in matches],
        "total": total,
        # Every file set against them, with what its name says where its tags don't.
        "files": [
            {"file": matching._name(i), "length": round(float(i.get("length") or 0), 1) or None}
            for i in items
        ],
    }


def heard(_subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """Whom the folder's files are by, from what AcoustID recognised them as."""
    ask = _asked(params, slots)
    found = params.get("heard") or {}
    known = sorted(name for name, recordings in found.items() if recordings)
    by: Counter[str] = Counter()
    for name in wider.spread(known, LISTENED):
        recording = ask.get(f"recording/{found[name][0]}", inc="artist-credits")
        credit = recording.get("artist-credit") or []
        if credit:
            by[str(credit[0].get("name") or "")] += 1
    artist, count = by.most_common(1)[0] if by else ("", 0)
    # Of several, the one more than one file is by.
    return {"artist": artist if count > 1 or len(by) == 1 else ""}


# The service's side -----------------------------------------------------------------------

BUSY = (
    "MusicBrainz takes too long to answer now. It is asked again for a while: try once more in "
    "a minute."
)


def _names(service: MatchService, library: int, folder: str) -> dict[str, dict[str, str]] | None:
    """What a folder's tags and its own name say it is; None for one that isn't there."""
    album = service.libraries.album(library, folder)
    if album is None:
        return None
    tags = [f["tags"] for f in album["files"] if not f.get("error")]

    def most(*fields: str) -> str:
        for field in fields:
            values = Counter(str(t[field]) for t in tags if t.get(field))
            if values and not wider.blank(said := values.most_common(1)[0][0]):
                return said
        return ""

    artist, title, _ = wider.of_folder(folder)
    return {
        "tags": {"artist": most("albumartist", "artist"), "album": most("album")},
        "folder": {"artist": artist, "album": title},
    }


def _same_name(service: MatchService, library: int, artist: str, but: str) -> list[str]:
    """The other folders in Identify that name this artist and have no release yet: the same
    name spelled wrong is wrong in each of them."""
    wrong = loose.plain(artist)
    named = service.libraries.named(library)
    briefs = {p["folder"]: p for p in service.proposals.briefs(library)}
    releases = service.named_releases(library)
    discs = service.libraries.discs(library)
    keeps = service.keeps(library)
    out = []
    for folder, matched in releases.items():
        found = briefs.get(folder)
        if folder == but or folder in keeps or place(found, matched) != "identify":
            continue
        if found is not None and found["state"] not in ("review", "failed", "skipped", "empty"):
            continue
        if found is not None and service.is_loose({**found, "library": library}):
            continue
        first = (discs.get(folder) or [folder])[0]
        said = str((named.get(first) or {}).get("artist") or "")
        if wider.blank(said):
            said = wider.of_folder(folder)[0]
        if loose.plain(said) == wrong:
            out.append(folder)
    return out


async def look_up(
    request: web.Request,
    library: dict[str, Any],
    folder: str,
    kind: str,
    more: Mapping[str, Any],
    ahead: bool = False,
) -> dict[str, Any] | web.Response:
    """One of the units above, or of songs.py, for a folder; or why there is no answer. ahead:
    asked for beforehand, on a worker of its own, so that it doesn't hold up what the user asks."""
    service = request.app[MATCH_KEY]
    if not service.on():
        return refuse(
            "no source",
            "the MusicBrainz plugin is switched off, so nothing can be looked for. Switch it on "
            "in Plugins.",
        )
    params = service.params(library, folder)
    before = service.before(library["id"], folder) if params["acoustid"] else {}
    params["heard"] = before.get("heard") or {}
    params.update(more, root=library["folder"])
    # A worker is set up for one server and its sources: other settings, another worker.
    setup = json.dumps([params["musicbrainz"], params["sources"]], sort_keys=True, default=str)
    key = f"find:{zlib.crc32(setup.encode()):08x}{':ahead' if ahead else ''}"
    asked = request.app[SCHEDULER_KEY].ask(key, kind, folder, params)
    try:
        outcome, detail, _ = await asyncio.wait_for(asked, PATIENCE)
    except TimeoutError:
        return refuse("busy", BUSY, 504)
    if outcome != "done":
        why = plain(str(detail)).rstrip(".")
        return refuse("failed", f"{why}. Try again in a moment.", 502)
    return dict(detail)


async def _of(request: web.Request, folder: str) -> tuple[dict[str, Any], Any] | web.Response:
    """The library and what the folder's names say; or why it can't be looked for."""
    service = request.app[MATCH_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    names = await asyncio.to_thread(_names, service, library["id"], folder)
    if names is None:
        return refuse("not found", NO_ALBUM, 404)
    return library, names


async def show_names(request: web.Request) -> web.Response:
    """What a folder can be looked for by: its tags, its own name, and with ?heard=1 the
    artist its sound says, which takes a moment."""
    service = request.app[MATCH_KEY]
    folder = request.query.get("folder", "")
    found = await _of(request, folder)
    if isinstance(found, web.Response):
        return found
    library, names = found
    if request.query.get("heard") != "1":
        before = service.before(library["id"], folder)
        said, sound = before.get("said") or {}, bool(before.get("heard"))
        return web.json_response({**names, "said": said, "sound": sound})
    heard_by = await look_up(request, library, folder, "heard", {})
    return heard_by if isinstance(heard_by, web.Response) else web.json_response(heard_by)


async def find(request: web.Request) -> web.Response:
    """The albums by the names typed; with an artist alone, all of the artist's. And the other
    folders that name the artist as this one did, where the name was corrected."""
    service = request.app[MATCH_KEY]
    body = await read_json(
        request,
        {"folder": str, "artist": str, "album": str, "by": str, "files": int},
        optional=("by",),
    )
    artist, album = body["artist"].strip(), body["album"].strip()
    if not wider.words(artist) and not wider.words(album):
        return refuse("empty", "type an artist, an album or both.", 422)
    found = await _of(request, body["folder"])
    if isinstance(found, web.Response):
        return found
    library, names = found
    typed = {"artist": artist, "album": album, "files": body["files"], "by": body.get("by")}
    answer = await look_up(request, library, body["folder"], "find", typed)
    if isinstance(answer, web.Response):
        return answer
    was = names["tags"]["artist"] or names["folder"]["artist"]
    corrected = artist and was and loose.plain(artist) != loose.plain(was)
    same = (
        await asyncio.to_thread(_same_name, service, library["id"], was, body["folder"])
        if corrected
        else []
    )
    return web.json_response({**answer, "was": was if corrected else "", "same": same})


async def find_editions(request: web.Request) -> web.Response:
    """An album's editions against the folder's files, the best fit first."""
    body = await read_json(request, {"folder": str, "group": str, "artist": str, "album": str})
    if not matching._MBID.fullmatch(body["group"]):
        return refuse("group", UNEXPECTED, 422)
    found = await _of(request, body["folder"])
    if isinstance(found, web.Response):
        return found
    said = {"artist": body["artist"].strip(), "album": body["album"].strip()}
    answer = await look_up(
        request, found[0], body["folder"], "editions", {"group": body["group"], "said": said}
    )
    return answer if isinstance(answer, web.Response) else web.json_response(answer)


def by_hand(body: Mapping[str, Any]) -> dict[str, Any] | str:
    """What Use sends of a release found by hand: the names it was found by, and the files on
    the tracks the user gave them, each a disc and a number, or none; else why it can't be."""
    said = {k: v.strip() for k, v in (body.get("said") or {}).items() if isinstance(v, str)}
    out: dict[str, Any] = {}
    if named := {k: said[k] for k in ("artist", "album") if said.get(k)}:
        out["said"] = named
    pairs = body.get("pairs")
    if pairs is None:
        return out
    given = [at for at in pairs.values() if at is not None]
    if not all(
        isinstance(at, list) and len(at) == 2 and all(type(n) is int for n in at) for at in given
    ):
        return UNEXPECTED
    if not given:
        return "no file is on any track of it. Give at least one file a track."
    if len({tuple(at) for at in given}) < len(given):
        return "two files are on the same track. Give each its own, or none."
    return {**out, "pairs": pairs}


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/find", show_names)
    app.router.add_post(r"/api/libraries/{id:\d+}/find", find)
    app.router.add_post(r"/api/libraries/{id:\d+}/find/editions", find_editions)
