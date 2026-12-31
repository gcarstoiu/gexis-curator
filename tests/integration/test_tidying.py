# SPDX-License-Identifier: GPL-3.0-or-later
"""What is no longer used is cleared from the data folder, and never what was just chosen."""

import asyncio
import os
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from test_artists import BAND, SPREAD, client, drawn, idle, uploaded

from gexis_curator import covers, tidying
from gexis_curator.artists import ARTISTS_KEY, keep_picture
from gexis_curator.covers import COVERS_KEY

__all__ = ["client"]


async def test_replaced_pictures_go_once_they_are_a_day_old(
    client: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept, service = tmp_path / "config" / "artists", client.app[ARTISTS_KEY]
    for shade in (10, 20, 30):
        await uploaded(client, BAND, drawn(shade))
    await uploaded(client, SPREAD, drawn(40))
    assert len(list(kept.iterdir())) == 4
    # All of them young: one may be chosen a moment ago, and still to be written.
    keep_picture(kept, b"chosen, and never used")
    await tidying.once(client.app)
    assert len(list(kept.iterdir())) == 5
    monkeypatch.setattr(tidying, "YOUNG", -60.0)
    await tidying.once(client.app)
    used = {service.artists.all(1)[m]["detail"]["picture"]["staged"] for m in (BAND, SPREAD)}
    left = {p.name: p.read_bytes() for p in kept.iterdir()}
    # With those each run of the artist's replaced, which putting it back needs.
    assert used < set(left)
    assert set(left.values()) == {drawn(shade) for shade in (10, 20, 30, 40)}
    # Put back, what was chosen by hand is no one's any more.
    await client.post("/api/libraries/1/artists/put-back", json={})
    await idle(client)
    await tidying.once(client.app)
    assert [p.read_bytes() for p in kept.iterdir()] == [drawn(40)]


def test_one_chosen_again_is_young_again(tmp_path: Path) -> None:
    name = keep_picture(tmp_path, b"made up")
    os.utime(tmp_path / name, (1, 1))
    before = (tmp_path / name).stat()
    assert keep_picture(tmp_path, b"made up") == name
    after = (tmp_path / name).stat()
    assert after.st_mtime > before.st_mtime and after.st_ctime >= before.st_ctime


async def test_small_covers_of_former_folders_go(
    client: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    music = tmp_path / "music"
    for folder in ("Band/2001 - One", "Band/2003 - Two"):
        (music / folder / "cover.jpg").write_bytes(drawn(50))
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)

    async def small(folder: str) -> int:
        where = {"folder": folder, "size": "small"}
        return int((await client.get("/api/libraries/1/album/cover", params=where)).status)

    assert await small("Band/2001 - One") == await small("Band/2003 - Two") == 200
    (music / "Band" / "2001 - One").rename(music / "Band" / "One")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert await small("Band/One") == 200
    there, one = tmp_path / "config" / "covers", client.app[COVERS_KEY]
    assert len(list(there.iterdir())) == 3
    await tidying.once(client.app)
    assert len(list(there.iterdir())) == 3
    monkeypatch.setattr(covers, "YOUNG", -60.0)
    await tidying.once(client.app)
    assert {p.name for p in there.iterdir()} == set(one._known().values())
    assert len(list(there.iterdir())) == 2


async def test_it_runs_soon_after_the_start_and_ends_with_the_service(tmp_path: Path) -> None:
    ran: list[int] = []

    async def once(_app: Any) -> None:
        ran.append(1)
        await asyncio.sleep(0.05)
        ran.append(2)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(tidying, "once", once)
        life = tidying.daily(0.0)(web.Application())
        await anext(life)
        while not ran:
            await asyncio.sleep(0.01)
        with pytest.raises(StopAsyncIteration):
            await anext(life)
    assert ran == [1, 2]


async def test_a_stop_doesnt_wait_for_a_disk_that_doesnt_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    go, asked = threading.Event(), threading.Event()

    def stuck() -> None:
        asked.set()
        go.wait(30)

    async def once(_app: Any) -> None:
        await asyncio.to_thread(stuck)

    monkeypatch.setattr(tidying, "once", once)
    monkeypatch.setattr(tidying, "PATIENT", 0.1)
    life = tidying.daily(0.0)(web.Application())
    await anext(life)
    while not asked.is_set():
        await asyncio.sleep(0.01)
    began = time.monotonic()
    with pytest.raises(StopAsyncIteration):
        await anext(life)
    assert time.monotonic() - began < 5
    go.set()
