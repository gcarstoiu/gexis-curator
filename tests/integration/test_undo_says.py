# SPDX-License-Identifier: GPL-3.0-or-later
"""What an Undo says it did is what it did (F13): the entries of a refresh for an artist's files
that went with its last album no longer stand, and a press on one is refused."""

import time
from pathlib import Path

import pytest
import test_one_undo as undone
from loose_for_tests import Away, ClientMaker, idle
from test_one_undo import ALBUMS, copied, one, with_artist_files
from test_undo import UNDONE, Curator, snapshot, song

from gexis_curator.artists import (
    ARTISTS_KEY,
    REFRESHED,
    refresh_stands,
    refresh_undone,
    refresh_undone_all,
)

JOB = 77


@pytest.fixture
def curator(aiohttp_client: ClientMaker, tmp_path: Path) -> Curator:
    return Curator(aiohttp_client, tmp_path)


def refreshed(away: Away, folder: str = "Artist 3") -> None:
    """The artist's record as a refresh leaves it: a picture it brought, and what was before."""
    service = away.client.app[ARTISTS_KEY]
    found = service.artists.one(away.home, "m-" + folder)
    assert found is not None
    detail = {**found["detail"], "picture": {"staged": "x.jpg"}}
    before = {k: v for k, v in found["detail"].items() if k != "written"}
    detail[REFRESHED] = {
        str(JOB): {
            "at": time.time(),
            "state": "written",
            "detail": before,
            "topics": ["picture"],
            "to": {"picture": "x.jpg"},
            "held": [],
            "given": False,
            "folder": folder,
            "albums": [],
        }
    }
    service.artists.set(found["id"], "written", detail)


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_a_refresh_of_files_that_went_with_the_last_album_no_longer_stands(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away, _ = await copied(aiohttp_client, tmp_path, mode)
    with_artist_files(away)
    refreshed(away)
    service = away.client.app[ARTISTS_KEY]
    mbid = "m-Artist 3"
    assert refresh_stands(service, away.home, mbid, JOB, "picture")
    assert (await one(away, ALBUMS["B"]))[0] == 202
    assert "Artist 3" not in undone.folders(away)
    assert not refresh_stands(service, away.home, mbid, JOB, "picture")
    # So a press on it is refused, not answered with a job that has nothing to do.
    assert refresh_undone(service, away.home, mbid, JOB, ["picture"]) is None
    assert refresh_undone_all(service, away.home, [(mbid, JOB, ["picture"])]) == []
    assert not (away.new / "Artist 3").exists()


# ── A file that can't get its old name back ───────────────────────────────────────


async def test_a_file_whose_old_name_is_taken_is_said_partly_undone_and_stays_listed(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The Undo of a Rename names the file and why, and the Rename stays in the album's Changes
    to be undone once the name is free."""
    from test_rename import album, library, names, rename, tree
    from test_unread import posted, said

    def build(old: Path) -> None:
        album(old / "Band/2001 - One File", "rel-o", album="One File", n=1)
        (old / "Band/2001 - One File/01 Song 1.mp3").rename(old / "Band/2001 - One File/wrong.mp3")

    client, old = await library(aiohttp_client, tmp_path, build)
    job = await rename(client, "Band/2001 - One File")
    assert "Band/2001 - One File/01 Song 1.mp3" in names(old)
    # Another file has the old name by now.
    (old / "Band/2001 - One File/wrong.mp3").write_bytes(b"another file")
    here = tree(old)
    status, out = await posted(client, f"/api/jobs/{job['id']}/undo", {})
    assert status == 202, out
    await idle(client)
    [unit] = (await said(client, f"/api/jobs/{out['job']['id']}/units"))["units"]
    assert unit["result"]["state"] == "partly undone"
    [why] = unit["result"]["left"]
    assert "01 Song 1.mp3" in why and "another file has its old name" in why
    assert tree(old) == here
    listed = await said(client, "/api/libraries/1/album/changes?folder=Band/2001 - One File")
    assert [c["job"] for c in listed["changes"]] == [job["id"]]
    # Once the name is free, the same Undo puts it back.
    (old / "Band/2001 - One File/wrong.mp3").unlink()
    status, out = await posted(client, f"/api/jobs/{job['id']}/undo", {})
    assert status == 202, out
    await idle(client)
    assert "Band/2001 - One File/wrong.mp3" in names(old)


# ── A copy deleted as a duplicate ─────────────────────────────────────────────────


async def test_a_copy_deleted_as_a_duplicate_says_so_when_its_copy_job_is_undone(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Not "deleted or moved since", which is what is said of a copy the user took away by
    hand: the curator deleted it, in Duplicates, and says so, with when, and which stays."""
    import shutil

    away, _ = await copied(aiohttp_client, tmp_path, "copy")
    shutil.copytree(away.new / ALBUMS["A"], away.new / "Mine" / "Another of it")
    got = await away.client.post(f"/api/libraries/{away.home}/scan", json={})
    assert got.status == 202
    await idle(away.client)
    item = {"folder": ALBUMS["A"], "keep": "Mine/Another of it", "move": False}
    path = f"/api/libraries/{away.home}/duplicates"
    planned = await (await away.client.post(f"{path}/plan", json={"items": [item]})).json()
    item["mark"] = planned["items"][0]["mark"]
    got = await away.client.post(f"{path}/delete", json={"items": [item], "confirmed": True})
    assert got.status == 202, await got.json()
    await idle(away.client)
    assert not (away.new / ALBUMS["A"]).exists()
    [mixed] = await undone.changes_of(away, away.source, "Many")
    body = {"folder": mixed["folder"]}
    got = await away.client.post(f"/api/jobs/{mixed['job']}/undo", json=body)
    out = await got.json()
    await idle(away.client)
    units = (await (await away.client.get(f"/api/jobs/{out['job']['id']}/units")).json())["units"]
    [unit] = units
    [said] = unit["result"]["said"]
    assert said.startswith(f"{ALBUMS['A']} was deleted as a copy of Mine/Another of it on ")
    assert said.endswith("so there was nothing of it to put back. Mine/Another of it stays.")
    assert "deleted or moved since" not in said
    assert unit["result"]["left"] == []
    assert (away.new / "Mine/Another of it").is_dir()


# ── An Undo of a whole run where some albums were written to since ────────────────


async def test_a_folder_taken_apart_goes_back_but_for_the_album_written_to_since(
    curator: Curator,
) -> None:
    """The Rename of a folder with two albums, one edited since: the other goes back, the edited
    one stays and is named with what is to be undone first, and once that is undone, so does it."""
    for name in ("a1", "a2", "b1", "b2"):
        song(curator.music / "Mixed" / f"{name}.mp3", name, "Old")
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    use = await curator.use("Mixed")
    rename = await curator.write(1, "Mixed", rename=True)
    ayr, bute = "Band/2001 - Ayr", "Band/2001 - Bute"
    edit = await curator.write(1, bute, album={"genre": "Folk"})
    status, answer = await curator.asked(f"/api/jobs/{rename}/undo", {"folder": "Mixed"})
    assert status == 202, answer
    assert answer["later"] == 1 and [s["folder"] for s in answer["stays"]] == [bute]
    assert "edits" in answer["stays"][0]["why"] and "Undo those first" in answer["stays"][0]["why"]
    await curator.idle()
    now = snapshot(curator.music)
    assert sorted({p.split("/")[0] for p in now}) == ["Band", "Mixed"]
    assert {p for p in now if p.startswith("Mixed/")} == {"Mixed/a1.mp3", "Mixed/a2.mp3"}
    assert not any(p.startswith(ayr) for p in now) and any(p.startswith(bute) for p in now)
    for job in (edit, rename, use):
        assert set(map(str, (await curator.undo(job)).values())) == {str(UNDONE)}
    assert snapshot(curator.music) == before


async def test_a_run_goes_back_but_for_the_albums_written_to_since_and_each_is_named(
    curator: Curator,
) -> None:
    for name in ("Tide", "Ebb"):
        for n in (1, 2):
            song(curator.music / name / f"{n}.mp3", f"{name}{n}", name, n)
    await curator.up()
    await curator.add()
    before = snapshot(curator.music)
    use = await curator.use("Tide", "Ebb")
    rename = await curator.write(1, "Tide", rename=True)
    status, answer = await curator.asked(f"/api/jobs/{use}/undo", {})
    assert status == 202, answer
    assert answer["later"] == 1
    [stay] = answer["stays"]
    assert stay["folder"] == "Tide"
    assert "new names were written to it. Undo those first" in stay["why"], stay
    await curator.idle()
    assert curator.came(answer["job"]["id"]) == {"Ebb": UNDONE}
    assert await curator.undo(rename) == {"Tide": UNDONE}
    assert await curator.undo(use) == {"Tide": UNDONE}
    assert snapshot(curator.music) == before


async def test_a_bulk_edit_undone_says_which_files_keep_the_later_value(
    curator: Curator,
) -> None:
    """The same genre written to two albums, one of them given another since: put back, the
    first is as it was, and of the second it is said that its genre is the later one's."""
    from mediafile import MediaFile

    for name in ("Tide", "Ebb"):
        for n in (1, 2):
            song(curator.music / name / f"{n}.mp3", f"{name}{n}", name, n, genre="Rock")
    await curator.up()
    await curator.add()
    bulk = await curator.write(1, "Tide", "Ebb", album={"genre": "Folk"})
    await curator.write(1, "Tide", album={"genre": "Jazz"})
    status, answer = await curator.asked(f"/api/jobs/{bulk}/undo", {})
    assert status == 202, answer
    await curator.idle()
    came = curator.came(answer["job"]["id"])
    assert came["Ebb"] == UNDONE
    assert (came["Tide"]["state"], came["Tide"]["left"]) == ("undone", [])
    [why] = came["Tide"]["said"]
    assert "keep a tag value that a later change gave them" in why or "keeps a tag" in why
    genres = {n: MediaFile(str(curator.music / n / "1.mp3")).genre for n in ("Tide", "Ebb")}
    assert genres == {"Tide": "Jazz", "Ebb": "Rock"}
    # Undone, the later change has the earlier value back.
    [later] = [c for c in await curator.changes(1, "Tide") if c["what"] == "edit"]
    assert (await curator.undo(later["job"]))["Tide"] == UNDONE
    assert MediaFile(str(curator.music / "Tide" / "1.mp3")).genre == "Rock"
