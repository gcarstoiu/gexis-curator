# SPDX-License-Identifier: GPL-3.0-or-later
"""The players that read each library (decision 0022, Phase 7): the profiles a library can
tick, the form its artist tags take, what its settings show, and changing them.

The default favoured player, where ticked players disagree, is the first ticked in the
Plugins page's order: Gexis Player and Lyrion, then Jellyfin, then Plex (Claude's call for
George's review)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiohttp import web

from . import profiles, several
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .library import MODES, SERVICE_KEY, Libraries, copy_fault, resolve
from .matching import template_fault
from .plugins import PluginService
from .proposals import TEMPLATE, Proposals

log = logging.getLogger(__name__)

ID3 = ("2.4", "2.3")
ID3_DEFAULT = "2.4"
# mediafile's format names, as the screens say them
FORMAT_NAMES = {
    "mp3": "MP3",
    "aiff": "AIFF",
    "wav": "WAV",
    "dsf": "DSF",
    "flac": "FLAC",
    "ogg": "Ogg",
    "opus": "Opus",
    "aac": "M4A",
    "alac": "ALAC",
    "ape": "Monkey’s Audio",
    "wv": "WavPack",
    "mpc": "Musepack",
    "asf": "WMA",
}
# A library not scanned yet is described by the formats each family is best known by.
USUAL = {
    "id3v24": ["MP3"],
    "id3v23": ["MP3"],
    "vorbis": ["FLAC", "Ogg"],
    "mp4": ["M4A"],
    "ape": ["WavPack"],
    "asf": ["WMA"],
}


@dataclass
class PlayerService:
    plugins: PluginService
    libraries: Libraries
    proposals: Proposals

    def every(self) -> dict[str, profiles.Profile]:
        """The player profiles that are on, by id, in the Plugins page's order."""
        return {p.id: p.profile for p in self.plugins.scan()[0] if p.profile and self.plugins.on(p)}

    def ids(self) -> list[str]:
        return list(self.every())

    def offered(self) -> list[dict[str, str]]:
        return [{"id": i, "name": p.name} for i, p in self.every().items()]

    def _ticked(self, library: dict[str, Any]) -> list[profiles.Profile]:
        every = self.every()
        order = list(every)
        chosen = sorted(
            (every[i] for i in library["players"] if i in every), key=lambda p: order.index(p.id)
        )
        return profiles.resolve(chosen, every)

    def _favoured(self, library: dict[str, Any], groups: list[profiles.Profile]) -> str | None:
        """The group the library favours: its choice, else the first ticked."""
        favour = library.get("favour")
        every = self.every()
        if favour in every and every[favour].reads_through:
            favour = every[favour].reads_through
        ids = [g.id for g in groups]
        return favour if favour in ids else (ids[0] if ids else None)

    @staticmethod
    def v23(library: dict[str, Any]) -> bool:
        return (library.get("id3") or ID3_DEFAULT) == "2.3"

    @staticmethod
    def families(v23: bool) -> list[str]:
        return [f for f in several.FAMILIES if f != ("id3v24" if v23 else "id3v23")]

    def forms(self, library: dict[str, Any]) -> tuple[dict[str, dict[str, str]], bool]:
        """The form each tag family takes in the files a library writes: by its own
        players, or for a clean copy in another library's folder, that one's (0023)."""
        landing = self.libraries.landing(library)
        v23 = self.v23(landing)
        groups = self._ticked(landing)
        return profiles.decide(groups, self._favoured(landing, groups), self.families(v23)), v23

    def shown(self, library: dict[str, Any]) -> dict[str, Any]:
        """The library as the screens get it, with its players' names and what its
        several-artists row says."""
        every = self.every()
        landing = self.libraries.landing(library)
        return {
            **library,
            "player_names": [every[i].name if i in every else i for i in library["players"]],
            "id3": library.get("id3") or ID3_DEFAULT,
            "set_by": landing["id"] if landing["id"] != library["id"] else None,
            "several": self._several(library, landing),
        }

    def _several(self, library: dict[str, Any], landing: dict[str, Any]) -> dict[str, Any]:
        v23 = self.v23(landing)
        groups = self._ticked(landing)
        present: dict[str, list[str]] = {}
        for fmt in self.libraries.formats(library["id"]):
            family = profiles.FAMILY_OF_FORMAT.get(fmt.lower())
            if family is None:
                continue
            if family == "id3":
                family = "id3v23" if v23 else "id3v24"
            present.setdefault(family, []).append(FORMAT_NAMES.get(fmt.lower(), fmt.upper()))
        if not present:
            present = {f: USUAL[f] for f in self.families(v23)}
        families = sorted(present, key=several.FAMILIES.index)
        conflicts = profiles.conflicts(groups, families)
        lead = self._favoured(landing, groups)

        def outcomes(favoured: str | None) -> list[dict[str, Any]]:
            """What each player shows, the favoured first: for track artists, and for
            album artists where that differs."""
            forms = profiles.decide(groups, favoured, families)
            first = [g for g in groups if g.id == favoured]
            out = []
            for group in first + [g for g in groups if g.id != favoured]:
                shown: dict[str, dict[str, list[str]]] = {tag: {} for tag in several.FIELDS}
                for tag in several.FIELDS:
                    for family in families:
                        seen = profiles.shows(group, family, forms[tag][family], tag)
                        shown[tag].setdefault(seen, []).extend(present[family])
                album = shown["albumartist"]
                out.append(
                    {
                        "names": list(group.names),
                        "shows": shown["artist"],
                        "album": album if album != shown["artist"] else None,
                    }
                )
            return out

        return {
            "conflicts": [name for f in conflicts for name in present[f]],
            "favour": lead,
            "options": [
                {"id": g.id, "names": list(g.names), "outcomes": outcomes(g.id)} for g in groups
            ]
            if conflicts
            else [],
            "outcomes": outcomes(lead),
        }

    def change(
        self,
        library: dict[str, Any],
        players: list[str] | None,
        favour: str | None,
        id3: str | None,
    ) -> int:
        """Saves a library's players, favoured player or ID3 version, and reshapes the
        albums not applied yet of every library that writes the way this one does."""
        if players is not None:
            self.libraries.set_players(library["id"], players, favour)
        if id3 is not None:
            self.libraries.set_id3(library["id"], id3)
        return self.rework(library)

    def rework(self, library: dict[str, Any]) -> int:
        """The albums not applied yet of this library, of every library that uses its
        profile (decision 0070), and of every library that writes the way one of them does,
        take the forms and names they now get: no new requests."""
        reshaped = 0
        everyone = self.libraries.all(counts=False)
        profile = (library.get("profile") or {}).get("id")
        group = {library["id"]} | {
            other["id"]
            for other in everyone
            if profile is not None and (other.get("profile") or {}).get("id") == profile
        }
        for other in everyone:
            landing = self.libraries.landing(other)
            if landing["id"] in group or other["id"] in group:
                forms, v23 = self.forms(other)
                template = landing.get("template") or TEMPLATE
                reshaped += self.proposals.reshape(other["id"], forms, v23, template)
        return reshaped


PLAYERS_KEY = web.AppKey("players", PlayerService)


async def list_players(request: web.Request) -> web.Response:
    return web.json_response({"players": request.app[PLAYERS_KEY].offered()})


async def set_players(request: web.Request) -> web.Response:
    """A library's players and the one it favours where they disagree; null favours the
    first ticked."""
    service = request.app[PLAYERS_KEY]
    body = await read_json(request, {"players": list, "favour": object})
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if service.libraries.landing(library)["id"] != library["id"]:
        return refuse("set by another library", SET_BY, 409)
    players, favour = body["players"], body["favour"]
    known = service.ids()
    if not players or any(p not in known for p in players) or len(set(players)) != len(players):
        return refuse("players", "choose at least one player that reads the library.", 422)
    if favour is not None and favour not in players:
        return refuse("favour", UNEXPECTED, 422)
    reshaped = service.change(library, players, favour, None)
    return web.json_response(
        {"library": service.shown(_get(service, library, "players")), "reshaped": reshaped}
    )


async def set_id3(request: web.Request) -> web.Response:
    service = request.app[PLAYERS_KEY]
    body = await read_json(request, {"id3": str})
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if service.libraries.landing(library)["id"] != library["id"]:
        return refuse("set by another library", SET_BY, 409)
    if body["id3"] not in ID3:
        return refuse("id3", UNEXPECTED, 422)
    reshaped = service.change(library, None, None, body["id3"])
    return web.json_response(
        {"library": service.shown(_get(service, library, "ID3 version")), "reshaped": reshaped}
    )


# Why a library's settings can't change now, in words (decision 0061).
SET_BY = (
    "this library’s copies land in another library’s folder, so they are written as that "
    "library says. Change it there."
)
SHARED = (
    "other libraries use this library’s profile, and each says where its own copies go. "
    "Change it in Settings → Profiles."
)
BUSY = (
    "identifying, a look-up, writing or an undo of this library is under way, and it reads "
    "these settings as it runs. Change them once it has finished: see Jobs."
)
NAMES_SAID = {
    "empty": "the names can’t be empty, start with / or hold //.",
    "unknown": "the names use a field the curator doesn’t fill in.",
    "split": "a folder’s name uses a field that differs between an album’s tracks, so the "
    "album would be split. Use it in the file’s name only.",
    "clash": "the file’s name needs %track% or %title%, so two tracks never share a name.",
}


def busy(request: web.Request, library: dict[str, Any]) -> bool:
    """A job of the library's is under way: its units read these settings as they run."""
    return any(
        j["library"] == str(library["id"]) and j["kind"] in ("match", "pick", "apply", "undo")
        for j in request.app[SERVICE_KEY].jobs.runnable()
    )


async def set_template(request: web.Request) -> web.Response:
    """A library's folder and file names (ph-first-release); null for the default."""
    service = request.app[PLAYERS_KEY]
    body = await read_json(request, {"template": object})
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if service.libraries.landing(library)["id"] != library["id"]:
        return refuse("set by another library", SET_BY, 409)
    template = body["template"]
    if template is not None:
        if not isinstance(template, str):
            return refuse("empty", NAMES_SAID["empty"], 422)
        template = template.strip()
        fault = template_fault(template)
        if fault is not None:
            return refuse(fault, NAMES_SAID[fault], 422)
    if busy(request, library):
        return refuse("busy", BUSY, 409)
    service.libraries.set_template(library["id"], None if template == TEMPLATE else template)
    reshaped = service.rework(library)
    return web.json_response(
        {
            "library": service.shown(_get(service, library, "folder and file names")),
            "reshaped": reshaped,
        }
    )


async def set_mode(request: web.Request) -> web.Response:
    """What a library does with the files, and where copies go (ph-first-release): checked as
    when it was added (0004)."""
    service = request.app[PLAYERS_KEY]
    body = await read_json(request, {"mode": str, "copy_to": object})
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if library.get("watched_for"):
        # A watched folder's albums always move into the library it is watched for.
        return refuse(
            "watched",
            "a watched folder’s albums always move into the library it is watched for.",
            409,
        )
    mode, copy_to = body["mode"], body["copy_to"]
    if mode not in MODES:
        return refuse("mode", UNEXPECTED, 422)
    # The mode is its profile's (decision 0070): shared, each library says where its copies
    # go, so it is changed on the profile.
    profile = (library.get("profile") or {}).get("id")
    if profile is not None and len(service.libraries.users(profile)) > 1:
        return refuse("shared", SHARED, 409)
    if mode == "copy":
        mounts = request.app[SERVICE_KEY].folders
        target = resolve(copy_to, mounts) if isinstance(copy_to, str) else None
        own = resolve(library["folder"], mounts)
        if (
            target is None
            or not target[0].is_dir()
            or copy_fault(target[0], own[0] if own else None)
        ):
            return refuse(
                "copy_to",
                "copies can’t go to that folder: it must be one the curator can write, outside "
                "the library’s own. Choose another.",
                422,
            )
        copy_to = str(target[0])
    else:
        # A folder mounted read-only can only build a clean copy.
        if not os.access(library["folder"], os.W_OK):
            return refuse(
                "readonly",
                "the library’s folder is mounted read-only, so it can only build a clean copy.",
                422,
            )
        copy_to = None
    if busy(request, library):
        return refuse("busy", BUSY, 409)
    service.libraries.set_mode(library["id"], mode, Path(copy_to) if copy_to else None)
    reshaped = service.rework(library)
    return web.json_response(
        {
            "library": service.shown(_get(service, library, f"mode, now {mode}")),
            "reshaped": reshaped,
        }
    )


def _get(service: PlayerService, library: dict[str, Any], changed: str = "") -> dict[str, Any]:
    """The library as it is now; changed names the setting changed, for the log."""
    if changed:
        log.info("Library %d: %s changed", library["id"], changed, extra={"library": library["id"]})
    again = service.libraries.get(library["id"])
    assert again is not None
    return again


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/players", list_players)
    app.router.add_post(r"/api/libraries/{id:\d+}/template", set_template)
    app.router.add_post(r"/api/libraries/{id:\d+}/mode", set_mode)
    app.router.add_post(r"/api/libraries/{id:\d+}/players", set_players)
    app.router.add_post(r"/api/libraries/{id:\d+}/id3", set_id3)
