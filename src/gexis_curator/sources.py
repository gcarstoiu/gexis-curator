# SPDX-License-Identifier: GPL-3.0-or-later
"""Which source comes first for each kind of picture and text (Phase 15; George, 16 December
2026, decision 0044): for each topic, its sources in order, each on or off. The first one
that has something is used; one without its key is skipped.

Defaults (Claude's calls under 0029, for George's review): fanart.tv's pictures before
TheAudioDB's, then Wikimedia Commons; Wikipedia's biography before TheAudioDB's; the Cover
Art Archive's album cover before fanart.tv's and TheAudioDB's.
"""

from __future__ import annotations

from typing import Any

from aiohttp import web

from .body import NO_PROFILE, UNEXPECTED, read_json, refuse
from .settings import Settings, asked

TOPICS: dict[str, tuple[str, ...]] = {
    "picture": ("fanart", "theaudiodb", "commons"),
    "background": ("fanart", "theaudiodb"),
    "biography": ("wikipedia", "theaudiodb"),
    "cover": ("caa", "fanart", "theaudiodb"),
}
# The sources that need the user's key, by the key's name.
KEYED = {"fanart": "fanart", "theaudiodb": "theaudiodb"}
SETTING = "sources.order"


def order(settings: Settings | None) -> dict[str, list[dict[str, Any]]]:
    """Each topic's sources in the user's order, with whether each is on; a source the
    setting doesn't name yet (a new one) comes last, on."""
    kept = (settings.get(SETTING) if settings else None) or {}
    out: dict[str, list[dict[str, Any]]] = {}
    for topic, known in TOPICS.items():
        chosen = [
            {"id": str(s["id"]), "on": bool(s["on"])}
            for s in kept.get(topic, [])
            if isinstance(s, dict) and s.get("id") in known
        ]
        named = {s["id"] for s in chosen}
        out[topic] = chosen + [{"id": s, "on": True} for s in known if s not in named]
    return out


def used(settings: Settings | None, topic: str, keys: dict[str, bool]) -> list[str]:
    """A topic's sources to ask, in order: on, and with their key where they need one."""
    return [
        s["id"]
        for s in order(settings)[topic]
        if s["on"] and (s["id"] not in KEYED or keys.get(KEYED[s["id"]]))
    ]


SOURCES_KEY = web.AppKey("sources", Settings)


async def show_order(request: web.Request) -> web.Response:
    """Each topic's sources: a profile's with ?profile= (decision 0070)."""
    settings = asked(request.app[SOURCES_KEY], request.query)
    if settings is None:
        return refuse("not found", NO_PROFILE, 404)
    return web.json_response({"order": order(settings)})


async def change_order(request: web.Request) -> web.Response:
    """One topic's sources, in the new order, each on or off; every source of the topic
    named once."""
    body = await read_json(request, {"topic": str, "sources": list})
    settings = asked(request.app[SOURCES_KEY], request.query)
    if settings is None:
        return refuse("not found", NO_PROFILE, 404)
    topic, sources = body["topic"], body["sources"]
    known = TOPICS.get(topic)
    if known is None:
        return refuse("topic", UNEXPECTED, 422)
    valid = all(
        isinstance(s, dict)
        and set(s) == {"id", "on"}
        and s["id"] in known
        and isinstance(s["on"], bool)
        for s in sources
    )
    if not valid or sorted(s["id"] for s in sources) != sorted(known):
        return refuse("sources", UNEXPECTED, 422)
    kept = dict(settings.get(SETTING) or {})
    kept[topic] = sources
    settings.put(SETTING, kept)
    return web.json_response({"order": order(settings)})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/sources", show_order)
    app.router.add_post("/api/sources", change_order)
