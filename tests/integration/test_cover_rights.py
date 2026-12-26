# SPDX-License-Identifier: GPL-3.0-or-later
"""A cover put back by Undo can be read by those who could read it before; and those put back
before that was so are put right once, at the first start (review of release candidate 31)."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import stat
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_unread import Client, ClientMaker, album, service

from gexis_curator import cover_rights
from gexis_curator.app import create_app
from gexis_curator.config import Config
from gexis_curator.library import SERVICE_KEY
from gexis_curator.settings import Settings


@pytest.fixture(autouse=True)
def _as_the_service() -> Iterator[None]:
    was = os.umask(0o077)
    yield
    os.umask(was)


def _conn(client: Client) -> sqlite3.Connection:
    return client.app[SERVICE_KEY].libraries.conn


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def library(root: Path) -> Path:
    for n in ("One", "Two", "Three", "Four"):
        album(root / n, n, None)
        for path in (root / n, *(root / n).iterdir()):
            os.chmod(path, 0o775 if path.is_dir() else 0o664)
        (root / n / "cover.jpg").write_bytes(b"cover")
    (root / "Two" / "cover.jpg").chmod(0o640)
    for path in (root / "Three").glob("*.mp3"):
        path.chmod(0o600)  # as closed as its cover: nothing to put right
    (root / "Four" / "cover.jpg").rename(root / "Four" / "folder.jpg")
    # An album of disc folders has its cover above them.
    for disc in ("CD1", "CD2"):
        album(root / "Discs" / disc, "Discs", None)
    for path in (root / "Discs").rglob("*"):
        path.chmod(0o775 if path.is_dir() else 0o664)
    (root / "Discs").chmod(0o775)
    (root / "Discs" / "Cover.png").write_bytes(b"not one of the curator's")
    (root / "Discs" / "cover.png").write_bytes(b"cover")
    return root


async def settled(settings: Settings) -> None:
    for _ in range(200):
        if settings.get(cover_rights.KEY) == []:
            return
        await asyncio.sleep(0.02)
    raise TimeoutError(settings.get(cover_rights.KEY))


async def test_covers_undone_before_are_put_right_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old = library(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path, "inplace")
    settings = Settings(_conn(client))
    # A library added since the first start has none to put right.
    await settled(settings)
    assert mode(old / "One" / "cover.jpg") == 0o600
    # As at the first start of this version, with its disk away: at the next one then.
    settings.conn.execute("DELETE FROM settings WHERE key = ?", (cover_rights.KEY,))
    await client.close()
    away = tmp_path / "away"
    old.rename(away)
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "share",))
    client = await aiohttp_client(create_app(config))
    await asyncio.sleep(0.3)
    assert Settings(_conn(client)).get(cover_rights.KEY) == [1]
    await client.close()
    away.rename(old)
    client = await aiohttp_client(create_app(config))
    await settled(Settings(_conn(client)))
    assert mode(old / "One" / "cover.jpg") == 0o664
    assert mode(old / "Discs" / "cover.png") == 0o664
    assert mode(old / "Two" / "cover.jpg") == 0o640
    assert mode(old / "Three" / "cover.jpg") == 0o600
    assert mode(old / "Four" / "folder.jpg") == 0o600
    # Once: what the user closes from here on stays closed.
    (old / "One" / "cover.jpg").chmod(0o600)
    await client.close()
    client = await aiohttp_client(create_app(config))
    await asyncio.sleep(0.3)
    assert mode(old / "One" / "cover.jpg") == 0o600
