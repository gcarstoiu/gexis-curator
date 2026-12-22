# SPDX-License-Identifier: GPL-3.0-or-later
"""Notifications (S13, Phase 10, decision 0031): switched-on `notifier` plugins are
told when a check, a match, an apply or an undo finishes, and when the user asks for
a test message.

The curator words each message; a notifier only sends it. Like every plugin of the
python form, a notifier runs in a worker, never in the service: a worker of its own,
outside the job queue, so notifications never show on the Jobs page or wait behind a
long match. A notifier that fails is not asked again for that message; its last
result, sent or failed and why, is kept for its row on the Plugins page.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import sqlite3
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from aiohttp import web

from .body import NO_PLUGIN, refuse
from .jobs import SCHEDULER_KEY, Jobs, Scheduler, plain
from .library import Libraries
from .outside import USER_AGENT
from .plugins import PLUGINS_KEY, Plugin, PluginService
from .slots import SlotClient

log = logging.getLogger(__name__)

# The jobs a message is sent for, by kind: a check ends with its report job.
EVENTS = {"report": "check", "match": "match", "apply": "apply", "undo": "undo"}
TEST = {
    "event": "test",
    "title": "Test message",
    "body": "A test message from gexis-curator: notifications reach you here.",
    "library": None,
}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def message(
    job: Mapping[str, Any], library: Mapping[str, Any], units: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """What to say when a job finishes, or None for a job nobody is told about."""
    event = EVENTS.get(str(job.get("kind")))
    if event is None or str(job.get("library", "")).endswith(":you"):
        return None
    name = str(library.get("name") or "the library")
    states: dict[str, int] = {}
    for unit in units:
        state = "failed" if unit["state"] == "failed" else str((unit["result"] or {}).get("state"))
        states[state] = states.get(state, 0) + 1
    if event == "check":
        found = sum(int((u["result"] or {}).get("findings") or 0) for u in units)
        albums = int(library.get("counts", {}).get("albums") or 0)
        title = "Library checked"
        listed = _plural(found, "finding")
        body = f"{name}: {_plural(albums, 'album')} checked; the health report lists {listed}."
    elif event == "match":
        title = "Identifying finished"
        # Sure releases wait in Identify for Use, or are being written (decisions 0041, 0079).
        sure = (
            "sure and being written"
            if job.get("params", {}).get("apply")
            else "sure and waiting for Use"
        )
        parts = [
            f"{states.get('sure', 0)} {sure}",
            f"{states.get('review', 0)} waiting for a release to be picked",
        ]
        if states.get("failed"):
            parts.append(f"{states['failed']} to try again")
        body = f"{name}: {', '.join(parts)}."
    elif event == "apply":
        title = "Changes written"
        body = f"{name}: {_plural(states.get('applied', 0), 'album')} written"
        left = states.get("not applied", 0) + states.get("failed", 0)
        body += f", {left} not written." if left else "."
    else:
        title = "Changes put back"
        back = states.get("undone", 0) + states.get("partly undone", 0)
        body = f"{name}: {_plural(back, 'album')} put back."
    return {"event": event, "title": title, "body": body, "library": name}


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


@dataclass
class Notifications:
    plugins: PluginService
    libraries: Libraries
    jobs: Jobs
    results: Results
    tasks: set[asyncio.Task[Any]] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.plugins.last = self.last

    def last(self, plugin: Plugin) -> dict[str, Any] | None:
        return self.results.get(plugin.id) if "notifier" in plugin.kinds else None

    async def send(
        self, scheduler: Scheduler, said: Mapping[str, Any], only: Plugin | None = None
    ) -> dict[str, dict[str, Any]]:
        """Send to every switched-on notifier, or to one; each result is kept."""
        out: dict[str, dict[str, Any]] = {}
        targets = [self.plugins.loaded(only)] if only else self.plugins.running("notifier")
        for plugin in targets:
            params = {"plugin": plugin, "message": dict(said), "user_agent": USER_AGENT}
            outcome, detail, _asked = await scheduler.call("notify", "notify", plugin["id"], params)
            ok = outcome == "done"
            error = None if ok else plain(str(detail))
            if not ok:
                log.warning("Notification by %s failed: %s", plugin["id"], error)
            self.results.put(plugin["id"], ok, error)
            out[plugin["id"]] = {"ok": ok, "error": error}
        return out

    def finished(self, scheduler: Scheduler, job: Mapping[str, Any]) -> None:
        """A job finished: tell the notifiers, without holding up the queue."""
        library = self.libraries.get(int(job["params"].get("library") or 0)) or {}
        said = message(job, library, self.jobs.results(int(job["id"])))
        if said is None or not self.plugins.running("notifier"):
            return
        task = asyncio.create_task(self.send(scheduler, said))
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
    result = await service.send(request.app[SCHEDULER_KEY], TEST, only=plugin)
    return web.json_response({"result": result.get(plugin_id), "last": service.last(plugin)})


def add_routes(app: web.Application) -> None:
    app.router.add_post(r"/api/plugins/{id:[a-z][a-z0-9_-]*}/test", send_test)


# In the worker: one message, through one notifier.

_hooked: dict[str, bool] = {}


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
    notifier.notify(dict(params["message"]))
    return {"sent": True}
