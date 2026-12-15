# SPDX-License-Identifier: GPL-3.0-or-later
"""Requests to outside services: every one names the curator in its User-Agent.

The limiter that holds each service to its published limit (Phase 3,
criterion 5) wraps these requests when it is built.
"""

from __future__ import annotations

from aiohttp import ClientSession, ClientTimeout, web

from . import __version__

USER_AGENT = f"gexis-curator/{__version__} ( https://github.com/gcarstoiu/gexis-curator )"

# The one client, kept on the app. No other module creates one (tests/unit/test_outside.py).
CLIENT_KEY = web.AppKey("client", ClientSession)


def new_client() -> ClientSession:
    """The service's one HTTP client, closed when the service stops."""
    return ClientSession(headers={"User-Agent": USER_AGENT}, timeout=ClientTimeout(total=10))
