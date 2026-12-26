# SPDX-License-Identifier: GPL-3.0-or-later
"""Libraries and the scan, with real worker processes (Phase 4, criteria 2 and 3)."""

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered
from audio_for_tests import make

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.library import SERVICE_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]


async def never_breached(_password: str) -> bool:
    return False


@pytest.fixture
def music(tmp_path: Path) -> Path:
    root = tmp_path / "music"
    make(
        root / "Galaxy Sleep" / "01 Star.mp3",
        title="Star",
        artist="AAGSF",
        album="Galaxy Sleep",
        track=1,
    )
    make(
        root / "Galaxy Sleep" / "02 Moon.mp3",
        title="Moon",
        artist="AAGSF",
        album="Galaxy Sleep",
        track=2,
    )
    make(root / "Covered" / "01.flac", cover=True, title="One", album="Covered", mb_albumid="abc")
    (root / "Covered" / "folder.jpg").write_bytes(b"jpg")
    make(root / "Untagged" / "track.mp3")
    (root / "Untagged" / "broken.mp3").write_bytes(b"not audio at all")
    return root


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path, music: Path) -> Client:
    (tmp_path / "copies").mkdir()
    (tmp_path / "config").mkdir()
    config = Config(
        8484, tmp_path / "config", tmp_path / "no-ui", folders=(music, tmp_path / "copies")
    )
    app = create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    client = await aiohttp_client(app)
    password = "a fairly long test passphrase"
    assert (
        await client.post("/api/setup", json={"password": password, "again": password})
    ).status == 200
    return client


async def add_library(client: Client, folder: Path, change: dict[str, object] | None = None) -> Any:
    body = {"folder": str(folder), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    return await client.post("/api/libraries", json={**body, **(change or {})})


async def scan(client: Client, library: int) -> dict[str, Any]:
    response = await client.post(f"/api/libraries/{library}/scan", json={})
    assert response.status == 202
    job = (await answered(response))["job"]
    # The report job queued behind the scan finishes too.
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return dict(client.app[JOBS_KEY].get(job["id"]) or {})
        await asyncio.sleep(0.05)
    raise TimeoutError


def fingerprint(root: Path) -> dict[str, tuple[str, int, int]]:
    return {
        str(p.relative_to(root)): (
            hashlib.sha256(p.read_bytes()).hexdigest(),
            p.stat().st_size,
            p.stat().st_mtime_ns,
        )
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def indexed(client: Client) -> dict[str, dict[str, Any]]:
    conn = client.app[JOBS_KEY].conn
    rows = conn.execute(
        "SELECT folder, name, format, tags, images, front, error FROM files"
    ).fetchall()
    return {
        f"{folder}/{name}": {
            "format": fmt,
            "tags": json.loads(tags),
            "images": images,
            "front": front,
            "error": error,
        }
        for folder, name, fmt, tags, images, front, error in rows
    }


async def test_folders_and_a_new_library(client: Client, music: Path, tmp_path: Path) -> None:
    folders = await (await client.get("/api/folders")).json()
    assert [f["path"] for f in folders["folders"]] == [str(music), str(tmp_path / "copies")]
    response = await add_library(client, music, {"players": ["lyrion", "plex"]})
    assert response.status == 201
    library = (await answered(response))["library"]
    assert (library["name"], library["mode"], library["players"]) == (
        "Music",
        "inplace",
        ["lyrion", "plex"],
    )
    assert library["player_names"] == ["Lyrion", "Plex"]
    # Lyrion and Plex disagree on several artists everywhere; Lyrion is favoured first.
    assert library["several"]["favour"] == "lyrion"
    assert [o["id"] for o in library["several"]["options"]] == ["lyrion", "plex"]
    assert library["counts"] == {
        "albums": 0,
        "files": 0,
        "bytes": 0,
        "stale": 0,
        "wrong": 0,
    }
    folders = await (await client.get("/api/folders")).json()
    assert folders["folders"][0]["library"] is True
    assert (await add_library(client, music)).status == 409


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"folder": "/elsewhere"}, "folder"),
        ({"mode": "sideways"}, "mode"),
        ({"mode": "copy"}, "copy_to"),
        ({"mode": "copy", "copy_to": "MUSIC"}, "copy_to"),
        ({"players": []}, "players"),
        ({"players": ["Winamp"]}, "players"),
        ({"players": ["plex", "plex"]}, "players"),
    ],
)
async def test_libraries_refused(
    client: Client, music: Path, change: dict[str, object], error: str
) -> None:
    if change.get("copy_to") == "MUSIC":
        change["copy_to"] = str(music)
    response = await add_library(client, music, change)
    assert (response.status, await answered(response)) == (422, {"error": error})


async def test_a_copy_library_names_its_destination(
    client: Client, music: Path, tmp_path: Path
) -> None:
    response = await add_library(
        client, music, {"mode": "copy", "copy_to": str(tmp_path / "copies")}
    )
    made = await answered(response)
    # The copies' folder is the library, and the other is where they come from (0092).
    assert (made["library"]["folder"], made["source"]) == (str(tmp_path / "copies"), 1)


async def test_a_scan_reads_every_file_and_changes_none(client: Client, music: Path) -> None:
    library = (await (await add_library(client, music)).json())["library"]["id"]
    before = fingerprint(music)
    job = await scan(client, library)
    assert fingerprint(music) == before
    assert job["units"] == {"total": 3, "done": 3, "failed": 0}
    files = indexed(client)
    assert sorted(files) == [
        "Covered/01.flac",
        "Galaxy Sleep/01 Star.mp3",
        "Galaxy Sleep/02 Moon.mp3",
        "Untagged/broken.mp3",
        "Untagged/track.mp3",
    ]
    assert files["Galaxy Sleep/01 Star.mp3"]["tags"] == {
        "title": "Star",
        "artist": "AAGSF",
        "album": "Galaxy Sleep",
        "track": 1,
    }
    assert files["Covered/01.flac"] | {} == {
        **files["Covered/01.flac"],
        "format": "flac",
        "images": 1,
        "front": 1,
    }
    assert files["Untagged/track.mp3"]["tags"] == {}
    assert files["Untagged/broken.mp3"]["error"]
    conn = client.app[JOBS_KEY].conn
    covers = dict(conn.execute("SELECT folder, cover FROM folders").fetchall())
    assert covers == {"Covered": "folder.jpg", "Galaxy Sleep": None, "Untagged": None}
    shown = (await (await client.get("/api/libraries")).json())["libraries"][0]
    assert (shown["counts"]["albums"], shown["counts"]["files"]) == (3, 5)


async def test_a_second_scan_reads_only_new_or_changed_files(client: Client, music: Path) -> None:
    library = (await (await add_library(client, music)).json())["library"]["id"]
    await scan(client, library)
    unchanged = await scan(client, library)
    assert unchanged["units"]["total"] == 0
    make(music / "Galaxy Sleep" / "02 Moon.mp3", title="Moon (edit)", album="Galaxy Sleep", track=2)
    make(music / "Galaxy Sleep" / "03 Sun.mp3", title="Sun", album="Galaxy Sleep", track=3)
    (music / "Covered" / "01.flac").unlink()
    job = await scan(client, library)
    results = client.app[JOBS_KEY].results(job["id"])
    assert [(r["subject"], r["result"]["read"]) for r in results] == [("Galaxy Sleep", 2)]
    files = indexed(client)
    assert files["Galaxy Sleep/02 Moon.mp3"]["tags"]["title"] == "Moon (edit)"
    assert "Galaxy Sleep/03 Sun.mp3" in files
    assert "Covered/01.flac" not in files


async def test_one_scan_at_a_time_and_a_login(client: Client, music: Path) -> None:
    library = (await (await add_library(client, music)).json())["library"]["id"]
    first = await client.post(f"/api/libraries/{library}/scan", json={})
    second = await client.post(f"/api/libraries/{library}/scan", json={})
    assert second.status in (202, 409)  # 202 only if the first had already finished
    if second.status == 409:
        assert (await answered(second))["job"] == (await answered(first))["job"]["id"]
    assert (await client.post("/api/libraries/99/scan", json={})).status == 404
    client.session.cookie_jar.clear()
    assert (await client.get("/api/libraries")).status == 401
    assert (await client.get("/api/folders")).status == 401


async def test_the_report_follows_the_scan_with_a_plugins_check(
    client: Client, music: Path, tmp_path: Path
) -> None:
    import shutil

    shutil.copytree(
        Path(__file__).parents[1] / "plugins" / "short-tracks",
        tmp_path / "config" / "plugins" / "short-tracks",
    )
    switched = await client.post("/api/plugins/short-tracks/switch", json={"on": True})
    assert switched.status == 200
    setting = {"key": "seconds", "value": 5}
    assert (await client.post("/api/plugins/short-tracks/settings", json=setting)).status == 200
    library = (await (await add_library(client, music)).json())["library"]["id"]
    assert (await (await client.get(f"/api/libraries/{library}/report")).json())["report"] is None
    checked = await scan(client, library)
    # Jobs shows the report in its check's group (rc.11 findings).
    jobs = [j for j in client.app[JOBS_KEY].all() if j["library"] == str(library)]
    assert [(j["kind"], j["params"].get("group")) for j in jobs] == [
        ("report", checked["id"]),
        ("scan", None),
    ]
    shown = await (await client.get(f"/api/libraries/{library}/report")).json()
    report = shown["report"]
    assert shown["previous"] is None
    assert report["summary"] == {
        "albums": 3,
        "files": 5,
        "complete": 1,
        "matched": 1,
        "untagged": 1,
        "no_cover": 2,
        "split": 0,
    }
    sections = {s["section"]: s for s in report["sections"]}
    assert [f["album"] for f in sections["untagged"]["findings"]] == ["Untagged"]
    assert [f["album"] for f in sections["unreadable"]["findings"]] == ["Untagged"]
    plugin = sections["plugin:short-tracks"]
    assert (plugin["title"], plugin["source"], plugin["error"]) == (
        "Very short tracks",
        "Short tracks",
        None,
    )
    # The made-up files last about a second: every album has short tracks.
    assert sorted(f["album"] for f in plugin["findings"]) == ["Covered", "Galaxy Sleep", "Untagged"]
    galaxy = report["albums"]["Galaxy Sleep"]
    assert {k: galaxy[k] for k in ("title", "artist", "files", "formats")} == {
        "title": "Galaxy Sleep",
        "artist": "AAGSF",
        "files": 2,
        "formats": ["MP3"],
    }
    await scan(client, library)
    again = await (await client.get(f"/api/libraries/{library}/report")).json()
    assert again["previous"]["id"] == report["id"]
    # A report kept under a built-in check's earlier name shows its name now; a plugin's
    # keeps its own (rc.10 findings).
    conn = client.app[SERVICE_KEY].libraries.conn
    row, text = conn.execute("SELECT id, report FROM reports ORDER BY id DESC").fetchone()
    kept = json.loads(text)
    for section in kept["sections"]:
        if section["section"] == "untagged":
            section["title"] = "No tags at all"
    conn.execute("UPDATE reports SET report = ? WHERE id = ?", (json.dumps(kept), row))
    titles = {
        s["section"]: s["title"]
        for s in (await (await client.get(f"/api/libraries/{library}/report")).json())["report"][
            "sections"
        ]
    }
    assert titles["untagged"] == "Albums with no tags"
    assert titles["plugin:short-tracks"] == "Very short tracks"
