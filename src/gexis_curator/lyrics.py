# SPDX-License-Identifier: GPL-3.0-or-later
"""Lyrics from LRCLIB (Phase 17; decisions 0048 and 0049; Finding 013).

Off until the user turns it on: LRCLIB states no licence for its lyrics. A look-up asks
LRCLIB for each track without synced lyrics, by title, artist, album and length, then
without the album. What it finds becomes an edit of the album (editing.py), waiting in the
preview: synced lyrics in the track's lyrics tag and in a .lrc file beside it, plain ones in
the tag and a .txt file. Synced lyrics already there are never touched; plain ones are
replaced only by synced ones.
"""

from __future__ import annotations

import hashlib
import json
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

from . import lrc
from .answers import worked_out
from .asked import Waiting
from .body import NO_ALBUM, NO_LIBRARY, NO_PROFILE, read_json, refuse, why_held
from .editing import edit_album, tracks_of
from .jobs import SCHEDULER_KEY, Hooks, Jobs
from .library import Libraries
from .lrc import LINE
from .outside import USER_AGENT
from .proposals import IN_PREVIEW, TEMPLATE, WAITS, MatchService, as_it_waits
from .settings import Settings, asked
from .slots import SlotClient

API = "https://lrclib.net/api/"
SETTING = "lyrics.on"
# The tag editor's cap (tags.LONGEST_TEXT): longer lyrics are skipped (0049).
LONGEST = 20000
# Albums waiting for the user's review, or being worked on, aren't looked up.
HELD = ("review", "working", "applying", "editing")
# Of those, the ones that wait in Identify; the others are kept for later (asked.py).
IDENTIFYING = ("review", "working")
_WORD = re.compile(r"<\d+:\d{1,2}(?:\.\d{1,3})?>")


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


def look_up(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A lyrics unit: each track of an album without synced lyrics looked up, then what
    would be written worked out as an edit on top of what waits in the preview."""
    from .matching import _session, install_hook

    install_hook(slots, str(params["user_agent"]))
    session = _session()
    here = Path(params["root"]) / subject
    names = tracks_of(here, params)
    tracks: dict[str, Any] = {}
    wanted: dict[str, Any] = {}
    sides: dict[str, dict[str, str]] = {}
    for name in names:
        path = here / name
        try:
            has = _has(path)
        except Exception as error:
            tracks[name] = {"state": "unreadable", "why": type(error).__name__}
            continue
        if has == "synced":
            tracks[name] = {"state": "kept"}
            continue
        found = find(session, path, str(params.get("api") or API))
        text = found.pop("text", None)
        if text and len(text) > LONGEST:
            found = {"state": "long", "id": found.get("id")}
            text = None
        if text and has == "plain" and found["state"] != "synced":
            found = {"state": "plain kept", "id": found.get("id")}
            text = None
        tracks[name] = found
        if text:
            wanted[name] = {"lyrics": text}
            ext = ".lrc" if found["state"] == "synced" else ".txt"
            if not (here / name).with_suffix(ext).exists():
                sides[name] = {"ext": ext, "text": text + "\n"}
    token = params.get("token")
    if not wanted:
        return {"state": "looked", "tracks": tracks, "edit": None, "token": token}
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
            change["sidecars"] = [*(change.get("sidecars") or []), sides[change["file"]]]
    return {"state": "looked", "tracks": tracks, "edit": edit, "token": token}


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
    # Keeps the albums asked for that have to wait (asked.py); set when the app is made.
    waits: Waiting | None = None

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

    def wanted(self, library: int, held: tuple[str, ...] = HELD) -> list[str]:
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

    def picked(self, library: int, folders: list[Any], held: tuple[str, ...] = HELD) -> list[str]:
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


def lyrics_hooks(service: LyricsService) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        library = service.libraries.get(job["params"]["library"])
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
        }

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        library = job["params"]["library"]
        if outcome != "done" or not isinstance(detail, dict) or detail.get("state") != "looked":
            return detail
        if service.waits is not None:
            service.waits.asked.forget(library, "lyrics", [folder])
        found = service.matches.proposals.find(library, folder)
        tracks = detail["tracks"]
        edit = detail.get("edit")
        changes = (edit or {}).get("changes") or []
        if (
            edit is None
            or edit.get("state") != "edited"
            or not any(c["tags"] or c["path"] or c.get("sidecars") for c in changes)
        ):
            service.lyrics.keep(library, folder, "nothing", tracks)
            return {"state": "nothing"}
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
        service.lyrics.keep(library, folder, "proposed", tracks)
        return {"state": "proposed", "files": sum(1 for c in changes if c["tags"])}

    def again(job: dict[str, Any], folder: str) -> bool:
        return service.free(int(job["params"]["library"]), folder)

    return Hooks(prepare=prepare, record=record, again=again)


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
    library = service.libraries.get(int(request.match_info["id"]))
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
    library = service.libraries.get(int(request.match_info["id"]))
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
    # Several albums: those another action's finds wait for are kept for later (asked.py).
    held = HELD if now or service.waits is None else IDENTIFYING
    if "folders" in body:
        # Chosen albums are looked up again, joining a look-up in progress (rc.6 findings).
        folders = service.picked(library["id"], body["folders"], held)
    else:
        if running:
            return refuse(
                "running",
                "a lyrics look-up of this library is already under way. It carries on in Jobs.",
                409,
            )
        folders = service.wanted(library["id"], held)
    waits: dict[str, str] = {}
    if service.waits is not None and not now:
        folders, waits = service.waits.split(library["id"], "lyrics", folders)
    if not folders and not waits:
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
    job = None
    if running:
        service.jobs.append(running["id"], folders)
        job = running["id"]
    elif not folders:
        pass  # every one waits
    elif now:
        params = {"library": library["id"], "now": True}
        job = service.jobs.add(f"{library['id']}:you", "lyrics", folders, params)
    else:
        job = service.jobs.add(
            f"{library['id']}:lyrics", "lyrics", folders, {"library": library["id"]}
        )
    if waits and service.waits is not None:
        service.waits.asked.keep(library["id"], "lyrics", waits, job)
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    started = service.jobs.get(job) if job is not None else None
    return web.json_response(
        {"job": started, "albums": len(folders), "waiting": len(waits)}, status=202
    )


async def album_lyrics(request: web.Request) -> web.Response:
    """One album's look-up, for its Lyrics tab in the preview."""
    service = request.app[LYRICS_KEY]
    library = service.libraries.get(int(request.match_info["id"]))
    folder = request.query.get("folder")
    if library is None or folder is None:
        return refuse("not found", NO_ALBUM, 404)
    return web.json_response({"lyrics": service.lyrics.get(library["id"], folder)})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/lyrics", show_lyrics)
    app.router.add_post("/api/lyrics", change_lyrics)
    app.router.add_get(r"/api/libraries/{id:\d+}/lyrics", library_lyrics)
    app.router.add_post(r"/api/libraries/{id:\d+}/lyrics", find_lyrics)
    app.router.add_get(r"/api/libraries/{id:\d+}/lyrics/album", album_lyrics)
