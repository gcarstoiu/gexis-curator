# SPDX-License-Identifier: GPL-3.0-or-later
"""Names, players and ID3 version changed while something is under way, or while thousands of
albums wait (the review of release candidate 31): one run writes by one scheme, the pages go
on answering, and nothing is written by the names from before."""

import asyncio
import shutil
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient

from gexis_curator import players, proposals
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.players import PLAYERS_KEY
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"
PASSWORD = "a fairly long test passphrase"
NEW = "%albumartist%/%album% (%year%)/%track% - %title%"


async def never_breached(_password: str) -> bool:
    return False


async def opened(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "music",))
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    if (await client.post("/api/login", json={"password": PASSWORD})).status != 200:
        await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    return client


async def with_albums(aiohttp_client: ClientMaker, tmp_path: Path, real: int = 2) -> Client:
    """A library of a few albums."""
    for n in range(real):
        folder = tmp_path / "music" / f"Album {n}"
        folder.mkdir(parents=True)
        shutil.copyfile(SILENCE, folder / "01.mp3")
    (tmp_path / "config").mkdir()
    client = await opened(aiohttp_client, tmp_path)
    body = {"folder": str(tmp_path / "music"), "mode": "inplace", "players": ["lyrion"]}
    assert (await client.post("/api/libraries", json={**body, "load": "load"})).status == 201
    await idle(client)
    return client


async def idle(client: Client) -> None:
    for _ in range(600):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def waits(client: Client, folder: str, state: str = "sure", files: int = 1) -> int:
    """An album in Identify, sure of its release, with the names the default gives."""
    kept = client.app[MATCH_KEY].proposals
    changes = [
        {
            "file": f"{n:02d}.mp3",
            "tags": [{"field": "title", "from": "", "to": f"Song {n}"}],
            "path": {"from": f"{folder}/{n:02d}.mp3", "to": f"Orla/2001 - {folder}/{n:02d} x.mp3"},
            "names": {
                "title": f"Song {n}",
                "albumartist": "Orla",
                "album": folder,
                "year": 2001,
                "track": n,
            },
        }
        for n in range(1, files + 1)
    ]
    kept.keep(1, folder, state, [], {"release": "r1", "changes": changes, "cover": None}, {}, None)
    found = kept.find(1, folder)
    assert found is not None
    return int(found["id"])


def goes_to(client: Client, proposal: int) -> str:
    found = client.app[MATCH_KEY].proposals.get(proposal)
    assert found is not None
    return str(found["chosen"]["changes"][0]["path"]["to"])


CHANGES: list[tuple[str, dict[str, Any]]] = [
    ("libraries/1/template", {"template": NEW}),
    ("libraries/1/players", {"players": ["plex"], "favour": None}),
    ("libraries/1/id3", {"id3": "2.3"}),
    ("profiles/1/template", {"template": NEW}),
    ("profiles/1/players", {"players": ["plex"], "favour": None}),
    ("profiles/1/id3", {"id3": "2.3"}),
]


@pytest.mark.parametrize(("path", "body"), CHANGES, ids=[c[0] for c in CHANGES])
async def test_what_names_or_writes_files_is_waited_for(
    aiohttp_client: ClientMaker, tmp_path: Path, path: str, body: dict[str, Any]
) -> None:
    """Only the library's own queue was looked at: a Rename on its own gave 41 albums the old
    names and 253 the new."""
    client = await with_albums(aiohttp_client, tmp_path)
    jobs = client.app[JOBS_KEY]
    # No queue is worked on here.
    running: dict[str, Any] = client.app[SCHEDULER_KEY].running
    find = {"library": 1, "find": "rename", "what": ["rename"]}
    for queue, kind, params in (
        ("1:rename", "apply", find),
        ("1:copy", "apply", {"library": 1, "what": ["copy"], "place": "copy"}),
        ("1:you", "edit", {"library": 1, "typed": True}),
        ("1", "match", {"library": 1}),
    ):
        running[queue] = None
        job = jobs.add(queue, kind, ["Album 0"], params)
        jobs.set_state(job, "running")
        refused = await client.post(f"/api/{path}", json=body)
        said = await refused.json()
        assert (refused.status, said["error"]) == (409, "busy"), (queue, said)
        name = (jobs.get(job) or {})["name"]
        assert name["what"] in said["message"], said  # which job to wait for
        jobs.set_state(job, "finished")
    # Paused with part of its albums done, it still would write the rest by them.
    job = jobs.add("1:rename", "apply", ["Album 0", "Album 1"], find)
    jobs.set_state(job, "running")
    jobs.unit_finished(job, 0, "done", {"state": "applied"})
    jobs.set_state(job, "paused")
    said = await (await client.post(f"/api/{path}", json=body)).json()
    assert "is paused in Jobs" in said["message"]
    jobs.set_state(job, "cancelled")
    # A sound analysis takes days, and a health check writes nothing.
    for queue, kind, params in (
        ("1:sound", "apply", {"library": 1, "find": "sound", "what": ["sound"]}),
        ("1:health", "health", {"library": 1}),
    ):
        running[queue] = None
        jobs.set_state(jobs.add(queue, kind, ["Album 0"], params), "running")
    assert (await client.post(f"/api/{path}", json=body)).status == 200
    running.clear()


async def test_the_pages_answer_while_albums_get_their_new_names(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Changing the names worked out every waiting album on the thread that answers the pages:
    9 to 16 seconds for 2,000."""
    monkeypatch.setattr(players, "SOON", 0.05)
    client = await with_albums(aiohttp_client, tmp_path)
    ids = [waits(client, f"Waits {n}", files=10) for n in range(400)]
    late = [0.0]

    async def heart() -> None:
        while True:
            began = time.monotonic()
            await asyncio.sleep(0.01)
            late[0] = max(late[0], time.monotonic() - began - 0.01)

    beat = asyncio.create_task(heart())
    await asyncio.sleep(0.05)
    late[0] = 0.0
    changed = await client.post("/api/libraries/1/template", json={"template": NEW})
    assert changed.status == 200
    assert client.app[PLAYERS_KEY].reworking == {1: 1}  # answered before it was done
    # Asked for meanwhile, an album isn't written by the names from before.
    used = await client.post(f"/api/proposals/{ids[-1]}/use", json={})
    assert used.status == 202, await used.text()
    task = client.app[PLAYERS_KEY].task
    assert task is not None
    await asyncio.wait({task})
    beat.cancel()
    assert late[0] < 0.5, late
    assert task.result() == 400
    assert {goes_to(client, i) for i in ids[:3]} == {
        f"Orla/Waits {n} (2001)/01 - Song 1.mp3" for n in range(3)
    }
    assert goes_to(client, ids[-1]) == "Orla/Waits 399 (2001)/01 - Song 1.mp3"


async def test_a_restart_carries_on_giving_albums_their_new_names(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(players, "SOON", 0.05)
    monkeypatch.setattr(players, "STEP", 5)
    real = proposals.Proposals.reshape

    def slowly(self: proposals.Proposals, *args: Any, **kwargs: Any) -> int:
        time.sleep(0.1)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(proposals.Proposals, "reshape", slowly)
    client = await with_albums(aiohttp_client, tmp_path)
    ids = [waits(client, f"Waits {n:02d}") for n in range(50)]
    assert (await client.post("/api/libraries/1/template", json={"template": NEW})).status == 200
    await asyncio.sleep(0.2)
    await client.close()
    monkeypatch.setattr(proposals.Proposals, "reshape", real)
    again = await opened(aiohttp_client, tmp_path)
    for _ in range(200):
        if not again.app[PLAYERS_KEY].reworking:
            break
        await asyncio.sleep(0.02)
    assert all("(2001)" in goes_to(again, i) for i in ids)
