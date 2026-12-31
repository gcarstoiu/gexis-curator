# SPDX-License-Identifier: GPL-3.0-or-later
"""Where an ordinary album is written: never into a folder that holds another
album's music, never over anything, and all of it can be undone. With the real workers, on
made-up music."""

import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from mediafile import MediaFile
from test_unread import SILENCE, Client, ClientMaker, idle, never_breached, posted, rows

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.config import Config

MATCH = "written_for_tests:by_tags"
PICK = "written_for_tests:pick_by_release"


def album(
    folder: Path,
    release: str | None,
    title: str = "Tide",
    kind: str = "mp3",
    edition: str = "",
    tracks: int = 2,
    prefix: str = "",
    named: bool = False,
    numbers: Sequence[int] = (),
) -> None:
    """Music of a folder, whose release is in the files (named) or only in their comment, as
    where it hasn't been identified."""
    folder.mkdir(parents=True)
    for n in numbers or range(1, tracks + 1):
        path = folder / f"{n:02d} {prefix}Song {n}.{kind}"
        shutil.copyfile(SILENCE / f"silence.{kind}", path)
        media = MediaFile(str(path))
        media.title, media.album, media.artist = f"Song {n}", title, "Band"
        media.albumartist, media.year, media.track = "Band", 2001, n
        if named:
            media.mb_albumid, media.albumdisambig = release, edition
        else:
            media.comments = f"{release}|{edition}"
        media.save()


async def service(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str = "copy", **more: Any
) -> Client:
    (tmp_path / "config").mkdir()
    (tmp_path / "share" / "new").mkdir(exist_ok=True)
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "share",))
    kinds = {**jobs.KINDS, "match": MATCH, "pick": PICK}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=kinds)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {
        "folder": str(tmp_path / "share" / "old"),
        "mode": mode,
        "copy_to": str(tmp_path / "share" / "new") if mode != "inplace" else None,
        "players": ["lyrion"],
        "name": "Music",
        "load": "identify",
        **more,
    }
    response = await client.post("/api/libraries", json=body)
    assert response.status == 201, await response.text()
    await idle(client)
    return client


def tree(root: Path) -> dict[str, list[str]]:
    """Each folder with music, with the music in it."""
    out: dict[str, list[str]] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix in (".mp3", ".flac"):
            out.setdefault(p.parent.relative_to(root).as_posix(), []).append(p.name)
    return out


def releases(folder: Path) -> set[str]:
    return {str(MediaFile(str(p)).mb_albumid) for p in folder.iterdir() if p.suffix == ".mp3"}


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


async def use(client: Client, *folders: str) -> tuple[int, dict[str, Any]]:
    found = await rows(client)
    ids = [found[f]["proposal"] for f in folders]
    return await posted(client, "/api/libraries/1/use", {"proposals": ids})


async def test_a_copy_by_use_never_goes_into_another_albums_folder(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """20 files became 40 in one folder: Use in copy mode skipped decision 0108's rule."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(new / "Band" / "2001 - Tide", "rel-1", prefix="Older ", named=True)
    album(old / "Other", "rel-2", edition="deluxe edition")
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path)
    status, out = await use(client, "Other")
    assert status == 202, out
    there = tree(new)
    assert sorted(there) == ["Band/2001 - Tide", "Band/2001 - Tide (deluxe edition)"]
    assert all(len(files) == 2 for files in there.values())
    assert releases(new / "Band" / "2001 - Tide") == {"rel-1"}
    assert releases(new / "Band" / "2001 - Tide (deluxe edition)") == {"rel-2"}
    assert snapshot(old) == before


async def test_two_albums_used_at_once_for_one_folder_never_share_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Two units writing albums of one name at once: whichever comes second sees the first."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "A", "rel-1")
    album(old / "B flac", "rel-2", kind="flac", edition="deluxe edition")
    album(old / "C", "rel-3", edition="remaster")
    client = await service(aiohttp_client, tmp_path)
    assert (await use(client, "A", "B flac", "C"))[0] == 202
    there = tree(new)
    assert len(there) == 3 and all(len(files) == 2 for files in there.values()), there
    assert {k.split("/")[0] for k in there} == {"Band"}
    for folder in there:
        assert len({p.suffix for p in (new / folder).iterdir()}) == 1
        assert len({MediaFile(str(p)).mb_albumid for p in (new / folder).iterdir()}) == 1


async def test_the_same_release_stays_and_goes_beside_when_asked(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(new / "Band" / "2001 - Tide", "rel-1", prefix="Older ", named=True)
    album(old / "Same", "rel-1", kind="flac")
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path)
    # Asked for alone, it is refused when it is written; asked for among others, it is left out.
    found = (await rows(client))["Same"]
    assert found["in_library"] == "Band/2001 - Tide"
    await posted(client, f"/api/proposals/{found['proposal']}/use", {})
    row = (await rows(client))["Same"]
    assert row["stuck"]["code"] == "there" and row["stuck"]["at"] == "Band/2001 - Tide"
    assert row["stuck"]["why"].startswith("The same release is already in the library, in Band/")
    assert list(tree(new)) == ["Band/2001 - Tide"] and len(tree(new)["Band/2001 - Tide"]) == 2
    body = {"proposals": [row["proposal"]], "beside": True}
    assert (await posted(client, "/api/libraries/1/use", body))[0] == 202
    assert sorted(tree(new)) == ["Band/2001 - Tide", "Band/2001 - Tide (FLAC)"]
    assert snapshot(old) == before
