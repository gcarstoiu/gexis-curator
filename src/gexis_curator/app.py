# SPDX-License-Identifier: GPL-3.0-or-later
"""The web service: the JSON API under /api/ and the built screens everywhere else."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator

from aiohttp import ClientSession, web

from . import __version__, access
from .access import ACCESS_KEY, Access, BreachCheck, PasswordFile, Scrypt, Sessions
from .breach import seen_in_breach
from .config import Config
from .db import open_database
from .outside import new_client

CONFIG_KEY = web.AppKey("config", Config)
CLIENT_KEY = web.AppKey("client", ClientSession)

# Sent with every response, errors included. Svelte sets inline styles, hence
# 'unsafe-inline' for styles only; no script comes from anywhere but the service.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}

# A file at the top of the built screens, such as the icon: one plain name.
_ROOT_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


async def _add_security_headers(_request: web.Request, response: web.StreamResponse) -> None:
    response.headers.update(SECURITY_HEADERS)


async def health(_request: web.Request) -> web.Response:
    """Docker's health check; reachable without logging in (decision 0019)."""
    return web.json_response({"status": "ok", "version": __version__})


async def api_not_found(_request: web.Request) -> web.Response:
    return web.json_response({"error": "not found"}, status=404)


async def screens(request: web.Request) -> web.StreamResponse:
    """The screens decide what each path shows, so any other path gets index.html."""
    ui_dir = request.app[CONFIG_KEY].ui_dir
    name = request.match_info["tail"]
    if _ROOT_FILE.match(name) and name != "index.html":
        candidate = ui_dir / name
        if candidate.is_file():
            return web.FileResponse(candidate)
    index = ui_dir / "index.html"
    if not index.is_file():
        return web.Response(status=503, text="The screens have not been built.\n")
    response = web.FileResponse(index)
    response.headers["Cache-Control"] = "no-cache"
    return response


async def _client(app: web.Application) -> AsyncIterator[None]:
    app[CLIENT_KEY] = new_client()
    yield
    await app[CLIENT_KEY].close()


def create_app(
    config: Config, *, cost: Scrypt | None = None, breach_check: BreachCheck | None = None
) -> web.Application:
    """The service. Tests pass a cheaper scrypt cost and a stand-in for the breach check."""
    app = web.Application(middlewares=[access.require_login])
    app[CONFIG_KEY] = config
    conn = open_database(config.config_dir / "curator.db")

    async def ask_pwned_passwords(password: str) -> bool | None:
        return await seen_in_breach(password, app[CLIENT_KEY])

    app[ACCESS_KEY] = Access(
        PasswordFile(config.config_dir / "password", cost or Scrypt()),
        Sessions(conn),
        breach_check or ask_pwned_passwords,
    )

    async def close_database(_app: web.Application) -> None:
        conn.close()

    app.cleanup_ctx.append(_client)
    app.on_cleanup.append(close_database)
    app.on_response_prepare.append(_add_security_headers)
    app.router.add_get("/api/health", health)
    access.add_routes(app)
    app.router.add_route("*", "/api/{tail:.*}", api_not_found)
    assets = config.ui_dir / "assets"
    if assets.is_dir():
        app.router.add_static("/assets", assets, follow_symlinks=False, show_index=False)
    app.router.add_get("/{tail:.*}", screens)
    return app
