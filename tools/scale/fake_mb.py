# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in for MusicBrainz for the scale checks (Phase 8): it answers beets' release
search and release lookup for the albums make_library.py generates, from one real search
and one real lookup recorded as templates (recorded/search.json, recorded/release.json).
It counts what it is asked, can wait before each answer to play a slower server, and
refuses as busy (HTTP 503) between /busy?on=1 and /busy?on=0.
Usage: fake_mb.py <recorded folder> <port> [seconds per answer]"""

import asyncio
import copy
import json
import re
import sys
from pathlib import Path

from aiohttp import web
from make_library import album_name, artist_name

TRACKS = 10
LENGTH_MS = 1045  # the fixture's length, as mutagen reads it
asked = {"search": 0, "release": 0, "other": 0, "refused": 0}
# Set by /busy?on=1: every answer is MusicBrainz's "busy" refusal, until /busy?on=0.
busy = {"on": False}


def release_id(k: int) -> str:
    return f"00000000-0000-4000-8000-{k:012d}"


def artist_id(k: int) -> str:
    return f"00000000-0000-4000-9000-{k % 500:012d}"


def credit(k: int, template: list[dict]) -> list[dict]:
    one = copy.deepcopy(template[0])
    one.update(name=artist_name(k), joinphrase="")
    one["artist"].update(id=artist_id(k), name=artist_name(k), **{"sort-name": artist_name(k)})
    one["artist"]["aliases"] = []
    return [one]


def release(k: int, template: dict) -> dict:
    out = copy.deepcopy(template)
    out.update(id=release_id(k), title=album_name(k), relations=[], genres=[], tags=[],
               aliases=[], barcode=None, asin=None)
    out["artist-credit"] = credit(k, template["artist-credit"])
    out["release-group"].update(id=f"00000000-0000-4000-a000-{k:012d}", title=album_name(k),
                                **{"artist-credit": out["artist-credit"]})
    medium = out["media"][0]
    track_template = medium["tracks"][0]
    tracks = []
    for t in range(1, TRACKS + 1):
        track = copy.deepcopy(track_template)
        track.update(id=f"00000000-0000-4000-b{k:03d}-{t:012d}"[:36], number=str(t), position=t,
                     title=f"Track {t}", length=LENGTH_MS, **{"artist-credit": out["artist-credit"]})
        track["recording"].update(id=f"00000000-0000-4000-c000-{k * 100 + t:012d}", title=f"Track {t}",
                                  length=LENGTH_MS, relations=[], isrcs=[], genres=[], tags=[],
                                  aliases=[], **{"artist-credit": out["artist-credit"]})
        tracks.append(track)
    medium.update(tracks=tracks, **{"track-count": TRACKS})
    out["media"] = [medium]
    return out


def main(recorded: Path, port: int, delay: float) -> None:
    search_template = json.loads((recorded / "search.json").read_text())["releases"][0]
    release_template = json.loads((recorded / "release.json").read_text())

    async def handle(request: web.Request) -> web.Response:
        if delay:
            await asyncio.sleep(delay)
        path = request.path.rstrip("/")
        if path == "/busy":
            busy["on"] = request.query.get("on") == "1"
            return web.json_response(busy)
        if busy["on"] and path.startswith("/ws/2/"):
            asked["refused"] += 1
            return web.json_response({"error": "busy"}, status=503, headers={"Retry-After": "2"})
        if path == "/ws/2/release":
            asked["search"] += 1
            found = re.search(r"scale album (\d+)", request.query.get("query", ""))
            releases = []
            if found:
                k = int(found.group(1))
                hit = copy.deepcopy(search_template)
                full = release(k, release_template)
                hit.update(id=full["id"], title=full["title"], score=100, **{"artist-credit": full["artist-credit"],
                                                                         "track-count": TRACKS})
                releases.append(hit)
            return web.json_response({"created": "2026-12-15T00:00:00Z", "count": len(releases),
                                      "offset": 0, "releases": releases})
        found = re.fullmatch(r"/ws/2/release/00000000-0000-4000-8000-(\d{12})", path)
        if found:
            asked["release"] += 1
            return web.json_response(release(int(found.group(1)), release_template))
        if path == "/asked":
            return web.json_response(asked)
        asked["other"] += 1
        return web.json_response({"error": "Not Found"}, status=404)

    app = web.Application()
    app.router.add_get("/{tail:.*}", handle)
    web.run_app(app, host="127.0.0.1", port=port, print=lambda *_: print(f"fake MusicBrainz on {port}", flush=True))


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 0.0)
