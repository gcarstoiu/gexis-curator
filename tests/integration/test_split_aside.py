# SPDX-License-Identifier: GPL-3.0-or-later
"""Putting a split album together, and files that can't be read: set aside or left as
they are, through the preview, apply and Put back, with the real workers (Phase 12)."""

import asyncio
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered
from mediafile import MediaFile

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


async def never_breached(_password: str) -> bool:
    return False


def song(path: Path, title: str, track: int, album: str = "Halves") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(AUDIO / "silence.mp3", path)
    media = MediaFile(str(path))
    media.title, media.album, media.albumartist, media.track = title, album, "Band", track
    media.save()


def music(root: Path) -> None:
    song(root / "Halves" / "01.mp3", "One", 1)
    song(root / "Halves" / "02.mp3", "Two", 2)
    song(root / "Elsewhere" / "Halves" / "01.mp3", "Three", 3)
    (root / "Elsewhere" / "Halves" / "notes.txt").write_text("liner notes")
    song(root / "Broken" / "01.mp3", "Fine", 1, album="Broken")
    (root / "Broken" / "02.mp3").write_bytes(b"not audio at all")


async def make(aiohttp_client: ClientMaker, tmp_path: Path, mode: str = "inplace") -> Client:
    music(tmp_path / "music")
    (tmp_path / "copies").mkdir()
    (tmp_path / "config").mkdir()
    config = Config(
        8484,
        tmp_path / "config",
        tmp_path / "no-ui",
        folders=(tmp_path / "music", tmp_path / "copies"),
    )
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {
        "folder": str(tmp_path / "music"),
        "mode": mode,
        "copy_to": str(tmp_path / "copies") if mode == "copy" else None,
        "players": ["lyrion"],
    }
    assert (await client.post("/api/libraries", json=body)).status == 201
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return client


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    return await make(aiohttp_client, tmp_path)


async def idle(client: Client) -> None:
    for _ in range(600):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def post(client: Client, path: str, body: dict[str, Any]) -> tuple[int, Any]:
    response = await client.post(path, json=body)
    return response.status, await answered(response)


def files(client: Client, folder: str) -> list[str]:
    album = client.app[MATCH_KEY].libraries.album(1, folder)
    return [f["name"] for f in (album or {}).get("files", [])]


async def apply_and_undo(client: Client, folder: str) -> int:
    found = client.app[MATCH_KEY].proposals.find(1, folder)
    assert found is not None
    assert (await client.post(f"/api/proposals/{found['id']}/apply", json={})).status == 202
    await idle(client)
    job = max(j["id"] for j in client.app[JOBS_KEY].all() if j["kind"] == "apply")
    return int(job)


async def test_the_split_check_names_every_folder(client: Client) -> None:
    report = (await (await client.get("/api/libraries/1/report")).json())["report"]
    split = next(s for s in report["sections"] if s["section"] == "split")
    assert {f["album"]: f["folders"] for f in split["findings"]} == {
        "Halves": ["Elsewhere/Halves", "Halves"],
        "Elsewhere/Halves": ["Elsewhere/Halves", "Halves"],
    }


async def test_putting_an_album_together_and_back(client: Client, tmp_path: Path) -> None:
    root = tmp_path / "music"
    # The other part also has a 01.mp3: kept as 01 (2).mp3.
    status, _data = await post(
        client,
        "/api/libraries/1/together",
        {"folders": ["Halves", "Elsewhere/Halves"], "into": "Halves"},
    )
    assert status == 201
    waiting = client.app[MATCH_KEY].proposals.find(1, "Elsewhere/Halves")
    assert waiting is not None and waiting["state"] == "edited"
    assert waiting["chosen"]["together"] == "Halves"
    assert [c["path"]["to"] for c in waiting["chosen"]["changes"]] == ["Halves/01 (2).mp3"]
    # Nothing moved yet.
    assert (root / "Elsewhere" / "Halves" / "01.mp3").is_file()
    job = await apply_and_undo(client, "Elsewhere/Halves")
    assert sorted(p.name for p in (root / "Halves").iterdir()) == [
        "01 (2).mp3",
        "01.mp3",
        "02.mp3",
        "notes.txt",
    ]
    assert not (root / "Elsewhere" / "Halves").exists()
    assert files(client, "Halves") == ["01 (2).mp3", "01.mp3", "02.mp3"]
    assert files(client, "Elsewhere/Halves") == []
    together = client.app[MATCH_KEY].proposals.find(1, "Halves")
    # The album is different now: the next match takes it again.
    assert together is not None and together["detail"]["seen"] == ""
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    assert sorted(p.name for p in (root / "Halves").iterdir()) == ["01.mp3", "02.mp3"]
    assert sorted(p.name for p in (root / "Elsewhere" / "Halves").iterdir()) == [
        "01.mp3",
        "notes.txt",
    ]
    assert files(client, "Halves") == ["01.mp3", "02.mp3"]
    assert files(client, "Elsewhere/Halves") == ["01.mp3"]


@pytest.mark.parametrize(
    ("body", "status", "error"),
    [
        ({"folders": ["Halves"], "into": "Halves"}, 422, "folders"),
        ({"folders": ["Halves", "Elsewhere/Halves"], "into": "Nowhere"}, 422, "folders"),
        ({"folders": ["Halves", "Nowhere"], "into": "Halves"}, 422, "folders"),
    ],
)
async def test_putting_together_refused(
    client: Client, body: dict[str, Any], status: int, error: str
) -> None:
    assert await post(client, "/api/libraries/1/together", body) == (status, {"error": error})


async def test_a_file_that_cant_be_read_set_aside_and_put_back(
    client: Client, tmp_path: Path
) -> None:
    root = tmp_path / "music"
    status, _data = await post(
        client, "/api/libraries/1/aside", {"folder": "Broken", "name": "02.mp3"}
    )
    assert status == 201
    assert await post(client, "/api/libraries/1/aside", {"folder": "Broken", "name": "01.mp3"}) == (
        422,
        {"error": "file"},
    )
    job = await apply_and_undo(client, "Broken")
    assert (root / ".set-aside" / "Broken" / "02.mp3").read_bytes() == b"not audio at all"
    assert sorted(p.name for p in (root / "Broken").iterdir()) == ["01.mp3"]
    assert files(client, "Broken") == ["01.mp3"]
    # A check walks past the hidden folder.
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert not any(f.startswith(".set-aside") for f in client.app[MATCH_KEY].libraries.folders(1))
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    assert sorted(p.name for p in (root / "Broken").iterdir()) == ["01.mp3", "02.mp3"]
    assert files(client, "Broken") == ["01.mp3", "02.mp3"]


async def test_a_file_left_as_it_is_is_no_longer_flagged(client: Client) -> None:
    body = {"folder": "Broken", "name": "02.mp3", "ignore": True}
    assert await post(client, "/api/libraries/1/leave", body) == (200, {"ignored": True})
    report = (await (await client.get("/api/libraries/1/report")).json())["report"]
    sections = {s["section"]: s for s in report["sections"]}
    assert sections["unreadable"]["findings"] == []
    assert [f["file"] for f in sections["ignored"]["findings"]] == ["02.mp3"]
    # Matching and editing skip it.
    service = client.app[MATCH_KEY]
    library = service.libraries.get(1)
    assert library is not None and service.params(library, "Broken")["skip"] == ["02.mp3"]
    detail = await (await client.get("/api/libraries/1/album", params={"folder": "Broken"})).json()
    assert {f["name"]: f["ignored"] for f in detail["files"]} == {"01.mp3": False, "02.mp3": True}
    await post(client, "/api/libraries/1/leave", {**body, "ignore": False})
    report = (await (await client.get("/api/libraries/1/report")).json())["report"]
    assert "ignored" not in {s["section"] for s in report["sections"]}
    assert await post(client, "/api/libraries/1/leave", {**body, "name": "nothing.mp3"}) == (
        422,
        {"error": "file"},
    )


async def test_identify_names_the_files_it_leaves_out(client: Client, tmp_path: Path) -> None:
    """rc.27 findings: a row says which of its files can't be read; one left as it is isn't
    named again, in an album of disc folders too, and editing skips it there."""
    for disc in ("CD1", "CD2"):
        song(tmp_path / "music" / "Low" / disc / "01.mp3", disc, 1, album="Low")
    (tmp_path / "music" / "Low" / "CD2" / "02.mp3").write_bytes(b"not audio at all")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)

    async def unread() -> dict[str, list[str]]:
        rows = (await (await client.get("/api/libraries/1/matches")).json())["rows"]
        return {r["folder"]: r["unread"] for r in rows if r["unread"]}

    assert await unread() == {"Broken": ["02.mp3"], "Low": ["CD2/02.mp3"]}
    for folder in ("Broken", "Low/CD2"):
        body = {"folder": folder, "name": "02.mp3", "ignore": True}
        assert (await post(client, "/api/libraries/1/leave", body))[0] == 200
    assert await unread() == {}
    album = await (await client.get("/api/libraries/1/album", params={"folder": "Low"})).json()
    assert {f["name"]: f["ignored"] for f in album["files"]} == {
        "CD1/01.mp3": False,
        "CD2/01.mp3": False,
        "CD2/02.mp3": True,
    }
    edit = {"folders": ["Low"], "album": {"genre": "Folk"}, "write": True}
    assert (await post(client, "/api/libraries/1/edit", edit))[0] == 202
    await idle(client)
    changed = [MediaFile(str(tmp_path / "music" / "Low" / f"CD{n}" / "01.mp3")) for n in (1, 2)]
    assert [m.genre for m in changed] == ["Folk", "Folk"]


async def test_a_clean_copy_moves_no_original(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    client = await make(aiohttp_client, tmp_path, mode="copy")
    assert await post(client, "/api/libraries/1/aside", {"folder": "Broken", "name": "02.mp3"}) == (
        409,
        {"error": "copy"},
    )
    together = {"folders": ["Halves", "Elsewhere/Halves"], "into": "Halves"}
    assert await post(client, "/api/libraries/1/together", together) == (409, {"error": "copy"})
    # Leaving a file as it is changes nothing on disk, so a clean copy can.
    status, _data = await post(
        client, "/api/libraries/1/leave", {"folder": "Broken", "name": "02.mp3", "ignore": True}
    )
    assert status == 200


async def test_nothing_crosses_what_waits_in_the_preview(client: Client) -> None:
    service = client.app[MATCH_KEY]
    chosen: dict[str, Any] = {
        "release": "r",
        "changes": [{"file": "01.mp3", "tags": [], "path": None}],
        "cover": None,
    }
    service.proposals.keep(1, "Broken", "sure", [], chosen, {}, None)
    assert await post(client, "/api/libraries/1/aside", {"folder": "Broken", "name": "02.mp3"}) == (
        409,
        {"error": "preview"},
    )
