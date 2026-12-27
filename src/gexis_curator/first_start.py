# SPDX-License-Identifier: GPL-3.0-or-later
"""First start, after the password (decision 0123): where it is and what was chosen for the
first library, kept until that library is added. A refresh, the browser's Back, another
browser, or the way back from acoustid.org carries on there. The keys, the MusicBrainz server
and the profile are kept where they always are; the profile is made once the library's folder
is known, so that it can be changed before anything is loaded."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from aiohttp import web

from .body import UNEXPECTED, read_json, refuse
from .library import FIRST, MODES, SERVICE_KEY, library_name
from .library_profiles import PROFILES_KEY
from .settings import Settings

STEPS = ("library", "profile", "identify", "sources", "load")
# The player ticked until others are.
PLAYERS = ["lyrion"]
EMPTY: dict[str, Any] = {
    "step": STEPS[0],
    "folder": "",
    "writable": True,
    "mode": "inplace",
    "copy_to": None,
    "profile": None,
}
FIRST_KEY = web.AppKey("first_start", Settings)


def kept(app: web.Application) -> dict[str, Any]:
    """What first start holds so far; its profile only while it is there."""
    held = app[FIRST_KEY].get(FIRST)
    now = {**EMPTY, **(held if isinstance(held, dict) else {})}
    if now["profile"] is not None and app[PROFILES_KEY].get(now["profile"]) is None:
        now["profile"] = None
    return now


def _named(app: web.Application, now: dict[str, Any]) -> None:
    """The library's profile, named as the library will be, after its folder: made with the first
    one chosen, and named again when another is."""
    if not now["folder"]:
        return
    profiles = app[PROFILES_KEY]
    base = library_name(Path(now["folder"]))
    profile = profiles.get(now["profile"]) if now["profile"] is not None else None
    if profile is None:
        now["profile"] = profiles.make(profiles.free_name(base), PLAYERS)
    elif profile["name"] != base and profiles.name_fault(base, profile["id"]) is None:
        profiles.rename(profile["id"], base)


async def show(request: web.Request) -> web.Response:
    if not request.app[SERVICE_KEY].libraries.first():
        return refuse("over", "the first library is there already. Reload the page.", 409)
    return web.json_response(kept(request.app))


async def keep(request: web.Request) -> web.Response:
    """What has changed of it: the step, or something of the library's."""
    app = request.app
    body = await read_json(
        request,
        {"step": str, "folder": str, "writable": bool, "mode": str, "copy_to": object},
        optional=("step", "folder", "writable", "mode", "copy_to"),
    )
    if not app[SERVICE_KEY].libraries.first():
        return refuse("over", "the first library is there already. Reload the page.", 409)
    copy_to = body.get("copy_to")
    if (
        body.get("step", STEPS[0]) not in STEPS
        or body.get("mode", "inplace") not in MODES
        or not (copy_to is None or isinstance(copy_to, str))
    ):
        return refuse("first", UNEXPECTED, 422)
    now = {**kept(app), **body}
    _named(app, now)
    app[FIRST_KEY].put(FIRST, now)
    return web.json_response(now)


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/first", show)
    app.router.add_post("/api/first", keep)
