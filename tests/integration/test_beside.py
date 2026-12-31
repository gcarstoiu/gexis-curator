# SPDX-License-Identifier: GPL-3.0-or-later
"""An album whose folder's name another album has (decision 0108): another edition goes into
a folder beside it by itself, the same release only as asked, and Rename never puts two
albums into one folder."""

import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from mediafile import MediaFile
from test_unread import SILENCE, ClientMaker, idle, posted, rows, said, service

from gexis_curator.library import SERVICE_KEY


def album(
    folder: Path,
    release: str | None,
    kind: str = "mp3",
    edition: str = "",
    numbers: Sequence[int] = (1, 2),
) -> None:
    folder.mkdir(parents=True)
    for n in numbers:
        path = folder / f"{n:02d} Song {n}.{kind}"
        shutil.copyfile(SILENCE / f"silence.{kind}", path)
        media = MediaFile(str(path))
        media.title, media.album, media.artist = f"Song {n}", "Tide", "Band"
        media.albumartist, media.year, media.track = "Band", 2001, n
        media.mb_albumid, media.albumdisambig = release, edition
        media.save()


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def folders(root: Path) -> list[str]:
    return sorted({str(p.parent.relative_to(root)) for p in root.rglob("*.*") if p.is_file()})


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_another_edition_goes_beside_and_the_same_release_when_asked(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "1", "rel-1")
    album(old / "2 deluxe", "rel-2", edition="deluxe edition")
    album(old / "3 flac", "rel-3", kind="flac")
    album(old / "4 mp3", "rel-4")
    album(old / "5 again", "rel-1")
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path, mode)
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    there = ["Tide", "Tide (deluxe edition)", "Tide (FLAC)", "Tide (2)"]
    assert folders(new) == sorted(f"Band/2001 - {name}" for name in there)
    # The same release stays, and says where the other is.
    row = (await rows(client))["5 again"]
    assert row["stuck"]["code"] == "there" and row["stuck"]["at"] == "Band/2001 - Tide"
    assert row["stuck"]["why"].startswith("The same release is already in the library, in Band/")
    assert row["stuck"]["there"] == {"files": 2, "formats": ["MP3"]}
    # What the sheet goes by, to say which would go beside and which would stay.
    plan = await said(client, "/api/libraries/1/move")
    assert plan["there"]["Band/2001 - Tide"] == "rel-1"
    # As good a copy is there, so nothing is left to do about this one, and it goes only as asked.
    assert row["stays"] and plan["ready"] == plan["stayed"] == []
    asked = {"folders": ["5 again"], "beside": True}
    status, out = await posted(client, "/api/libraries/1/move", asked)
    assert status == 202
    assert folders(new) == sorted([*(f"Band/2001 - {n}" for n in there), "Band/2001 - Tide (3)"])
    if mode == "copy":
        assert snapshot(old) == before
        return
    jobs = client.app[SERVICE_KEY].jobs
    for job in sorted((j["id"] for j in jobs.all() if j["kind"] == "apply"), reverse=True):
        assert (await posted(client, f"/api/jobs/{job}/undo", {}))[0] == 202
    assert out["albums"] == 1 and snapshot(old) == before


async def test_kept_apart_the_same_release_goes_beside_by_itself(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """With Keep them apart, the second copy comes along without being asked about (0108)."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "1", "rel-1", kind="flac")
    album(old / "2 again", "rel-1")
    client = await service(aiohttp_client, tmp_path, "copy")
    held = [lib["profile"] for lib in (await said(client, "/api/libraries"))["libraries"]]
    [profile] = [p["id"] for p in held if p]
    path = f"/api/matching?profile={profile}"
    assert (await posted(client, path, {"same": "apart"}))[1]["same"] == "apart"
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    assert folders(new) == ["Band/2001 - Tide", "Band/2001 - Tide (MP3)"]


async def test_rename_never_puts_two_albums_into_one_folder(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """An MP3 edition renamed into the FLAC one's folder ended up in between its files."""
    old = tmp_path / "share" / "old"
    album(old / "Band" / "2001 - Tide", "rel-1", kind="flac")
    album(old / "Band" / "Tide on MP3", "rel-2")
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path, "inplace")
    asked: dict[str, Any] = {"folders": ["Band/Tide on MP3"], "album": {}, "rename": True}
    status, out = await posted(client, "/api/libraries/1/edit", asked)
    assert status == 202
    assert folders(old) == ["Band/2001 - Tide", "Band/2001 - Tide (MP3)"]
    # Asked again, it has its name.
    asked["folders"] = ["Band/2001 - Tide (MP3)"]
    _, again = await posted(client, "/api/libraries/1/edit", asked)
    came = await said(client, f"/api/jobs/{again['job']['id']}/came")
    assert (came["written"], came["without"]) == (0, 1)
    assert (await posted(client, f"/api/jobs/{out['job']['id']}/undo", {}))[0] == 202
    await idle(client)
    assert snapshot(old) == before
