# SPDX-License-Identifier: GPL-3.0-or-later
"""Every album that can go into the library leaves Identify: one whose tags ask for several
folders, a folder of several albums that name their releases, and another copy of a release the
library has. 34 of George's stayed with no way out but one by one, or none (29 December 2026)."""

from pathlib import Path

import pytest
from mediafile import MediaFile
from test_beside import album, folders, snapshot
from test_unread import ClientMaker, posted, rows, said, service

from gexis_curator.library import SERVICE_KEY


def tagged(path: Path, **tags: object) -> None:
    media = MediaFile(str(path))
    for field, value in tags.items():
        setattr(media, field, value)
    media.save()


def shelves(root: Path) -> dict[str, list[str]]:
    return {f: sorted(p.name for p in (root / f).iterdir()) for f in folders(root)}


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_a_folder_of_known_albums_goes_as_several(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "Band", "rel-1")
    album(tmp_path / "other", "rel-2")
    for n, path in enumerate(sorted((tmp_path / "other").iterdir()), 1):
        tagged(path, album="Ebb", year=2004, title=f"Wave {n}")
        path.rename(old / "Band" / f"ebb {n}.mp3")
    # One song of a third release goes with the album most of the folder is.
    album(tmp_path / "third", "rel-1")
    [first, _] = sorted((tmp_path / "third").iterdir())
    tagged(first, title="Extra", track=3, mb_albumid="rel-3", year=2009)
    first.rename(old / "Band" / "extra.mp3")
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path, mode)
    assert (await rows(client))["Band"]["goes"] == mode
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    assert shelves(new) == {
        "Band/2001 - Tide": ["01 Song 1.mp3", "02 Song 2.mp3", "03 Extra.mp3"],
        "Band/2004 - Ebb": ["01 Wave 1.mp3", "02 Wave 2.mp3"],
    }
    assert not [r for r in (await rows(client)).values() if r["goes"] or r["stuck"]]
    jobs = client.app[SERVICE_KEY].jobs
    [job] = [j["id"] for j in jobs.all() if j["kind"] == "apply"]
    assert (await posted(client, f"/api/jobs/{job}/undo", {}))[0] == 202
    assert snapshot(old) == before and not folders(new)


async def test_an_album_whose_tracks_name_several_years_gets_one_folder(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "1", "rel-1")
    album(tmp_path / "more", "rel-1")
    [third, _] = sorted((tmp_path / "more").iterdir())
    tagged(third, title="Song 3", track=3, year=1999)
    third.rename(old / "1" / "03.mp3")
    client = await service(aiohttp_client, tmp_path, "copy")
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    names = ["01 Song 1.mp3", "02 Song 2.mp3", "03 Song 3.mp3"]
    assert shelves(new) == {"Band/2001 - Tide": names}
    assert not (await rows(client))["1"]["stuck"]


async def test_a_copy_of_what_the_library_has_isnt_to_do(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """24 copies were asked for again and again, and refused each time. One that sounds better
    than what is there, or has more of the album, still waits for the user."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "1", "rel-1")
    album(old / "2 the same", "rel-1")
    album(old / "3 better", "rel-1", kind="flac")
    album(old / "4 more", "rel-1")
    album(tmp_path / "more", "rel-1")
    [third, _] = sorted((tmp_path / "more").iterdir())
    tagged(third, title="Song 3", track=3)
    third.rename(old / "4 more" / "03 Song 3.mp3")
    album(old / "5 other", "rel-5", edition="live")
    client = await service(aiohttp_client, tmp_path, "copy")
    assert (await posted(client, "/api/libraries/1/move", {"folders": ["1"]}))[0] == 202
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    found = await rows(client)
    assert {f: r["stays"] for f, r in found.items() if r["stuck"]} == {
        "2 the same": True,
        "3 better": False,
        "4 more": False,
    }
    assert folders(new) == ["Band/2001 - Tide", "Band/2001 - Tide (live)"]
    # The others can be left together, and listed again.
    both = ["3 better", "4 more"]
    asked = {"folder": both[0], "folders": both, "hint": "stay", "on": True}
    assert (await posted(client, "/api/libraries/1/hints", asked))[0] == 200
    assert all(r["stays"] for r in (await rows(client)).values() if r["stuck"])
    [source] = (await said(client, "/api/libraries/2/sources"))["sources"]
    assert source["identify"] == 0 and source["ready"] == 0
    assert (await posted(client, "/api/libraries/1/hints", {**asked, "on": False}))[0] == 200
    assert [f for f, r in (await rows(client)).items() if r["stuck"] and not r["stays"]] == both
    wrong = {**asked, "folders": ["3 better", "nowhere"]}
    assert (await posted(client, "/api/libraries/1/hints", wrong))[0] == 422
