# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding a folder's release by hand (decision 0102), over HTTP, with stand-ins for the units
that ask MusicBrainz: what a folder is looked for by, the other folders that spell its artist
wrong, using a release with its files paired by hand, and names kept for the next time."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer
from audio_for_tests import make

from gexis_curator import finding, jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.keys import KEYS_KEY
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
KINDS = {
    "match": "kinds_for_tests:fake_match",
    "pick": "kinds_for_tests:fake_pick",
    "find": "kinds_for_tests:given",
    "editions": "kinds_for_tests:given",
    "heard": "kinds_for_tests:given",
}
GROUP = "11111111-2222-3333-4444-555555555555"
RELEASE = "99999999-2222-3333-4444-555555555555"


async def never_breached(_password: str) -> bool:
    return False


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    music = tmp_path / "music"
    for album in ("Hard", "Busy", "Other", "Exmple Duo/Bare"):
        tags: dict[str, Any] = {"artist": "Exmple Duo", "album": "Paper Lantrens"}
        if album.endswith("Bare"):
            tags = {}
        make(music / album / "01.mp3", title="tmp", **tags)
    make(music / "Right" / "01.mp3", title="tmp", artist="Example Duo", album="Lamps")
    make(music / "Sure" / "01.mp3", title="tmp", artist="Exmple Duo", album="Sure")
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
    # With a key, what AcoustID heard before is asked with.
    app: Any = client.app
    app[KEYS_KEY].app_key = "app"
    app[KEYS_KEY].keys.put("acoustid", "USERKEY")
    await client.post("/api/libraries/1/match", json={"folders": ["Hard", "Busy", "Sure"]})
    await idle(client)
    return client


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def proposal(client: Client, folder: str) -> dict[str, Any]:
    found = client.app[MATCH_KEY].proposals.find(1, folder)
    assert found is not None, folder
    return found


async def find(client: Client, **body: Any) -> tuple[int, dict[str, Any]]:
    asked = {"folder": "Hard", "artist": "", "album": "", "files": 1, **body}
    response = await client.post("/api/libraries/1/find", json=asked)
    return response.status, await answer(response)


async def test_what_a_folder_can_be_looked_for_by(client: Client) -> None:
    async def names(folder: str) -> dict[str, Any]:
        response = await client.get("/api/libraries/1/find", params={"folder": folder})
        return await answer(response)

    tagged = {"artist": "Exmple Duo", "album": "Paper Lantrens"}
    hard = await names("Hard")
    assert (hard["tags"], hard["folder"]) == (tagged, {"artist": "", "album": "Hard"})
    assert (hard["said"], hard["sound"]) == ({}, True)
    bare = await names("Exmple Duo/Bare")
    assert bare["tags"] == {"artist": "", "album": ""}
    assert bare["folder"] == {"artist": "Exmple Duo", "album": "Bare"} and not bare["sound"]
    assert (await client.get("/api/libraries/1/find?folder=gone")).status == 404
    # What its sound says is asked of the worker, with what AcoustID heard before.
    response = await client.get("/api/libraries/1/find?folder=Hard&heard=1")
    assert (await answer(response))["heard"] == {"01.mp3": ["rec-1"], "02.mp3": []}


async def test_a_corrected_artist_offers_the_folders_with_the_same_mistake(client: Client) -> None:
    status, found = await find(client, artist=" Example Duo ", album="Paper Lanterns", files=6)
    assert (status, found["artist"], found["album"]) == (200, "Example Duo", "Paper Lanterns")
    assert (found["files"], found["by"], found["was"]) == (6, None, "Exmple Duo")
    # By its tags, or its folder's name where it has none; never one with a release already.
    assert found["same"] == ["Busy", "Exmple Duo/Bare", "Other"]
    # The name as it is, or no artist typed: nothing was corrected.
    for artist in ("exmple duo", ""):
        _, found = await find(client, artist=artist, album="Paper Lanterns")
        assert (found["was"], found["same"]) == ("", [])
    assert await find(client, artist=" ", album="—") == (422, {"error": "empty"})
    # Identified again by the right name, which is kept for the next time.
    body = {"folders": ["Hard", "Other"], "artist": "Example Duo"}
    response = await client.post("/api/libraries/1/match", json=body)
    job = (await answer(response))["job"]
    assert job["params"]["said"] == {"artist": "Example Duo"}
    await idle(client)
    assert proposal(client, "Hard")["detail"]["said"] == {"artist": "Example Duo"}


async def test_a_folder_identified_again_keeps_what_was_typed_and_heard(
    client: Client, tmp_path: Path
) -> None:
    matches = client.app[MATCH_KEY]
    job = {"id": 98, "params": {"library": 1, "said": {"artist": "Example Duo"}}}
    hooks = client.app[SCHEDULER_KEY].hooks["match"]
    assert hooks.prepare is not None
    asked = hooks.prepare(job, "Hard")
    # Only a file AcoustID didn't know is asked about again.
    assert (asked["said"], asked["heard"]) == ({"artist": "Example Duo"}, {"01.mp3": ["rec-1"]})
    body = {"folders": ["Hard", "Busy"], "artist": "Example Duo"}
    await client.post("/api/libraries/1/match", json=body)
    await idle(client)
    again = {"id": 99, "params": {"library": 1}}
    for folder in ("Hard", "Busy"):  # the look-up of the second failed
        assert hooks.prepare(again, folder)["said"] == {"artist": "Example Duo"}
    # Its files changed since, such as by an edit: they say what it is now.
    make(tmp_path / "music" / "Hard" / "02.mp3", title="Two", artist="Else", album="Else")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    fresh = hooks.prepare(again, "Hard")
    assert (fresh["said"], fresh["heard"]) == ({}, {})
    assert matches.before(1, "Hard") == {}


async def test_an_album_s_editions_are_set_against_the_files(client: Client) -> None:
    body = {"folder": "Hard", "group": GROUP, "artist": "Example Duo", "album": "Paper Lanterns"}
    response = await client.post("/api/libraries/1/find/editions", json=body)
    found = await answer(response)
    assert (response.status, found["folder"], found["group"]) == (200, "Hard", GROUP)
    assert found["said"] == {"artist": "Example Duo", "album": "Paper Lanterns"}
    assert found["heard"] == {"01.mp3": ["rec-1"], "02.mp3": []}
    response = await client.post("/api/libraries/1/find/editions", json={**body, "group": "x"})
    assert response.status == 422


async def test_a_release_is_used_with_its_files_paired_by_hand(client: Client) -> None:
    pid = proposal(client, "Hard")["id"]
    said = {"artist": "Example Duo", "album": "Paper Lanterns"}
    body = {"release": RELEASE, "said": said, "pairs": {"01.mp3": [1, 4], "02.mp3": None}}
    for wrong in ({"a": [1, 2], "b": [1, 2]}, {"a": None}, {"a": [1]}, {"a": ["1", 2]}, {"a": 3}):
        response = await client.post(f"/api/proposals/{pid}/use", json={**body, "pairs": wrong})
        assert (response.status, await answer(response)) == (422, {"error": "pairs"}), wrong
    response = await client.post(f"/api/proposals/{pid}/use", json=body)
    assert response.status == 202
    await idle(client)
    found = proposal(client, "Hard")
    assert (found["state"], found["chosen"]["release"]) == ("applied", RELEASE)
    assert found["chosen"]["asked"] == {"said": said, "pairs": body["pairs"]}


async def test_the_worker_stays_for_the_next_question(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    workers = client.app[SCHEDULER_KEY].workers
    monkeypatch.setattr(jobs, "STAYS", 0.4)
    _, first = await find(client, artist="Example Duo")
    _, second = await find(client, artist="Example Duo", album="Lamps", by="an-id")
    assert first["worker"] == second["worker"] and second["by"] == "an-id"
    assert len(workers) == 1
    for _ in range(100):
        if not workers:
            break
        await asyncio.sleep(0.05)
    assert not workers
    # One that takes too long isn't waited for; the next is answered after it, in its turn.
    monkeypatch.setattr(finding, "PATIENCE", 0.2)
    assert await find(client, artist="Slow") == (504, {"error": "busy"})
    monkeypatch.setattr(finding, "PATIENCE", 5)
    status, found = await find(client, artist="Example Duo")
    assert (status, found["artist"]) == (200, "Example Duo")
    assert await find(client, artist="Nobody answers") == (502, {"error": "failed"})
    await client.post("/api/plugins/musicbrainz/switch", json={"on": False})
    assert await find(client, artist="Example Duo") == (409, {"error": "no source"})
