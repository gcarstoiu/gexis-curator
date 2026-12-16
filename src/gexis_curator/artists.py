# SPDX-License-Identifier: GPL-3.0-or-later
"""Artist pictures and biographies (Phase 15, S7; decision 0044).

An album artist's picture and biography are looked up by its MusicBrainz artist, and wait
in the preview until they are written into the artist's own folder in the library, where
Lyrion, Gexis Player, Jellyfin and Plex look for them (S7 research, 16 December 2026):
`folder.jpg` and `artist.jpg` (the same picture), `fanart.jpg` (a background, from fanart.tv
only) and `artist.nfo` (Kodi's format: the facts, the biography and its credits).

Sources, each with its licence kept and shown:
- MusicBrainz, the user's mirror when one is set: the facts (CC0), and the artist's links;
- fanart.tv, with the user's key: pictures and backgrounds;
- Wikimedia Commons, through MusicBrainz's image link or Wikidata: pictures, each with its
  own licence and author;
- Wikipedia, through Wikidata: the biography, the article's first paragraph (CC BY-SA 4.0).

An artist's folder is the one folder of the library that holds that artist's albums and no
one else's; an artist without one is left out until its albums are in one. Only JPEG
pictures are taken, since the names players look for end in .jpg.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from aiohttp import web

from . import fanart, theaudiodb
from .body import read_json
from .jobs import SCHEDULER_KEY, Hooks, Jobs, plain
from .keys import KeyService
from .library import Libraries
from .outside import USER_AGENT
from .settings import Settings
from .slots import SlotClient
from .sources import used

MUSICBRAINZ = "https://musicbrainz.org/ws/2/"
WIKIDATA = "https://www.wikidata.org/wiki/Special:EntityData/{}.json"
COMMONS = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA = "https://en.wikipedia.org/api/rest_v1/page/summary/{}"
# The files written into an artist's folder.
PICTURES = ("folder.jpg", "artist.jpg")
BACKGROUND = "fanart.jpg"
NFO = "artist.nfo"
FILES = (*PICTURES, BACKGROUND, NFO)
# A picture larger than this isn't taken; fanart.tv's portraits are 1000 × 1000.
LARGEST = 12 * 1024 * 1024
WIDTH = 1000
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_QID = re.compile(r"^Q\d+$")


class Failed(Exception):
    """A service couldn't be asked; the artist is tried again next time."""


# The worker's side ------------------------------------------------------------------


def _get(session: Any, url: str, **kwargs: Any) -> Any:
    try:
        return session.get(url, timeout=30, **kwargs)
    except Exception as error:  # requests' errors, without importing requests here
        raise Failed(f"{url.split('/')[2]} couldn't be reached ({type(error).__name__})") from None


def _json(session: Any, url: str, missing: bool = False, **kwargs: Any) -> Any:
    """A JSON answer; None for a 404 when missing is allowed."""
    response = _get(session, url, **kwargs)
    if response.status_code == 404 and missing:
        return None
    if response.status_code != 200:
        raise Failed(f"{url.split('/')[2]} answered HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError:
        raise Failed(f"{url.split('/')[2]} gave an answer that isn't JSON") from None


def _text(value: Any, longest: int = 300) -> str:
    """Commons' credits come as HTML: their text, on one line."""
    out = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    return " ".join(out.split())[:longest]


# Pictures are fetched only from the three services' own image hosts, whatever an answer
# points at.
IMAGE_HOSTS = ("fanart.tv", "theaudiodb.com", "wikimedia.org")


def _stage(session: Any, url: str, staging: Path) -> dict[str, Any] | None:
    """Download a JPEG into the staging folder, named by its checksum; None if it isn't
    one, is too large, or isn't on one of the services' image hosts."""
    host = url.split("/")[2].lower() if url.startswith("https://") else ""
    if not any(host == h or host.endswith("." + h) for h in IMAGE_HOSTS):
        return None
    response = _get(session, url, stream=True)
    if response.status_code != 200:
        return None
    kind = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
    if kind not in ("image/jpeg", "image/jpg"):
        return None
    data = b""
    for chunk in response.iter_content(65536):
        data += chunk
        if len(data) > LARGEST:
            return None
    if not data.startswith(b"\xff\xd8"):
        return None
    digest = hashlib.sha256(data).hexdigest()
    staging.mkdir(parents=True, exist_ok=True)
    target = staging / f"{digest}.jpg"
    if not target.exists():
        part = target.with_suffix(".part")
        part.write_bytes(data)
        part.replace(target)
    return {"staged": target.name, "bytes": len(data)}


def _musicbrainz(server: Mapping[str, Any] | None) -> str:
    if not server:
        return MUSICBRAINZ
    return f"{'https' if server.get('https') else 'http'}://{server['host']}/ws/2/"


def _commons(session: Any, file: str, staging: Path) -> dict[str, Any] | None:
    """A Commons picture, its author and licence, at most 1000 pixels wide."""
    answer = _json(
        session,
        COMMONS,
        params={
            "action": "query",
            "titles": f"File:{file}",
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": WIDTH,
            "format": "json",
        },
    )
    pages = list(((answer or {}).get("query") or {}).get("pages", {}).values())
    info = (pages[0].get("imageinfo") or [None])[0] if pages else None
    if not info or info.get("mime") != "image/jpeg":
        return None
    staged = _stage(session, info.get("thumburl") or info["url"], staging)
    if staged is None:
        return None
    meta = info.get("extmetadata") or {}
    return {
        **staged,
        "source": "Wikimedia Commons",
        "page": info.get("descriptionurl") or "",
        "author": _text((meta.get("Artist") or {}).get("value")),
        "licence": _text((meta.get("LicenseShortName") or {}).get("value"), 80),
        "width": info.get("thumbwidth") or info.get("width"),
        "height": info.get("thumbheight") or info.get("height"),
    }


def look_up(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """An artists unit: one album artist's facts, and its picture, background and biography,
    each from the first source in the user's order that has one (sources.py). A source that
    couldn't be asked is passed over; when nothing was found and one couldn't be asked, the
    artist fails, to be tried again."""
    from .matching import _session, install_hook

    install_hook(slots, str(params["user_agent"]))
    session = _session()
    if not _UUID.match(subject):
        return {"state": "nothing", "reason": "not a MusicBrainz artist"}
    staging = Path(params["staging"])
    order: Mapping[str, list[str]] = params.get("order") or {}
    keys: Mapping[str, str | None] = params.get("keys") or {}
    artist = _json(
        session,
        f"{_musicbrainz(params.get('musicbrainz'))}artist/{subject}",
        missing=True,
        params={"inc": "url-rels", "fmt": "json"},
    )
    if artist is None:
        return {"state": "nothing", "reason": "MusicBrainz doesn't know this artist"}
    span = artist.get("life-span") or {}
    facts = {
        "name": artist.get("name") or "",
        "sort": artist.get("sort-name") or "",
        "type": artist.get("type") or "",
        "gender": artist.get("gender") or "",
        "area": (artist.get("area") or {}).get("name") or "",
        "begin": span.get("begin") or "",
        "end": span.get("end") or "",
        "disambiguation": artist.get("disambiguation") or "",
    }
    files: list[str] = []
    qid = None
    for rel in artist.get("relations") or []:
        target = str((rel.get("url") or {}).get("resource") or "")
        if rel.get("type") == "image" and "commons.wikimedia.org/wiki/File:" in target:
            files.append(target.split("/wiki/File:", 1)[1].replace("_", " "))
        if rel.get("type") == "wikidata":
            found = target.rstrip("/").rsplit("/", 1)[-1]
            qid = found if _QID.match(found) else None

    # Each service is asked at most once, and only when its turn comes.
    asked: dict[str, Any] = {}
    errors: list[str] = []

    def ask(name: str, get: Callable[[], Any]) -> Any:
        if name not in asked:
            try:
                asked[name] = get()
            except Failed as error:
                errors.append(str(error))
                asked[name] = None
        return asked[name]

    def wikidata() -> dict[str, Any]:
        if not qid:
            return {}
        entity = (_json(session, WIKIDATA.format(qid), missing=True) or {}).get("entities", {})
        return dict(entity.get(qid) or next(iter(entity.values()), {}))

    def fanart_tv() -> dict[str, Any]:
        found = _json(
            session,
            f"{fanart.API}music/{subject}",
            missing=True,
            headers={"api-key": keys["fanart"]},
        )
        return dict(found or {})

    def audiodb() -> dict[str, Any]:
        found = _json(
            session,
            f"{theaudiodb.API}lookup/artist_mb/{subject}",
            missing=True,
            headers={"X-API-KEY": keys["theaudiodb"]},
        )
        listed = (found or {}).get("lookup") or []
        return dict(listed[0]) if listed and isinstance(listed[0], dict) else {}

    def commons_files() -> list[str]:
        out = list(files)
        for claim in ((ask("wikidata", wikidata) or {}).get("claims") or {}).get("P18") or []:
            value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
            if isinstance(value, str) and value not in out:
                out.append(value)
        return out

    def credit(source: str, page: str) -> dict[str, Any]:
        return {"source": source, "page": page, "author": "", "licence": ""}

    def from_fanart(kind: str) -> dict[str, Any] | None:
        answer = ask("fanart", fanart_tv) or {}
        for image in sorted(answer.get(kind) or [], key=lambda i: -int(i.get("likes") or 0))[:3]:
            staged = _stage(session, str(image.get("url", "")), staging)
            if staged:
                return {**staged, **credit("fanart.tv", f"https://fanart.tv/artist/{subject}")}
        return None

    def from_audiodb(fields: tuple[str, ...]) -> dict[str, Any] | None:
        answer = ask("theaudiodb", audiodb) or {}
        page = (
            f"https://www.theaudiodb.com/artist/{answer['idArtist']}"
            if answer.get("idArtist")
            else ""
        )
        for f in fields:
            if answer.get(f):
                staged = _stage(session, str(answer[f]), staging)
                if staged:
                    return {**staged, **credit("TheAudioDB", page)}
        return None

    def picture(source: str) -> dict[str, Any] | None:
        if source == "fanart":
            return from_fanart("artistthumb")
        if source == "theaudiodb":
            return from_audiodb(("strArtistThumb",))
        if source == "commons":
            for file in (ask("commons", commons_files) or [])[:3]:
                try:
                    found = _commons(session, file, staging)
                except Failed as error:
                    errors.append(str(error))
                    return None
                if found:
                    return found
        return None

    def background(source: str) -> dict[str, Any] | None:
        if source == "fanart":
            return from_fanart("artistbackground")
        if source == "theaudiodb":
            return from_audiodb(("strArtistFanart", "strArtistFanart2", "strArtistFanart3"))
        return None

    def biography(source: str) -> dict[str, Any] | None:
        if source == "wikipedia":
            title = (
                ((ask("wikidata", wikidata) or {}).get("sitelinks") or {}).get("enwiki") or {}
            ).get("title")
            if not title:
                return None
            try:
                summary = _json(
                    session, WIKIPEDIA.format(quote(title.replace(" ", "_"), safe="")), True
                )
            except Failed as error:
                errors.append(str(error))
                return None
            if not summary or summary.get("type") != "standard" or not summary.get("extract"):
                return None
            page = ((summary.get("content_urls") or {}).get("desktop") or {}).get("page")
            return {
                "text": str(summary["extract"]),
                "source": "Wikipedia",
                "page": page or f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
                "licence": "CC BY-SA 4.0",
            }
        if source == "theaudiodb":
            answer = ask("theaudiodb", audiodb) or {}
            text = answer.get("strBiographyEN") or answer.get("strBiography")
            if not text:
                return None
            page = (
                f"https://www.theaudiodb.com/artist/{answer['idArtist']}"
                if answer.get("idArtist")
                else ""
            )
            return {"text": str(text), "source": "TheAudioDB", "page": page, "licence": ""}
        return None

    shown: dict[str, Any] = {"facts": facts}
    for topic, get in (("picture", picture), ("background", background), ("bio", biography)):
        for source in order.get("biography" if topic == "bio" else topic, []):
            try:
                got = get(source)
            except Failed as error:
                errors.append(str(error))
                got = None
            if got:
                shown[topic] = got
                break
    if not (shown.get("picture") or shown.get("bio")):
        if errors:
            raise Failed(errors[0])
        return {"state": "nothing", **shown}
    return {"state": "found", **shown, **({"errors": errors} if errors else {})}


# The service's side -----------------------------------------------------------------


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Artists:
    """What was found for each album artist, by library (schema 18)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def keep(self, library: int, mbid: str, state: str, detail: Mapping[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO artists (library_id, mbid, state, detail, updated)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (library_id, mbid) DO UPDATE SET"
            " state = excluded.state, detail = excluded.detail, updated = excluded.updated",
            (library, mbid, state, json.dumps(detail), _now()),
        )

    def all(self, library: int) -> dict[str, dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, mbid, state, detail, updated FROM artists WHERE library_id = ?",
            (library,),
        ).fetchall()
        return {
            mbid: {"id": i, "state": state, "detail": json.loads(detail), "updated": updated}
            for i, mbid, state, detail, updated in rows
        }

    def get(self, artist: int) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT library_id, mbid, state, detail FROM artists WHERE id = ?", (artist,)
        ).fetchone()
        if row is None:
            return None
        library, mbid, state, detail = row
        return {
            "id": artist,
            "library": library,
            "mbid": mbid,
            "state": state,
            "detail": json.loads(detail),
        }


def album_artists(albums: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each album artist with a MusicBrainz artist: its name, its albums, and its own folder,
    the one folder of the library holding its albums and no one else's (None without one)."""
    by_artist: dict[str, dict[str, Any]] = {}
    by_parent: dict[str, set[str]] = defaultdict(set)
    for album in albums:
        tags = [f["tags"] for f in album["files"] if not f.get("error")]
        ids = {str(t.get("mb_albumartistid") or "") for t in tags}
        parent = str(PurePosixPath(album["folder"]).parent)
        parent = "" if parent == "." else parent
        mbid = ids.pop() if len(ids) == 1 else ""
        by_parent[parent].add(mbid)
        if not mbid:
            continue
        names = [str(t.get("albumartist") or "") for t in tags if t.get("albumartist")]
        entry = by_artist.setdefault(
            mbid, {"mbid": mbid, "name": "", "albums": [], "parents": set()}
        )
        entry["name"] = entry["name"] or (max(set(names), key=names.count) if names else "")
        entry["albums"].append(album["folder"])
        entry["parents"].add(parent)
    out = {}
    for mbid, entry in by_artist.items():
        parents = entry.pop("parents")
        only = next(iter(parents)) if len(parents) == 1 else None
        entry["folder"] = only if only and by_parent[only] == {mbid} else None
        out[mbid] = entry
    return out


@dataclass
class ArtistService:
    artists: Artists
    libraries: Libraries
    jobs: Jobs
    keys: KeyService
    # Where pictures wait until they are written: in the curator's data folder.
    staging: Path
    # The MusicBrainz server, as matching asks it (mirror.py); set when the app is made.
    server: Callable[[], dict[str, Any] | None] = field(default=lambda: None)
    # The order of sources for each topic (sources.py).
    settings: Settings | None = None

    def listed(self, library: dict[str, Any]) -> list[dict[str, Any]]:
        """Every album artist of the library: its folder, which files it has there now, and
        what was found for it."""
        root = Path(library["folder"])
        found = self.artists.all(library["id"])
        out = []
        for mbid, entry in sorted(
            album_artists(self.libraries.albums(library["id"])).items(),
            key=lambda kv: kv[1]["name"].casefold(),
        ):
            folder = entry["folder"]
            has = [f for f in FILES if folder and (root / folder / f).is_file()]
            kept = found.get(mbid)
            out.append(
                {
                    **entry,
                    "has": has,
                    "id": kept["id"] if kept else None,
                    "state": kept["state"] if kept else None,
                    "detail": kept["detail"] if kept else None,
                }
            )
        return out

    def wanted(self, library: dict[str, Any]) -> list[dict[str, Any]]:
        """Artists to look up: with a folder of their own, and a picture or artist.nfo
        missing there; those already written or looked up without a result are left."""
        return [
            a
            for a in self.listed(library)
            if a["folder"] is not None
            and not (set(PICTURES) <= set(a["has"]) and NFO in a["has"])
            and a["state"] not in ("found", "written", "working")
        ]

    def params(self) -> dict[str, Any]:
        """What a look-up needs: the keys travel to the worker only, never to a log."""
        keys = {name: self.keys.keys.get(name) for name in ("fanart", "theaudiodb")}
        ready = {name: bool(value) for name, value in keys.items()}
        return {
            "user_agent": USER_AGENT,
            "musicbrainz": self.server(),
            "keys": keys,
            "order": {
                t: used(self.settings, t, ready) for t in ("picture", "background", "biography")
            },
            "staging": str(self.staging),
        }


ARTISTS_KEY = web.AppKey("artists", ArtistService)


def artist_hooks(service: ArtistService) -> Hooks:
    def prepare(_job: dict[str, Any], _mbid: str) -> dict[str, Any]:
        return service.params()

    def record(job: dict[str, Any], mbid: str, outcome: str, detail: Any) -> Any:
        library = int(job["params"]["library"])
        names = job["params"].get("names") or {}
        if outcome != "done":
            service.artists.keep(
                library, mbid, "failed", {"name": names.get(mbid, ""), "error": plain(str(detail))}
            )
            return detail
        kept = {**detail, "name": names.get(mbid) or (detail.get("facts") or {}).get("name", "")}
        service.artists.keep(library, mbid, str(detail.get("state", "nothing")), kept)
        return {
            "state": detail.get("state"),
            "picture": bool(detail.get("picture")),
            "bio": bool(detail.get("bio")),
        }

    return Hooks(prepare=prepare, record=record)


def _library(request: web.Request) -> tuple[ArtistService, dict[str, Any] | None]:
    service = request.app[ARTISTS_KEY]
    return service, service.libraries.get(int(request.match_info["id"]))


async def list_artists(request: web.Request) -> web.Response:
    service, library = _library(request)
    if library is None:
        return web.json_response({"error": "not found"}, status=404)
    return web.json_response({"artists": service.listed(library)})


async def artists_plan(request: web.Request) -> web.Response:
    """What a look-up would do, said before it starts: how many artists, which services."""
    service, library = _library(request)
    if library is None:
        return web.json_response({"error": "not found"}, status=404)
    every = service.listed(library)
    params = service.params()
    return web.json_response(
        {
            "artists": len(service.wanted(library)),
            "without_folder": sum(1 for a in every if a["folder"] is None),
            "mirror": params["musicbrainz"] is not None,
            "order": params["order"],
            "copy": library["mode"] == "copy",
        }
    )


async def look_up_artists(request: web.Request) -> web.Response:
    service, library = _library(request)
    await read_json(request, {})
    if library is None:
        return web.json_response({"error": "not found"}, status=404)
    if any(
        j["library"] == str(library["id"]) and j["kind"] == "artists"
        for j in service.jobs.runnable()
    ):
        return web.json_response({"error": "running"}, status=409)
    wanted = service.wanted(library)
    if not wanted:
        return web.json_response({"error": "nothing"}, status=409)
    job = service.jobs.add(
        str(library["id"]),
        "artists",
        [a["mbid"] for a in wanted],
        {"library": library["id"], "names": {a["mbid"]: a["name"] for a in wanted}},
    )
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job)}, status=202)


async def artist_picture(request: web.Request) -> web.StreamResponse:
    """A picture found for an artist, from the staging folder: the page shows images from
    the curator only."""
    service = request.app[ARTISTS_KEY]
    found = service.artists.get(int(request.match_info["artist"]))
    kind = request.match_info["kind"]
    if found is None or kind not in ("picture", "background"):
        return web.json_response({"error": "not found"}, status=404)
    staged = str((found["detail"].get(kind) or {}).get("staged") or "")
    path = service.staging / staged
    if not re.fullmatch(r"[0-9a-f]{64}\.jpg", staged) or not path.is_file():
        return web.json_response({"error": "not found"}, status=404)
    return web.FileResponse(
        path, headers={"Content-Type": "image/jpeg", "Cache-Control": "private, max-age=86400"}
    )


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/artists", list_artists)
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/plan", artists_plan)
    app.router.add_post(r"/api/libraries/{id:\d+}/artists/look-up", look_up_artists)
    app.router.add_get(r"/api/artists/{artist:\d+}/{kind:[a-z]+}", artist_picture)
