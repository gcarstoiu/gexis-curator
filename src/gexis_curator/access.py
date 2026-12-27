# SPDX-License-Identifier: GPL-3.0-or-later
"""The password and logins (decisions 0019, 0026, 0027 and 0028).

- The password is kept only as a salted scrypt hash in /config/password.
  Removing that file lets a new password be set, which ends every login.
- A login is a random token in a cookie that page scripts can't read and
  other sites can't send. Only a hash of the token is stored, in the
  database, so a login survives restarts and updates until the user logs
  out (0027). The cookie is renewed on every visit, because Chrome caps a
  cookie's life at 400 days.
- From the fifth wrong password in a row, each try waits 30 seconds, as
  drawn on the design canvas and approved by George on 15 December 2026.
- What changes anything is taken only from the curator's own pages, and nobody is
  let in without a login under a name that isn't one of the home network's.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import logging
import os
import secrets
import sqlite3
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

from . import own_files
from .body import LET_IN, UNEXPECTED, read_json, refuse
from .settings import Settings

log = logging.getLogger(__name__)

COOKIE = "curator_session"
COOKIE_MAX_AGE = 400 * 24 * 3600
MIN_LENGTH = 15  # decision 0026
FAILS_BEFORE_WAIT = 5
WAIT_SECONDS = 30
# Seen-times are written at most this often, so a busy page doesn't write on every call.
SEEN_EVERY = timedelta(hours=1)


@dataclass(frozen=True)
class Scrypt:
    """scrypt's cost. The default is OWASP's minimum (Password Storage Cheat
    Sheet, read 15 December 2026): N=2^17, r=8, p=1, about 128 MiB per hash."""

    n: int = 2**17
    r: int = 8
    p: int = 1

    def hash(self, password: str, salt: bytes) -> bytes:
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=self.n,
            r=self.r,
            p=self.p,
            maxmem=256 * 1024 * 1024,
            dklen=32,
        )


class PasswordFile:
    """The one password, as 'scrypt:N:r:p:salt:hash' in hex, readable only by the service."""

    def __init__(self, path: Path, cost: Scrypt) -> None:
        self.path = path
        self.cost = cost

    def exists(self) -> bool:
        return self.path.is_file()

    def write(self, password: str) -> None:
        salt = secrets.token_bytes(16)
        digest = self.cost.hash(password, salt)
        line = f"scrypt:{self.cost.n}:{self.cost.r}:{self.cost.p}:{salt.hex()}:{digest.hex()}\n"
        temporary = self.path.with_name(self.path.name + ".new")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, self.path)

    def matches(self, password: str) -> bool:
        """Raises OSError where the file can't be read."""
        try:
            kind, n, r, p, salt, stored = self.path.read_text(encoding="ascii").strip().split(":")
        except FileNotFoundError, ValueError:
            return False
        if kind != "scrypt":
            return False
        digest = Scrypt(int(n), int(r), int(p)).hash(password, bytes.fromhex(salt))
        return hmac.compare_digest(digest, bytes.fromhex(stored))


class Sessions:
    """Logins, by the SHA-256 hash of their token."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    @staticmethod
    def _key(token: str) -> str:
        return hashlib.sha256(token.encode("ascii", "replace")).hexdigest()

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat(timespec="seconds")

    def start(self) -> str:
        token = secrets.token_urlsafe(32)
        now = self._now()
        self.conn.execute(
            "INSERT INTO sessions (token_hash, created, seen) VALUES (?, ?, ?)",
            (self._key(token), now, now),
        )
        return token

    def valid(self, token: str | None) -> bool:
        if not token:
            return False
        row = self.conn.execute(
            "SELECT seen FROM sessions WHERE token_hash = ?", (self._key(token),)
        ).fetchone()
        if row is None:
            return False
        if datetime.now(UTC) - datetime.fromisoformat(row[0]) > SEEN_EVERY:
            self.conn.execute(
                "UPDATE sessions SET seen = ? WHERE token_hash = ?", (self._now(), self._key(token))
            )
        return True

    def end(self, token: str | None) -> None:
        if token:
            self.conn.execute("DELETE FROM sessions WHERE token_hash = ?", (self._key(token),))

    def end_all(self) -> None:
        self.conn.execute("DELETE FROM sessions")


class Throttle:
    """Wrong passwords in a row, for every login attempt together."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.fails = 0
        self.until = 0.0

    def seconds_left(self) -> int:
        left = self.until - self.clock()
        return max(0, int(left + 0.999))

    def wrong(self) -> None:
        self.fails += 1
        if self.fails >= FAILS_BEFORE_WAIT:
            self.until = self.clock() + WAIT_SECONDS

    def right(self) -> None:
        self.fails = 0
        self.until = 0.0


BreachCheck = Callable[[str], Awaitable[bool | None]]

# At home (decision 0033): a device connecting straight from a private address. Shared
# address space (100.64.0.0/10, used by carriers and VPNs such as Tailscale) is not home.
HOME_NETWORKS = tuple(
    ipaddress.ip_network(net)
    for net in (
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "127.0.0.0/8",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)
# A reverse proxy makes every visitor look local: a request it passed on is never at home.
PROXY_HEADERS = ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Real-IP", "Via")
ASK_AT_HOME = "access.ask_at_home"
# What a home network's names end in, beside those without a dot: what routers give out and
# what the internet's own names can't end in. A web page made for it can have a name of its
# own lead to the curator's address, and is then a page of the curator for the browser, on a
# device at home; it can have none of these.
HOME_NAMES = (
    "localhost",
    "local",
    "lan",
    "home",
    "home.arpa",
    "internal",
    "intranet",
    "private",
    "corp",
    "localdomain",
    "fritz.box",
    "speedport.ip",
)
# Sent by the curator's pages with what they change. Another page can't: a browser asks the
# curator first whether it may, and is never told so.
OWN_PAGE = "X-Curator"


def at_home(request: web.Request) -> bool:
    """Whether the request comes straight from a device on the home network."""
    if any(header in request.headers for header in PROXY_HEADERS):
        return False
    try:
        address = ipaddress.ip_address(request.remote or "")
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return any(address in net for net in HOME_NETWORKS if net.version == address.version)


def home_name(request: web.Request) -> bool:
    """Whether the curator was called by a number address or by a name of the home network."""
    host = request.headers.get("Host", "").strip().lower()
    if not host:
        return True  # no browser leaves it out
    sixth = host.startswith("[")
    name = host[1:].partition("]")[0] if sixth else host.partition(":")[0].rstrip(".")
    try:
        ipaddress.ip_address(name.partition("%")[0])
        return True
    except ValueError:
        ends = tuple(f".{ending}" for ending in HOME_NAMES)
        return not sixth and ("." not in name or name.endswith(ends))


def from_own_page(request: web.Request) -> bool:
    """Whether what a request asks for was asked by the curator's own page, or by a program
    that is no browser. A browser says whose page asks; behind a proxy that calls the curator
    by another name, only the page's own word is left."""
    if OWN_PAGE in request.headers:
        return True
    if (site := request.headers.get("Sec-Fetch-Site")) is not None:
        return site in ("same-origin", "none")
    origin = request.headers.get("Origin")
    called = request.headers.get("Host", "").lower()
    try:
        return origin is None or urlsplit(origin.lower()).netloc == called
    except ValueError:  # no address at all
        return False


def seen_as(request: web.Request) -> str:
    """The address of the device that asks, as the curator sees it: behind a proxy that says
    for whom it asks, the one the proxy saw."""
    for told in (request.headers.get("X-Forwarded-For", "").rpartition(",")[2], request.remote):
        try:
            address = ipaddress.ip_address((told or "").strip())
        except ValueError:
            continue
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        return str(address)
    return "?"


class Access:
    def __init__(
        self,
        password: PasswordFile,
        sessions: Sessions,
        breach_check: BreachCheck,
        settings: Settings | None = None,
    ) -> None:
        self.password = password
        self.sessions = sessions
        self.breach_check = breach_check
        self.settings = settings
        # Whether no library was ever added: first start then goes on after the password.
        self.first: Callable[[], bool] = lambda: False
        self.throttle = Throttle()
        # One hash at a time: each takes about 128 MiB.
        self.hashing = asyncio.Lock()

    def logged_in(self, token: str | None) -> bool:
        return self.password.exists() and self.sessions.valid(token)

    def asks_at_home(self) -> bool:
        return self.settings is None or bool(self.settings.get(ASK_AT_HOME, True))

    def home_lets_in(self, request: web.Request) -> bool:
        """Let in without a login: a password is set, it isn't asked at home, and the
        request comes straight from the home network (decision 0033), under a home name."""
        return self._unasked(request) and home_name(request)

    def _unasked(self, request: web.Request) -> bool:
        return self.password.exists() and not self.asks_at_home() and at_home(request)

    def name_shuts_out(self, request: web.Request) -> bool:
        """Whether only the name the curator was called by keeps a request out: a device at
        home that isn't asked, or the first start."""
        return (self._unasked(request) or not self.password.exists()) and not home_name(request)

    def state(self, token: str | None) -> str:
        if not self.password.exists():
            return "setup"
        return "in" if self.sessions.valid(token) else "login"

    async def tried(self, password: str, wrong: int) -> web.Response | None:
        """Compare a password: None if it is right, else the refusal, a wrong one with the
        status given. One at a time, and each looks at the wait as its turn comes: of forty
        sent at once, all were compared though the fifth had started it."""
        async with self.hashing:
            if left := self.throttle.seconds_left():
                return _refused("wait", status=429, seconds=left)
            try:
                right = await asyncio.to_thread(self.password.matches, password)
            except OSError as error:
                log.error("The password file can't be read: %s", error.strerror)
                await asyncio.to_thread(own_files.tell, self.password.path.parent)
                return _refused("unreadable", status=503)
            if right:
                self.throttle.right()
                return None
            self.throttle.wrong()
            if left := self.throttle.seconds_left():
                log.warning(
                    "Wrong passwords were tried, %d in a row: each try now waits %d seconds",
                    self.throttle.fails,
                    WAIT_SECONDS,
                )
                return _refused("wait", status=429, seconds=left)
            log.info("A wrong password was tried")
            return _refused("wrong", status=wrong)


ACCESS_KEY = web.AppKey("access", Access)


def set_cookie(response: web.StreamResponse, token: str) -> None:
    response.set_cookie(
        COOKIE, token, max_age=COOKIE_MAX_AGE, path="/", httponly=True, samesite="Strict"
    )


def _said(error: str, extra: dict[str, int]) -> str:
    """What a refusal of the password means, in words (decision 0061)."""
    if error == "short":
        return (
            f"a password needs at least {MIN_LENGTH} characters; this one has "
            f"{extra.get('length', 0)}."
        )
    if error == "wait":
        seconds = extra.get("seconds", 0)
        unit = "second" if seconds == 1 else "seconds"
        return f"too many wrong passwords. Try again in {seconds} {unit}."
    return {
        "differ": "the two passwords aren’t the same. Type the same one twice.",
        "breached": "this password is in a list of passwords leaked in data breaches, so it is "
        "easy to guess. Choose another.",
        "wrong": "that isn’t the password.",
        "unavailable": "the setting can’t be saved just now. Try again.",
        "unreadable": "the curator can’t read its password file, so it can’t tell whether that "
        "is the password. Its container’s log says how to put that right.",
        "name": "no password is set yet. Set it at home: open the curator by its number address.",
    }.get(error, UNEXPECTED)


def _refused(error: str, status: int = 422, **extra: int) -> web.Response:
    return refuse(error, _said(error, extra), status, **extra)


async def session_state(request: web.Request) -> web.Response:
    access = request.app[ACCESS_KEY]
    token = request.cookies.get(COOKIE)
    state = access.state(token)
    if state == "setup" and not home_name(request):
        state = "login"
    home = state == "login" and access.home_lets_in(request)
    if home:
        state = "in"
    body: dict[str, str | int | bool] = {"state": state}
    if state == "in":
        # Let in at home without a login, this browser has nothing to log out of.
        body["home"] = home
        body["askAtHome"] = access.asks_at_home()
        body["address"] = seen_as(request)
        body["first"] = access.first()
    elif state == "login" and access.name_shuts_out(request):
        body["otherName"] = True
    if state == "login" and access.throttle.seconds_left():
        body["wait"] = access.throttle.seconds_left()
    response = web.json_response(body)
    if state == "in" and token:
        set_cookie(response, token)
    return response


async def setup(request: web.Request) -> web.Response:
    """First start: set the password, if none is set yet."""
    access = request.app[ACCESS_KEY]
    body = await read_json(request, {"password": str, "again": str})
    password, again = body["password"], body["again"]
    if access.password.exists():
        return web.json_response({"state": "login"}, status=409)
    if not home_name(request):
        return _refused("name", status=403)
    if len(password) < MIN_LENGTH:
        return _refused("short", length=len(password))
    if again != password:
        return _refused("differ")
    if await access.breach_check(password):
        return _refused("breached")
    async with access.hashing:
        if access.password.exists():
            return web.json_response({"state": "login"}, status=409)
        await asyncio.to_thread(access.password.write, password)
    access.sessions.end_all()
    access.throttle.right()
    response = web.json_response({"state": "in"})
    set_cookie(response, access.sessions.start())
    return response


async def login(request: web.Request) -> web.Response:
    access = request.app[ACCESS_KEY]
    body = await read_json(request, {"password": str})
    if not access.password.exists():
        if not home_name(request):
            return _refused("name", status=403)
        return web.json_response({"state": "setup"}, status=409)
    if refused := await access.tried(body["password"], wrong=401):
        return refused
    response = web.json_response({"state": "in"})
    set_cookie(response, access.sessions.start())
    return response


async def change_password(request: web.Request) -> web.Response:
    """Settings → Access: the current password first, then the rules of first start.
    Every other login ends; this browser gets a new one."""
    access = request.app[ACCESS_KEY]
    body = await read_json(request, {"current": str, "password": str, "again": str})
    if refused := await access.tried(body["current"], wrong=403):
        return refused
    password, again = body["password"], body["again"]
    if len(password) < MIN_LENGTH:
        return _refused("short", length=len(password))
    if again != password:
        return _refused("differ")
    if await access.breach_check(password):
        return _refused("breached")
    async with access.hashing:
        await asyncio.to_thread(access.password.write, password)
    access.sessions.end_all()
    response = web.json_response({"state": "in"})
    set_cookie(response, access.sessions.start())
    return response


async def ask_at_home(request: web.Request) -> web.Response:
    """Settings → Access (decision 0033): asking again at home takes effect at once;
    stopping asking needs the current password, which counts towards the shared wait."""
    access = request.app[ACCESS_KEY]
    body = await read_json(request, {"ask": bool, "password": str}, optional=("password",))
    if access.settings is None:
        return _refused("unavailable", status=503)
    typed = body.get("password") or ""
    if not body["ask"] and (refused := await access.tried(typed, wrong=403)):
        return refused
    access.settings.put(ASK_AT_HOME, body["ask"])
    return web.json_response({"askAtHome": body["ask"]})


async def logout(request: web.Request) -> web.Response:
    access = request.app[ACCESS_KEY]
    access.sessions.end(request.cookies.get(COOKIE))
    response = web.json_response({"state": "login"})
    response.del_cookie(COOKIE, path="/")
    return response


# Reachable without a login (decision 0019): the health check and the login itself.
OPEN_PATHS = frozenset({"/api/health", "/api/session", "/api/setup", "/api/login"})


@web.middleware
async def require_login(
    request: web.Request, handler: Callable[[web.Request], Awaitable[web.StreamResponse]]
) -> web.StreamResponse:
    if not request.path.startswith("/api/"):
        return await handler(request)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not from_own_page(request):
        return refuse(
            "page",
            "the curator takes changes only from its own pages. Reload the page and try again.",
            403,
        )
    if request.path in OPEN_PATHS:
        return await handler(request)
    token = request.cookies.get(COOKIE)
    access = request.app[ACCESS_KEY]
    if not access.logged_in(token) and not access.home_lets_in(request):
        return refuse("login", "you’re no longer logged in. Log in again.", 401)
    request[LET_IN] = True
    response = await handler(request)
    # Renewed on every visit, unless the handler set the cookie itself (log out, a new password).
    if token and COOKIE not in response.cookies:
        set_cookie(response, token)
    return response


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/session", session_state)
    app.router.add_post("/api/setup", setup)
    app.router.add_post("/api/login", login)
    app.router.add_post("/api/logout", logout)
    app.router.add_post("/api/password", change_password)
    app.router.add_post("/api/access/home", ask_at_home)
