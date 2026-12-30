# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh, as the screens ask for it (decision 0131): which jobs it is, what they came to put
together, and each change undone, or taken though the user's own had stayed. The jobs are
Library's own actions, told to look afresh (fresh.py)."""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiohttp import web

from . import artists, fresh, one_go
from .apply import APPLY_KEY, ApplyService, put_back
from .artists import ArtistService
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .jobs import SCHEDULER_KEY, WITHOUT
from .lyrics import LYRICS_KEY, LyricsService
from .proposals import MATCH_KEY, MatchService
from .sound import SOUND_KEY, SoundService

log = logging.getLogger(__name__)

# What can be refreshed, in the order it is asked for; and what of an artist two of them are.
KINDS = ("covers", "pictures", "biographies", "lyrics", "tags", "sound")
OF_ARTISTS: Mapping[str, tuple[str, ...]] = {
    "pictures": ("picture", "background"),
    "biographies": ("bio",),
}
# What an entry's topic (fresh.entry) belongs to.
KIND_OF = {
    "cover": "covers",
    "picture": "pictures",
    "background": "pictures",
    "bio": "biographies",
    "lyrics": "lyrics",
    "tags": "tags",
    "sound": "sound",
}
NAMES = {
    "caa": "Cover Art Archive",
    "fanart": "fanart.tv",
    "theaudiodb": "TheAudioDB",
    "commons": "Wikimedia Commons",
    "wikipedia": "Wikipedia",
}
# How many changes are listed, and how many of the user's own that stayed.
MOST = 300
LIVE = ("queued", "running", "paused")
WROTE = ("applied", "written")
GOING = "it is still being refreshed. Undo it once that is done."
GONE = "what that refresh came to isn’t kept any more."
STALE = "that isn’t as the refresh left it any more, so there is nothing to undo."
_GROUP = re.compile(r"^[0-9a-f]{12}$")


@dataclass
class RefreshService:
    apply: ApplyService
    matches: MatchService
    artists: ArtistService
    lyrics: LyricsService
    sound: SoundService
    store: fresh.Store

    # What it is over -----------------------------------------------------------------------

    def albums(self, library: Mapping[str, Any], folders: Sequence[str] | None) -> list[str]:
        """The albums in Library a refresh is of: all, or these."""
        places = self.matches.places(int(library["id"]))
        there = [f for f, place in places.items() if place == "library"]
        if folders is None:
            return there
        known = set(there)
        return [f for f in dict.fromkeys(folders) if f in known]

    def credited(self, library: Mapping[str, Any], folders: Sequence[str]) -> list[dict[str, Any]]:
        """The artists of these albums that MusicBrainz knows."""
        chosen = set(folders)
        every = self.artists.listed(dict(library))
        return [a for a in every if a["mbid"] and chosen.intersection(a["albums"])]

    def tracks(self, library: int, folders: Sequence[str]) -> int:
        named = self.matches.libraries.named(library)
        return sum(int((named.get(f) or {}).get("files") or 0) for f in folders)

    def of(self, library: Mapping[str, Any], body: Mapping[str, Any]) -> Any:
        """The albums and artists asked about, and what to call that; None for nothing."""
        what = body["of"]
        if what == "artist":
            one = next(
                (a for a in self.artists.listed(dict(library)) if a["mbid"] == body.get("artist")),
                None,
            )
            if one is None:
                return None
            return self.albums(library, one["albums"]), [one], one["name"]
        folders = self.albums(library, None if what == "all" else body.get("folders") or [])
        if not folders:
            return None
        name = "the whole library" if what == "all" else f"{len(folders):,} albums"
        if len(folders) == 1 and what != "all":
            name = self.matches.libraries.titles(int(library["id"]), folders)[0]
        return folders, self.credited(library, folders), name

    def plan(self, library: Mapping[str, Any], folders: Sequence[str], whom: Any) -> list[Any]:
        """Of each kind: how many it is, whom it asks, and about how long (seconds)."""
        number = int(library["id"])
        tracks, mirror = self.tracks(number, folders), self.artists.server() is not None
        order = self.artists.params(number)["order"]
        covers = self.matches.cover_sources(number)["cover_order"]
        heard = 9.1 if self.sound.models_state() == "ready" else 4.0

        def named(*sources: str) -> list[str]:
            return [NAMES[s] for s in dict.fromkeys(sources)]

        none = "None of its sources is on"
        lyrics = "" if self.lyrics.on(number) else "Turned off in the library’s profile"
        asks = "" if self.matches.on() else "MusicBrainz is switched off in Plugins"
        pictures = named(*order["picture"], *order["background"])
        bios = named(*order["biography"])
        artist = 0.5 if mirror else 2.5
        rows = [
            ("covers", len(folders), "album", 2.0, named(*covers), "" if covers else none),
            ("pictures", len(whom), "artist", artist + 3, pictures, "" if pictures else none),
            ("biographies", len(whom), "artist", artist + 1, bios, "" if bios else none),
            ("lyrics", tracks, "track", 1.0, ["LRCLIB"], lyrics),
            ("tags", len(folders), "album", 0.3 if mirror else 2.0, ["MusicBrainz"], asks),
            ("sound", tracks, "track", heard, [], ""),
        ]
        return [
            {"kind": k, "n": n, "unit": unit, "seconds": round(n * each), "from": of, "off": off}
            for k, n, unit, each, of, off in rows
        ]

    # Its jobs ------------------------------------------------------------------------------

    def start(
        self,
        library: Mapping[str, Any],
        folders: Sequence[str],
        whom: Sequence[Mapping[str, Any]],
        kinds: Sequence[str],
        group: str,
        mine: bool,
    ) -> dict[str, int]:
        """The jobs that look for these, by the kind."""
        number, told = int(library["id"]), {"group": group, "mine": mine}
        out: dict[str, int] = {}
        # One album or artist alone doesn't wait behind a library's.
        now = len(folders) == 1 and len(whom) <= 1
        for kind in kinds:
            if kind not in ("covers", "lyrics", "tags", "sound") or not folders:
                continue
            more: dict[str, Any] = {"refresh": told}
            if kind == "covers":
                more |= {"album": {}, "tracks": {}, "find_cover": True}
            out[kind] = one_go.start(self.apply.jobs, number, kind, folders, more, now)
        asked = [k for k in kinds if k in OF_ARTISTS]
        if asked and whom:
            topics = [t for k in asked for t in OF_ARTISTS[k]]
            job = self.apply.jobs.add(
                f"{number}:artists",
                "artists",
                [str(a["mbid"]) for a in whom],
                {
                    "library": number,
                    "names": {a["mbid"]: a["name"] for a in whom},
                    "refresh": {**told, "topics": topics},
                },
            )
            out |= dict.fromkeys(asked, job)
        return out

    # What it came to -----------------------------------------------------------------------

    def stands(self, library: int, topic: str, job: int, subject: str) -> bool:
        """Whether what a job wrote for an album or an artist is what is there now."""
        if topic in ("picture", "background", "bio"):
            return artists.refresh_stands(self.artists, library, subject, job, topic)
        return self.apply.undo.can(job, subject)

    def _jobs(self, said: Mapping[str, Any], kind: str) -> list[int]:
        """The jobs of a kind: the refresh's own, then those of what was used since."""
        return [int(j) for each in said["jobs"] if (j := each.get(kind)) is not None]

    def shown(self, group: str) -> dict[str, Any] | None:
        """A refresh put together from its jobs."""
        found = self.store.run(group)
        if found is None:
            return None
        library, said = found
        named = self.matches.libraries.named(library)
        kinds, changes, kept = [], [], []
        for kind in said["kinds"]:
            jobs = self._jobs(said, kind)
            job = self.apply.jobs.get(jobs[0]) if jobs else None
            if job is None:
                continue
            came = self.store.of(jobs[0])
            whom = job["params"].get("names") or {}
            wrote, why = self._ended(jobs[0])
            entries: dict[str, list[dict[str, Any]]] = {"changes": [], "kept": []}
            for subject, one in came.items():
                for what in entries:
                    for each in one[what]:
                        if KIND_OF[each["topic"]] != kind or (
                            what == "changes" and subject not in wrote
                        ):
                            continue
                        if each["topic"] in ("picture", "background", "bio"):
                            about = {"title": whom.get(subject) or "", "artist": ""}
                        else:
                            its = named.get(subject) or {}
                            title = str(its.get("title") or subject.rsplit("/", 1)[-1])
                            about = {"title": title, "artist": str(its.get("artist") or "")}
                        entries[what].append(
                            {
                                **each,
                                **about,
                                "id": f"{each['topic']}:{subject}",
                                "kind": kind,
                                "stands": any(
                                    self.stands(library, each["topic"], j, subject)
                                    for j in (jobs if what == "changes" else jobs[1:])
                                ),
                            }
                        )
            units, state = job["units"], job["state"]
            topics = [t for t, k in KIND_OF.items() if k == kind]
            same = sum(int(one["same"].get(t) or 0) for one in came.values() for t in topics)
            done = int(units["done"]) + int(units["failed"])
            going = "waiting" if state == "queued" and not done else "going"
            kinds.append(
                {
                    "kind": kind,
                    "state": going
                    if state in LIVE
                    else "stopped"
                    if state == "cancelled"
                    else "done",
                    "done": done,
                    "total": int(units["total"]),
                    "new": sum(int(e["n"]) for e in entries["changes"]),
                    "same": same,
                    "kept": sum(int(e["n"]) for e in entries["kept"]),
                    "failed": why,
                }
            )
            changes += entries["changes"]
            kept += entries["kept"]
        states = {k["state"] for k in kinds}
        return {
            "group": group,
            "state": "going"
            if states & {"going", "waiting"}
            else "stopped"
            if "stopped" in states
            else "done",
            "mine": said["mine"],
            "of": said["of"],
            "name": said["name"],
            "done": sum(k["done"] for k in kinds),
            "total": sum(k["total"] for k in kinds),
            "kinds": kinds,
            "changes": [self._sent(e) for e in changes[:MOST]],
            "kept": [self._sent(e) for e in kept[:MOST]],
            "more": max(0, len(changes) - MOST) + max(0, len(kept) - MOST),
        }

    def _sent(self, entry: Mapping[str, Any]) -> dict[str, Any]:
        at = "/api/refresh/pictures/"
        pictures = {k: at + entry[k] if entry[k] else None for k in ("before", "after")}
        return {k: v for k, v in {**entry, **pictures}.items() if k != "topic"}

    def _ended(self, job: int) -> tuple[set[str], list[dict[str, Any]]]:
        """The albums or artists of a job that were written, or kept in the curator; and why
        others weren't."""
        wrote: set[str] = set()
        why: dict[str, int] = {}
        for unit in self.apply.jobs.results(job):
            result = unit["result"] if isinstance(unit["result"], dict) else {}
            state = result.get("state")
            if unit["state"] == "done" and state in (*WROTE, "kept"):
                wrote.add(str(unit["subject"]))
            elif unit["state"] == "done" and state not in WITHOUT and result.get("reason"):
                reason = str(result["reason"])
                why[reason] = why.get(reason, 0) + 1
        for reason, n, _ in self.apply.jobs.failed_for(job):
            why[reason] = why.get(reason, 0) + n
        ranked = sorted(why.items(), key=lambda one: (-one[1], one[0]))
        return wrote, [{"why": reason, "n": n} for reason, n in ranked]


REFRESH_KEY = web.AppKey("refresh", RefreshService)


def _library(request: web.Request) -> dict[str, Any] | None:
    service = request.app[REFRESH_KEY]
    return service.matches.libraries.found(int(request.match_info["id"]))


ASKED: dict[str, type] = {"of": str, "folders": list, "artist": str}
OF = ("all", "some", "album", "artist")
NOTHING = "none of that is in Library now, so there is nothing to refresh. Reload the page."


async def plan(request: web.Request) -> web.Response:
    """What a refresh of these would ask, before it starts."""
    body = await read_json(request, ASKED, optional=("folders", "artist"))
    library = _library(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if body["of"] not in OF:
        return refuse("of", UNEXPECTED, 422)
    service = request.app[REFRESH_KEY]

    def work() -> list[Any] | None:
        found = service.of(library, body)
        return service.plan(library, found[0], found[1]) if found else None

    kinds = await asyncio.to_thread(work)
    return refuse("nothing", NOTHING, 409) if kinds is None else web.json_response({"kinds": kinds})


async def start(request: web.Request) -> web.Response:
    body = await read_json(
        request, {**ASKED, "kinds": list, "mine": bool}, optional=("folders", "artist")
    )
    library = _library(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if body["of"] not in OF or not body["kinds"] or not set(body["kinds"]) <= set(KINDS):
        return refuse("of", UNEXPECTED, 422)
    service = request.app[REFRESH_KEY]
    found = await asyncio.to_thread(service.of, library, body)
    if found is None:
        return refuse("nothing", NOTHING, 409)
    folders, whom, name = found
    off = {k["kind"] for k in service.plan(library, folders, whom) if k["off"]}
    kinds = [k for k in KINDS if k in body["kinds"] and k not in off]
    group = secrets.token_hex(6)
    jobs = service.start(library, folders, whom, kinds, group, body["mine"])
    if not jobs:
        return refuse("nothing", NOTHING, 409)
    said = {"of": body["of"], "name": name, "mine": body["mine"], "kinds": kinds, "jobs": [jobs]}
    service.store.keep_run(group, int(library["id"]), said)
    log.info("Refresh of %s: jobs %s", body["of"], sorted(set(jobs.values())))
    request.app[SCHEDULER_KEY].poke()
    return web.json_response({"group": group}, status=202)


def _run(request: web.Request) -> tuple[str, dict[str, Any]] | None:
    """The refresh named in the address, of the library named there."""
    group = request.match_info["group"]
    if not _GROUP.match(group):
        return None
    found = request.app[REFRESH_KEY].store.run(group)
    if found is None or found[0] != int(request.match_info["id"]):
        return None
    return group, found[1]


async def show(request: web.Request) -> web.Response:
    run = _run(request)
    if run is None:
        return refuse("gone", GONE, 404)
    shown = await asyncio.to_thread(request.app[REFRESH_KEY].shown, run[0])
    return web.json_response(shown)


async def last(request: web.Request) -> web.Response:
    """The library's latest refresh, for the chip that opens it again."""
    if _library(request) is None:
        return refuse("not found", NO_LIBRARY, 404)
    group = request.app[REFRESH_KEY].store.last(int(request.match_info["id"]))
    return web.json_response({"group": group})


def _entry(said: str) -> tuple[str, str] | None:
    topic, cut, subject = said.partition(":")
    return (topic, subject) if cut and topic in KIND_OF else None


async def _undone(
    request: web.Request, library: int, topic: str, job: int, subject: str
) -> web.Response | None:
    """One change of a job put back, or why it can't be; None where it was asked for."""
    service = request.app[REFRESH_KEY]
    of = service.apply.jobs.get(job)
    if of is None:
        return refuse("gone", GONE, 409)
    if of["state"] in LIVE:
        return refuse("running", GOING, 409)
    if topic in ("picture", "background", "bio"):
        made = artists.refresh_undone(service.artists, library, subject, job, [topic])
        if made is None:
            return refuse("nothing", STALE, 409)
        request.app[SCHEDULER_KEY].poke()
        return None
    answer = await put_back(request, of, subject)
    return answer if answer.status != 202 else None


async def undo(request: web.Request) -> web.Response:
    """One change of a refresh undone (id), or every one that stands."""
    body = await read_json(request, {"id": str}, optional=("id",))
    run = _run(request)
    if run is None:
        return refuse("gone", GONE, 404)
    service, library = request.app[REFRESH_KEY], int(request.match_info["id"])
    said = run[1]
    if body.get("id") is not None:
        entry = _entry(body["id"])
        if entry is None:
            return refuse("id", UNEXPECTED, 422)
        topic, subject = entry
        for job in reversed(service._jobs(said, KIND_OF[topic])):
            if service.stands(library, topic, job, subject):
                refused = await _undone(request, library, topic, job, subject)
                return refused or web.json_response({}, status=202)
        return refuse("nothing", STALE, 409)
    every = {j for jobs in said["jobs"] for j in jobs.values()}
    if any(service.apply.jobs.state(j) in LIVE for j in every):
        return refuse("running", GOING, 409)
    asked, why = 0, None
    # What was used last goes back first.
    for jobs in reversed(said["jobs"]):
        for kind in [k for k in KINDS if k in jobs and k not in OF_ARTISTS]:
            of = service.apply.jobs.get(jobs[kind])
            if of is None or not service.apply.undo.folders(jobs[kind]):
                continue
            answer = await put_back(request, of)
            asked, why = asked + (answer.status == 202), why or answer
        whom = [k for k in OF_ARTISTS if k in jobs]
        for subject in service.store.of(jobs[whom[0]]) if whom else ():
            topics = [
                t
                for k in whom
                for t in OF_ARTISTS[k]
                if service.stands(library, t, jobs[whom[0]], subject)
            ]
            job = jobs[whom[0]] if whom else 0
            made = topics and artists.refresh_undone(service.artists, library, subject, job, topics)
            asked += bool(made)
    request.app[SCHEDULER_KEY].poke()
    if not asked:
        return why or refuse("nothing", STALE, 409)
    return web.json_response({}, status=202)


async def use(request: web.Request) -> web.Response:
    """What the sources have taken in place of what the user chose, or once more though it was
    undone: looked up again for that album or artist alone."""
    body = await read_json(request, {"id": str})
    run, library = _run(request), _library(request)
    if run is None or library is None:
        return refuse("gone", GONE, 404)
    entry = _entry(body["id"])
    if entry is None:
        return refuse("id", UNEXPECTED, 422)
    service, (group, said) = request.app[REFRESH_KEY], run
    topic, subject = entry
    kind = KIND_OF[topic]
    if kind in OF_ARTISTS:
        every = await asyncio.to_thread(service.artists.listed, library)
        whom = [a for a in every if a["mbid"] == subject]
        jobs = service.start(library, [], whom, [kind], group, True)
    else:
        jobs = service.start(library, service.albums(library, [subject]), [], [kind], group, True)
    if not jobs:
        return refuse("nothing", NOTHING, 409)
    service.store.keep_run(group, int(library["id"]), {**said, "jobs": [*said["jobs"], jobs]})
    request.app[SCHEDULER_KEY].poke()
    return web.json_response({}, status=202)


async def stop(request: web.Request) -> web.Response:
    """No album or artist is begun any more; what was written stays."""
    await read_json(request, {})
    run = _run(request)
    if run is None:
        return refuse("gone", GONE, 404)
    scheduler = request.app[SCHEDULER_KEY]
    for job in {j for jobs in run[1]["jobs"] for j in jobs.values()}:
        if scheduler.jobs.state(job) in LIVE:
            await scheduler.change(job, "cancel")
    return web.json_response({})


async def picture(request: web.Request) -> web.StreamResponse:
    name = request.match_info["name"]
    path = Path(request.app[REFRESH_KEY].store.pictures) / name
    if not path.is_file():
        return refuse("gone", GONE, 404)
    # Named by what it shows: it never changes.
    headers = {"Cache-Control": "private, max-age=31536000, immutable"}
    return web.FileResponse(path, headers=headers)


def service_of(app: web.Application, store: fresh.Store) -> RefreshService:
    return RefreshService(
        app[APPLY_KEY],
        app[MATCH_KEY],
        app[artists.ARTISTS_KEY],
        app[LYRICS_KEY],
        app[SOUND_KEY],
        store,
    )


def add_routes(app: web.Application) -> None:
    at = r"/api/libraries/{id:\d+}/refresh"
    app.router.add_post(f"{at}/plan", plan)
    app.router.add_post(at, start)
    app.router.add_get(at, last)
    app.router.add_get(at + "/{group}", show)
    app.router.add_post(at + "/{group}/undo", undo)
    app.router.add_post(at + "/{group}/use", use)
    app.router.add_post(at + "/{group}/stop", stop)
    app.router.add_get(r"/api/refresh/pictures/{name:[0-9a-f]{64}\.jpg}", picture)
