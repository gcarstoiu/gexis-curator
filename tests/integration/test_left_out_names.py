# SPDX-License-Identifier: GPL-3.0-or-later
"""Names a check goes by: one written in an old character set is left out and told of, and its
album isn't moved without it; recycle bins and snapshots are left out and counted; and artists
and albums that begin with a dot are read, and written, as any other."""

import os
from pathlib import Path
from typing import Any

import pytest
from test_unread import Client, ClientMaker, album, posted, said, service

from gexis_curator.library import SERVICE_KEY


async def outside(client: Client) -> dict[str, list[tuple[str, str]]]:
    report = (await said(client, "/api/libraries/1/report"))["report"]
    return {o["section"]: [(f["name"], f["why"]) for f in o["found"]] for o in report["outside"]}


async def folders(client: Client) -> list[str]:
    return [a["folder"] for a in (await said(client, "/api/libraries/1/albums"))["albums"]]


async def test_a_name_no_one_can_read_is_left_out_and_told_of(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """One such folder kept every check going for ever, and nothing new was taken in."""
    old = tmp_path / "share" / "old"
    album(old / "Band" / "Tide", "Tide", "rel-1")
    album(old / "Band" / "Ebb", "Ebb", "rel-2")
    album(old / os.fsdecode(b"W\xe4ve") / "Album", "Album", "rel-3")
    (old / "Band" / "Ebb" / os.fsdecode(b"03 Caf\xe9.mp3")).write_bytes(b"x")
    client = await service(aiohttp_client, tmp_path, "inplace")
    assert await folders(client) == ["Band/Ebb", "Band/Tide"]
    assert [j["state"] for j in client.app[SERVICE_KEY].jobs.all()] == ["finished"] * 2
    assert await outside(client) == {
        "illegible": [
            ("Band/Ebb/03 Caf�.mp3", "Rename this one"),
            ("W�ve/", "Rename this one"),
        ]
    }
    # Renamed, it is read, and told of no more.
    (old / os.fsdecode(b"W\xe4ve")).rename(old / "Wäve")
    (old / "Band" / "Ebb" / os.fsdecode(b"03 Caf\xe9.mp3")).unlink()
    await posted(client, "/api/libraries/1/scan", {})
    assert await folders(client) == ["Band/Ebb", "Band/Tide", "Wäve/Album"]
    assert await outside(client) == {}


@pytest.mark.parametrize("mode", ["inplace", "move", "copy"])
async def test_an_album_isnt_moved_without_its_booklet(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    tide = tmp_path / "share" / "old" / "Band" / "Tide"
    album(tide, "Tide", "rel-1")
    (tide / "scans").mkdir()
    (tide / "scans" / os.fsdecode(b"r\xfcckseite.jpg")).write_bytes(b"a picture")
    before = {p: p.read_bytes() for p in tide.rglob("*") if p.is_file()}
    client = await service(aiohttp_client, tmp_path, mode)
    if mode == "inplace":
        body: dict[str, Any] = {"folders": ["Band/Tide"], "album": {}, "rename": True}
        await posted(client, "/api/libraries/1/edit", body)
    else:
        await posted(client, "/api/libraries/1/move", {"folders": ["Band/Tide"]})
    jobs = client.app[SERVICE_KEY].jobs
    [job] = [j for j in jobs.all() if j["kind"] == "apply"]
    [came] = jobs.results(job["id"])
    assert (came["result"]["state"], came["result"]["reason"]) == (
        "not applied",
        "The name of “scans/r�ckseite.jpg” in its folder is in an old character set and can’t be "
        "read. Rename it first.",
    )
    assert {p: p.read_bytes() for p in tide.rglob("*") if p.is_file()} == before
    assert not list((tmp_path / "share" / "new").rglob("*.mp3"))


async def test_bins_and_snapshots_are_left_out_and_counted(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old = tmp_path / "share" / "old"
    album(old / "Band" / "Tide", "Tide", "rel-1")
    client = await service(aiohttp_client, tmp_path, "inplace")
    # Loaded by an earlier version: gone from the library now, and touched no more.
    album(old / "#recycle" / "Band" / "Gone", "Gone", "rel-2")
    album(old / "#snapshot" / "2026-12-01" / "Band" / "Tide", "Tide", "rel-1")
    libraries = client.app[SERVICE_KEY].libraries
    rows = [{**r, "wrong": None, "read_v": 6} for r in libraries.rows(1, ["Band/Tide"])]
    libraries.keep(1, "#recycle/Band/Gone", rows)
    await posted(client, "/api/libraries/1/scan", {})
    assert await folders(client) == ["Band/Tide"]
    assert await outside(client) == {
        "bins": [("#recycle", "a recycle bin"), ("#snapshot", "snapshots")]
    }
    report = (await said(client, "/api/libraries/1/report"))["report"]
    assert report["outside"][0]["about"] == "2 folders were left out: recycle bins and snapshots."


async def test_an_artist_that_begins_with_a_dot(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old = tmp_path / "share" / "old"
    album(old / ".38 Made Up" / "Songs", "Songs", "rel-1")
    first = old / ".38 Made Up" / "Songs" / "01 Song 1.mp3"
    first.rename(first.with_name(".Prelude.mp3"))
    client = await service(aiohttp_client, tmp_path, "inplace")
    assert await folders(client) == [".38 Made Up/Songs"]
    # Every action takes all its tracks, the one whose own name begins so too.
    edit = {"folders": [".38 Made Up/Songs"], "album": {"genre": "Folk"}, "write": True}
    assert (await posted(client, "/api/libraries/1/edit", edit))[0] == 202
    files = (await said(client, "/api/libraries/1/album?folder=.38 Made Up/Songs"))["files"]
    assert {f["name"]: f["tags"].get("genre") for f in files} == {
        ".Prelude.mp3": "Folk",
        "02 Song 2.mp3": "Folk",
    }
    rename = {"folders": [".38 Made Up/Songs"], "album": {}, "rename": True}
    assert (await posted(client, "/api/libraries/1/edit", rename))[0] == 202
    [now] = await folders(client)
    there = sorted(p.name for p in (old / now).iterdir())
    assert len(there) == 2 and not (old / ".38 Made Up").exists()
