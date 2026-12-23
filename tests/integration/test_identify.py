# SPDX-License-Identifier: GPL-3.0-or-later
"""Identify and Library apart (decision 0079), over HTTP, with stand-ins for the matching
units: where each album is shown, Use writing a release's tags only and Put back, a pick
used at once, an album edited by hand and added to Library, and what the preview holds."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered
from audio_for_tests import make
from mediafile import MediaFile

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.apply import APPLY_KEY
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
KINDS = {"match": "kinds_for_tests:fake_match", "pick": "kinds_for_tests:fake_pick"}


async def never_breached(_password: str) -> bool:
    return False


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    music = tmp_path / "music"
    for album in ("Sure", "Hard", "Busy", "Loose"):
        make(music / album / "01.mp3", title="tmp", album=album)
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=KINDS)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return client


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def rows(client: Client) -> dict[str, dict[str, Any]]:
    listed = await (await client.get("/api/libraries/1/matches")).json()
    return {r["folder"]: r for r in listed["rows"]}


async def albums(client: Client) -> dict[str, dict[str, Any]]:
    listed = await (await client.get("/api/libraries/1/albums")).json()
    return {a["folder"]: a for a in listed["albums"]}


async def counted(client: Client) -> int:
    response = await client.get("/api/libraries/1/proposals?counts=1")
    return int((await response.json())["identify"])


def proposal(client: Client, folder: str) -> dict[str, Any]:
    found = client.app[MATCH_KEY].proposals.find(1, folder)
    assert found is not None, folder
    return found


async def test_every_album_starts_in_identify_until_its_release_is_used(
    client: Client, tmp_path: Path
) -> None:
    assert {f: r["place"] for f, r in (await rows(client)).items()} == dict.fromkeys(
        ("Busy", "Hard", "Loose", "Sure"), "identify"
    )
    assert await counted(client) == 4
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    sure = proposal(client, "Sure")
    assert sure["state"] == "sure"
    # A release the match chose would move the album; Use writes its tags only.
    chosen = {
        **sure["chosen"],
        "changes": [
            {**c, "path": {"from": "Sure/01.mp3", "to": "A/2009 - Sure/01 Star.mp3"}}
            for c in sure["chosen"]["changes"]
        ],
    }
    client.app[MATCH_KEY].proposals.keep(1, "Sure", "sure", sure["candidates"], chosen, {}, None)
    response = await client.post(f"/api/proposals/{sure['id']}/use", json={})
    job = (await answered(response))["job"]
    # Beside a long match, on the queue picks take: the user waits for it.
    assert (response.status, job["library"], job["params"]["tags_only"]) == (202, "1:you", True)
    await idle(client)
    music = tmp_path / "music"
    assert MediaFile(str(music / "Sure" / "01.mp3")).title == "Star"
    assert not (music / "A").exists()
    written = proposal(client, "Sure")
    assert (written["state"], written["detail"]["tags_only"]) == ("applied", True)
    assert (await rows(client))["Sure"]["place"] == "library"
    assert (await albums(client))["Sure"]["place"] == "library"
    assert await counted(client) == 3
    # Put back: its tags as they were, and the album in Identify again.
    assert (await client.post(f"/api/jobs/{job['id']}/undo", json={})).status == 202
    await idle(client)
    assert MediaFile(str(music / "Sure" / "01.mp3")).title == "tmp"
    assert proposal(client, "Sure")["state"] == "sure"
    assert (await rows(client))["Sure"]["place"] == "identify"


async def test_an_undone_action_leaves_nothing_waiting(client: Client, tmp_path: Path) -> None:
    """Decision 0082: after an Undo, the album is as it was before the action found
    anything; what it found doesn't wait to be written again."""
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    sure = proposal(client, "Sure")
    used = await answered(await client.post(f"/api/proposals/{sure['id']}/use", json={}))
    await idle(client)
    written = proposal(client, "Sure")
    assert (written["state"], written["detail"]["tags_only"]) == ("applied", True)
    # An action finds a change, waiting to be written; written, then undone.
    body = {"folders": ["Sure"], "album": {"genre": "Rock"}}
    assert (await client.post("/api/libraries/1/edit", json=body)).status == 202
    await idle(client)
    assert proposal(client, "Sure")["state"] == "edited"
    response = await client.post("/api/libraries/1/apply", json={"proposals": [sure["id"]]})
    job = (await answered(response))["job"]
    await idle(client)
    music = tmp_path / "music"
    assert MediaFile(str(music / "Sure" / "01.mp3")).genre == "Rock"
    assert proposal(client, "Sure")["state"] == "applied"
    assert (await client.post(f"/api/jobs/{job['id']}/undo", json={})).status == 202
    await idle(client)
    assert MediaFile(str(music / "Sure" / "01.mp3")).genre != "Rock"
    back = proposal(client, "Sure")
    # As after Use: in Library, Use's release, its names and the rest still Library's.
    assert (back["state"], back["chosen"], back["detail"]["tags_only"]) == (
        "applied",
        written["chosen"],
        True,
    )
    assert "before_edit" not in back["detail"]
    assert (await rows(client))["Sure"]["place"] == "library"
    listed = await (await client.get("/api/libraries/1/proposals")).json()
    assert [p["folder"] for p in listed["proposals"] if p["state"] == "edited"] == []
    # Use itself undone: in Identify again, sure of its release, as before Use.
    assert (await client.post(f"/api/jobs/{used['job']['id']}/undo", json={})).status == 202
    await idle(client)
    assert proposal(client, "Sure")["state"] == "sure"


async def test_an_edit_by_hand_undone_leaves_the_folder_as_it_was(
    client: Client, tmp_path: Path
) -> None:
    """Decision 0082: a folder never identified, edited by hand and written, then undone,
    has no proposal again: nothing of the edit waits."""
    body = {"folders": ["Loose"], "album": {"album": "Rehearsal 3"}, "write": True}
    assert (await client.post("/api/libraries/1/edit", json=body)).status == 202
    await idle(client)
    assert proposal(client, "Loose")["state"] == "applied"
    [write] = [j["id"] for j in client.app[JOBS_KEY].all() if j["kind"] == "apply"]
    assert (await client.post(f"/api/jobs/{write}/undo", json={})).status == 202
    await idle(client)
    assert MediaFile(str(tmp_path / "music" / "Loose" / "01.mp3")).album == "Loose"
    assert client.app[MATCH_KEY].proposals.find(1, "Loose") is None
    assert (await rows(client))["Loose"]["place"] == "identify"


async def test_another_release_is_looked_up_then_written(client: Client, tmp_path: Path) -> None:
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    hard = proposal(client, "Hard")
    assert hard["state"] == "review"
    response = await client.post(f"/api/proposals/{hard['id']}/use", json={"release": "hard-b"})
    assert (await answered(response))["proposal"]["state"] == "working"
    await idle(client)
    found = proposal(client, "Hard")
    assert (found["state"], found["chosen"]["release"]) == ("applied", "hard-b")
    assert MediaFile(str(tmp_path / "music" / "Hard" / "01.mp3")).title == "Star"
    bad = await client.post(f"/api/proposals/{hard['id']}/use", json={"release": "not a link"})
    assert bad.status == 409  # in Library now


async def test_several_albums_use_their_releases_together(client: Client) -> None:
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    ids = [p["id"] for p in client.app[MATCH_KEY].proposals.all(1)]
    response = await client.post("/api/libraries/1/use", json={"proposals": ids})
    data = await answered(response)
    # The sure albums only: the others have no release to use.
    assert (response.status, data["albums"]) == (202, 2)
    await idle(client)
    assert proposal(client, "Sure")["state"] == "applied"
    assert proposal(client, "Loose")["state"] == "applied"
    assert proposal(client, "Hard")["state"] == "review"
    again = await client.post("/api/libraries/1/use", json={"proposals": ids})
    assert (again.status, (await answered(again))["error"]) == (409, "nothing")


async def test_an_album_edited_by_hand_waits_until_it_is_added(
    client: Client, tmp_path: Path
) -> None:
    body = {
        "folders": ["Loose"],
        "album": {"album": "Rehearsal 3", "albumartist": "Example Trio", "year": 2024},
        "write": True,
    }
    response = await client.post("/api/libraries/1/edit", json=body)
    assert response.status == 202
    await idle(client)
    loose = tmp_path / "music" / "Loose"
    # Written at once, and never renamed: names are Rename's, in Library.
    assert MediaFile(str(loose / "01.mp3")).album == "Rehearsal 3"
    found = proposal(client, "Loose")
    assert found["state"] == "applied"
    row = (await rows(client))["Loose"]
    assert (row["place"], row["hand"]) == ("identify", True)
    response = await client.post(f"/api/proposals/{found['id']}/add", json={})
    assert response.status == 200
    assert (await rows(client))["Loose"]["place"] == "library"
    assert (await client.post(f"/api/proposals/{found['id']}/add", json={})).status == 409


async def test_the_preview_holds_what_library_found(client: Client) -> None:
    """A sure album waits for Use in Identify, never in the preview (decision 0079)."""
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    sure = proposal(client, "Sure")
    assert (await client.post("/api/libraries/1/apply", json={})).status == 409
    assert (await client.post(f"/api/proposals/{sure['id']}/apply", json={})).status == 409


async def test_an_edit_written_at_once_waits_for_what_the_preview_holds(client: Client) -> None:
    """A Library album with changes waiting in the preview isn't edited and written at once
    over them: the user applies or removes them first."""
    service = client.app[MATCH_KEY]
    chosen: dict[str, Any] = {
        "release": "rel",
        "changes": [{"file": "01.mp3", "tags": [], "path": None}],
        "cover": None,
    }
    before = {"state": "applied", "chosen": chosen}
    service.proposals.keep(1, "Sure", "edited", [], chosen, {"pre_edit": before}, None)
    body = {"folders": ["Sure"], "album": {"genre": "Rock"}, "write": True}
    response = await client.post("/api/libraries/1/edit", json=body)
    assert (response.status, (await answered(response))["error"]) == (409, "preview")


async def test_use_waits_only_behind_a_job_holding_the_album(client: Client) -> None:
    service = client.app[APPLY_KEY]
    library = service.libraries.get(1)
    assert library is not None
    jobs = client.app[JOBS_KEY]
    assert service.write_queue(library, ["Sure"]) == "1:you"
    # Held, as paused jobs: still waiting on the library's queue, never run here.
    match = jobs.add("1", "match", ["Sure"], {"library": 1})
    jobs.set_state(match, "paused")
    assert service.write_queue(library, ["Sure"]) == "1"
    assert service.write_queue(library, ["Hard"]) == "1:you"
    # A check waiting there doesn't hold it: it reads each file before or after the write.
    scan = jobs.add("1", "scan", [""], {"library": 1})
    jobs.set_state(scan, "paused")
    assert service.write_queue(library, ["Hard"]) == "1:you"
    for job in (match, scan):
        jobs.set_state(job, "cancelled")


async def test_an_album_of_disc_folders_is_edited_where_its_files_are(
    client: Client, tmp_path: Path
) -> None:
    """Decision 0076's disc folders are one album: its detail lists each disc's files from
    the album's folder, and an edit written at once leaves them in their disc folders."""
    music = tmp_path / "music"
    for disc in ("CD1", "CD2"):
        make(music / "Tide" / disc / "01.mp3", title="tmp", album="Tide")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    # Listed once, by the folder holding its discs, never a disc on its own.
    listed = await albums(client)
    assert "Tide" in listed and not any(f.startswith("Tide/") for f in listed)
    assert (listed["Tide"]["files"], listed["Tide"]["place"]) == (2, "identify")
    assert listed["Tide"]["discs"] == 2
    detail = await (await client.get("/api/libraries/1/album?folder=Tide")).json()
    assert (detail["title"], [f["name"] for f in detail["files"]]) == (
        "Tide",
        ["CD1/01.mp3", "CD2/01.mp3"],
    )
    tags = await (await client.get("/api/libraries/1/album/tags?folder=Tide")).json()
    assert [f["name"] for f in tags["files"]] == ["CD1/01.mp3", "CD2/01.mp3"]
    body = {"folders": ["Tide"], "album": {"genre": "Folk"}, "write": True}
    response = await client.post("/api/libraries/1/edit", json=body)
    assert response.status == 202, await response.text()
    await idle(client)
    assert MediaFile(str(music / "Tide" / "CD2" / "01.mp3")).genre == "Folk"
    assert sorted(p.name for p in (music / "Tide").iterdir()) == ["CD1", "CD2"]
    # The album stays where it is, edited by hand, its disc folders still in the index.
    found = proposal(client, "Tide")
    assert found["state"] == "applied"
    row = (await rows(client))["Tide"]
    assert (row["place"], row["hand"], row["pieces"]) == (
        "identify",
        True,
        ["Tide/CD1", "Tide/CD2"],
    )
    # Put back: the tag as it was, the album as it was found.
    job = found["detail"]["applied_by"]
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    assert MediaFile(str(music / "Tide" / "CD2" / "01.mp3")).genre is None
    assert (await rows(client))["Tide"]["pieces"] == ["Tide/CD1", "Tide/CD2"]


async def test_covers_for_several_albums_wait_in_the_preview(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Decision 0079: Covers, for several albums, looks each one's front cover up by the
    release its files name; what it finds waits in the preview with the album."""
    music = tmp_path / "music"
    make(music / "Named" / "01.mp3", title="tmp", album="Named")
    from mediafile import MediaFile as Media

    named = Media(str(music / "Named" / "01.mp3"))
    named.mb_albumid, named.mb_releasegroupid = "rel-9", "group-9"
    named.save()
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    kinds = {**KINDS, "edit": "kinds_for_tests:fake_cover_edit"}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=kinds)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    response = await client.post(
        "/api/libraries/1/edit", json={"folders": ["Named"], "album": {}, "find_cover": True}
    )
    job = (await answered(response))["job"]
    await idle(client)
    [unit] = client.app[JOBS_KEY].results(job["id"])
    given = (await (await client.get(f"/api/jobs/{job['id']}/units")).json())["units"][0]
    assert unit["result"]["state"] == "edited", given
    found = proposal(client, "Named")
    assert found["state"] == "edited"
    assert found["chosen"]["cover"]["url"] == "https://coverartarchive.org/x.jpg"
