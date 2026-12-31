# SPDX-License-Identifier: GPL-3.0-or-later
"""Notifications (S13, Phase 10, decision 0031): switched-on `notifier` plugins are
told when a check, a match, an apply or an undo finishes, and when the user asks for
a test message.

The curator words each message (messages.py) and draws its picture, a strip of the
albums' covers (strip.py); a notifier only sends them. Like every plugin of the
python form, a notifier runs in a worker, never in the service: a worker of its own,
outside the job queue, so notifications never show on the Jobs page or wait behind a
long match. The picture is drawn in another worker first, so a cover that ends that
worker, or takes too long, costs the message its picture and nothing else. A notifier
that fails, or doesn't answer within a minute, is not asked again for that message; its
last result, sent or failed and why, is kept for its row on the Plugins page.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import re
import sqlite3
import sys
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from aiohttp import web

from .alone import aalone
from .body import NO_PLUGIN, refuse
from .checks import describe
from .jobs import SCHEDULER_KEY, WHOLE, Jobs, Scheduler, plain
from .library import Libraries, lies_in, standing
from .messages import TEST, Facts, message, shown_albums, told, wrote
from .outside import USER_AGENT
from .plugins import PLUGINS_KEY, Plugin, PluginService
from .proposals import Proposals
from .slots import SlotClient

log = logging.getLogger(__name__)

# How long the picture may take before the message goes without it, in seconds: a cover on
# a share that doesn't answer holds its worker, not the message.
PATIENCE = 20.0
# And how long a notifier may take over a message, before the others get theirs.
SENDING = 60.0


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Results:
    """Each notifier's last result, in the database (schema 14)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def put(self, plugin: str, ok: bool, error: str | None) -> None:
        self.conn.execute(
            "INSERT INTO notify_results (plugin, at, ok, error) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (plugin) DO UPDATE SET at = excluded.at, ok = excluded.ok,"
            " error = excluded.error",
            (plugin, _now(), int(ok), error),
        )

    def get(self, plugin: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT at, ok, error FROM notify_results WHERE plugin = ?", (plugin,)
        ).fetchone()
        return {"at": row[0], "ok": bool(row[1]), "error": row[2]} if row else None


class _Index:
    """A library's albums as its index has them now, each table read once."""

    def __init__(
        self, libraries: Libraries, library: Mapping[str, Any], folders: Sequence[Path] = ()
    ) -> None:
        self.libraries, self.id = libraries, int(library["id"])
        self.root = Path(library["folder"])
        self.folders = [self.root, *folders]
        self.named = libraries.named(self.id)
        self.covers = libraries.covers(self.id)
        self.discs = libraries.discs(self.id)

    def summary(self, folder: str) -> Mapping[str, Any] | None:
        """An album as the screens show it, one made of disc folders too (0076)."""
        if folder in self.named:
            return self.named[folder]
        album = self.libraries.album(self.id, folder) if folder in self.discs else None
        return describe(album) if album else None

    def cover(self, folder: str) -> dict[str, Any] | None:
        """Where the album's cover is: its cover file, else in its files; none without."""
        pieces = self.discs.get(folder) or [folder]
        for piece in pieces:
            name = self.covers.get(piece, (None, None))[0]
            if name and lies_in(self.root / piece / name, self.folders):
                return {"folder": str(self.root / piece), "file": name}
        for piece in pieces:
            if self.named.get(piece, {}).get("embedded"):
                return {"folder": str(self.root / piece), "file": None}
        return None


@dataclass(frozen=True)
class Said:
    """A message to send: its words, the covers its picture is drawn from, how many albums
    it is about, and the names in it, which the log blanks."""

    message: Mapping[str, Any]
    covers: Sequence[Mapping[str, Any]] = ()
    albums: int = 0
    names: Sequence[str] = ()


@dataclass
class Notifications:
    plugins: PluginService
    libraries: Libraries
    jobs: Jobs
    results: Results
    proposals: Proposals
    # The folders the user gave the curator, which a picture has to be in.
    folders: Sequence[Path] = ()
    tasks: set[asyncio.Task[Any]] = field(default_factory=set)
    # One message at a time, in the order their jobs finished.
    turn: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self) -> None:
        self.plugins.last = self.last

    def last(self, plugin: Plugin) -> dict[str, Any] | None:
        return self.results.get(plugin.id) if "notifier" in plugin.kinds else None

    def compose(self, job: Mapping[str, Any]) -> Said | None:
        """A finished job's message, from its units and the index as they are now. What
        can't be read is left out of it: the message goes all the same."""
        library = self.libraries.get(int(job["params"].get("library") or 0)) or {}
        units = self.jobs.results(int(job["id"]))
        facts = Facts()
        places: dict[str, tuple[_Index, str]] = {}
        if library:
            try:
                facts, places = self._facts(job, library, units)
            except Exception:
                log.exception(
                    "Job %s: its message says less of its albums",
                    job["id"],
                    extra={"names": [str(u["subject"]) for u in units]},
                )
        if library.get("source_for"):
            # The folder a library's music comes from is told of by the library's name.
            library = {**library, "name": self.libraries.landing(dict(library))["name"]}
        said = message(job, library, units, facts)
        if said is None:
            return None
        shown = shown_albums(job, units, facts)
        covers = [c for f in shown if f in places and (c := places[f][0].cover(places[f][1]))]
        subjects = [*(str(u["subject"]) for u in units), *facts.read, *facts.unread]
        names = [n for f in subjects for n in (f, facts.title(f))]
        return Said(said, covers, len(shown), names)

    def _facts(
        self, job: Mapping[str, Any], library: Mapping[str, Any], units: Sequence[Mapping[str, Any]]
    ) -> tuple[Facts, dict[str, tuple[_Index, str]]]:
        """What the message says of the job's albums, and where each one is now."""
        params, kind = job["params"], job["kind"]
        own = _Index(self.libraries, library, self.folders)
        others: dict[int, _Index] = {}
        read: list[str] = []
        unread: list[str] = []
        sections: list[tuple[str, int]] | None = None
        broken: list[str] = []
        unlisted = ""
        whats: dict[str, list[str]] = {}
        called: dict[str, str] = {}
        unmatched: frozenset[str] = frozenset()
        # Where each album may be now, in turn.
        at: dict[str, list[tuple[_Index, str]]] = {}
        if kind == "report":
            album_of = {p: album for album, pieces in own.discs.items() for p in pieces}
            for scanned in self.jobs.results(int(params["group"])) if params.get("group") else []:
                if scanned["subject"] == WHOLE:
                    unlisted = plain(str(scanned["error"]))
                    continue
                folder = album_of.get(str(scanned["subject"]), str(scanned["subject"]))
                (unread if scanned["state"] == "failed" else read).append(folder)
            read, unread = list(dict.fromkeys(read)), list(dict.fromkeys(unread))
            at = {f: [(own, f)] for f in [*read, *unread]}
            if all(u["state"] == "done" for u in units) and (
                kept := self.libraries.reports(own.id, 1)
            ):
                # As Home shows it: files left as they are aren't among its findings.
                report = standing(self.libraries, own.id, kept[0])
                listed = [s for s in report["sections"] if s["section"] != "ignored"]
                sections = [(str(s["title"]), len(s["findings"])) for s in listed]
                broken = [str(s["title"]) for s in listed if s.get("error")]
        elif kind == "undo":
            written: dict[str, dict[str, Any]] = {
                str(u["subject"]): u["result"] or {} for u in self.jobs.results(int(params["of"]))
            }
            for unit in units:
                folder = str(unit["subject"])
                was = written.get(folder, {})
                whats[folder] = wrote(was)
                at[folder] = [(own, folder), (own, str(was.get("to") or folder))]
                if one := params.get("album"):
                    # One album of the job's several: that album is what is told of.
                    home = self.libraries.get(int(one["library"]))
                    if home is not None:
                        index = _Index(self.libraries, home, self.folders)
                        at[folder] = [(index, str(one["folder"]))]
                    called[folder] = re.sub(
                        r"^\d{4} - (?=.)", "", str(one["folder"]).rsplit("/")[-1]
                    )
        else:
            for unit in units:
                folder, result = str(unit["subject"]), unit["result"] or {}
                at[folder] = [(own, folder)]
                to, into = result.get("to"), result.get("into")
                if to is None or (result.get("mode") == "copy" and into is None):
                    continue  # a clean copy from before 0092 is in no library
                if into is not None and into not in others:
                    # Moved from a watched folder into its library.
                    home = self.libraries.get(int(into))
                    others[into] = _Index(self.libraries, home, self.folders) if home else own
                at[folder].insert(0, (own if into is None else others[into], str(to)))
            if kind == "match" and any((u["result"] or {}).get("state") == "review" for u in units):
                unmatched = frozenset(
                    b["folder"] for b in self.proposals.briefs(own.id) if b["brief"]["top"] is None
                )
        named: dict[str, Mapping[str, Any]] = {}
        places: dict[str, tuple[_Index, str]] = {}
        for folder, where in at.items():
            for index, now in where:
                if (summary := index.summary(now)) is not None:
                    named[folder], places[folder] = summary, (index, now)
                    break
        facts = Facts(named, unmatched, whats, read, unread, sections, broken, unlisted, called)
        return facts, places

    async def _picture(self, scheduler: Scheduler, said: Said) -> bytes | None:
        """The strip of the message's covers, or none: whatever goes wrong with it, the
        message goes without it."""
        if not said.covers:
            return None
        params = {"covers": list(said.covers), "total": said.albums}
        try:
            outcome, detail, _asked = await asyncio.wait_for(
                scheduler.call("notify", "strip", "covers", params), PATIENCE
            )
        except TimeoutError:
            outcome, detail = "failed", f"it took more than {PATIENCE:.0f} seconds"
        if outcome != "done":
            log.warning(
                "A notification goes without its picture: %s",
                plain(str(detail)),
                extra={"names": list(said.names)},
            )
            return None
        picture = detail.get("picture")
        return picture if isinstance(picture, bytes) else None

    async def send(
        self, scheduler: Scheduler, said: Said, only: Plugin | None = None
    ) -> dict[str, dict[str, Any]]:
        """Send to every switched-on notifier, or to one; each result is kept."""
        async with self.turn:
            return await self._send(scheduler, said, only)

    async def _send(
        self, scheduler: Scheduler, said: Said, only: Plugin | None = None
    ) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        targets = [self.plugins.loaded(only)] if only else self.plugins.running("notifier")
        picture = await self._picture(scheduler, said) if targets else None
        for plugin in targets:
            params = {
                "plugin": plugin,
                "message": dict(said.message),
                "picture": picture,
                "user_agent": USER_AGENT,
            }
            try:
                outcome, detail, _asked = await asyncio.wait_for(
                    scheduler.call("notify", "notify", plugin["id"], params), SENDING
                )
            except TimeoutError:
                outcome, detail = "failed", "it didn’t answer"
            ok = outcome == "done"
            error = None if ok else plain(str(detail))
            if not ok:
                log.warning(
                    "Notification by %s failed: %s",
                    plugin["id"],
                    error,
                    extra={"names": list(said.names)},
                )
            self.results.put(plugin["id"], ok, error)
            out[plugin["id"]] = {"ok": ok, "error": error}
        return out

    async def _tell(self, scheduler: Scheduler, job: Mapping[str, Any]) -> None:
        # Composed at once, while the index is as the job left it, and off the service's
        # loop, as a large library's names may have to be worked out again.
        composed = asyncio.create_task(asyncio.to_thread(self.compose, job))
        async with self.turn:
            # A message that can't be composed or sent is told in the log, and is one only.
            await aalone(
                partial(self._compose_and_send, scheduler, composed),
                lambda _: None,
                log,
                "A notification couldn't be sent",
                job.get("id") or 0,
            )

    async def _compose_and_send(
        self, scheduler: Scheduler, composed: asyncio.Task[Said | None]
    ) -> None:
        if (said := await composed) is not None:
            await self._send(scheduler, said)

    def finished(self, scheduler: Scheduler, job: Mapping[str, Any]) -> None:
        """A job finished: tell the notifiers, without holding up the queue."""
        if not told(job) or not self.plugins.running("notifier"):
            return
        task = asyncio.create_task(self._tell(scheduler, dict(job)))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)


NOTIFY_KEY = web.AppKey("notifications", Notifications)


async def send_test(request: web.Request) -> web.Response:
    """Send a test message through one notifier, switched on or not, so its settings can
    be tried first; a blocked one is refused. The answer says how it went."""
    service = request.app[NOTIFY_KEY]
    plugins = request.app[PLUGINS_KEY]
    plugin_id = request.match_info["id"]
    plugin = next((p for p in plugins.scan()[0] if p.id == plugin_id), None)
    if plugin is None or "notifier" not in plugin.kinds or plugin.form != "python":
        return refuse("not found", NO_PLUGIN, 404)
    blocked = plugins.about(plugin)["blocked"]
    if blocked:
        return refuse(
            "blocked",
            "the catalogue has blocked this plugin, so it can’t be used. Its page says why.",
            409,
            reason=blocked,
        )
    result = await service.send(request.app[SCHEDULER_KEY], Said(TEST), only=plugin)
    return web.json_response({"result": result.get(plugin_id), "last": service.last(plugin)})


def add_routes(app: web.Application) -> None:
    app.router.add_post(r"/api/plugins/{id:[a-z][a-z0-9_-]*}/test", send_test)


# In the worker: one message, through one notifier.

_hooked: dict[str, bool] = {}


@contextmanager
def _file(picture: bytes | None) -> Iterator[str | None]:
    """The picture as a file for as long as it is sent; none when it can't be written."""
    if picture is None:
        yield None
        return
    try:
        folder = tempfile.TemporaryDirectory(prefix="curator-notify-", ignore_cleanup_errors=True)
    except OSError as error:
        log.warning("A notification goes without its picture: %s", type(error).__name__)
        yield None
        return
    with folder as name:
        path = Path(name) / "covers.jpg"
        try:
            path.write_bytes(picture)
            ready = True
        except OSError as error:
            log.warning("A notification goes without its picture: %s", type(error).__name__)
            ready = False
        yield str(path) if ready else None


def send_unit(_subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """The notifier's folder joins the import path, its entry class is made with its
    settings, and its notify() is given the message. A failure raises."""
    if not _hooked:
        from .matching import install_hook

        install_hook(slots, str(params["user_agent"]))
        _hooked["urllib3"] = True
    plugin = params["plugin"]
    if plugin["path"] not in sys.path:
        sys.path.insert(0, plugin["path"])
    module, _, name = str(plugin["entry"]).partition(":")
    notifier = getattr(importlib.import_module(module), name)(dict(plugin["settings"]))
    with _file(params.get("picture")) as picture:
        notifier.notify({**params["message"], "picture": picture})
    return {"sent": True}
