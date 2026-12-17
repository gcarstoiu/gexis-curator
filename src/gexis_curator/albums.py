# SPDX-License-Identifier: GPL-3.0-or-later
"""The Library page (Phase 12, decision 0040): every album of a library as the last check
read it, one album with its tracks, its cover, and a search through track titles and file
names. Everything here is read from the index; only a cover embedded in a file is read
from the file itself.
"""

from __future__ import annotations

import asyncio
import os
from collections import OrderedDict
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, web
from mediafile import ImageType, MediaFile, UnreadableFileError

from .library import AUDIO
from .outside import CLIENT_KEY
from .proposals import MATCH_KEY, MatchService
from .tags import EDIT_ALBUM, EDIT_TRACK, read_album

# A search lists at most this many albums found by a track title or file name.
FOUND = 500


def _service(request: web.Request) -> tuple[MatchService, dict[str, Any] | None]:
    service = request.app[MATCH_KEY]
    return service, service.libraries.get(int(request.match_info["id"]))


def listed(
    service: MatchService,
    library: int,
    lyrics: Mapping[str, dict[str, Any]] | None = None,
    sound: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Each album as the page lists it: its kept summary, cover file, when it came in,
    what matching made of it, and, for the filters (decision 0053), what the lyrics
    look-up and the sound analysis found and when the curator last wrote it."""
    named = service.libraries.named(library)
    covers = service.libraries.covers(library)
    briefs = {p["folder"]: p for p in service.proposals.briefs(library)}
    lyrics, sound = lyrics or {}, sound or {}
    out = []
    for folder, summary in sorted(named.items()):
        cover, added = covers.get(folder, (None, None))
        brief = briefs.get(folder)
        out.append(
            {
                "folder": folder,
                **summary,
                "cover_file": cover,
                "added": added,
                "state": brief["state"] if brief else None,
                "proposal": brief["id"] if brief else None,
                # Whether matching found any release for it: "No release found" if not.
                "found": bool(brief and brief["brief"].get("top")),
                "looked": lyrics.get(folder),
                "analysed": sound.get(folder),
                "written": brief["updated"] if brief and brief["state"] == "applied" else None,
            }
        )
    return out


async def list_albums(request: web.Request) -> web.Response:
    service, library = _service(request)
    if library is None:
        return web.json_response({"error": "not found"}, status=404)
    # Imported here: both modules build on this one's neighbours.
    from .lyrics import LYRICS_KEY
    from .sound import SOUND_KEY

    lyrics, sound = request.app.get(LYRICS_KEY), request.app.get(SOUND_KEY)

    def gather() -> list[dict[str, Any]]:
        return listed(
            service,
            library["id"],
            lyrics.lyrics.looked(library["id"]) if lyrics else None,
            sound.sound.states(library["id"]) if sound else None,
        )

    albums = await asyncio.to_thread(gather)
    return web.json_response({"albums": albums})


def searched(service: MatchService, library: int, text: str) -> dict[str, str]:
    """Albums with a track title or file name holding the text, each with the first
    such track, as "Track 3: Neon" or "File: 03 neon.mp3"."""
    wanted = text.casefold()
    found: dict[str, str] = {}
    rows = service.libraries.conn.execute(
        "SELECT folder, name, json_extract(tags, '$.title'), json_extract(tags, '$.track')"
        " FROM files WHERE library_id = ? ORDER BY folder, name",
        (library,),
    )
    for folder, name, title, track in rows:
        if folder in found:
            continue
        if title and wanted in str(title).casefold():
            found[folder] = f"Track {track}: {title}" if track else f"Track: {title}"
        elif wanted in name.casefold():
            found[folder] = f"File: {name}"
        if len(found) >= FOUND:
            break
    return found


async def search_albums(request: web.Request) -> web.Response:
    service, library = _service(request)
    if library is None:
        return web.json_response({"error": "not found"}, status=404)
    text = request.query.get("q", "").strip()
    if len(text) < 2:
        return web.json_response({"found": {}})
    found = await asyncio.to_thread(searched, service, library["id"], text)
    return web.json_response({"found": found})


def _folder(service: MatchService, library: dict[str, Any], folder: str) -> Path | None:
    """An album folder the index holds, inside the library's own folder."""
    if folder not in service.libraries.covers(library["id"]):
        return None
    root = Path(os.path.realpath(library["folder"]))
    path = Path(os.path.realpath(root / folder))
    return path if path == root or root in path.parents else None


async def show_album(request: web.Request) -> web.Response:
    """One album: its tracks as the index has them, its cover, and its proposal."""
    service, library = _service(request)
    if library is None:
        return web.json_response({"error": "not found"}, status=404)
    folder = request.query.get("folder", "")
    album = service.libraries.album(library["id"], folder)
    if album is None:
        return web.json_response({"error": "not found"}, status=404)
    named = service.libraries.named(library["id"]).get(folder, {})
    cover, added = service.libraries.covers(library["id"]).get(folder, (None, None))
    found = service.proposals.find(library["id"], folder)
    left = service.libraries.ignored(library["id"]).get(folder, set())
    keep = ("title", "artist", "albumartist", "album", "track", "disc", "year", "genre")
    return web.json_response(
        {
            "folder": folder,
            "path": str(Path(library["folder"]) / folder),
            **named,
            "cover_file": cover,
            "added": added,
            "files": [
                {
                    "name": f["name"],
                    "format": f["format"],
                    "length": f["length"],
                    "images": f["images"],
                    "error": f["error"],
                    # Left as it is (Phase 12): matching and editing skip it.
                    "ignored": f["name"] in left,
                    "tags": {k: v for k, v in f["tags"].items() if k in keep},
                }
                for f in album["files"]
            ],
            "proposal": {
                "id": found["id"],
                "state": found["state"],
                "found": bool(found["candidates"]),
                "error": found["detail"].get("error") or found["detail"].get("pick_error"),
            }
            if found
            else None,
        }
    )


async def album_tags(request: web.Request) -> web.Response:
    """Every tag of an album's files, read from the files now (Phase 14, decision 0042), and
    which fields can be edited for the album and for each track."""
    service, library = _service(request)
    if library is None:
        return web.json_response({"error": "not found"}, status=404)
    folder = request.query.get("folder", "")
    album = service.libraries.album(library["id"], folder)
    if album is None:
        return web.json_response({"error": "not found"}, status=404)
    names = [f["name"] for f in album["files"]]
    files = await asyncio.to_thread(read_album, Path(library["folder"]) / folder, names)
    return web.json_response(
        {"files": files, "editable": {"album": list(EDIT_ALBUM), "track": list(EDIT_TRACK)}}
    )


def _embedded(folder: Path) -> tuple[bytes, str] | None:
    """The front cover embedded in the album's first file that has one."""
    for name in sorted(os.listdir(folder)):
        path = folder / name
        if name.startswith(".") or path.suffix.lower() not in AUDIO or not path.is_file():
            continue
        try:
            images = MediaFile(str(path)).images or []
        except OSError, UnreadableFileError:
            continue
        if images:
            front = [i for i in images if i.type == ImageType.front] or images
            data = front[0].data
            kind = "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
            return data, kind
    return None


async def album_cover(request: web.Request) -> web.StreamResponse:
    """The album's cover: the folder's cover file, else the one embedded in its files."""
    service, library = _service(request)
    if library is None:
        return web.json_response({"error": "not found"}, status=404)
    folder = request.query.get("folder", "")
    path = _folder(service, library, folder)
    if path is None or not path.is_dir():
        return web.json_response({"error": "not found"}, status=404)
    cover, _added = service.libraries.covers(library["id"])[folder]
    headers = {"Cache-Control": "private, max-age=300"}
    if cover and (path / cover).is_file():
        return web.FileResponse(path / cover, headers=headers)
    embedded = await asyncio.to_thread(_embedded, path)
    if embedded is None:
        return web.json_response({"error": "no cover"}, status=404)
    data, kind = embedded
    return web.Response(body=data, content_type=kind, headers=headers)


# The Cover Art Archive's thumbnails come from its own hosts and the Internet Archive's;
# none other is fetched for a proposal's cover (George, 16 December 2026: the preview
# showed no covers, and the page may load images from the curator only).
COVER_HOSTS = ("coverartarchive.org", "archive.org", "assets.fanart.tv", "theaudiodb.com")
THUMBNAIL = 8 * 1024 * 1024
# Thumbnails kept in memory, so opening an album again asks nothing more.
KEPT = 64
_thumbnails: OrderedDict[str, tuple[bytes, str]] = OrderedDict()


def _cover_host(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme in ("http", "https") and any(
        host == h or host.endswith("." + h) for h in COVER_HOSTS
    )


async def fetch_thumbnail(client: ClientSession, url: str) -> tuple[bytes, str] | None:
    """A cover's thumbnail through the service's client: its turn for each host, and the
    curator named in the User-Agent. None when it can't be had."""
    try:
        async with client.get(url) as response:
            if response.status != 200 or not _cover_host(str(response.url)):
                return None
            kind = response.content_type
            if kind not in ("image/jpeg", "image/png"):
                return None
            data = await response.content.read(THUMBNAIL + 1)
            return (data, kind) if len(data) <= THUMBNAIL else None
    except ClientError, TimeoutError:
        return None


async def proposal_cover(request: web.Request) -> web.StreamResponse:
    """The cover an album in the preview would get: the Cover Art Archive's thumbnail,
    fetched by the service, or the image chosen by hand."""
    service = request.app[MATCH_KEY]
    found = service.proposals.get(int(request.match_info["pid"]))
    chosen = (found or {}).get("chosen") or {}
    headers = {"Cache-Control": "private, max-age=3600"}
    cover = chosen.get("cover") or {}
    url = cover.get("thumbnail") or cover.get("url") or ""
    if url and _cover_host(url):
        if url not in _thumbnails:
            fetched = await fetch_thumbnail(request.app[CLIENT_KEY], url)
            if fetched is None:
                return web.json_response({"error": "unavailable"}, status=502)
            _thumbnails[url] = fetched
            while len(_thumbnails) > KEPT:
                _thumbnails.popitem(last=False)
        _thumbnails.move_to_end(url)
        data, kind = _thumbnails[url]
        return web.Response(body=data, content_type=kind, headers=headers)
    return web.json_response({"error": "no cover"}, status=404)


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/proposals/{pid:\d+}/cover", proposal_cover)
    app.router.add_get(r"/api/libraries/{id:\d+}/albums", list_albums)
    app.router.add_get(r"/api/libraries/{id:\d+}/albums/search", search_albums)
    app.router.add_get(r"/api/libraries/{id:\d+}/album", show_album)
    app.router.add_get(r"/api/libraries/{id:\d+}/album/cover", album_cover)
    app.router.add_get(r"/api/libraries/{id:\d+}/album/tags", album_tags)
