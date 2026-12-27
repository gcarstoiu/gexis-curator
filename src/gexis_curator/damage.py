# SPDX-License-Identifier: GPL-3.0-or-later
"""Damaged music, before it goes into a library (decision 0125): what loading and the health check
found of each album (plays.py), how likely it is heard, and which of it is marked. What is marked
stays in the folder it comes from: no way into the library takes it (moving.py, apply.py), until
whole files take its place or the user takes the mark off.

By itself an album is marked whole, as it is replaced as one, where one of its files is damaged
enough; of a folder of single tracks, only those files are. The user can mark either the other
way, or not at all, file by file."""

from __future__ import annotations

import asyncio
import csv
import io
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from aiohttp import web

from .answers import worked_out
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .hear import CLEARLY, HARDLY, PROBABLY, SILENT
from .library import Libraries
from .loose import recognised
from .playing import HEALTH_KEY
from .plays import clock
from .proposals import MatchService
from .settings import Settings

# From how likely heard a file marks its album by itself: by library, as the user chose on the
# page; to begin with, what is probably heard (George, 27 December 2026).
SETTING = "damage.from"
GRADES = (HARDLY, PROBABLY, CLEARLY)
SAYS = {
    HARDLY: "Hardly audible",
    PROBABLY: "Probably audible",
    CLEARLY: "Clearly audible",
    SILENT: "Doesn’t play",
}
# What the user said of a folder: all of it is marked, its damaged files are, or nothing is.
ALL, TRACKS, NONE = "all", "tracks", "none"
_KEPT = {ALL: 2, TRACKS: 1, NONE: 0}


@dataclass(frozen=True)
class Marks:
    """What is marked in a library: albums as a whole, and single files of others by their names
    as their album has them (CD1/…)."""

    whole: frozenset[str] = frozenset()
    files: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def of(self, folder: str) -> frozenset[str]:
        return self.files.get(folder, frozenset())


@dataclass(frozen=True)
class Damaged:
    """An album with damaged files: those files, how many it has in all, whether they are single
    tracks of many albums, and what is marked: ALL, TRACKS or NONE; by_hand: the user said so."""

    folder: str
    files: tuple[Mapping[str, Any], ...]
    tracks: int
    loose: bool
    marked: str
    by_hand: bool
    names: frozenset[str]  # of its files that are marked, where not all of it is

    @property
    def worst(self) -> int:
        return max(int(f["grade"]) for f in self.files)


class DamageService:
    def __init__(self, libraries: Libraries, matches: MatchService, settings: Settings) -> None:
        self.libraries, self.matches, self.settings = libraries, matches, settings
        self.conn = libraries.conn
        self._said = 0  # how often marks were changed
        self._kept: dict[int, tuple[str, dict[str, Damaged]]] = {}

    def least(self, library: int) -> int:
        chosen = (self.settings.get(SETTING) or {}).get(str(library))
        return int(chosen) if chosen in GRADES else PROBABLY

    def choose(self, library: int, least: int) -> None:
        self.settings.put(SETTING, {**(self.settings.get(SETTING) or {}), str(library): least})
        self._said += 1

    def mark(self, library: int, folder: str, how: str | None) -> None:
        """What the user says of a whole folder; None: as it would be by itself again."""
        self.conn.execute(
            "DELETE FROM damage_marks WHERE library_id = ? AND folder = ?", (library, folder)
        )
        if how is not None:
            self._keep(library, folder, "", _KEPT[how])
        self._said += 1

    def mark_file(self, library: int, folder: str, name: str, on: bool) -> None:
        """One file marked, or no more: its folder is marked by its files from then on."""
        found = self.albums(library).get(folder)
        if found is None:
            return
        if found.marked != TRACKS or not found.by_hand:
            before = {str(f["name"]) for f in found.files} if found.marked == ALL else found.names
            self.mark(library, folder, TRACKS)
            for f in found.files:
                self._keep(library, folder, str(f["name"]), int(f["name"] in before))
        self._keep(library, folder, name, int(on))
        self._said += 1

    def _keep(self, library: int, folder: str, name: str, marked: int) -> None:
        self.conn.execute(
            "INSERT INTO damage_marks (library_id, folder, name, marked) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (library_id, folder, name) DO UPDATE SET marked = excluded.marked",
            (library, folder, name, marked),
        )

    def stamp(self, library: int) -> str:
        """Changes with anything that changes what is damaged, or marked."""
        _counts, proposals = self.matches.proposals.counts(library)
        return f"{self.libraries.stamps.get(library, 0)}#{proposals}#{self._said}"

    def albums(self, library: int) -> dict[str, Damaged]:
        """The albums with damaged files, by folder; worked out again only once something of it
        changed."""
        stamp = self.stamp(library)
        kept = self._kept.get(library)
        if kept is None or kept[0] != stamp:
            kept = self._kept[library] = (stamp, self._found(library))
        return kept[1]

    def _found(self, library: int) -> dict[str, Damaged]:
        album_of = {
            piece: album
            for album, pieces in self.libraries.discs(library).items()
            for piece in pieces
        }
        untold = self.libraries.untold(library)
        by_album: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for f in self.libraries.wrong(library):
            wrong = f["wrong"] or {}
            grade = wrong.get("grade") or (SILENT if f["unread"] and not wrong.get("plays") else 0)
            # A disk that fails says nothing of its files; and what the user left is told no more.
            if not grade or wrong.get("kind") == "disk" or f["name"] in untold.get(f["folder"], ()):
                continue
            album = album_of.get(f["folder"], f["folder"])
            disc = "" if album == f["folder"] else f["folder"].rsplit("/", 1)[-1] + "/"
            by_album[album].append({**f, **wrong, "grade": grade, "name": disc + f["name"]})
        if not by_album:
            return {}
        said: dict[str, dict[str, int]] = defaultdict(dict)
        for folder, name, marked in self.conn.execute(
            "SELECT folder, name, marked FROM damage_marks WHERE library_id = ?", (library,)
        ):
            said[folder][name] = marked
        loose, tracks = self._shapes(library, by_album, album_of)
        least = self.least(library)
        out = {}
        for folder, files in sorted(by_album.items()):
            marked, names = _marked(files, folder in loose, least, said.get(folder, {}))
            by_hand = bool(said.get(folder))
            out[folder] = Damaged(
                folder, tuple(files), tracks[folder], folder in loose, marked, by_hand, names
            )
        return out

    def _shapes(
        self, library: int, folders: Iterable[str], album_of: Mapping[str, str]
    ) -> tuple[set[str], Counter[str]]:
        """Which of the folders hold single tracks of many albums (decision 0097): as identifying
        found, or by their tags where it hasn't yet. And how many files each holds."""
        wanted, tags, tracks = set(folders), defaultdict(list), Counter[str]()
        for folder, album, artist in self.conn.execute(
            "SELECT folder, json_extract(tags, '$.album'), json_extract(tags, '$.artist')"
            " FROM files WHERE library_id = ?",
            (library,),
        ):
            if (held := album_of.get(folder, folder)) in wanted:
                tracks[held] += 1
                tags[held].append({"album": album, "artist": artist})
        found = {b["folder"]: b for b in self.matches.proposals.briefs(library)}
        one = self.libraries.hinted(library, "whole")
        loose = set()
        for folder in wanted - one:
            if (known := found.get(folder)) is not None and known["state"] != "new":
                if (known.get("detail") or {}).get("loose"):
                    loose.add(folder)
            elif folder not in album_of.values() and recognised(tags[folder], []):
                loose.add(folder)
        return loose, tracks

    def marks(self, library: int) -> Marks:
        """What stays where it is: only of a folder a library's music comes from. Elsewhere
        nothing goes anywhere, and a watched folder has no page to take a mark off."""
        whole, files = set(), {}
        if not (self.libraries.found(library) or {}).get("source_for"):
            return Marks()
        for folder, found in self.albums(library).items():
            if found.marked == ALL:
                whole.add(folder)
            elif found.names:
                files[folder] = found.names
        return Marks(frozenset(whole), files)


def _marked(
    files: list[dict[str, Any]], loose: bool, least: int, said: Mapping[str, int]
) -> tuple[str, frozenset[str]]:
    """What of an album is marked, and which of its files where not all of it is."""
    how = said.get("")
    if how == _KEPT[ALL]:
        return ALL, frozenset()
    if how == _KEPT[NONE]:
        return NONE, frozenset()
    if how == _KEPT[TRACKS]:
        names = {str(f["name"]) for f in files if said.get(f["name"], 1)}
        return (TRACKS if names else NONE), frozenset(names)
    enough = {str(f["name"]) for f in files if f["grade"] >= least}
    if not enough:
        return NONE, frozenset()
    return (TRACKS, frozenset(enough)) if loose else (ALL, frozenset())


DAMAGE_KEY = web.AppKey("damage", DamageService)
MARKED = (
    "that album is marked as damaged, so it isn’t copied into the library. Put whole files in "
    "its place, or take the mark off under Damaged."
)


def of_file(f: Mapping[str, Any], found: Damaged) -> dict[str, Any]:
    name = str(f["name"])
    return {
        "name": name,
        "format": f.get("format") or name.rsplit(".", 1)[-1].upper(),
        "length": f["length"],
        "size": f["size"],
        "grade": f["grade"],
        "why": f.get("why") or f.get("error") or "",
        **{k: f[k] for k in ("count", "lost", "longest", "at", "places", "of", "have") if k in f},
        "marked": found.marked == ALL or name in found.names,
    }


async def show(request: web.Request) -> web.Response:
    """The albums of a library with damaged files, how many files of each sort of damage, and
    what is marked; with folder, that album's files."""
    service = request.app[DAMAGE_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    number, checks = int(library["id"]), request.app[HEALTH_KEY]
    folder = request.query.get("folder")

    def found() -> dict[str, Any]:
        albums = service.albums(number)
        if folder is not None:
            one = albums.get(folder)
            return {"files": [of_file(f, one) for f in one.files] if one is not None else []}
        named = service.libraries.named(number)
        grades = Counter(int(f["grade"]) for a in albums.values() for f in a.files)
        files, played, last = service.conn.execute(
            "SELECT COUNT(*), COUNT(played), MAX(played) FROM files WHERE library_id = ?",
            (number,),
        ).fetchone()
        whole = [a for a in albums.values() if a.marked == ALL]
        rows = [
            {
                "folder": a.folder,
                "title": (named.get(a.folder) or {}).get("title") or "",
                "artist": (named.get(a.folder) or {}).get("artist") or "",
                "loose": a.loose,
                "tracks": a.tracks,
                "damaged": len(a.files),
                "worst": a.worst,
                "marked": a.marked,
                "names": len(a.names),
                "by_hand": a.by_hand,
            }
            for a in sorted(albums.values(), key=lambda a: (-a.worst, a.folder.casefold()))
        ]
        return {
            "rows": rows,
            "from": service.least(number),
            "grades": {str(g): grades.get(g, 0) for g in (*GRADES, SILENT)},
            "files": files,
            "played": played,
            "last": last,
            "unplayed": len(checks.unplayed(number)),
            "marked": {
                "albums": len(whole),
                "files": sum(len(a.names) for a in albums.values()),
            },
            # Whether anything goes from here into a library, which marks keep it from.
            "goes": library["mode"] if library["source_for"] else None,
        }

    return await worked_out(request, found)


async def choose(request: web.Request) -> web.Response:
    """From how likely heard a file marks its album by itself."""
    service = request.app[DAMAGE_KEY]
    body = await read_json(request, {"from": int})
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if body["from"] not in GRADES:
        return refuse("from", UNEXPECTED, 422)
    await asyncio.to_thread(service.choose, int(library["id"]), body["from"])
    return web.json_response({"from": body["from"]})


async def mark(request: web.Request) -> web.Response:
    """Mark folders whole, their damaged files or nothing of them; or one file of a folder."""
    service = request.app[DAMAGE_KEY]
    body = await read_json(
        request,
        {"folders": list, "how": str, "name": str, "on": bool},
        optional=("how", "name", "on"),
    )
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    number, how = int(library["id"]), body.get("how")
    if how is not None and how not in _KEPT:
        return refuse("how", UNEXPECTED, 422)
    there = await asyncio.to_thread(service.albums, number)
    folders = [f for f in body["folders"] if isinstance(f, str) and f in there]
    if not folders:
        return refuse("nothing", "nothing there is damaged any more. Reload the page.", 409)
    if "name" in body:
        names = {str(f["name"]) for f in there[folders[0]].files}
        if body["name"] not in names:
            return refuse("nothing", "that file isn’t damaged any more. Reload the page.", 409)
        await asyncio.to_thread(
            service.mark_file, number, folders[0], body["name"], bool(body.get("on"))
        )
    else:
        await asyncio.to_thread(_mark_all, service, number, folders, how)
    return web.json_response({"folders": len(folders)})


def _mark_all(service: DamageService, library: int, folders: list[str], how: str | None) -> None:
    for folder in folders:
        service.mark(library, folder, how)


COLUMNS = (
    "Folder",
    "File",
    "How it sounds",
    "Dropouts",
    "Seconds lost",
    "Longest",
    "First at",
    "What is wrong",
    "Marked",
)


def _cell(text: str) -> str:
    """A name a spreadsheet would take for a formula, kept from it."""
    return f"'{text}" if text[:1] in ("=", "+", "@") else text


async def listed(request: web.Request) -> web.Response:
    """Every damaged file, as a table to look for whole copies with."""
    service = request.app[DAMAGE_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    only = request.query.get("marked") == "1"

    def made() -> str:
        out = io.StringIO()
        table = csv.writer(out)
        table.writerow(COLUMNS)
        for album in service.albums(int(library["id"])).values():
            for f in album.files:
                marked = album.marked == ALL or f["name"] in album.names
                if only and not marked:
                    continue
                row = [
                    _cell(album.folder),
                    _cell(str(f["name"])),
                    SAYS[f["grade"]],
                    f.get("count", ""),
                    f.get("lost", ""),
                    f.get("longest", ""),
                    clock(f["at"]) if "at" in f else "",
                    f.get("why") or f.get("error") or "",
                    "yes" if marked else "no",
                ]
                table.writerow(row)
        return "﻿" + out.getvalue()

    text = await asyncio.to_thread(made)
    return web.Response(
        text=text,
        content_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="damaged-music.csv"'},
    )


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/damage", show)
    app.router.add_get(r"/api/libraries/{id:\d+}/damage/list", listed)
    app.router.add_post(r"/api/libraries/{id:\d+}/damage/from", choose)
    app.router.add_post(r"/api/libraries/{id:\d+}/damage/marks", mark)
