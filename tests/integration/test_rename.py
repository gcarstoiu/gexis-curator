# SPDX-License-Identifier: GPL-3.0-or-later
"""Rename, album by album as people keep them (the review of release candidate 31): a second
version inside the album's folder, an album twice in one, tracks loose in the artist's folder,
the artist's own files, discs with scans each, lists that name the tracks. Each time everything
is there after it, byte for byte, and as it was after Undo; and Library counts no album more."""

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from mediafile import MediaFile
from test_unread import SILENCE, ClientMaker, idle, posted, said, service

RENAME = {"album": {}, "rename": True}


def song(path: Path, title: str, track: int, album: str = "Tide", **more: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SILENCE / f"silence{path.suffix}", path)
    media = MediaFile(str(path))
    named = {"title": title, "track": track, "album": album, "artist": "Band", "year": 2001}
    for field, value in {**named, "albumartist": "Band", **more}.items():
        setattr(media, field, value)
    media.save()


def album(folder: Path, release: str | None, kind: str = "mp3", n: int = 2, **more: Any) -> None:
    for i in range(1, n + 1):
        song(folder / f"{i:02d} Song {i}.{kind}", f"Song {i}", i, mb_albumid=release, **more)


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def names(root: Path) -> list[str]:
    return sorted(tree(root))


Lib = tuple[Any, Path]


async def library(aiohttp_client: ClientMaker, tmp_path: Path, build: Callable[[Path], Any]) -> Lib:
    old = tmp_path / "share" / "old"
    build(old)
    return await service(aiohttp_client, tmp_path, "inplace"), old


async def rename(client: Any, *folders: str) -> dict[str, Any]:
    """The job, once it has ended."""
    asked = {"folders": list(folders), **RENAME}
    status, out = await posted(client, "/api/libraries/1/edit", asked)
    assert status == 202, out
    return dict(out["job"])


async def undone(client: Any, job: dict[str, Any], folder: str | None = None) -> None:
    body = {"folder": folder} if folder is not None else {}
    status, out = await posted(client, f"/api/jobs/{job['id']}/undo", body)
    assert status == 202, out
    units = (await said(client, f"/api/jobs/{out['job']['id']}/units"))["units"]
    assert {u["result"]["state"] for u in units} == {"undone"}, units


# ── A second version inside the album's folder ─────────────────────────────────────────


@pytest.mark.parametrize("release", ["rel-1", "rel-2", None])
@pytest.mark.parametrize("both", [False, True])
async def test_a_second_version_inside_gets_a_folder_beside_it(
    aiohttp_client: ClientMaker, tmp_path: Path, release: str | None, both: bool
) -> None:
    def build(old: Path) -> None:
        album(old / "Band/2001 - Tide", "rel-1", "flac")
        album(old / "Band/2001 - Tide/MP3", release)
        (old / "Band/2001 - Tide/MP3/rip.log").write_text("of the MP3s")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    inner = "Band/2001 - Tide/MP3"
    # Asked for first, it doesn't get the album's own folder either.
    job = await rename(client, inner, *(["Band/2001 - Tide"] if both else []))
    assert names(old) == [
        "Band/2001 - Tide (MP3)/01 Song 1.mp3",
        "Band/2001 - Tide (MP3)/02 Song 2.mp3",
        "Band/2001 - Tide (MP3)/rip.log",
        "Band/2001 - Tide/01 Song 1.flac",
        "Band/2001 - Tide/02 Song 2.flac",
    ]
    await undone(client, job)
    assert tree(old) == before


async def test_a_version_inside_an_album_that_is_renamed_too(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        album(old / "tide rip", "rel-1", "flac")
        album(old / "tide rip/vinyl", "rel-1", "flac")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, "tide rip/vinyl", "tide rip")
    assert {Path(n).parent.name for n in names(old)} == {"2001 - Tide", "2001 - Tide (2)"}
    await undone(client, job)
    assert tree(old) == before


@pytest.mark.parametrize("tagged", [True, False])
async def test_a_disc_inside_still_joins_its_album(
    aiohttp_client: ClientMaker, tmp_path: Path, tagged: bool
) -> None:
    def build(old: Path) -> None:
        one: dict[str, Any] = {"disc": 1, "disctotal": 2} if tagged else {}
        two: dict[str, Any] = {"disc": 2, "disctotal": 2} if tagged else {}
        album(old / "Band/2001 - Tide", "rel-1", **one)
        for i in (1, 2):
            path = old / f"Band/2001 - Tide/CD2/0{i} Other {i}.mp3"
            song(path, f"Other {i}", i, mb_albumid="rel-1", **two)

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, "Band/2001 - Tide/CD2")
    assert {Path(n).parent.as_posix() for n in names(old)} == {"Band/2001 - Tide"}
    await undone(client, job)
    assert tree(old) == before
    await idle(client)
