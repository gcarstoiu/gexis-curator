# SPDX-License-Identifier: GPL-3.0-or-later
"""Library profiles (decision 0070): how a library's files are written and what is looked
up for them, in a profile several libraries can share. A profile holds what a library set
until then (what it does with the files, its players, the one favoured, folder and file
names, the ID3 version) and the settings that were the same for every library (matching's,
the sources' order, lyrics, the sound analysis's level, artist pages' release types; on its
row, read through settings.ProfileSettings). What is a library's own stays on its row: its
name, its folder, where its copies go and its watched folder."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aiohttp import web

from . import artists, sources
from .body import NO_LIBRARY, NO_PROFILE, UNEXPECTED, read_json, refuse
from .library import MODES, SERVICE_KEY, copy_fault, resolve
from .matching import template_fault
from .players import BUSY, ID3, NAMES_SAID, PLAYERS_KEY, busy
from .proposals import SAME, SAME_KEY, SURE, SURE_KEY, TEMPLATE, THRESHOLD, THRESHOLD_KEY
from .settings import PROFILE_KEYS, ProfileSettings

log = logging.getLogger(__name__)

NAME_LIMIT = 60
NAME_SAID = {
    "empty": "a profile needs a name.",
    "long": f"a profile’s name can be at most {NAME_LIMIT} characters.",
    "taken": "another profile has that name. Choose another.",
}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Profiles:
    """The library profiles, in the database (schema 23)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    _COLUMNS = ("id", "name", "mode", "players", "favour", "template", "id3", "settings", "created")
    _SELECT = (
        "SELECT id, name, mode, players, favour, template, id3, settings, created"
        " FROM library_profiles"
    )

    def all(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(self._SELECT + " ORDER BY name COLLATE NOCASE").fetchall()
        return [self._shown(row) for row in rows]

    def get(self, profile: int) -> dict[str, Any] | None:
        row = self.conn.execute(self._SELECT + " WHERE id = ?", (profile,)).fetchone()
        return self._shown(row) if row else None

    def _shown(self, row: tuple[Any, ...]) -> dict[str, Any]:
        profile = dict(zip(self._COLUMNS, row, strict=True))
        profile["players"] = json.loads(profile["players"])
        held = json.loads(profile["settings"] or "{}")
        profile["settings"] = {k: v for k, v in held.items() if k in PROFILE_KEYS}
        return profile

    def name_fault(self, name: str, other_than: int | None = None) -> str | None:
        if not name:
            return "empty"
        if len(name) > NAME_LIMIT:
            return "long"
        taken = self.conn.execute(
            "SELECT 1 FROM library_profiles WHERE name = ? COLLATE NOCASE AND id IS NOT ?",
            (name, other_than),
        ).fetchone()
        return "taken" if taken else None

    def free_name(self, base: str) -> str:
        """A name no profile has: the one given, else numbered."""
        name, number = base[:NAME_LIMIT], 2
        while self.name_fault(name) is not None:
            suffix = f" ({number})"
            name, number = base[: NAME_LIMIT - len(suffix)] + suffix, number + 1
        return name

    def make(
        self,
        name: str,
        mode: str,
        players: list[str],
        favour: str | None = None,
        template: str | None = None,
        id3: str | None = None,
        settings: dict[str, Any] | None = None,
    ) -> int:
        cursor = self.conn.execute(
            "INSERT INTO library_profiles (name, mode, players, favour, template, id3, settings,"
            " created) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                mode,
                json.dumps(players),
                favour,
                template,
                id3,
                json.dumps(settings or {}),
                _now(),
            ),
        )
        made = int(cursor.lastrowid or 0)
        log.info("Profile %d made", made)
        return made

    def copy(self, source: dict[str, Any], name: str) -> int:
        """A new profile, as the one given is."""
        return self.make(
            name,
            source["mode"],
            source["players"],
            source["favour"],
            source["template"],
            source["id3"],
            source["settings"],
        )

    def rename(self, profile: int, name: str) -> None:
        self.conn.execute("UPDATE library_profiles SET name = ? WHERE id = ?", (name, profile))
        log.info("Profile %d renamed", profile)

    def remove(self, profile: int) -> None:
        self.conn.execute("DELETE FROM library_profiles WHERE id = ?", (profile,))
        log.info("Profile %d removed", profile)


PROFILES_KEY = web.AppKey("library_profiles", Profiles)


def shown(app: web.Application, profile: dict[str, Any]) -> dict[str, Any]:
    """A profile as the screens show it: its settings with their defaults, and the
    libraries that use it."""
    held = ProfileSettings(app[PROFILES_KEY].conn, profile["id"])
    libraries = app[SERVICE_KEY].libraries
    users = [
        lib
        for lib in libraries.all(counts=False)
        if (lib["profile"] or {}).get("id") == profile["id"]
    ]
    sound_sure = held.get("sound.sure", "sure")
    return {
        "id": profile["id"],
        "name": profile["name"],
        "mode": profile["mode"],
        "players": profile["players"],
        "favour": profile["favour"],
        "template": profile["template"],
        "id3": profile["id3"],
        "threshold": float(held.get(THRESHOLD_KEY, THRESHOLD)),
        "sure": held.get(SURE_KEY, SURE[0]),
        "same": held.get(SAME_KEY, SAME[0]),
        "lyrics": bool(held.get("lyrics.on", False)),
        "sound_sure": sound_sure,
        "sources": sources.order(held),
        "release_types": artists.release_types(held),
        "libraries": [
            {
                "id": lib["id"],
                "name": lib["name"],
                "copy_to": lib["copy_to"],
                # Copies landing in another library's folder are written as that one's
                # profile says (0023): its players, names and ID3 version.
                "set_by": landing["id"]
                if (landing := libraries.landing(lib))["id"] != lib["id"]
                else None,
            }
            for lib in users
        ],
    }


async def list_profiles(request: web.Request) -> web.Response:
    profiles = request.app[PROFILES_KEY]
    return web.json_response({"profiles": [shown(request.app, p) for p in profiles.all()]})


async def make_profile(request: web.Request) -> web.Response:
    """A new profile, made as a copy of one (0070)."""
    profiles = request.app[PROFILES_KEY]
    body = await read_json(request, {"name": str, "from": int})
    source = profiles.get(body["from"])
    if source is None:
        return refuse("not found", NO_PROFILE, 404)
    name = body["name"].strip()
    fault = profiles.name_fault(name)
    if fault:
        return refuse(fault, NAME_SAID[fault], 409 if fault == "taken" else 422)
    made = profiles.get(profiles.copy(source, name))
    assert made is not None
    request.app[SERVICE_KEY].libraries.changed(None)
    return web.json_response({"profile": shown(request.app, made)}, status=201)


async def rename_profile(request: web.Request) -> web.Response:
    profiles = request.app[PROFILES_KEY]
    body = await read_json(request, {"name": str})
    profile = profiles.get(int(request.match_info["id"]))
    if profile is None:
        return refuse("not found", NO_PROFILE, 404)
    name = body["name"].strip()
    fault = profiles.name_fault(name, profile["id"])
    if fault:
        return refuse(fault, NAME_SAID[fault], 409 if fault == "taken" else 422)
    profiles.rename(profile["id"], name)
    request.app[SERVICE_KEY].libraries.changed(None)
    again = profiles.get(profile["id"])
    assert again is not None
    return web.json_response({"profile": shown(request.app, again)})


async def remove_profile(request: web.Request) -> web.Response:
    """A profile no library uses (0070)."""
    profiles = request.app[PROFILES_KEY]
    profile = profiles.get(int(request.match_info["id"]))
    if profile is None:
        return refuse("not found", NO_PROFILE, 404)
    used = request.app[SERVICE_KEY].libraries.users(profile["id"])
    if used:
        return refuse(
            "used",
            "a library uses this profile. Give it another first, in Settings → Libraries.",
            409,
        )
    profiles.remove(profile["id"])
    request.app[SERVICE_KEY].libraries.changed(None)
    return web.json_response({"removed": profile["id"]})


def copies_fault(
    request: web.Request, library: dict[str, Any], mode: str, asked: object
) -> tuple[str | None, Path | None]:
    """Where a library's copies go under a profile with this mode, or why it can't: the
    checks a library's mode had (0004)."""
    service = request.app[SERVICE_KEY]
    if mode == "copy":
        if asked is None and library["copy_to"]:
            asked = library["copy_to"]
        target = resolve(asked, service.folders) if isinstance(asked, str) else None
        own = resolve(library["folder"], service.folders)
        if (
            target is None
            or not target[0].is_dir()
            or copy_fault(target[0], own[0] if own else None)
        ):
            return "copy_to", None
        return None, target[0]
    if not _writable(library["folder"]):
        return "readonly", None
    return None, None


def _writable(folder: str) -> bool:
    return os.access(folder, os.W_OK)


COPY_SAID = {
    "copy_to": "copies can’t go to that folder: it must be one the curator can write, outside "
    "the library’s own. Choose another.",
    "readonly": "the library’s folder is mounted read-only, so it can only build a clean copy.",
}


async def choose_profile(request: web.Request) -> web.Response:
    """The profile a library uses (0070); with one that builds a clean copy, where its
    copies go. Its albums waiting in the preview are worked out again, with no new
    look-ups, as for any change of its settings (0037)."""
    body = await read_json(request, {"profile": int, "copy_to": object}, optional=("copy_to",))
    service = request.app[SERVICE_KEY]
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None or library.get("watched_for"):
        return refuse("not found", NO_LIBRARY, 404)
    profile = request.app[PROFILES_KEY].get(body["profile"])
    if profile is None:
        return refuse("not found", NO_PROFILE, 404)
    fault, copy_to = copies_fault(request, library, profile["mode"], body.get("copy_to"))
    if fault:
        return refuse(fault, COPY_SAID[fault], 422)
    if busy(request, library):
        return refuse("busy", BUSY, 409)
    service.libraries.set_profile(library["id"], profile["id"], copy_to)
    log.info("Library %d: profile changed", library["id"], extra={"library": library["id"]})
    again = service.libraries.get(library["id"])
    assert again is not None
    # As it is now: the libraries of its new profile, not those of the one it left.
    reshaped = request.app[PLAYERS_KEY].rework(again)
    return web.json_response({"library": service.shown(again), "reshaped": reshaped})


def _profile_and_users(
    request: web.Request,
) -> tuple[dict[str, Any], list[dict[str, Any]]] | web.Response:
    """The profile a change is for and the libraries that use it; refused while a match,
    pick, apply or put back of one of them runs, as they read these settings (0037)."""
    profile = request.app[PROFILES_KEY].get(int(request.match_info["id"]))
    if profile is None:
        return refuse("not found", NO_PROFILE, 404)
    libraries = request.app[SERVICE_KEY].libraries
    users = [lib for i in libraries.users(profile["id"]) if (lib := libraries.get(i)) is not None]
    if any(busy(request, lib) for lib in users):
        return refuse("busy", BUSY, 409)
    return profile, users


def _changed(
    request: web.Request, profile: int, users: list[dict[str, Any]], what: str
) -> web.Response:
    """The profile as it is now, after the albums waiting in its libraries' previews took
    the change: no new look-ups."""
    log.info("Profile %d: %s changed", profile, what)
    reshaped = request.app[PLAYERS_KEY].rework(users[0]) if users else 0
    again = request.app[PROFILES_KEY].get(profile)
    assert again is not None
    return web.json_response({"profile": shown(request.app, again), "reshaped": reshaped})


async def profile_players(request: web.Request) -> web.Response:
    """A profile's players and the one it favours where they disagree; null favours the
    first ticked."""
    body = await read_json(request, {"players": list, "favour": object})
    found = _profile_and_users(request)
    if isinstance(found, web.Response):
        return found
    profile, users = found
    players, favour = body["players"], body["favour"]
    known = request.app[PLAYERS_KEY].ids()
    if not players or any(p not in known for p in players) or len(set(players)) != len(players):
        return refuse("players", "choose at least one player that reads the library.", 422)
    if favour is not None and favour not in players:
        return refuse("favour", UNEXPECTED, 422)
    request.app[SERVICE_KEY].libraries.write_profile(
        profile["id"], {"players": json.dumps(players), "favour": favour}
    )
    return _changed(request, profile["id"], users, "players")


async def profile_id3(request: web.Request) -> web.Response:
    body = await read_json(request, {"id3": str})
    found = _profile_and_users(request)
    if isinstance(found, web.Response):
        return found
    profile, users = found
    if body["id3"] not in ID3:
        return refuse("id3", UNEXPECTED, 422)
    request.app[SERVICE_KEY].libraries.write_profile(profile["id"], {"id3": body["id3"]})
    return _changed(request, profile["id"], users, "ID3 version")


async def profile_template(request: web.Request) -> web.Response:
    """A profile's folder and file names; null for the default."""
    body = await read_json(request, {"template": object})
    found = _profile_and_users(request)
    if isinstance(found, web.Response):
        return found
    profile, users = found
    template = body["template"]
    if template is not None:
        if not isinstance(template, str):
            return refuse("empty", NAMES_SAID["empty"], 422)
        template = template.strip()
        fault = template_fault(template)
        if fault is not None:
            return refuse(fault, NAMES_SAID[fault], 422)
    request.app[SERVICE_KEY].libraries.write_profile(
        profile["id"], {"template": None if template == TEMPLATE else template}
    )
    return _changed(request, profile["id"], users, "folder and file names")


async def profile_mode(request: web.Request) -> web.Response:
    """What a profile does with the files; building a clean copy, where each library that
    uses it puts its copies (copy_to, by library id): checked as when it was added (0004)."""
    body = await read_json(request, {"mode": str, "copy_to": object}, optional=("copy_to",))
    found = _profile_and_users(request)
    if isinstance(found, web.Response):
        return found
    profile, users = found
    mode, asked = body["mode"], body.get("copy_to") or {}
    if mode not in MODES or not isinstance(asked, dict):
        return refuse("mode", UNEXPECTED, 422)
    places: dict[int, Path | None] = {}
    for lib in users:
        if lib.get("watched_for"):
            continue
        fault, place = copies_fault(request, lib, mode, asked.get(str(lib["id"])))
        if fault:
            return refuse(fault, COPY_SAID[fault], 422, library=lib["name"])
        places[lib["id"]] = place
    libraries = request.app[SERVICE_KEY].libraries
    libraries.write_profile(profile["id"], {"mode": mode})
    for library, place in places.items():
        libraries.set_copy_to(library, place)
    return _changed(request, profile["id"], users, f"mode, now {mode}")


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/profiles", list_profiles)
    app.router.add_post("/api/profiles", make_profile)
    app.router.add_post(r"/api/profiles/{id:\d+}/name", rename_profile)
    app.router.add_post(r"/api/profiles/{id:\d+}/remove", remove_profile)
    app.router.add_post(r"/api/libraries/{id:\d+}/profile", choose_profile)
    app.router.add_post(r"/api/profiles/{id:\d+}/players", profile_players)
    app.router.add_post(r"/api/profiles/{id:\d+}/id3", profile_id3)
    app.router.add_post(r"/api/profiles/{id:\d+}/template", profile_template)
    app.router.add_post(r"/api/profiles/{id:\d+}/mode", profile_mode)
