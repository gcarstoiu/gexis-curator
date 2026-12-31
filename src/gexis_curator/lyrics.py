# SPDX-License-Identifier: GPL-3.0-or-later
"""Lyrics from LRCLIB (Phase 17; decisions 0048 and 0049; Finding 013).

Off until the user turns it on: LRCLIB states no licence for its lyrics. A look-up asks
LRCLIB for each track without synced lyrics, by title, artist, album and length, then
without the album. What it finds becomes an edit of the album (editing.py), waiting in the
preview: synced lyrics in the track's lyrics tag and in a .lrc file beside it, plain ones in
the tag and a .txt file. Synced lyrics already there are never touched; plain ones are
replaced only by synced ones. But for a refresh (fresh.py), which asks for every track and
replaces what LRCLIB has otherwise.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import mutagen
from aiohttp import web
from mediafile import MediaFile

from . import fresh, lrc
from .alone import alone
from .answers import worked_out
from .applying import _sidecars_of
from .body import NO_ALBUM, NO_LIBRARY, NO_PROFILE, read_json, refuse, why_held
from .counting import COULDNT_SAYS as COULDNT
from .editing import edit_album, tracks_of
from .jobs import SCHEDULER_KEY, Hooks, Jobs
from .library import Libraries
from .lrc import LINE, _of_frame, _read, is_synced
from .one_go import OneGo, start
from .outside import USER_AGENT
from .proposals import IN_PREVIEW, TEMPLATE, WAITS, MatchService, as_it_waits
from .settings import Settings, asked
from .slots import SlotClient

log = logging.getLogger(__name__)
API = "https://lrclib.net/api/"
SETTING = "lyrics.on"
# The tag editor's cap (tags.LONGEST_TEXT): longer lyrics are skipped (0049).
LONGEST = 20000
# Albums waiting for the user's review, or being worked on, aren't looked up.
HELD = ("review", "working", "applying", "editing")
# Of those, the ones that wait in Identify; the others are kept for later (asked.py).
IDENTIFYING = ("review", "working")
_WORD = re.compile(r"<\d+:\d{1,2}(?:\.\d{1,3})?>")
# A time in brackets, however a program writes it.
_TIME = re.compile(r"\[(\d+):(\d{1,2})(?:[.:,](\d{1,3}))?\]")


def asked_again(
    state: str | None,
    proposal: Mapping[str, Any] | None,
    summary: Mapping[str, Any] | None,
    tracks: Mapping[str, str],
) -> bool:
    """Whether an album is to be looked up again: lyrics were proposed for it, nothing
    waits to write them, and a track they were found for has none in its file, as when
    what was written was undone or what was proposed was discarded (rc.20 findings)."""
    if state != "proposed" or (proposal and proposal["state"] in WAITS):
        return False
    without = set((summary or {}).get("unlyriced") or [])
    return any(tracks.get(name) in ("synced", "plain") for name in without)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# The worker's side ------------------------------------------------------------------


class Failed(Exception):
    """LRCLIB couldn't be asked; the album is looked up again next time."""


def lines_only(text: str) -> str:
    """Line timings only: header tags and word timings go, since every player checked
    damaged word timings (Finding 013)."""
    kept = []
    for line in text.splitlines():
        if LINE.match(line.strip()):
            kept.append(re.sub(r"\s{2,}", " ", _WORD.sub("", line)).rstrip())
    return "\n".join(kept).strip("\n")


def last_time(text: str) -> float:
    found = [LINE.match(line.strip()) for line in text.splitlines()]
    times = [int(m.group(1)) * 60 + float(m.group(2)) for m in found if m]
    return max(times, default=0.0)


def _has(path: Path) -> str:
    """What lyrics a track has: 'synced', 'plain' or ''; its tag, an ID3 SYLT frame and the
    files beside it count."""
    media = MediaFile(str(path))
    tags = getattr(mutagen.File(str(path)), "tags", None)
    sylt = hasattr(tags, "getall") and bool(tags.getall("SYLT"))  # type: ignore[union-attr]
    return lrc.held(path, media.lyrics, sylt)


def _ask(session: Any, params: dict[str, Any], api: str = API) -> dict[str, Any] | None:
    try:
        response = session.get(api + "get", params=params, timeout=30)
    except Exception as error:  # requests' errors, without importing requests here
        raise Failed(f"lrclib.net couldn't be reached ({type(error).__name__})") from None
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise Failed(f"lrclib.net answered HTTP {response.status_code}")
    try:
        found: dict[str, Any] = response.json()
    except ValueError:
        raise Failed("lrclib.net gave an answer that isn't JSON") from None
    return found


def find(session: Any, path: Path, api: str = API) -> dict[str, Any]:
    """One track's lyrics from LRCLIB: by its album and length, then without the album."""
    media = MediaFile(str(path))
    title, artist = (media.title or "").strip(), (media.artist or media.albumartist or "").strip()
    length = float(media.length or 0)
    if not title or not artist:
        return {"state": "unnamed"}
    params: dict[str, Any] = {"track_name": title, "artist_name": artist}
    if 1 <= length <= 3600:
        params["duration"] = round(length)
    found = None
    if media.album:
        found = _ask(session, {**params, "album_name": media.album}, api)
    if found is None:
        found = _ask(session, params, api)
    if found is None:
        return {"state": "none"}
    if found.get("instrumental"):
        return {"state": "instrumental", "id": found.get("id")}
    synced = lines_only(str(found.get("syncedLyrics") or ""))
    # Synced lyrics that run past the end of the track are for another recording (0049).
    if synced and (not length or last_time(synced) <= length):
        return {"state": "synced", "id": found.get("id"), "text": synced}
    plain = str(found.get("plainLyrics") or "").strip()
    if plain:
        return {"state": "plain", "id": found.get("id"), "text": plain}
    return {"state": "none", "id": found.get("id")}


class _Track:
    """A track as a refresh finds it: its title, and its words in every place they are in, each
    by the ending of the file beside it, "" for its tag."""

    def __init__(self, path: Path) -> None:
        media = MediaFile(str(path))
        self.title = str(media.title or path.stem)
        self.beside = [(ext, _read(side)) for side, ext in _sidecars_of(path)]
        self.words = [(e, w) for e, w in [("", media.lyrics or ""), *self.beside] if w.strip()]
        tags = getattr(media.mgfile, "tags", None)
        frames = tags.getall("SYLT") if hasattr(tags, "getall") else []  # type: ignore[union-attr]
        if frames and not self.words:
            self.words = [("", _of_frame(frames[0]))]
        self.framed, self.names = bool(frames), {ext for ext, _ in self.beside}

    @property
    def has(self) -> str:
        synced = self.framed or any(is_synced(w) for _, w in self.words)
        return "synced" if synced else "plain" if self.words else ""

    def leave_notes(self, text: str) -> None:
        """A .txt file that says neither what was found nor what else the track has is no lyrics
        but a note, as of a recording: it stays, and counts for nothing."""
        for ext, words in list(self.beside):
            others = [w for e, w in self.words if e != ext]
            if ext.endswith(".txt") and not any(_much_the_same(words, o) for o in [text, *others]):
                self.beside.remove((ext, words))
                self.words = [(e, w) for e, w in self.words if e != ext]

    def fuller(self, text: str) -> bool:
        """Whether what was found is a step back: at most half as many lines as there are."""
        there = max((_lines(w) for _, w in self.words), default=0)
        return there > 2 and 2 * _lines(text) <= there

    def others(self, text: str, state: str) -> list[str]:
        """What it has that isn't these words. Plain ones in a .txt file beside synced ones
        don't count."""
        return [
            words
            for ext, words in self.words
            if not _alike(words, text, state)
            and not (
                state == "synced"
                and ext.endswith(".txt")
                and len(self.words) > 1
                and not is_synced(words)
            )
        ]

    def sides(self, text: str, state: str) -> list[dict[str, Any]]:
        """What becomes of the files beside it: each says the new words, but for a .txt whose
        place a .lrc takes; made where there is none."""
        gone = [ext for ext, _ in self.beside if state == "synced" and ext.endswith(".txt")]
        stay = [(ext, words) for ext, words in self.beside if ext not in gone]
        out: list[dict[str, Any]] = [
            {"ext": ext, "text": text + "\n", "over": True}
            for ext, words in stay
            if not _alike(words, text, state)
        ]
        new = ".lrc" if state == "synced" else ".txt"
        if not stay and new not in self.names:
            out.append({"ext": new, "text": text + "\n"})
        return out + [{"ext": ext, "text": None, "over": True} for ext in gone]


def _alike(one: str, other: str, state: str) -> bool:
    """Whether two texts are the same words, and the same times for synced ones, however these
    are written; white space is no difference."""

    def bare(text: str) -> str:
        if state != "synced":
            return "".join(text.split())
        lines = (_TIME.sub(at, line.strip()) for line in text.splitlines())
        return "".join(lines_only("\n".join(lines)).split())

    def at(time: re.Match[str]) -> str:
        return f"[{int(time[1])}:{int(time[2])}.{(time[3] or '').ljust(3, '0')[:2]}]"

    return bare(one) == bare(other)


def _much_the_same(one: str, other: str) -> bool:
    """Whether at least half of the words of one text are in another."""
    words, theirs = (set(re.findall(r"\w+", _TIME.sub("", t).lower())) for t in (one, other))
    return 2 * len(words & theirs) >= len(words)


def _lines(text: str) -> int:
    return sum(1 for line in text.splitlines() if re.search(r"\w", _TIME.sub("", line)))


_CALLED = {"": "No lyrics", "synced": "Synced lyrics", "plain": "Plain lyrics"}


def _entries(tracks: Mapping[tuple[str, str], list[str]]) -> list[dict[str, Any]]:
    """What a refresh says of an album: of the tracks that had one sort of lyrics and get
    another."""
    rows = [
        fresh.row(
            titles[0] if len(titles) == 1 else f"{len(titles):,} tracks",
            _CALLED[was],
            f"Other {_CALLED[to].lower()}" if was == to else _CALLED[to],
        )
        for (was, to), titles in tracks.items()
    ]
    n = sum(map(len, tracks.values()))
    return [fresh.entry("lyrics", rows, source="LRCLIB", n=n)] if rows else []


def look_up(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A lyrics unit: each track of an album without synced lyrics looked up, then what
    would be written worked out as an edit on top of what waits in the preview. In a refresh,
    every track."""
    from .matching import _session, install_hook

    install_hook(slots, str(params["user_agent"]))
    session = _session()
    here = Path(params["root"]) / subject
    names = tracks_of(here, params)
    tracks: dict[str, Any] = {}
    wanted: dict[str, Any] = {}
    sides: dict[str, list[dict[str, Any]]] = {}
    again = fresh.asked(params)
    stays = again is not None and not again.mine and "lyrics" in (params.get("hand") or ())
    changes: dict[tuple[str, str], list[str]] = {}
    kept: dict[tuple[str, str], list[str]] = {}
    same = 0
    for name in names:
        path = here / name
        try:
            there = _Track(path) if again else None
            has = there.has if there else _has(path)
        except Exception as error:
            tracks[name] = {"state": "unreadable", "why": type(error).__name__}
            continue
        if has == "synced" and there is None:
            tracks[name] = {"state": "kept"}
            continue
        found = find(session, path, str(params.get("api") or API))
        text = found.pop("text", None)
        if text and len(text) > LONGEST:
            found = {"state": "long", "id": found.get("id")}
            text = None
        if text and has == "plain" and found["state"] != "synced" and there is None:
            found = {"state": "plain kept", "id": found.get("id")}
            text = None
        if there is not None:
            state = str(found["state"])
            if text:
                there.leave_notes(text)
                has = there.has
            others = there.others(text, state) if text else []
            if (
                not text
                or (has == "synced" and state != "synced")
                or (there.words and not others)
                or there.fuller(text)
            ):
                same += 1
                if has == "synced" or (has and text):
                    found["state"] = "kept" if has == "synced" else "plain kept"
                tracks[name] = found
                continue
            was = "synced" if any(map(is_synced, others)) else "plain" if others else ""
            of = kept if stays and has else changes
            of.setdefault((was, state), []).append(there.title)
            if of is kept:
                tracks[name] = {**found, "state": "kept" if has == "synced" else "plain kept"}
                continue
            sides[name] = there.sides(text, state)
        tracks[name] = found
        if text:
            wanted[name] = {"lyrics": text}
            ext = ".lrc" if found["state"] == "synced" else ".txt"
            if there is None and not (here / name).with_suffix(ext).exists():
                sides[name] = [{"ext": ext, "text": text + "\n"}]
    token = params.get("token")

    def looked(edit: dict[str, Any] | None) -> dict[str, Any]:
        out = {"state": "looked", "tracks": tracks, "edit": edit, "token": token}
        if again:
            new = _entries(changes) if (edit or {}).get("state") == "edited" else []
            out["fresh"] = fresh.came(new, _entries(kept), {"lyrics": same})
        return out

    if not wanted:
        return looked(None)
    edit = edit_album(
        subject,
        {
            "root": params["root"],
            "skip": params.get("skip", ()),
            "pieces": params.get("pieces"),
            "template": params.get("template") or TEMPLATE,
            "base": params.get("base"),
            "album": {},
            "tracks": wanted,
        },
        slots,
    )
    for change in edit.get("changes") or []:
        if change["file"] in sides:
            waiting = [] if again else change.get("sidecars") or []
            change["sidecars"] = [*waiting, *sides[change["file"]]]
    return looked(edit)


# The service's side -----------------------------------------------------------------


class Lyrics:
    """What each album's look-up found, in the database (schema 20), by its folder."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def keep(self, library: int, folder: str, state: str, found: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO lyrics (library_id, folder, state, result, looked)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT (library_id, folder) DO UPDATE SET"
            " state = excluded.state, result = excluded.result, looked = excluded.looked",
            (library, folder, state, json.dumps(found), _now()),
        )

    def get(self, library: int, folder: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT state, result, looked FROM lyrics WHERE library_id = ? AND folder = ?",
            (library, folder),
        ).fetchone()
        return {"state": row[0], "tracks": json.loads(row[1]), "looked": row[2]} if row else None

    def states(self, library: int) -> dict[str, str]:
        return dict(
            self.conn.execute(
                "SELECT folder, state FROM lyrics WHERE library_id = ?", (library,)
            ).fetchall()
        )

    def looked(self, library: int) -> dict[str, dict[str, Any]]:
        """Each album looked up, and how many of its tracks LRCLIB knows as instrumental: for
        the Library's filters (decision 0053)."""
        out = {}
        for folder, state, result in self.conn.execute(
            "SELECT folder, state, result FROM lyrics WHERE library_id = ?", (library,)
        ):
            tracks = json.loads(result)
            out[folder] = {
                "state": state,
                "instrumental": sum(
                    1
                    for t in tracks.values()
                    if isinstance(t, dict) and t.get("state") == "instrumental"
                ),
                # What it found for each track, by file name (rc.10 findings).
                "tracks": {
                    str(name): str(t.get("state"))
                    for name, t in tracks.items()
                    if isinstance(t, dict)
                },
            }
        return out


def _token(found: dict[str, Any] | None) -> str:
    if found is None:
        return ""
    text = json.dumps([found["state"], found.get("chosen")], sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass
class LyricsService:
    lyrics: Lyrics
    matches: MatchService
    libraries: Libraries
    jobs: Jobs
    settings: Settings
    api: str = API

    def on(self, library: int) -> bool:
        """Whether a library's profile has lyrics on (decision 0070)."""
        return bool(self.settings.of_library(library).get(SETTING, False))

    def states(self, library: int) -> dict[str, str]:
        """Each album's look-up as it stands: as kept ("again" where its writing was undone
        or its proposal discarded), and "again" too where a look-up kept from before that
        was marked is to be looked up again (asked_again)."""
        looked = self.lyrics.looked(library)
        kept = {f: str(v["state"]) for f, v in looked.items()}
        if "proposed" not in kept.values():
            return kept
        found = {f: {"state": s} for f, s in self.matches.proposals.states(library).items()}
        named = self.libraries.named(library)
        return {
            f: "again" if asked_again(s, found.get(f), named.get(f), looked[f]["tracks"]) else s
            for f, s in kept.items()
        }

    def wanted(self, library: int, held: tuple[str, ...] = IDENTIFYING) -> list[str]:
        """Albums not looked up yet, or looked up with what was found still to propose, or
        to be looked up again."""
        kept, states = self.states(library), self.matches.proposals.states(library)
        return [
            f
            for f in self.libraries.albums_in(library)
            if states.get(f) not in held and kept.get(f) in (None, "waiting", "again")
        ]

    def free(self, library: int, folder: str) -> bool:
        """Whether an album whose look-up was kept can be looked up again now."""
        found = self.matches.proposals.find(library, folder)
        kept = self.lyrics.get(library, folder)
        return bool(kept and kept["state"] == "waiting") and not (found and found["state"] in HELD)

    def waiting(self, library: int) -> list[str]:
        """Albums whose lyrics wait to be proposed, and that are free now."""
        kept = self.lyrics.states(library)
        states = self.matches.proposals.states(library)
        held = {folder for folder, state in states.items() if state in HELD}
        return [
            f
            for f in self.libraries.albums_in(library)
            if f not in held and kept.get(f) == "waiting"
        ]

    def running(self, library: int) -> dict[str, Any] | None:
        for job in self.jobs.runnable():
            if job["library"] == f"{library}:lyrics":
                return job
        return None

    def picked(
        self, library: int, folders: list[Any], held: tuple[str, ...] = IDENTIFYING
    ) -> list[str]:
        """Albums the user chose, looked up again: those the library has, and none busy."""
        known, states = (
            set(self.libraries.albums_in(library)),
            self.matches.proposals.states(library),
        )
        return [
            f
            for f in dict.fromkeys(folders)
            if isinstance(f, str) and f in known and states.get(f) not in held
        ]


def _none_new(tracks: Mapping[str, Mapping[str, Any]]) -> str:
    """Why a look-up added nothing to an album, by what was found for its tracks."""
    states = {str(t.get("state")) for t in tracks.values()}
    have = bool(states & {"kept", "plain kept"})
    if states & {"none", "long"}:
        lacking = "the tracks without lyrics" if have else "its tracks"
        return f"LRCLIB has none for {lacking}."
    if have:
        return "Its tracks have lyrics already, and LRCLIB has no better ones."
    if states == {"instrumental"}:
        return "LRCLIB says it is instrumental."
    if "unnamed" in states:
        return "Its files have no title or artist to look up."
    return "Its files can’t be read." if states == {"unreadable"} else "LRCLIB has nothing to add."


def lyrics_hooks(service: LyricsService, one: OneGo, store: fresh.Store | None = None) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        library = service.libraries.found(job["params"]["library"])
        if library is None:
            return dict(job["params"])
        found = service.matches.proposals.find(library["id"], folder)
        waiting = found["chosen"] if found and found["state"] in IN_PREVIEW else None
        landing = service.libraries.landing(library)
        return {
            **job["params"],
            "skip": sorted(service.matches.left(library["id"], folder)),
            "pieces": service.matches.pieces(library["id"], folder),
            "root": library["folder"],
            "template": landing.get("template") or TEMPLATE,
            "base": waiting["changes"] if waiting else None,
            "token": _token(found),
            "user_agent": USER_AGENT,
            "api": service.api,
            **({"hand": fresh.by_hand(found)} if fresh.asked(job["params"]) else {}),
        }

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        detail = fresh.taken_out(store, job, folder, detail)
        library = job["params"]["library"]
        if outcome != "done" or not isinstance(detail, dict) or detail.get("state") != "looked":
            return detail
        found = service.matches.proposals.find(library, folder)
        tracks = detail["tracks"]
        edit = detail.get("edit")
        changes = (edit or {}).get("changes") or []
        if (
            edit is None
            or edit.get("state") != "edited"
            or not any(c["tags"] or c["path"] or c.get("sidecars") for c in changes)
        ):
            before = service.lyrics.get(library, folder) if fresh.asked(job["params"]) else None
            # A refresh that changes nothing leaves what was written before as it was, for Undo.
            stood = before is not None and before["state"] == "proposed"
            service.lyrics.keep(library, folder, "proposed" if stood else "nothing", tracks)
            return {"state": "nothing", "reason": _none_new(tracks)}
        if (found and found["state"] in HELD) or _token(found) != detail.get("token"):
            service.lyrics.keep(library, folder, "waiting", tracks)
            return {"state": "waiting"}
        waiting = found["chosen"] if found and found["state"] in IN_PREVIEW else None
        # The release Use wrote stays the album's, which keeps it in Library (0079).
        kept = found["chosen"] if found and found["state"] == "applied" else None
        chosen = {
            **(waiting or {}),
            "release": (waiting or {}).get("release") or (kept or {}).get("release"),
            "changes": changes,
            "by_hand": (waiting or {}).get("by_hand") or [],
            "lyrics": True,
        }
        before = as_it_waits(found)
        extra = {
            **(found["detail"] if found else {}),
            "pre_edit": before,
            "edit_error": None,
            "seen": service.libraries.signature(library, folder),
        }
        service.matches.proposals.keep(
            library,
            folder,
            "edited",
            found["candidates"] if found else [],
            chosen,
            extra,
            # What a run of its own proposes belongs to the run that found it.
            job["params"].get("group") or job["id"] if job["params"].get("held") else job["id"],
        )
        was = service.lyrics.get(library, folder) if fresh.asked(job["params"]) else None
        stood = was is not None and was["state"] in ("proposed", "nothing")
        service.lyrics.keep(library, folder, "nothing" if stood else "proposed", tracks)
        return {"state": "proposed", "files": sum(1 for c in changes if c["tags"])}

    def again(job: dict[str, Any], folder: str) -> bool:
        return service.free(int(job["params"]["library"]), folder)

    return Hooks(prepare=prepare, record=record, again=again, then=one.then)


LYRICS_KEY = web.AppKey("lyrics", LyricsService)


async def show_lyrics(request: web.Request) -> web.Response:
    """Whether lyrics are on: a profile's with ?profile= (decision 0070)."""
    store = asked(request.app[LYRICS_KEY].settings, request.query)
    if store is None:
        return refuse("not found", NO_PROFILE, 404)
    return web.json_response({"on": bool(store.get(SETTING, False))})


async def change_lyrics(request: web.Request) -> web.Response:
    body = await read_json(request, {"on": bool})
    store = asked(request.app[LYRICS_KEY].settings, request.query)
    if store is None:
        return refuse("not found", NO_PROFILE, 404)
    store.put(SETTING, body["on"])
    return web.json_response({"on": bool(store.get(SETTING, False))})


async def library_lyrics(request: web.Request) -> web.Response:
    """For Home's to-do: the albums and tracks a look-up would take, and the one running."""
    service = request.app[LYRICS_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)

    def shown() -> dict[str, Any]:
        on = service.on(library["id"])
        folders = service.wanted(library["id"]) if on else []
        named = service.libraries.named(library["id"])
        return {
            "on": on,
            "albums": len(folders),
            "tracks": sum(int((named.get(f) or {}).get("files") or 0) for f in folders),
            "job": service.running(library["id"]),
        }

    return await worked_out(request, shown)


async def find_lyrics(request: web.Request) -> web.Response:
    service = request.app[LYRICS_KEY]
    body = await read_json(request, {"folders": list, "now": bool}, optional=("folders", "now"))
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if not service.on(library["id"]):
        return refuse(
            "off",
            "lyrics from LRCLIB are turned off for this library. Turn them on in its profile, "
            "in Settings → Profiles.",
            409,
        )
    # One album from its page (0079): on the user's queue, not behind a look-up under way.
    now = bool(body.get("now")) and len(body.get("folders") or []) == 1
    running = None if now else service.running(library["id"])
    if "folders" in body:
        # Chosen albums are looked up again, joining a look-up in progress (rc.6 findings).
        folders = service.picked(library["id"], body["folders"])
    else:
        if running:
            return refuse(
                "running",
                "a lyrics look-up of this library is already under way. It carries on in Jobs.",
                409,
            )
        folders = service.wanted(library["id"])
    if not folders:
        return refuse(
            "nothing",
            why_held(
                service.matches.proposals.states(library["id"]),
                set(service.libraries.albums_in(library["id"])),
                body["folders"],
            )
            if "folders" in body
            else "every album has been looked up already. Choose albums to look them up again.",
            422,
        )
    if running:
        # Joins the run under way.
        service.jobs.append(running["id"], folders)
        job = int(running["id"])
    else:
        job = start(service.jobs, library["id"], "lyrics", folders, now=now)
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job), "albums": len(folders)}, status=202)


async def album_lyrics(request: web.Request) -> web.Response:
    """One album's look-up, for its Lyrics tab in the preview."""
    service = request.app[LYRICS_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    folder = request.query.get("folder")
    if library is None or folder is None:
        return refuse("not found", NO_ALBUM, 404)
    return web.json_response(
        alone(
            lambda: {"lyrics": service.lyrics.get(library["id"], folder)},
            lambda _: {"lyrics": None, "error": COULDNT},
            log,
            "A look-up of lyrics couldn't be read",
            library["id"],
            folder,
        )
    )


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/lyrics", show_lyrics)
    app.router.add_post("/api/lyrics", change_lyrics)
    app.router.add_get(r"/api/libraries/{id:\d+}/lyrics", library_lyrics)
    app.router.add_post(r"/api/libraries/{id:\d+}/lyrics", find_lyrics)
    app.router.add_get(r"/api/libraries/{id:\d+}/lyrics/album", album_lyrics)
