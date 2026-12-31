# SPDX-License-Identifier: GPL-3.0-or-later
"""A local MusicBrainz mirror (S10, Phase 11, decision 0032).

The public MusicBrainz is the default. A mirror is chosen by its address in Settings →
Services and keys, and is saved only once it answers like MusicBrainz: a lookup of a
release every copy of the data has, and a search, which needs the mirror's search
indexes. Matching then asks the mirror as fast as it answers; every other rule stays
(the User-Agent, refusals slowing the lane, failures failing the album).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, web

from .body import read_json, refuse
from .limits import MINE, Limiter
from .outside import CLIENT_KEY
from .settings import Settings

SETTING = "musicbrainz.mirror"
# A release in every copy of MusicBrainz's data since 2009: Galaxy Sleep by AAGSF, from
# the test sample (tests/sample/answers.json), and its title for the search.
KNOWN_RELEASE = "b5b0428b-b6be-427c-b2c2-d5519d5e65da"
KNOWN_TITLE = "Galaxy Sleep"
_ADDRESS = re.compile(r"https?://[A-Za-z0-9.\-\[\]:]+/?")
FAULTS = {
    "address": "That isn’t an address such as http://192.168.1.10:5000.",
    "unreachable": "Nothing answers at this address. Check it, and that the mirror is running.",
    "notmb": (
        "Something answers, but not as MusicBrainz does. "
        "Is the port the mirror’s web port, 5000 by default?"
    ),
    "nosearch": "It answers lookups, but a search finds nothing: build its search indexes first.",
}


def _said(fault: str) -> str:
    """A fault as the rest of a sentence (decision 0061): the reason, starting lower case."""
    reason = FAULTS[fault]
    return reason[0].lower() + reason[1:]


@dataclass(frozen=True)
class Mirror:
    """Where the mirror is, as beets' MusicBrainz source takes it."""

    url: str

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""

    @property
    def beets(self) -> dict[str, Any]:
        parts = urlsplit(self.url)
        return {"host": parts.netloc, "https": parts.scheme == "https"}


def address(text: str) -> Mirror | None:
    text = text.strip()
    if not _ADDRESS.fullmatch(text):
        return None
    try:
        parts = urlsplit(text)
        if not parts.hostname:
            return None
        parts.port  # noqa: B018  (raises for a port that is none)
    except ValueError:  # a bracket too many or too few, a port of letters
        return None
    return Mirror(text.rstrip("/"))


async def check(client: ClientSession, mirror: Mirror) -> str | None:
    """None when the mirror answers a lookup and a search as MusicBrainz does; else why not."""
    timeout = ClientTimeout(total=20)
    try:
        async with client.get(
            f"{mirror.url}/ws/2/release/{KNOWN_RELEASE}", params={"fmt": "json"}, timeout=timeout
        ) as response:
            if response.status != 200 or "json" not in response.content_type:
                return "notmb"
            found = await response.json()
            if not isinstance(found, dict) or found.get("id") != KNOWN_RELEASE:
                return "notmb"
        async with client.get(
            f"{mirror.url}/ws/2/release",
            params={"query": f'release:"{KNOWN_TITLE}"', "fmt": "json", "limit": "5"},
            timeout=timeout,
        ) as response:
            if response.status != 200 or "json" not in response.content_type:
                return "nosearch"
            found = await response.json()
            releases = found.get("releases") if isinstance(found, dict) else None
            if not releases or not any(r.get("id") == KNOWN_RELEASE for r in releases):
                return "nosearch"
    except ClientError, TimeoutError, ValueError:
        return "unreachable"
    return None


@dataclass
class MirrorService:
    settings: Settings
    limiter: Limiter

    def __post_init__(self) -> None:
        if mirror := self.current():
            self.free(mirror)

    def current(self) -> Mirror | None:
        url = self.settings.get(SETTING)
        return Mirror(url) if isinstance(url, str) and url else None

    def free(self, mirror: Mirror) -> None:
        """The person's own server: no gap between requests."""
        self.limiter.intervals[mirror.host] = 0.0
        self.limiter.names[mirror.host] = "MusicBrainz (your mirror)"
        MINE[mirror.host] = "MusicBrainz (your mirror)"
        lane = self.limiter.lanes.get(mirror.host)
        if lane is not None:
            lane.base = lane.interval = 0.0

    def params(self) -> dict[str, Any] | None:
        """What a match or pick unit gives beets, or None for the public MusicBrainz."""
        mirror = self.current()
        return mirror.beets if mirror else None


MIRROR_KEY = web.AppKey("mirror", MirrorService)


async def show(request: web.Request) -> web.Response:
    mirror = request.app[MIRROR_KEY].current()
    return web.json_response({"mirror": mirror.url if mirror else None})


async def choose(request: web.Request) -> web.Response:
    """The public MusicBrainz (null), or a mirror once it answers a lookup and a search."""
    service = request.app[MIRROR_KEY]
    body = await read_json(request, {"mirror": str}, optional=("mirror",))
    text = body.get("mirror")
    if not text:
        service.settings.put(SETTING, None)
        return web.json_response({"mirror": None})
    mirror = address(text)
    if mirror is None:
        return refuse("address", _said("address"), 422, reason=FAULTS["address"])
    fault = await check(request.app[CLIENT_KEY], mirror)
    if fault is not None:
        return refuse(fault, _said(fault), 422, reason=FAULTS[fault])
    service.settings.put(SETTING, mirror.url)
    service.free(mirror)
    return web.json_response({"mirror": mirror.url})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/musicbrainz", show)
    app.router.add_post("/api/musicbrainz", choose)
