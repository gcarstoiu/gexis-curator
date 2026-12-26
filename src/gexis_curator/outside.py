# SPDX-License-Identifier: GPL-3.0-or-later
"""Requests to outside services: every one names the curator in its User-Agent.

Each request also waits its turn for its host (limits.py).
"""

from __future__ import annotations

import ipaddress
import socket

from aiohttp import (
    ClientHandlerType,
    ClientRequest,
    ClientResponse,
    ClientSession,
    ClientTimeout,
    TCPConnector,
    web,
)
from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.resolver import DefaultResolver

from . import __version__
from .limits import Limiter

USER_AGENT = f"gexis-curator/{__version__} ( https://github.com/gcarstoiu/gexis-curator )"

# The one client, kept on the app. No other module creates one (tests/unit/test_outside.py).
CLIENT_KEY = web.AppKey("client", ClientSession)


# The same, for pictures at addresses anyone may have written: it reaches the public internet
# only (pictures.py).
OPEN_KEY = web.AppKey("open client", ClientSession)


def is_public(host: str) -> bool:
    """Whether a host may be connected to, as far as it says itself: a name may, and is looked
    at once more as it is looked up; a number only where it is on the public internet. It is to
    be the host as it is used: written with other digits, http://\uff11\uff12\uff17.0.0.1 is this
    machine."""
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_global
    except ValueError:
        # Not looked up either: a number written another way, as 127.1 is.
        return not (":" in host or host.replace(".", "").isdigit())


async def _public_only(request: ClientRequest, handler: ClientHandlerType) -> ClientResponse:
    """A number is connected to without being looked up, so PublicOnly never sees it."""
    if not is_public(request.url.host or ""):
        raise OSError(f"{request.url.host} is no public address")
    return await handler(request)


class PublicOnly(AbstractResolver):
    """A name's addresses, but for those on the server's own network: one that points there
    isn't connected to, however the name was come by."""

    def __init__(self, inner: AbstractResolver | None = None) -> None:
        self.inner = inner or DefaultResolver()

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        found = await self.inner.resolve(host, port, family)
        there = [at for at in found if is_public(at["host"])]
        if not there:
            raise OSError(f"{host} has no public address")
        return there

    async def close(self) -> None:
        await self.inner.close()


def new_open_client() -> ClientSession:
    """For what any address may hold. No turn is taken for each host: a search's small pictures
    are asked for once, a few at a time, as a browser would."""
    return ClientSession(
        headers={"User-Agent": USER_AGENT},
        timeout=ClientTimeout(total=30),
        connector=TCPConnector(resolver=PublicOnly(), limit=6),
        middlewares=(_public_only,),
    )


def new_client(limiter: Limiter | None = None) -> ClientSession:
    """The service's one HTTP client, closed when the service stops. With the limiter,
    every request waits its turn for its host."""
    return ClientSession(
        headers={"User-Agent": USER_AGENT},
        timeout=ClientTimeout(total=10),
        middlewares=(limiter.through(),) if limiter else (),
    )
