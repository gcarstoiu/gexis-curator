# SPDX-License-Identifier: GPL-3.0-or-later
"""A local MusicBrainz mirror (Phase 11, decision 0032): chosen by its address, saved
only once it answers a lookup and a search as MusicBrainz does, asked with no gap, and
handed to beets in the workers."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from gexis_curator import mirror
from gexis_curator.access import Scrypt
from gexis_curator.app import LIMITER_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
PASSWORD = "a fairly long test passphrase"


@pytest.fixture
async def stand_in() -> AsyncIterator[tuple[dict[str, str], str]]:
    """A mirror: `mode` says how it answers (good, html, nosearch)."""
    mode = {"now": "good"}

    async def handle(request: web.Request) -> web.Response:
        if mode["now"] == "html":
            return web.Response(text="<html>a router's page</html>", content_type="text/html")
        if request.path == f"/ws/2/release/{mirror.KNOWN_RELEASE}":
            return web.json_response({"id": mirror.KNOWN_RELEASE, "title": mirror.KNOWN_TITLE})
        if request.path == "/ws/2/release":
            found = [] if mode["now"] == "nosearch" else [{"id": mirror.KNOWN_RELEASE}]
            return web.json_response({"count": len(found), "releases": found})
        return web.json_response({"error": "Not Found"}, status=404)

    app = web.Application()
    app.router.add_get("/{tail:.*}", handle)
    server = TestServer(app)
    await server.start_server()
    yield mode, str(server.make_url("")).rstrip("/")
    await server.close()


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    config = Config(8484, tmp_path, tmp_path / "no-ui")
    app = create_app(config, cost=Scrypt(n=2**10), breach_check=lambda _p: _never())
    client = await aiohttp_client(app)
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    return client


async def _never() -> bool:
    return False


async def choose(client: Client, address: str | None) -> tuple[int, dict[str, Any]]:
    response = await client.post("/api/musicbrainz", json={"mirror": address} if address else {})
    return response.status, dict(await response.json())


async def test_the_public_musicbrainz_by_default(client: Client) -> None:
    assert await (await client.get("/api/musicbrainz")).json() == {"mirror": None}
    assert client.app[MATCH_KEY].server() is None


async def test_a_mirror_that_answers_is_saved_and_asked_with_no_gap(
    client: Client, stand_in: tuple[dict[str, str], str]
) -> None:
    _, url = stand_in
    assert await choose(client, url + "/") == (200, {"mirror": url})
    assert await (await client.get("/api/musicbrainz")).json() == {"mirror": url}
    assert client.app[LIMITER_KEY].base("127.0.0.1") == 0.0
    netloc = url.removeprefix("http://")
    assert client.app[MATCH_KEY].server() == {"host": netloc, "https": False}
    # Back to the public MusicBrainz.
    assert await choose(client, None) == (200, {"mirror": None})
    assert client.app[MATCH_KEY].server() is None


@pytest.mark.parametrize(
    ("how", "fault"),
    [("html", "notmb"), ("nosearch", "nosearch"), ("closed", "unreachable"), ("bad", "address")],
)
async def test_a_mirror_that_doesn_t_answer_is_not_saved(
    client: Client, stand_in: tuple[dict[str, str], str], how: str, fault: str
) -> None:
    mode, url = stand_in
    if how == "closed":
        url = "http://127.0.0.1:9"  # discard: nothing answers
    elif how == "bad":
        url = "musicbrainz on the tower"
    else:
        mode["now"] = how
    status, body = await choose(client, url)
    assert (status, body["error"], body["reason"]) == (422, fault, mirror.FAULTS[fault])
    assert await (await client.get("/api/musicbrainz")).json() == {"mirror": None}


async def test_the_setting_needs_a_login(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    config = Config(8484, tmp_path, tmp_path / "no-ui")
    client = await aiohttp_client(create_app(config, cost=Scrypt(n=2**10)))
    assert (await client.post("/api/musicbrainz", json={})).status == 401


LOADER = textwrap.dedent(
    """
    import json, sys
    from gexis_curator import matching

    class Slots:
        def slot(self, host, urgent=False): pass
        def answered(self, host, status, wait=None): pass

    matching.setup(Slots(), "test", [], json.loads(sys.argv[1]))
    from beetsplug._utils.musicbrainz import MusicBrainzAPI
    api = MusicBrainzAPI()
    print(json.dumps({"root": api.api_root, "per_second": api.rate_limit}))
    """
)


def test_beets_in_a_worker_asks_the_mirror(tmp_path: Path) -> None:
    server = {"host": "192.168.1.10:5000", "https": False}
    out = subprocess.run(
        [sys.executable, "-c", LOADER, json.dumps(server)],
        capture_output=True,
        text=True,
        env={**os.environ, "BEETSDIR": str(tmp_path / "beets")},
        timeout=120,
        check=True,
    )
    shown = json.loads(out.stdout.strip().splitlines()[-1])
    assert shown == {"root": "http://192.168.1.10:5000/ws/2", "per_second": 100.0}
