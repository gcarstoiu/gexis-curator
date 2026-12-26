# SPDX-License-Identifier: GPL-3.0-or-later
"""Pictures from anywhere on the web (rc.30 findings; decision 0112): searched for by words, or
fetched from an address the user pasted.

The curator asks no picture search until the user names one: their own SearXNG server, or
Brave's with their key. Only the words searched for are sent. Google's search for programs ends
on 1 January 2027, and Deezer's terms don't allow a copy of its pictures to be kept, so neither
is asked (both read on 26 December 2026).

An address may be any: it is fetched only from the public internet, never from the server's own
network, whatever a name or a redirect points at. What comes is taken only if it opens as a
picture, and is written as JPEG, which is what players look for in an artist's folder."""

from __future__ import annotations

import io
import re
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, web
from yarl import URL

from .body import UNEXPECTED, read_json, refuse
from .keys import Keys
from .limits import Limiter
from .outside import CLIENT_KEY, is_public
from .settings import Settings

SETTING = "pictures.web"
BRAVE = "https://api.search.brave.com/res/v1/images/search"
BRAVE_KEY = "brave"
# How many a search offers: a screen or two.
MOST = 24
LARGEST = 12 * 1024 * 1024
THUMBNAIL = 2 * 1024 * 1024
REDIRECTS = 5
_ADDRESS = re.compile(r"https?://[A-Za-z0-9.\-\[\]:]+(?:/[\w./-]*)?")
_SIDES = re.compile(r"(\d{2,5})\s*[x×]\s*(\d{2,5})", re.IGNORECASE)


class Unanswered(Exception):
    """A service couldn't be asked, or refused: its message is the rest of a sentence the
    screens begin with the service's name (decision 0061)."""


@dataclass(frozen=True)
class Found:
    """One picture of a search: where it is, where a small one is, and the page it is on."""

    full: str
    small: str
    page: str
    width: int
    height: int

    @property
    def site(self) -> str:
        return (urlsplit(self.page).hostname or urlsplit(self.full).hostname or "").removeprefix(
            "www."
        )


# ── Asking ────────────────────────────────────────────────────────────────────────────


def chosen(settings: Settings) -> dict[str, Any]:
    """Which search the user has set: {"kind": "off" | "searxng" | "brave", "url": …}."""
    kept = settings.get(SETTING)
    if isinstance(kept, dict) and kept.get("kind") in ("searxng", "brave"):
        return {"kind": str(kept["kind"]), "url": kept.get("url")}
    return {"kind": "off", "url": None}


async def search(
    client: ClientSession, how: Mapping[str, Any], key: str | None, words: str
) -> list[Found]:
    """What the user's search has for these words, as it ranks them."""
    if how["kind"] == "searxng":
        found = await _asked(
            client,
            f"{how['url']}/search",
            {"q": words, "categories": "images", "format": "json"},
            {},
        )
        rows = [
            _found(r.get("img_src"), r.get("thumbnail_src"), r.get("url"), r.get("resolution"))
            for r in _rows(found)
        ]
    else:
        found = await _asked(
            client,
            BRAVE,
            {"q": words, "count": "50", "safesearch": "strict"},
            {"X-Subscription-Token": key or "", "Accept": "application/json"},
        )
        rows = []
        for r in _rows(found):
            own, small = r.get("properties") or {}, r.get("thumbnail") or {}
            sides = f"{own.get('width') or 0}x{own.get('height') or 0}"
            rows.append(_found(own.get("url"), small.get("src"), r.get("url"), sides))
    out: dict[str, Found] = {}
    for row in rows:
        if row is not None:
            out.setdefault(row.full, row)
    return list(out.values())[:MOST]


def _rows(answer: Any) -> list[dict[str, Any]]:
    rows = answer.get("results") if isinstance(answer, dict) else None
    return [r for r in rows or [] if isinstance(r, dict)]


def _found(full: Any, small: Any, page: Any, sides: Any) -> Found | None:
    full, small, page = (str(x or "") for x in (full, small, page))
    if full.startswith("//"):
        full = f"https:{full}"
    if not full.startswith(("https://", "http://")):
        return None
    if not small.startswith(("https://", "http://")):
        small = full
    measured = _SIDES.search(str(sides or ""))
    width, height = (int(measured[1]), int(measured[2])) if measured else (0, 0)
    return Found(full, small, page if page.startswith("http") else full, width, height)


async def _asked(
    client: ClientSession, url: str, params: Mapping[str, str], headers: Mapping[str, str]
) -> Any:
    try:
        async with client.get(
            url, params=params, headers=headers, timeout=ClientTimeout(total=30)
        ) as response:
            if response.status in (401, 403):
                raise Unanswered(
                    "refused the search: check it in Settings → Services and keys."
                    if headers
                    else "refused it: its settings must allow the json format."
                )
            if response.status == 429:
                raise Unanswered("has had enough searches for now. Try again later.")
            if response.status != 200:
                raise Unanswered(f"answered with an error (HTTP {response.status}).")
            return await response.json(content_type=None)
    except ClientError, TimeoutError:
        raise Unanswered("couldn’t be reached. Try again later.") from None
    except ValueError:
        raise Unanswered("gave an answer the curator can’t read.") from None


# ── Fetching ──────────────────────────────────────────────────────────────────────────


class NotPublic(Exception):
    """An address on the server's own network, or none at all."""


def public(url: str) -> bool:
    """Whether an address may be fetched, as far as it says itself: a name's own addresses are
    looked at as it is connected to (outside.PublicOnly). Read as the client will read it."""
    try:
        parts = URL(url)
        host = parts.host or ""
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and ("." in host or ":" in host) and is_public(host)


async def fetched(
    client: ClientSession, url: str, most: int = LARGEST, anywhere: bool = False
) -> bytes | None:
    """What an address holds, at most this many bytes; None for nothing, or for too much. Each
    redirect is looked at as the address was. anywhere: a test's stand-in, on this machine."""
    for _ in range(REDIRECTS):
        if not anywhere and not public(url):
            raise NotPublic(url)
        try:
            async with client.get(
                url, timeout=ClientTimeout(total=30), allow_redirects=False
            ) as response:
                if response.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, response.headers.get("Location", ""))
                    continue
                if response.status != 200:
                    return None
                data = bytearray()
                async for piece in response.content.iter_chunked(65536):
                    data += piece
                    if len(data) > most:
                        return None
                return bytes(data)
        except ClientError, TimeoutError, ValueError, OSError:
            return None
    return None


# A search's small picture with more pixels than this isn't opened: one that isn't a JPEG is
# opened whole, and one of 40 million took half a gigabyte.
PREVIEW = 4_000_000


def as_jpeg(data: bytes, most: int | None = None) -> tuple[bytes, int, int] | None:
    """A picture as the JPEG players look for, and its sides: as it is where it is one, else
    made one, turned the right way up; None for what doesn't open as a picture, or is too large
    to. most: how many pixels one may have that has to be made one."""
    from PIL import Image, UnidentifiedImageError

    # Its limits on pixels, and its formats, are the ones covers are decoded by.
    from .strip import BYTES, FORMATS, LONGEST, PIXELS, upright

    if len(data) > BYTES:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=FORMATS) as image:
                wide, high = image.size
                if not (0 < wide <= LONGEST and 0 < high <= LONGEST and wide * high <= PIXELS):
                    return None
                if image.format == "JPEG" and image.mode in ("RGB", "L"):
                    image.draft("RGB", (64, 64))
                    image.load()  # it opens, whatever its ending says
                    return data, wide, high
                if most is not None and wide * high > most:
                    return None
                upright(image)
                wide, high = image.size
                flat = Image.new("RGB", (wide, high), (255, 255, 255))
                seen = image.convert("RGBA")
                flat.paste(seen, mask=seen.getchannel("A"))
                out = io.BytesIO()
                flat.save(out, "JPEG", quality=92, optimize=True)
                return out.getvalue(), wide, high
    except OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError, SyntaxError:
        return None
    except Image.DecompressionBombWarning:
        return None


# ── The setting ───────────────────────────────────────────────────────────────────────


@dataclass
class WebSearch:
    settings: Settings
    keys: Keys
    limiter: Limiter

    def __post_init__(self) -> None:
        self.free()

    def free(self) -> None:
        """The user's own server: no gap between searches, and named for what it is."""
        how = chosen(self.settings)
        host = urlsplit(str(how["url"] or "")).hostname
        if how["kind"] == "searxng" and host:
            self.limiter.intervals[host] = 0.0
            self.limiter.names[host] = "SearXNG (your server)"

    def ready(self) -> bool:
        how = chosen(self.settings)
        return how["kind"] == "searxng" or (
            how["kind"] == "brave" and bool(self.keys.get(BRAVE_KEY))
        )

    async def ask(self, client: ClientSession, words: str) -> list[Found]:
        return await search(client, chosen(self.settings), self.keys.get(BRAVE_KEY), words)


WEB_KEY = web.AppKey("web pictures", WebSearch)


def _shown(service: WebSearch) -> dict[str, Any]:
    return {**chosen(service.settings), "key": service.keys.shown(BRAVE_KEY)}


async def show(request: web.Request) -> web.Response:
    return web.json_response(_shown(request.app[WEB_KEY]))


async def choose(request: web.Request) -> web.Response:
    """The search to ask, saved once it answers one: SearXNG by its address, Brave by a key."""
    service = request.app[WEB_KEY]
    body = await read_json(request, {"kind": str, "url": str, "key": str}, optional=("url", "key"))
    kind, url = body["kind"], str(body.get("url") or "").strip().rstrip("/")
    key = str(body.get("key") or "").strip() or service.keys.get(BRAVE_KEY)
    if kind == "off":
        service.settings.put(SETTING, None)
        return web.json_response(_shown(service))
    if kind not in ("searxng", "brave"):
        return refuse("kind", UNEXPECTED, 422)
    if kind == "searxng" and not (_ADDRESS.fullmatch(url) and urlsplit(url).hostname):
        return refuse("address", "that isn’t an address such as http://192.168.1.10:8080.", 422)
    if kind == "brave" and not re.fullmatch(r"[!-~]{8,128}", key or ""):
        return refuse("key", "that isn’t a key. Copy it whole from Brave’s dashboard.", 422)
    how = {"kind": kind, "url": url if kind == "searxng" else None}
    named = "SearXNG" if kind == "searxng" else "Brave"
    try:
        found = await search(request.app[CLIENT_KEY], how, key, "guitar")
    except Unanswered as why:
        return refuse("unanswered", f"{named} {why}", 422)
    if not found:
        return refuse(
            "nothing",
            f"{named} answers, but finds no pictures: check that its picture engines are on.",
            422,
        )
    if kind == "brave" and body.get("key"):
        service.keys.put(BRAVE_KEY, str(key))
    service.settings.put(SETTING, how)
    service.free()
    return web.json_response(_shown(service))


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/pictures/web", show)
    app.router.add_post("/api/pictures/web", choose)
