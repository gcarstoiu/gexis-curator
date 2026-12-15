# SPDX-License-Identifier: GPL-3.0-or-later
"""Requests to outside services: every one names the curator in its User-Agent.

Each request also waits its turn for its host (limits.py).
"""

from __future__ import annotations

from aiohttp import ClientSession, ClientTimeout, web

from . import __version__
from .limits import Limiter

USER_AGENT = f"gexis-curator/{__version__} ( https://github.com/gcarstoiu/gexis-curator )"

# The one client, kept on the app. No other module creates one (tests/unit/test_outside.py).
CLIENT_KEY = web.AppKey("client", ClientSession)


def new_client(limiter: Limiter | None = None) -> ClientSession:
    """The service's one HTTP client, closed when the service stops. With the limiter,
    every request waits its turn for its host."""
    return ClientSession(
        headers={"User-Agent": USER_AGENT},
        timeout=ClientTimeout(total=10),
        middlewares=(limiter.through(),) if limiter else (),
    )
