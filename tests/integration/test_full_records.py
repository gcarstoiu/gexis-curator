# SPDX-License-Identifier: GPL-3.0-or-later
"""A request that fails because the disk of the curator's own records is full says so, as the
job that meets it does, not that something went wrong in the curator."""

import sqlite3
from collections.abc import Awaitable, Callable

from aiohttp import web
from aiohttp.test_utils import TestClient

from gexis_curator.diagnostics import errors_explained

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]


async def test_a_full_disk_is_said_by_a_request_that_meets_it(aiohttp_client: ClientMaker) -> None:
    async def full(_request: web.Request) -> web.Response:
        raise sqlite3.OperationalError("database or disk is full")

    async def odd(_request: web.Request) -> web.Response:
        raise RuntimeError("a fault of the program")

    app = web.Application(middlewares=[errors_explained])
    app.router.add_get("/full", full)
    app.router.add_get("/odd", odd)
    client = await aiohttp_client(app)
    answer = await client.get("/full")
    data = await answer.json()
    assert answer.status == 507 and data["error"] == "room"
    assert data["message"].startswith("there is no room left on the disk for the curator’s own")
    odd_one = await (await client.get("/odd")).json()
    assert odd_one["error"] == "internal"
