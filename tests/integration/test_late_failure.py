# SPDX-License-Identifier: GPL-3.0-or-later
"""An album is written, and then the disk fails as it is read again: it counts as written, and
the check that follows tells the library what it has now (review of release candidate 31)."""

from pathlib import Path
from typing import Any

import pytest
from test_beside import album, folders, snapshot
from test_unread import ClientMaker, posted, said, service

from gexis_curator import jobs
from gexis_curator.library import SERVICE_KEY
from gexis_curator.proposals import MATCH_KEY


async def test_an_album_written_before_the_disk_failed_is_written(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(jobs.KINDS, "apply", "kinds_for_tests:late_apply")
    old = tmp_path / "share" / "old"
    album(old / "Tide on MP3", "rel-1")
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path, "inplace")
    libraries, proposals = client.app[SERVICE_KEY].libraries, client.app[MATCH_KEY].proposals
    asked: dict[str, Any] = {"folders": ["Tide on MP3"], "album": {}, "rename": True}
    status, out = await posted(client, "/api/libraries/1/edit", asked)
    assert status == 202
    came = await said(client, f"/api/jobs/{out['job']['id']}/came")
    assert (came["written"], came["failed"], came["owners"]) == (1, 0, 1)
    assert folders(old) == ["Band/2001 - Tide"]
    # The check that followed has read it: the library knows its files, and it isn't taken for
    # an album that changed since.
    assert libraries.folders(1) == ["Band/2001 - Tide"]
    rows = libraries.rows(1, ["Band/2001 - Tide"])
    assert [r["name"] for r in rows] == ["01 Song 1.mp3", "02 Song 2.mp3"]
    assert all(r["size"] and r["length"] for r in rows)
    found = proposals.find(1, "Band/2001 - Tide")
    assert found is None or found["detail"].get("seen") is None
    assert (await posted(client, f"/api/jobs/{out['job']['id']}/undo", {}))[0] == 202
    assert snapshot(old) == before
