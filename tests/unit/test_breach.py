# SPDX-License-Identifier: GPL-3.0-or-later
"""The breach check against a stand-in for Pwned Passwords; CI never calls the real one."""

from collections.abc import Awaitable, Callable

from aiohttp import web
from aiohttp.test_utils import TestServer

from gexis_curator.breach import found_in, seen_in_breach, split_hash
from gexis_curator.outside import USER_AGENT, new_client

ServerMaker = Callable[[web.Application], Awaitable[TestServer]]

# SHA-1 of "password", as the API's own documentation and a lookup on 15 December 2026 show.
SUFFIX = "1E4C9B93F3F0682250B6CF8331B7EE68FD8"


def test_only_five_characters_are_sent() -> None:
    assert split_hash("password") == ("5BAA6", SUFFIX)


def test_padding_entries_are_ignored() -> None:
    assert found_in(f"0018A45C4D1DEF81644B54AB7F969B88D65:1\r\n{SUFFIX}:52373976", SUFFIX)
    assert not found_in(f"{SUFFIX}:0", SUFFIX)
    assert not found_in("0018A45C4D1DEF81644B54AB7F969B88D65:3", SUFFIX)


async def _stand_in(
    aiohttp_server: ServerMaker, status: int, answer: str
) -> tuple[str, list[dict[str, str]]]:
    seen: list[dict[str, str]] = []

    async def handler(request: web.Request) -> web.Response:
        seen.append({"path": request.path, **request.headers})
        return web.Response(status=status, text=answer)

    app = web.Application()
    app.router.add_get("/range/{prefix}", handler)
    server = await aiohttp_server(app)
    return str(server.make_url("/range/")), seen


async def test_breached_password_is_found(aiohttp_server: ServerMaker) -> None:
    url, seen = await _stand_in(aiohttp_server, 200, f"{SUFFIX}:52373976")
    async with new_client() as client:
        assert await seen_in_breach("password", client, url) is True
    assert seen[0]["path"] == "/range/5BAA6"
    assert seen[0]["Add-Padding"] == "true"
    assert seen[0]["User-Agent"] == USER_AGENT


async def test_unknown_password_is_not(aiohttp_server: ServerMaker) -> None:
    url, _ = await _stand_in(aiohttp_server, 200, "0018A45C4D1DEF81644B54AB7F969B88D65:0")
    async with new_client() as client:
        assert await seen_in_breach("a long and unusual passphrase", client, url) is False


async def test_service_trouble_gives_no_answer(aiohttp_server: ServerMaker) -> None:
    url, _ = await _stand_in(aiohttp_server, 503, "busy")
    async with new_client() as client:
        assert await seen_in_breach("password", client, url) is None
        # Nothing listens on port 9 here.
        assert await seen_in_breach("password", client, "http://127.0.0.1:9/range/") is None
