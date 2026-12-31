# SPDX-License-Identifier: GPL-3.0-or-later
"""Keys for outside services (Phase 3, criterion 3; the wiki's Architecture page, section 3).

A key is entered once and kept in the database, which only the service's
user can read. It is never logged (Redact scrubs any record that would
carry one), never put in a URL, and never sent back to the screens in full:
they get its last four characters.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

from aiohttp import web

from . import acoustid, fanart, theaudiodb
from .body import UNEXPECTED, read_json, refuse
from .outside import CLIENT_KEY

# Printable ASCII without spaces. AcoustID publishes no format for its keys,
# so this only keeps what can't be a key from being sent at all.
_KEY_SHAPE = re.compile(r"[!-~]{1,128}")
# The curator's pages that send someone to acoustid.org, and get them back.
BACK = frozenset({"/start", "/settings"})

_hidden: set[str] = set()
# What isn't a secret, such as a server's address: only where it stands as a word of its own.
_words: set[str] = set()
# A shorter one, such as "all", is a word of the log's own.
WORD = 4
SHORT = 3

log = logging.getLogger(__name__)


def hide(value: str, whole: bool = False) -> None:
    """Never let this value reach a log; whole: one that is no secret, as a whole word. So is a
    secret of a letter or two, typed by mistake: hidden within words, it took them all apart."""
    if whole:
        if len(value) >= WORD:
            _words.add(value)
    elif value:
        (_hidden if len(value) >= SHORT else _words).add(value)


def scrub(text: str) -> str:
    for value in sorted(_hidden, key=len, reverse=True):
        text = text.replace(value, "[key]")
    for value in sorted(_words, key=len, reverse=True):
        if value in text:
            text = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", "[key]", text)
    return text


class Redact(logging.Filter):
    """Replaces every hidden value in a log record, its traceback included."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not _hidden and not _words:
            return True
        message = record.getMessage()
        cleaned = scrub(message)
        if cleaned != message:
            record.msg, record.args = cleaned, ()
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = scrub(record.exc_text)
        if record.stack_info:
            record.stack_info = scrub(record.stack_info)
        return True


class Keys:
    """The stored keys, one per service."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        for (value,) in conn.execute("SELECT value FROM keys"):
            hide(value)

    def get(self, service: str) -> str | None:
        row = self.conn.execute("SELECT value FROM keys WHERE service = ?", (service,)).fetchone()
        return str(row[0]) if row else None

    def put(self, service: str, value: str) -> None:
        hide(value)
        self.conn.execute(
            "INSERT OR REPLACE INTO keys (service, value, added) VALUES (?, ?, ?)",
            (service, value, datetime.now(UTC).isoformat(timespec="seconds")),
        )
        log.info("Key saved for %s", service)

    def remove(self, service: str) -> None:
        self.conn.execute("DELETE FROM keys WHERE service = ?", (service,))
        log.info("Key removed for %s", service)

    def services(self) -> list[str]:
        """The services with a key, never the keys: for the diagnostics' zip."""
        return [str(s) for (s,) in self.conn.execute("SELECT service FROM keys ORDER BY service")]

    def shown(self, service: str) -> dict[str, object]:
        """What the screens may see of a key: whether there is one, and its end."""
        value = self.get(service)
        return {"set": value is not None, "end": value[-4:] if value else None}


@dataclass
class KeyService:
    keys: Keys
    # The curator's own AcoustID application key (decision 0015); None if this build has none.
    app_key: str | None
    api: str = acoustid.API
    # fanart.tv, whose key the user enters (Phase 15).
    fanart_api: str = fanart.API
    # TheAudioDB, whose paid key the user enters (Phase 15).
    theaudiodb_api: str = theaudiodb.API
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    # A key requested from AcoustID and waiting for the user's approval.
    linking: acoustid.Link | None = None
    # Whether the last one was approved: a second page that asks about it is told so too.
    linked: bool = False

    def __post_init__(self) -> None:
        if self.app_key:
            hide(self.app_key)


KEYS_KEY = web.AppKey("keys", KeyService)


# Without the curator's own AcoustID key, nothing can be asked of AcoustID.
NO_APP_KEY = "this copy of the curator has no AcoustID application key, so AcoustID can’t be asked."


def _answer(body: dict[str, object], status: int = 200) -> web.Response:
    return web.json_response(body, status=status)


def _waiting(link: acoustid.Link) -> dict[str, str]:
    return {"url": link.url, "expires": link.expires.isoformat()}


async def list_keys(request: web.Request) -> web.Response:
    service = request.app[KEYS_KEY]
    linking = service.linking
    return _answer(
        {
            "acoustid": service.keys.shown("acoustid"),
            "fanart": service.keys.shown("fanart"),
            "theaudiodb": service.keys.shown("theaudiodb"),
            "linking": _waiting(linking) if linking else None,
        }
    )


async def set_acoustid(request: web.Request) -> web.Response:
    """A pasted key, saved once AcoustID says it knows it."""
    service = request.app[KEYS_KEY]
    key = (await read_json(request, {"key": str}))["key"].strip()
    if not _KEY_SHAPE.fullmatch(key):
        return refuse(
            "unknown",
            "AcoustID doesn’t know that key. Use your user key from acoustid.org, copied whole.",
            422,
        )
    if not service.app_key:
        return refuse("unavailable", NO_APP_KEY, 503)
    state = await acoustid.key_state(request.app[CLIENT_KEY], service.app_key, key, service.api)
    if state is None:
        return refuse(
            "unreachable",
            "AcoustID couldn’t be reached. Check the server’s internet connection, then try again.",
            503,
        )
    if state != "approved":
        return refuse(
            "unknown",
            "AcoustID doesn’t know that key. Use your user key from acoustid.org, copied whole.",
            422,
        )
    service.keys.put("acoustid", key)
    service.linking = None
    service.linked = False
    return _answer({"acoustid": service.keys.shown("acoustid")})


async def remove_acoustid(request: web.Request) -> web.Response:
    service = request.app[KEYS_KEY]
    await read_json(request, {})
    service.keys.remove("acoustid")
    service.linked = False
    return _answer({"acoustid": service.keys.shown("acoustid")})


async def set_fanart(request: web.Request) -> web.Response:
    """A fanart.tv key, saved once fanart.tv takes it (Phase 15)."""
    service = request.app[KEYS_KEY]
    key = (await read_json(request, {"key": str}))["key"].strip()
    if not _KEY_SHAPE.fullmatch(key):
        return refuse(
            "unknown",
            "fanart.tv doesn’t take that key. Use your personal API key from fanart.tv, "
            "copied whole.",
            422,
        )
    state = await fanart.key_state(request.app[CLIENT_KEY], key, service.fanart_api)
    if state is None:
        return refuse(
            "unreachable",
            "fanart.tv couldn’t be reached. Check the server’s internet connection, then try "
            "again.",
            503,
        )
    if state != "approved":
        return refuse(
            "unknown",
            "fanart.tv doesn’t take that key. Use your personal API key from fanart.tv, "
            "copied whole.",
            422,
        )
    service.keys.put("fanart", key)
    return _answer({"fanart": service.keys.shown("fanart")})


async def remove_fanart(request: web.Request) -> web.Response:
    service = request.app[KEYS_KEY]
    await read_json(request, {})
    service.keys.remove("fanart")
    return _answer({"fanart": service.keys.shown("fanart")})


async def set_theaudiodb(request: web.Request) -> web.Response:
    """A paid TheAudioDB key, saved once TheAudioDB takes it (Phase 15)."""
    service = request.app[KEYS_KEY]
    key = (await read_json(request, {"key": str}))["key"].strip()
    if not _KEY_SHAPE.fullmatch(key):
        return refuse(
            "unknown",
            "TheAudioDB doesn’t take that key. Its API needs a paid key, copied whole.",
            422,
        )
    state = await theaudiodb.key_state(request.app[CLIENT_KEY], key, service.theaudiodb_api)
    if state is None:
        return refuse(
            "unreachable",
            "TheAudioDB couldn’t be reached. Check the server’s internet connection, then try "
            "again.",
            503,
        )
    if state != "approved":
        return refuse(
            "unknown",
            "TheAudioDB doesn’t take that key. Its API needs a paid key, copied whole.",
            422,
        )
    service.keys.put("theaudiodb", key)
    return _answer({"theaudiodb": service.keys.shown("theaudiodb")})


async def remove_theaudiodb(request: web.Request) -> web.Response:
    service = request.app[KEYS_KEY]
    await read_json(request, {})
    service.keys.remove("theaudiodb")
    return _answer({"theaudiodb": service.keys.shown("theaudiodb")})


def _own_page(back: str) -> bool:
    """Whether it can be the address of one of the curator's pages that connect AcoustID."""
    try:
        parts = urlsplit(back)
        return (
            parts.scheme in ("http", "https")
            and bool(parts.hostname)
            and "@" not in parts.netloc
            and parts.path in BACK
            and not parts.query
            and not parts.fragment
            and len(back) <= 300
        )
    except ValueError:  # no address at all
        return False


async def start_link(request: web.Request) -> web.Response:
    """Ask AcoustID for a key and the page where the user approves it. back: the curator's own
    page that asks, by the address the browser knows it by, where acoustid.org then sends the
    user (decision 0123)."""
    service = request.app[KEYS_KEY]
    back = (await read_json(request, {"back": str}, optional=("back",))).get("back")
    if back is not None and not _own_page(back):
        return refuse("back", UNEXPECTED, 422)
    if not service.app_key:
        return refuse("unavailable", NO_APP_KEY, 503)
    link = await acoustid.request_link(request.app[CLIENT_KEY], service.app_key, service.api, back)
    if link is None:
        return refuse(
            "unreachable",
            "AcoustID couldn’t be reached. Check the server’s internet connection, then try again.",
            503,
        )
    hide(link.key)
    service.linking, service.linked = link, False
    return _answer(dict(_waiting(link)))


async def link_state(request: web.Request) -> web.Response:
    """Whether the user has approved the key yet; the screens ask every few seconds."""
    service = request.app[KEYS_KEY]
    link = service.linking
    if link is None and service.linked:
        return _answer({"state": "approved", "acoustid": service.keys.shown("acoustid")})
    if link is None or not service.app_key:
        return _answer({"state": "none"})
    if service.clock() >= link.expires:
        service.linking = None
        return _answer({"state": "expired"})
    state = await acoustid.key_state(
        request.app[CLIENT_KEY], service.app_key, link.key, service.api
    )
    if state is None:
        return _answer({"state": "unreachable", **_waiting(link)})
    if state == "pending":
        return _answer({"state": "pending", **_waiting(link)})
    service.linking = None
    if state == "approved":
        service.keys.put("acoustid", link.key)
        service.linked = True
        return _answer({"state": "approved", "acoustid": service.keys.shown("acoustid")})
    # Declined on acoustid.org, or the key is gone (expired, revoked, unknown).
    return _answer({"state": "declined" if state == "declined" else "expired"})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/keys", list_keys)
    app.router.add_post("/api/keys/acoustid", set_acoustid)
    app.router.add_post("/api/keys/acoustid/remove", remove_acoustid)
    app.router.add_post("/api/keys/acoustid/link", start_link)
    app.router.add_post("/api/keys/fanart", set_fanart)
    app.router.add_post("/api/keys/fanart/remove", remove_fanart)
    app.router.add_post("/api/keys/theaudiodb", set_theaudiodb)
    app.router.add_post("/api/keys/theaudiodb/remove", remove_theaudiodb)
    app.router.add_get("/api/keys/acoustid/link", link_state)
