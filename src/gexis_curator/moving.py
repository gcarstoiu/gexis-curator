# SPDX-License-Identifier: GPL-3.0-or-later
"""A library whose music comes from another folder (decision 0092), moved or copied into its
own. The other folder is a library of its own, kept for that one (source_for), as a watched
folder's is: its folders are identified there, and an album lands in the library, by the
library's names, when its release is used or when the user has the identified ones moved.
From then on it is the library's, and every action works on it there."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from aiohttp import web

from . import counting
from .alone import alone
from .answers import worked_out
from .apply import written_all
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .damage import COPY, DamageService
from .editing import taken_up
from .jobs import SCHEDULER_KEY, Jobs
from .library import SERVICE_KEY, Libraries, LibraryService, chosen_destination, queue_check
from .piles import rows_of
from .players import BUSY, PLAYERS_KEY
from .proposals import UNDER_WAY, MatchService, Standing, paths_of

log = logging.getLogger(__name__)

# States in which an album is being worked on, and can't be moved.
# What a source's album says that goes into a library that has its release in another folder.
THERE = "In your library already, in {}"
_BUSY = ("working", "editing", "applying")
# Jobs that only read, which a change of what happens to the files needn't wait for.
_READS = ("scan", "report")


@dataclass(frozen=True)
class Held:
    """What is still in the folder a library's music comes from: identified and ready to go,
    asked for before and why it stayed, being worked on, still to identify; and how many went
    as copies, with the music files that didn't go with theirs."""

    ready: list[str]
    stayed: dict[str, str]
    working: int
    identify: int
    copied: int
    behind: list[dict[str, Any]]
    # Of those to identify, the ones sure of their release; and every album not written.
    sure: int
    stuck: int
    # What went with the albums copied or moved, by kind (decision 0104).
    carried: dict[str, float]
    # Damaged: set aside, and waiting for the user's choice (decision 0127).
    aside: int
    waits: int
    # Those that stayed and are to do no longer, such as a copy of what is there: they go only
    # when asked for by name.
    left: list[str]
    # Those listed as ready that stay where they are, as the library has their release.
    there: list[str] = field(default_factory=list)


def rows_here(found: Mapping[str, Any]) -> int | None:
    """How many rows Identify has to do of a folder of loose tracks; None for any other."""
    loose = found["detail"].get("loose")
    if not loose or found["state"] not in ("review", "applying"):
        return None
    return rows_of(loose)


@dataclass
class MovingService:
    libraries: Libraries
    jobs: Jobs
    matches: MatchService
    damage: DamageService
    _held: dict[int, tuple[Standing, Held]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def held(self, source: Mapping[str, Any]) -> Held:
        """What a source holds, worked out again once what its albums count as has changed
        (MatchService.standing), by whoever asks first: the others wait for that."""
        number = int(source["id"])
        stand = self.matches.standing(number)
        kept = self._held.get(number)
        if kept is None or kept[0] is not stand:
            with self._lock:
                kept = self._held.get(number)
                if kept is None or kept[0] is not stand:
                    kept = (stand, self._counted(number, stand))
                    self._held[number] = kept
        return kept[1]

    def _counted(self, source: int, stand: Standing) -> Held:
        """The albums of the source by what each counts as (counting.stand), the same that
        Identify's rows say; with the folders to go, those that stayed and why."""
        ground, count = stand.ground, stand.count
        briefs = ground.briefs
        elsewhere, summaries = _pulled(briefs.values()), self.libraries.named(source)
        later = self.matches.after_copy(source, briefs.values())
        ready: list[str] = []
        stayed: dict[str, str] = {}
        left: list[str] = []
        behind: list[dict[str, Any]] = []
        copied = busy = 0
        there: list[str] = []

        def counted(folder: str, verdict: Mapping[str, Any]) -> None:
            nonlocal copied, busy
            if counting.held(verdict):
                return
            kind = counting.stand(verdict)
            if kind == "done" and verdict["copied"] and not verdict["copy_waits"]:
                copied += 1
                behind.extend(self._behind(source, briefs[folder], elsewhere, summaries, later))
            elif verdict["copied"] and not verdict["copy_waits"] and later.get(folder):
                # Looked at again with what came after the copy in it: it is still that copy's.
                behind.extend(
                    _left(folder, name, "after", briefs[folder]) for name in later[folder]
                )
            elif kind == "ready":
                if verdict["in_library"]:
                    # Listed as ready, and said so when it is asked for: it stays where it is.
                    stayed[folder] = THERE.format(verdict["in_library"])
                    there.append(folder)
                else:
                    ready.append(folder)
            elif kind == "stuck" and verdict["place"] == "library":
                stayed[folder] = str(verdict["stuck"]["why"])
            elif kind == "stays" and verdict["place"] == "library":
                left.append(folder)
            busy += kind == "loose" and verdict["state"] in _BUSY

        def unsaid(folder: str) -> Callable[[Exception], None]:
            """An album whose standing can't be told isn't ready, and says so: it stays."""

            def stand(_: Exception) -> None:
                stayed[folder] = counting.COULDNT_SAYS

            return stand

        for folder, verdict in stand.rows.items():
            alone(
                partial(counted, folder, verdict),
                unsaid(folder),
                log,
                "An album's place in the plan couldn't be worked out",
                source,
                folder,
            )

        return Held(
            ready,
            stayed,
            count["way"] + busy,
            count["todo"],
            copied,
            behind,
            count["sure"],
            count["stuck"],
            self.jobs.carried_from(source),
            count["aside"],
            count["decide"],
            left,
            there,
        )

    def _behind(
        self,
        source: int,
        found: Mapping[str, Any],
        elsewhere: set[str],
        named: Mapping[str, Mapping[str, Any]],
        after: Mapping[str, list[str]],
    ) -> list[dict[str, Any]]:
        """The music files of an album that didn't go with its copy and are still there; one
        copied before that was kept says so by what is known of it. after: the music that
        came into its folder after it was copied."""
        folder = str(found["folder"])
        names = found["detail"].get("behind")
        # Music that came into the folder after it was copied is only there as well.
        later = [_left(folder, name, "after", found) for name in after.get(folder, [])]
        if names is None:
            return self.staying(source, folder, found, elsewhere, named, gone=True) + later
        if not names:
            return later
        album = self.libraries.album(source, folder) or {}
        there = {f["name"]: _why(f) for f in album.get("files") or []}
        return [
            _left(folder, name, there[name], found)
            for name in names
            if name in there and _within(folder, name) not in elsewhere
        ] + later

    def staying(
        self,
        source: int,
        folder: str,
        found: Mapping[str, Any] | None,
        elsewhere: set[str],
        named: Mapping[str, Mapping[str, Any]],
        gone: bool = False,
    ) -> list[dict[str, Any]]:
        """The music files of an album that stay when it goes into the library: those that
        can't be read, and those on no track of the release Use wrote (0072), but for any
        that go with the album they are of (0078). gone: it went already. named: the
        folders' summaries, which say where a file can't be read."""
        pieces = self.libraries.discs(source).get(folder) or []
        unread = [
            f"{p.rsplit('/', 1)[-1]}/{name}" if pieces else name
            for p in pieces or [folder]
            if (named.get(p) or {}).get("unreadable")
            for name in self.libraries.unread(source, p)
        ]
        extra: list[str] = []
        strangers: list[str] = []
        if found is not None and (gone or found["detail"].get("tags_only")):
            extra = (found["brief"].get("extra") or []) if found["brief"].get("release") else []
            strangers = (
                (found["brief"].get("strangers") or []) if found["brief"].get("release") else []
            )
        return (
            [_left(folder, name, "unread", found) for name in unread]
            + [
                _left(folder, name, "extra", found)
                for name in extra
                if name not in unread and _within(folder, name) not in elsewhere
            ]
            + [_left(folder, name, "other", found) for name in strangers if name not in unread]
        )

    def can_go_back(self, home: Mapping[str, Any], source: Mapping[str, Any]) -> bool:
        """Whether the library can be the folder its music comes from again: the other was
        made for it, and holds nothing."""
        copied = self.libraries.conn.execute(
            "SELECT 1 FROM proposals WHERE library_id = ?"
            " AND json_extract(detail, '$.copied') IS NOT NULL LIMIT 1",
            (source["id"],),
        ).fetchone()
        return not copied and (
            self.libraries.made_for(home, source) and not self.libraries.folders(int(home["id"]))
        )

    def under_way(self, *numbers: int) -> bool:
        """Whether a job of these libraries works on albums, or waits to: it reads what
        happens to the files as it runs."""
        return any(kind not in _READS for kind in self.unfinished(*numbers))

    def unfinished(self, *numbers: int) -> list[str]:
        """The kinds of these libraries' jobs that run, wait or are paused."""
        mine = {str(n) for n in numbers}
        return [
            str(kind)
            for queue, kind in self.jobs.conn.execute(
                "SELECT library, kind FROM jobs WHERE state IN ('queued', 'running', 'paused')"
            )
            if str(queue).split(":")[0] in mine
        ]


def _within(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder else name


def _pulled(briefs: Iterable[Mapping[str, Any]]) -> set[str]:
    """The files that go with an album from another album's folder (decision 0078)."""
    return {p for b in briefs for p in paths_of({"files": b["brief"].get("pulls") or []})}


def _why(f: Mapping[str, Any]) -> str:
    """Why a file didn't go with its album."""
    if f.get("error"):
        return "unread"
    return "aside" if (f.get("wrong") or {}).get("grade") else "extra"


def _left(folder: str, name: str, why: str, found: Mapping[str, Any] | None) -> dict[str, Any]:
    """A music file that stays, and why: it can't be read ("unread"), is damaged and was set
    aside ("aside"), fits no track of a release ("extra"), is a second copy of a track of it
    ("copy"), is another song than the track it is
    on ("other"), or came after the album was copied ("after")."""
    if why == "extra" and found is not None and name in (found["brief"].get("copies") or {}):
        why = "copy"
    used = (found["brief"].get("chosen") or {}) if found is not None else {}
    title = used.get("title") if why == "extra" else None
    return {"folder": folder, "file": name, "why": why, "of": title}


MOVING_KEY = web.AppKey("moving", MovingService)


def _untaken(_: Exception) -> None:
    """What is left as it was where one library's could not be taken up."""


def adopt(service: LibraryService, matches: MatchService) -> None:
    """As the service starts: a library that built a clean copy (0004) has its copies in the
    library from now on, and its folder as where they come from. No file is touched, and
    albums copied before aren't offered again."""
    libraries = service.libraries

    def take(old: dict[str, Any]) -> None:
        if old["mode"] != "copy" or not old["copy_to"] or old["source_for"]:
            return
        to, into = Path(old["copy_to"]), None
        for other in libraries.all(counts=False):
            home = Path(other["folder"])
            if other["id"] == old["id"] or not (to == home or home in to.parents):
                continue
            into = other
            break
        if into is not None and (into["source_for"] or into["watched_for"]):
            return  # another library's old or watched folder: it stays as it is
        home_id = libraries.bring(
            old["id"], "copy", to, int(into["id"]) if into is not None else None
        )
        _copied_before(matches, old["id"])
        log.info(
            "Library %d now holds the copies made of library %d",
            home_id,
            old["id"],
            extra={"library": home_id},
        )
        home_now = libraries.get(home_id)
        assert home_now is not None
        queue_check(service, home_now, {"load": True} if into is None else None)

    for old in libraries.all(counts=False):
        alone(
            partial(take, old),
            _untaken,
            log,
            "A library's copies couldn't be taken up",
            old["id"],
        )


def _copied_before(matches: MatchService, source: int) -> None:
    """Albums whose copy was written before 0092 say so. One written in place, before the
    library built a copy, wasn't."""
    for brief in matches.proposals.briefs(source):
        job = brief["detail"].get("applied_by")
        if brief["state"] != "applied" or job is None:
            continue
        result = matches.jobs.result(int(job), brief["detail"].get("from") or brief["folder"])
        if result and result.get("mode") not in (None, "copy"):
            continue
        detail = {**brief["detail"], "copied": (result or {}).get("to") or brief["folder"]}
        matches.proposals.set_state(brief["id"], "applied", detail)


def _mount(path: Path) -> str:
    """The mount a folder is on. Two of them can't be renamed between, even on one disk,
    which their device number doesn't tell."""
    try:
        text = Path("/proc/self/mountinfo").read_text(encoding="utf-8")
    except OSError:
        return str(path.stat().st_dev)
    points = {line.split(" ")[4].replace("\\040", " ") for line in text.splitlines()}
    return next((str(p) for p in (path, *path.parents) if str(p) in points), "/")


def _source(request: web.Request) -> tuple[MovingService, dict[str, Any] | None]:
    service = request.app[MOVING_KEY]
    library = service.libraries.get(int(request.match_info["id"]))
    return service, library if library and library["source_for"] else None


async def show_sources(request: web.Request) -> web.Response:
    """The folders a library's music comes from, and what each still holds."""
    service = request.app[MOVING_KEY]
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)

    def found() -> dict[str, Any]:
        def entry(source: dict[str, Any]) -> dict[str, Any]:
            held = service.held(source)
            return {
                "library": source["id"],
                "folder": source["folder"],
                "copy_to": source["copy_to"],
                "mode": source["mode"],
                "there": Path(source["folder"]).is_dir(),
                "ready": len(held.ready) + len(held.there),
                "stayed": len(held.stayed),
                "working": held.working,
                "copied": held.copied,
                "behind": len(held.behind),
                "identify": held.identify,
                "sure": held.sure,
                "stuck": held.stuck,
                "aside": held.aside,
                "waits": held.waits,
                "back": service.can_go_back(library, source),
            }

        def unread(source: dict[str, Any]) -> Callable[[Exception], dict[str, Any]]:
            """The folder is there, and says that what it holds couldn't be worked out."""
            return lambda _: {
                "library": source["id"],
                "folder": source["folder"],
                "copy_to": source["copy_to"],
                "mode": source["mode"],
                "there": False,
                "ready": 0,
                "stayed": 0,
                "working": 0,
                "copied": 0,
                "behind": 0,
                "identify": 0,
                "sure": 0,
                "stuck": 0,
                "aside": 0,
                "waits": 0,
                "back": False,
                "error": counting.COULDNT_SAYS,
            }

        out = [
            alone(
                partial(entry, source),
                unread(source),
                log,
                "A folder music comes from couldn't be worked out",
                source["id"],
            )
            for source in service.libraries.sources(library["id"])
        ]
        counts, changed = service.matches.proposals.counts(library["id"])
        own = {
            "albums": len(service.matches.albums(library["id"])),
            "identify": service.matches.to_identify(library["id"], changed),
            "edited": counts.get("edited", 0),
        }
        return {"sources": out, "own": own}

    return await worked_out(request, found)


async def show_move(request: web.Request) -> web.Response:
    """What moving a source's identified albums would do, for its sheet."""
    service, source = _source(request)
    if source is None:
        return refuse("not found", NO_LIBRARY, 404)

    def plan() -> dict[str, Any]:
        held = service.held(source)
        going = set(held.ready) | set(held.stayed)
        discs = service.libraries.discs(source["id"])
        album_of = {p: album for album, pieces in discs.items() for p in pieces}
        sizes: dict[str, int] = {}
        for folder, size in service.libraries.conn.execute(
            "SELECT folder, SUM(size) FROM files WHERE library_id = ? GROUP BY folder",
            (source["id"],),
        ):
            album = album_of.get(folder, folder)
            sizes[album] = sizes.get(album, 0) + int(size or 0)
        # What waits to be written for them, other than new names, which they get anyway.
        proposals = service.matches.proposals
        waiting = sum(
            1
            for b in proposals.briefs(source["id"])
            if b["state"] == "edited"
            and b["folder"] in going
            and set(written_all((proposals.get(b["id"]) or {}).get("chosen") or {}, False))
            - {"rename"}
        )
        # What stays of them, said before they go (George, rc.27).
        named = service.libraries.named(source["id"])
        briefs = {b["folder"]: b for b in proposals.briefs(source["id"])}
        elsewhere = _pulled(briefs.values())
        behind: list[dict[str, Any]] = []
        unsaid: list[str] = []

        def not_said(f: str) -> Callable[[Exception], list[dict[str, Any]]]:
            def stand(_: Exception) -> list[dict[str, Any]]:
                unsaid.append(f)
                return []

            return stand

        for f in sorted(going):
            behind += alone(
                partial(service.staying, source["id"], f, briefs.get(f), elsewhere, named),
                not_said(f),
                log,
                "What stays of an album couldn't be worked out",
                source["id"],
                f,
            )
        home = int(service.libraries.landing(source)["id"])
        there = service.libraries.release_ids(home)
        to = Path(source["copy_to"])
        free = None
        if to.is_dir():
            space = os.statvfs(to)
            free = space.f_bavail * space.f_frsize
        return {
            "mode": source["mode"],
            "folder": source["folder"],
            "to": source["copy_to"],
            "ready": held.ready,
            "stayed": [{"folder": f, "reason": why} for f, why in held.stayed.items()],
            # The damaged albums that go as they are, and how many files of others are set
            # aside (decision 0127).
            "hurt": sorted(
                f
                for f, a in service.damage.albums(source["id"]).items()
                if f in going and a.how == COPY
            ),
            "without": {
                f: n
                for f, a in service.damage.albums(source["id"]).items()
                if f in going
                # Those that can't be read are among the files left behind.
                and (n := sum(1 for x in a.files if x["name"] in a.names and not x["unread"]))
            },
            "waiting": waiting,
            # Copies of one release left as they are, as another copy of it goes (decision 0075).
            "pairs": sum(
                1
                for b in briefs.values()
                if b["state"] == "left" and (b["detail"].get("pair") or {}).get("with")
            ),
            "behind": behind,
            # The albums whose files left behind couldn't be told: said, not left out.
            "unsaid": unsaid,
            # The release each names, and those of the library's: another edition of what is
            # there goes beside it (decision 0108).
            "releases": {
                f: release
                for f, release in service.libraries.release_ids(source["id"]).items()
                if f in going
            },
            "there": {f: there.get(f, "") for f in service.libraries.albums_in(home)},
            # Each album's, as the sheet may be about some of them, and those sure of their
            # release besides (decision 0105).
            "sizes": sizes,
            "free": free,
            "renames": source["mode"] == "move" and _mount(Path(source["folder"])) == _mount(to),
        }

    return await worked_out(request, plan)


async def show_left(request: web.Request) -> web.Response:
    """What is still only in the folder a library's music comes from: the music files that
    didn't go with their album, and how many folders and albums are there whole."""
    service, source = _source(request)
    if source is None:
        return refuse("not found", NO_LIBRARY, 404)

    def found() -> dict[str, Any]:
        held = service.held(source)
        return {
            "folder": source["folder"],
            "files": held.behind,
            "identify": held.identify,
            "stayed": len(held.stayed),
            "ready": len(held.ready) + len(held.there),
            "carried": held.carried,
            "aside": held.aside,
            "waits": held.waits,
        }

    return await worked_out(request, found)


async def move_albums(request: web.Request) -> web.Response:
    """Have a source's identified albums go into the library: worked out first, with the names
    the library's profile gives them, then written. Without folders, every one that is ready."""
    service, source = _source(request)
    body = await read_json(
        request, {"folders": list, "beside": bool}, optional=("folders", "beside")
    )
    if source is None:
        return refuse("not found", NO_LIBRARY, 404)
    held = await asyncio.to_thread(service.held, source)
    can = [*held.ready, *held.stayed, *held.left]
    asked = body.get("folders")
    if asked is None:
        # With those the library has already, which are settled so (apply._has_it).
        folders = [*held.ready, *held.there]
    elif not all(isinstance(f, str) for f in asked):
        return refuse("folders", UNEXPECTED, 422)
    else:
        wanted = set(asked)
        folders = [f for f in can if f in wanted]
    if not folders:
        return refuse(
            "nothing",
            "no album there is ready to go now: they went already, or a job is on them. "
            "Reload the page.",
            409,
        )
    for folder in (Path(source["folder"]), Path(source["copy_to"])):
        if not await asyncio.to_thread(folder.is_dir):
            return refuse("gone", f"{folder} can’t be found. Check that it is still mounted.", 409)
    if why := await asyncio.to_thread(service.libraries.why_not_into, source):
        return refuse("away", why, 409)
    # The waits are over: what each album is now is looked at again, in the same go as taking
    # them up, or two windows pressed together ask for each album twice.
    busy = service.matches.proposals.states(source["id"])
    on_their_way = [f for f in folders if busy.get(f) in UNDER_WAY]
    folders = [f for f in folders if f not in on_their_way]
    if not folders:
        one = len(on_their_way) == 1
        return refuse(
            "going",
            f"{'that album is' if one else f'those {len(on_their_way)} albums are'} "
            f"on {'its' if one else 'their'} way already.",
            409,
            going=len(on_their_way),
        )
    taken_up(service.matches, source["id"], folders)
    params = {
        "library": source["id"],
        "album": {},
        "tracks": {},
        "cover": None,
        "rename": True,
        "write": True,
        # Every album goes, one whose names are right already too, and is written at once.
        "place": source["mode"],
        # Beside the same release, where that is there already (decision 0108).
        **({"beside": True} if body.get("beside") else {}),
    }
    there = 0 if body.get("beside") else len(set(folders) & set(held.there))
    job = service.jobs.add(f"{source['id']}:you", "edit", folders, params)
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response(
        {
            "job": service.jobs.get(job),
            "albums": len(folders) - there,
            "going": len(on_their_way),
            "there": there,
        },
        status=202,
    )


async def set_mode(request: web.Request) -> web.Response:
    """What happens to a library's files (0004, 0092): cleaned where they are, or moved or
    copied into another folder, which is the library from then on. For the folder its music
    comes from: another way for its albums to go, or the library back in that folder while
    nothing has gone."""
    service = request.app[MOVING_KEY]
    body = await read_json(request, {"mode": str, "copy_to": object})
    libraries = service.libraries
    library = libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if library.get("watched_for"):
        # A watched folder's albums always move into the library it is watched for.
        return refuse(
            "watched",
            "a watched folder’s albums always move into the library it is watched for.",
            409,
        )
    mode = body["mode"]
    if mode not in ("inplace", "copy", "move"):
        return refuse("mode", UNEXPECTED, 422)
    if mode != "copy" and not os.access(library["folder"], os.W_OK):
        return refuse(
            "readonly",
            "the library’s folder is mounted read-only, so it can only build a clean copy.",
            422,
        )
    home = libraries.landing(library)
    came = home["id"] != library["id"]
    asked = body["copy_to"]
    same = came and mode != "inplace" and asked in (None, library["copy_to"])
    if came and not same and not service.can_go_back(home, library):
        return refuse(
            "there",
            f"albums are in {library['copy_to']} already, so the library stays there.",
            409,
        )
    if not came and mode != "inplace" and libraries.sources(library["id"]):
        return refuse(
            "sources", "its music comes from another folder already. Change that one.", 409
        )
    target: Path | None = None
    into: dict[str, Any] | None = None
    if mode != "inplace" and not same:
        others = request.app[SERVICE_KEY]
        target, into, refused = chosen_destination(
            others, asked, Path(library["folder"]), leave_out=home["id"] if came else None
        )
        if refused is not None:
            return refused
    leaves = came and not same
    if service.under_way(library["id"], home["id"]) or (leaves and service.unfinished(home["id"])):
        return refuse("busy", BUSY, 409)
    now = home["id"]
    if same:
        libraries.set_mode(library["id"], mode, Path(library["copy_to"]))
    else:
        if came:
            now = _back(service, library, home)
        if target is not None:
            now = libraries.bring(
                library["id"], mode, target, int(into["id"]) if into is not None else None
            )
            made = libraries.get(now)
            assert made is not None
            if into is None:
                queue_check(request.app[SERVICE_KEY], made, {"load": True})
                if SCHEDULER_KEY in request.app:
                    request.app[SCHEDULER_KEY].poke()
    log.info("Library %d: mode, now %s, changed", now, mode, extra={"library": now})
    shown = libraries.get(now)
    assert shown is not None
    reshaped = await request.app[PLAYERS_KEY].rework(shown)
    return web.json_response(
        {"library": request.app[SERVICE_KEY].shown(shown), "reshaped": reshaped}
    )


def _back(service: MovingService, source: dict[str, Any], home: dict[str, Any]) -> int:
    """The library back in the folder its music came from, as nothing went to the other: that
    one goes, with the checks made of it."""
    for job in service.jobs.all():
        if str(job["library"]).split(":")[0] == str(home["id"]):
            service.jobs.conn.execute("DELETE FROM units WHERE job_id = ?", (job["id"],))
            service.jobs.conn.execute("DELETE FROM jobs WHERE id = ?", (job["id"],))
    service.libraries.unbring(source["id"], home["id"])
    return int(source["id"])


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/sources", show_sources)
    app.router.add_get(r"/api/libraries/{id:\d+}/move", show_move)
    app.router.add_get(r"/api/libraries/{id:\d+}/left", show_left)
    app.router.add_post(r"/api/libraries/{id:\d+}/move", move_albums)
    app.router.add_post(r"/api/libraries/{id:\d+}/mode", set_mode)
