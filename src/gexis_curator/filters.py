# SPDX-License-Identifier: GPL-3.0-or-later
"""The Library's saved filters (decision 0053): each a name and its conditions, kept for
every library. The page works the conditions out itself; the service only keeps them. It
changes its own list, one filter at a time: a page sending the whole list took away what
was saved elsewhere since it had read it."""

from __future__ import annotations

import json
from typing import Any

from aiohttp import web

from .body import read_json, refuse
from .settings import Settings

SETTING = "library.filters"
FILTERS_KEY = web.AppKey("filters", Settings)
# Enough for any real use, and a bound on what one request can store.
MOST, LONGEST_NAME, MOST_CONDITIONS, LARGEST = 100, 80, 30, 64 * 1024


def _valid(filters: list[Any]) -> str | None:
    """Why the filters can't be kept, or None."""
    if len(filters) > MOST:
        return f"at most {MOST} filters"
    names = set()
    for one in filters:
        if not isinstance(one, dict) or set(one) != {"name", "conds"}:
            return "each filter is a name and its conditions"
        name, conds = one["name"], one["conds"]
        if not isinstance(name, str) or not name.strip() or len(name) > LONGEST_NAME:
            return f"a filter's name is 1 to {LONGEST_NAME} characters"
        if name.strip().casefold() in names:
            return "two filters can't have the same name"
        names.add(name.strip().casefold())
        if not isinstance(conds, list) or not conds or len(conds) > MOST_CONDITIONS:
            return f"a filter has 1 to {MOST_CONDITIONS} conditions"
        if not all(isinstance(c, dict) and isinstance(c.get("field"), str) for c in conds):
            return "each condition names its field"
    if len(json.dumps(filters)) > LARGEST:
        return "the filters are too large to keep"
    return None


async def show_filters(request: web.Request) -> web.Response:
    return web.json_response({"filters": request.app[FILTERS_KEY].get(SETTING, [])})


def _keep(request: web.Request, filters: list[Any]) -> web.Response:
    fault = _valid(filters)
    if fault:
        # The code stays the reason, as the screens read it; the message says it in a sentence.
        return refuse(fault, f"{fault}. Change the filters and save again.", 400)
    kept = [{"name": f["name"].strip(), "conds": f["conds"]} for f in filters]
    request.app[FILTERS_KEY].put(SETTING, kept)
    return web.json_response({"filters": kept})


async def keep_filters(request: web.Request) -> web.Response:
    """The whole list, as a page still open from before an update sends it."""
    return _keep(request, (await read_json(request, {"filters": list}))["filters"])


def _at(filters: list[dict[str, Any]], name: str) -> int | None:
    """Where the filter of this name is, whatever its capitals; None where there is none."""
    wanted = name.strip().casefold()
    return next((i for i, f in enumerate(filters) if f["name"].casefold() == wanted), None)


def _taken(kept: list[dict[str, Any]]) -> web.Response:
    # With the list as it is: the page didn't know of the other.
    return refuse("taken", "a filter has that name already: choose another.", 409, filters=kept)


async def save_filter(request: web.Request) -> web.Response:
    body = await read_json(request, {"name": str, "conds": list})
    kept = request.app[FILTERS_KEY].get(SETTING, [])
    if _at(kept, body["name"]) is not None:
        return _taken(kept)
    return _keep(request, [*kept, body])


async def rename_filter(request: web.Request) -> web.Response:
    body = await read_json(request, {"name": str, "to": str})
    kept = request.app[FILTERS_KEY].get(SETTING, [])
    at = _at(kept, body["name"])
    if at is None:
        gone = "that filter isn’t there any more: it was renamed or deleted elsewhere."
        return refuse("not found", gone, 404, filters=kept)
    if _at(kept, body["to"]) not in (None, at):
        return _taken(kept)
    renamed = {**kept[at], "name": body["to"]}
    return _keep(request, [*kept[:at], renamed, *kept[at + 1 :]])


async def delete_filter(request: web.Request) -> web.Response:
    """Without the one named; one that is gone already is as asked."""
    body = await read_json(request, {"name": str})
    kept = request.app[FILTERS_KEY].get(SETTING, [])
    at = _at(kept, body["name"])
    return _keep(request, [f for i, f in enumerate(kept) if i != at])


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/filters", show_filters)
    app.router.add_post("/api/filters", keep_filters)
    app.router.add_post("/api/filters/save", save_filter)
    app.router.add_post("/api/filters/rename", rename_filter)
    app.router.add_post("/api/filters/delete", delete_filter)
