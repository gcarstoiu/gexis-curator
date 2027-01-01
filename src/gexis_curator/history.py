# SPDX-License-Identifier: GPL-3.0-or-later
"""History: every action taken in a library, newest first, and the Undo of each one or of one
album of it. An action is a job the user started, or the curator did for them (_KINDS); its
albums or artists, what came of each and what of it can still be put back are worked out from
the job's units and the undo records as a page asks, never for the whole of it."""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import logging
import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlencode

from aiohttp import web

from . import apply as apply_module
from . import artists as artists_module
from . import job_names
from .alone import alone
from .apply import APPLY_KEY, ApplyService, CantUndo, _went
from .artists import ARTISTS_KEY, ArtistService
from .body import NO_JOB, NO_LIBRARY, UNEXPECTED, read_json, refuse
from .jobs import SCHEDULER_KEY, Jobs, plain
from .trail import Trail

log = logging.getLogger(__name__)

# How many actions a page holds at most and by default; how many albums or artists of one.
MOST = 200
PAGE = 40
ITEMS = 500
HUNDRED = 100

CLEARED = "Its undo records were cleared"
DUPLICATE = "Deleted since, as a duplicate"
NOTHING = "No files changed"
DELETED = "Deleted for good"
UNREAD = "Its record couldn’t be read"
ONLY_WHOLE = "Goes back only with the whole action"

# The jobs of a library that are actions, one row each. Those that put back are no rows: they
# mark the rows they put back. Checks that follow a write are not the user's.
_HEAD = "CAST(substr(library, 1, instr(library || ':', ':') - 1) AS INTEGER)"
_KINDS = (
    "(kind IN ('apply', 'artists', 'delete-copies', 'health', 'models')"
    " OR (kind IN ('artist-files', 'album-artist') AND json_extract(params, '$.action') = 'write')"
    " OR (kind = 'match' AND COALESCE(json_extract(params, '$.extras'), 0) = 0)"
    " OR (kind = 'scan' AND (json_extract(params, '$.load') IS NOT NULL"
    " OR (json_extract(params, '$.group') IS NULL AND @head@ NOT IN"
    " (SELECT value FROM json_each(:watched))))))"
).replace("@head@", _HEAD)
_ENDED = (
    "(state = 'finished' OR (state = 'cancelled' AND EXISTS"
    " (SELECT 1 FROM units u WHERE u.job_id = jobs.id AND u.state = 'done')))"
)
# The jobs that write to files and can be put back.
_UNDOABLE = ("apply", "artists", "artist-files", "album-artist")
# Those of artists' and albums' files.
_OF_ARTISTS = ("artists", "artist-files", "album-artist")

# What the fields of an edit are called in a sentence.
_FIELDS = {
    "album": "album title",
    "albumartist": "album artist",
    "artist": "artist",
    "title": "title",
    "year": "year",
    "genre": "genre",
    "disc": "disc",
    "track": "track number",
    "bpm": "tempo",
    "initial_key": "key",
    "mood": "mood",
    "lyrics": "lyrics",
    "comments": "comments",
    "composer": "composer",
    "label": "label",
}


# What an action whose record can't be read says where its albums are asked for.
_UNREAD = "the record of that action couldn’t be read. Its files are as they were."


class Broken(Exception):
    """A job whose records can't be read: its row says so."""


class Unit(NamedTuple):
    """What a row needs of a unit, read without the whole of its result."""

    seq: int
    subject: str
    state: str
    error: str | None
    result: str | None  # the result's own state
    reason: str | None
    code: str | None
    to: str | None
    into: int | None
    mode: str | None
    groups: str | None  # the type of its groups, as json_type says it
    loose: str | None
    read: Any
    listed: int | None  # how many files its result lists as written, if it lists them
    changes: int | None  # what it wrote, renamed or moved; None where its result doesn't count


@dataclass
class Item:
    """One album or artist of an action: what came of it, and whether it can go back."""

    key: str
    subject: str
    home: tuple[int, str] | None = None  # the library and folder it is in now
    state: str = "written"  # written, nothing or failed
    can: bool = False
    undone_at: str | None = None
    why: str | None = None
    title: str | None = None  # already known: a group of a mixed folder, or an artist
    artist: str | None = None
    cover: str | None = None
    kind: str = "album"
    mbid: str | None = None
    number: str | None = None  # an artist's number, which its files' jobs name it by
    undoing: bool = False
    original: tuple[int, str] | None = None  # where it was before, if that is another place
    note: str | None = None  # why the last Undo of it left it as it is
    whole: bool = False  # it can go back, but only with all else of its folder


# ---- keys and cursors: opaque to the screens ----


def _encoded(value: Any) -> str:
    text = json.dumps(value, separators=(",", ":"))
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def _decoded(text: str) -> Any:
    try:
        return json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))
    except ValueError, binascii.Error:
        return None


def _key(**parts: Any) -> str:
    return _encoded({k: v for k, v in parts.items() if v is not None})


def _album(home: tuple[int, str] | None) -> dict[str, Any] | None:
    return {"library": home[0], "folder": home[1]} if home else None


def _home_key(album: Mapping[str, Any] | None) -> str | None:
    return f"{album['library']}:{album['folder']}" if album else None


# ---- what a page holds ----


def scope(service: ApplyService, library: int) -> tuple[list[int], list[int]]:
    """The libraries whose jobs are a library's: its own, the folders its music comes from and
    the folders watched for it; and, of all libraries, the watched folders."""
    every = service.libraries.all(counts=False)
    own = [
        int(lib["id"])
        for lib in every
        if lib["id"] == library
        or lib.get("source_for") == library
        or lib.get("watched_for") == library
    ]
    return own, [int(lib["id"]) for lib in every if lib.get("watched_for")]


def _page(
    conn: sqlite3.Connection,
    own: Sequence[int],
    watched: Sequence[int],
    before: tuple[str, int] | None,
    most: int,
    number: int | None = None,
) -> list[tuple[Any, ...]]:
    """The next jobs that are actions, newest first by when they began, then by number; or one."""
    given: dict[str, Any] = {
        "own": json.dumps(list(own)),
        "watched": json.dumps(list(watched)),
        "most": most,
    }
    where = ""
    if before is not None:
        given.update(at=before[0], number=before[1])
        where = (
            " AND (COALESCE(started, created) < :at"
            " OR (COALESCE(started, created) = :at AND id < :number))"
        )
    if number is not None:
        given["one"] = number
        where += " AND id = :one"
    rows = conn.execute(
        "SELECT id, library, kind, state, params, created, started, finished,"  # noqa: S608
        " COALESCE(started, created) FROM jobs"
        f" WHERE ({_HEAD} IN (SELECT value FROM json_each(:own)) OR library = 'sound:models')"
        f" AND {_ENDED} AND {_KINDS}{where}"
        " ORDER BY COALESCE(started, created) DESC, id DESC LIMIT :most",
        given,
    ).fetchall()
    return [tuple(r) for r in rows]


_UNITS = (
    "SELECT seq, subject, state, error, json_extract(result, '$.state'),"
    " json_extract(result, '$.reason'), json_extract(result, '$.code'),"
    " json_extract(result, '$.to'), json_extract(result, '$.into'), json_extract(result, '$.mode'),"
    " json_type(result, '$.groups'), json_type(result, '$.loose'), json_extract(result, '$.read'),"
    " CASE WHEN json_type(result, '$.written') = 'array'"
    " THEN json_array_length(result, '$.written') END,"
    " CASE WHEN json_type(result, '$.written') IS NULL THEN NULL ELSE"
    " COALESCE(json_extract(result, '$.written'), 0)"
    " + COALESCE(json_extract(result, '$.renamed'), 0)"
    " + COALESCE(json_extract(result, '$.moved'), 0)"
    " + (json_extract(result, '$.cover') IS NOT NULL) END"
    " FROM units WHERE job_id = ? AND state IN ('done', 'failed') ORDER BY seq"
)


@contextlib.contextmanager
def _readable() -> Iterator[None]:
    """A record SQLite can't read is a broken one; any other fault is the database's own."""
    try:
        yield
    except sqlite3.OperationalError as error:
        if "malformed" in str(error):
            raise Broken from error
        raise


def _units(conn: sqlite3.Connection, job: int) -> list[Unit]:
    with _readable():
        return [Unit(*row) for row in conn.execute(_UNITS, (job,))]


class Removal(NamedTuple):
    """A put-back of the files written for an artist or an album: of which job's run, if it
    named one, and when."""

    kind: str
    library: int
    run: int | None
    subject: str
    when: str


class Back(NamedTuple):
    """When something was put back, and by which job."""

    when: str
    by: int


# By job: each album put back, by its folder and, of one of several that came out of that folder,
# where it was as it went back.
Undone = dict[int, dict[tuple[str, str | None], Back]]
# The same, of those an Undo left as they are: why.
Left = dict[int, dict[tuple[str, str | None], tuple[int, str]]]


def _undone(conn: sqlite3.Connection, after: int) -> tuple[Undone, list[Removal], Left]:
    """What has been put back by the jobs made after the one numbered `after`, in one pass: by
    job, each album (its folder, and where it is, if it is one of several of that folder) and
    when; the puts back of artists' and albums' files, which belong to every write they took
    away; and why an Undo left an album as it is."""
    done: Undone = defaultdict(dict)
    left: Left = defaultdict(dict)
    removals: list[Removal] = []
    rows = conn.execute(
        "SELECT j.id, j.kind, j.library, json_extract(j.params, '$.of'),"
        " json_extract(j.params, '$.run'),"
        " json_extract(j.params, '$.action'), json_extract(j.params, '$.album'), u.subject,"
        " COALESCE(u.finished, j.finished, j.started, j.created), u.state,"
        " json_extract(u.result, '$.state'), json_extract(u.result, '$.also'),"
        " json_extract(u.result, '$.removed'), json_extract(u.result, '$.left'),"
        " COALESCE(json_extract(u.result, '$.reason'), u.error)"
        # One whose result can't be read takes no other with it.
        " FROM jobs j JOIN (SELECT job_id, subject, state, finished, error,"
        " CASE WHEN json_valid(result) THEN result END AS result FROM units) u ON u.job_id = j.id"
        " WHERE j.id > ? AND j.kind IN ('undo', 'artist-files', 'album-artist')"
        # What went with an album is told whatever came of the album itself, and as it goes.
        " AND (u.state IN ('done', 'failed') OR json_extract(u.result, '$.also') IS NOT NULL)"
        " ORDER BY j.id",
        (after,),
    ).fetchall()
    for by, kind, queue, of, run, action, album, subject, *came in rows:
        when, ended, state, also, removed, notes, reason = came
        back = Back(str(when), int(by))
        head = str(queue).split(":")[0]
        library = int(head) if head.isdigit() else 0
        if kind == "undo" and of is not None:
            at = (str(subject), _home_key(json.loads(album) if album else None))
            if ended == "done" and state in ("undone", "partly undone"):
                done[int(of)][at] = back
            elif ended == "failed" or state == "not undone":
                said = " ".join(map(str, json.loads(notes))) if notes else str(reason or "")
                left[int(of)][at] = (int(by), plain(said))
            for other in json.loads(also) if also else []:
                there = (str(other["folder"]), _home_key(other.get("album")))
                done[int(other["job"])][there] = back
        elif kind == "artist-files" and (ended == "failed" or state == "not done"):
            if (number := of if action == "undo" else run) is not None:
                left[int(number)][(f"#{subject}", None)] = (int(by), plain(str(reason or "")))
        elif kind == "artist-files" and action == "undo" and of is not None:
            if state == "undone":
                done[int(of)][(f"#{subject}", None)] = back
        elif (
            kind in ("artist-files", "album-artist")
            and action == "remove"
            and state == "removed"
            and removed
            and json.loads(removed)
        ):
            ran = int(run) if run is not None else None
            removals.append(Removal(kind, library, ran, str(subject), str(when)))
    return done, removals, left


# ---- naming albums and artists ----


class Names:
    """How albums and artists are called, and the addresses of their covers and pictures."""

    def __init__(self, libraries: Any, artists: ArtistService) -> None:
        self.libraries, self.artists = libraries, artists
        self._kept: dict[tuple[int, str], tuple[str, str, str | None] | None] = {}

    def album(self, library: int, folder: str) -> tuple[str, str, str | None] | None:
        """An album's title, its artist and the address its cover is shown by, as Library does;
        None where the library hasn't it."""
        at = (library, folder)
        if at not in self._kept:
            self._kept[at] = alone(
                lambda: self._album(library, folder),
                lambda _: None,
                log,
                "An album of History couldn't be named",
                library,
            )
        return self._kept[at]

    def _album(self, library: int, folder: str) -> tuple[str, str, str | None] | None:
        named = self.libraries.named_one(library, folder)
        if not named:
            return None
        row = self.libraries.conn.execute(
            "SELECT cover FROM folders WHERE library_id = ? AND folder = ?", (library, folder)
        ).fetchone()
        cover = row[0] if row else None
        address = None
        if cover or named.get("embedded"):
            # Changed with the cover, as Library's own address is.
            v = f"{cover or ''}{1 if named.get('embedded') else 0}{named.get('art') or ''}"
            query = urlencode({"folder": folder, "v": v, "size": "small"})
            address = f"/api/libraries/{library}/album/cover?{query}"
        return str(named.get("title") or folder), str(named.get("artist") or ""), address

    def released(self, library: int, folder: str) -> tuple[str, str] | None:
        """An album that waits in Identify, by the release it is, as its copy was called; else by
        its own tags."""
        row = self.libraries.conn.execute(
            "SELECT json_extract(brief, '$.release.title'), json_extract(brief, '$.release.artist')"
            " FROM proposals WHERE library_id = ? AND folder = ? AND json_valid(brief)",
            (library, folder),
        ).fetchone()
        if row and row[0]:
            return str(row[0]), str(row[1] or "")
        found = self.album(library, folder)
        return (found[0], found[1]) if found else None

    def artist(self, library: int, mbid: str, given: str | None) -> tuple[str, str | None]:
        """An artist's name, and the address of its picture where one is kept."""
        found = self.artists.artists.one(library, mbid)
        detail = found["detail"] if found else {}
        name = str(detail.get("name") or given or mbid)
        staged = str((detail.get("picture") or {}).get("staged") or "")
        if found and staged and (self.artists.staging / staged).is_file():
            return name, f"/api/artists/{found['id']}/picture?size=small"
        return name, None


class _Named(NamedTuple):
    """How an album was called as it came into a library, or the library and folder it was in."""

    said: tuple[str, str | None] | None
    home: tuple[int, str] | None = None


# The albums that were written, each by its job and with its result.
_WROTE = (
    "FROM jobs j JOIN (SELECT job_id, subject, CASE WHEN json_valid(result) THEN result END"
    " AS result FROM units WHERE state = 'done') u ON u.job_id = j.id"
    " WHERE j.kind = 'apply' AND json_extract(u.result, '$.state') = 'applied'"
)


@dataclass
class Context:
    """What a page is worked out from."""

    apply: ApplyService
    artists: ArtistService
    names: Names
    trail: Trail
    undone: Undone
    removals: list[Removal]
    left: Left
    _written: dict[int, set[tuple[str, str, str]]] = field(default_factory=dict)
    _went: dict[int, list[tuple[int, str, str]]] = field(default_factory=dict)
    _came: dict[int, list[tuple[int, str, _Named]]] = field(default_factory=dict)

    @property
    def jobs(self) -> Jobs:
        return self.apply.jobs

    def _renamed(self, library: int) -> list[tuple[int, str, str]]:
        """Every new folder an album of a library was given where it is, in order: the job, the
        folder it had and the one it got."""
        if library not in self._went:
            self._went[library] = [
                (int(number), str(old), str(new))
                for number, old, new in self.jobs.conn.execute(
                    f"SELECT j.id, u.subject, json_extract(u.result, '$.to') AS new {_WROTE}"
                    " AND json_extract(j.params, '$.library') = ?"
                    # These give no folder another name, and are most of all there is.
                    " AND COALESCE(json_extract(j.params, '$.find'), '')"
                    " NOT IN ('lyrics', 'sound', 'covers', 'clean', 'tags')"
                    " AND json_extract(u.result, '$.mode') = 'inplace'"
                    " AND new IS NOT NULL AND new != u.subject ORDER BY j.id",
                    (library,),
                )
            ]
        return self._went[library]

    def now(self, library: int, folder: str, job: int, by: int | None = None) -> str:
        """The folder an album has now that had this one after a job, or had as another job was
        made (by): through every new name it was given since and that stands, or stood then."""
        for number, old, new in self._renamed(library):
            back = self.undone.get(number, {}).get((old, None))
            stood = back is None or (by is not None and back.by >= by)
            if number > job and (by is None or number < by) and old == folder and stood:
                folder = new
        return folder

    def back(self, job: int, subject: str, home: tuple[int, str] | None) -> str | None:
        """When an album of a job was put back, if it was: with its folder whole, or by itself,
        by the folder it had then. home: where the job left it, if several came out of one."""
        put = self.undone.get(job, {})
        if (whole := put.get((subject, None))) is not None:
            return whole.when
        for (folder, at), back in put.items():
            if folder == subject and self._was_it(job, at, home, back.by):
                return back.when
        return None

    def _was_it(self, job: int, at: str | None, home: tuple[int, str] | None, by: int) -> bool:
        """Whether an Undo (by) of an album in this folder (at) was of the one a job left there."""
        if at is None or home is None:
            return False
        return at in (_home_key(_album(h)) for h in ((home[0], self.now(*home, job, by)), home))

    def stayed(self, job: int, subject: str, home: tuple[int, str] | None) -> str | None:
        """Why the last Undo of an album of a job left it as it is, if it did."""
        said = None
        for (folder, at), (by, why) in self.left.get(job, {}).items():
            if folder == subject and (at is None or self._was_it(job, at, home, by)):
                said = why or said
        return said

    def was(self, library: int, folder: str, job: int) -> _Named | None:
        """An album that isn't in the library any more, such as a copy that was deleted: where it
        came from, or what it was called as it came."""
        for number, old, new in reversed(self._renamed(library)):
            if number < job and new == folder:
                folder = old
        if library not in self._came:
            self._came[library] = []
            for number, own, subject, to, groups in self.jobs.conn.execute(
                "SELECT j.id, json_extract(j.params, '$.library'), u.subject,"
                f" json_extract(u.result, '$.to'), json_extract(u.result, '$.groups') {_WROTE}"
                # Only what was copied or moved came from somewhere.
                " AND COALESCE(json_extract(j.params, '$.copies'),"
                " json_extract(j.params, '$.moves'), json_extract(j.params, '$.place')) IS NOT NULL"
                " AND json_extract(u.result, '$.into') = ? ORDER BY j.id",
                (library,),
            ):
                for group in json.loads(groups) if groups else ():
                    if group.get("to") and group.get("title"):
                        said = (str(group["title"]), group.get("artist"))
                        self._came[library].append((int(number), str(group["to"]), _Named(said)))
                if to is not None and not groups:
                    at = _Named(None, (int(own), str(subject)))
                    self._came[library].append((int(number), str(to), at))
        came = [named for n, to, named in self._came[library] if n <= job and to == folder]
        return came[-1] if came else None

    def album_files(self, library: int) -> set[tuple[str, str, str]]:
        """The files the curator wrote into albums credited to several artists and that are
        still on its books: folder, name and checksum."""
        if library not in self._written:
            self._written[library] = {
                (str(w["folder"]), str(w["name"]), str(w["sha256"]))
                for row in self.artists.artists.albums(library).values()
                for w in row["written"]
                if "folder" in w and "sha256" in w
            }
        return self._written[library]


# ---- the items of an action ----


def _state(unit: Unit, strict: bool = True) -> str:
    if unit.state == "failed" or unit.result in (
        "not applied",
        "not edited",
        "refused",
        "not done",
    ):
        return "failed"
    if unit.result == "nothing" or (unit.result == "applied" and unit.changes == 0):
        return "nothing"
    if strict and unit.result not in ("applied", "written", None):
        return "nothing"  # its result says why it did nothing: already named, up to date
    return "written"


def _reason(unit: Unit) -> str | None:
    """Why a unit wasn't written, in words: what it returned, else why it failed."""
    said = unit.reason or (plain(unit.error) if unit.error else None)
    return said[0].upper() + said[1:] if said else None


def _apply_items(ctx: Context, job: dict[str, Any], units: list[Unit]) -> list[Item]:
    number, own = int(job["id"]), int(job["params"]["library"])
    source_for = (ctx.apply.libraries.found(own) or {}).get("source_for")
    open_ = set(ctx.apply.undo.folders(number))
    put = ctx.undone.get(number, {})
    whens = {subject: back.when for (subject, _), back in put.items()}
    items: list[Item] = []
    for unit in units:
        state, folder = _state(unit), unit.subject
        if unit.groups == "array" or unit.loose == "object":
            items += _offered(_mixed_items(ctx, job, unit, own, source_for, open_), folder in open_)
            continue
        went = _went(own, source_for, {"into": unit.into, "mode": unit.mode})
        items.append(
            Item(
                key=_key(f=folder),
                subject=folder,
                home=(went, unit.to or folder),
                original=(own, folder),
                state=state,
                can=folder in open_,
                undone_at=whens.get(folder),
                why=_reason(unit) if state != "written" else None,
            )
        )
    return items


def _offered(items: list[Item], open_: bool) -> list[Item]:
    """What a mixed folder came to, where something of it can still be put back (open_): what has
    no Undo of its own, as songs that went to several folders, goes back with the whole action;
    so that an action always offers what can be undone."""
    if not open_:
        return items
    rest = [i for i in items if not i.can and not i.undone_at]
    wrote = [i for i in rest if i.state == "written"]
    # Where none of them says so, as of a write that broke off, any of them may be it.
    for item in wrote or ([] if any(i.can for i in items) else rest):
        item.whole = True
    if len(items) == 1 and items[0].whole:
        items[0].can, items[0].whole = True, False
        items[0].key = _key(f=items[0].subject)
    return items


def _mixed_items(
    ctx: Context,
    job: dict[str, Any],
    unit: Unit,
    own: int,
    source_for: int | None,
    open_: set[str],
) -> list[Item]:
    """What a mixed folder came to: each album of it, and its single songs as one, as they were
    asked for; where that wasn't kept, each place its songs went to."""
    number, folder = int(job["id"]), unit.subject
    result = ctx.jobs.result(number, folder) or {}
    lies = _lies(ctx, number, folder) if folder in open_ else (lambda _place: False)
    out: list[Item] = []
    others = (result.get("loose") or {}).get("others") or []
    singles = [o for o in others if o.get("kind") == "single"]
    if isinstance(result.get("groups"), list):
        for group in result["groups"]:
            songs, went = group.get("kind") == "songs", int(group.get("went") or 0)
            to = group.get("to")
            home = (_went(own, source_for, result), str(to)) if to else None
            if songs and len(singles) > 1:
                home = None  # only the first of the folders they went to is told of them
            count = went or int(group.get("asked") or 0)
            state = "written" if went else "failed" if group.get("why") else "nothing"
            title = f"{count} single {'song' if count == 1 else 'songs'}" if songs else None
            # Songs that went to several folders are told apart from the others of their folder
            # only where there are no others.
            alone = home is None and len(result["groups"]) == 1
            out.append(
                Item(
                    key=_key(
                        f=folder,
                        a=_album(home),
                        g=None if home or alone else group.get("key"),
                    ),
                    subject=folder,
                    home=home,
                    state=state,
                    can=folder in open_ if alone and went else bool(home and lies(home)),
                    undone_at=ctx.back(number, folder, home),
                    why=None if state == "written" else (group.get("why") or _reason(unit)),
                    title=title or group.get("title") or None,
                    artist=None if songs else group.get("artist"),
                    kind="songs" if songs else "album",
                )
            )
        return out
    loose = result.get("loose") or {}
    places = [loose["home"]] if loose.get("home") else []
    for place in [*places, *(loose.get("others") or [])]:
        home = (int(place["library"]), str(place["folder"]))
        out.append(
            Item(
                key=_key(f=folder, a=_album(home)),
                subject=folder,
                home=home,
                can=lies(home),
                undone_at=ctx.back(number, folder, home),
            )
        )
    return out


def _lies(ctx: Context, number: int, folder: str) -> Callable[[tuple[int, str]], bool]:
    """Whether a job still has records of files that lie in an album: for the albums a folder
    was taken apart into."""
    records = ctx.apply.undo.outline(number, folder)
    where = [str(r["after"] or r["before"]) for r in records if r["action"] != "folder"]
    return lambda place: any(p.startswith(f"{ctx.trail.path(place)}/") for p in where)


def _artist_items(ctx: Context, job: dict[str, Any], units: list[Unit]) -> list[Item]:
    number, library = int(job["id"]), int(job["params"]["library"])
    topics = artists_module.refreshed(job["params"])
    names = job["params"].get("names") or {}
    put = ctx.undone.get(number, {})
    finished = str(job.get("finished") or job.get("started") or "")  # a cancelled one has no end
    items: list[Item] = []
    for unit in units:
        numbered = unit.subject.isdigit() and job["kind"] == "artist-files"
        row = ctx.artists.artists.get(int(unit.subject)) if numbered else None
        mbid = str(row["mbid"]) if row else (None if numbered else unit.subject)
        found = ctx.artists.artists.one(library, mbid) if mbid else None
        state = _state(unit)
        if unit.state == "done" and (unit.result == "kept" or unit.listed == 0):
            state = "nothing"  # its folder had files of the user's, which stay
        can = False
        if found is not None and state == "written" and found["state"] != "writing":
            if topics:
                can = any(
                    artists_module.refresh_stands(ctx.artists, library, str(mbid), number, t)
                    for t in topics
                )
            else:
                with_library = {**found, "library": library, "mbid": mbid}
                can = bool(artists_module._of_run(ctx.artists, with_library, number)[0])
        # Part of what a refresh brought may be undone, and the rest stand still (can).
        back = put.get((f"#{found['id']}", None)) if found else None
        gone = None
        # With the artist's last album, as that was undone.
        if found and str(went := found["detail"].get(artists_module.WENT) or "") >= finished:
            gone = str(went) or None
        for event in ctx.removals:
            if (
                found is not None
                and event.kind == "artist-files"
                and event.subject == str(found["id"])
                and event.library == library
                and event.run in (None, number)
                and event.when >= finished
            ):
                gone = max(gone or "", event.when)
        items.append(
            Item(
                key=_key(m=mbid),
                subject=unit.subject,
                state=state,
                can=can and gone is None,
                undone_at=gone or (back.when if back is not None and not can else None),
                why=_reason(unit) if state != "written" else None,
                title=str(names.get(str(mbid)) or "") or None,
                kind="artist",
                mbid=mbid,
                number=str(found["id"]) if found else None,
            )
        )
    return items


def _album_artist_items(ctx: Context, job: dict[str, Any], units: list[Unit]) -> list[Item]:
    """Each album of several artists that was given the picture and biography of one of them:
    whether what was written is still there."""
    number, library = int(job["id"]), int(job["params"]["library"])
    finished = str(job.get("finished") or job.get("started") or "")  # a cancelled one has no end
    stands = ctx.album_files(library)
    items: list[Item] = []
    for unit in units:
        result = ctx.jobs.result(number, unit.subject) or {}
        state = _state(unit)
        wrote = [w for w in result.get("written") or [] if isinstance(w, dict)]
        if state == "written" and not wrote:
            state = "nothing"
        can = any((unit.subject, str(w["name"]), str(w["sha256"])) in stands for w in wrote)
        when = None
        for event in ctx.removals:
            if (
                event.kind == "album-artist"
                and event.library == library
                and event.subject == unit.subject
                and event.when >= finished
            ):
                when = max(when or "", event.when)
        items.append(
            Item(
                key=_key(f=unit.subject),
                subject=unit.subject,
                home=(library, unit.subject),
                state=state,
                can=can and when is None,
                undone_at=when,
                why=_reason(unit) if state != "written" else None,
            )
        )
    return items


def _folder_items(job: dict[str, Any], units: list[Unit]) -> list[Item]:
    """The folders of a job with no Undo to offer for them."""
    own = int(job["params"].get("library") or 0)
    return [
        Item(
            key=_key(f=unit.subject),
            subject=unit.subject,
            home=(own, unit.subject),
            state=_state(unit, False),
            why=_reason(unit) if _state(unit, False) != "written" else None,
        )
        for unit in units
    ]


def _why(ctx: Context, job: Mapping[str, Any], item: Item) -> str | None:
    """Why an album or artist has no Undo that hasn't been put back; None for one that has."""
    if item.can or item.undone_at:
        return None
    if item.whole:
        return ONLY_WHOLE
    if item.why:
        return item.why
    if item.state != "written":
        return "It wasn’t written"
    if item.home is not None:
        library, folder = item.home[0], ctx.now(*item.home, int(job["id"]))
        gone = ctx.jobs.deleted_as_copy(library, folder)
        if gone is not None and gone[1] >= str(job.get("started") or ""):
            return DUPLICATE
    return CLEARED


def items_of(ctx: Context, job: dict[str, Any], units: list[Unit]) -> list[Item]:
    """An action's albums or artists in the job's order, those not written last."""
    kind = job["kind"]
    if kind == "apply":
        items = _apply_items(ctx, job, units)
    elif kind in ("artists", "artist-files"):
        items = _artist_items(ctx, job, units)
    elif kind == "album-artist":
        items = _album_artist_items(ctx, job, units)
    else:
        items = _folder_items(job, units)
    for item in items:
        if item.can and kind == "apply":
            item.note = ctx.stayed(int(job["id"]), item.subject, item.home)
        elif item.can and item.number:
            item.note = ctx.stayed(int(job["id"]), f"#{item.number}", None)
    return sorted(items, key=lambda item: item.state != "written")


def _titled(ctx: Context, job: dict[str, Any], item: Item) -> tuple[str, str | None, str | None]:
    """An item's title, its artist and its cover or picture: as it is in the library now, else
    as it was where it came from, else as its folder is called."""
    if item.kind in ("artist", "songs") or (item.title and item.kind != "album"):
        if item.kind == "artist" and item.mbid:
            name, picture = ctx.names.artist(int(job["params"]["library"]), item.mbid, item.title)
            return name, None, picture
        return str(item.title), item.artist, None
    number = int(job["id"])
    for place in (item.home, item.original):
        if place is None:
            continue
        if item.home is not None and place[0] != item.home[0]:
            # Its copy is gone: as that was called, by the release it is.
            if (known := ctx.names.released(*place)) is not None:
                return known[0], known[1] or item.artist, None
            continue
        # By the folder it has now: another album may have the one it was left in.
        found = ctx.names.album(place[0], ctx.now(*place, number))
        if found is not None:
            title, artist, cover = found
            return title, artist or item.artist, cover if place == item.home else None
    if item.title:
        return item.title, item.artist, None
    if item.home is not None and (was := ctx.was(*item.home, number)) is not None:
        if was.said is not None:
            return was.said[0], was.said[1], None
        if was.home is not None and (known := ctx.names.released(*was.home)) is not None:
            return known[0], known[1] or None, None
    base = (item.home or (0, item.subject))[1]
    return item.title or base.rsplit("/", 1)[-1] or base, item.artist, None


# ---- the lines of the rows ----


def _listed(words: Sequence[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _icon(ctx: Context, job: dict[str, Any]) -> str:
    kind, params = job["kind"], job["params"]
    if kind in _OF_ARTISTS:
        return "artists"
    fixed = {
        "match": "identify",
        "scan": "check",
        "delete-copies": "dupes",
        "health": "health",
        "models": "models",
    }
    if kind in fixed:
        return fixed[kind]
    if params.get("place") or params.get("copies") or params.get("moves"):
        return "move"
    if params.get("quarantine"):
        return "aside"
    if params.get("cover_only"):
        return "covers"
    if params.get("find") in ("covers", "lyrics", "sound", "clean", "rename", "names"):
        return str(params["find"])
    if params.get("find") == "sort":
        return "sort"
    what = ctx.jobs.writes(job)
    shown = {"identify": "tags", "tags": "tags", "move": "move", "copy": "move", "aside": "aside"}
    if len(what) == 1:
        one = what[0]
        return shown.get(
            one,
            one
            if one in ("covers", "lyrics", "sound", "clean", "rename", "names", "edit", "sort")
            else "changes",
        )
    return "changes"


def _source(ctx: Context, params: Mapping[str, Any]) -> str:
    """Where a copy or a move came from: the folder its music comes from, or the one watched."""
    library = ctx.apply.libraries.found(int(params.get("library") or 0)) or {}
    name = Path(str(library.get("folder") or "")).name
    if not name:
        return ""
    # By itself: written when identifying ended, not as the user pressed Use.
    itself = bool(library.get("watched_for")) and params.get("after") is not None
    return f"By the watched folder {name}" if itself else f"From {name}"


def _typed(ctx: Context, job: dict[str, Any], units: Sequence[Unit]) -> str:
    """What was typed into an edit that was written, from the edit before it."""
    if not units:
        return ""
    row = ctx.jobs.conn.execute(
        "SELECT params FROM jobs WHERE kind = 'edit' AND id < ?"
        " AND json_extract(params, '$.library') = ? AND json_extract(params, '$.typed') IS NOT NULL"
        " AND EXISTS (SELECT 1 FROM units u WHERE u.job_id = jobs.id AND u.subject = ?)"
        " ORDER BY id DESC LIMIT 1",
        (job["id"], job["params"].get("library"), units[0].subject),
    ).fetchone()
    if row is None:
        return ""
    typed = json.loads(row[0])

    def words(fields: Sequence[str], plural: bool) -> str:
        said = [_FIELDS.get(f, f.replace("_", " ")) for f in fields]
        said = [w if not plural or w.endswith("s") else f"{w}s" for w in said]
        return _listed(said)

    parts = []
    order = list(_FIELDS)
    if album := sorted(
        typed.get("album") or {}, key=lambda f: order.index(f) if f in order else len(order)
    ):
        parts.append(words(album, False))
    if tracks := typed.get("tracks") or {}:
        fields = sorted({f for values in tracks.values() for f in values})
        if len(tracks) == 1:
            number = re.match(r"(\d+)", Path(next(iter(tracks))).name)
            of = f"track {int(number.group(1))}" if number else "a track"
            parts.append(f"{words(fields, False)} of {of}")
        elif fields:
            parts.append(f"{words(fields, True)} of {len(tracks)} tracks")
    if typed.get("cover"):
        parts.append("cover")
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]


def _found(items: Sequence[Item], thing: str, nothing: str = "without") -> str:
    """ "4 written, 2 without lyrics to find"."""
    written = sum(1 for i in items if i.state == "written")
    none = sum(1 for i in items if i.state == "nothing")
    said = [f"{written:,} written"] if written else []
    if none:
        said.append(f"{none:,} {nothing} {thing} to find")
    return ", ".join(said)


# What a unit that failed is, by the kind of its job.
_NOT = {
    "delete-copies": "not deleted",
    "match": "to try again",
    "scan": "not read",
    "health": "not played",
    "models": "not downloaded",
}
_THINGS = {"covers": ("a cover", "covers"), "lyrics": ("lyrics", "lyrics")}


def _line(
    ctx: Context, job: dict[str, Any], units: Sequence[Unit], items: Sequence[Item], icon: str
) -> str:
    """What the row says of the action, as the drawing has it."""
    kind, params = job["kind"], job["params"]
    if kind == "apply":
        find = params.get("find")
        what = ctx.jobs.writes(job)
        if icon == "move":
            return _source(ctx, params)
        if icon == "edit":
            return _typed(ctx, job, units)
        if icon == "covers" and params.get("cover_only"):
            return "Chosen by you"
        if icon == "covers" or find == "lyrics":
            one, many = _THINGS["covers" if icon == "covers" else "lyrics"]
            missing = sum(1 for i in items if i.state == "nothing")
            return _found(items, one if missing == 1 else many)
        return {
            "clean": "Old tags removed",
            "rename": "Folder and file names",
            "sound": "Tempo, key and moods",
            "names": "One name for each artist",
            "aside": "Files that don’t play, put aside",
            "sort": "Mixed folders sorted into albums",
        }.get(icon) or _capital(job_names.written(what))
    if icon == "artists":
        missing = sum(1 for i in items if i.state == "nothing")
        if kind == "artists" and params.get("refresh"):
            return _found(items, "better", "with nothing")
        return _found(items, "a picture" if missing == 1 else "pictures")
    if kind == "delete-copies":
        gone = [u for u in units if u.state == "done"]
        names = [u.subject.rsplit("/", 1)[-1] or u.subject for u in gone]
        return _listed(names) if 0 < len(names) <= 3 else _count(len(names), "folder")
    if kind == "match":
        sure = sum(1 for u in units if u.result in ("sure", "picked"))
        review = sum(1 for u in units if u.result == "review")
        same = sum(1 for u in units if u.result == "up to date")
        return ", ".join(
            x
            for x in (
                f"{sure:,} with a match" if sure else "",
                f"{review:,} to pick" if review else "",
                f"{same:,} up to date" if same else "",
            )
            if x
        )
    if kind == "health":
        plays, hurt, broken = (
            sum(1 for u in units if u.result == state) for state in ("plays", "hurt", "broken")
        )
        if len(units) == 1:
            return "It plays" if plays else "It is damaged" if hurt else "It doesn’t play"
        said = [
            f"{plays:,} {'plays' if plays == 1 else 'play'}" if plays else "",
            f"{hurt:,} {'is' if hurt == 1 else 'are'} damaged" if hurt else "",
            f"{broken:,} {'doesn’t' if broken == 1 else 'don’t'} play" if broken else "",
        ]
        return ", ".join(x for x in said if x)
    if kind == "scan":
        read = [u for u in units if u.state == "done"]
        return _count(len(read), "folder") + " read" if read else "Nothing new or changed"
    if kind == "models":
        return "Mood and style models"
    return ""


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


class Under(NamedTuple):
    """The Undos under way: for each job, each undo job with the subjects it is on and the one
    album of them it is of, if it is; and the folders of albums whose files are being put back."""

    by_job: dict[int, list[tuple[int, frozenset[str], str | None]]]
    folders: dict[int, set[str]]

    def of(self, job: int) -> list[int]:
        return sorted({n for n, _, _ in self.by_job.get(job, [])})


def _undoing(conn: sqlite3.Connection) -> Under:
    """The Undos that are queued, running or paused."""
    rows = conn.execute(
        "SELECT id, kind, json_extract(params, '$.of'), json_extract(params, '$.run'),"
        " json_extract(params, '$.action'), json_extract(params, '$.album'), library FROM jobs"
        " WHERE state IN ('queued', 'running', 'paused')"
        " AND kind IN ('undo', 'artist-files', 'album-artist')"
    ).fetchall()
    by_job: dict[int, list[tuple[int, frozenset[str], str | None]]] = defaultdict(list)
    folders: dict[int, set[str]] = defaultdict(set)
    for number, kind, of, run, action, album, queue in rows:
        subjects = frozenset(
            str(r[0]) for r in conn.execute("SELECT subject FROM units WHERE job_id = ?", (number,))
        )
        target = of if kind == "undo" or action == "undo" else run
        if kind == "album-artist" and action == "remove":
            head = str(queue).split(":")[0]
            folders[int(head) if head.isdigit() else 0] |= subjects
        elif target is not None:
            one = _home_key(json.loads(album)) if album else None
            by_job[int(target)].append((int(number), subjects, one))
    return Under(dict(by_job), dict(folders))


def _mark_undoing(
    ctx: Context, job: Mapping[str, Any], items: Sequence[Item], under: Under
) -> None:
    """Which items an Undo is under way of, alone or with the whole action."""
    library = int(job["params"].get("library") or 0)
    for item in items:
        named = (
            item.number if item.kind == "artist" and job["kind"] == "artist-files" else item.subject
        )
        for by, subjects, one in under.by_job.get(int(job["id"]), []):
            if named in subjects and one is not None and item.home is not None:
                then = (item.home[0], ctx.now(*item.home, int(job["id"]), by))
                item.undoing |= one == _home_key(_album(then))
            elif named in subjects and one is None:
                item.undoing = True
        if job["kind"] == "album-artist" and item.subject in under.folders.get(library, ()):
            item.undoing = True


def _titles(ctx: Context, job: dict[str, Any], items: Sequence[Item]) -> list[str]:
    return [_titled(ctx, job, item)[0] for item in items]


def _job(ctx: Context, number: int) -> dict[str, Any]:
    job = ctx.jobs.get(number)
    if job is None:
        raise Broken
    return job


def action_of(ctx: Context, row: tuple[Any, ...], undoing: Under) -> dict[str, Any]:
    """One row of History, worked out from its job; one that can't be stands as such."""
    number = int(row[0])
    at = str(row[8])

    def work() -> dict[str, Any]:
        job = _job(ctx, number)
        units = _units(ctx.jobs.conn, number)
        undoable = job["kind"] in _UNDOABLE
        items = items_of(ctx, job, units) if undoable else []
        _mark_undoing(ctx, job, items, undoing)
        icon = _icon(ctx, job)
        can = sum(1 for i in items if i.can or i.whole)
        undone = [i for i in items if i.undone_at and not i.can]
        wrote = any(i.state == "written" for i in items)
        name = job["name"]
        if undoable and len(items) == 1:
            name = job_names.of_one(name, _titles(ctx, job, items)[0])
        elif job["kind"] == "delete-copies":
            name = dict(name)
        line = [_line(ctx, job, units, items, icon)]
        same = sum(1 for i in items if i.state == "nothing")
        if same and icon in ("clean", "rename", "sound", "names", "edit", "tags"):
            line = [line[0], f"{same:,} had nothing to change"] if wrote else ["Nothing to change"]
        failed = (
            sum(1 for i in items if i.state == "failed")
            if undoable
            else sum(1 for u in units if _state(u, False) == "failed")
        )
        if failed and len(items) == 1 and items[0].why:
            line.append(items[0].why)  # a row of one album isn't opened: it says why itself
        elif failed:
            copied = bool(job["params"].get("copies")) or job["params"].get("place") == "copy"
            word = _NOT.get(job["kind"], "not written")
            if icon == "move":
                word = "not copied" if copied else "not moved"
            line.append(f"{failed:,} {word}")
        if job["state"] == "cancelled":
            line.append(f"stopped after {job['units']['done']:,} of {job['units']['total']:,}")
        if undone and can:
            titles = _titles(ctx, job, undone) if len(undone) <= 2 else []
            line.append(
                f"undone for {_listed(titles)}"
                if titles and len(set(titles)) == len(titles)
                else f"undone for {len(undone):,} of {can + len(undone):,}"
            )
        why = None
        if not can and not undone:
            if job["kind"] == "delete-copies":
                why = DELETED
            elif not undoable or not wrote:
                why = NOTHING
            else:
                each = {_why(ctx, job, i) for i in items if i.state == "written"}
                why = each.pop() if len(each) == 1 else CLEARED
        return {
            "id": number,
            "at": at,
            "act": _capital(job_names.brief(job["name"])),
            "icon": icon,
            "title": f"{name['act']} {name['what']}",
            "line": " · ".join(x for x in line if x),
            "opens": len(items) > 1,
            "can": can,
            "undone": len(undone),
            "undone_at": max((i.undone_at or "" for i in undone), default=None),
            "why": why,
            "undoing": undoing.of(number),
        }

    def stand_in(_error: Exception) -> dict[str, Any]:
        total = ctx.jobs.conn.execute(
            "SELECT COUNT(*) FROM units WHERE job_id = ?", (number,)
        ).fetchone()[0]
        name = job_names.named(str(row[2]), json.loads(row[4]), int(total))
        return {
            "id": number,
            "at": at,
            "act": _capital(job_names.brief(name)),
            "icon": "changes",
            "title": f"{name['act']} {name['what']}",
            "line": "",
            "opens": False,
            "can": 0,
            "undone": 0,
            "undone_at": None,
            "why": UNREAD,
            "undoing": [],
        }

    def guarded() -> dict[str, Any]:
        try:
            with _readable():
                return work()
        except (KeyError, TypeError, AttributeError, ValueError, IndexError) as error:
            raise Broken from error

    return alone(guarded, stand_in, log, "A row of History couldn't be worked out", number)


def _context(service: ApplyService, artists: ArtistService, after: int) -> Context:
    done, removals, left = _undone(service.jobs.conn, after)
    return Context(
        service, artists, Names(service.libraries, artists), service.trail(), done, removals, left
    )


# ---- routes ----


def _library_of(
    request: web.Request,
) -> tuple[ApplyService, dict[str, Any] | None, web.Response | None]:
    service = request.app[APPLY_KEY]
    text = request.query.get("library", "")
    if not text.isdigit():
        return service, None, refuse("library", UNEXPECTED, 422)
    library = service.libraries.found(int(text))
    if library is None:
        return service, None, refuse("not found", NO_LIBRARY, 404)
    return service, library, None


def _whole(request: web.Request, name: str, default: int, largest: int) -> int | None:
    text = request.query.get(name)
    if text is None:
        return default
    if not text.isdigit() or not 0 <= int(text) <= largest:
        return None
    return int(text)


async def list_actions(request: web.Request) -> web.Response:
    """A page of actions, newest first."""
    service, library, refused = _library_of(request)
    if refused is not None or library is None:
        return refused or refuse("library", UNEXPECTED, 422)
    most = _whole(request, "limit", PAGE, MOST)
    if not most:
        return refuse("limit", UNEXPECTED, 422)
    before = None
    if "before" in request.query:
        cursor = _decoded(request.query["before"])
        if not (
            isinstance(cursor, list)
            and len(cursor) == 2
            and isinstance(cursor[0], str)
            and type(cursor[1]) is int
        ):
            return refuse("before", UNEXPECTED, 400)
        before = (cursor[0], cursor[1])
    artists = request.app[ARTISTS_KEY]

    def gather() -> dict[str, Any]:
        own, watched = scope(service, int(library["id"]))
        rows = _page(service.jobs.conn, own, watched, before, most + 1)
        page = rows[:most]
        ctx = _context(service, artists, min((int(r[0]) for r in page), default=0))
        undoing = _undoing(service.jobs.conn)
        actions = [action_of(ctx, row, undoing) for row in page]
        more = len(rows) > most
        last = page[-1] if page else None
        return {
            "actions": actions,
            "next": _encoded([str(last[8]), int(last[0])]) if more and last else None,
        }

    return web.json_response(await asyncio.to_thread(gather))


def _job_and_row(
    service: ApplyService, request: web.Request
) -> tuple[dict[str, Any], tuple[Any, ...]] | None:
    """A job of the library the request names that is an action, with its row."""
    number = int(request.match_info["job"])
    with _readable():
        job = service.jobs.get(number)
    if job is None:
        return None
    text = request.query.get("library", "")
    head = str(job["library"]).split(":")[0]
    found = service.libraries.found(int(text)) if text.isdigit() else None
    if found is None:
        found = service.libraries.found(int(head)) if head.isdigit() else None
    if found is None:
        return None
    own, watched = scope(service, int(found["id"]))
    rows = _page(service.jobs.conn, own, watched, None, 1, number)
    return (job, rows[0]) if rows else None


def _library_for(service: ApplyService, job: Mapping[str, Any]) -> int | None:
    head = str(job["library"]).split(":")[0]
    return int(head) if head.isdigit() else None


async def show_action(request: web.Request) -> web.Response:
    """Its albums or artists, a slice of them."""
    service, artists = request.app[APPLY_KEY], request.app[ARTISTS_KEY]
    start = _whole(request, "from", 0, 10**9)
    most = _whole(request, "limit", HUNDRED, ITEMS)
    if start is None or not most:
        return refuse("from", UNEXPECTED, 422)

    def gather() -> web.Response:
        found = _job_and_row(service, request)
        if found is None:
            return refuse("not found", NO_JOB, 404)
        job, _ = found
        ctx = _context(service, artists, int(job["id"]) - 1)
        items = items_of(ctx, job, _units(service.jobs.conn, int(job["id"])))
        _mark_undoing(ctx, job, items, _undoing(service.jobs.conn))
        shown = []
        for item in items[start : start + most]:
            title, artist, cover = _titled(ctx, job, item)
            why = item.why or NOTHING if job["kind"] not in _UNDOABLE else _why(ctx, job, item)
            shown.append(
                {
                    "key": item.key,
                    "title": title,
                    "artist": artist,
                    "cover": cover,
                    "can": item.can,
                    "undone_at": item.undone_at,
                    "undoing": item.undoing,
                    "why": why,
                    "note": item.note,
                }
            )
        return web.json_response({"items": shown, "total": len(items)})

    try:
        return await asyncio.to_thread(gather)
    except Broken:
        return refuse("unread", _UNREAD, 409)


def _parts(request: web.Request, key: Any, job: Mapping[str, Any]) -> dict[str, Any] | None:
    """What a key names, if it names something of this job."""
    if key is None:
        return {}
    parts = _decoded(key) if isinstance(key, str) else None
    if not isinstance(parts, dict):
        return None
    folder, album, mbid = parts.get("f"), parts.get("a"), parts.get("m")
    if job["kind"] == "apply":
        ok = isinstance(folder, str) and (
            album is None
            or (
                isinstance(album, dict)
                and type(album.get("library")) is int
                and isinstance(album.get("folder"), str)
            )
        )
        return parts if ok else None
    if job["kind"] == "album-artist":
        return parts if isinstance(folder, str) else None
    return parts if isinstance(mbid, str) else None


def _answer_for_artists(
    job: dict[str, Any], items: Sequence[Item], title: str | None
) -> dict[str, Any]:
    return {
        "how": "artists",
        "albums": len(items),
        "title": title,
        "files": None,
        "from": None,
        "what": ["artists"],
        "when": str(job.get("started") or job.get("created")),
        "later": [],
        "more": 0,
        "stays": [],
        "seen": 0,
    }


async def _work_out(
    request: web.Request, service: ApplyService
) -> tuple[Context, dict[str, Any], list[Item]] | web.Response:
    """The job the request is about and its items, or a refusal."""
    artists = request.app[ARTISTS_KEY]

    def gather() -> Any:
        found = _job_and_row(service, request)
        if found is None:
            return refuse("not found", NO_JOB, 404)
        job, _ = found
        if job["kind"] not in _UNDOABLE:
            return refuse("nothing", "that action can’t be undone.", 409)
        ctx = _context(service, artists, int(job["id"]) - 1)
        return ctx, job, items_of(ctx, job, _units(service.jobs.conn, int(job["id"])))

    try:
        found: tuple[Context, dict[str, Any], list[Item]] | web.Response
        found = await asyncio.to_thread(gather)
    except Broken:
        return refuse("unread", _UNREAD, 409)
    return found


def _album_now(
    service: ApplyService, job: dict[str, Any], parts: Mapping[str, Any]
) -> dict[str, Any] | None:
    """One of the albums a job took out of a folder, by the folder it has now: another may have
    the one it was left in."""
    album = parts.get("a")
    if album is None:
        return None
    at = (int(album["library"]), str(album["folder"]))
    return _album(apply_module.album_now(service, job, str(parts["f"]), at))


async def ask_undo(request: web.Request) -> web.Response:
    """What an Undo of an action, or of one album or artist of it, would do."""
    service = request.app[APPLY_KEY]
    found = await _work_out(request, service)
    if isinstance(found, web.Response):
        return found
    ctx, job, items = found
    parts = _parts(request, request.query.get("key"), job)
    if parts is None:
        return refuse("key", UNEXPECTED, 422)
    chosen = [i for i in items if not parts or i.key == request.query["key"]]
    if parts and not chosen:
        return refuse("key", UNEXPECTED, 422)
    here = [i for i in chosen if i.can or (i.whole and not parts)]
    # Named only where it is one.
    title = (await asyncio.to_thread(_titled, ctx, job, here[0]))[0] if len(here) == 1 else None
    if job["kind"] != "apply":
        if not here:
            return refuse("nothing", artists_module.NOTHING_LEFT, 409)
        return web.json_response(_answer_for_artists(job, here, title))
    try:
        album = await asyncio.to_thread(_album_now, service, job, parts)
        answer = await apply_module.question(service, job, parts.get("f"), album)
    except CantUndo as cant:
        return refuse(cant.error, str(cant), cant.status)
    songs = [i for i in here if i.kind == "songs"]
    if songs and len(songs) == len(here):
        # Single songs in several folders are no albums.
        n = sum(int(str(i.title).split(" ")[0].replace(",", "")) for i in songs)
        answer |= {"songs": n}
    return web.json_response({**answer, "title": title or answer.get("title")})


async def undo_action(request: web.Request) -> web.Response:
    """Put back an action, or one album or artist of it."""
    service, artists = request.app[APPLY_KEY], request.app[ARTISTS_KEY]
    body = await read_json(request, {"key": str, "along": int}, optional=("key", "along"))
    worked = await _work_out(request, service)
    if isinstance(worked, web.Response):
        return worked
    _, job, items = worked
    parts = _parts(request, body.get("key"), job)
    if parts is None:
        return refuse("key", UNEXPECTED, 422)
    chosen = [i for i in items if not parts or i.key == body["key"]]
    if parts and not chosen:
        return refuse("key", UNEXPECTED, 422)
    library = int(job["params"]["library"])
    if job["kind"] == "apply":
        kept = {"along": body["along"]} if "along" in body else {}
        album = await asyncio.to_thread(_album_now, service, job, parts)
        response = await apply_module.put_back(request, job, parts.get("f"), album, **kept)
        if response.status == 202 and isinstance(response.body, bytes):
            made = json.loads(response.body)
            return web.json_response(
                {"job": made["job"], "stays": made.get("stays", [])}, status=202
            )
        return response
    here = [i for i in chosen if i.can]
    if job["kind"] == "album-artist":
        folders = [i.subject for i in here]
        made = await asyncio.to_thread(
            artists_module.queue_albums, artists, library, folders, "remove"
        )
        if made is None:
            return refuse("nothing", artists_module.NOTHING_LEFT, 409)
        numbers = [made]
    else:
        wanted = [
            int(found["id"])
            for i in here
            if i.mbid and (found := artists.artists.one(library, i.mbid))
        ]
        topics = artists_module.refreshed(job["params"])
        if topics:
            asked = [(str(i.mbid), int(job["id"]), topics) for i in here if i.mbid]
            numbers = await asyncio.to_thread(
                artists_module.refresh_undone_all, artists, library, asked
            )
        else:
            ids = await asyncio.to_thread(
                artists_module.to_put_back, artists, library, wanted, int(job["id"])
            )
            numbers = (
                [
                    artists_module.queue_files(
                        artists, ctx_library(artists, library), ids, "remove", run=int(job["id"])
                    )
                ]
                if ids
                else []
            )
        if not numbers:
            return refuse("nothing", artists_module.NOTHING_LEFT, 409)
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response(
        {"job": service.jobs.get(numbers[0]), "stays": [], "jobs": numbers}, status=202
    )


def ctx_library(artists: ArtistService, library: int) -> dict[str, Any]:
    found = artists.libraries.found(library)
    assert found is not None
    return found


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/history", list_actions)
    app.router.add_get(r"/api/history/{job:\d+}", show_action)
    app.router.add_get(r"/api/history/{job:\d+}/undo", ask_undo)
    app.router.add_post(r"/api/history/{job:\d+}/undo", undo_action)
