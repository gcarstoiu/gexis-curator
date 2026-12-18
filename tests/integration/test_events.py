# SPDX-License-Identifier: GPL-3.0-or-later
"""What changed, told to the screens at once (events.py; rc.13 findings): jobs, a library's
proposals and artists, its health report, the libraries; behind the login; never a slow
request in the log however long a page keeps it open."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import ClientResponse, web
from aiohttp.test_utils import TestClient
from audio_for_tests import make

from gexis_curator import artists, events, logs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]

KINDS = {"match": "kinds_for_tests:fake_match", "record": "kinds_for_tests:record"}


async def never_breached(_password: str) -> bool:
    return False


@pytest.fixture
def music(tmp_path: Path) -> Path:
    root = tmp_path / "music"
    for album in ("Sure", "Hard"):
        make(root / album / "01.mp3", title="tmp", album=album)
    return root


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path, music: Path) -> Client:
    (tmp_path / "config").mkdir()
    config = Config(
        8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,), acoustid_app_key="APPKEY"
    )
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=KINDS)
    )
    password = "a fairly long test passphrase"
    made = await client.post("/api/setup", json={"password": password, "again": password})
    assert made.status == 200
    return client


class Stream:
    """The events read from an open stream, as (kind, data)."""

    def __init__(self, response: ClientResponse) -> None:
        self.response = response
        self.buffer = ""
        self.seen: list[tuple[str, dict[str, Any]]] = []

    async def until(
        self, wanted: Callable[[list[tuple[str, dict[str, Any]]]], bool], timeout: float = 10.0
    ) -> None:
        async with asyncio.timeout(timeout):
            while not wanted(self.seen):
                chunk = await self.response.content.readany()
                if not chunk:
                    raise EOFError("the stream ended")
                self.buffer += chunk.decode()
                while "\n\n" in self.buffer:
                    block, self.buffer = self.buffer.split("\n\n", 1)
                    kind, data = None, {}
                    for line in block.splitlines():
                        if line.startswith("event: "):
                            kind = line.removeprefix("event: ")
                        elif line.startswith("data: "):
                            data = json.loads(line.removeprefix("data: "))
                    if kind:
                        self.seen.append((kind, data))


async def opened(client: Client) -> Stream:
    response = await client.get("/api/events")
    assert response.status == 200
    assert response.headers["Content-Type"].startswith("text/event-stream")
    return Stream(response)


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def test_the_stream_needs_a_login(client: Client) -> None:
    client.session.cookie_jar.clear()
    assert (await client.get("/api/events")).status == 401


async def test_libraries_jobs_reports_and_proposals_are_told(client: Client, music: Path) -> None:
    stream = await opened(client)
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    assert (await client.post("/api/libraries", json=body)).status == 201
    await stream.until(lambda seen: ("libraries", {"library": 1}) in seen)
    assert (await client.post("/api/libraries/1/scan", json={})).status == 202
    await stream.until(lambda seen: ("jobs", {}) in seen and ("report", {"library": 1}) in seen)
    await idle(client)
    stream.seen.clear()
    assert (await client.post("/api/libraries/1/match", json={})).status == 202
    await stream.until(lambda seen: ("proposals", {"library": 1}) in seen)
    # Never a name or a path: a kind, and a library's number at most.
    assert all(set(data) <= {"library"} for _, data in stream.seen)
    stream.response.close()


async def test_a_job_is_told_when_it_starts_and_again_when_it_ends(
    client: Client, tmp_path: Path
) -> None:
    stream = await opened(client)
    jobs = client.app[JOBS_KEY]
    job = jobs.add("7", "record", ["a"], {"log": str(tmp_path / "log"), "sleep": 1.0})
    client.app[SCHEDULER_KEY].poke()
    await stream.until(lambda seen: ("jobs", {}) in seen)
    assert (jobs.get(job) or {})["state"] != "finished"
    stream.seen.clear()
    await stream.until(
        lambda seen: ("jobs", {}) in seen and (jobs.get(job) or {})["state"] == "finished"
    )
    stream.response.close()


async def test_a_librarys_artists_changing_is_told(client: Client, music: Path) -> None:
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    assert (await client.post("/api/libraries", json=body)).status == 201
    stream = await opened(client)
    found = client.app[artists.ARTISTS_KEY].artists
    found.keep(1, "00000000-0000-4000-8000-000000000001", "found", {})
    await stream.until(lambda seen: ("artists", {"library": 1}) in seen)
    stream.seen.clear()
    artist = found.all(1)["00000000-0000-4000-8000-000000000001"]["id"]
    found.forget(artist)
    await stream.until(lambda seen: ("artists", {"library": 1}) in seen)
    stream.response.close()


async def test_events_gathered_go_once_to_every_stream(client: Client) -> None:
    first, second = await opened(client), await opened(client)
    jobs = client.app[JOBS_KEY]
    for _ in range(20):
        jobs.changed(None)
    await first.until(lambda seen: ("jobs", {}) in seen)
    await second.until(lambda seen: ("jobs", {}) in seen)
    await asyncio.sleep(events.GATHER * 2)
    assert first.seen.count(("jobs", {})) == 1
    first.response.close()
    second.response.close()


async def test_a_page_kept_open_is_never_a_slow_request(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(logs, "SLOW", 0.05)
    monkeypatch.setattr(events, "KEEPALIVE", 0.1)
    assert (await client.post("/api/diagnostics/debug", json={"on": True})).status == 200
    stream = await opened(client)
    await asyncio.sleep(0.3)
    stream.response.close()
    # Its next keep-alive finds the page gone, and the request ends.
    await asyncio.sleep(0.5)
    entries = (
        await (await client.get("/api/diagnostics/log", params={"q": "/api/events"})).json()
    )["entries"]
    assert entries and all(e["level"] == "debug" for e in entries), entries
