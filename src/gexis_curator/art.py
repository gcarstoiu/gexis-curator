# SPDX-License-Identifier: GPL-3.0-or-later
"""Find a cover or an artist's picture from every service (decision 0063).

Find a cover… asks each service the curator knows for what it has for an album, all at
once: the Cover Art Archive (the album's release, then its release group), fanart.tv and
TheAudioDB by release group (each only with its key), and the album's own folder. Find a
picture… asks fanart.tv and TheAudioDB (pictures and backgrounds) and Wikimedia Commons
(pictures, with their licence and author). A source switched off in Settings → Services and
keys → Sources, or the Cover Art Archive's plugin switched off, is said so and not asked.
Discogs isn't asked: its plugin is a metadata source, and the plugin contract gives outside
plugins no way to offer pictures (artwork sources are the curator's own kind).

An artist is looked for under another name too (decision 0112): one of the names a compound
one is made of, or any typed, as another of MusicBrainz's artists, or by the name alone in
Wikimedia Commons, TheAudioDB and the web search the user has set (pictures.py). What is found
is the artist's the sheet was opened for. A picture's address can be pasted.

The screens ask for the services first, then each one's pictures on its own, so each says
when it has answered. Every picture offered is fetched once, through the limiter, from its
service's own image hosts, measured, and kept a day in /config/find-art; the screens see it
only from there, never from the service itself.

A cover chosen from the album's panel, or uploaded there, is written at once by an apply job
that writes only the cover, its undo record kept (decision 0064); opened from Edit, it is
handed back for Edit to save with its other changes. An artist's picture or background chosen
or uploaded is staged as a look-up's is, and written at once into the artist's folder by the
artist-files job, Commons' licence and author kept with it; where the folder has pictures of
the user's own, only if they may give way, else it is kept in the curator.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, web

from . import covering, fanart, theaudiodb
from .alone import alone
from .apply import APPLY_KEY, queue_cover
from .applying import dimensions, dimensions_in
from .artists import (
    ARTISTS_KEY,
    BEING_WRITTEN,
    COMMONS,
    IMAGE_HOSTS,
    LARGEST,
    NO_BIO,
    UNREAD,
    WIDTH,
    WIKIDATA,
    _musicbrainz,
    _text,
    album_artists,
    bio_written,
    files_of,
    given_way,
    keep_own,
    keep_picture,
    listed_in,
    queue_albums,
    queue_files,
    waiting,
    whose,
    with_bio,
)
from .body import NO_ALBUM, NO_ARTIST, NO_LIBRARY, UNEXPECTED, album_is, read_json, refuse
from .checks import describe
from .editing import UPLOADS_KEY, release_and_group
from .editing import _cover as editing_cover
from .folders import COVER_IMAGES
from .jobs import SCHEDULER_KEY
from .library import SERVICE_KEY, lies_in
from .listing import left_out
from .loose import plain as letters
from .outside import CLIENT_KEY, OPEN_KEY
from .pictures import PREVIEW, THUMBNAIL, WEB_KEY, Found, NotPublic, Unanswered, as_jpeg
from .pictures import chosen as chosen_search
from .pictures import fetched as fetched_from
from .plugins import PLUGINS_KEY
from .proposals import MATCH_KEY
from .sources import SOURCES_KEY, order
from .spelling import JOINED

log = logging.getLogger(__name__)

CAA = "https://coverartarchive.org/"
# The hosts pictures are fetched from: each service's own, whatever an answer points at. The
# Cover Art Archive's pictures are served by the Internet Archive.
HOSTS = (*IMAGE_HOSTS, "coverartarchive.org", "archive.org")
NAMES = {
    "caa": "Cover Art Archive",
    "fanart": "fanart.tv",
    "theaudiodb": "TheAudioDB",
    "commons": "Wikimedia Commons",
    "here": "In the album",
    "web": "The web",
}
KEYED = {"fanart": "fanart", "theaudiodb": "theaudiodb"}
# How many pictures a service offers at most, and how long a fetched one is kept.
MOST = 8
KEPT = 24 * 3600
_KEY = re.compile(r"^[0-9a-f]{32}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_QID = re.compile(r"^Q\d+$")
TOPICS = ("picture", "background")


@dataclass
class ArtService:
    cache: Path
    # Where each service is asked; tests point them at a stand-in.
    caa: str = CAA
    fanart: str = fanart.API
    audiodb: str = theaudiodb.API
    commons: str = COMMONS
    wikidata: str = WIKIDATA
    hosts: tuple[str, ...] = HOSTS
    # Whether a picture's address may be on this machine: a test's stand-in.
    anywhere: bool = False
    # Pictures from the web opened at once: each is as large as its pixels while it is.
    opening: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(2))
    # What each picture offered was, by its key: its service, kind and credit.
    offered: dict[str, dict[str, Any]] = field(default_factory=dict)
    # The biographies found for other artists the user looked for, by MusicBrainz artist.
    bios: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    async def as_jpeg(self, data: bytes, most: int | None = None) -> tuple[bytes, int, int] | None:
        """as_jpeg, two at a time."""
        async with self.opening:
            return await asyncio.to_thread(as_jpeg, data, most)

    def keep(self, key: str, data: bytes) -> Path:
        """A picture kept a day, under its key."""
        ext = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpg"
        self.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.cache / f"{key}.{ext}"
        part = path.with_suffix(".part")
        part.write_bytes(data)
        part.replace(path)
        return path

    def allowed(self, url: str) -> bool:
        if not url.startswith(("https://", "http://")):
            return False
        host = url.split("/")[2].split(":")[0].lower()
        return any(host == h or host.endswith("." + h) for h in self.hosts)

    def cached(self, key: str) -> Path | None:
        for ext in ("jpg", "png"):
            path = self.cache / f"{key}.{ext}"
            if path.is_file():
                return path
        return None

    def prune(self) -> None:
        """Pictures fetched more than a day ago are let go."""
        if not self.cache.is_dir():
            return
        old = time.time() - KEPT
        for path in self.cache.iterdir():
            try:
                if path.stat().st_mtime < old:
                    path.unlink()
            except OSError:
                continue


ART_KEY = web.AppKey("art", ArtService)


# ── Fetching ──────────────────────────────────────────────────────────────────────────


async def _json(
    client: ClientSession, url: str, name: str, headers: dict[str, str] | None = None, **params: str
) -> Any:
    """A service's JSON answer; None when it has nothing (404). A busy or silent service is
    asked once more, as Refresh asks (covering.ask)."""
    for left in reversed(range(covering.TIMES)):
        try:
            async with client.get(
                url, params=params or None, headers=headers, timeout=ClientTimeout(total=30)
            ) as response:
                if response.status == 404:
                    return None
                if response.status in (401, 403):
                    raise Unanswered(
                        "refused its key: check it in Settings → Services and keys."
                        if headers
                        else f"refused the request (HTTP {response.status}). Try again later."
                    )
                if response.status in covering.AGAIN and left:
                    continue
                if response.status != 200:
                    raise Unanswered(
                        f"answered with an error (HTTP {response.status}). Try again later."
                    )
                return await response.json(content_type=None)
        except ClientError, TimeoutError:
            if left:
                continue
            raise Unanswered("couldn’t be reached. Try again later.") from None
        except ValueError:
            raise Unanswered("gave an answer the curator can’t read. Try again later.") from None
    raise Unanswered("couldn’t be reached. Try again later.")


class Unread(Exception):
    """A picture a service offers couldn't be fetched just now: it is busy, or silent."""


class Refused(Exception):
    """A picture a service offers that can't be used: too large, or not a JPEG or PNG."""


class Offered(list[dict[str, Any]]):
    """The pictures a service offered; unread: how many it listed that couldn't be fetched;
    refused: how many it gave that can't be used, so that a service that has pictures only of
    that kind isn't said to have none."""

    unread = 0
    refused = 0


async def _picture(service: ArtService, client: ClientSession, url: str) -> dict[str, Any] | None:
    """A picture offered, fetched once and kept a day: its key, size and bytes; None when it
    isn't on its service's own hosts; Refused when it isn't a JPEG or PNG, or is too large;
    Unread when the service didn't give it."""
    if not service.allowed(url):
        return None
    key = hashlib.sha256(url.encode()).hexdigest()[:32]
    path = service.cached(key)
    if path is None:
        try:
            async with client.get(url, timeout=ClientTimeout(total=60)) as response:
                if response.status in (429, *range(500, 600)):
                    raise Unread
                if response.status != 200 or not service.allowed(str(response.url)):
                    return None
                data = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    data += chunk
                    if len(data) > LARGEST:
                        raise Refused
        except ClientError, TimeoutError:
            raise Unread from None
        if dimensions(bytes(data)) is None:
            raise Refused
        path = service.keep(key, bytes(data))
    data_now = path.read_bytes()
    size = dimensions(data_now)
    if size is None:
        return None
    return {
        "id": key,
        "width": size[0],
        "height": size[1],
        "bytes": len(data_now),
        "png": path.suffix == ".png",
        "url": f"/api/find-art/{key}",
    }


async def _offer(
    service: ArtService,
    client: ClientSession,
    source: str,
    wanted: Sequence[tuple[str, str, str, Mapping[str, Any] | None]],
) -> list[dict[str, Any]]:
    """Each picture wanted, (address, kind, note, credit), fetched and described; a service
    that listed pictures and didn't give them is counted (Offered.unread)."""
    out = Offered()
    seen: set[str] = set()
    for url, kind, note, credit in wanted:
        if url in seen or len(out) >= MOST:
            continue
        seen.add(url)
        try:
            found = await _picture(service, client, url)
        except Unread:
            out.unread += 1
            continue
        except Refused:
            out.refused += 1
            continue
        if found is None:
            continue
        entry = {**found, "source": source, "kind": kind, "note": note, "credit": credit}
        service.offered[found["id"]] = {
            "source": source,
            "kind": kind,
            "credit": credit,
            "width": found["width"],
            "height": found["height"],
        }
        out.append(entry)
    return out


# ── The web, and an address pasted ────────────────────────────────────────────────────


def _key(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:32]


async def _web_offers(request: web.Request, words: str, topic: str) -> list[dict[str, Any]]:
    """What the user's web search has for these words: each as a small picture, with the size
    its page says; the whole one is fetched once it is chosen."""
    service, search = request.app[ART_KEY], request.app[WEB_KEY]
    found = await search.ask(request.app[CLIENT_KEY], words)
    own = urlsplit(str(chosen_search(search.settings)["url"] or "")).netloc

    async def small(one: Found) -> dict[str, Any] | None:
        key = _key(f"small {one.small}")
        if service.cached(key) is None:
            # A search server of the user's own may give the small ones itself.
            theirs = bool(own) and urlsplit(one.small).netloc == own
            client = request.app[CLIENT_KEY if theirs else OPEN_KEY]
            try:
                data = await fetched_from(
                    client, one.small, THUMBNAIL, anywhere=theirs or service.anywhere
                )
            except NotPublic:
                return None
            if data is None or (made := await service.as_jpeg(data, PREVIEW)) is None:
                return None
            service.keep(key, made[0])
        full = _key(one.full)
        credit = {"source": f"The web, {one.site}", "page": one.page}
        service.offered[full] = {"source": "web", "kind": topic, "credit": credit, "at": one.full}
        return {
            "id": full,
            "width": one.width,
            "height": one.height,
            "bytes": 0,
            "png": False,
            "url": f"/api/find-art/{key}",
            "source": "web",
            "kind": topic,
            "note": one.site,
            "credit": credit,
        }

    return [one for one in await asyncio.gather(*(small(f) for f in found)) if one is not None]


async def _whole(request: web.Request, key: str) -> Path | None:
    """A picture offered, whole: one the web search gave as a small one is fetched now."""
    service = request.app[ART_KEY]
    if not _KEY.match(key):
        return None
    path = service.cached(key)
    at = (service.offered.get(key) or {}).get("at")
    if path is None and at:
        try:
            data = await fetched_from(request.app[OPEN_KEY], str(at), anywhere=service.anywhere)
        except NotPublic:
            return None
        if data is not None and (made := await service.as_jpeg(data)) is not None:
            path = service.keep(key, made[0])
    return path


# Said of a picture that is chosen and can't be had.
GONE = "that picture isn’t kept any more. Look again."
NOT_GIVEN = "its page doesn’t give that picture to the curator. Choose another, or upload it."


def _missing(request: web.Request, key: str) -> web.Response:
    offered = request.app[ART_KEY].offered.get(key) or {}
    return refuse("gone", NOT_GIVEN if offered.get("at") else GONE, 409)


async def fetch_address(request: web.Request) -> web.Response:
    """A picture at an address the user pasted, offered with the others."""
    service = request.app[ART_KEY]
    url = (await read_json(request, {"url": str}))["url"].strip()
    if not url.startswith(("https://", "http://")) or len(url) > 4000:
        return refuse("address", "that isn’t an address: it begins with https://.", 422)
    try:
        data = await fetched_from(request.app[OPEN_KEY], url, anywhere=service.anywhere)
    except NotPublic:
        return refuse(
            "address", "that address isn’t on the public internet. Upload the picture.", 422
        )
    made = await service.as_jpeg(data) if data is not None else None
    if made is None:
        return refuse(
            "picture",
            "no picture is given at that address, or it is larger than 12 MB. Copy the picture’s "
            "own address, not its page’s, or upload it.",
            422,
        )
    key = _key(url)
    service.keep(key, made[0])
    site = (urlsplit(url).hostname or "").removeprefix("www.")
    credit = {"source": f"The web, {site}", "page": url}
    entry = {
        "id": key,
        "width": made[1],
        "height": made[2],
        "bytes": len(made[0]),
        "png": False,
        "url": f"/api/find-art/{key}",
        "source": "web",
        "kind": "front",
        "note": site,
        "credit": credit,
    }
    service.offered[key] = {"source": "web", "kind": "front", "credit": credit}
    return web.json_response({"candidate": entry})


# ── Covers ────────────────────────────────────────────────────────────────────────────


def _release(
    request: web.Request, library: int, album: dict[str, Any]
) -> tuple[str | None, str | None]:
    """The release and release group covers are looked for by (editing.release_and_group, as
    Refresh does): the ones waiting in the preview for the album, else its files'."""
    waiting = request.app[MATCH_KEY].proposals.find(library, album["folder"])
    return release_and_group(waiting, album["files"])


def _cover_sources(
    request: web.Request, library: int, album: dict[str, Any]
) -> list[dict[str, Any]]:
    """Each service for covers, in the user's order, with whether it can be asked."""
    keys = request.app[ARTISTS_KEY].keys.keys
    caa_on = request.app[PLUGINS_KEY].is_on("caa")
    release, group = _release(request, library, album)
    out = []
    for source in order(request.app[SOURCES_KEY].of_library(library))["cover"]:
        sid = source["id"]
        state, note = "ready", ""
        if not source["on"]:
            state, note = "off", "switched off in the library’s profile, in Settings → Profiles"
        elif sid == "caa" and not caa_on:
            state, note = "off", "its plugin is switched off in Plugins"
        elif sid in KEYED and not keys.get(KEYED[sid]):
            state, note = "no key", "no key: add one in Settings → Services and keys"
        elif sid == "caa" and not (release or group):
            state, note = "no id", "the album has no MusicBrainz release yet: identify it first"
        elif sid != "caa" and not group:
            state = "no id"
            note = "the album has no MusicBrainz release group yet: identify it first"
        out.append({"id": sid, "name": NAMES[sid], "state": state, "note": note})
    out.append({"id": "here", "name": NAMES["here"], "state": "ready", "note": ""})
    return [*out, _web_source(request)]


def _web_source(request: web.Request) -> dict[str, Any]:
    """The web search as the sheets list it: whether it is set."""
    ready = request.app[WEB_KEY].ready()
    note = "" if ready else "no search is set for it: Settings → Services and keys"
    return {"id": "web", "name": NAMES["web"], "state": "ready" if ready else "off", "note": note}


async def _caa(
    service: ArtService, client: ClientSession, release: str | None, group: str | None
) -> list[dict[str, Any]]:
    wanted: list[tuple[str, str, str, dict[str, Any] | None]] = []
    page = ""
    if release:
        answer = await _json(client, f"{service.caa}release/{release}", "caa")
        page = f"https://musicbrainz.org/release/{release}/cover-art"
        for image in (answer or {}).get("images") or []:
            thumbs = image.get("thumbnails") or {}
            url = str(thumbs.get("1200") or thumbs.get("large") or image.get("image") or "")
            kind = str((image.get("types") or ["Other"])[0]).lower()
            wanted.append(
                (url, kind, "this release", {"source": "Cover Art Archive", "page": page})
            )
    if group:
        answer = await _json(client, f"{service.caa}release-group/{group}", "caa")
        for image in (answer or {}).get("images") or []:
            if not image.get("front"):
                continue
            thumbs = image.get("thumbnails") or {}
            url = str(thumbs.get("1200") or thumbs.get("large") or image.get("image") or "")
            wanted.append(
                (
                    url,
                    "front",
                    "another release of the album",
                    {
                        "source": "Cover Art Archive",
                        "page": f"https://musicbrainz.org/release-group/{group}",
                    },
                )
            )
    return await _offer(service, client, "caa", wanted)


async def _fanart_covers(
    service: ArtService, client: ClientSession, group: str, key: str
) -> list[dict[str, Any]]:
    answer = await _json(
        client, f"{service.fanart}music/albums/{group}", "fanart", headers={"api-key": key}
    )
    album = ((answer or {}).get("albums") or {}).get(group) or {}
    covers = sorted(album.get("albumcover") or [], key=lambda c: -int(c.get("likes") or 0))
    credit = {"source": "fanart.tv", "page": f"https://fanart.tv/series/{group}"}
    wanted = [(str(c.get("url") or ""), "front", "", credit) for c in covers]
    return await _offer(service, client, "fanart", wanted)


async def _audiodb_covers(
    service: ArtService, client: ClientSession, group: str, key: str
) -> list[dict[str, Any]]:
    answer = await _json(
        client,
        f"{service.audiodb}lookup/album_mb/{group}",
        "theaudiodb",
        headers={"X-API-KEY": key},
    )
    found = (answer or {}).get("lookup") or []
    album = found[0] if found and isinstance(found[0], dict) else {}
    page = f"https://www.theaudiodb.com/album/{album['idAlbum']}" if album.get("idAlbum") else ""
    credit = {"source": "TheAudioDB", "page": page}
    wanted = [
        (str(album.get(f) or ""), kind, "", credit)
        for f, kind in (("strAlbumThumb", "front"), ("strAlbumBack", "back"))
    ]
    return await _offer(service, client, "theaudiodb", wanted)


def _here(root: Path, folders: Sequence[Path], album: dict[str, Any]) -> list[dict[str, Any]]:
    """The pictures in the album's own folder: chosen, they are used from where they are."""
    here = root / album["folder"]
    out = []
    try:
        names = sorted(os.listdir(here))
    except OSError:
        return []
    for name in names:
        path = here / name
        if left_out(name) or Path(name).suffix.lower() not in COVER_IMAGES:
            continue
        if not lies_in(path, [root, *folders]):
            continue
        try:
            with path.open("rb") as f:
                size = dimensions_in(f)
            length = path.stat().st_size
        except OSError:
            continue
        if size is None:
            continue
        out.append(
            {
                "id": "here-" + hashlib.sha256(name.encode()).hexdigest()[:16],
                "name": name,
                "width": size[0],
                "height": size[1],
                "bytes": length,
                "png": path.suffix.lower() == ".png",
                "source": "here",
                "kind": "",
                "note": f"{name} · now" if name == album.get("cover") else name,
                "credit": None,
            }
        )
        if len(out) >= MOST:
            break
    return out


def _album(request: web.Request, folder: str) -> dict[str, Any] | web.Response:
    libraries = request.app[SERVICE_KEY].libraries
    library = libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    album = libraries.album(library["id"], folder) if folder else None
    if album is None:
        return refuse("not found", NO_ALBUM, 404)
    return {"library": library, "album": album}


async def cover_sources(request: web.Request) -> web.Response:
    found = _album(request, request.query.get("folder", ""))
    if isinstance(found, web.Response):
        return found
    request.app[ART_KEY].prune()
    return web.json_response(
        {"sources": _cover_sources(request, found["library"]["id"], found["album"])}
    )


def _album_words(album: Mapping[str, Any]) -> str:
    """What the web is searched for a cover by: the album's artist and title, as tagged."""
    named = describe(album)
    return f"{named['artist']} {named['title']} album cover".strip()


async def cover_art(request: web.Request) -> web.Response:
    """One service's covers for an album."""
    found = _album(request, request.query.get("folder", ""))
    if isinstance(found, web.Response):
        return found
    library, album = found["library"], found["album"]
    source = request.query.get("source", "")
    if source == "here":
        folders = request.app[SERVICE_KEY].folders
        here = await asyncio.to_thread(_here, Path(library["folder"]), folders, album)
        for c in here:
            c["url"] = (
                f"/api/libraries/{library['id']}/album/art/file?"
                f"folder={quote(album['folder'])}&name={quote(c['name'])}"
            )
        return web.json_response({"candidates": _largest(here)})
    ready = {s["id"]: s for s in _cover_sources(request, library["id"], album)}
    if source not in ready:
        return refuse("source", UNEXPECTED, 422)
    if ready[source]["state"] != "ready":
        return refuse(ready[source]["state"], ready[source]["note"] + ".", 409)
    service, client = request.app[ART_KEY], request.app[CLIENT_KEY]
    keys = request.app[ARTISTS_KEY].keys.keys
    release, group = _release(request, library["id"], album)
    try:
        if source == "web":
            found_there = await _web_offers(request, _album_words(album), "front")
            return web.json_response({"candidates": found_there})
        if source == "caa":
            got = await _caa(service, client, release, group)
        elif source == "fanart":
            got = await _fanart_covers(service, client, str(group), str(keys.get("fanart")))
        else:
            got = await _audiodb_covers(service, client, str(group), str(keys.get("theaudiodb")))
    except Unanswered as why:
        return refuse("unanswered", str(why), 502)
    unread, refused = getattr(got, "unread", 0), getattr(got, "refused", 0)
    return web.json_response(
        {
            "candidates": _largest(got),
            **({"unread": unread} if unread else {}),
            **({"refused": refused} if refused else {}),
        }
    )


async def cover_file(request: web.Request) -> web.StreamResponse:
    """A picture in the album's own folder, for the grid."""
    found = _album(request, request.query.get("folder", ""))
    if isinstance(found, web.Response):
        return found
    name = request.query.get("name", "")
    root = Path(found["library"]["folder"])
    path = root / found["album"]["folder"] / name
    if (
        "/" in name
        or left_out(name)
        or Path(name).suffix.lower() not in COVER_IMAGES
        or not path.is_file()
        or not lies_in(path, [root, *request.app[SERVICE_KEY].folders])
    ):
        return refuse("not found", "that picture isn’t there any more.", 404)
    return web.FileResponse(path, headers={"Cache-Control": "private, max-age=300"})


async def _chosen_cover(
    request: web.Request, library: dict[str, Any], album: dict[str, Any], chosen: str
) -> dict[str, Any] | web.Response:
    """The cover chosen, as Edit takes it: a picture in the album's folder by its path, or
    one fetched copied into the uploads folder, as one uploaded from a browser is."""
    if chosen.startswith("here-"):
        folders = request.app[SERVICE_KEY].folders
        for c in await asyncio.to_thread(_here, Path(library["folder"]), folders, album):
            if c["id"] == chosen:
                path = Path(library["folder"]) / album["folder"] / c["name"]
                return {
                    "cover": {"path": str(path)},
                    "file": str(path),
                    "name": c["name"],
                    "width": c["width"],
                    "height": c["height"],
                }
        return refuse("gone", "that picture isn’t in the album’s folder any more. Look again.", 409)
    service = request.app[ART_KEY]
    path = await _whole(request, chosen)
    if path is None:
        return _missing(request, chosen)
    data = path.read_bytes()
    size = dimensions(data)
    if size is None:
        return refuse("kind", "that picture isn’t a JPEG or PNG. Choose another.", 422)
    ext = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpg"
    name = f"{hashlib.sha256(data).hexdigest()}.{ext}"
    folder: Path = request.app[UPLOADS_KEY]
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / name
    if not target.exists():
        temp = folder / f".{name}.new"
        temp.write_bytes(data)
        os.replace(temp, target)
    offered = service.offered.get(chosen) or {}
    number = request.app[SERVICE_KEY].libraries.number(library["id"], album["folder"])
    log.info(
        "A cover from %s was chosen for album %s",
        NAMES.get(str(offered.get("source")), "a service"),
        number,
        extra={"library": library["id"], "album": number},
    )
    return {
        "cover": {"upload": name},
        "file": str(target),
        "name": NAMES.get(str(offered.get("source")), "Chosen"),
        "width": size[0],
        "height": size[1],
        "bytes": len(data),
    }


async def choose_cover(request: web.Request) -> web.Response:
    """The cover chosen in Find a cover… opened from Edit: handed back for Edit to save
    with its other changes."""
    body = await read_json(request, {"folder": str, "id": str})
    found = _album(request, body["folder"])
    if isinstance(found, web.Response):
        return found
    chosen = await _chosen_cover(request, found["library"], found["album"], body["id"])
    if isinstance(chosen, web.Response):
        return chosen
    return web.json_response({k: v for k, v in chosen.items() if k != "file"})


async def write_cover(request: web.Request) -> web.Response:
    """A cover chosen, or uploaded, in Find a cover… from the album's panel: written at once
    by a job, its undo record kept, whatever else waits for the album in the preview left
    waiting (decision 0064)."""
    body = await read_json(
        request, {"folder": str, "id": str, "upload": str}, optional=("id", "upload")
    )
    found = _album(request, body["folder"])
    if isinstance(found, web.Response):
        return found
    library, album = found["library"], found["album"]
    if library["mode"] != "inplace":
        return refuse(
            "mode",
            "this library writes its covers when its albums are applied, so the files it "
            "reads stay as they are. Choose the cover in Edit instead.",
            409,
        )
    apply = request.app[APPLY_KEY]
    proposal = apply.proposals.find(library["id"], album["folder"])
    if proposal and proposal["state"] in ("applying", "editing", "working"):
        return refuse("busy", album_is(proposal["state"]), 409, state=proposal["state"])
    if "upload" in body:
        ok, path = editing_cover(request, {"upload": body["upload"]})
        if not ok or path is None:
            return refuse(
                "gone", "that uploaded picture isn’t there any more. Upload it again.", 409
            )
        file, name = path, "Uploaded"
    elif "id" in body:
        chosen = await _chosen_cover(request, library, album, body["id"])
        if isinstance(chosen, web.Response):
            return chosen
        file, name = str(chosen["file"]), str(chosen["name"])
    else:
        return refuse("cover", UNEXPECTED, 422)
    job = queue_cover(apply, library, album["folder"], file)
    number = request.app[SERVICE_KEY].libraries.number(library["id"], album["folder"])
    log.info(
        "A cover chosen by hand is being written into album %s",
        number,
        extra={"library": library["id"], "album": number, "job": job},
    )
    apply.poke(request)
    return web.json_response({"job": apply.jobs.get(job), "name": name}, status=202)


def _largest(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(candidates, key=lambda c: -(int(c["width"]) * int(c["height"])))


# ── Artists ───────────────────────────────────────────────────────────────────────────


def _artist(request: web.Request, mbid: str) -> dict[str, Any] | web.Response:
    service = request.app[ARTISTS_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if not _UUID.match(mbid):
        return refuse("not found", NO_ARTIST, 404)
    entry = album_artists(service.credited(library["id"])).get(mbid)
    if entry is None:
        return refuse("not found", NO_ARTIST, 404)
    if entry.get("error"):
        return refuse("unread", UNREAD, 409)
    return {"library": library, "entry": entry}


def _artist_sources(
    request: web.Request, library: int, topic: str, known: bool = True
) -> list[dict[str, Any]]:
    """Each service for an artist's pictures, with whether it can be asked. known: which of
    MusicBrainz's artists is looked for; else the name alone."""
    keys = request.app[ARTISTS_KEY].keys.keys
    out = []
    for source in order(request.app[SOURCES_KEY].of_library(library))[topic]:
        sid = source["id"]
        state, note = "ready", ""
        if not source["on"]:
            state, note = "off", "switched off in the library’s profile, in Settings → Profiles"
        elif sid in KEYED and not keys.get(KEYED[sid]):
            state, note = "no key", "no key: add one in Settings → Services and keys"
        elif sid == "fanart" and not known:
            state, note = "no id", "it knows artists by MusicBrainz only, not by a name alone"
        out.append({"id": sid, "name": NAMES[sid], "state": state, "note": note})
    return [*out, _web_source(request)]


async def _commons_files(
    service: ArtService, client: ClientSession, base: str, mbid: str
) -> list[str]:
    """The artist's pictures on Commons: MusicBrainz's image link, then Wikidata's."""
    artist = await _json(client, f"{base}artist/{mbid}", "commons", inc="url-rels", fmt="json")
    files: list[str] = []
    qid = None
    for rel in (artist or {}).get("relations") or []:
        target = str((rel.get("url") or {}).get("resource") or "")
        if rel.get("type") == "image" and "commons.wikimedia.org/wiki/File:" in target:
            files.append(target.split("/wiki/File:", 1)[1].replace("_", " "))
        if rel.get("type") == "wikidata":
            found = target.rstrip("/").rsplit("/", 1)[-1]
            qid = found if _QID.match(found) else None
    if qid:
        answer: dict[str, Any] = (
            await _json(client, service.wikidata.format(qid), "commons")
        ) or {}
        entity: dict[str, Any] = answer.get("entities") or {}
        chosen: dict[str, Any] = entity.get(qid) or next(iter(entity.values()), {})
        claims = chosen.get("claims") or {}
        for claim in claims.get("P18") or []:
            value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
            if isinstance(value, str) and value not in files:
                files.append(value)
    return files[:4]


async def _commons_pictures(
    service: ArtService, client: ClientSession, base: str, mbid: str, name: str
) -> list[dict[str, Any]]:
    """The artist's pictures on Commons, as MusicBrainz and Wikidata name them; then those its
    search has for the name, where the user looks for one."""
    wanted: list[tuple[str, str, str, dict[str, Any] | None]] = []
    asked: list[dict[str, str]] = [
        {"titles": f"File:{file}"}
        for file in (await _commons_files(service, client, base, mbid) if mbid else [])
    ]
    if name:
        phrase = " ".join(name.replace('"', " ").split())
        asked.append(
            {
                "generator": "search",
                "gsrsearch": f'"{phrase}" filetype:bitmap',
                "gsrnamespace": "6",
                "gsrlimit": str(MOST),
            }
        )
    for more in asked:
        answer = await _json(
            client,
            service.commons,
            "commons",
            None,
            action="query",
            prop="imageinfo",
            iiprop="url|size|mime|extmetadata",
            iiurlwidth=str(WIDTH),
            format="json",
            **more,
        )
        if (answer or {}).get("error") and not wanted:
            # Its search says it is too busy in an answer like any other (seen on 26 December
            # 2026); the pictures MusicBrainz and Wikidata name are had without it.
            raise Unanswered("is too busy to search just now. Try again in a moment.")
        pages = list(((answer or {}).get("query") or {}).get("pages", {}).values())
        # A search's pages come by their number; its own order is in "index".
        for page in sorted(pages, key=lambda p: int(p.get("index") or 0)):
            info = (page.get("imageinfo") or [None])[0]
            if not info or info.get("mime") != "image/jpeg":
                continue
            meta = info.get("extmetadata") or {}
            credit = {
                "source": "Wikimedia Commons",
                "page": info.get("descriptionurl") or "",
                "author": _text((meta.get("Artist") or {}).get("value")),
                "licence": _text((meta.get("LicenseShortName") or {}).get("value"), 80),
            }
            at = str(info.get("thumburl") or info.get("url") or "")
            wanted.append((at, "picture", "", credit))
    return await _offer(service, client, "commons", wanted)


async def _artist_art(
    request: web.Request, source: str, topic: str, mbid: str, name: str
) -> list[dict[str, Any]]:
    """mbid: the MusicBrainz artist looked for, or "" for the name alone. name: the one typed,
    or "" while the sheet's own artist is looked for."""
    service, client = request.app[ART_KEY], request.app[CLIENT_KEY]
    keys = request.app[ARTISTS_KEY].keys.keys
    if source == "fanart":
        answer = await _json(
            client,
            f"{service.fanart}music/{mbid}",
            "fanart",
            headers={"api-key": str(keys.get("fanart"))},
        )
        kind = "artistthumb" if topic == "picture" else "artistbackground"
        images = sorted((answer or {}).get(kind) or [], key=lambda i: -int(i.get("likes") or 0))
        credit = {"source": "fanart.tv", "page": f"https://fanart.tv/artist/{mbid}"}
        wanted = [(str(i.get("url") or ""), topic, "", credit) for i in images]
        return await _offer(service, client, "fanart", wanted)
    if source == "web":
        entry = _artist(request, request.query.get("mbid", ""))
        own = entry["entry"]["name"] if isinstance(entry, dict) else ""
        # A name alone as it was typed, which may say more than a name.
        more = "musician" if topic == "picture" else "live concert"
        return await _web_offers(request, f"{name or own} {more}" if mbid else name, topic)
    if source == "theaudiodb":
        there = f"lookup/artist_mb/{mbid}" if mbid else f"search/artist/{quote(name, safe='')}"
        answer = await _json(
            client,
            f"{service.audiodb}{there}",
            "theaudiodb",
            headers={"X-API-KEY": str(keys.get("theaudiodb"))},
        )
        artist = next(iter(listed_in(answer)), {})
        page = (
            f"https://www.theaudiodb.com/artist/{artist['idArtist']}"
            if artist.get("idArtist")
            else ""
        )
        fields = (
            ("strArtistThumb",)
            if topic == "picture"
            else ("strArtistFanart", "strArtistFanart2", "strArtistFanart3")
        )
        credit = {"source": "TheAudioDB", "page": page}
        wanted = [(str(artist.get(f) or ""), topic, "", credit) for f in fields]
        return await _offer(service, client, "theaudiodb", wanted)
    base = _musicbrainz(request.app[ARTISTS_KEY].server())
    return await _commons_pictures(service, client, base, mbid, name)


def _looked_for(request: web.Request, own: str) -> tuple[str, str]:
    """Whom the sheet looks for: the artist it was opened for, or, once a name was typed, the
    MusicBrainz artist picked for it ("as") or that name alone."""
    name = " ".join(request.query.get("name", "").split())[:200]
    if not name:
        return own, ""
    other = request.query.get("as", "")
    return other if _UUID.match(other) else "", name


# What joins the names of a compound artist: each is offered to look for by itself.
_JOINED = re.compile(JOINED, re.IGNORECASE)


def names_in(name: str) -> list[str]:
    """The names a compound artist's is made of; none for a name of one."""
    parts = [p for p in dict.fromkeys(x.strip() for x in _JOINED.split(name)) if len(p) > 1]
    return parts if len(parts) > 1 else []


async def artist_names(request: web.Request) -> web.Response:
    """MusicBrainz's artists of a name, the nearest first, for whose pictures to look."""
    found = _artist(request, request.query.get("mbid", ""))
    if isinstance(found, web.Response):
        return found
    parts = names_in(found["entry"]["name"])
    name = " ".join(request.query.get("name", "").split())[:200]
    if not name:
        return web.json_response({"parts": parts, "artists": []})
    phrase = re.sub(r'(["\\])', r"\\\1", name)
    base = _musicbrainz(request.app[ARTISTS_KEY].server())
    try:
        answer = await _json(
            request.app[CLIENT_KEY],
            f"{base}artist",
            "musicbrainz",
            query=f'artist:"{phrase}" OR alias:"{phrase}"',
            limit="12",
            fmt="json",
        )
    except Unanswered as why:
        return refuse("unanswered", f"MusicBrainz {why}", 502)
    out = []
    for a in (answer or {}).get("artists") or []:
        if not _UUID.match(str(a.get("id") or "")):
            continue
        known = {str(x.get("name") or "") for x in a.get("aliases") or []} | {str(a.get("name"))}
        out.append(
            {
                "mbid": a["id"],
                "name": str(a.get("name") or ""),
                "about": ", ".join(
                    x
                    for x in (
                        str(a.get("disambiguation") or ""),
                        str(a.get("type") or ""),
                        str((a.get("area") or {}).get("name") or ""),
                        str((a.get("life-span") or {}).get("begin") or "")[:4],
                    )
                    if x
                ),
                "same": any(letters(k) == letters(name) for k in known if k),
            }
        )
    # Those of the very name first, as MusicBrainz ranks them; the others only where none is.
    same = [a for a in out if a["same"]]
    return web.json_response({"parts": parts, "artists": (same or out)[:6]})


async def artist_bios(request: web.Request) -> web.Response:
    """The biographies of another MusicBrainz artist, for the one the sheet was opened for."""
    found = _artist(request, request.query.get("mbid", ""))
    if isinstance(found, web.Response):
        return found
    other = request.query.get("as", "")
    if not _UUID.match(other) or SCHEDULER_KEY not in request.app:
        return refuse("artist", UNEXPECTED, 422)
    service = request.app[ARTISTS_KEY]
    params = service.params(found["library"]["id"])
    params["order"] = {"biography": params["order"]["biography"]}
    outcome, detail, _ = await request.app[SCHEDULER_KEY].ask("bios", "artists", other, params)
    if outcome != "done":
        return refuse("unanswered", "the biographies couldn’t be asked for. Try again later.", 502)
    bios = detail.get("bios") or []
    request.app[ART_KEY].bios[other] = bios
    return web.json_response({"bios": bios})


async def artist_sources(request: web.Request) -> web.Response:
    found = _artist(request, request.query.get("mbid", ""))
    if isinstance(found, web.Response):
        return found
    topic = request.query.get("topic", "")
    if topic not in TOPICS:
        return refuse("topic", UNEXPECTED, 422)
    request.app[ART_KEY].prune()
    who, _ = _looked_for(request, found["entry"]["mbid"])
    sources = _artist_sources(request, found["library"]["id"], topic, bool(who))
    entry = found["entry"]
    writes = list(files_of(topic, bool(entry.get("tracks")))) if entry["folder"] else []
    # Whose the ones in the artist's folder are: a choice doesn't replace the user's unasked.
    there = await asyncio.to_thread(
        alone,
        partial(whose, request.app[ARTISTS_KEY], found["library"], entry, topic),
        lambda _: {"own": [], "first": None, "error": UNREAD},
        log,
        "An artist's folder couldn't be looked at",
        found["library"]["id"],
        entry["mbid"],
    )
    return web.json_response({"sources": sources, "writes": writes, **there})


async def artist_art(request: web.Request) -> web.Response:
    """One service's pictures or backgrounds for an artist, or for whom the user looks in its
    place."""
    mbid = request.query.get("mbid", "")
    found = _artist(request, mbid)
    if isinstance(found, web.Response):
        return found
    topic, source = request.query.get("topic", ""), request.query.get("source", "")
    if topic not in TOPICS:
        return refuse("topic", UNEXPECTED, 422)
    who, name = _looked_for(request, mbid)
    sources = _artist_sources(request, found["library"]["id"], topic, bool(who))
    ready = {s["id"]: s for s in sources}
    if source not in ready:
        return refuse("source", UNEXPECTED, 422)
    if ready[source]["state"] != "ready":
        return refuse(ready[source]["state"], ready[source]["note"] + ".", 409)
    try:
        got = await _artist_art(request, source, topic, who, name)
    except Unanswered as why:
        return refuse("unanswered", str(why), 502)
    # The web's as its search ranks them: the largest there is seldom the one looked for.
    unread, refused = getattr(got, "unread", 0), getattr(got, "refused", 0)
    said = {**({"unread": unread} if unread else {}), **({"refused": refused} if refused else {})}
    return web.json_response({"candidates": got if source == "web" else _largest(got), **said})


async def _keep_artist(
    request: web.Request,
    found: dict[str, Any],
    topic: str,
    picture: dict[str, Any],
    asked: Mapping[str, Any],
) -> web.Response:
    """The picture chosen or uploaded, written at once into the artist's folder by the
    artist-files job, recorded for Put back (decision 0064); whatever else of the artist
    waits in the preview stays waiting. asked: with it, the biography chosen in the same go
    (bio, as), and whether the user's own pictures there give way (replace), kept for Put back;
    otherwise they stay, and the one chosen is kept in the curator."""
    service = request.app[ARTISTS_KEY]
    library, entry = found["library"], found["entry"]
    mbid, folder = entry["mbid"], str(entry["folder"] or "")
    replace = str(asked.get("replace")).lower() in ("true", "1")

    def beside() -> tuple[list[str], list[dict[str, Any]]]:
        """The user's own in the folder, and, as they may give way, what is kept of them."""
        own = whose(service, library, entry, topic)["own"]
        root = Path(library["folder"])
        return own, keep_own(root, folder, own, service.staging) if replace else []

    try:
        own, given = await asyncio.to_thread(beside)
    except OSError:
        return refuse("own", "your own pictures there couldn’t be read, so they stay.", 409)
    kept = service.artists.one(library["id"], mbid)
    if kept and kept["state"] == "writing":
        return refuse("state", BEING_WRITTEN, 409)
    detail = dict(kept["detail"]) if kept else {}
    detail["name"] = detail.get("name") or entry["name"]
    topics = [topic]
    if source := asked.get("bio"):
        other = asked.get("as")
        with_it = with_bio(service, detail, str(source), str(other) if other else None)
        if with_it is None:
            return refuse("not found", NO_BIO, 404)
        if other or (kept and bio_written(service, library["id"], mbid, kept)):
            topics.append("bio")
        detail = with_it
    # What the look-up found for this topic gives way to the choice; the rest still waits.
    detail["waiting"] = [t for t in waiting(detail, kept["state"] if kept else None) if t != topic]
    detail[topic] = picture
    # Chosen by hand: put back, it is gone rather than offered again in the preview.
    detail["by_hand"] = sorted({*(detail.get("by_hand") or []), topic})
    detail["write_error"] = None
    if given:
        detail["replaced"] = given_way(detail.get("replaced"), given)
    # Nothing is written beside them either, nor over one the curator wrote there before.
    stays = [] if replace else own
    if stays:
        topics.remove(topic)
    service.artists.keep(library["id"], mbid, "writing" if topics else "written", detail)
    now = service.artists.one(library["id"], mbid) or {}
    if topics:
        job: int | None = queue_files(service, library, [int(now["id"])], "write", topics, replace)
    else:
        shown = service.shown(library["id"]).items()
        albums = [f for f, a in shown if a["shown"] == mbid and a["in_library"]]
        job = queue_albums(service, library["id"], albums, "write")
    log.info(
        "A %s from %s chosen for artist %s is %s",
        topic,
        picture.get("source") or "a service",
        now.get("id"),
        "kept, beside the user's own in the folder" if stays else "being written",
        extra={"library": library["id"], "artist": now.get("id"), "job": job},
    )
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response(
        {
            "job": service.jobs.get(job) if job is not None else None,
            "artist": {"id": now.get("id"), "state": now.get("state")},
            # The user's own pictures that stay in the folder: nothing was written there.
            "own": stays,
        },
        status=202,
    )


async def choose_artist(request: web.Request) -> web.Response:
    body = await read_json(
        request,
        {"mbid": str, "topic": str, "id": str, "replace": bool, "bio": str, "as": str},
        optional=("replace", "bio", "as"),
    )
    found = _artist(request, body["mbid"])
    if isinstance(found, web.Response):
        return found
    if body["topic"] not in TOPICS:
        return refuse("topic", UNEXPECTED, 422)
    art = request.app[ART_KEY]
    path = await _whole(request, body["id"])
    if path is None:
        return _missing(request, body["id"])
    # Written as JPEG, whatever it came as: the names players look for end in .jpg.
    made = await art.as_jpeg(path.read_bytes())
    if made is None:
        return refuse("kind", "that picture doesn’t open. Choose another.", 422)
    data, size = made[0], made[1:]
    offered = art.offered.get(body["id"]) or {}
    credit = dict(offered.get("credit") or {})
    picture = {
        "staged": keep_picture(request.app[ARTISTS_KEY].staging, data),
        "bytes": len(data),
        "source": credit.get("source") or NAMES.get(str(offered.get("source")), ""),
        "page": credit.get("page") or "",
        "author": credit.get("author") or "",
        "licence": credit.get("licence") or "",
        "width": size[0],
        "height": size[1],
    }
    return await _keep_artist(request, found, body["topic"], picture, body)


async def upload_artist(request: web.Request) -> web.Response:
    """A picture from this device for an artist, written as JPEG."""
    found = _artist(request, request.query.get("mbid", ""))
    if isinstance(found, web.Response):
        return found
    topic = request.query.get("topic", "")
    if topic not in TOPICS:
        return refuse("topic", UNEXPECTED, 422)
    if request.content_type not in ("image/jpeg", "image/png", "image/webp"):
        return refuse("kind", "that file isn’t a JPEG, PNG or WebP picture. Choose one.", 415)
    data = bytearray()
    async for chunk in request.content.iter_chunked(65536):
        data += chunk
        if len(data) > LARGEST:
            return refuse(
                "size",
                f"that picture is larger than {LARGEST // (1024 * 1024)} MB. Choose a smaller one.",
                413,
            )
    made = await request.app[ART_KEY].as_jpeg(bytes(data))
    if made is None:
        return refuse("kind", "that file doesn’t open as a picture. Choose another.", 415)
    data, size = bytearray(made[0]), made[1:]
    picture = {
        "staged": keep_picture(request.app[ARTISTS_KEY].staging, made[0]),
        "bytes": len(data),
        "source": "Uploaded",
        "page": "",
        "author": "",
        "licence": "",
        "width": size[0],
        "height": size[1],
    }
    return await _keep_artist(request, found, topic, picture, request.query)


async def fetched(request: web.Request) -> web.StreamResponse:
    """A picture offered, from where the curator keeps it: the page shows pictures from the
    curator only."""
    key = request.match_info["key"]
    path = request.app[ART_KEY].cached(key) if _KEY.match(key) else None
    if path is None:
        return refuse("gone", "that picture isn’t kept any more. Look again.", 404)
    return web.FileResponse(
        path,
        headers={
            "Content-Type": "image/png" if path.suffix == ".png" else "image/jpeg",
            "Cache-Control": "private, max-age=86400",
        },
    )


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/album/art/sources", cover_sources)
    app.router.add_get(r"/api/libraries/{id:\d+}/album/art", cover_art)
    app.router.add_get(r"/api/libraries/{id:\d+}/album/art/file", cover_file)
    app.router.add_post(r"/api/libraries/{id:\d+}/album/art/choose", choose_cover)
    app.router.add_post(r"/api/libraries/{id:\d+}/album/art/write", write_cover)
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/art/names", artist_names)
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/art/bios", artist_bios)
    app.router.add_post("/api/find-art/address", fetch_address)
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/art/sources", artist_sources)
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/art", artist_art)
    app.router.add_post(r"/api/libraries/{id:\d+}/artists/art/choose", choose_artist)
    app.router.add_post(r"/api/libraries/{id:\d+}/artists/art/upload", upload_artist)
    app.router.add_get(r"/api/find-art/{key}", fetched)
