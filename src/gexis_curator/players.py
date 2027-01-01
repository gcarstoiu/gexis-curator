# SPDX-License-Identifier: GPL-3.0-or-later
"""The players that read each library (decision 0022, Phase 7): the profiles a library can
tick, the form its artist tags take, what its settings show, and changing them.

The default favoured player, where ticked players disagree, is the first ticked in the
Plugins page's order: Gexis Player and Lyrion, then Jellyfin, then Plex (Claude's call for
George's review)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from aiohttp import web

from . import job_names, profiles, several
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .jobs import SCHEDULER_KEY
from .library import SERVICE_KEY, Libraries
from .matching import template_fault
from .plugins import PluginService
from .proposals import TEMPLATE, Proposals
from .settings import Settings

log = logging.getLogger(__name__)

# The libraries whose waiting albums are to be worked out again, kept until they are.
REWORKING = "players.reworking"
# How many albums are worked out at a time, and how long a change waits for the answer to say
# how many there were (seconds).
STEP = 50
SOON = 1.0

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
    settings: Settings | None = None
    # The libraries whose albums are being worked out again, with how often that was asked for
    # since; and what does it, which jobs wait for.
    reworking: dict[int, int] = field(default_factory=dict)
    task: asyncio.Task[int] | None = None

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

    async def change(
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
        return await self.rework(library)

    async def rework(self, library: dict[str, Any]) -> int:
        """The albums not applied yet of this library, of every library that uses its
        profile (decision 0070), and of every library that writes the way one of them does,
        take the forms and names they now get: no new requests. In the background: how many
        changed, or 0 where that takes longer than an answer should; jobs wait for it, so
        that none writes by the names from before."""
        everyone = self.libraries.all(counts=False)
        profile = (library.get("profile") or {}).get("id")
        group = {library["id"]} | {
            other["id"]
            for other in everyone
            if profile is not None and (other.get("profile") or {}).get("id") == profile
        }
        for other in everyone:
            if self.libraries.landing(other)["id"] in group or other["id"] in group:
                self.reworking[other["id"]] = self.reworking.get(other["id"], 0) + 1
        self._noted()
        self.carry_on()
        assert self.task is not None
        done, _ = await asyncio.wait({self.task}, timeout=SOON)
        return self.task.result() if done and not self.task.exception() else 0

    def _noted(self) -> None:
        """Kept, so that a restart carries on with it."""
        if self.settings is not None:
            self.settings.put(REWORKING, sorted(self.reworking))

    def carry_on(self) -> None:
        """Work out what is still to be, also what a stop left."""
        if self.task is None or self.task.done():
            if self.settings is not None:
                for library in self.settings.get(REWORKING) or []:
                    self.reworking.setdefault(int(library), 1)
            if self.reworking:
                self.task = asyncio.create_task(self._rework())

    def settling(self, job: Mapping[str, Any]) -> asyncio.Task[int] | None:
        """What a job of a library has to wait for: its albums being worked out again."""
        library = job["params"].get("library")
        busy = library is not None and int(library) in self.reworking
        return self.task if busy and self.task is not None and not self.task.done() else None

    async def _rework(self) -> int:
        changed = 0
        while self.reworking:
            number, asked = next(iter(self.reworking.items()))
            try:
                changed += await self._reworked(number, asked)
            except Exception:
                # Jobs wait until it is done: none may write by the names from before. A library
                # that fails goes to the back, so that the others come to their turn.
                log.exception("Albums couldn't be worked out by the new settings; tried again")
                if self.reworking.get(number) == asked:
                    del self.reworking[number]
                    self.reworking[number] = asked
                await asyncio.sleep(5)
        return changed

    async def _reworked(self, number: int, asked: int) -> int:
        """One library's, some at a time."""
        changed, library = 0, self.libraries.found(number)
        if library is not None:
            forms, v23 = self.forms(library)
            template = self.libraries.landing(library).get("template") or TEMPLATE
            left = await asyncio.to_thread(self.proposals.shaping, number)
            for at in range(0, len(left), STEP):
                if self.reworking[number] != asked:
                    return changed  # changed once more meanwhile: from the first, by those
                changed += await asyncio.to_thread(
                    self.proposals.reshape, number, forms, v23, template, left[at : at + STEP]
                )
        if self.reworking[number] == asked:
            del self.reworking[number]
            self._noted()
        return changed

    def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()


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
    if why := busy(request, [library]):
        return refuse("busy", why, 409)
    reshaped = await service.change(library, players, favour, None)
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
    if why := busy(request, [library]):
        return refuse("busy", why, 409)
    reshaped = await service.change(library, None, None, body["id3"])
    return web.json_response(
        {"library": service.shown(_get(service, library, "ID3 version")), "reshaped": reshaped}
    )


# Why a library's settings can't change now, in words (decision 0061).
SET_BY = (
    "this library’s copies land in another library’s folder, so they are written as that "
    "library says. Change it there."
)
NAMES_SAID = {
    "empty": "the names can’t be empty, start with / or hold //.",
    "unknown": "the names use a field the curator doesn’t fill in.",
    "split": "a folder’s name uses a field that differs between an album’s tracks, so the "
    "album would be split. Use it in the file’s name only.",
    "clash": "the file’s name needs %track% or %title%, so two tracks never share a name.",
}


# Said where moving a library's music has to wait (moving.py).
BUSY = (
    "identifying, a look-up, writing or an undo of this library is under way, and it reads "
    "these settings as it runs. Change them once it has finished: see Jobs."
)
# The jobs that name or write files by these settings as they go. A sound analysis takes days,
# and a health check writes nothing: neither holds them.
_USES = ("match", "pick", "edit", "apply", "undo")


def busy(request: web.Request, libraries: Sequence[Mapping[str, Any]]) -> str | None:
    """Why the names, players and ID3 version of these libraries can't change now: the job that
    works by them, one of the libraries' own, or of a folder whose albums go into one. The rest
    of its albums would be written another way than those before (decision 0037)."""
    service = request.app[SERVICE_KEY]
    mine = {int(library["id"]) for library in libraries}
    for other in service.libraries.all(counts=False):
        if service.libraries.landing(other)["id"] in mine:
            mine.add(int(other["id"]))
    scheduler = request.app.get(SCHEDULER_KEY)
    # The queues whose job waits for its folder, on no album now.
    away = {
        service.jobs.queue_of(n)
        for n in (scheduler.away if scheduler is not None else ())
        if scheduler is not None and not scheduler.current.get(n)
    }
    for job in service.jobs.unfinished():
        head = str(job["library"]).split(":")[0]
        if not head.isdigit() or int(head) not in mine or job["kind"] not in _USES:
            continue
        if job["params"].get("find") == "sound":
            continue
        name = job_names.said(job["name"])
        # One that waits for its folder, for days it may be, or behind such a one, is no more
        # under way than a paused one.
        waits = job["state"] != "paused" and job["library"] in away
        if job["state"] != "paused" and not waits:
            return (
                f"“{name}” is under way, and it names or writes files by these settings. Change "
                "them once it has finished: see Jobs."
            )
        # One that hasn't begun, or whose finds only wait, follows them as others do.
        if job["kind"] not in ("apply", "edit") or not (
            job["units"]["done"] or service.jobs.half_done(job)
        ):
            continue
        if waits:
            return (
                f"“{name}” waits for the music folder, with part of its albums done by these "
                "settings. Let it finish once the folder is back, or cancel it, then change them."
            )
        return (
            f"“{name}” is paused in Jobs, with part of its albums done by these settings. "
            "Resume it and let it finish, or cancel it, then change them."
        )
    return None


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
    if why := busy(request, [library]):
        return refuse("busy", why, 409)
    service.libraries.set_template(library["id"], None if template == TEMPLATE else template)
    reshaped = await service.rework(library)
    return web.json_response(
        {
            "library": service.shown(_get(service, library, "folder and file names")),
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
    app.router.add_post(r"/api/libraries/{id:\d+}/players", set_players)
    app.router.add_post(r"/api/libraries/{id:\d+}/id3", set_id3)
