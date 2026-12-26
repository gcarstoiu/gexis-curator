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
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import os
import secrets
import sqlite3
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from aiohttp import web

from .body import LET_IN, UNEXPECTED, read_json, refuse
from .settings import Settings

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
        try:
            kind, n, r, p, salt, stored = self.path.read_text(encoding="ascii").strip().split(":")
        except OSError, ValueError:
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
        self.throttle = Throttle()
        # One hash at a time: each takes about 128 MiB.
        self.hashing = asyncio.Lock()

    def logged_in(self, token: str | None) -> bool:
        return self.password.exists() and self.sessions.valid(token)

    def asks_at_home(self) -> bool:
        return self.settings is None or bool(self.settings.get(ASK_AT_HOME, True))

    def home_lets_in(self, request: web.Request) -> bool:
        """Let in without a login: a password is set, it isn't asked at home, and the
        request comes straight from the home network (decision 0033)."""
        return self.password.exists() and not self.asks_at_home() and at_home(request)

    def state(self, token: str | None) -> str:
        if not self.password.exists():
            return "setup"
        return "in" if self.sessions.valid(token) else "login"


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
    }.get(error, UNEXPECTED)


def _refused(error: str, status: int = 422, **extra: int) -> web.Response:
    return refuse(error, _said(error, extra), status, **extra)


async def session_state(request: web.Request) -> web.Response:
    access = request.app[ACCESS_KEY]
    token = request.cookies.get(COOKIE)
    state = access.state(token)
    home = state == "login" and access.home_lets_in(request)
    if home:
        state = "in"
    body: dict[str, str | int | bool] = {"state": state}
    if state == "in":
        # Let in at home without a login, this browser has nothing to log out of.
        body["home"] = home
        body["askAtHome"] = access.asks_at_home()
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
        return web.json_response({"state": "setup"}, status=409)
    if left := access.throttle.seconds_left():
        return _refused("wait", status=429, seconds=left)
    async with access.hashing:
        right = await asyncio.to_thread(access.password.matches, body["password"])
    if not right:
        access.throttle.wrong()
        if left := access.throttle.seconds_left():
            return _refused("wait", status=429, seconds=left)
        return _refused("wrong", status=401)
    access.throttle.right()
    response = web.json_response({"state": "in"})
    set_cookie(response, access.sessions.start())
    return response


async def change_password(request: web.Request) -> web.Response:
    """Settings → Access: the current password first, then the rules of first start.
    Every other login ends; this browser gets a new one."""
    access = request.app[ACCESS_KEY]
    body = await read_json(request, {"current": str, "password": str, "again": str})
    if left := access.throttle.seconds_left():
        return _refused("wait", status=429, seconds=left)
    async with access.hashing:
        right = await asyncio.to_thread(access.password.matches, body["current"])
    if not right:
        access.throttle.wrong()
        if left := access.throttle.seconds_left():
            return _refused("wait", status=429, seconds=left)
        return _refused("wrong", status=403)
    access.throttle.right()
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
    if not body["ask"]:
        if left := access.throttle.seconds_left():
            return _refused("wait", status=429, seconds=left)
        async with access.hashing:
            right = await asyncio.to_thread(access.password.matches, body.get("password") or "")
        if not right:
            access.throttle.wrong()
            if left := access.throttle.seconds_left():
                return _refused("wait", status=429, seconds=left)
            return _refused("wrong", status=403)
        access.throttle.right()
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
    if not request.path.startswith("/api/") or request.path in OPEN_PATHS:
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
