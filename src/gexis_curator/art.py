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

The screens ask for the services first, then each one's pictures on its own, so each says
when it has answered. Every picture offered is fetched once, through the limiter, from its
service's own image hosts, measured, and kept a day in /config/find-art; the screens see it
only from there, never from the service itself.

A cover chosen from the album's panel, or uploaded there, is written at once by an apply job
that writes only the cover, its undo record kept (decision 0064); opened from Edit, it is
handed back for Edit to save with its other changes. An artist's picture or background chosen
or uploaded is staged as a look-up's is, and written at once into the artist's folder by the
artist-files job, Commons' licence and author kept with it.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

from aiohttp import ClientError, ClientSession, ClientTimeout, web

from . import fanart, theaudiodb
from .apply import APPLY_KEY, queue_cover
from .applying import dimensions
from .artists import (
    ARTISTS_KEY,
    COMMONS,
    IMAGE_HOSTS,
    LARGEST,
    WIDTH,
    WIKIDATA,
    _musicbrainz,
    _text,
    album_artists,
    queue_files,
    waiting,
)
from .body import NO_ALBUM, NO_ARTIST, NO_LIBRARY, UNEXPECTED, album_is, read_json, refuse
from .editing import UPLOADS_KEY
from .editing import _cover as editing_cover
from .folders import COVER_IMAGES
from .jobs import SCHEDULER_KEY
from .library import SERVICE_KEY
from .outside import CLIENT_KEY
from .plugins import PLUGINS_KEY
from .proposals import MATCH_KEY
from .sources import SOURCES_KEY, order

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
}
KEYED = {"fanart": "fanart", "theaudiodb": "theaudiodb"}
# How many pictures a service offers at most, and how long a fetched one is kept.
MOST = 8
KEPT = 24 * 3600
_KEY = re.compile(r"^[0-9a-f]{32}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_QID = re.compile(r"^Q\d+$")
TOPICS = ("picture", "background")


class Unanswered(Exception):
    """A service couldn't be asked, or refused: its message is the rest of a sentence the
    screens begin with the service's name (decision 0061)."""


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
    # What each picture offered was, by its key: its service, kind and credit.
    offered: dict[str, dict[str, Any]] = field(default_factory=dict)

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
    """A service's JSON answer; None when it has nothing (404)."""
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
            if response.status != 200:
                raise Unanswered(
                    f"answered with an error (HTTP {response.status}). Try again later."
                )
            return await response.json(content_type=None)
    except ClientError, TimeoutError:
        raise Unanswered("couldn’t be reached. Try again later.") from None
    except ValueError:
        raise Unanswered("gave an answer the curator can’t read. Try again later.") from None


async def _picture(service: ArtService, client: ClientSession, url: str) -> dict[str, Any] | None:
    """A picture offered, fetched once and kept a day: its key, size and bytes; None when it
    isn't a JPEG or PNG on its service's own hosts, or is too large."""
    if not service.allowed(url):
        return None
    key = hashlib.sha256(url.encode()).hexdigest()[:32]
    path = service.cached(key)
    if path is None:
        try:
            async with client.get(url, timeout=ClientTimeout(total=60)) as response:
                if response.status != 200 or not service.allowed(str(response.url)):
                    return None
                data = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    data += chunk
                    if len(data) > LARGEST:
                        return None
        except ClientError, TimeoutError:
            return None
        if dimensions(bytes(data)) is None:
            return None
        ext = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpg"
        service.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = service.cache / f"{key}.{ext}"
        part = path.with_suffix(".part")
        part.write_bytes(bytes(data))
        part.replace(path)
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
    """Each picture wanted, (address, kind, note, credit), fetched and described."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for url, kind, note, credit in wanted:
        if url in seen or len(out) >= MOST:
            continue
        seen.add(url)
        found = await _picture(service, client, url)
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


# ── Covers ────────────────────────────────────────────────────────────────────────────


def _ids(album: dict[str, Any]) -> tuple[str | None, str | None]:
    """The album's MusicBrainz release and release group, as most of its files carry them."""

    def most(field_name: str) -> str | None:
        found = Counter(
            str(f["tags"].get(field_name) or "")
            for f in album["files"]
            if not f.get("error") and f["tags"].get(field_name)
        )
        value = found.most_common(1)[0][0] if found else ""
        return value if _UUID.match(value) else None

    return most("mb_albumid"), most("mb_releasegroupid")


def _release(
    request: web.Request, library: int, album: dict[str, Any]
) -> tuple[str | None, str | None]:
    """The release and release group covers are looked for by: the ones waiting in the
    preview for the album, which applying writes, else the ones its files carry. An album
    matched but not yet applied has no IDs in its files (George's rc.13 findings)."""
    waiting = request.app[MATCH_KEY].proposals.find(library, album["folder"])
    chosen = (waiting or {}).get("chosen") or {}
    release = str(chosen.get("release") or "")
    if not _UUID.match(release):
        return _ids(album)
    group = next(
        (
            str(c.get("release_group") or "")
            for c in (waiting or {}).get("candidates") or []
            if str(c.get("release")) == release
        ),
        "",
    )
    in_files, files_group = _ids(album)
    if not _UUID.match(group):
        group = (files_group or "") if in_files == release else ""
    return release, group or None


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
    return out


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


def _here(root: Path, album: dict[str, Any]) -> list[dict[str, Any]]:
    """The pictures in the album's own folder: chosen, they are used from where they are."""
    here = root / album["folder"]
    out = []
    try:
        names = sorted(os.listdir(here))
    except OSError:
        return []
    for name in names:
        path = here / name
        if name.startswith(".") or Path(name).suffix.lower() not in COVER_IMAGES:
            continue
        try:
            with path.open("rb") as f:
                size = dimensions(f.read(262144))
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
    library = libraries.get(int(request.match_info["id"]))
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


async def cover_art(request: web.Request) -> web.Response:
    """One service's covers for an album."""
    found = _album(request, request.query.get("folder", ""))
    if isinstance(found, web.Response):
        return found
    library, album = found["library"], found["album"]
    source = request.query.get("source", "")
    if source == "here":
        here = await asyncio.to_thread(_here, Path(library["folder"]), album)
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
        if source == "caa":
            got = await _caa(service, client, release, group)
        elif source == "fanart":
            got = await _fanart_covers(service, client, str(group), str(keys.get("fanart")))
        else:
            got = await _audiodb_covers(service, client, str(group), str(keys.get("theaudiodb")))
    except Unanswered as why:
        return refuse("unanswered", str(why), 502)
    return web.json_response({"candidates": _largest(got)})


async def cover_file(request: web.Request) -> web.StreamResponse:
    """A picture in the album's own folder, for the grid."""
    found = _album(request, request.query.get("folder", ""))
    if isinstance(found, web.Response):
        return found
    name = request.query.get("name", "")
    path = Path(found["library"]["folder"]) / found["album"]["folder"] / name
    if (
        "/" in name
        or name.startswith(".")
        or Path(name).suffix.lower() not in COVER_IMAGES
        or not path.is_file()
    ):
        return refuse("not found", "that picture isn’t there any more.", 404)
    return web.FileResponse(path, headers={"Cache-Control": "private, max-age=300"})


async def _chosen_cover(
    request: web.Request, library: dict[str, Any], album: dict[str, Any], chosen: str
) -> dict[str, Any] | web.Response:
    """The cover chosen, as Edit takes it: a picture in the album's folder by its path, or
    one fetched copied into the uploads folder, as one uploaded from a browser is."""
    if chosen.startswith("here-"):
        for c in await asyncio.to_thread(_here, Path(library["folder"]), album):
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
    path = service.cached(chosen) if _KEY.match(chosen) else None
    if path is None:
        return refuse("gone", "that picture isn’t kept any more. Look again.", 409)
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
    library = service.libraries.get(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if not _UUID.match(mbid):
        return refuse("not found", NO_ARTIST, 404)
    entry = album_artists(service.libraries.credited(library["id"])).get(mbid)
    if entry is None:
        return refuse("not found", NO_ARTIST, 404)
    return {"library": library, "entry": entry}


def _artist_sources(request: web.Request, library: int, topic: str) -> list[dict[str, Any]]:
    keys = request.app[ARTISTS_KEY].keys.keys
    out = []
    for source in order(request.app[SOURCES_KEY].of_library(library))[topic]:
        sid = source["id"]
        state, note = "ready", ""
        if not source["on"]:
            state, note = "off", "switched off in the library’s profile, in Settings → Profiles"
        elif sid in KEYED and not keys.get(KEYED[sid]):
            state, note = "no key", "no key: add one in Settings → Services and keys"
        out.append({"id": sid, "name": NAMES[sid], "state": state, "note": note})
    return out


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
    service: ArtService, client: ClientSession, base: str, mbid: str
) -> list[dict[str, Any]]:
    wanted: list[tuple[str, str, str, dict[str, Any] | None]] = []
    for file in await _commons_files(service, client, base, mbid):
        answer = await _json(
            client,
            service.commons,
            "commons",
            action="query",
            titles=f"File:{file}",
            prop="imageinfo",
            iiprop="url|size|mime|extmetadata",
            iiurlwidth=str(WIDTH),
            format="json",
        )
        pages = list(((answer or {}).get("query") or {}).get("pages", {}).values())
        info = (pages[0].get("imageinfo") or [None])[0] if pages else None
        if not info or info.get("mime") != "image/jpeg":
            continue
        meta = info.get("extmetadata") or {}
        credit = {
            "source": "Wikimedia Commons",
            "page": info.get("descriptionurl") or "",
            "author": _text((meta.get("Artist") or {}).get("value")),
            "licence": _text((meta.get("LicenseShortName") or {}).get("value"), 80),
        }
        wanted.append((str(info.get("thumburl") or info.get("url") or ""), "picture", "", credit))
    return await _offer(service, client, "commons", wanted)


async def _artist_art(
    request: web.Request, source: str, topic: str, mbid: str
) -> list[dict[str, Any]]:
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
    if source == "theaudiodb":
        answer = await _json(
            client,
            f"{service.audiodb}lookup/artist_mb/{mbid}",
            "theaudiodb",
            headers={"X-API-KEY": str(keys.get("theaudiodb"))},
        )
        listed = (answer or {}).get("lookup") or []
        artist = listed[0] if listed and isinstance(listed[0], dict) else {}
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
    return await _commons_pictures(service, client, base, mbid)


async def artist_sources(request: web.Request) -> web.Response:
    found = _artist(request, request.query.get("mbid", ""))
    if isinstance(found, web.Response):
        return found
    topic = request.query.get("topic", "")
    if topic not in TOPICS:
        return refuse("topic", UNEXPECTED, 422)
    request.app[ART_KEY].prune()
    return web.json_response({"sources": _artist_sources(request, found["library"]["id"], topic)})


async def artist_art(request: web.Request) -> web.Response:
    """One service's pictures or backgrounds for an artist: JPEGs only, as the names players
    look for in an artist's folder end in .jpg."""
    mbid = request.query.get("mbid", "")
    found = _artist(request, mbid)
    if isinstance(found, web.Response):
        return found
    topic, source = request.query.get("topic", ""), request.query.get("source", "")
    if topic not in TOPICS:
        return refuse("topic", UNEXPECTED, 422)
    ready = {s["id"]: s for s in _artist_sources(request, found["library"]["id"], topic)}
    if source not in ready:
        return refuse("source", UNEXPECTED, 422)
    if ready[source]["state"] != "ready":
        return refuse(ready[source]["state"], ready[source]["note"] + ".", 409)
    try:
        got = await _artist_art(request, source, topic, mbid)
    except Unanswered as why:
        return refuse("unanswered", str(why), 502)
    return web.json_response({"candidates": _largest([c for c in got if not c["png"]])})


def _keep_artist(
    request: web.Request, found: dict[str, Any], topic: str, picture: dict[str, Any]
) -> web.Response:
    """The picture chosen or uploaded, written at once into the artist's folder by the
    artist-files job, recorded for Put back (decision 0064); whatever else of the artist
    waits in the preview stays waiting."""
    service = request.app[ARTISTS_KEY]
    library, entry = found["library"], found["entry"]
    kept = service.artists.all(library["id"]).get(entry["mbid"])
    if kept and kept["state"] == "writing":
        return refuse(
            "state", "that artist’s files are being written now: wait for it to finish.", 409
        )
    detail = dict(kept["detail"]) if kept else {}
    detail["name"] = detail.get("name") or entry["name"]
    # What the look-up found for this topic gives way to the choice; the rest still waits.
    detail["waiting"] = [t for t in waiting(detail, kept["state"] if kept else None) if t != topic]
    detail[topic] = picture
    # Chosen by hand: put back, it is gone rather than offered again in the preview.
    detail["by_hand"] = sorted({*(detail.get("by_hand") or []), topic})
    detail["write_error"] = None
    service.artists.keep(library["id"], entry["mbid"], "writing", detail)
    now = service.artists.all(library["id"]).get(entry["mbid"]) or {}
    job = queue_files(service, library, [int(now["id"])], "write", [topic])
    log.info(
        "A %s from %s chosen for artist %s is being written",
        topic,
        picture.get("source") or "a service",
        now.get("id"),
        extra={"library": library["id"], "artist": now.get("id"), "job": job},
    )
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response(
        {"job": service.jobs.get(job), "artist": {"id": now.get("id"), "state": "writing"}},
        status=202,
    )


def _stage(staging: Path, data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    staging.mkdir(parents=True, exist_ok=True)
    target = staging / f"{digest}.jpg"
    if not target.exists():
        part = target.with_suffix(".part")
        part.write_bytes(data)
        part.replace(target)
    return target.name


async def choose_artist(request: web.Request) -> web.Response:
    body = await read_json(request, {"mbid": str, "topic": str, "id": str})
    found = _artist(request, body["mbid"])
    if isinstance(found, web.Response):
        return found
    if body["topic"] not in TOPICS:
        return refuse("topic", UNEXPECTED, 422)
    if found["entry"]["folder"] is None and not found["entry"].get("shared"):
        return refuse(
            "folder",
            "this artist has no folder of its own holding only its albums, where its pictures "
            "are written. Put its albums in one first.",
            409,
        )
    art = request.app[ART_KEY]
    path = art.cached(body["id"]) if _KEY.match(body["id"]) else None
    if path is None:
        return refuse("gone", "that picture isn’t kept any more. Look again.", 409)
    data = path.read_bytes()
    size = dimensions(data)
    if size is None or not data.startswith(b"\xff\xd8"):
        return refuse("kind", "an artist’s pictures are written as JPEG. Choose a JPEG.", 422)
    offered = art.offered.get(body["id"]) or {}
    credit = dict(offered.get("credit") or {})
    picture = {
        "staged": _stage(request.app[ARTISTS_KEY].staging, data),
        "bytes": len(data),
        "source": credit.get("source") or NAMES.get(str(offered.get("source")), ""),
        "page": credit.get("page") or "",
        "author": credit.get("author") or "",
        "licence": credit.get("licence") or "",
        "width": size[0],
        "height": size[1],
    }
    return _keep_artist(request, found, body["topic"], picture)


async def upload_artist(request: web.Request) -> web.Response:
    """A picture from this device for an artist: a JPEG, waiting in the preview."""
    found = _artist(request, request.query.get("mbid", ""))
    if isinstance(found, web.Response):
        return found
    topic = request.query.get("topic", "")
    if topic not in TOPICS:
        return refuse("topic", UNEXPECTED, 422)
    if found["entry"]["folder"] is None and not found["entry"].get("shared"):
        return refuse(
            "folder",
            "this artist has no folder of its own holding only its albums, where its pictures "
            "are written. Put its albums in one first.",
            409,
        )
    if request.content_type != "image/jpeg":
        return refuse("kind", "an artist’s pictures are written as JPEG. Choose a JPEG.", 415)
    data = bytearray()
    async for chunk in request.content.iter_chunked(65536):
        data += chunk
        if len(data) > LARGEST:
            return refuse(
                "size",
                f"that picture is larger than {LARGEST // (1024 * 1024)} MB. Choose a smaller one.",
                413,
            )
    size = dimensions(bytes(data))
    if size is None or not data.startswith(b"\xff\xd8"):
        return refuse("kind", "an artist’s pictures are written as JPEG. Choose a JPEG.", 415)
    picture = {
        "staged": _stage(request.app[ARTISTS_KEY].staging, bytes(data)),
        "bytes": len(data),
        "source": "Uploaded",
        "page": "",
        "author": "",
        "licence": "",
        "width": size[0],
        "height": size[1],
    }
    return _keep_artist(request, found, topic, picture)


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
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/art/sources", artist_sources)
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/art", artist_art)
    app.router.add_post(r"/api/libraries/{id:\d+}/artists/art/choose", choose_artist)
    app.router.add_post(r"/api/libraries/{id:\d+}/artists/art/upload", upload_artist)
    app.router.add_get(r"/api/find-art/{key}", fetched)
