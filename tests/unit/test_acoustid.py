# SPDX-License-Identifier: GPL-3.0-or-later
"""AcoustID's key methods against a stand-in; CI never calls the real service."""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from gexis_curator import acoustid
from gexis_curator.outside import USER_AGENT, new_client

ServerMaker = Callable[[web.Application], Awaitable[TestServer]]
LINK = {"code": "WT14-9E3S", "url": "https://acoustid.org/link?code=WT14-9E3S"}


async def stand_in(
    aiohttp_server: ServerMaker, answer: Any, status: int = 200
) -> tuple[str, list[dict[str, Any]]]:
    seen: list[dict[str, Any]] = []

    async def handler(request: web.Request) -> web.Response:
        seen.append(
            {"url": str(request.url), "form": dict(await request.post()), **request.headers}
        )
        if isinstance(answer, str):
            return web.Response(status=status, text=answer)
        return web.json_response(answer, status=status)

    app = web.Application()
    app.router.add_post("/v2/user/{method}", handler)
    server = await aiohttp_server(app)
    return str(server.make_url("/v2/")), seen


async def test_keys_go_in_headers_never_the_url(aiohttp_server: ServerMaker) -> None:
    api, seen = await stand_in(aiohttp_server, {"status": "ok", "key": {"state": "approved"}})
    async with new_client() as client:
        assert await acoustid.key_state(client, "APPKEY1", "USERKEY1", api) == "approved"
    (request,) = seen
    assert request["Acoustid-App-Key"] == "APPKEY1"
    assert request["Acoustid-User-Key"] == "USERKEY1"
    assert request["User-Agent"] == USER_AGENT
    assert request["form"] == {"format": "json"}
    assert "KEY1" not in request["url"]


@pytest.mark.parametrize("state", sorted(acoustid.STATES))
async def test_every_documented_state_is_read(aiohttp_server: ServerMaker, state: str) -> None:
    api, _ = await stand_in(aiohttp_server, {"status": "ok", "key": {"state": state}})
    async with new_client() as client:
        assert await acoustid.key_state(client, "a", "u", api) == state


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        ({"status": "error", "error": {"code": 4, "message": "invalid API key"}}, 400),
        ({"status": "ok", "key": {"state": "something new"}}, 200),
        ({"status": "ok", "key": {"state": ["not", "a", "state"]}}, 200),
        ({"status": "ok"}, 200),
        ("<html>busy</html>", 503),
    ],
)
async def test_anything_else_counts_as_no_answer(
    aiohttp_server: ServerMaker, answer: Any, status: int
) -> None:
    api, _ = await stand_in(aiohttp_server, answer, status)
    async with new_client() as client:
        assert await acoustid.key_state(client, "a", "u", api) is None


async def test_unreachable_is_no_answer() -> None:
    async with new_client() as client:
        assert await acoustid.key_state(client, "a", "u", "http://127.0.0.1:9/v2/") is None


async def test_request_link(aiohttp_server: ServerMaker) -> None:
    answer = {
        "status": "ok",
        "user": {"apikey": "NEWKEY1", "link": {**LINK, "expires": "2026-12-15T12:15:00+00:00"}},
    }
    api, seen = await stand_in(aiohttp_server, answer)
    async with new_client() as client:
        link = await acoustid.request_link(client, "APPKEY1", api)
    assert link is not None
    assert (link.key, link.url) == ("NEWKEY1", LINK["url"])
    assert link.expires.isoformat() == "2026-12-15T12:15:00+00:00"
    (request,) = seen
    assert request["form"] == {"format": "json", "device": "gexis-curator"}
    assert "Acoustid-User-Key" not in request


@pytest.mark.parametrize(
    "link",
    [
        {"code": "X", "url": "javascript:alert(1)", "expires": "2026-12-15T12:15:00+00:00"},
        {
            "code": "X",
            "url": "https://acoustid.org.example/link",
            "expires": "2026-12-15T12:15:00Z",
        },
        {"code": "X", "url": "http://acoustid.org/link", "expires": "2026-12-15T12:15:00+00:00"},
        {"code": "X", "url": "https://acoustid.org/link", "expires": "2026-12-15T12:15:00"},
        {"code": "X", "url": "https://acoustid.org/link", "expires": "soon"},
        {"code": "X"},
    ],
)
async def test_only_acoustid_pages_are_accepted(
    aiohttp_server: ServerMaker, link: dict[str, str]
) -> None:
    answer = {"status": "ok", "user": {"apikey": "NEWKEY1", "link": link}}
    api, _ = await stand_in(aiohttp_server, answer)
    async with new_client() as client:
        assert await acoustid.request_link(client, "APPKEY1", api) is None
