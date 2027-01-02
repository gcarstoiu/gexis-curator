# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh, as the screens ask for it (decision 0131): which jobs it is, what they came to put
together, and each change undone, or taken though the user's own had stayed. The jobs are
Library's own actions, told to look afresh (fresh.py)."""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

from aiohttp import web

from . import artists, fresh, one_go
from .alone import Said
from .alone import alone as contained
from .apply import APPLY_KEY, ApplyService, put_back
from .artists import UNREAD, ArtistService
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .counting import COULDNT_SAYS as COULDNT
from .jobs import SCHEDULER_KEY, WITHOUT
from .limits import INTERVALS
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
# How many changes of each kind are listed, and how many of the user's own that stayed: fewer
# while it goes on, as it is read every two seconds.
MOST, WHILE = 300, 40
# How many albums each thing a run says of covers lists by name.
NAMED = 50
ARTISTS = ("picture", "background", "bio")
LIVE = ("queued", "running", "paused")
WROTE = ("applied", "written")
GOING = "it is still being refreshed. Undo it once that is done."
GONE = "what that refresh came to isn’t kept any more."
STALE = "that isn’t as the refresh left it any more, so there is nothing to undo."
_GROUP = re.compile(r"^[0-9a-f]{12}$")


class Entry(NamedTuple):
    """What the screen names one thing a refresh came to by: a change, or what stayed as the
    user's own (kept). An album can have both."""

    topic: str
    subject: str
    kept: bool

    @property
    def id(self) -> str:
        return f"{'kept' if self.kept else 'new'}:{self.topic}:{self.subject}"

    @classmethod
    def read(cls, said: str) -> Entry | None:
        what, _, rest = said.partition(":")
        topic, cut, subject = rest.partition(":")
        known = what in ("kept", "new") and cut and topic in KIND_OF
        return cls(topic, subject, what == "kept") if known else None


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
        return [
            a
            for a in every
            if a["mbid"] and not a.get("error") and chosen.intersection(a["albums"])
        ]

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
            if one.get("error"):
                raise Said(UNREAD)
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
            ("lyrics", tracks, "track", INTERVALS["lrclib.net"], ["LRCLIB"], lyrics),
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
        topics: Sequence[str] = (),
    ) -> dict[str, int]:
        """The jobs that look for these, by the kind; topics: those of an artist, else all."""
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
            topics = topics or [t for k in asked for t in OF_ARTISTS[k]]
            job = self.apply.jobs.add(
                f"{number}:artists",
                "artists",
                [str(a["mbid"]) for a in whom],
                {
                    "library": number,
                    "names": {a["mbid"]: a["name"] for a in whom},
                    "refresh": {**told, "topics": list(topics)},
                },
            )
            out |= dict.fromkeys(asked, job)
        return out

    # What it came to -----------------------------------------------------------------------

    def _written(self, job: int) -> _Written:
        jobs = self.apply.jobs
        wrote, why = self._ended(job)
        return _Written(wrote, why, set(self.apply.undo.folders(job)), jobs.taken_back(job))

    def stands(
        self, library: int, topic: str, job: int, subject: str, of: _Written | None = None
    ) -> tuple[bool, bool]:
        """Whether what a job wrote for an album or an artist is what is there now, and whether
        that can be undone still: not once the undo records were cleared."""
        if topic in ARTISTS:
            there = artists.refresh_stands(self.artists, library, subject, job, topic)
            return there, there
        of = of or self._written(job)
        can = subject in of.can
        return can or (subject in of.wrote and subject not in of.back), can

    def jobs_of(self, said: Mapping[str, Any], entry: Entry) -> list[tuple[int, str]]:
        """The jobs that wrote what an entry is, each with the album's folder then, or the
        artist: the refresh's own for a change, then each that took it since (use)."""
        own = said["jobs"].get(KIND_OF[entry.topic])
        first = [(int(own), entry.subject)] if own is not None and not entry.kept else []
        used = [(int(u["job"]), str(u["subject"])) for u in said["uses"] if u["id"] == entry.id]
        return [*first, *used]

    def shown(self, group: str, under_way: Collection[int] = ()) -> dict[str, Any] | None:
        """A refresh put together from its jobs. under_way: the jobs with a unit at work, which a
        stopped one still has for a while."""
        found = self.store.run(group)
        if found is None:
            return None
        library, said = found
        named, since = self.matches.libraries.named(library), dict[str, str]()
        kinds: list[dict[str, Any]] = []
        lists: dict[bool, list[dict[str, Any]]] = {False: [], True: []}
        more = standing = 0
        written: dict[int, _Written] = {}
        jobs = {k: self.apply.jobs.get(int(j)) for k, j in said["jobs"].items()}
        going = any(
            job is not None and (job["state"] in LIVE or job["id"] in under_way)
            for job in jobs.values()
        )

        def one_kind(kind: str) -> None:
            nonlocal more, standing, since
            if (job := jobs.get(kind)) is None:
                return
            came, whom = self.store.of(job["id"]), job["params"].get("names") or {}
            if job["id"] not in written:
                written[job["id"]] = self._written(job["id"])
            of = written[job["id"]]
            if kind not in OF_ARTISTS and not since and any(f not in named for f in came):
                since = self.apply.jobs.renamed_since(library, job["id"])
            counts = {False: 0, True: 0}
            each: dict[bool, list[dict[str, Any]]] = {False: [], True: []}
            for subject, one in came.items():
                about = self._called(kind, subject, whom, named, since)
                for kept in (False, True):
                    for entry in one["kept" if kept else "changes"]:
                        if KIND_OF[entry["topic"]] != kind or not (kept or subject in of.wrote):
                            continue
                        id_ = Entry(entry["topic"], subject, kept)
                        of_it = self.jobs_of(said, id_)
                        for n, _at in of_it:
                            if n not in written:
                                written[n] = self._written(n)
                        states = [
                            self.stands(library, id_.topic, n, at, written[n]) for n, at in of_it
                        ]
                        there = {"stands": any(s for s, _ in states)}
                        there["can"] = any(c for _, c in states)
                        standing += there["can"]
                        # What the user's own gave way to, taken since (Use this instead), is
                        # a change like any other while it stands: new, not kept.
                        side = kept and not (
                            there["stands"] and any(u["id"] == id_.id for u in said["uses"])
                        )
                        counts[side] += int(entry["n"])
                        each[side].append({**entry, **about, "id": id_.id, "kind": kind, **there})
            most = WHILE if going else MOST
            for kept, entries in each.items():
                lists[kept] += entries[:most]
                more += len(entries[most:])
            topics = [t for t, k in KIND_OF.items() if k == kind]
            units, state = job["units"], job["state"]
            spoken = self._said(job["id"], named, since) if kind == "covers" else []
            done = int(units["done"]) + int(units["failed"])
            if state in LIVE or job["id"] in under_way:
                now = "waiting" if state == "queued" and not done else "going"
            else:
                now = "stopped" if state == "cancelled" else "done"
            kinds.append(
                {
                    **{"kind": kind, "state": now, "done": done, "total": int(units["total"])},
                    "new": counts[False],
                    "same": sum(int(o["same"].get(t) or 0) for o in came.values() for t in topics),
                    "larger": sum(
                        int((o.get("larger") or {}).get(t) or 0)
                        for o in came.values()
                        for t in topics
                    ),
                    "kept": counts[True],
                    "failed": of.why,
                    # What it found no cover for, or found one it couldn't use, or couldn't ask.
                    "said": spoken,
                }
            )

        def unread_kind(kind: str) -> Callable[[Exception], None]:
            """A kind whose result can't be shown says so, and the others are shown."""

            def stand(_: Exception) -> None:
                kinds.append(
                    {
                        "kind": kind,
                        "state": "done",
                        "done": 0,
                        "total": 0,
                        "new": 0,
                        "same": 0,
                        "larger": 0,
                        "kept": 0,
                        "failed": [{"why": COULDNT, "n": 1}],
                        "said": [],
                    }
                )

            return stand

        for kind in said["kinds"]:
            contained(
                partial(one_kind, kind),
                unread_kind(kind),
                log,
                "What a refresh did couldn't be shown",
                group,
                kind,
            )

        stopped = any(k["state"] == "stopped" for k in kinds)
        return {
            "group": group,
            "state": "going" if going else "stopped" if stopped else "done",
            **{k: said[k] for k in ("mine", "of", "name")},
            "done": sum(k["done"] for k in kinds),
            "total": sum(k["total"] for k in kinds),
            "kinds": kinds,
            "changes": [_sent(e) for e in lists[False]],
            "kept": [_sent(e) for e in lists[True]],
            "more": more,
            # How many can be undone, listed or not.
            "standing": standing,
        }

    def _said(
        self, job: int, named: Mapping[str, Mapping[str, Any]], since: Mapping[str, str]
    ) -> list[dict[str, Any]]:
        """What a covers job says of the albums it wrote nothing for, apart from those whose cover
        is as good as the sources': that none was found, that one was and fails the rules (its
        reason, for each album), or that a service couldn't be asked, with what helps; each with
        its albums, and whether they have a cover of their own, which stays (has)."""
        groups: dict[tuple[str, str, bool], list[str]] = {}
        for unit in self.apply.jobs.results(job):
            result = unit["result"] if isinstance(unit["result"], dict) else {}
            says = result.get("says") or {}
            state, why = str(says.get("state") or ""), str(says.get("why") or "")
            if unit["state"] == "done" and not says and result.get("state") == "nothing":
                # Found, and not written (apply): it says why.
                state, why = "unused", str(result.get("reason") or "")
            has = bool(says.get("has"))
            if state not in ("none", "unused", "away"):
                continue
            if state == "unused":
                why = why.removeprefix("Found, and not used: ").removesuffix(".")
            groups.setdefault((state, why, has), []).append(str(unit["subject"]))
        out = []
        for (state, why, has), subjects in sorted(
            groups.items(), key=lambda g: (g[0][2], g[0][0], -len(g[1]))
        ):
            albums = []
            for folder in subjects[:NAMED]:
                at = _now(folder, named, since)
                its = named.get(at) or {}
                title = str(its.get("title") or folder.rsplit("/", 1)[-1])
                albums.append(
                    {"folder": at, "title": title, "artist": str(its.get("artist") or "")}
                )
            out.append(
                {
                    "state": state,
                    "why": why,
                    "has": has,
                    "n": len(subjects),
                    "albums": albums,
                    "folders": [_now(f, named, since) for f in subjects],
                }
            )
        return out

    def _called(
        self,
        kind: str,
        subject: str,
        whom: Mapping[str, str],
        named: Mapping[str, Mapping[str, Any]],
        since: Mapping[str, str],
    ) -> dict[str, str]:
        if kind in OF_ARTISTS:
            return {"title": whom.get(subject) or "", "artist": ""}
        its = named.get(_now(subject, named, since)) or {}
        title = str(its.get("title") or subject.rsplit("/", 1)[-1])
        return {"title": title, "artist": str(its.get("artist") or "")}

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
            elif (
                unit["state"] == "done"
                and state not in WITHOUT
                and result.get("reason")
                and not result.get("says")
            ):
                reason = str(result["reason"])
                why[reason] = why.get(reason, 0) + 1
        for reason, n, _ in self.apply.jobs.failed_for(job):
            why[reason] = why.get(reason, 0) + n
        ranked = sorted(why.items(), key=lambda one: (-one[1], one[0]))
        return wrote, [{"why": reason, "n": n} for reason, n in ranked]


class _Written(NamedTuple):
    """What a job came to: the albums or artists it wrote, and why it didn't others; those whose
    undo records are there, and those put back since."""

    wrote: set[str]
    why: list[dict[str, Any]]
    can: set[str]
    back: set[str]


def _now(folder: str, named: Mapping[str, Any], since: Mapping[str, str]) -> str:
    """The folder an album has now, whose refresh knew it by this one."""
    seen = set()
    while folder not in named and folder in since and folder not in seen:
        seen.add(folder)
        folder = since[folder]
    return folder


def _sent(entry: Mapping[str, Any]) -> dict[str, Any]:
    at = "/api/refresh/pictures/"
    pictures = {k: at + entry[k] if entry[k] else None for k in ("before", "after")}
    return {k: v for k, v in {**entry, **pictures}.items() if k != "topic"}


REFRESH_KEY = web.AppKey("refresh", RefreshService)


def _library(request: web.Request) -> dict[str, Any] | None:
    """The library asked about: not a folder its music comes from, whose albums would be written
    into it once more."""
    found = request.app[REFRESH_KEY].matches.libraries.found(int(request.match_info["id"]))
    return None if found is None or found.get("source_for") else found


ASKED: dict[str, type] = {"of": str, "folders": list, "artist": str}
OF = ("all", "some", "album", "artist")
NOTHING = "none of that is in Library now, so there is nothing to refresh. Reload the page."


def _asks(body: Mapping[str, Any]) -> bool:
    return body["of"] in OF and all(isinstance(f, str) for f in body.get("folders") or [])


async def plan(request: web.Request) -> web.Response:
    """What a refresh of these would ask, before it starts."""
    body = await read_json(request, ASKED, optional=("folders", "artist"))
    library = _library(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if not _asks(body):
        return refuse("of", UNEXPECTED, 422)
    service = request.app[REFRESH_KEY]

    def work() -> list[Any] | None:
        found = service.of(library, body)
        return service.plan(library, found[0], found[1]) if found else None

    try:
        kinds = await asyncio.to_thread(work)
    except Said as why:
        return refuse("unread", str(why), 409)
    return refuse("nothing", NOTHING, 409) if kinds is None else web.json_response({"kinds": kinds})


async def start(request: web.Request) -> web.Response:
    body = await read_json(
        request, {**ASKED, "kinds": list, "mine": bool}, optional=("folders", "artist")
    )
    library = _library(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if not _asks(body) or not body["kinds"] or any(k not in KINDS for k in body["kinds"]):
        return refuse("of", UNEXPECTED, 422)
    service = request.app[REFRESH_KEY]
    try:
        found = await asyncio.to_thread(service.of, library, body)
    except Said as why:
        return refuse("unread", str(why), 409)
    if found is None:
        return refuse("nothing", NOTHING, 409)
    folders, whom, name = found
    off = {k["kind"] for k in service.plan(library, folders, whom) if k["off"]}
    kinds = [k for k in KINDS if k in body["kinds"] and k not in off]
    group = secrets.token_hex(6)
    jobs = service.start(library, folders, whom, kinds, group, body["mine"])
    if not jobs:
        return refuse("nothing", NOTHING, 409)
    said = {"of": body["of"], "name": name, "mine": body["mine"], "kinds": kinds}
    said |= {"jobs": jobs, "uses": []}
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
    under_way = set(request.app[SCHEDULER_KEY].under_way)
    shown = await asyncio.to_thread(request.app[REFRESH_KEY].shown, run[0], under_way)
    return web.json_response(shown)


async def last(request: web.Request) -> web.Response:
    """The library's latest refresh, for the chip that opens it again."""
    if _library(request) is None:
        return refuse("not found", NO_LIBRARY, 404)
    group = request.app[REFRESH_KEY].store.last(int(request.match_info["id"]))
    return web.json_response({"group": group})


def _at_work(request: web.Request, job: int) -> bool:
    scheduler = request.app[SCHEDULER_KEY]
    return scheduler.jobs.state(job) in LIVE or job in scheduler.under_way


async def _undone(
    request: web.Request, library: int, job: int, subject: str, topics: Sequence[str]
) -> web.Response | None:
    """What a job wrote for an album or an artist put back, or why it can't be; None where it was
    asked for."""
    service = request.app[REFRESH_KEY]
    if topics[0] in ARTISTS:
        if artists.refresh_undone(service.artists, library, subject, job, topics) is None:
            return refuse("nothing", STALE, 409)
        return None
    of = service.apply.jobs.get(job)
    if of is None:
        return refuse("gone", GONE, 409)
    answer = await put_back(request, of, subject)
    return answer if answer.status != 202 else None


async def undo(request: web.Request) -> web.Response:
    """One change of a refresh undone (id), or every one that stands."""
    body = await read_json(request, {"id": str}, optional=("id",))
    run = _run(request)
    if run is None:
        return refuse("gone", GONE, 404)
    service, library = request.app[REFRESH_KEY], int(request.match_info["id"])
    said, scheduler = run[1], request.app[SCHEDULER_KEY]
    if body.get("id") is not None:
        entry = Entry.read(body["id"])
        if entry is None:
            return refuse("id", UNEXPECTED, 422)
        for job, subject in reversed(service.jobs_of(said, entry)):
            if _at_work(request, job):
                return refuse("running", GOING, 409)
            if service.stands(library, entry.topic, job, subject)[1]:
                refused = await _undone(request, library, job, subject, [entry.topic])
                scheduler.poke()
                return refused or web.json_response({}, status=202)
        return refuse("nothing", STALE, 409)
    used = [(int(u["job"]), str(u["subject"]), Entry.read(u["id"])) for u in said["uses"]]
    if any(_at_work(request, j) for j in {*said["jobs"].values(), *(u[0] for u in used)}):
        return refuse("running", GOING, 409)
    asked, why = 0, None
    # What was used last goes back first.
    for job, subject, entry in reversed(used):
        if entry and service.stands(library, entry.topic, job, subject)[1]:
            refused = await _undone(request, library, job, subject, [entry.topic])
            asked, why = asked + (refused is None), why or refused
    for kind, job in said["jobs"].items():
        if kind in OF_ARTISTS or not service.apply.undo.folders(job):
            continue
        of = service.apply.jobs.get(job)
        answer = await put_back(request, of) if of else None
        if answer is not None:
            asked, why = asked + (answer.status == 202), why or answer

    # The artists in one go, in a thread: one job for all that go back the same way.
    def artists_back() -> list[int]:
        every = []
        for job in {said["jobs"][k] for k in OF_ARTISTS if k in said["jobs"]}:
            for subject in service.store.of(job):
                topics = [t for t in ARTISTS if service.stands(library, t, job, subject)[1]]
                if topics:
                    every.append((subject, job, topics))
        return artists.refresh_undone_all(service.artists, library, every)

    asked += len(await asyncio.to_thread(artists_back))
    scheduler.poke()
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
    entry = Entry.read(body["id"])
    if entry is None:
        return refuse("id", UNEXPECTED, 422)
    service, (group, said) = request.app[REFRESH_KEY], run
    kind, number = KIND_OF[entry.topic], int(library["id"])
    # What the user chose gives way where that is what is asked for; not beside a change.
    mine = entry.kept or bool(said["mine"])

    def of() -> tuple[list[str], list[dict[str, Any]]]:
        if kind in OF_ARTISTS:
            every = service.artists.listed(library)
            return [], [a for a in every if a["mbid"] == entry.subject]
        named = service.matches.libraries.named(number)
        since = service.apply.jobs.renamed_since(number, said["jobs"].get(kind) or 0)
        return service.albums(library, [_now(entry.subject, named, since)]), []

    folders, whom = await asyncio.to_thread(of)
    # Read again: another may have been used meanwhile. In one go from here on.
    run = _run(request)
    if run is None:
        return refuse("gone", GONE, 404)
    said = run[1]
    topics = [entry.topic] if kind in OF_ARTISTS else []
    jobs = service.start(library, folders, whom, [kind], group, mine, topics)
    if not jobs:
        return refuse("nothing", NOTHING, 409)
    subject = folders[0] if folders else entry.subject
    uses = [*said["uses"], {"id": entry.id, "job": jobs[kind], "subject": subject}]
    service.store.keep_run(group, number, {**said, "uses": uses})
    request.app[SCHEDULER_KEY].poke()
    return web.json_response({}, status=202)


async def ask_again(request: web.Request) -> web.Response:
    """The albums a covers job couldn't ask a service about, asked once more: a refresh of
    those alone, the same kinds as that of the run."""
    await read_json(request, {})
    run, library = _run(request), _library(request)
    if run is None or library is None:
        return refuse("gone", GONE, 404)
    service, (_, said) = request.app[REFRESH_KEY], run
    job = said["jobs"].get("covers")
    if job is None:
        return refuse("nothing", NOTHING, 409)

    def away() -> list[str]:
        named = service.matches.libraries.named(int(library["id"]))
        since = service.apply.jobs.renamed_since(int(library["id"]), int(job))
        found = []
        for unit in service.apply.jobs.results(int(job)):
            result = unit["result"] if isinstance(unit["result"], dict) else {}
            if (result.get("says") or {}).get("state") == "away":
                found.append(_now(str(unit["subject"]), named, since))
        return found

    folders = await asyncio.to_thread(away)
    albums = await asyncio.to_thread(service.albums, library, folders)
    if not albums:
        return refuse("nothing", NOTHING, 409)
    group = secrets.token_hex(6)
    jobs = service.start(library, albums, [], ["covers"], group, bool(said["mine"]))
    if not jobs:
        return refuse("nothing", NOTHING, 409)
    name = f"{len(albums):,} albums" if len(albums) > 1 else "the album"
    kept = {
        "of": "some",
        "name": name,
        "mine": said["mine"],
        "kinds": ["covers"],
        "jobs": jobs,
        "uses": [],
    }
    service.store.keep_run(group, int(library["id"]), kept)
    request.app[SCHEDULER_KEY].poke()
    return web.json_response({"group": group}, status=202)


async def stop(request: web.Request) -> web.Response:
    """No album or artist is begun any more; what was written stays."""
    await read_json(request, {})
    run = _run(request)
    if run is None:
        return refuse("gone", GONE, 404)
    scheduler = request.app[SCHEDULER_KEY]
    for job in {*run[1]["jobs"].values(), *(int(u["job"]) for u in run[1]["uses"])}:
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
    app.router.add_post(at + "/{group}/again", ask_again)
    app.router.add_get(r"/api/refresh/pictures/{name:[0-9a-f]{64}\.jpg}", picture)
