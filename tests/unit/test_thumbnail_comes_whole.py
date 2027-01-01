# SPDX-License-Identifier: GPL-3.0-or-later
"""A cover's thumbnail brought over the network in pieces is kept whole."""

import asyncio
from collections.abc import Awaitable, Callable

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from gexis_curator import albums


async def test_a_thumbnail_comes_whole(
    aiohttp_server: Callable[..., Awaitable[TestServer]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cover of an album in the preview, over a network that brings it in two pieces."""
    data = bytes(range(256)) * 60

    async def cover(request: web.Request) -> web.StreamResponse:
        answer = web.StreamResponse(headers={"Content-Type": "image/jpeg"})
        await answer.prepare(request)
        await answer.write(data[:9000])
        await asyncio.sleep(0.2)
        await answer.write(data[9000:])
        return answer

    app = web.Application()
    app.router.add_get("/250.jpg", cover)
    server = await aiohttp_server(app)
    monkeypatch.setattr(albums, "COVER_HOSTS", ("127.0.0.1",))
    async with ClientSession() as client:
        found = await albums.fetch_thumbnail(client, str(server.make_url("/250.jpg")))
    assert found is not None
    assert found[0] == data
