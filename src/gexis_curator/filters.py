# SPDX-License-Identifier: GPL-3.0-or-later
"""The Library's saved filters (decision 0053): each a name and its conditions, kept for
every library. The page works the conditions out itself; the service only keeps them."""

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


async def keep_filters(request: web.Request) -> web.Response:
    body = await read_json(request, {"filters": list})
    fault = _valid(body["filters"])
    if fault:
        # The code stays the reason, as the screens read it; the message says it in a sentence.
        return refuse(fault, f"{fault}. Change the filters and save again.", 400)
    kept = [{"name": f["name"].strip(), "conds": f["conds"]} for f in body["filters"]]
    request.app[FILTERS_KEY].put(SETTING, kept)
    return web.json_response({"filters": kept})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/filters", show_filters)
    app.router.add_post("/api/filters", keep_filters)
