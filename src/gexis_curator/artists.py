# SPDX-License-Identifier: GPL-3.0-or-later
"""Artist pictures and biographies (Phase 15, S7; decision 0044).

An album artist's picture and biography are looked up by its MusicBrainz artist, and wait
in the preview until they are written into the artist's own folder in the library, where
Lyrion, Gexis Player, Jellyfin and Plex look for them (S7 research, 16 December 2026):
`folder.jpg` and `artist.jpg` (the same picture), `fanart.jpg` (a background, from fanart.tv
only) and `artist.nfo` (Kodi's format: the facts, the biography and its credits). Beside
tracks a `folder.jpg` is their album's cover, so there only `artist.jpg` is written; and beside
a picture of the user's own, under such a name in any capitals or format, none is. Only a
picture chosen by hand takes its place, where the user says so, and Put back brings it back.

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

import asyncio
import contextlib
import hashlib
import html
import json
import logging
import os
import re
import sqlite3
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Hashable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from aiohttp import ClientError, ClientTimeout, web

from . import fanart, fresh, one_go, theaudiodb
from .alone import Said
from .alone import alone as contained
from .answers import worked_out
from .body import NO_ARTIST, NO_LIBRARY, NO_PROFILE, UNEXPECTED, read_json, refuse
from .checks import credits, release_of
from .covers import COVERS_KEY
from .db import whole
from .jobs import SCHEDULER_KEY, Hooks, Jobs, Step, plain
from .keys import KeyService
from .library import SERVICE_KEY, Libraries, lies_in
from .loose import plain as letters
from .outside import CLIENT_KEY, USER_AGENT
from .settings import Settings, asked
from .slots import SlotClient, in_turn
from .sources import used
from .spelling import alone, apart, best, of_all

log = logging.getLogger(__name__)

MUSICBRAINZ = "https://musicbrainz.org/ws/2/"
WIKIDATA = "https://www.wikidata.org/wiki/Special:EntityData/{}.json"
COMMONS = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA = "https://en.wikipedia.org/api/rest_v1/page/summary/{}"
# The files written into an artist's folder.
PICTURES = ("folder.jpg", "artist.jpg")
BACKGROUND = "fanart.jpg"
NFO = "artist.nfo"
FILES = (*PICTURES, BACKGROUND, NFO)
# Into the folder of an album credited to several artists, for the one shown with it: no
# folder.jpg, which many players read as the album's cover (decision 0080).
ALBUM_FILES = ("artist.jpg", NFO)


IMAGES = (".jpg", ".jpeg", ".png", ".webp", ".gif")


def stands_for(name: str) -> str | None:
    """The artist file another file is to a player, whatever its capitals and its picture's
    format, as Folder.PNG is folder.jpg; None for any other file."""
    stem, ext = os.path.splitext(name.lower())
    as_written = f"{stem}.jpg" if ext in IMAGES else name.lower()
    return as_written if as_written in FILES else None


def standing(here: Path, names: Sequence[str] = FILES) -> list[str]:
    """The files in a folder that stand for these, those players look for first before others."""
    try:
        with os.scandir(here) as entries:
            found = [e.name for e in entries if stands_for(e.name) in names and e.is_file()]
    except OSError:
        return []
    return sorted(found, key=lambda n: (FILES.index(str(stands_for(n))), stands_for(n) != n, n))


def _has(root: Path, entries: list[tuple[str, dict[str, Any]]]) -> dict[str, list[str] | None]:
    """Which of the artist files each artist's folder has now; None where that can't be told,
    which is not the same as none."""
    out: dict[str, list[str] | None] = {}
    for _, entry in entries:
        if folder := entry["folder"]:

            def has_there(at: str = folder) -> list[str] | None:
                there = {stands_for(name) for name in standing(root / at)}
                return [f for f in FILES if f in there]

            out[folder] = contained(
                has_there, lambda _: None, log, "An artist's folder couldn't be looked at", folder
            )
    return out


def looked(detail: Mapping[str, Any] | None) -> bool:
    """Whether the automatic look-up has answered for an artist: its answer always holds
    the artist's facts; a picture written by hand alone doesn't."""
    return "facts" in (detail or {})


def wanted_of(listed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Artists to look up: every one without a picture or artist.nfo in a folder of its own,
    but those looked up already. One without such a folder is looked up too, and what is found
    is kept in the curator (decision 0107); once it has one, it is looked up for that. One
    whose picture or background was written by hand, and never looked up, is looked up for
    what it lacks (decision 0064); and so is one left without a picture as a source couldn't
    be asked, or broke off."""

    def cut_short(detail: Mapping[str, Any]) -> bool:
        return bool(detail.get("errors")) and not detail.get("picture")

    return [
        a
        for a in listed
        # One that couldn't be read is asked for by no one: it is told apart (unread_of).
        if not a.get("error")
        and not (set(PICTURES) <= set(a["has"]) and NFO in a["has"])
        and (
            a["state"] not in ("found", "written", "writing", "dismissed", "kept")
            or (a["state"] == "written" and not looked(a.get("detail")))
            or (a["state"] == "kept" and a["folder"] is not None)
            or (a["state"] in ("written", "kept") and cut_short(a.get("detail") or {}))
        )
    ]


# What can wait in the preview for an artist, each on its own (decision 0064).
TOPICS = ("picture", "background", "bio")
# What a look-up says of an artist it wrote nothing for.
KEPT = (
    "Its albums are in folders without its name, so there is none to write a picture into. "
    "It shows in the curator."
)
NOTHING = "None of your sources has a picture or a biography."
OWN = "Its folder has files of your own, which stay. What was found shows in the curator."
# The files each topic writes into an artist's folder.
TOPIC_FILES = {"picture": PICTURES, "background": (BACKGROUND,), "bio": (NFO,)}


def files_of(topic: str, tracks: bool) -> tuple[str, ...]:
    """Those of a topic, for a folder that holds tracks itself or not: to them, a folder.jpg
    is their album's cover."""
    return PICTURES[1:] if topic == "picture" and tracks else TOPIC_FILES[topic]


def written_topics(detail: Mapping[str, Any]) -> list[str]:
    """The topics the curator wrote for an artist, by the files it wrote."""
    names = {str(w.get("name")) for w in detail.get("written") or []}
    return [t for t in TOPICS if names & set(TOPIC_FILES[t])]


def lost_topics(here: Path, written: Sequence[Mapping[str, Any]]) -> list[str]:
    """The topics the curator wrote files for in a folder, some of which aren't there any more
    (deleted by hand): they count as not written. None for a folder that isn't there, whose
    files may have moved with it."""
    if not here.is_dir():
        return []
    there = {stands_for(name) for name in standing(here)}
    wrote = {str(w["name"]) for w in written}
    return [t for t in TOPICS if (of := wrote & set(TOPIC_FILES[t])) and not of <= there]


def _stays(staging: Path, state: str, detail: Mapping[str, Any]) -> list[str]:
    """The topics a look-up leaves as they are: those written, chosen by hand or found before.
    What was put back is looked for anew, and so is a picture that isn't kept any more."""
    mine = written_topics(detail)

    def there(topic: str) -> bool:
        staged = str(detail[topic].get("staged") or "")
        return topic == "bio" or (bool(staged) and (staging / staged).is_file())

    back = state in ("undone", "dismissed", "nothing")
    return [t for t in TOPICS if detail.get(t) and (t in mine or (not back and there(t)))]


def waiting(detail: Mapping[str, Any], state: str | None) -> list[str]:
    """What of an artist still waits in the preview: its own list, or, for one kept before
    decision 0064, every topic found while it is in the preview."""
    if "waiting" in detail:
        return [t for t in TOPICS if t in (detail.get("waiting") or []) and detail.get(t)]
    return [t for t in TOPICS if detail.get(t)] if state == "found" else []


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def why_none(every: list[dict[str, Any]], chosen: list[str]) -> str:
    """Why none of the chosen albums' artists can be looked up, counted by reason
    (decision 0061)."""
    picked = set(chosen)
    of = [a for a in every if picked & set(a.get("albums") or [])]
    no_id = len(picked - {f for a in of for f in a["albums"]})
    writing = sum(1 for a in of if a["state"] == "writing")
    parts = []
    if no_id:
        parts.append(
            f"{_count(no_id, 'album has', 'albums have')} no MusicBrainz artist yet: identify "
            f"{'it' if no_id == 1 else 'them'} first"
        )
    if writing:
        parts.append(f"{_count(writing, 'artist is', 'artists are')} being written now: see Jobs")
    return "; ".join(parts) + "." if parts else "these albums’ artists have nothing to look up."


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
    try:
        for chunk in response.iter_content(65536):
            data += chunk
            if len(data) > LARGEST:
                return None
    except Exception as error:  # requests' errors, as in _get
        raise Failed(f"{host} broke off its picture ({type(error).__name__})") from None
    if not data.startswith(b"\xff\xd8"):
        return None
    return {"staged": keep_picture(staging, data), "bytes": len(data)}


def keep_picture(staging: Path, data: bytes, ext: str = ".jpg") -> str:
    """A picture kept in the curator, by its checksum; its name there."""
    staging.mkdir(parents=True, exist_ok=True)
    target = staging / f"{hashlib.sha256(data).hexdigest()}{ext}"
    if target.exists():
        os.utime(target)  # young again: what no one has yet is cleared by its age (tidying.py)
    else:
        part = target.with_suffix(".part")
        part.write_bytes(data)
        part.replace(target)
    return target.name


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


def listed_in(answer: Any) -> list[dict[str, Any]]:
    """What a TheAudioDB answer lists, whatever it calls its list."""
    found = answer.values() if isinstance(answer, Mapping) else ()
    rows = next((v for v in found if isinstance(v, list)), [])
    return [r for r in rows if isinstance(r, dict)]


def look_up(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """An artists unit: one album artist's facts, and its picture, background and biography,
    each from the first source in the user's order that has one (sources.py). A source that
    couldn't be asked is passed over; when nothing was found and one couldn't be asked, the
    artist fails, to be tried again. For a refresh, what of it takes the place of what the
    artist has too (afresh)."""
    found = _looked_up(subject, params, slots)
    return found if fresh.asked(params) is None else afresh(found, params)


def _looked_up(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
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
        listed = listed_in(found)
        if not listed and facts["name"]:
            # One TheAudioDB has without its MusicBrainz artist, by its very name.
            named = _json(
                session,
                f"{theaudiodb.API}search/artist/{quote(facts['name'], safe='')}",
                missing=True,
                headers={"X-API-KEY": keys["theaudiodb"]},
            )
            listed = [
                a
                for a in listed_in(named)
                if letters(str(a.get("strArtist") or "")) == letters(facts["name"])
                and (a.get("strMusicBrainzID") or subject) == subject
            ]
        return dict(listed[0]) if listed else {}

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
    # Every source's biography is kept, for the user to choose the one shown (decision
    # 0080); the first in the user's order is shown until then.
    bios: list[dict[str, Any]] = []
    for topic, get in (("picture", picture), ("background", background), ("bio", biography)):
        for source in order.get("biography" if topic == "bio" else topic, []):
            try:
                got = get(source)
            except Failed as error:
                errors.append(str(error))
                got = None
            if got and topic == "bio":
                bios.append(got)
                shown.setdefault("bio", got)
            elif got:
                shown[topic] = got
                break
    if bios:
        shown["bios"] = bios
    # A background alone waits in the preview too (decision 0064).
    if not (shown.get("picture") or shown.get("background") or shown.get("bio")):
        if errors:
            raise Failed(errors[0])
        return {"state": "nothing", **shown}
    return {"state": "found", **shown, **({"errors": errors} if errors else {})}


# The sources of a biography or a picture, as the screens name them.
SOURCES = {
    "fanart": "fanart.tv",
    "theaudiodb": "TheAudioDB",
    "commons": "Wikimedia Commons",
    "wikipedia": "Wikipedia",
}


def _data(paths: Iterable[Path]) -> bytes | None:
    """The first of these files that can be read."""
    for path in paths:
        with contextlib.suppress(OSError):
            return path.read_bytes()
    return None


def _bio_in(path: Path) -> str:
    """The biography in an artist.nfo of the user's own; "" where none can be read."""
    from xml.etree import ElementTree

    try:
        return (ElementTree.parse(path).findtext("biography") or "").strip()  # noqa: S314
    except OSError, ValueError, LookupError, ElementTree.ParseError:
        return ""


def afresh(found: Mapping[str, Any], params: Mapping[str, Any]) -> dict[str, Any]:
    """A look-up's answer for a refresh. Of what was found, only what takes the place of what
    the artist has (takes): not a smaller picture or the same, nor what comes from a source
    after the one it has it from, which then has nothing or couldn't be asked; nor, unless the
    user said so (mine), anything in place of what the user chose or has in the folder. With
    it, the user's own files that give way (given), copies of the curator's as they are now,
    for Undo (held), and what the refresh is said to come to (fresh)."""
    said, there = fresh.asked(params), params["there"]
    root, folder, staging = Path(there["root"]), str(there["folder"]), Path(params["staging"])
    here, pictures = root / folder, params.get("fresh_pictures")
    changes: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    given: list[dict[str, Any]] = []
    same: dict[str, int] = {}
    takes = []
    for topic in there["topics"]:
        names = files_of(topic, there["tracks"])
        own = own_files(here, names, there["written"]) if folder else []
        # What the curator wrote into the folder, and is gone from it: as good as not there.
        wrote = {str(f["name"]) for f in there["files"] if f["folder"] == folder} & set(names)
        gone = bool(folder and wrote and here.is_dir()) and not wrote <= {
            stands_for(n) for n in standing(here, names)
        }
        has, new = there["has"].get(topic) or {}, found.get(topic) or {}
        order = [SOURCES[s] for s in params["order"].get("biography" if topic == "bio" else topic)]
        later = has.get("source") in order and new.get("source") in order
        later = later and order.index(new["source"]) > order.index(has["source"])
        small: list[str | None] = [None, None]
        if topic == "bio":
            was = _bio_in(here / own[0]) if own else str(has.get("text") or "")
            was = "" if gone else was
            to = str(new.get("text") or "")
            better = bool(to) and to != was
        else:
            # As it is kept, or as the curator wrote it.
            in_folder = [here / name for name in standing(here, names)] if folder else []
            staged = [staging / str(has["staged"]), *in_folder] if has else []
            old = None if gone else _data([here / name for name in own[:1]] or staged)
            data = _data([staging / str(new["staged"])]) if new else None
            better = data is not None and fresh.takes_its_place(old, data)
            was, to = fresh.said_of(old), fresh.said_of(data)
            if better and pictures:
                small = [fresh.small(pictures, of) if of else None for of in (old, data)]
        if not better or (later and not own and not gone):
            same[topic] = 1
            continue
        rows, (before, after) = [fresh.row("", was, to)], small
        homeless = not folder and not there["albums"] and topic != "bio"
        note = "Kept in the curator only: this artist has no folder of its own." if homeless else ""
        change = fresh.entry(
            topic, rows, source=new["source"], before=before, after=after, note=note
        )
        if (own or topic in there["chosen"]) and not (said and said.mine):
            kept.append(change)
            continue
        changes.append(change)
        takes.append(topic)
        given += keep_own(root, folder, own, staging)
    out = {k: v for k, v in found.items() if k not in (*TOPICS, "bios") or k in takes}
    if "bio" in takes:
        out["bios"] = found.get("bios") or [found["bio"]]
    return {
        **out,
        "takes": takes,
        "given": given,
        "held": _held(root, staging, there["files"]) if takes else [],
        **{k: there[k] for k in ("folder", "albums", "seen")},
        "fresh": fresh.came(changes, kept, same),
    }


def _held(root: Path, staging: Path, files: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Copies of files the curator wrote, but for those changed since: a picture kept in the
    curator, artist.nfo as its text."""
    out = []
    for file in files:
        data = _data([root / file["folder"] / file["name"]])
        if data is None or hashlib.sha256(data).hexdigest() != file["sha256"]:
            continue
        nfo = file["name"] == NFO
        copy = {"text": data.decode()} if nfo else {"kept": keep_picture(staging, data)}
        out.append({**file, **copy})
    return out


def _new_file(target: Path, data: bytes, over: bool = False) -> str | None:
    """Write a file that doesn't exist yet, in one step, never replacing one but as said
    (over); its checksum, or None when a file is there already."""
    from .writing import write_new

    if not over and target.exists():
        return None
    try:
        write_new(target, data, None, over)
    except FileExistsError:
        return None
    return hashlib.sha256(data).hexdigest()


# An artist's folder that isn't there as its files are to be written: a Rename may have given it
# another name just now, which the service knows a moment later. How long that is waited for
# (seconds), and how often.
MOVED, MOVING, TRIES = "moved", 1.0, 3


def artist_files(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """An artist-files unit: write an artist's files into its folder, or remove those the
    curator wrote there, each only while it is still what was written, and bring back the
    user's own that gave way to them. Not while the last of its albums leaves that folder,
    which takes them along (applying._with_the_artist)."""
    with in_turn(slots, "artists"):
        done = _artist_files(params)
    if done.get("code") == MOVED:
        time.sleep(MOVING)
    return done


def _artist_files(params: Mapping[str, Any]) -> dict[str, Any]:
    # An artist with no folder of its own (decision 0080): its picture and biography are kept
    # in the curator, and written only into the albums shown with it (album_files).
    root = Path(params["root"])
    earlier = list(params.get("written") or [])
    staging = Path(params.get("staging") or "")
    if params["action"] == "remove":
        # Where they are, and what was written into each place: a folder the artist had before
        # may hold some still.
        places = {str(folder): list(earlier) for folder in params.get("folders") or []}
        for file in params.get("former") or []:
            places.setdefault(str(file["folder"]), []).append(file)
        there = [folder for folder in places if (root / folder).is_dir()]
        if places and not there:
            return {"state": "refused", "reason": f"{next(iter(places))} isn't there any more."}
        # The user's own go back where they were, else, a folder renamed since, to the files
        # that took their place: those last, not to stand in the way of one that was there.
        own = sorted(
            params.get("replaced") or [], key=lambda f: not (root / str(f["folder"])).is_dir()
        )
        holds = [f for f in there if any((root / f / str(w["name"])).is_file() for w in places[f])]
        removed: list[str] = []
        kept: list[str] = []
        for folder in there:
            gone, stay = _removed(root / folder, places[folder])
            removed, kept = [*removed, *gone], [*kept, *stay]
        left = []
        for file in own:
            back = [f for f in (file["folder"], *holds, *there) if (root / f).is_dir()]
            if not back or not _brought_back(root / back[0], staging, file):
                left.append(file)
        for folder in there:
            with contextlib.suppress(OSError):  # only when nothing else is in it
                (root / folder).rmdir()
        kept = [name for name in dict.fromkeys(kept) if name not in removed]
        restored = _restored(root, staging, params.get("back") or [], removed)
        return {
            "state": "removed",
            "removed": removed,
            "kept": kept,
            "replaced": left,
            "restored": restored,
        }
    if params["action"] == "undo":
        return _undone(root, staging, params)
    if not str(params.get("folder") or ""):
        return {"state": "written", "written": [], "skipped": []}
    here = root / str(params["folder"])
    if not here.is_dir():
        why = f"{params['folder']} isn't there any more."
        return {"state": "refused", "reason": why, "code": MOVED}
    tracks = bool(params.get("tracks"))
    plan: list[tuple[tuple[str, ...], bytes]] = []
    for topic, picture in (
        ("picture", params.get("picture")),
        ("background", params.get("background")),
    ):
        if not picture:
            continue
        try:
            data = (staging / picture).read_bytes()
        except OSError:
            return {
                "state": "refused",
                "reason": f"The {topic} found is gone; look the artist up again.",
            }
        plan.append((files_of(topic, tracks), data))
    if params.get("nfo"):
        plan.append(((NFO,), str(params["nfo"]).encode()))
    # None goes whose copy isn't there, whole.
    given = [
        file
        for file in params.get("replaced") or []
        if _same(staging / str(file["kept"]), str(file["sha256"]))
    ]
    written, skipped = _write_plan(here, plan, earlier, given)
    for file in given:
        # Left by a stop half-way (_aside).
        if _same(hidden := here / f".own-{file['name']}.curator-new", file["sha256"]):
            hidden.unlink()
    removed = []
    if tracks and "artist.jpg" in {w["name"] for w in written}:
        # From a version that wrote folder.jpg there too: it would show the former picture.
        removed, _ = _removed(here, [w for w in earlier if w["name"] == "folder.jpg"])
    done = {"written": written, "skipped": skipped, "removed": removed, "folder": params["folder"]}
    if not written:
        return {"state": "kept", "reason": OWN, **done}
    return {"state": "written", **done}


def _restored(
    root: Path, staging: Path, back: Sequence[Mapping[str, Any]], removed: Sequence[str]
) -> list[str]:
    """The curator's own files a run replaced, as they were before it, in place of the files
    that run wrote and that are removed now. Never over a file that is there."""
    out = []
    for file in back:
        here = root / str(file["folder"])
        if file["name"] not in removed or not here.is_dir():
            continue
        try:
            data = (
                str(file["text"]).encode()
                if "text" in file
                else (staging / str(file["kept"])).read_bytes()
            )
        except OSError:
            continue
        if hashlib.sha256(data).hexdigest() == file["sha256"] and _new_file(
            here / file["name"], data
        ):
            out.append(str(file["name"]))
    return out


def _undone(root: Path, staging: Path, params: Mapping[str, Any]) -> dict[str, Any]:
    """A refresh undone in an artist's folder: of the files named, each that is still the
    curator's is what it was before (files, nfo), or gone where there was none; and the user's
    own that gave way are back."""
    done = {"state": "undone", "written": [], "skipped": [], "replaced": []}
    if not params["folders"]:
        return done
    there = [folder for folder in params["folders"] if (root / folder).is_dir()]
    if not there:
        return {"state": "refused", "reason": f"{params['folders'][0]} isn't there any more."}
    known = [*params["written"], *params["files"]]
    holds = [f for f in there if any(_same(root / f / w["name"], w["sha256"]) for w in known)]
    here = root / (holds or there)[0]
    plan: list[tuple[tuple[str, ...], bytes]] = []
    for file in params["files"]:
        if not _same(staging / file["kept"], file["sha256"]):
            why = f"The former {file['name']} isn't kept any more, so the new one stays."
            return {"state": "refused", "reason": why}
        plan.append(((file["name"],), (staging / file["kept"]).read_bytes()))
    if params["nfo"] is not None:
        plan.append(((NFO,), str(params["nfo"]).encode()))
    planned = {name for names, _ in plan for name in names}
    gone, _ = _removed(
        here, [w for w in known if w["name"] in params["names"] and w["name"] not in planned]
    )
    written, skipped = _write_plan(here, plan, known)
    if gone and not any(here.iterdir()) and here != root:
        # Emptied by the files going: no folder is left that the album's Undo couldn't take.
        with contextlib.suppress(OSError):
            here.rmdir()
    left = [file for file in params["own"] if not _brought_back(here, staging, file)]
    return {**done, "written": written, "skipped": skipped, "replaced": left}


def _same(path: Path, sha256: str) -> bool:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == sha256
    except OSError:
        return False


def still_written(service: ArtistService, library: int, name: str) -> bool:
    """Whether the curator's records still list a file of this name as written for an artist or
    an album shown with one: a file of its that is gone and isn't listed was taken away by the
    curator itself (a refresh undone), not by the user."""
    wrote = [
        *(
            w
            for a in service.artists.all(library, texts=False).values()
            for w in a["detail"].get("written") or []
        ),
        *(w for a in service.artists.albums(library).values() for w in a["written"] or []),
    ]
    return any(stands_for(str(w["name"])) == stands_for(name) for w in wrote)


def curators_in(service: ArtistService, library: int, folder: str) -> list[dict[str, str]]:
    """The files of an artist that the curator wrote into a folder, its own or that of an album
    credited to several, each as written (name and checksum), for an Undo that takes the folder
    away with the last album that is in it. A picture is kept in the curator first, so that no
    file goes that isn't kept: it is written again with the album."""
    here = service.root(library) / folder
    out: list[dict[str, str]] = []
    for found in service.artists.all(library, texts=False).values():
        detail = found["detail"]
        if folder and detail.get("written_in") == folder:
            for w in detail.get("written") or []:
                if _same(here / str(w["name"]), str(w["sha256"])):
                    out.append({"name": str(w["name"]), "sha256": str(w["sha256"])})
    for album in service.artists.albums(library).values():
        for w in album["written"]:
            if folder and w.get("folder") == folder and _same(here / w["name"], str(w["sha256"])):
                out.append({"name": str(w["name"]), "sha256": str(w["sha256"])})
    for file in out:
        if file["name"] != NFO:
            with contextlib.suppress(OSError):
                keep_picture(service.staging, (here / file["name"]).read_bytes())
    return out


def curators_gone(service: ArtistService, library: int, folder: str, deleted: bool = False) -> None:
    """An Undo took an artist's folder away with its last album, and the curator's files with it:
    what a refresh brought of those files is gone too, so its changes no longer stand and can't
    be undone (the files are written again with the album, as new). deleted: the files went, and
    aren't in a folder that got its old name back; it is noted when, for History."""
    for mbid, found in service.artists.all(library, texts=False).items():
        if folder and found["detail"].get("written_in") == folder:
            whole = service.artists.one(library, mbid)
            if whole is not None and (REFRESHED in whole["detail"] or deleted):
                now = {WENT: _now()} if deleted else {}
                kept = {**_without(whole["detail"], REFRESHED), **now}
                service.artists.set(whole["id"], whole["state"], kept)


def own_files(here: Path, names: Sequence[str], earlier: Sequence[Mapping[str, Any]]) -> list[str]:
    """The user's own among the files in a folder that stand for these: all but those that are
    still as the curator wrote them."""
    return [
        name
        for name in standing(here, names)
        if not any(w["name"] == name and _same(here / name, str(w["sha256"])) for w in earlier)
    ]


def whose(
    service: ArtistService, library: Mapping[str, Any], entry: Mapping[str, Any], topic: str
) -> dict[str, Any]:
    """The pictures for a topic in an artist's folder, as the disk has them now: the user's own
    (own), and the one players look for first, with whether it is the user's (first)."""
    if not entry["folder"]:
        return {"own": [], "first": None}
    here = Path(library["folder"]) / entry["folder"]
    kept = (service.artists.one(library["id"], entry["mbid"]) or {}).get("detail") or {}
    names = files_of(topic, bool(entry.get("tracks")))
    own, there = own_files(here, names, kept.get("written") or []), standing(here, names)
    return {"own": own, "first": {"name": there[0], "own": there[0] in own} if there else None}


def keep_own(root: Path, folder: str, names: Sequence[str], staging: Path) -> list[dict[str, Any]]:
    """The user's own files kept in the curator, before a picture chosen by hand takes their
    place: Put back brings each back as it was."""
    out = []
    for name in names:
        path = root / folder / name
        data, at = path.read_bytes(), path.stat().st_mtime_ns
        kept = keep_picture(staging, data, ".own")
        with (staging / kept).open("rb") as f:
            os.fsync(f.fileno())
        digest = kept.split(".")[0]
        out.append({"name": name, "sha256": digest, "mtime_ns": at, "folder": folder, "kept": kept})
    return out


def given_way(
    earlier: Sequence[Mapping[str, Any]] | None, given: Sequence[Mapping[str, Any]]
) -> list[Mapping[str, Any]]:
    """All of the user's own that gave way, with these: in place of what did there under that
    name before, not in another folder."""
    now = {(g["folder"], g["name"]) for g in given}
    return [*(g for g in earlier or [] if (g["folder"], g["name"]) not in now), *given]


def _brought_back(here: Path, staging: Path, file: Mapping[str, Any]) -> bool:
    """One of the user's own files back in its folder; False where it can't be: another file
    has its name by now, or the one kept can't be read."""
    target, kept, digest = here / file["name"], staging / str(file["kept"]), file["sha256"]
    if _same(target, digest):
        return True
    if not _same(kept, digest) or not _new_file(target, kept.read_bytes()):
        return False
    os.utime(target, ns=(file["mtime_ns"], file["mtime_ns"]))
    return _same(target, digest)


def _write_plan(
    here: Path,
    plan: Sequence[tuple[tuple[str, ...], bytes]],
    earlier: Sequence[Mapping[str, Any]],
    given: Sequence[Mapping[str, Any]] = (),
) -> tuple[list[dict[str, str]], list[str]]:
    """Write each planned content into a folder, under each of its names. A file the curator
    wrote before, still as it wrote it, gives way to a new choice (decision 0063); any other
    file there, the user's own, is never replaced, and none is written beside it: a player
    would show the one or the other. Only those the user said may go (given), kept already,
    make room."""
    written, skipped = [], []
    for names, data in plan:
        digest = hashlib.sha256(data).hexdigest()
        own = own_files(here, names, earlier)
        may_go = [n for n in own for g in given if g["name"] == n and _same(here / n, g["sha256"])]
        with _aside(here, own if own == may_go else []):
            for name in names:
                target = here / name
                ours = [w for w in earlier if w["name"] == name and _same(target, w["sha256"])]
                if not ours and own != may_go:
                    skipped.append(name)
                    continue
                if ours and digest == ours[0]["sha256"]:
                    # Already what is to be written: it stays, and is written for this choice.
                    written.append({"name": name, "sha256": digest})
                    continue
                made = _new_file(target, data, bool(ours))
                if made:
                    written.append({"name": name, "sha256": made})
                else:
                    skipped.append(name)
    return written, skipped


@contextlib.contextmanager
def _aside(here: Path, names: Sequence[str]) -> Iterator[None]:
    """These files out of the way while others are written in their place: gone after it, and
    back where the writing fails, as on a full disk."""
    moved = [(here / name, here / f".own-{name}.curator-new") for name in names]
    for path, hidden in moved:
        path.replace(hidden)
    try:
        yield
    except BaseException:
        for path, hidden in moved:
            hidden.replace(path)
        raise
    for _, hidden in moved:
        hidden.unlink()


def left_half_way(service: ArtistService, job: Mapping[str, Any], subject: str) -> None:
    """What a write of an artist's files that was given up on half way left hidden in the folder:
    a file half written goes; one of the user's own that had made room has its name again, unless
    what it made room for is there, and it is kept for Put back (replaced)."""
    from .writing import beside, gone

    folder, given = subject, list[dict[str, Any]]()
    if job["kind"] == "artist-files":
        detail = (service.artists.get(int(subject)) or {}).get("detail") or {}
        folder, given = str(detail.get("written_in") or ""), detail.get("replaced") or []
    here = service.root(int(job["params"]["library"])) / folder
    if not folder or not here.is_dir():
        return
    for name in FILES:
        gone(beside(here / name))
    for hidden in sorted(here.glob(".own-*.curator-new")):
        name = hidden.name.removeprefix(".own-").removesuffix(".curator-new")
        if not os.path.lexists(here / name):
            hidden.rename(here / name)
        elif any(
            _same(hidden, str(f["sha256"])) and _same(service.staging / f["kept"], str(f["sha256"]))
            for f in given
        ):
            gone(hidden)


def _removed(here: Path, earlier: Sequence[Mapping[str, Any]]) -> tuple[list[str], list[str]]:
    """Remove the files the curator wrote into a folder, each only while still as written."""
    removed, kept = [], []
    for name in dict.fromkeys(str(file["name"]) for file in earlier):
        path = here / name
        if not path.is_file():
            continue
        if any(_same(path, str(w["sha256"])) for w in earlier if w["name"] == name):
            path.unlink()
            removed.append(name)
        else:
            kept.append(name)
    return removed, kept


def album_files(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """An album-artist unit (decision 0080): into the folder of an album credited to several
    artists, the picture and biography of the artist shown with it, as artist.jpg and
    artist.nfo; or those the curator wrote there removed. Either only while each file is
    still as the curator wrote it, never over the user's own."""
    here = Path(params["root"]) / subject
    if not subject or not here.is_dir():
        return {"state": "refused", "reason": f"{subject} isn't there any more."}
    earlier = list(params.get("written") or [])
    if params["action"] == "remove":
        removed, kept = _removed(here, earlier)
        return {"state": "removed", "removed": removed, "kept": kept}
    plan: list[tuple[tuple[str, ...], bytes]] = []
    if params.get("picture"):
        try:
            data = (Path(params["staging"]) / params["picture"]).read_bytes()
            plan.append((files_of("picture", True), data))
        except OSError:
            return {"state": "refused", "reason": "The picture found is gone; look it up again."}
    if params.get("nfo"):
        plan.append(((NFO,), str(params["nfo"]).encode()))
    # What the curator wrote there for another artist, with nothing to take its place, goes.
    planned = {name for names, _ in plan for name in names}
    removed, _ = _removed(here, [w for w in earlier if w["name"] not in planned])
    written, skipped = _write_plan(here, plan, earlier)
    return {"state": "written", "written": written, "skipped": skipped, "removed": removed}


# What an XML file can't hold, whatever a service's text has.
_NOT_IN_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def nfo(detail: Mapping[str, Any], mbid: str) -> str:
    """artist.nfo in Kodi's format (the S7 research, from Kodi 21.3's source): the facts,
    the biography, and every source's credit, at the end of the biography."""
    from xml.sax.saxutils import escape

    facts = detail.get("facts") or {}
    person = facts.get("type") == "Person"
    lines = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', "<artist>"]

    def add(tag: str, value: Any) -> None:
        if value:
            lines.append(f"    <{tag}>{escape(_NOT_IN_XML.sub('', str(value)))}</{tag}>")

    add("name", facts.get("name") or detail.get("name"))
    add("musicBrainzArtistID", mbid)
    add("sortname", facts.get("sort"))
    add("type", facts.get("type"))
    add("gender", facts.get("gender"))
    add("disambiguation", facts.get("disambiguation"))
    add("born" if person else "formed", facts.get("begin"))
    add("died" if person else "disbanded", facts.get("end"))
    bio = detail.get("bio") or {}
    credits = []
    if bio:
        credits.append(
            ", ".join(
                x
                for x in (
                    "Biography: " + str(bio.get("source")),
                    bio.get("page"),
                    bio.get("licence"),
                )
                if x
            )
        )
    for kind in ("picture", "background"):
        found = detail.get(kind) or {}
        if found:
            parts = [
                str(found.get("author") or ""),
                str(found.get("licence") or ""),
                str(found.get("source") or ""),
                str(found.get("page") or ""),
            ]
            credits.append(
                f"{'Picture' if kind == 'picture' else 'Background'}: "
                + ", ".join(x for x in parts if x)
            )
    text = "\n\n".join(x for x in (str(bio.get("text") or ""), "\n".join(credits)) if x)
    add("biography", text)
    lines.append("</artist>")
    return "\n".join(lines) + "\n"


# The service's side -----------------------------------------------------------------


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _quiet(_library: int | None = None) -> None:
    """A store's change, told to no one: until the service wires it (events.py)."""


# What an artist was before it was to be written, for a job that is cancelled (letting_go.py):
# its state and detail, or None where nothing was kept of it. Part of its detail until then.
BACK = "back"
# What each refresh changed of an artist, by its job, for its Undo (_renewed): part of its
# detail for as long as a refresh is shown, and with it the names of the pictures it needs.
REFRESHED = "refreshed"
# Whether the user picked the biography shown, among those found.
PICKED = "bio_picked"
# What each run of writing put into an artist's folder, and what it replaced there, by job.
RUNS = "runs"
# When the files the curator had written for an artist went with the artist's last album.
WENT = "went"
RUNS_KEPT = 10


class Artists:
    """What was found for each album artist, by library (schema 18)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        # Told of each library whose artists change (events.py).
        self.changed: Callable[[int | None], None] = _quiet

    def _of(self, artist: int) -> int | None:
        row = self.conn.execute("SELECT library_id FROM artists WHERE id = ?", (artist,)).fetchone()
        return int(row[0]) if row else None

    def _noted(self, state: str, detail: Mapping[str, Any], of: str, *key: Any) -> str:
        """A detail to keep, with what the artist was before while it is being written."""
        kept = {k: v for k, v in detail.items() if k != BACK}
        if state == "writing":
            row = self.conn.execute(
                f"SELECT state, detail FROM artists WHERE {of}",  # noqa: S608
                key,
            ).fetchone()
            before = json.loads(row[1]) if row else {}
            if row and row[0] != "writing":
                kept[BACK] = {"state": row[0], "detail": before}
            elif row is None or BACK in before:
                kept[BACK] = before.get(BACK)
        return json.dumps(kept)

    def keep(self, library: int, mbid: str, state: str, detail: Mapping[str, Any]) -> None:
        text = self._noted(state, detail, "library_id = ? AND mbid = ?", library, mbid)
        self.conn.execute(
            "INSERT INTO artists (library_id, mbid, state, detail, updated)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (library_id, mbid) DO UPDATE SET"
            " state = excluded.state, detail = excluded.detail, updated = excluded.updated",
            (library, mbid, state, text, _now()),
        )
        self.changed(library)

    def all(self, library: int, texts: bool = True) -> dict[str, dict[str, Any]]:
        """What was found for each, or, for a list of them, that but for the biographies' words,
        which were most of what the Artists view was sent."""
        less = f"'$.bios', '$.bio.text', '$.{BACK}', '$.{REFRESHED}'"
        detail = "detail" if texts else f"json_remove(detail, {less})"
        rows = self.conn.execute(
            f"SELECT id, mbid, state, {detail}, updated FROM artists WHERE library_id = ?",  # noqa: S608
            (library,),
        ).fetchall()
        return {
            mbid: {"id": i, "state": state, "detail": json.loads(detail), "updated": updated}
            for i, mbid, state, detail, updated in rows
        }

    def one(self, library: int, mbid: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT id, state, detail FROM artists WHERE library_id = ? AND mbid = ?",
            (library, mbid),
        ).fetchone()
        return {"id": row[0], "state": row[1], "detail": json.loads(row[2])} if row else None

    def set(self, artist: int, state: str, detail: Mapping[str, Any]) -> None:
        text = self._noted(state, detail, "id = ?", artist)
        self.conn.execute(
            "UPDATE artists SET state = ?, detail = ?, updated = ? WHERE id = ?",
            (state, text, _now(), artist),
        )
        self.changed(self._of(artist))

    def albums(self, library: int) -> dict[str, dict[str, Any]]:
        """Albums credited to several artists, by release (schema 25): the artist picked to
        show with each (None: the first credited), and what was written for it."""
        rows = self.conn.execute(
            "SELECT release, mbid, written FROM album_artists WHERE library_id = ?", (library,)
        ).fetchall()
        return {r: {"mbid": m, "written": json.loads(w)} for r, m, w in rows}

    def pick(self, library: int, release: str, mbid: str) -> None:
        self.conn.execute(
            "INSERT INTO album_artists (library_id, release, mbid, updated) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (library_id, release) DO UPDATE SET"
            " mbid = excluded.mbid, updated = excluded.updated",
            (library, release, mbid, _now()),
        )
        self.changed(library)

    def wrote(self, library: int, release: str, written: list[dict[str, Any]]) -> None:
        self.conn.execute(
            "INSERT INTO album_artists (library_id, release, written, updated)"
            " VALUES (?, ?, ?, ?)"
            " ON CONFLICT (library_id, release) DO UPDATE SET"
            " written = excluded.written, updated = excluded.updated",
            (library, release, json.dumps(written), _now()),
        )
        self.changed(library)

    def found_again(self, library: int, release: str, file: Mapping[str, Any], at: str) -> None:
        """A file written into an album is in another folder by now (tidying.renamed)."""
        written = (self.albums(library).get(release) or {}).get("written") or []
        self.wrote(library, release, [{**w, "folder": at} if w == file else w for w in written])

    def forget(self, artist: int) -> None:
        library = self._of(artist)
        self.conn.execute("DELETE FROM artists WHERE id = ?", (artist,))
        self.changed(library)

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


# MusicBrainz's special artist for compilations: not an artist, so no picture or biography
# is looked up for it (Claude's call, rc.12 findings).
VARIOUS_ARTISTS = "89ad4ac3-39f7-470e-963a-56509c546377"


def _called(name: Any) -> str:
    """An artist's name to compare with a folder's: "Beatles, The" is "The Beatles", and what
    a folder's name can't hold, such as a slash, doesn't count."""
    text = re.sub(r"^the\s+|\s*,\s*the$", "", str(name or "").strip(), flags=re.IGNORECASE)
    return letters(text) or text.casefold()


def joined(
    albums: Sequence[Mapping[str, Any]], discs: Mapping[str, Sequence[str]]
) -> list[dict[str, Any]]:
    """The folders' credits with each album of disc folders as one album, in its own folder
    (decision 0076): its discs' folders aren't albums, nor its folder an artist's."""
    piece = {p: album for album, pieces in discs.items() for p in pieces}
    out: dict[str, dict[str, Any]] = {}
    for album in albums:
        folder = piece.get(album["folder"], album["folder"])
        known = out.setdefault(folder, {**album, "folder": folder})
        if not known["credits"]:
            known["credits"] = album["credits"]
        if known["release"] != album["release"]:
            known["release"] = ""
    return list(out.values())


UNREAD = (
    "The curator couldn’t read this artist’s albums. Their files are as they were, and nothing is "
    "looked up or written for it."
)
_UNREAD = "unread:"


def unread_key(folder: str) -> str:
    """What stands for the artist of an album whose credits couldn't be read."""
    return _UNREAD + folder


def _unread_artist(mbid: str, albums: list[str]) -> dict[str, Any]:
    """An artist that can't be read: listed with its albums, and says so; nothing is looked up
    for it or written for it."""
    name = mbid.removeprefix(_UNREAD).rsplit("/", 1)[-1] if mbid.startswith(_UNREAD) else mbid
    return {
        "mbid": mbid,
        "name": name,
        "albums": albums,
        "shared": [],
        "folder": None,
        "error": UNREAD,
    }


def readable(entry: Mapping[str, Any]) -> Mapping[str, Any]:
    """An artist's entry, for something that writes: said, not written, where it can't be read."""
    if entry.get("error"):
        raise Said(UNREAD)
    return entry


def album_artists(albums: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each album artist with a MusicBrainz artist: its name, its albums, those credited to
    other artists too ("shared", decision 0080), and its own folder (None without one). An
    album credited to several artists is filed under the first (decision 0062): only its
    folder counts for the first, and it is listed under each.

    An artist's own folder is the one that has its name, whatever else is in it: an album
    not identified yet, or one by someone else, kept many artists from having any (rc.29
    findings). Without one, it is the one folder holding its albums and no one else's."""
    by_artist: dict[str, dict[str, Any]] = {}
    out: dict[str, dict[str, Any]] = {}
    by_parent: dict[str, set[str]] = defaultdict(set)
    music = {str(album["folder"]) for album in albums}

    def add(album: Mapping[str, Any]) -> None:
        credited = album["credits"]
        parent = str(PurePosixPath(album["folder"]).parent)
        parent = "" if parent == "." else parent
        owner = credited[0][0] if credited else ""
        by_parent[parent].add(owner)
        if not owner or owner == VARIOUS_ARTISTS:
            return
        for n, (mbid, name) in enumerate(credited):
            if mbid == VARIOUS_ARTISTS:
                continue
            entry = by_artist.setdefault(
                mbid,
                {
                    "mbid": mbid,
                    "name": "",
                    "albums": [],
                    "shared": [],
                    "parents": Counter(),
                    "names": set(),
                    # The albums each way of writing its name is on.
                    "spelt": defaultdict(list),
                },
            )
            if name and of_all(credited):
                entry.setdefault("with_others", name)
            elif name:
                entry["spelt"][name].append(album["folder"])
            entry["names"].add(_called(name))
            entry["albums"].append(album["folder"])
            if len(credited) > 1:
                entry["shared"].append(album["folder"])
            if n == 0 and parent:
                entry["parents"][parent] += 1
            elif n == 0:
                entry["top"] = True

    def unread_album(album: Mapping[str, Any]) -> Callable[[Exception], None]:
        """An album whose credits can't be read stands as an artist that can't be read."""

        def stand(_: Exception) -> None:
            folder = str(album.get("folder"))
            out[unread_key(folder)] = _unread_artist(unread_key(folder), [folder])

        return stand

    for album in albums:
        contained(
            partial(add, album),
            unread_album(album),
            log,
            "An album's artists couldn't be read",
            album.get("folder") or "",
        )
    named: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for mbid, entry in by_artist.items():
        names = entry.pop("names") - {""}
        for parent, count in entry["parents"].items():
            # A folder that holds music itself is an album's too: its picture is that cover.
            if _called(PurePosixPath(parent).name) in names and parent not in music:
                named[parent].append((count, mbid))
    # Two artists of one name share its folder: it is the one's with more albums there.
    whose = {
        parent: max(claims)[1]
        for parent, claims in named.items()
        if len(claims) == 1 or max(claims)[0] > sorted(claims)[-2][0]
    }

    def made(mbid: str, entry: dict[str, Any]) -> dict[str, Any]:
        parents = entry.pop("parents")
        spread = len(parents) + bool(entry.pop("top", False)) > 1
        mine = [p for p in parents if whose.get(p) == mbid]
        only = next(iter(parents)) if len(parents) == 1 and not spread else None
        if mine:
            entry["folder"] = min(mine, key=lambda p: (-parents[p], p))
        else:
            entry["folder"] = only if only and by_parent[only] == {mbid} else None
            if entry["folder"] in music:
                # Tracks lie beside its albums there, whose cover a folder.jpg would be.
                entry["tracks"] = True
        # Without a name of its own, by its album's, which is of all that are on it.
        entry["name"] = best(alone(entry["spelt"])) or entry.pop("with_others", "")
        entry.pop("with_others", None)
        return entry

    def unread_artist(mbid: str, entry: Mapping[str, Any]) -> Callable[[Exception], dict[str, Any]]:
        return lambda _: _unread_artist(mbid, list(entry.get("albums") or []))

    for mbid, entry in by_artist.items():
        out[mbid] = contained(
            partial(made, mbid, entry),
            unread_artist(mbid, entry),
            log,
            "An artist couldn't be worked out",
            mbid,
        )
    return out


def several(albums: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """The albums credited to several artists (decision 0080), by folder: their release and
    their artists in order."""
    out = {}
    for album in albums:
        if len(album["credits"]) > 1:
            out[album["folder"]] = {"release": album["release"], "credits": album["credits"]}
    return out


def shown_of(credited: list[tuple[str, str]], picked: str | None) -> str:
    """The artist shown with an album: the one the user picked, else the first credited."""
    ids = [m for m, _ in credited]
    return picked if picked in ids else (ids[0] if ids else "")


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
    # Where each album is shown, by folder (decision 0079, MatchService.places); set when
    # the app is made. An album not named there is taken as in Library.
    places: Callable[[int], dict[str, str]] = field(default=lambda _library: {})
    # A cheap mark that changes with anything that changes those places
    # (MatchService.standing_mark); none: they are always worked out again.
    places_mark: Callable[[int], Hashable] = field(default=lambda _library: None)
    # The albums credited to several artists as shown() last found them, by library, with all
    # they were made of: asked for twice for each artist of a refresh, they are worked out once.
    _shown: dict[int, tuple[Hashable, dict[str, dict[str, Any]]]] = field(default_factory=dict)
    # The biographies just found for another artist (art.py); set when the app is made.
    of_others: Callable[[str], list[dict[str, Any]]] = field(default=lambda _mbid: [])
    # Discographies asked lately, by server and artist, with when (an artist's page).
    discographies: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = field(
        default_factory=dict
    )

    def credited(self, library: int) -> list[dict[str, Any]]:
        """Each album's artists as its files credit them, an album of disc folders as one."""
        return joined(self.libraries.credited(library), self.libraries.discs(library))

    def _store(self, library: int) -> Settings | None:
        """The settings a library's look-ups follow: its profile's (decision 0070)."""
        return self.settings.of_library(library) if self.settings is not None else None

    def listed(self, library: dict[str, Any]) -> list[dict[str, Any]]:
        """Every album artist of the library: its folder, which files it has there now, and
        what was found for it."""
        entries, found = self._entries(library)
        return self._merged(entries, found, _has(Path(library["folder"]), entries))

    async def listed_now(self, library: dict[str, Any]) -> list[dict[str, Any]]:
        """listed, in a thread: on a large library over a slow share, a file check per
        artist held every request up (rc.9 findings)."""
        return await asyncio.to_thread(self.listed, library)

    def _entries(
        self, library: dict[str, Any]
    ) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, Any]]:
        found = self.artists.all(library["id"], texts=False)
        artists = album_artists(self.credited(library["id"]))

        def spelled(mbid: str, entry: dict[str, Any]) -> None:
            if entry.get("error"):
                return
            # As MusicBrainz writes it, where an album does, or where none names it.
            known = str(((found.get(mbid) or {}).get("detail", {}).get("facts") or {}).get("name"))
            known = "" if known == "None" else known
            spelt = alone(entry.pop("spelt"), known)
            entry["name"] = best(spelt, known) or entry["name"]
            if len(spelt) > 1:
                entry["ways"] = [
                    {
                        "name": n,
                        "albums": len(on),
                        "known": n == known,
                        "apart": "" if n == entry["name"] else apart(entry["name"], n),
                    }
                    for n, on in sorted(
                        spelt.items(), key=lambda w: (w[0] != entry["name"], -len(w[1]), w[0])
                    )
                ]

        def unspelled(mbid: str, entry: dict[str, Any]) -> Callable[[Exception], None]:
            def stand(_: Exception) -> None:
                albums = list(entry.get("albums") or [])
                entry.clear()
                entry.update(_unread_artist(mbid, albums))

            return stand

        for mbid, entry in artists.items():
            contained(
                partial(spelled, mbid, entry),
                unspelled(mbid, entry),
                log,
                "An artist's names couldn't be read",
                mbid,
            )
        shown = self.shown(library["id"])

        def with_albums(folder: str, album: Mapping[str, Any]) -> None:
            with_it = artists.get(album["shown"])
            if with_it is not None and album["in_library"]:
                with_it.setdefault("shown", []).append(folder)
            for w in album["written"]:
                if w.get("mbid") in artists:
                    wrote = artists[w["mbid"]].setdefault("wrote", [])
                    if folder not in wrote:
                        wrote.append(folder)

        for folder, album in shown.items():
            contained(
                partial(with_albums, folder, album),
                lambda _: None,
                log,
                "An album shown with an artist couldn't be read",
                folder,
            )
        entries = sorted(artists.items(), key=lambda kv: kv[1]["name"].casefold())
        return entries, found

    def shown(self, library: int) -> dict[str, dict[str, Any]]:
        """Each album credited to several artists (decision 0080), by folder: its release,
        its artists, the one shown with it, whether the user picked it, what the curator
        wrote into its folder for that artist, and whether it is in Library: only then is
        anything written into it (decision 0079), while what was written can always go. What it
        gives is shared, and not to be changed."""
        mark = self.places_mark(library)
        key = None
        if mark is not None:
            # Of what the albums, their folders, the places and what was written are made of.
            written = self.artists.conn.execute(
                "SELECT release, mbid, written FROM album_artists WHERE library_id = ?"
                " ORDER BY release",
                (library,),
            ).fetchall()
            key = (mark, self.libraries.summed(library), tuple(tuple(row) for row in written))
            kept = self._shown.get(library)
            if kept is not None and kept[0] == key:
                return dict(kept[1])
        rows = self.artists.albums(library)
        where = self.places(library)
        out = {}
        for folder, album in several(self.credited(library)).items():
            row = rows.get(album["release"]) or {}
            written = [w for w in row.get("written") or [] if w.get("folder") == folder]
            out[folder] = {
                "release": album["release"],
                "credits": [{"mbid": m, "name": n} for m, n in album["credits"]],
                "shown": shown_of(album["credits"], row.get("mbid")),
                "picked": bool(row.get("mbid")),
                "written": written,
                "in_library": where.get(folder, "library") == "library",
            }
        if key is not None:
            self._shown[library] = (key, out)
        return dict(out)

    @staticmethod
    def _merged(
        entries: list[tuple[str, dict[str, Any]]],
        found: dict[str, Any],
        has: dict[str, list[str] | None],
    ) -> list[dict[str, Any]]:
        out = []
        for mbid, entry in entries:
            kept = found.get(mbid)
            out.append(
                {
                    "shown": [],
                    "wrote": [],
                    **entry,
                    "has": has.get(entry["folder"] or "") or [],
                    **(
                        {"error": UNREAD}
                        if entry["folder"]
                        and entry["folder"] in has
                        and has[entry["folder"]] is None
                        else {}
                    ),
                    "id": kept["id"] if kept else None,
                    "state": kept["state"] if kept else None,
                    "detail": kept["detail"] if kept else None,
                }
            )
        return out

    def wanted(self, library: dict[str, Any]) -> list[dict[str, Any]]:
        return wanted_of(self.listed(library))

    def let_go(self, own: Iterable[str]) -> None:
        """The curator's copies of the user's own pictures that are back in their folders, but
        for one that another artist's was too."""
        for name in own:
            if not self.artists.conn.execute(
                "SELECT 1 FROM artists WHERE instr(detail, ?) LIMIT 1", (name,)
            ).fetchone():
                (self.staging / name).unlink(missing_ok=True)

    def root(self, library: int) -> Path:
        """The library's folder."""
        found = self.libraries.found(library)
        return Path(found["folder"] if found else "")

    def params(self, library: int) -> dict[str, Any]:
        """What a look-up needs: the keys travel to the worker only, never to a log. The
        sources' order is the library's profile's (decision 0070)."""
        keys = {name: self.keys.keys.get(name) for name in ("fanart", "theaudiodb")}
        ready = {name: bool(value) for name, value in keys.items()}
        return {
            "user_agent": USER_AGENT,
            "musicbrainz": self.server(),
            "keys": keys,
            "order": {
                t: used(self._store(library), t, ready)
                for t in ("picture", "background", "biography")
            },
            "staging": str(self.staging),
        }


ARTISTS_KEY = web.AppKey("artists", ArtistService)


def adopt(service: ArtistService) -> None:
    """What a version before 0107 had found for artists, waiting for a second go-ahead, is
    written at the first start after it; without a folder for it, it is kept in the curator."""
    for library in service.libraries.all(counts=False):
        ids = []
        for found in service.artists.all(int(library["id"])).values():
            if found["state"] != "found":
                continue
            if waiting(found["detail"], "found"):
                service.artists.set(found["id"], "writing", found["detail"])
                ids.append(int(found["id"]))
            else:
                service.artists.set(found["id"], "kept", found["detail"])
        if ids:
            job = queue_files(service, library, ids, "write")
            log.info("Job %d: what was found for %d artists before", job, len(ids))


# A refresh (decision 0131) ------------------------------------------------------------

BETTER = "Your sources have nothing else, or nothing better, than what is there."
YOURS = "What you chose or put there yourself stays."
MEANWHILE = "It was changed while its pictures and biography were looked for. Refresh it again."


def refreshed(params: Mapping[str, Any]) -> list[str]:
    """The topics a refresh is of; none for any other job."""
    said = params.get("refresh") or {}
    return [t for t in TOPICS if t in said.get("topics", TOPICS)] if said else []


def chosen(detail: Mapping[str, Any]) -> list[str]:
    """The topics the user chose for an artist: its pictures, and a biography picked among
    those found, which, before one was marked so, wasn't the first of them."""
    bio, first = detail.get("bio") or {}, (detail.get("bios") or [{}])[0]
    picked = detail.get(PICKED) or (bio and first and bio.get("source") != first.get("source"))
    return [*(detail.get("by_hand") or []), *(["bio"] if picked else [])]


def _seen(found: Mapping[str, Any] | None) -> str:
    """What a refresh goes by, to tell whether it is another by the time it has looked."""
    detail = found["detail"] if found else {}
    of = [detail.get(k) for k in (*TOPICS, "by_hand", "written", "replaced")]
    said = json.dumps([found["state"] if found else None, *of], sort_keys=True)
    return hashlib.sha256(said.encode()).hexdigest()


def _there(service: ArtistService, library: int, mbid: str, topics: list[str]) -> dict[str, Any]:
    """What an artist has, for a refresh to hold what it finds against (afresh): what is kept
    of it, its folder, and the files the curator wrote there and into the albums shown with it."""
    found = service.artists.one(library, mbid)
    detail = found["detail"] if found else {}
    stays = _stays(service.staging, found["state"] if found else "failed", detail)
    entry = readable(album_artists(service.credited(library)).get(mbid) or {})
    folder, written = entry.get("folder") or "", detail.get("written") or []
    albums = {f: a["written"] for f, a in service.shown(library).items() if _with(a, mbid)}
    return {
        "root": str(service.root(library)),
        "folder": folder,
        "tracks": bool(entry.get("tracks")),
        "topics": topics,
        "has": {t: detail[t] for t in topics if t in stays},
        "chosen": [t for t in chosen(detail) if t in stays],
        "written": [*written, *(detail.get("meant") or [])],
        "files": [
            {"folder": at, "name": w["name"], "sha256": w["sha256"]}
            for at, files in {**({folder: written} if folder else {}), **albums}.items()
            for w in files
        ],
        "albums": list(albums),
        "seen": _seen(found),
    }


def _with(album: Mapping[str, Any], mbid: str) -> bool:
    """Whether an artist's picture and biography go into an album (ArtistService.shown)."""
    return bool(album["shown"] == mbid and album["in_library"])


def _of_refresh(detail: Mapping[str, Any], job: Any) -> dict[str, Any] | None:
    """What a refresh changed of an artist, by its job (_renewed)."""
    kept: dict[str, dict[str, Any]] = detail.get(REFRESHED) or {}
    return kept.get(str(job))


def _recent(detail: Mapping[str, Any]) -> dict[str, Any]:
    """The refreshes of an artist that are shown still, and undone."""
    since = time.time() - fresh.KEPT_FOR
    return {job: r for job, r in (detail.get(REFRESHED) or {}).items() if r["at"] > since}


def _without(detail: Mapping[str, Any], *keys: str) -> dict[str, Any]:
    return {k: v for k, v in detail.items() if k not in keys}


def _is(detail: Mapping[str, Any], topic: str) -> Any:
    """What an artist has for a topic, to compare: the picture's name, the biography's words."""
    return (detail.get(topic) or {}).get("text" if topic == "bio" else "staged")


def _renewed(
    job: int,
    state: str | None,
    prior: Mapping[str, Any],
    stays: Sequence[str],
    detail: Mapping[str, Any],
) -> dict[str, Any]:
    """An artist's detail with what a refresh found better, and what it was before kept with
    it, for its Undo."""
    takes = detail.get("takes") or []
    recent = _recent(prior)
    gone = [t for t in TOPICS if t not in stays]  # put back, or not kept any more
    kept = _without(prior, REFRESHED, "error", "errors", "put_back", "changed_since", *gone)
    if errors := detail.get("errors"):
        kept["errors"] = errors
    if takes or not stays:
        kept["facts"] = detail.get("facts") or prior.get("facts") or {}
    if takes:
        kept = _without(kept, "write_error") | {topic: detail[topic] for topic in takes}
        if "bio" in takes:
            kept = {**_without(kept, PICKED), "bios": detail["bios"]}
        if hand := kept.get("by_hand"):
            kept["by_hand"] = [t for t in hand if t not in takes]
        if given := detail.get("given"):
            kept["replaced"] = given_way(prior.get("replaced"), given)
        recent[str(job)] = {
            "at": time.time(),
            "state": state,
            "detail": _without(prior, REFRESHED, BACK),
            "topics": takes,
            "to": {topic: _is(kept, topic) for topic in takes},
            "held": detail["held"],
            "given": bool(given),
            "folder": detail["folder"],
            "albums": detail["albums"],
        }
    return {**kept, **({REFRESHED: recent} if recent else {})}


def _stands(found: Mapping[str, Any] | None, job: int, topic: str) -> bool:
    detail = found["detail"] if found else {}
    record = _of_refresh(detail, job)
    if record is None or topic not in record["topics"] or topic in chosen(detail):
        return False
    return bool(_is(detail, topic) == record["to"][topic])


def refresh_stands(service: ArtistService, library: int, mbid: str, job: int, topic: str) -> bool:
    """Whether what a refresh (its job) brought of an artist for a topic is what is there now:
    not once it was undone, put back, or another was chosen or found since."""
    return _stands(service.artists.one(library, mbid), job, topic)


def refresh_undone(
    service: ArtistService, library: int, mbid: str, job: int, topics: Sequence[str]
) -> int | None:
    """A job that gives an artist back what it had before a refresh (its job), of these topics;
    None where nothing of them stands any more, or its files are being written just now."""
    jobs = refresh_undone_all(service, library, [(mbid, job, topics)])
    return jobs[0] if jobs else None


def refresh_undone_all(
    service: ArtistService, library: int, wanted: Sequence[tuple[str, int, Sequence[str]]]
) -> list[int]:
    """Jobs that give artists back what they had before a refresh: one for all that go back the
    same way (the refresh's job, and the topics), where each had its own, and the sheet listed
    hundreds of them. Each wanted is an artist, the job and the topics; those that nothing
    stands of any more, or whose files are being written just now, are left out. The jobs."""
    waiting = service.jobs.pending_subjects([f"{library}:you"])
    groups: dict[tuple[int, tuple[str, ...]], list[str]] = {}
    going: list[tuple[dict[str, Any], int, list[str]]] = []
    for mbid, job, hoped in wanted:
        found = service.artists.one(library, mbid)
        topics = [t for t in TOPICS if t in hoped and _stands(found, job, t)]
        if found is None or not topics:
            continue
        if found["state"] == "writing" and str(found["id"]) not in waiting:
            continue
        going.append((found, job, topics))
    # All set to be written in one go, as they are asked for.
    with whole(service.artists.conn):
        for found, job, topics in going:
            service.artists.set(found["id"], "writing", found["detail"])
            groups.setdefault((job, tuple(topics)), []).append(str(found["id"]))
    return [
        service.jobs.add(
            f"{library}:you",
            "artist-files",
            ids,
            {"library": library, "action": "undo", "of": job, "topics": list(topics), "artists": 1},
        )
        for (job, topics), ids in groups.items()
    ]


def _as_before(
    detail: Mapping[str, Any], record: Mapping[str, Any], topics: Sequence[str]
) -> tuple[dict[str, Any], bool]:
    """An artist's detail with these topics as they were before a refresh; and whether it is
    all as it was then: nothing else of the artist, nor of the refresh, is another since."""
    was = record["detail"]
    names = {name for topic in topics for name in TOPIC_FILES[topic]}

    def beside(of: Mapping[str, Any]) -> list[Any]:
        files = [w for w in of.get("written") or [] if w["name"] not in {*names, NFO}]
        hand = sorted({*(of.get("by_hand") or [])} - {*topics})
        told = "bio" in topics or "bio" in written_topics(of)
        own = [f for f in of.get("replaced") or [] if stands_for(str(f["name"])) not in names]
        return [hand, told, own, files, *(of.get(t) for t in TOPICS if t not in topics)]

    moved = was.get("written_in") and was["written_in"] != detail.get("written_in")
    if {*record["topics"]} <= {*topics} and beside(detail) == beside(was) and not moved:
        return dict(was), True
    keys = {*topics, *(("bios", PICKED) if "bio" in topics else ())}
    out = _without(detail, *keys, REFRESHED) | {k: was[k] for k in keys if k in was}
    hand = {*(detail.get("by_hand") or [])} - {*topics}
    out["by_hand"] = sorted(hand | ({*(was.get("by_hand") or [])} & {*topics}))
    out["written"] = [
        *(w for w in was.get("written") or [] if w["name"] in names),
        *(w for w in detail.get("written") or [] if w["name"] not in names),
    ]
    own = _own_back(detail, record, topics)
    out["replaced"] = [file for file in detail.get("replaced") or [] if file not in own]
    return out, False


def _own_back(
    detail: Mapping[str, Any], record: Mapping[str, Any], topics: Sequence[str]
) -> list[dict[str, Any]]:
    """The user's own files that gave way to a refresh for these topics."""
    names = {name for topic in topics for name in TOPIC_FILES[topic]}
    before = record["detail"].get("replaced") or []
    given = [file for file in detail.get("replaced") or [] if file not in before]
    return [file for file in given if stands_for(str(file["name"])) in names]


def _to_undo(
    here: Path, tracks: bool, found: Mapping[str, Any], params: Mapping[str, Any]
) -> dict[str, Any]:
    """What is to be done in an artist's folder to undo a refresh (_undone), and which files
    are the curator's from here on (meant)."""
    detail, topics = _without(found["detail"], "meant"), params["topics"]
    noted, written = found["detail"].get("meant") or [], detail.get("written") or []
    out = {"files": [], "nfo": None, "names": [], "own": [], "written": [*written, *noted]}
    if (record := _of_refresh(detail, params["of"])) is None:
        return {**out, "meant": noted}  # undone already
    was, whole = _as_before(detail, record, topics)
    names = {name for topic in topics for name in TOPIC_FILES[topic]}
    held = {h["name"]: h for h in record["held"] if h["folder"] == record["folder"]}
    ours = {w["name"] for w in written}
    text = held.get(NFO, {}).get("text")
    if not whole:
        # The biography's file credits the pictures.
        stays = was.get("bio") and NFO in (held if "bio" in topics else ours)
        text = nfo(_as_credited(here, was, [], tracks, True), found["mbid"]) if stays else None
    files = [h for name, h in held.items() if name in names and name != NFO]
    planned = {h["name"]: h["sha256"] for h in files}
    if text is not None:
        planned[NFO] = hashlib.sha256(text.encode()).hexdigest()
    return {
        **out,
        "files": files,
        "nfo": text,
        "names": sorted(names | ({NFO} & ours)),
        "own": _own_back(detail, record, topics),
        "meant": [*noted, *({"name": n, "sha256": sha} for n, sha in planned.items())],
    }


def _put_as_before(
    service: ArtistService,
    params: Mapping[str, Any],
    found: Mapping[str, Any],
    kept: Mapping[str, Any],
    done: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    """An artist's detail once a refresh is undone in its folder. Gives what the albums shown
    with it had then, by folder, where all of it is as before."""
    topics, record = params["topics"], _of_refresh(kept, params["of"])
    if record is None:
        return {}
    was, whole = _as_before(kept, record, topics)
    new = {w["name"]: w for w in done["written"]}
    before = [w for w in was.get("written") or [] if w["name"] not in done["skipped"]]
    if before or "written" in was:
        was["written"] = [{**w, **new.get(w["name"], {})} for w in before]
    if back := [*(was.get("replaced") or []), *done["replaced"]]:
        was["replaced"] = back
    state = "written" if before else "kept"
    if whole:
        state = record["state"] or "undone"
        was = was or {"name": kept.get("name"), "waiting": []}
    rest = {k: r for k, r in _recent(kept).items() if k != str(params["of"])}
    if left := [t for t in record["topics"] if t not in topics]:
        rest[str(params["of"])] = {**record, "topics": left}
    service.artists.set(found["id"], state, was | ({REFRESHED: rest} if rest else {}))
    gave = {f["kept"] for f in kept.get("replaced") or []}
    service.let_go(gave - {f["kept"] for f in was.get("replaced") or []})
    held = {(h["folder"], h["name"]): h for h in record["held"]} if whole else {}
    return {
        at: {
            "picture": held.get((at, "artist.jpg"), {}).get("kept"),
            "nfo": held.get((at, NFO), {}).get("text"),
        }
        for at in (record["albums"] if whole else [])
    }


def _off(kept: Mapping[str, Any], job: Any, detail: Mapping[str, Any]) -> dict[str, Any]:
    """An artist's detail as given, with the refreshes kept of it but for one."""
    rest = {k: r for k, r in (kept.get(REFRESHED) or {}).items() if k != str(job)}
    return {**detail, **({REFRESHED: rest} if rest else {})}


def let_go_of_refreshes(service: ArtistService) -> int:
    """What artists had before refreshes that aren't shown any more isn't kept any longer."""
    rows = service.artists.conn.execute(
        "SELECT id FROM artists WHERE state != 'writing' AND instr(detail, ?)",
        (f'"{REFRESHED}"',),
    ).fetchall()
    gone = 0
    for (number,) in rows:
        found = service.artists.get(int(number))
        if found is None or (recent := _recent(found["detail"])) == found["detail"].get(REFRESHED):
            continue
        rest = _without(found["detail"], REFRESHED)
        rest |= {REFRESHED: recent} if recent else {}
        service.artists.set(found["id"], found["state"], rest)
        gone += 1
    return gone


def _same_file(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    return bool(a["name"] == b["name"] and a["sha256"] == b["sha256"])


def _run_began(
    service: ArtistService,
    job: Mapping[str, Any],
    detail: dict[str, Any],
    folder: str,
    planned: Mapping[str, str],
    written: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """An artist's detail with what this run is about to replace of the curator's own files in
    its folder, kept in the curator, so that putting back the run brings it back."""
    replacing = [w for w in written if w["name"] in planned and planned[w["name"]] != w["sha256"]]
    runs = {k: v for k, v in (detail.get(RUNS) or {}).items() if k != str(job["id"])}
    was = _held(
        service.root(int(job["params"]["library"])),
        service.staging,
        [{**w, "folder": folder} for w in replacing],
    )
    if not was:
        return {**_without(detail, RUNS), **({RUNS: runs} if runs else {})}
    return {**detail, RUNS: {**runs, str(job["id"]): {"wrote": [], "was": was}}}


def _run_done(
    service: ArtistService,
    job: Mapping[str, Any],
    kept: dict[str, Any],
    new: Sequence[Mapping[str, Any]],
) -> None:
    """What a run wrote for an artist, and what of the curator's own it replaced, noted in the
    artist's detail (kept, changed here) for putting the run back. `new`: the files that
    were written or written over, not those that were there already."""
    runs = dict(kept.get(RUNS) or {})
    key = str(job["id"])
    entry = runs.pop(key, {"wrote": [], "was": []})
    names = {n["name"] for n in new}
    wrote = [*(w for w in entry["wrote"] if w["name"] not in names), *new]
    if wrote:
        was = [h for h in entry["was"] if h["name"] in names]
        runs[key] = {
            "wrote": [{"name": w["name"], "sha256": w["sha256"]} for w in wrote],
            "was": was,
        }
    runs = dict(list(runs.items())[-RUNS_KEPT:])
    service.let_go(
        {h["kept"] for r in (kept.get(RUNS) or {}).values() for h in r["was"] if "kept" in h}
        - {h["kept"] for r in runs.values() for h in r["was"] if "kept" in h}
    )
    kept.pop(RUNS, None)
    if runs:
        kept[RUNS] = runs


def _of_run(
    service: ArtistService, found: Mapping[str, Any], run: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The files of an artist that this run wrote and that are still on the books as written
    (not by another run since), and what it replaced of the curator's own. A run of an earlier
    version kept none: of it are only the files not chosen by hand and written within its
    time."""
    detail = found["detail"]
    written = detail.get("written") or []
    entry = (detail.get(RUNS) or {}).get(str(run))
    if entry is not None:
        files = [w for w in written if any(_same_file(w, o) for o in entry["wrote"])]
        return files, [h for h in entry["was"] if any(h["name"] == w["name"] for w in files)]
    job = service.jobs.get(run)
    if job is None or not job.get("started"):
        return [], []
    start = datetime.fromisoformat(job["started"]).timestamp()
    end = datetime.fromisoformat(job["finished"]).timestamp() if job.get("finished") else None
    hand = {n for t in detail.get("by_hand") or [] for n in TOPIC_FILES.get(t, ())}
    here = service.root(int(found["library"])) / str(detail.get("written_in") or "")

    def of_the_run(name: str) -> bool:
        try:
            at = (here / name).stat().st_mtime
        except OSError:
            return False
        return name not in hand and start - 2 <= at and (end is None or at <= end + 2)

    return [w for w in written if of_the_run(str(w["name"]))], []


def _run_put_back(
    service: ArtistService,
    found: Mapping[str, Any],
    kept: dict[str, Any],
    run: int,
    done: Mapping[str, Any],
) -> None:
    """An artist's detail once one run is put back: the files it wrote are no longer the
    curator's, but what it replaced is, as it was; all else of the artist stays."""
    files, was = _of_run(service, found, run)
    gone = {str(n) for n in done["removed"]}
    back = {n for n in done.get("restored") or []}
    now = [w for w in kept.get("written") or [] if not (w["name"] in gone and w in files)]
    now += [{"name": h["name"], "sha256": h["sha256"]} for h in was if h["name"] in back]
    runs = {k: v for k, v in (kept.get(RUNS) or {}).items() if k != str(run)}
    service.let_go({h["kept"] for h in was if "kept" in h})
    kept.pop(RUNS, None)
    kept.update(
        written=now,
        put_back=done["removed"],
        changed_since=done["kept"],
        waiting=[],
        **({RUNS: runs} if runs else {}),
    )
    service.artists.set(found["id"], "written" if now else "undone", kept)


def artist_hooks(service: ArtistService, store: fresh.Store | None = None) -> Hooks:
    def prepare(job: dict[str, Any], mbid: str) -> dict[str, Any]:
        library = int(job["params"]["library"])
        params = service.params(library)
        if topics := refreshed(job["params"]):
            asked = ["biography" if t == "bio" else t for t in topics]
            params["order"] = {t: s if t in asked else [] for t, s in params["order"].items()}
            params["there"] = _there(service, library, mbid, topics)
            if store is not None:
                params["fresh_pictures"] = str(store.pictures)
        return params

    def known(job: dict[str, Any], mbid: str) -> Any:
        """A refresh cut off once what it found was kept: written, not looked for again."""
        if not refreshed(job["params"]):
            return None
        found = service.artists.one(int(job["params"]["library"]), mbid)
        return {"state": "found"} if found and _of_refresh(found["detail"], job["id"]) else None

    def record(job: dict[str, Any], mbid: str, outcome: str, detail: Any) -> Any:
        library = int(job["params"]["library"])
        names = job["params"].get("names") or {}
        before = service.artists.one(library, mbid)
        prior = dict(before["detail"]) if before else {}
        again, yours = outcome == "done" and bool(refreshed(job["params"])), False
        if again and before is not None:
            homeless = before["state"] == "kept"
            if _of_refresh(prior, job["id"]):
                return (
                    {"state": "kept", "reason": KEPT, "code": "no folder"} if homeless else detail
                )
            if before["state"] == "writing" or detail.get("seen", _seen(before)) != _seen(before):
                return {"state": "not done", "reason": MEANWHILE}
        if again:
            yours = bool((detail.get("fresh") or {}).get("kept"))
        detail = fresh.taken_out(store, job, mbid, detail)
        # Being written as the service stopped (_meant): the files are the curator's still.
        meant = prior.pop("meant", None)
        if outcome != "done" or detail.get("state") != "found":
            prior, meant = _settled(service.root(library), {**prior, "meant": meant}), None
        # What the curator wrote, by hand or before, stays written and the curator's to put
        # back; so does all else the artist has, and a look-up adds what it lacks (0064).
        mine, was = written_topics(prior), before["state"] if before else "failed"
        if prior.get("written_in"):
            # What was written and is gone from the folder is asked for, and written, again.
            here = service.root(library) / str(prior["written_in"])
            gone = lost_topics(here, prior.get("written") or [])
            mine = [t for t in mine if t not in gone]
        stays = _stays(service.staging, was, prior)
        if outcome != "done":
            state = "written" if mine else "failed" if was in ("writing", "nothing") else was
            name = prior.get("name") or names.get(mbid, "")
            kept = {**prior, "name": name, "error": plain(str(detail))}
            service.artists.keep(library, mbid, state, kept)
            return detail
        takes = (detail.get("takes") or []) if again else []
        if again and not takes and (yours or stays):
            # As it is, but that its last look-up may have failed.
            if "error" in prior and was != "failed":
                service.artists.keep(library, mbid, was, _without(prior, "error"))
            return {"state": "nothing", "reason": YOURS if yours else BETTER}
        name = names.get(mbid) or (detail.get("facts") or {}).get("name", "")
        if again:
            state = before["state"] if before else None
            kept = {"name": name, **_renewed(int(job["id"]), state, prior, stays, detail)}
        else:
            kept = {**detail, "name": name}
            for topic in {*mine, *stays}:
                if topic in stays:
                    kept[topic] = prior[topic]
                else:
                    kept.pop(topic, None)
            if "bio" in stays:
                # The one shown is among those to choose from, also one found for another (0112).
                bio, listed = prior["bio"], kept.get("bios") or prior.get("bios") or []
                same = [bio if b.get("source") == bio.get("source") else b for b in listed]
                kept["bios"] = same if bio in same else [*same, bio]
            for carried in (
                *("written", "written_in", "written_by", "skipped", "by_hand", RUNS),
                *("former", "replaced", REFRESHED, *((PICKED,) if "bio" in stays else ())),
            ):
                if prior.get(carried):
                    kept[carried] = prior[carried]
        # With a refresh, not once more what the user's own files left no room for.
        asked = [t for t in TOPICS if t not in mine and not (again and was == "written")]
        kept["waiting"] = [t for t in TOPICS if kept.get(t) and (t in takes or t in asked)]
        homeless = not readable(album_artists(service.credited(library)).get(mbid) or {}).get(
            "folder"
        )
        if homeless:
            # No folder of its own (decision 0080): kept in the curator, and only what goes
            # into the albums shown with it is written there.
            shown = any(
                a["shown"] == mbid and a["in_library"] for a in service.shown(library).values()
            )
            kept["waiting"] = [t for t in kept["waiting"] if t != "background"] if shown else []
        found = detail.get("state") == "found" and (bool(takes) or not again)
        # Written at once (decision 0107), else kept in the curator.
        state = "written" if mine else "kept" if found or stays else "nothing"
        if kept["waiting"]:
            state = "writing"
        if meant:
            kept["meant"] = meant
            if state != "writing":
                kept = _settled(service.root(library), kept)
                state = "written" if kept.get("written") else state
        service.artists.keep(library, mbid, state, kept)
        came = {"picture": bool(detail.get("picture")), "bio": bool(detail.get("bio"))}
        if state == "writing":
            return {**came, "state": "found"}
        if state == "kept" and found:
            return {**came, "state": "kept", "reason": KEPT, "code": "no folder"}
        why = {} if state == "written" else {"reason": detail.get("reason") or NOTHING}
        return {**came, "state": "written" if state == "written" else "nothing", **why}

    def then(job: dict[str, Any], mbid: str, detail: Any) -> list[Step]:
        """What was found is written into the artist's folder, and into the albums shown
        with it, before the next artist is looked up (decision 0107)."""
        library = int(job["params"]["library"])
        found = service.artists.one(library, mbid)
        if detail.get("state") != "found" or found is None:
            return []
        params = {"library": library, "action": "write"}
        if record := _of_refresh(found["detail"], job["id"]):
            # By name, as they may be written already, and not said to be (known).
            named = {*record["topics"], *waiting(found["detail"], "found")}
            params |= {"refresh": job["params"]["refresh"], "replace": record["given"]}
            params["topics"] = [t for t in TOPICS if t in named]
        write = {**job, "kind": "artist-files", "params": params}
        return [Step(write, str(found["id"]))]

    return Hooks(prepare=prepare, record=record, then=then, known=known)


def _planned(params: Mapping[str, Any], album: bool = False) -> dict[str, str]:
    """The files a unit is to write and their checksums: a picture waits by its own."""
    out: dict[str, str] = {}
    if picture := str(params.get("picture") or ""):
        names = files_of("picture", album or bool(params.get("tracks")))
        out |= dict.fromkeys(names, picture.split(".")[0])
    if background := str(params.get("background") or ""):
        out[BACKGROUND] = background.split(".")[0]
    if text := params.get("nfo"):
        out[NFO] = hashlib.sha256(str(text).encode()).hexdigest()
    return out


def _meant(
    here: Path,
    planned: Mapping[str, str],
    known: Sequence[Mapping[str, Any]],
    given: Sequence[Mapping[str, Any]] = (),
    over: bool = False,
) -> list[dict[str, str]]:
    """Which of these are the curator's from here on: noted before they are written, so that
    a stop just after leaves none that looks like the user's own (0107). A file there already
    is the user's, and stays so but for one that gives way (given). over: also those that take
    the place of the curator's own, for a refresh and its Undo."""
    names, going = {str(w["name"]) for w in known}, {str(g["name"]) for g in given}
    noted = {(w["name"], w["sha256"]) for w in known}
    return [
        {"name": name, "sha256": digest}
        for name, digest in planned.items()
        if (name not in names and (name in going or not os.path.lexists(here / name)))
        or (over and name in names and (name, digest) not in noted)
    ]


def _as_credited(
    here: Path, detail: Mapping[str, Any], topics: Sequence[str], tracks: bool, replace: bool
) -> dict[str, Any]:
    """An artist's detail as its artist.nfo credits it: without a picture that is neither in
    the folder nor about to be, as where the user's own stays. What a run cut off was writing
    (meant) is the curator's, so that the biography written again credits it."""
    written = [*(detail.get("written") or []), *(detail.get("meant") or [])]
    names, mine = {w["name"] for w in written}, {w["sha256"] for w in written}
    out = dict(detail)
    for topic in ("picture", "background"):
        staged = str((detail.get(topic) or {}).get("staged") or "")
        there = standing(here, files_of(topic, tracks))
        stays = bool(there) and not replace and names.isdisjoint(there)
        if staged.split(".")[0] not in mine and (topic not in topics or stays):
            out.pop(topic, None)
    return out


def _settled(root: Path, detail: Mapping[str, Any]) -> dict[str, Any]:
    """An artist's detail once nothing writes for it: of the files noted beforehand (_meant),
    those that are there are written."""
    kept = dict(detail)
    here = root / str(kept.get("written_in") or "")
    there = [w for w in kept.pop("meant", None) or [] if _same(here / w["name"], w["sha256"])]
    if there:
        kept["written"] = [*(kept.get("written") or []), *there]
    return kept


def settled_now(service: ArtistService, found: Mapping[str, Any]) -> dict[str, Any]:
    """The detail of an artist whose writing was cut off, with the files that are there."""
    kept = {k: v for k, v in found["detail"].items() if k != BACK}
    return _settled(service.root(int(found["library"])), kept)


def file_hooks(service: ArtistService) -> Hooks:
    """Writing an artist's files, or putting them back: one unit an artist, by its id."""
    # What the albums shown with an artist had before a refresh of it just undone (then).
    were: dict[str, dict[str, dict[str, Any]]] = {}

    def prepare(job: dict[str, Any], subject: str) -> dict[str, Any]:
        found = service.artists.get(int(subject))
        library = service.libraries.found(int(job["params"]["library"]))
        if found is None or library is None:
            return {"root": "/nonexistent", "folder": "", "action": "none"}
        entry = readable(album_artists(service.credited(library["id"])).get(found["mbid"], {}))
        detail = found["detail"]
        # Only what was asked: a topic chosen by hand, one applied from the preview, or all
        # that waits (decision 0064).
        topics = _topics(job, detail)
        picture = (detail.get("picture") or {}).get("staged")
        background = (detail.get("background") or {}).get("staged")
        folder = entry.get("folder") or ""
        here = Path(library["folder"]) / folder
        writing, replace = job["params"]["action"] == "write", bool(job["params"].get("replace"))
        tracks = bool(entry.get("tracks"))
        if job["params"]["action"] == "undo":
            to_undo = _to_undo(here, tracks, found, job["params"])
            service.artists.set(found["id"], found["state"], {**detail, "meant": to_undo["meant"]})
            where = [f for f in (detail.get("written_in"), folder) if f]
            root = {"root": library["folder"], "staging": str(service.staging)}
            return {**root, "folders": list(dict.fromkeys(where)), **to_undo}
        # The biography's file credits the pictures: with a new one it is written again.
        with_bio = "bio" in topics or (
            "bio" in written_topics(detail) and bool({"picture", "background"} & set(topics))
        )
        credited = _as_credited(here, detail, topics, tracks, replace) if folder else detail
        params = {
            "root": library["folder"],
            "folder": folder,
            "tracks": tracks,
            # Where they were written, whatever folder the artist has by now: its albums may
            # have been renamed since, which takes them along, or a rename undone.
            "folders": list(dict.fromkeys(f for f in (detail.get("written_in"), folder) if f)),
            "staging": str(service.staging),
            "picture": picture if "picture" in topics else None,
            "background": background if "background" in topics else None,
            "nfo": nfo(credited, found["mbid"]) if detail.get("bio") and with_bio else None,
            "written": detail.get("written") or [],
            "former": detail.get("former") or [],
            # The user's own that gave way: brought back, or, as the user said so, to give way.
            "replaced": [
                file
                for file in detail.get("replaced") or []
                if not writing or (replace and file["folder"] == folder)
            ],
        }
        if job["params"]["action"] == "remove" and job["params"].get("run") is not None:
            # Only what that run wrote, and what it replaced back as it was.
            files, was = _of_run(service, found, int(job["params"]["run"]))
            params |= {"written": files, "former": [], "replaced": [], "back": was}
        if writing and folder:
            meant = detail.get("meant") or []
            given = params["replaced"]
            over = "refresh" in job["params"]
            meant += _meant(here, _planned(params), [*params["written"], *meant], given, over)
            if (was := detail.get("written_in")) and was != folder:
                # What is in the folder it had before stays the curator's to put back.
                known = [{**w, "folder": was} for w in params["written"]]
                detail = {**detail, "former": [*params["former"], *known]}
            detail = {**detail, "meant": meant, "written_in": folder}
            if not over:  # a refresh keeps what it replaces, and is undone as that (_to_undo)
                detail = _run_began(
                    service, job, detail, folder, _planned(params), params["written"]
                )
            service.artists.set(found["id"], found["state"], detail)
            params["written"] = [*params["written"], *meant]
        return params

    def record(job: dict[str, Any], subject: str, outcome: str, detail: Any) -> Any:
        found = service.artists.get(int(subject))
        if found is None:
            return detail
        kept = dict(found["detail"])
        meant = kept.pop("meant", None)
        writing, undoing = (job["params"]["action"] == a for a in ("write", "undo"))
        topics = _topics(job, kept) if writing else []
        if outcome != "done" or detail.get("state") not in ("written", "kept", "removed", "undone"):
            why = detail.get("reason") if isinstance(detail, dict) else plain(str(detail))
            # Not written: it says why, and is looked up again the next time. What was before
            # it failed is the curator's.
            kept = _settled(service.root(int(job["params"]["library"])), {**kept, "meant": meant})
            if writing:
                _run_done(service, job, kept, [])
            if _once_more(job, detail):
                service.artists.set(found["id"], found["state"], kept)
                return {"state": "not done", "reason": why, "code": MOVED}
            state = "failed" if writing and not kept.get("written") else "written"
            before = _of_refresh(kept, job["id"]) if writing else None
            if undoing:
                state = (found["detail"].get(BACK) or {}).get("state") or state
            elif before and kept.get("written") == found["detail"].get("written"):
                # Nothing of what a refresh found was written: it is as it was before.
                state = before["state"] or "failed"
                kept = {"name": kept["name"], **_off(kept, job["id"], before["detail"])}
            service.artists.set(found["id"], state, {**kept, "waiting": [], "write_error": why})
            return {"state": "not done", "reason": why}
        if undoing:
            were[subject] = _put_as_before(service, job["params"], found, kept, detail)
            return detail
        if writing:
            # What it wrote before and didn't write again stays the curator's, to put back.
            earlier = {str(w["name"]): w for w in kept.get("written") or []}
            new = [
                w for w in detail["written"] if not any(_same_file(w, o) for o in earlier.values())
            ]
            _run_done(service, job, kept, new)
            earlier.update({str(w["name"]): w for w in detail["written"]})
            for name in detail.get("removed") or []:
                earlier.pop(name, None)
            left = [t for t in waiting(kept, "found") if t not in topics]
            kept.update(
                written=list(earlier.values()),
                skipped=detail["skipped"],
                written_in=detail.get("folder") or kept.get("written_in"),
                written_by=job["id"],
                write_error=None,
                waiting=left,
            )
            # What else waits stays in the preview (decision 0064).
            service.artists.set(found["id"], "found" if left else "written", kept)
        else:
            # Put back: nothing the look-up found waits to be written again (decision 0082),
            # and the next Artist pictures looks the artist up again; what was chosen by
            # hand is gone (decision 0064).
            if (run := job["params"].get("run")) is not None:
                _run_put_back(service, found, kept, int(run), detail)
                return detail
            hand = set(kept.get("by_hand") or [])
            for topic in (*hand, REFRESHED, RUNS):
                kept.pop(topic, None)
            kept.update(
                written=[],
                put_back=detail["removed"],
                changed_since=detail["kept"],
                waiting=[],
                by_hand=[],
                former=[],
                replaced=detail["replaced"],
            )
            service.artists.set(found["id"], "undone", kept)
            back = {f["kept"] for f in found["detail"].get("replaced") or []}
            # Nor is there anything of the runs' any more that putting one back would bring back.
            runs = (found["detail"].get(RUNS) or {}).values()
            back |= {h["kept"] for r in runs for h in r["was"] if "kept" in h}
            service.let_go(back - {f["kept"] for f in detail["replaced"]})
        return detail

    def then(job: dict[str, Any], subject: str, detail: Any) -> list[Step]:
        """The albums shown with the artist get its picture and biography too, or lose them
        with it (decision 0080). Where its folder has another name since, its files are
        written there."""
        if _once_more(job, detail):
            tries = int(job["params"].get("tries", 0)) + 1
            return [Step({**job, "params": {**job["params"], "tries": tries}}, subject)]
        found = service.artists.get(int(subject))
        if found is None or detail.get("state") not in ("written", "kept", "removed", "undone"):
            return []
        library, mbid = int(job["params"]["library"]), found["mbid"]
        action = "remove" if detail["state"] == "removed" else "write"
        params: dict[str, Any] = {"library": library, "action": action}
        if detail["state"] == "undone" or "refresh" in job["params"]:
            params["over"] = True
        was = were.pop(subject, {})

        if job["params"].get("run") is not None:
            params["only"] = list(detail.get("removed") or [])

        def step(folder: str) -> Step:
            of = {**params, "was": was[folder]} if folder in was else params
            return Step({**job, "kind": "album-artist", "params": of}, folder, beside=True)

        return [
            step(folder)
            for folder, album in service.shown(library).items()
            if (
                _with(album, mbid)
                if action == "write"
                else any(w.get("mbid") == mbid for w in album["written"])
            )
        ]

    return Hooks(prepare=prepare, record=record, then=then)


def _once_more(job: Mapping[str, Any], detail: Any) -> bool:
    """Whether an artist's files are to be written again: its folder wasn't there any more."""
    moved = isinstance(detail, dict) and detail.get("code") == MOVED
    return moved and int(job["params"].get("tries", 0)) < TRIES


def _topics(job: Mapping[str, Any], detail: Mapping[str, Any]) -> list[str]:
    """What a writing job writes for an artist: the topics it names, else all that waits."""
    named = job["params"].get("topics")
    if isinstance(named, list):
        return [t for t in TOPICS if t in named and detail.get(t)]
    return waiting(detail, "found")


def album_hooks(service: ArtistService) -> Hooks:
    """Writing the picture and biography of the artist shown with an album credited to
    several artists into its folder, or removing them (decision 0080): a unit an album."""

    def place(job: Mapping[str, Any], folder: str) -> tuple[int, str, list[tuple[str, str]]]:
        library = int(job["params"]["library"])
        album = service.libraries.album(library, folder)
        if not album:
            return library, "", []
        return library, release_of(album), credits(album)

    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        library_id, release, credited = place(job, folder)
        library = service.libraries.found(library_id)
        if library is None or not release or len(credited) < 2:
            return {"root": "/nonexistent", "action": "none"}
        row = service.artists.albums(library_id).get(release) or {}
        mbid = shown_of(credited, row.get("mbid"))
        detail = (service.artists.one(library_id, mbid) or {}).get("detail") or {}
        writing = job["params"]["action"] == "write"
        params = {
            "root": library["folder"],
            "staging": str(service.staging),
            "action": job["params"]["action"],
            "written": [
                w
                for w in row.get("written") or []
                if w.get("folder") == folder
                and w["name"] in (job["params"].get("only") or [w["name"]])
            ],
            "picture": (detail.get("picture") or {}).get("staged") if writing else None,
            "nfo": nfo(detail, mbid) if writing and detail.get("bio") else None,
            "mbid": mbid,
            # What it had before a refresh that is undone.
            **(job["params"].get("was") or {}),
        }
        if writing:
            here, over = Path(library["folder"]) / folder, bool(job["params"].get("over"))
            meant = _meant(here, _planned(params, album=True), params["written"], (), over)
            mine = [{**w, "folder": folder, "mbid": mbid} for w in meant]
            service.artists.wrote(library_id, release, [*(row.get("written") or []), *mine])
            params["written"] = [*params["written"], *mine]
        return params

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        library, release, credited = place(job, folder)
        if not release or outcome != "done" or not isinstance(detail, dict):
            return detail
        if detail.get("state") not in ("written", "removed"):
            return detail
        row = service.artists.albums(library).get(release) or {}
        mbid = shown_of(credited, row.get("mbid"))
        others = [w for w in row.get("written") or [] if w.get("folder") != folder]
        here = [w for w in row.get("written") or [] if w.get("folder") == folder]
        gone = set(detail.get("removed") or [])
        if detail["state"] == "written":
            new = {str(w["name"]) for w in detail["written"]}
            # A file left over from before, not written again, stays the curator's.
            kept = [w for w in here if w["name"] not in new and w["name"] not in gone]
            mine = [{**w, "folder": folder, "mbid": mbid} for w in detail["written"]]
            service.artists.wrote(library, release, others + kept + mine)
        else:
            service.artists.wrote(library, release, others)
        return detail

    return Hooks(prepare=prepare, record=record)


def queue_albums(
    service: ArtistService, library: int, folders: list[str], action: str
) -> int | None:
    """A job writing into these albums' folders the artist shown with each, or removing
    what was written there (decision 0080)."""
    if not folders:
        return None
    return service.jobs.add(
        f"{library}:you",
        "album-artist",
        sorted(set(folders)),
        {"library": library, "action": action, "albums": len(set(folders))},
    )


def queue_files(
    service: ArtistService,
    library: dict[str, Any],
    ids: list[int],
    action: str,
    topics: list[str] | None = None,
    replace: bool = False,
    run: int | None = None,
) -> int:
    """A job writing these artists' files (only the topics named, when named), or putting
    them back. replace: over the user's own, kept already, as the user said."""
    return service.jobs.add(
        f"{library['id']}:you",
        "artist-files",
        [str(i) for i in ids],
        {
            "library": library["id"],
            "action": action,
            "artists": len(ids),
            **({"topics": topics} if topics is not None else {}),
            **({"replace": True} if replace else {}),
            **({"run": run} if run is not None else {}),
        },
    )


def _queue_files(
    request: web.Request,
    library: dict[str, Any],
    ids: list[int],
    action: str,
    topics: list[str] | None = None,
    run: int | None = None,
) -> web.Response:
    service = request.app[ARTISTS_KEY]
    job = queue_files(service, library, ids, action, topics, run=run)
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job)}, status=202)


async def put_back_artists(request: web.Request) -> web.Response:
    """Remove the files written for these artists, each only while it is what was written."""
    service, library = _library(request)
    body = await read_json(request, {"artists": list, "run": int}, optional=("artists", "run"))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    wanted = body.get("artists")
    if wanted is not None and not all(isinstance(i, int) for i in wanted):
        return refuse("artists", UNEXPECTED, 422)
    ids = await asyncio.to_thread(to_put_back, service, library["id"], wanted, body.get("run"))
    if not ids:
        return refuse("nothing", NOTHING_LEFT, 409)
    return _queue_files(request, library, ids, "remove", run=body.get("run"))


NOTHING_LEFT = "nothing the curator wrote for those artists is left to put back."


def to_put_back(
    service: ArtistService, library: int, wanted: Collection[int] | None, run: int | None
) -> list[int]:
    """The artists of a library whose files the curator wrote and that can be put back now:
    of those named, if any are; and, of a run, only those it wrote files for."""
    # Whatever the curator wrote, while something else may still wait (decision 0064), and
    # wherever the artist's albums are by now: the job looks where it was written.
    albums = service.shown(library).values()
    beside = {w.get("mbid") for album in albums for w in album["written"]}
    ids = [
        a["id"]
        for mbid, a in service.artists.all(library).items()
        if a["state"] != "writing"
        # Or one of the user's own is still to come back, where another had its name.
        and (a["detail"].get("written") or a["detail"].get("replaced") or mbid in beside)
        and (wanted is None or a["id"] in wanted)
    ]
    if run is not None:
        # Only what that run wrote: artists with none of it left are not asked.
        ids = [
            i for i in ids if (found := service.artists.get(i)) and _of_run(service, found, run)[0]
        ]
    return ids


def _library(request: web.Request) -> tuple[ArtistService, dict[str, Any] | None]:
    service = request.app[ARTISTS_KEY]
    return service, service.libraries.found(int(request.match_info["id"]))


async def list_artists(request: web.Request) -> web.Response:
    service, library = _library(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    # And each album credited to several artists, with the one shown with it (0080).
    return await worked_out(
        request,
        lambda: {"artists": service.listed(library), "albums": service.shown(library["id"])},
    )


async def show_artist(request: web.Request) -> web.Response:
    """One artist for its page and its Change sheet: as listed, with its biographies, and whose
    the pictures in its folder are (whose)."""
    service, library = _library(request)
    mbid = request.query.get("mbid", "")
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)

    def work() -> dict[str, Any] | None:
        entries, found = service._entries(library)
        mine = [e for e in entries if e[0] == mbid]
        if mbid in found and (whole := service.artists.one(library["id"], mbid)):
            found = {mbid: {**found[mbid], "detail": _without(whole["detail"], REFRESHED)}}
        for row in service._merged(mine, found, _has(Path(library["folder"]), mine)):
            if row.get("error"):
                return row
            return {
                **row,
                **contained(
                    partial(whose, service, library, row, "picture"),
                    lambda _: {"own": [], "first": None, "error": UNREAD},
                    log,
                    "An artist's folder couldn't be looked at",
                    mbid,
                ),
            }
        return None

    artist = await asyncio.to_thread(work)
    if artist is None:
        return refuse("not found", NO_ARTIST, 404)
    return await worked_out(request, lambda: {"artist": artist})


async def pick_album_artist(request: web.Request) -> web.Response:
    """The artist shown with an album credited to several (decision 0080): picked, and their
    picture and biography written into its folders in place of the other's."""
    service, library = _library(request)
    body = await read_json(request, {"folder": str, "mbid": str})
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    shown = await asyncio.to_thread(service.shown, library["id"])
    album = shown.get(body["folder"])
    if album is None or body["mbid"] not in [c["mbid"] for c in album["credits"]]:
        return refuse("not found", "that album isn’t credited to that artist.", 404)
    if not album["release"]:
        return refuse("release", "that album’s files name no one release: identify it first.", 409)
    service.artists.pick(library["id"], album["release"], body["mbid"])
    # Kept by release; written now only into the release's albums in Library (0079).
    folders = [f for f, a in shown.items() if a["release"] == album["release"] and a["in_library"]]
    kept = (service.artists.one(library["id"], body["mbid"]) or {}).get("detail") or {}
    has = bool(kept.get("picture") or kept.get("bio"))
    written = any(a["written"] for f, a in shown.items() if f in folders)
    job = queue_albums(service, library["id"], folders, "write") if has or written else None
    if job is not None and SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response(
        {"job": service.jobs.get(job) if job is not None else None, "found": has}
    )


async def pick_bio(request: web.Request) -> web.Response:
    """The biography shown for an artist, chosen from those found (decision 0080): written
    at once where its biography was written, else shown when it is."""
    service, library = _library(request)
    body = await read_json(request, {"mbid": str, "source": str, "as": str}, optional=("as",))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    kept = service.artists.one(library["id"], body["mbid"])
    detail = with_bio(service, (kept or {}).get("detail") or {}, body["source"], body.get("as"))
    if kept is None and detail is not None:
        # Never looked up, with a biography of another looked for in its place.
        entry = album_artists(service.credited(library["id"])).get(body["mbid"])
        if entry is None:
            return refuse("not found", NO_ARTIST, 404)
        if entry.get("error"):
            return refuse("unread", UNREAD, 409)
        service.artists.keep(
            library["id"], body["mbid"], "kept", {"name": entry["name"], "waiting": []}
        )
        kept = service.artists.one(library["id"], body["mbid"])
        detail = {**detail, "name": entry["name"], "waiting": []}
    if kept is None or detail is None:
        return refuse("not found", NO_BIO, 404)
    if kept["state"] == "writing":
        return refuse("state", BEING_WRITTEN, 409)
    if "as" not in body and not bio_written(service, library["id"], body["mbid"], kept):
        service.artists.set(kept["id"], kept["state"], detail)
        return web.json_response({"job": None})
    service.artists.set(kept["id"], "writing", detail)
    job = queue_files(service, library, [int(kept["id"])], "write", ["bio"])
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job)}, status=202)


NO_BIO = "that biography isn’t among those found."
BEING_WRITTEN = "that artist’s files are being written now: wait for it to finish."


def with_bio(
    service: ArtistService, detail: Mapping[str, Any], source: str, other: str | None
) -> dict[str, Any] | None:
    """An artist's detail with the biography the user chose, from those found for it, or for
    another looked for in its place (decision 0112); None when it isn't among them."""
    own = detail.get("bios") or []
    bios = service.of_others(other) if other else own
    chosen = next((b for b in bios if b.get("source") == source), None)
    if chosen is None:
        return None
    out = {**detail, "bio": chosen, "write_error": None, PICKED: True}
    if other:
        # Listed with its own from now on, and the user's choice: a look-up leaves it.
        out["bios"] = [*(b for b in own if b.get("source") != chosen["source"]), chosen]
    return out


def bio_written(service: ArtistService, library: int, mbid: str, kept: Mapping[str, Any]) -> bool:
    """Whether an artist's biography was written, into its folder or an album's: another one
    chosen is written again at once. Waiting to be written, or never written anywhere, it is
    what will be written."""
    detail = kept["detail"]
    return "bio" not in waiting(detail, kept["state"]) and (
        "bio" in written_topics(detail)
        or any(
            any(w.get("mbid") == mbid and w.get("name") == NFO for w in a["written"])
            for a in service.shown(library).values()
        )
    )


async def one_name(request: web.Request) -> web.Response:
    """One way to write an artist's name on every album of theirs, in place of the others
    (rc.30 findings): of MusicBrainz's artist, so of no one else's albums. Written in one go,
    with each album's Undo."""
    service, library = _library(request)
    body = await read_json(request, {"mbid": str, "name": str})
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if library["mode"] == "copy":
        return refuse(
            "copy",
            "the albums of this folder are only copied from, so nothing is written there. Use "
            "one name in the library they go into.",
            409,
        )
    entry = album_artists(service.credited(library["id"])).get(body["mbid"])
    if entry is None:
        return refuse("not found", NO_ARTIST, 404)
    if entry.get("error"):
        return refuse("unread", UNREAD, 409)
    facts = (service.artists.one(library["id"], body["mbid"]) or {}).get("detail") or {}
    known = str((facts.get("facts") or {}).get("name") or "")
    spelt = alone(entry["spelt"], known)
    if body["name"] not in {*spelt, known} - {""}:
        return refuse("name", UNEXPECTED, 422)
    others = [n for n in spelt if n != body["name"]]
    folders = sorted({f for n in others for f in spelt[n]})
    if not folders:
        return refuse("nothing", "its albums write one name already. Reload the page.", 409)
    respell = {"from": others, "to": body["name"]}
    job = one_go.start(
        service.jobs, library["id"], "names", folders, {"respell": respell}, now=True
    )
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job)}, status=202)


async def artists_plan(request: web.Request) -> web.Response:
    """What a look-up would do, said before it starts: how many artists, which services."""
    service, library = _library(request)
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    every = await service.listed_now(library)
    params = service.params(library["id"])
    return web.json_response(
        {
            "artists": len(wanted_of(every)),
            "without_folder": sum(1 for a in every if a["folder"] is None and not a.get("error")),
            "unread": sum(1 for a in every if a.get("error")),
            "mirror": params["musicbrainz"] is not None,
            "order": params["order"],
            "copy": library["mode"] == "copy",
        }
    )


async def look_up_artists(request: web.Request) -> web.Response:
    service, library = _library(request)
    body = await read_json(
        request, {"folders": list, "artists": list}, optional=("folders", "artists")
    )
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    every = await service.listed_now(library)
    # An artist that can't be read is asked for by no one: said, and nothing is written for it.
    unread = [a for a in every if a.get("error")]
    queue = f"{library['id']}:artists"
    # Those a look-up under way has yet to come to.
    coming = service.jobs.pending_subjects([queue])
    if "artists" in body:
        # Those a run couldn't look up or write, asked for once more.
        named = {a for a in body["artists"] if isinstance(a, str)}
        wanted = [a for a in every if a["mbid"] in named and a["state"] != "writing"]
    elif "folders" in body:
        # The artists of the albums the user chose, each one an album is credited to
        # (decision 0080): those that lack something, or all of them again.
        chosen = {f for f in body["folders"] if isinstance(f, str)}
        of = [a for a in every if a["state"] != "writing" and chosen & set(a["albums"])]
        wanted = wanted_of(of) or of
    else:
        wanted = wanted_of(every)
    wanted = [a for a in wanted if not a.get("error")]
    said_of = [a["name"] for a in unread if _asked_for(body, a)]
    if said_of and not wanted:
        return refuse("unread", UNREAD, 409, unread=said_of)
    if wanted and all(a["mbid"] in coming for a in wanted):
        return refuse(
            "running",
            "an artist look-up under way has them all to come. It carries on in Jobs.",
            409,
        )
    wanted = [a for a in wanted if a["mbid"] not in coming]
    if not wanted:
        said = (
            why_none(every, [f for f in body["folders"] if isinstance(f, str)])
            if "folders" in body
            else "every artist has been looked up already. Choose albums to look theirs up again."
        )
        return refuse("nothing", said, 409)
    job = service.jobs.add(
        queue,
        "artists",
        [a["mbid"] for a in wanted],
        {"library": library["id"], "names": {a["mbid"]: a["name"] for a in wanted}},
    )
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job), "unread": said_of}, status=202)


def _asked_for(body: Mapping[str, Any], artist: Mapping[str, Any]) -> bool:
    """Whether a look-up asked for this artist, by name or by one of its albums."""
    if "artists" in body:
        return artist["mbid"] in body["artists"]
    if "folders" in body:
        return bool(set(body["folders"]) & set(artist["albums"]))
    return True


async def artist_picture(request: web.Request) -> web.StreamResponse:
    """A picture found for an artist, from the staging folder: the page shows images from
    the curator only. With ?size=small, as the Artists view shows it."""
    service = request.app[ARTISTS_KEY]
    found = service.artists.get(int(request.match_info["artist"]))
    kind = request.match_info["kind"]
    if found is None or kind not in ("picture", "background"):
        return refuse("not found", "that picture isn’t there any more.", 404)
    staged = str((found["detail"].get(kind) or {}).get("staged") or "")
    path = service.staging / staged
    if not re.fullmatch(r"[0-9a-f]{64}\.jpg", staged) or not path.is_file():
        return refuse("not found", "that picture isn’t there any more.", 404)
    headers = {"Content-Type": "image/jpeg", "Cache-Control": "private, max-age=86400"}
    if kind == "picture" and request.query.get("size") == "small":
        # Named by its content, so it never changes under its name.
        small, now = await request.app[COVERS_KEY].small(
            found["library"],
            small_key(found["mbid"]),
            staged,
            lambda: None,
            lambda: (path.read_bytes(), path.stat().st_mtime_ns),
        )
        if small is not None:
            kept = headers if now else {**headers, "Cache-Control": "private, no-store"}
            return web.FileResponse(small, headers=kept)
    return web.FileResponse(path, headers=headers)


def small_key(of: str) -> str:
    """What an artist's small picture is kept by among the albums' (covers.py): its MusicBrainz
    artist, or the folder it is in."""
    return f"artist:{of}"


# An artist's page asks MusicBrainz at most this many pages of release groups, and keeps
# what it got for an hour (decision 0053).
PAGES, KEPT_FOR = 3, 3600.0

# Which release groups an artist's page lists (decision 0055): MusicBrainz's primary and
# secondary types (its Release Group/Type page), and whether those with only bootlegs,
# promotions or pseudo-releases show too. A release group shows when its primary type and
# each of its secondary types are chosen. George chose the default, 17 December 2026.
RELEASE_TYPES = "artists.release_types"
PRIMARY_TYPES = ("Album", "EP", "Single", "Broadcast", "Other")
SECONDARY_TYPES = (
    "Compilation",
    "Soundtrack",
    "Spokenword",
    "Interview",
    "Audiobook",
    "Audio drama",
    "Live",
    "Remix",
    "DJ-mix",
    "Mixtape/Street",
    "Demo",
    "Field recording",
)
TYPES_DEFAULT: dict[str, Any] = {
    "types": ["Album", "EP"],
    "extras": ["Live", "Compilation"],
    "unofficial": False,
}


def _types_fault(value: Any) -> str | None:
    """Why release types can't be kept, or None."""
    if not isinstance(value, dict) or set(value) != set(TYPES_DEFAULT):
        return "types, extras and unofficial"
    types, extras = value["types"], value["extras"]
    if not isinstance(types, list) or not set(types) <= set(PRIMARY_TYPES):
        return "types are MusicBrainz's primary types"
    if not isinstance(extras, list) or not set(extras) <= set(SECONDARY_TYPES):
        return "extras are MusicBrainz's secondary types"
    if not isinstance(value["unofficial"], bool):
        return "unofficial is true or false"
    return None


def release_types(settings: Settings | None) -> dict[str, Any]:
    """The release types chosen, else the default."""
    kept = settings.get(RELEASE_TYPES) if settings else None
    return (
        dict(kept) if isinstance(kept, dict) and _types_fault(kept) is None else dict(TYPES_DEFAULT)
    )


async def show_release_types(request: web.Request) -> web.Response:
    """The release types artist pages list: a profile's with ?profile= (decision 0070)."""
    settings = request.app[ARTISTS_KEY].settings
    store = asked(settings, request.query)
    if store is None and settings is not None:
        return refuse("not found", NO_PROFILE, 404)
    return web.json_response(release_types(store))


async def keep_release_types(request: web.Request) -> web.Response:
    body = await read_json(request, {"types": list, "extras": list, "unofficial": bool})
    fault = _types_fault(body)
    base = request.app[ARTISTS_KEY].settings
    settings = asked(base, request.query)
    if base is not None and settings is None:
        return refuse("not found", NO_PROFILE, 404)
    if fault or settings is None:
        return refuse(
            fault or "no settings",
            UNEXPECTED if fault else "the release types can’t be saved just now. Try again.",
            400,
        )
    kept = {
        "types": [t for t in PRIMARY_TYPES if t in body["types"]],
        "extras": [t for t in SECONDARY_TYPES if t in body["extras"]],
        "unofficial": body["unofficial"],
    }
    settings.put(RELEASE_TYPES, kept)
    return web.json_response(kept)


async def discography(request: web.Request) -> web.Response:
    """An artist's release groups in MusicBrainz, for its page in the Library: without those
    of only bootlegs, promotions or pseudo-releases ("website-default", as MusicBrainz's own
    pages show them), unless the release types chosen take them too. The page picks the
    types to show from what this gives."""
    import time

    service, library = _library(request)
    mbid = request.query.get("mbid", "")
    if library is None or not _UUID.match(mbid):
        return refuse("not found", NO_ARTIST, 404)
    base = _musicbrainz(service.server())
    status = (
        "all" if release_types(service._store(library["id"]))["unofficial"] else "website-default"
    )
    kept = service.discographies.get((base, mbid, status))
    if kept and time.monotonic() - kept[0] < KEPT_FOR:
        return web.json_response(kept[1])
    groups: list[dict[str, Any]] = []
    total = 0
    try:
        for page in range(PAGES):
            async with request.app[CLIENT_KEY].get(
                base + "release-group",
                params={
                    "artist": mbid,
                    "release-group-status": status,
                    "limit": "100",
                    "offset": str(100 * page),
                    "fmt": "json",
                },
                timeout=ClientTimeout(total=30),
            ) as response:
                if response.status == 404:
                    break
                if response.status != 200:
                    return refuse(
                        f"MusicBrainz answered HTTP {response.status}",
                        f"MusicBrainz answered with an error (HTTP {response.status}), so the "
                        "rest of this artist’s discography can’t be shown now. Try again later.",
                        502,
                    )
                found = await response.json()
            total = int(found.get("release-group-count") or 0)
            for group in found.get("release-groups") or []:
                groups.append(
                    {
                        "id": group.get("id"),
                        "title": group.get("title") or "",
                        "year": (group.get("first-release-date") or "")[:4],
                        "type": group.get("primary-type") or "",
                        "secondary": group.get("secondary-types") or [],
                    }
                )
            if len(groups) >= total:
                break
    except ClientError, TimeoutError, ValueError:
        return refuse(
            "MusicBrainz couldn’t be reached",
            "MusicBrainz couldn’t be reached, so the rest of this artist’s discography can’t be "
            "shown now. Try again later.",
            502,
        )
    answer = {"groups": groups, "total": total}
    service.discographies[(base, mbid, status)] = (time.monotonic(), answer)
    return web.json_response(answer)


async def folder_picture(request: web.Request) -> web.StreamResponse:
    """The picture already in an artist's folder, as a player finds it (folder.jpg or
    artist.jpg, in any capitals and format): a folder of the library holding albums, read
    nowhere else. With ?size=small, as the Artists view shows it, without waking the disk for
    one shown before."""
    service, library = _library(request)
    folder = request.query.get("folder", "").strip("/")
    if library is None or not folder:
        return refuse("not found", "that picture isn’t there any more.", 404)
    albums = service.libraries.covers(library["id"])
    if not any(f.startswith(folder + "/") for f in albums):
        return refuse("not found", "that picture isn’t there any more.", 404)
    folders = request.app[SERVICE_KEY].folders

    def find() -> Path | None:
        root = Path(os.path.realpath(library["folder"]))
        here = Path(os.path.realpath(root / folder))
        if root not in here.parents:
            return None
        names = (here / name for name in standing(here, PICTURES))
        return next((path for path in names if lies_in(path, [root, *folders])), None)

    def written() -> int | None:
        path = find()
        return path.stat().st_mtime_ns if path else None

    def read() -> tuple[bytes, int] | None:
        path = find()
        return (path.read_bytes(), path.stat().st_mtime_ns) if path else None

    headers = {"Cache-Control": "private, max-age=300"}
    if request.query.get("size") == "small":
        small, now = await request.app[COVERS_KEY].small(
            library["id"], small_key(folder), "", written, read
        )
        if small is not None:
            return web.FileResponse(
                small, headers=headers if now else {"Cache-Control": "private, no-store"}
            )
    path = await asyncio.to_thread(find)
    if path is None:
        return refuse("no picture", "this artist’s folder has no picture.", 404)
    return web.FileResponse(path, headers=headers)


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/artists", list_artists)
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/one", show_artist)
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/discography", discography)
    app.router.add_get("/api/artists/release-types", show_release_types)
    app.router.add_post("/api/artists/release-types", keep_release_types)
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/folder-picture", folder_picture)
    app.router.add_get(r"/api/libraries/{id:\d+}/artists/plan", artists_plan)
    app.router.add_post(r"/api/libraries/{id:\d+}/artists/look-up", look_up_artists)
    app.router.add_post(r"/api/libraries/{id:\d+}/artists/put-back", put_back_artists)
    app.router.add_post(r"/api/libraries/{id:\d+}/artists/bio", pick_bio)
    app.router.add_post(r"/api/libraries/{id:\d+}/artists/name", one_name)
    app.router.add_post(r"/api/libraries/{id:\d+}/album/artist", pick_album_artist)
    app.router.add_get(r"/api/artists/{artist:\d+}/{kind:[a-z]+}", artist_picture)
