# SPDX-License-Identifier: GPL-3.0-or-later
"""A new library's last step (rc.21 findings): loaded and identified, or just loaded, by the
service alone, with no browser asking for the next step."""

import asyncio
import hashlib
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
Setup = tuple[Client, Path]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"


PASSWORD = "a fairly long test passphrase"


async def never_breached(_password: str) -> bool:
    return False


def made(root: Path) -> web.Application:
    config = Config(8484, root / "config", root / "no-ui", folders=(root,))
    kinds = {**jobs.KINDS, "match": "kinds_for_tests:fake_match"}
    return create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=kinds)


@pytest.fixture
async def setup(aiohttp_client: ClientMaker, tmp_path: Path) -> Setup:
    music = tmp_path / "music"
    # Named's files name their release already; the others are to be identified.
    for album, release in (("Sure", None), ("Hard", None), ("Named", "rel-1")):
        (music / album).mkdir(parents=True)
        shutil.copyfile(SILENCE, music / album / "01.mp3")
        media = MediaFile(str(music / album / "01.mp3"))
        media.title, media.album, media.mb_albumid = "tmp", album, release
        media.save()
    (tmp_path / "config").mkdir()
    client = await aiohttp_client(made(tmp_path))
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    return client, music


async def add(client: Client, music: Path, **more: object) -> Any:
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    return await client.post("/api/libraries", json={**body, **more})


async def idle(client: Client) -> None:
    for _ in range(600):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def ran(client: Client) -> list[tuple[str, str]]:
    """Every job, oldest first: its kind and its name."""
    return [
        (j["kind"], f"{j['name']['act']} {j['name']['what']}")
        for j in reversed(client.app[JOBS_KEY].all())
    ]


def held(music: Path) -> dict[str, str]:
    return {
        str(p.relative_to(music)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(music.rglob("*"))
        if p.is_file()
    }


async def test_load_and_identify_carry_on_by_themselves_and_write_nothing(setup: Setup) -> None:
    client, music = setup
    before = held(music)
    added = await add(client, music, load="identify")
    assert added.status == 201
    answer = await added.json()
    assert answer["job"]["name"] == {"act": "Load", "what": "3 folders"}
    assert answer["identifies"] is True and answer["library"]["id"] == 1
    # Nothing else is asked of the service from here on.
    await idle(client)
    assert ran(client) == [
        ("scan", "Load 3 folders"),
        ("report", "Write the health report"),
        ("match", "Identify 2 folders"),
    ]
    queue = client.app[JOBS_KEY]
    [match, _report, scan] = queue.all()
    assert match["params"]["group"] == scan["id"]
    assert sorted(u["subject"] for u in queue.results(match["id"])) == ["Hard", "Sure"]
    rows = (await (await client.get("/api/libraries/1/matches")).json())["rows"]
    # What names its release stays in Library; the sure one waits for Use.
    assert {r["folder"]: (r["state"], r["place"]) for r in rows} == {
        "Sure": ("sure", "identify"),
        "Hard": ("review", "identify"),
        "Named": ("new", "library"),
    }
    assert held(music) == before
    # A check started later is only a check.
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert [kind for kind, _ in ran(client)].count("match") == 1


async def test_identifying_follows_a_load_that_a_restart_interrupted(
    aiohttp_client: ClientMaker, setup: Setup
) -> None:
    """The service stopped as the load began: the next start finishes it, and identifies."""
    client, music = setup
    assert (await add(client, music, load="identify")).status == 201
    assert client.app[JOBS_KEY].all()[-1]["state"] != "finished"
    await client.close()
    client = await aiohttp_client(made(music.parent))
    await idle(client)
    assert [name for kind, name in ran(client) if kind == "match"] == ["Identify 2 folders"]


async def test_just_load_reads_and_stops_there(setup: Setup) -> None:
    client, music = setup
    answer = await (await add(client, music, load="load")).json()
    assert answer["identifies"] is False
    await idle(client)
    assert ran(client) == [("scan", "Load 3 folders"), ("report", "Write the health report")]


async def test_without_musicbrainz_it_loads_and_says_nothing_is_identified(setup: Setup) -> None:
    client, music = setup
    switched = await client.post("/api/plugins/musicbrainz/switch", json={"on": False})
    assert switched.status == 200, await switched.text()
    answer = await (await add(client, music, load="identify")).json()
    assert answer["identifies"] is False
    await idle(client)
    assert [kind for kind, _ in ran(client)] == ["scan", "report"]


async def test_what_follows_is_one_of_the_two(setup: Setup) -> None:
    client, music = setup
    assert (await add(client, music, load="everything")).status == 422
    assert (await (await client.get("/api/libraries")).json()) == {"libraries": []}
    # As first start adds one: nothing is read until it is asked for.
    added = await add(client, music)
    assert added.status == 201 and (await added.json())["job"] is None
    assert ran(client) == []
