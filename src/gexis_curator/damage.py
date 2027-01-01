# SPDX-License-Identifier: GPL-3.0-or-later
"""Damaged music, before it goes into a library (decisions 0125 and 0127): what loading and the
health check found of each album (plays.py), how likely it is heard, and what happens to it. That is
the user's to choose, for a level of damage, for one album or for one file: it goes all the same,
its damaged files are set aside, or all of it is. What is set aside stays in the folder it comes
from, and an album nothing was chosen for waits there: no way into the library takes either
(moving.py, apply.py).

A file that can't be opened stays whatever is chosen: no tag or name can be written to it, and in
the library it would keep its album from being edited.

By itself an album goes by the level of its worst file. Of a folder of single tracks, only the
damaged ones are ever set aside by their level."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from aiohttp import web

from .alone import alone
from .answers import worked_out
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .counting import COULDNT_SAYS as COULDNT
from .hear import CLEARLY, HARDLY, PROBABLY, SILENT
from .library import Libraries
from .loose import recognised
from .playing import HEALTH_KEY
from .plays import clock
from .proposals import MatchService
from .settings import Settings

log = logging.getLogger(__name__)

# What happens to each level of damage, by library, as the user chose on the page. Before 0127
# there was one level from which on an album was set aside, which is read as those choices.
SETTING = "damage.levels"
BEFORE = "damage.from"
GRADES = (HARDLY, PROBABLY, CLEARLY, SILENT)
SAYS = {
    HARDLY: "Hardly audible",
    PROBABLY: "Probably audible",
    CLEARLY: "Clearly audible",
    SILENT: "Doesn’t play",
}
# What happens to an album: it goes as it is, without its damaged files, or not at all; or
# nothing was chosen yet.
COPY, TRACKS, RELEASE, WAITS = "copy", "tracks", "release", "waits"
_KEPT = {RELEASE: 2, TRACKS: 1, COPY: 0}


@dataclass(frozen=True)
class Marks:
    """What stays of a library's albums: whole ones, set aside or waiting for a choice, and single
    files of others by their names as their album has them (CD1/…)."""

    whole: frozenset[str] = frozenset()
    files: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def of(self, folder: str) -> frozenset[str]:
        return self.files.get(folder, frozenset())


@dataclass(frozen=True)
class Damaged:
    """An album with damaged files: those files, how many it has in all, whether they are single
    tracks of many albums, and what happens to it: COPY, TRACKS, RELEASE or WAITS; by_hand: the
    user chose it for this album."""

    folder: str
    files: tuple[Mapping[str, Any], ...]
    tracks: int
    loose: bool
    how: str
    by_hand: bool
    names: frozenset[str]  # of its files that stay, where the rest of it goes
    # Where its damaged files stand among all of its files, counted from 1, by their names.
    at: Mapping[str, int]
    # Its files' own track numbers, where they aren't 1, 2, 3 and so on.
    numbers: tuple[int, ...]

    @property
    def worst(self) -> int:
        return max(int(f["grade"]) for f in self.files)

    def of(self, name: str) -> str | None:
        """What happens to one of its files: COPY, "aside", or None where nothing was chosen."""
        if self.how == WAITS:
            return None
        return "aside" if self.how == RELEASE or name in self.names else COPY


@dataclass(frozen=True)
class _Album:
    """What is known of an album with damaged files, whatever happens to it."""

    files: tuple[Mapping[str, Any], ...]
    tracks: int
    loose: bool
    at: Mapping[str, int]
    numbers: tuple[int, ...]


@dataclass(frozen=True)
class _OfFiles:
    """What the files alone say of the albums with damaged files: those files, by album; all the
    files of each album in order (disc, track, name); and the albums whose tags say they are
    single tracks of many albums."""

    by_album: Mapping[str, list[dict[str, Any]]]
    listed: Mapping[str, list[tuple[int, int, str]]]
    by_tags: frozenset[str]


def _is_set(value: Any) -> bool:
    """Whether a value read from a proposal's detail by the database says anything."""
    return value not in (None, 0, "", "{}", "[]")


# The most tracks an album's row shows one by one.
SHOWN = 60


class DamageService:
    def __init__(self, libraries: Libraries, matches: MatchService, settings: Settings) -> None:
        self.libraries, self.matches, self.settings = libraries, matches, settings
        self.conn = libraries.conn
        self._said = 0  # how often a choice was made
        self._of: dict[int, tuple[str, _OfFiles]] = {}
        # The damaged files of each library and the folders that hold them, as a mark and the
        # folders, by what the library's folders were then.
        self._hurt: dict[int, tuple[int, str, list[str]]] = {}
        self._files: dict[int, tuple[str, dict[str, _Album]]] = {}
        self._kept: dict[int, tuple[str, dict[str, Damaged]]] = {}

    def levels(self, library: int) -> dict[int, str]:
        """What the user chose for each level of damage; a level is left out until then."""
        chosen = (self.settings.get(SETTING) or {}).get(str(library))
        if chosen is not None:
            return {int(g): how for g, how in chosen.items()}
        least = (self.settings.get(BEFORE) or {}).get(str(library))
        return {g: RELEASE if g >= least else COPY for g in GRADES} if least else {}

    def choose_level(self, library: int, level: int, how: str) -> None:
        now = {str(g): h for g, h in {**self.levels(library), level: how}.items()}
        self.settings.put(SETTING, {**(self.settings.get(SETTING) or {}), str(library): now})
        self._said += 1

    def choose_album(self, library: int, folder: str, how: str | None) -> None:
        """What the user chose for a whole album; None: it goes by its level again."""
        self.conn.execute(
            "DELETE FROM damage_marks WHERE library_id = ? AND folder = ?", (library, folder)
        )
        if how is not None:
            self._keep(library, folder, "", _KEPT[how])
        self._said += 1

    def choose_file(self, library: int, folder: str, name: str, aside: bool) -> None:
        """One file set aside, or to go: from then on its album goes by its files."""
        found = self.albums(library).get(folder)
        if found is None:
            return
        out = {str(f["name"]): found.of(str(f["name"])) == "aside" for f in found.files}
        out[name] = aside
        self.choose_album(library, folder, TRACKS if any(out.values()) else COPY)
        if any(out.values()):
            for each, on in out.items():
                self._keep(library, folder, each, int(on))

    def _keep(self, library: int, folder: str, name: str, aside: int) -> None:
        self.conn.execute(
            "INSERT INTO damage_marks (library_id, folder, name, marked) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (library_id, folder, name) DO UPDATE SET marked = excluded.marked",
            (library, folder, name, aside),
        )

    def _hurt_in(self, library: int) -> tuple[str, list[str]]:
        """What is known of the files that don't play, and of the folders that hold them, as one
        text: each damaged file as it is, and every file of those folders with its tags, which say
        what they hold. And the folders. A library with none is read once more only when its
        folders change: it is a scan of its files."""
        stamp = self.libraries.stamps.get(library, 0)
        kept = self._hurt.get(library)
        if kept is None or kept[0] != stamp:
            # Exactly what is known of each damaged file, as one text.
            hurt = self.conn.execute(
                "SELECT group_concat(folder || char(0) || name || char(0) || size || char(0)"
                " || mtime_ns || char(0) || COALESCE(wrong, '') || char(0) || COALESCE(played, '')"
                " || char(0) || COALESCE(error, ''), char(1)) FROM (SELECT * FROM files"
                " WHERE library_id = ? AND (error IS NOT NULL OR wrong IS NOT NULL)"
                " ORDER BY folder, name)",
                (library,),
            ).fetchone()[0]
            folders: list[str] = []
            where = ""
            if hurt:
                folders = [
                    str(r[0])
                    for r in self.conn.execute(
                        "SELECT DISTINCT folder FROM files WHERE library_id = ?"
                        " AND (error IS NOT NULL OR wrong IS NOT NULL) ORDER BY folder",
                        (library,),
                    )
                ]
                # Every file of those folders, with its tags, which say what the folder holds.
                where = self.conn.execute(
                    "SELECT group_concat(folder || char(0) || name || char(0) || size || char(0)"
                    " || mtime_ns || char(0) || COALESCE(tags, ''), char(1)) FROM"
                    " (SELECT * FROM files WHERE library_id = ? AND folder IN"
                    " (SELECT value FROM json_each(?)) ORDER BY folder, name)",
                    (library, json.dumps(folders)),
                ).fetchone()[0]
            kept = self._hurt[library] = (stamp, f"{hurt}#{where}", folders)
        return kept[1], kept[2]

    def _read(self, library: int) -> str:
        """Changes with what is known of the files, and with those that are left as they are. With
        none that is damaged, nothing of the library's proposals or other folders matters."""
        mark, folders = self._hurt_in(library)
        if not folders:
            return "none"
        _counts, proposals = self.matches.proposals.counts(library)
        shape = self.libraries.shapes.get(library, 0)
        return f"{mark}#{self._left(library)}#{proposals}#{shape}"

    def _left(self, library: int) -> str | None:
        """The files the user left as they are, which are told of no more, as one text."""
        left: str | None = self.conn.execute(
            "SELECT group_concat(folder || char(0) || name, char(1)) FROM"
            " (SELECT folder, name FROM ignored WHERE library_id = ? ORDER BY folder, name)",
            (library,),
        ).fetchone()[0]
        return left

    def stamp(self, library: int) -> str:
        """Changes with anything that changes what is damaged, or what happens to it."""
        return f"{self._read(library)}#{self._said}"

    def albums(self, library: int) -> dict[str, Damaged]:
        """The albums with damaged files, by folder; worked out again only once something of it
        changed, and the files looked at again only once they did."""
        read = self._read(library)
        stamp = f"{read}#{self._said}"
        kept = self._kept.get(library)
        if kept is None or kept[0] != stamp:
            files = self._files.get(library)
            if files is None or files[0] != read:
                files = self._files[library] = (read, self._found(library))
            kept = self._kept[library] = (stamp, self._chosen(library, files[1]))
        return dict(kept[1])

    def _chosen(self, library: int, albums: Mapping[str, _Album]) -> dict[str, Damaged]:
        said: dict[str, dict[str, int]] = defaultdict(dict)
        for folder, name, aside in self.conn.execute(
            "SELECT folder, name, marked FROM damage_marks WHERE library_id = ?", (library,)
        ):
            said[folder][name] = aside
        levels = self.levels(library)
        out = {}

        def chosen(folder: str, a: _Album) -> Damaged:
            how, names = _what(a.files, a.loose, levels, said.get(folder, {}))
            by_hand = bool(said.get(folder))
            if how in (COPY, TRACKS):
                names |= {str(f["name"]) for f in a.files if f["unread"]}
            return Damaged(folder, a.files, a.tracks, a.loose, how, by_hand, names, a.at, a.numbers)

        def waits(folder: str, a: _Album) -> Callable[[Exception], Damaged]:
            """What can't be told of it is no choice: it waits, whole, and nothing of it goes."""
            return lambda _: Damaged(
                folder, a.files, a.tracks, a.loose, WAITS, False, frozenset(), a.at, a.numbers
            )

        for folder, a in albums.items():
            out[folder] = alone(
                partial(chosen, folder, a),
                waits(folder, a),
                log,
                "What happens to a damaged album couldn't be worked out",
                library,
                folder,
            )
        return out

    def _of_files(self, library: int) -> _OfFiles:
        """What is known of the files alone, kept until the library's files or the files left
        be change (the proposals are asked about apart, in _found)."""
        shape = self.libraries.shapes.get(library, 0)
        key = f"{self._hurt_in(library)[0]}#{self._left(library)}#{shape}"
        kept = self._of.get(library)
        if kept is None or kept[0] != key:
            kept = self._of[library] = (key, self._graded(library))
        return kept[1]

    def _graded(self, library: int) -> _OfFiles:
        album_of = {
            piece: album
            for album, pieces in self.libraries.discs(library).items()
            for piece in pieces
        }
        untold = self.libraries.untold(library)
        by_album: dict[str, list[dict[str, Any]]] = defaultdict(list)

        def graded(f: Mapping[str, Any]) -> tuple[str, dict[str, Any]] | None:
            wrong = f["wrong"] or {}
            grade = wrong.get("grade") or (SILENT if f["unread"] and not wrong.get("plays") else 0)
            # A disk that fails says nothing of its files; and what the user left is told no more.
            if not grade or wrong.get("kind") == "disk" or f["name"] in untold.get(f["folder"], ()):
                return None
            album = album_of.get(f["folder"], f["folder"])
            disc = "" if album == f["folder"] else f["folder"].rsplit("/", 1)[-1] + "/"
            return album, {**f, **wrong, "grade": grade, "name": disc + f["name"]}

        def unread(
            f: Mapping[str, Any],
        ) -> Callable[[Exception], tuple[str, dict[str, Any]] | None]:
            """A file whose record can't be made sense of is one that doesn't play: its album
            waits for the user's choice, and is not copied."""

            def stand(_: Exception) -> tuple[str, dict[str, Any]] | None:
                album = album_of.get(str(f.get("folder")), str(f.get("folder")))
                name = str(f.get("name"))
                found = {
                    "name": name,
                    "grade": SILENT,
                    "why": "It couldn’t be read.",
                    "unread": True,
                }
                return album, {**found, "folder": f.get("folder"), "length": 0, "size": 0}

            return stand

        for f in self.libraries.wrong(library):
            one = alone(
                partial(graded, f),
                unread(f),
                log,
                "A damaged file couldn't be read",
                f.get("folder") or "",
                f.get("name") or "",
            )
            if one is not None:
                by_album[one[0]].append(one[1])
        if not by_album:
            return _OfFiles({}, {}, frozenset())
        by_tags, listed = self._shapes(library, by_album, album_of)
        return _OfFiles(by_album, listed, by_tags)

    def _found(self, library: int) -> dict[str, _Album]:
        base = self._of_files(library)
        if not base.by_album:
            return {}
        # Of the proposals only which are copied already, and which are of single tracks.
        # What is in the library already is that one's to tell of.
        gone: set[str] = set()
        known: dict[str, bool] = {}
        for folder, state, copied, held in self.conn.execute(
            "SELECT folder, state, json_extract(detail, '$.copied'),"
            " json_extract(detail, '$.loose') FROM proposals WHERE library_id = ?",
            (library,),
        ):
            if _is_set(copied):
                gone.add(folder)
            if state != "new":
                known[folder] = _is_set(held)
        one = self.libraries.hinted(library, "whole")
        out = {}

        def album_of(folder: str, files: list[dict[str, Any]]) -> _Album | None:
            # Its files may be gone since they were listed: the library was removed meanwhile.
            if folder in gone or (listed := base.listed.get(folder)) is None:
                return None
            names = [name for _disc, _track, name in listed]
            tracks = [track for _disc, track, _name in listed]
            own = all(tracks) and tracks != list(range(1, len(tracks) + 1))
            hurt = {str(f["name"]) for f in files}
            loose = folder not in one and known.get(folder, folder in base.by_tags)
            return _Album(
                tuple(files),
                len(names),
                loose,
                {name: n for n, name in enumerate(names, 1) if name in hurt},
                tuple(tracks) if own and not loose else (),
            )

        def unknown(files: list[dict[str, Any]]) -> Callable[[Exception], _Album | None]:
            """Its damaged files are known, and nothing else of it: it waits for a choice."""
            return lambda _: _Album(tuple(files), len(files), False, {}, ())

        for folder, files in sorted(base.by_album.items()):
            found = alone(
                partial(album_of, folder, files),
                unknown(files),
                log,
                "An album with damaged files couldn't be worked out",
                library,
                folder,
            )
            if found is not None:
                out[folder] = found
        return out

    def _shapes(
        self, library: int, folders: Iterable[str], album_of: Mapping[str, str]
    ) -> tuple[frozenset[str], dict[str, list[tuple[int, int, str]]]]:
        """Which of the folders have tags that say they hold single tracks of many albums
        (decision 0097), where identifying hasn't found that yet. And the files each holds, in
        order: its disc, its track and its name."""
        wanted, tags = set(folders), defaultdict(list)
        listed: dict[str, list[tuple[int, int, str]]] = defaultdict(list)
        disc = 1
        # Only the folders that hold any: the tags of every file of a large library are many.
        pieces = self.libraries.discs(library)
        held = sorted({p for f in wanted for p in (pieces.get(f) or [f])})
        for folder, name, text in self.conn.execute(
            "SELECT folder, name, tags FROM files WHERE library_id = ?"
            " AND folder IN (SELECT value FROM json_each(?)) ORDER BY folder, name",
            (library, json.dumps(held)),
        ):
            if (held := album_of.get(folder, folder)) in wanted:
                its = _tags(text)
                # One that can't be read has no tags: its name says its number, and it is on the
                # disc the file before it is on.
                fresh = not listed[held]
                disc = _count(its.get("disc")) or (1 if fresh or its else disc)
                number = _count(its.get("track")) or _numbered(name)
                part = "" if held == folder else folder.rsplit("/", 1)[-1] + "/"
                listed[held].append((disc, number, part + name))
                tags[held].append({"album": its.get("album"), "artist": its.get("artist")})
        whole = set(album_of.values())
        by_tags = frozenset(
            folder for folder in wanted if folder not in whole and recognised(tags[folder], [])
        )
        return by_tags, {folder: sorted(files) for folder, files in listed.items()}

    def marks(self, library: int) -> Marks:
        """What stays where it is: only of a folder a library's music comes from. Elsewhere
        nothing goes anywhere, and a watched folder has no page to choose on."""
        whole, files = set(), {}
        if not (self.libraries.found(library) or {}).get("source_for"):
            return Marks()
        for folder, found in self.albums(library).items():
            if found.how in (RELEASE, WAITS):
                whole.add(folder)
            elif found.names:
                files[folder] = found.names
        return Marks(frozenset(whole), files)


def _tags(text: str | None) -> dict[str, Any]:
    """A file's tags as kept; none where they can't be read."""
    try:
        found = json.loads(text) if text else {}
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _count(value: Any) -> int:
    """A number a tag holds, as "3" or 3; 0 where it holds none."""
    try:
        return int(value or 0)
    except TypeError, ValueError:
        return 0


def _numbered(name: str) -> int:
    """The track number a file's name begins with, as "03 Song.flac" or "1-03 Song.flac"."""
    found = re.match(r"(?:\d{1,2}[-.])?(\d{1,3})(?!\d)", name)
    return int(found[1]) if found else 0


def _what(
    files: tuple[Mapping[str, Any], ...],
    loose: bool,
    levels: Mapping[int, str],
    said: Mapping[str, int],
) -> tuple[str, frozenset[str]]:
    """What happens to an album, and which of its files are set aside where not all of it is."""
    chosen = said.get("")
    if chosen == _KEPT[RELEASE]:
        return RELEASE, frozenset()
    if chosen == _KEPT[TRACKS]:
        names = frozenset(str(f["name"]) for f in files if said.get(str(f["name"]), 1))
        return (TRACKS if names else COPY), names
    if chosen == _KEPT[COPY]:
        return COPY, frozenset()
    how = levels.get(max(int(f["grade"]) for f in files), WAITS)
    if how in (WAITS, COPY) or (how == RELEASE and not loose):
        return how, frozenset()
    # File by file, one whose own level goes all the same does so here too.
    return TRACKS, frozenset(str(f["name"]) for f in files if levels.get(f["grade"]) != COPY)


DAMAGE_KEY = web.AppKey("damage", DamageService)
HELD = (
    "that album is damaged, and is set aside or waits for your choice under Damaged, in "
    "Identify. Choose Copy anyway there for it to go."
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
        "at_track": found.at.get(name, 0),
        "how": found.of(name),
        # It stays, whatever is chosen.
        "stays": f["unread"],
    }


def _file_of(f: Mapping[str, Any], found: Damaged) -> dict[str, Any]:
    """A damaged file as the page shows it; one that can't be shown, as one that can't be read."""
    return alone(
        partial(of_file, f, found),
        lambda _: {
            "name": str(f.get("name") or ""),
            "format": "",
            "length": 0,
            "size": 0,
            "grade": SILENT,
            "why": "The curator couldn’t read this file’s record.",
            "at_track": 0,
            "how": None,
            "stays": True,
        },
        log,
        "A damaged file couldn't be shown",
        found.folder,
        f.get("name") or "",
    )


async def show(request: web.Request) -> web.Response:
    """The albums of a library with damaged files, how many there are of each level of damage,
    and what happens to them; with folder, that album's files."""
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
            return {"files": [_file_of(f, one) for f in one.files] if one is not None else []}
        named = service.libraries.named(number)
        grades = Counter(int(f["grade"]) for a in albums.values() for f in a.files)
        files, played, last = service.conn.execute(
            "SELECT COUNT(*), COUNT(played), MAX(played) FROM files WHERE library_id = ?",
            (number,),
        ).fetchone()
        worst = Counter(a.worst for a in albums.values())
        # How many files of a mixed folder went before it was found damaged.
        went = dict(
            service.conn.execute(
                "SELECT folder, json_extract(detail, '$.loose.went') FROM proposals"
                " WHERE library_id = ? AND json_extract(detail, '$.loose.went') > 0",
                (number,),
            ).fetchall()
        )

        def row_of(a: Damaged) -> dict[str, Any]:
            return {
                "folder": a.folder,
                "title": (named.get(a.folder) or {}).get("title") or "",
                "artist": (named.get(a.folder) or {}).get("artist") or "",
                "loose": a.loose,
                "tracks": a.tracks,
                "damaged": len(a.files),
                "worst": a.worst,
                "how": a.how,
                "by_hand": a.by_hand,
                # Where its damaged files are among its tracks, and those set aside.
                "at": sorted(a.at.values()),
                "aside": sorted(a.at[n] for n in a.names if n in a.at),
                **({"numbers": a.numbers} if a.numbers and a.tracks <= SHOWN else {}),
                **({"went": went[a.folder]} if a.folder in went else {}),
            }

        def unlisted(a: Damaged) -> Callable[[Exception], dict[str, Any]]:
            """The album is there, damaged, waiting, and says what it can."""
            return lambda _: {
                "folder": a.folder,
                "title": "",
                "artist": "",
                "loose": False,
                "tracks": a.tracks,
                "damaged": len(a.files),
                "worst": SILENT,
                "how": WAITS,
                "by_hand": False,
                "at": [],
                "aside": [],
                "error": COULDNT,
            }

        rows = [
            alone(
                partial(row_of, a),
                unlisted(a),
                log,
                "A damaged album couldn't be listed",
                number,
                a.folder,
            )
            for a in sorted(albums.values(), key=lambda a: (-a.worst, a.folder.casefold()))
        ]
        return {
            "rows": rows,
            "levels": {str(g): how for g, how in service.levels(number).items()},
            # How many files are damaged so, and how many albums at worst.
            "grades": {str(g): grades.get(g, 0) for g in GRADES},
            "albums": {str(g): worst.get(g, 0) for g in GRADES},
            "files": files,
            "played": played,
            "last": last,
            "unplayed": len(checks.unplayed(number)),
            # Whether anything goes from here into a library: only then there is a choice.
            "goes": library["mode"] if library["source_for"] else None,
        }

    return await worked_out(request, found)


async def choose_for_level(request: web.Request) -> web.Response:
    """What happens to a level of damage."""
    service = request.app[DAMAGE_KEY]
    body = await read_json(request, {"level": int, "how": str})
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if body["level"] not in GRADES or body["how"] not in _KEPT:
        return refuse("level", UNEXPECTED, 422)
    await asyncio.to_thread(service.choose_level, int(library["id"]), body["level"], body["how"])
    return web.json_response({"level": body["level"], "how": body["how"]})


async def choose_for_one(request: web.Request) -> web.Response:
    """What happens to one album, by its level again without "how"; or to one file of it."""
    service = request.app[DAMAGE_KEY]
    body = await read_json(
        request,
        {"folder": str, "how": str, "name": str, "aside": bool},
        optional=("how", "name", "aside"),
    )
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    number, folder, how = int(library["id"]), body["folder"], body.get("how")
    if (how is not None and how not in _KEPT) or ("name" in body) != ("aside" in body):
        return refuse("how", UNEXPECTED, 422)
    found = (await asyncio.to_thread(service.albums, number)).get(folder)
    if found is None:
        return refuse("nothing", "that album isn’t damaged any more. Reload the page.", 409)
    if "name" in body:
        if body["name"] not in {str(f["name"]) for f in found.files}:
            return refuse("nothing", "that file isn’t damaged any more. Reload the page.", 409)
        await asyncio.to_thread(service.choose_file, number, folder, body["name"], body["aside"])
    else:
        await asyncio.to_thread(service.choose_album, number, folder, how)
    return web.json_response({"folder": folder})


COLUMNS = (
    "Folder",
    "File",
    "How it sounds",
    "Dropouts",
    "Seconds lost",
    "Longest",
    "First at",
    "What is wrong",
    "What happens to it",
)
_HAPPENS = {COPY: "goes into the library", "aside": "set aside", None: "not chosen yet"}


def _unlisted_row(album: Damaged, f: Mapping[str, Any], _error: Exception) -> list[Any]:
    """A damaged file whose record can't be made sense of: its row says so."""
    name = _cell(str(f.get("name", "")))
    return [_cell(album.folder), name, "", "", "", "", "", COULDNT, ""]


def _cell(text: str) -> str:
    """A name a spreadsheet would take for a formula, kept from it."""
    return f"'{text}" if text[:1] in ("=", "+", "@") else text


async def listed(request: web.Request) -> web.Response:
    """Every damaged file, as a table to look for whole copies with."""
    service = request.app[DAMAGE_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)

    def made() -> str:
        out = io.StringIO()
        table = csv.writer(out)
        table.writerow(COLUMNS)

        def row_of(album: Damaged, f: Mapping[str, Any]) -> list[Any]:
            return [
                _cell(album.folder),
                _cell(str(f["name"])),
                SAYS[f["grade"]],
                f.get("count", ""),
                f.get("lost", ""),
                f.get("longest", ""),
                clock(f["at"]) if "at" in f else "",
                f.get("why") or f.get("error") or "",
                _HAPPENS[album.of(str(f["name"]))] if library["source_for"] else "",
            ]

        for album in service.albums(int(library["id"])).values():
            for f in album.files:
                table.writerow(
                    alone(
                        partial(row_of, album, f),
                        partial(_unlisted_row, album, f),
                        log,
                        "A damaged file couldn't be listed",
                        album.folder,
                        f.get("name") or "",
                    )
                )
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
    app.router.add_post(r"/api/libraries/{id:\d+}/damage/levels", choose_for_level)
    app.router.add_post(r"/api/libraries/{id:\d+}/damage/choices", choose_for_one)
