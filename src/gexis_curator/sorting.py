# SPDX-License-Identifier: GPL-3.0-or-later
"""Sort out (decision 0097): what a folder of loose tracks holds and what each way would do
with it, writing one of them, and a library's own choice of way."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from aiohttp import web

from .apply import APPLY_KEY, ApplyService, queue_apply
from .arranging import WAYS, arranged, homes_of
from .body import NO_LIBRARY, NO_PROPOSAL, UNEXPECTED, album_is, read_json, refuse
from .players import ID3_DEFAULT
from .proposals import MATCH_KEY, TEMPLATE

log = logging.getLogger(__name__)

NOT_SORTED = (
    "the tracks of that folder haven’t been looked at one by one yet. Identify the folder "
    "again first."
)
NAME = "write a name for the collection, of at most 200 characters."


def _found(request: web.Request) -> Any:
    """The folder asked about, its library, and what was found for each of its tracks."""
    service = request.app[APPLY_KEY]
    found = service.proposals.get(int(request.match_info["pid"]))
    if found is None:
        return refuse("not found", NO_PROPOSAL, 404)
    library = service.libraries.found(found["library"])
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if found["state"] in ("working", "editing", "applying"):
        return refuse("state", album_is(found["state"]), 409, state=found["state"])
    each = service.proposals.found(found["id"])
    # "left": those no one knew, after the others went (apply._sorted).
    done = "left" in (found["detail"].get("loose") or {})
    if not each or not each["groups"] or done or not request.app[MATCH_KEY].is_loose(found):
        return refuse("sorted", NOT_SORTED, 409)
    if found["state"] != "review":
        return refuse("state", "that folder is in Library already. Reload the page.", 409)
    return service, library, found, each


def _name(found: dict[str, Any], library: dict[str, Any]) -> str:
    """What a collection is called unless the user says otherwise: its folder."""
    return str(found["folder"]).rsplit("/", 1)[-1] or str(library["name"])


def _chosen(
    service: ApplyService,
    request: web.Request,
    library: dict[str, Any],
    found: dict[str, Any],
    each: dict[str, Any],
    way: str,
    name: str,
    whole: list[str] | None,
    homes: list[dict[str, Any]],
) -> dict[str, Any]:
    landing = service.libraries.landing(library)
    forms, _ = request.app[MATCH_KEY].forms(library)
    template = str(landing.get("template") or TEMPLATE)
    v23 = (landing.get("id3") or ID3_DEFAULT) == "2.3"
    return arranged(each, way, name, found["folder"], template, forms, v23, whole, homes)


def _homes(
    service: ApplyService, request: web.Request, library: dict[str, Any], each: dict[str, Any]
) -> list[dict[str, Any]]:
    """The albums in Library that miss tracks of the folder. An album is named from the folder
    the files are written under: one outside it can't get any."""
    landing = service.libraries.landing(library)
    out = []
    for home in homes_of(each, request.app[MATCH_KEY].lacking(landing["id"])):
        to = Path(landing["folder"]) / home["folder"]
        target = Path(library["copy_to"] or library["folder"])
        if to.is_relative_to(target):
            relative = to.relative_to(target).as_posix()
            out.append({**home, "to": "" if relative == "." else relative})
    return out


async def show(request: web.Request) -> web.Response:
    """What a folder of loose tracks holds, and what each way would do with it."""
    got = _found(request)
    if isinstance(got, web.Response):
        return got
    service, library, found, each = got
    landing = service.libraries.landing(library)
    name = _name(found, library)
    # The library’s incomplete albums are read for it: in a thread, as there can be many.
    homes = await asyncio.to_thread(_homes, service, request, library, each)
    ways = {}
    for way in WAYS:
        # None of the nearly whole albums apart, so that the sheet can say where every track
        # would go whichever of them the user leaves among the single ones.
        plan = _chosen(service, request, library, found, each, way, name, [], [])
        ways[way] = {
            "moves": [
                {
                    "file": c["file"],
                    "to": c["path"]["to"] if c["path"] else None,
                    **{k: (c.get("names") or {}).get(k) for k in ("title", "artist")},
                    "year": (c.get("names") or {}).get("original_year")
                    or (c.get("names") or {}).get("year"),
                }
                for c in plan["changes"]
            ],
            "copies": plan["loose"]["copies"],
        }
    return web.json_response(
        {
            "folder": found["folder"],
            "name": name,
            "way": landing["loose"],
            "ask": landing["loose_ask"],
            "groups": each["groups"],
            "homes": homes,
            "unknown": each["unknown"],
            "ways": ways,
            # Whether what is written goes into another folder: moved there, or copied.
            "lands": library["mode"] if library["copy_to"] else None,
        }
    )


async def write(request: web.Request) -> web.Response:
    """Write a folder of loose tracks one of the three ways."""
    body = await read_json(
        request,
        {"way": str, "name": str, "whole": list, "homes": list},
        optional=("way", "name", "whole", "homes"),
    )
    got = _found(request)
    if isinstance(got, web.Response):
        return got
    service, library, found, each = got
    landing = service.libraries.landing(library)
    way = body.get("way") or landing["loose"]
    if way not in WAYS:
        return refuse("way", UNEXPECTED, 422)
    if way != landing["loose"] and not landing["loose_ask"]:
        return refuse(
            "way", "the library’s setting says what becomes of loose tracks. Reload the page.", 409
        )
    name = " ".join((body.get("name") or _name(found, library)).split())
    if not name or len(name) > 200:
        return refuse("name", NAME, 422)
    whole = body.get("whole")
    if whole is not None and not all(isinstance(r, str) for r in whole):
        return refuse("whole", UNEXPECTED, 422)
    homes = await asyncio.to_thread(_homes, service, request, library, each)
    if (asked := body.get("homes")) is not None:
        homes = [h for h in homes if h["folder"] in asked]
    chosen = _chosen(service, request, library, found, each, way, name, whole, homes)
    service.proposals.choose(found["id"], chosen)
    fresh = service.proposals.get(found["id"])
    assert fresh is not None
    job = queue_apply(service, library, [fresh], quick=True)
    service.poke(request)
    return web.json_response({"job": service.jobs.get(job)}, status=202)


async def set_way(request: web.Request) -> web.Response:
    """What becomes of a library's folders of loose tracks, and whether to ask for each."""
    service = request.app[APPLY_KEY]
    body = await read_json(request, {"way": str, "ask": bool}, optional=("way", "ask"))
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    way, ask = body.get("way", library["loose"]), body.get("ask", library["loose_ask"])
    if way not in WAYS:
        return refuse("way", UNEXPECTED, 422)
    service.libraries.set_loose(library["id"], way, ask)
    log.info("Loose tracks: %s, ask %s", way, ask, extra={"library": library["id"]})
    return web.json_response({"library": service.libraries.found(library["id"])})


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/proposals/{pid:\d+}/sort", show)
    app.router.add_post(r"/api/proposals/{pid:\d+}/sort", write)
    app.router.add_post(r"/api/libraries/{id:\d+}/loose", set_way)
