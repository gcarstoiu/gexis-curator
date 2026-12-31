# SPDX-License-Identifier: GPL-3.0-or-later
"""Duplicates over a real service: one file that can't be read takes the whole page, and a
service that starts before its share is mounted takes a copy for deleted."""

import asyncio
import json
import os
import shutil
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient

sys.path.append(str(Path(__file__).parents[1] / "integration"))
from copies_for_tests import make

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.duplicates import (
    DUPLICATES_KEY,
    DuplicateService,
    _proves_gone,
    again,
    recover,
)
from gexis_curator.library import SERVICE_KEY

Client = TestClient[web.Request, web.Application]
PASSWORD = "a fairly long test passphrase"
FLAC, MP3 = "Kite Season/2012 - Paper Lanterns", "Kite Season/Paper Lanterns [MP3]"
OTHER, OTHER2 = "Tin Roof/Harbour Lights", "Tin Roof/Harbour Lights [MP3]"


async def _never(_password: str) -> bool:
    return False


@pytest.fixture
async def client(
    aiohttp_client: Callable[..., Awaitable[Client]], tmp_path: Path
) -> AsyncIterator[Client]:
    music = tmp_path / "music"
    make(music / FLAC, "rel-a", cover=600)
    make(music / MP3, "rel-a", kind="mp3", cover=300)
    make(music / OTHER, "rel-b", album="Harbour Lights")
    make(music / OTHER2, "rel-b", kind="mp3", album="Harbour Lights")
    for folder in (FLAC, MP3):
        (music / folder / "booklet.pdf").write_bytes(b"the same booklet")
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    made = await aiohttp_client(create_app(config, cost=Scrypt(n=2**10), breach_check=_never))
    await made.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    assert (await made.post("/api/libraries", json={**body, "load": "load"})).status == 201
    for _ in range(1200):
        if not made.app[JOBS_KEY].runnable():
            break
        await asyncio.sleep(0.05)
    yield made


async def test_one_file_that_cant_be_read_doesnt_take_the_page(
    client: Client, tmp_path: Path
) -> None:
    """Two copies with the same booklet, one of which only another user may read (a scan saved
    as root, mode 600)."""
    booklet = tmp_path / "music" / MP3 / "booklet.pdf"
    os.chmod(booklet, 0)
    answer = await client.get("/api/libraries/1/duplicates", params={"detail": "1"})
    os.chmod(booklet, 0o644)
    assert answer.status == 200, await answer.text()
    assert len((await answer.json())["releases"]) == 2


async def test_a_share_that_isnt_mounted_yet_is_no_deleted_copy(
    client: Client, tmp_path: Path
) -> None:
    """A delete was cancelled, and the service stopped while it was on a copy, after its first
    file. It starts again as the machine does, before the share is there."""
    music, service = tmp_path / "music", client.app[DUPLICATES_KEY]
    library = client.app[SERVICE_KEY].libraries.found(1)
    assert library is not None
    plan, _ = service.plan(library, MP3, FLAC, False)
    job = service.jobs.add("1", "delete-copies", [MP3], {"library": 1, "albums": 1})
    service.deletions.add(job, 1, [plan])
    row = service.deletions.find(job, MP3)
    assert row is not None
    service.deletions.note({"row": row["id"], "phase": "deleting"})
    service.jobs.set_state(job, "cancelled")
    (music / MP3 / "booklet.pdf").unlink()  # as far as it got

    music.rename(tmp_path / "away")
    music.mkdir()  # the mount point alone
    recover(service)
    music.rmdir()
    (tmp_path / "away").rename(music)

    said = service.deletions.of(job)[0]["result"]
    there = [p.name for p in (music / MP3).iterdir() if p.suffix == ".mp3"]
    assert len(there) == 3
    assert said["state"] != "deleted", json.dumps(said)
    assert MP3 in client.app[SERVICE_KEY].libraries.folders(1)


async def test_a_file_that_cant_be_read_is_never_deleted_with_its_copy(
    client: Client, tmp_path: Path
) -> None:
    """Only this copy's booklet can't be read, so it isn't known to be in the copy kept: the
    plan is refused in words, and a worker that finds it unreadable after the plan deletes
    nothing."""
    from gexis_curator.deleting import Refused, _Copy

    service = client.app[DUPLICATES_KEY]
    library = client.app[SERVICE_KEY].libraries.found(1)
    assert library is not None
    booklet = tmp_path / "music" / MP3 / "booklet.pdf"
    plan, _ = service.plan(library, MP3, FLAC, True)
    assert "booklet.pdf" in plan["readable"]
    os.chmod(booklet, 0)
    try:
        with pytest.raises(Refused, match=r"booklet\.pdf can’t be read"):
            service.plan(library, MP3, FLAC, True)
        with pytest.raises(Refused, match=r"booklet\.pdf can’t be read"):
            service.plan(library, MP3, FLAC, False)
        worker = _Copy({"plan": plan, "root": str(tmp_path / "music"), "row": 1}, None)  # type: ignore[arg-type]
        try:
            with pytest.raises(Refused, match="nothing was deleted"):
                worker.look()
        finally:
            worker.close()
    finally:
        os.chmod(booklet, 0o644)
    assert booklet.exists()


def _service_for(client: Client) -> tuple[DuplicateService, dict[str, Any]]:
    library = client.app[SERVICE_KEY].libraries.found(1)
    assert library is not None
    return client.app[DUPLICATES_KEY], library


async def test_one_folder_gone_since_the_last_check_doesnt_make_a_delete_unknown(
    client: Client, tmp_path: Path
) -> None:
    """Proven where the library's folder is there and half of a sample of the others are; not
    where none is."""
    service, library = _service_for(client)
    plan, _ = service.plan(library, MP3, FLAC, False)
    music = tmp_path / "music"
    assert _proves_gone(service, library, plan)
    shutil.move(music / OTHER, tmp_path / "x1")  # one of four
    assert _proves_gone(service, library, plan)
    for folder in (FLAC, OTHER2):
        shutil.move(music / folder, tmp_path / f"x{len(folder)}")
    assert not _proves_gone(service, library, plan)


async def test_a_delete_not_known_is_looked_at_again_after_the_next_check(
    client: Client, tmp_path: Path
) -> None:
    """The share isn't there when the delete is told; its rows aren't pending or in the way,
    and once the library is back and checked, it is told as it is."""
    service, library = _service_for(client)
    music = tmp_path / "music"
    plan, _ = service.plan(library, MP3, FLAC, False)
    job = service.jobs.add("1", "delete-copies", [MP3], {"library": 1, "albums": 1})
    service.deletions.add(job, 1, [plan])
    row = service.deletions.find(job, MP3)
    assert row is not None
    service.deletions.note({"row": row["id"], "phase": "deleting"})
    service.jobs.set_state(job, "cancelled")
    shutil.rmtree(music / MP3)
    music.rename(tmp_path / "away")
    music.mkdir()
    recover(service)
    assert service.deletions.of(job)[0]["result"]["state"] == "interrupted"
    assert service.deletions.waiting(1) == {}
    music.rmdir()
    (tmp_path / "away").rename(music)
    again(service, "1")
    assert service.deletions.of(job)[0]["result"]["state"] == "deleted"
    assert MP3 not in client.app[SERVICE_KEY].libraries.folders(1)


def test_the_only_album_of_a_library_is_proven_gone_by_its_parent_folder(tmp_path: Path) -> None:
    """Nothing of the index to hold: the folder the copy was in being there shows the library
    is; a bare folder on the same disk shows nothing."""
    from types import SimpleNamespace

    service = SimpleNamespace(libraries=SimpleNamespace(folders=lambda _n: ["Band/Tide"]))
    library = {"id": 1, "folder": str(tmp_path)}
    plan = {"folder": "Band/Tide"}
    (tmp_path / ".mark").write_bytes(b"")
    assert not _proves_gone(service, library, plan)  # type: ignore[arg-type]
    (tmp_path / "Band").mkdir()
    assert _proves_gone(service, library, plan)  # type: ignore[arg-type]
