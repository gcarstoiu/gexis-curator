# SPDX-License-Identifier: GPL-3.0-or-later
"""Albums whose names are longer than a disk takes: cut, and still told apart. Cut a second
time as they were written, the number that told two of them apart was lost, and both went into
one folder (found as the fixes after release candidate 31 were looked over)."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from mediafile import MediaFile
from test_every_action import PASSWORD, SILENCE, ClientMaker, Curator, make_world, opened
from world_for_tests import ident

from gexis_curator.app import JOBS_KEY
from gexis_curator.writing import NAME_MAX, in_bytes

WORDS = "Complete Recordings of the Harbour Street Chamber Orchestra Live from the Old Rooms "
LONG = (WORDS * 4)[:250].rstrip()


def album(
    folder: Path, release: str, title: str, songs: list[tuple[str, int]], **tags: Any
) -> None:
    folder.mkdir(parents=True)
    for n, (song, track) in enumerate(songs, 1):
        path = folder / f"{n:02d} {release}.mp3"
        shutil.copyfile(SILENCE / "silence.mp3", path)
        media = MediaFile(str(path))
        media.title, media.track, media.album, media.year = song, track, title, 2001
        media.artist = media.albumartist = "Orla"
        media.mb_albumid, media.mb_releasegroupid = ident(release), ident(f"{release} g")
        media.mb_albumartistid, media.mb_trackid = ident("Orla"), ident(f"{release}{n}")
        media.update(tags)
        media.save()


async def renamed(curator: Curator) -> list[dict[str, Any]]:
    """What a Rename of every album came to."""
    folders = [a["folder"] for a in (await curator.ask("albums"))["albums"]]
    job = await curator.start("rename", folders)
    await curator.idle()
    results = curator.client.app[JOBS_KEY].results(job)
    assert all(r["state"] == "done" for r in results), results
    return [r["result"] for r in results]


def places(root: Path) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path in root.rglob("*.mp3"):
        found.setdefault(str(path.parent.relative_to(root)), set()).add(
            str(MediaFile(str(path)).mb_albumid)
        )
    return found


@pytest.mark.parametrize(
    "second",
    [
        (LONG + " two", {}),  # differs only beyond what is kept of a name
        (LONG[:218], {"albumdisambig": "limited anniversary edition"}),
    ],
)
async def test_two_albums_with_long_names_keep_a_folder_each(
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    second: tuple[str, dict[str, Any]],
) -> None:
    title, tags = second
    first = LONG + " one" if not tags else title
    root = tmp_path / "music" / "new"
    album(root / "in" / "a", "r1", first, [("One", 1), ("Two", 2)])
    album(root / "in" / "b", "r2", title, [("Three", 1), ("Four", 2)], **tags)
    make_world(tmp_path / "world")
    monkeypatch.setenv("CURATOR_TEST_WORLD", str(tmp_path / "world"))
    (tmp_path / "config").mkdir()
    curator = await opened(aiohttp_client, tmp_path, 1)
    await curator.ask("/api/setup", {"password": PASSWORD, "again": PASSWORD})
    body = {"folder": str(root), "mode": "inplace", "players": ["lyrion"], "load": "load"}
    await curator.ask("/api/libraries", body)
    await curator.idle()

    assert [r["state"] for r in await renamed(curator)] == ["applied", "applied"]
    now = places(root)
    assert sorted(map(sorted, now.values())) == sorted([[ident("r1")], [ident("r2")]])
    names = [*root.rglob("*")]
    assert max(in_bytes(p.name) for p in names) <= NAME_MAX and len(now) == 2
    # And they are right then: another Rename finds nothing to do.
    assert not any(r["state"] == "applied" for r in await renamed(curator))
    assert places(root) == now
