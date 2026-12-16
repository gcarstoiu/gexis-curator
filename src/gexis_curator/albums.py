# SPDX-License-Identifier: GPL-3.0-or-later
"""The Library page (Phase 12, decision 0040): every album of a library as the last check
read it, one album with its tracks, its cover, and a search through track titles and file
names. Everything here is read from the index; only a cover embedded in a file is read
from the file itself.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

from aiohttp import web
from mediafile import ImageType, MediaFile, UnreadableFileError

from .library import AUDIO
from .proposals import MATCH_KEY, MatchService

# A search lists at most this many albums found by a track title or file name.
FOUND = 500


def _service(request: web.Request) -> tuple[MatchService, dict[str, Any] | None]:
    service = request.app[MATCH_KEY]
    return service, service.libraries.get(int(request.match_info["id"]))


def listed(service: MatchService, library: int) -> list[dict[str, Any]]:
    """Each album as the page lists it: its kept summary, cover file, when it came in,
    and what matching made of it."""
    named = service.libraries.named(library)
    covers = service.libraries.covers(library)
    briefs = {p["folder"]: p for p in service.proposals.briefs(library)}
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
            }
        )
    return out


async def list_albums(request: web.Request) -> web.Response:
    service, library = _service(request)
    if library is None:
        return web.json_response({"error": "not found"}, status=404)
    albums = await asyncio.to_thread(listed, service, library["id"])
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


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/albums", list_albums)
    app.router.add_get(r"/api/libraries/{id:\d+}/albums/search", search_albums)
    app.router.add_get(r"/api/libraries/{id:\d+}/album", show_album)
    app.router.add_get(r"/api/libraries/{id:\d+}/album/cover", album_cover)
