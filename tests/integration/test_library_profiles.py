# SPDX-License-Identifier: GPL-3.0-or-later
"""Library profiles over HTTP (decision 0070): libraries upgraded to a profile each, a new
library made from a profile, profiles shared, changed, renamed and removed, and each
library's matching, sources, lyrics and sound level read from its profile."""

import json
import sqlite3
import zipfile
from collections.abc import Awaitable, Callable
from io import BytesIO
from pathlib import Path
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestClient

from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.config import Config
from gexis_curator.db import SCHEMA, open_database
from gexis_curator.library import Libraries
from gexis_curator.library_profiles import Profiles
from gexis_curator.lyrics import LYRICS_KEY
from gexis_curator.proposals import MATCH_KEY
from gexis_curator.sound import SOUND_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]


async def never_breached(_password: str) -> bool:
    return False


async def start(aiohttp_client: ClientMaker, tmp_path: Path) -> tuple[Client, dict[str, Path]]:
    folders = {name: tmp_path / name for name in ("music", "vinyl", "spare", "copies")}
    for folder in folders.values():
        folder.mkdir()
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=tuple(folders.values()))
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    return client, folders


async def first_library(client: Client, folder: Path) -> dict[str, Any]:
    """A library as first start adds it: with a mode and players, no profile."""
    body = {"folder": str(folder), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    response = await client.post("/api/libraries", json=body)
    assert response.status == 201
    return dict((await response.json())["library"])


async def profiles(client: Client) -> dict[str, dict[str, Any]]:
    found = await (await client.get("/api/profiles")).json()
    return {p["name"]: p for p in found["profiles"]}


def test_each_library_gets_a_profile_of_its_own_when_the_database_is_upgraded(
    tmp_path: Path,
) -> None:
    path = tmp_path / "curator.db"
    conn = sqlite3.connect(path, isolation_level=None)
    for statements in SCHEMA[:22]:
        for statement in statements:
            conn.execute(statement)
    conn.execute("PRAGMA user_version = 22")
    row = "INSERT INTO libraries (name, folder, mode, copy_to, players, created, template, id3,"
    row += " favour, watched_for) VALUES (?, ?, ?, ?, ?, '2026-12-01', ?, ?, ?, ?)"
    conn.execute(
        row,
        (
            "Music",
            "/music",
            "inplace",
            None,
            '["lyrion","plex"]',
            "%album%/%title%",
            "2.3",
            "plex",
            None,
        ),
    )
    conn.execute(
        row, ("Downloads", "/downloads", "copy", "/copies", '["plex"]', None, None, None, None)
    )
    conn.execute(
        row, ("incoming", "/incoming", "move", "/music", '["lyrion","plex"]', None, None, None, 1)
    )
    shared = {
        "match.threshold": 0.08,
        "match.sure": "apply",
        "lyrics.on": True,
        "sound": {"when": "between", "at": 2, "sure": "fairly"},
        "access.ask_at_home": False,
    }
    for key, value in shared.items():
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (key, json.dumps(value)))
    conn.close()

    upgraded = open_database(path)
    made = upgraded.execute(
        "SELECT id, name, players, favour, template, id3, settings FROM library_profiles"
        " ORDER BY id"
    ).fetchall()
    held = {
        "match.threshold": 0.08,
        "match.sure": "apply",
        "lyrics.on": True,
        "sound.sure": "fairly",
    }
    assert [(m[0], m[1], json.loads(m[2]), m[3], m[4], m[5]) for m in made] == [
        (1, "Music", ["lyrion", "plex"], "plex", "%album%/%title%", "2.3"),
        (2, "Downloads", ["plex"], None, None, None),
    ]
    assert [json.loads(m[6]) for m in made] == [held, held]
    assert upgraded.execute("SELECT mode FROM libraries ORDER BY id").fetchall() == [
        ("inplace",),
        ("copy",),
        ("move",),
    ]
    # The watched folder has none: it follows the library it is watched for.
    assert upgraded.execute("SELECT id, profile_id FROM libraries ORDER BY id").fetchall() == [
        (1, 1),
        (2, 2),
        (3, None),
    ]
    left = dict(upgraded.execute("SELECT key, value FROM settings").fetchall())
    assert set(left) == {"sound", "access.ask_at_home"}
    assert json.loads(left["sound"]) == {"when": "between", "at": 2}


async def test_first_start_makes_a_profile_named_after_the_library(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, folders = await start(aiohttp_client, tmp_path)
    library = await first_library(client, folders["music"])
    assert library["profile"] == {"id": 1, "name": "Music"}
    found = await profiles(client)
    # What happens to the files is the library's, with its folders (decision 0090).
    assert library["mode"] == "inplace" and "mode" not in found["Music"]
    assert found["Music"]["players"] == ["lyrion"]
    assert found["Music"]["libraries"] == [
        {"id": library["id"], "name": "Music", "copy_to": None, "set_by": None}
    ]
    # Its settings start at their defaults.
    assert (found["Music"]["threshold"], found["Music"]["sure"], found["Music"]["lyrics"]) == (
        0.04,
        "preview",
        False,
    )


async def test_a_new_library_takes_its_profile_and_name(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, folders = await start(aiohttp_client, tmp_path)
    await first_library(client, folders["music"])
    vinyl = {"folder": str(folders["vinyl"]), "profile": 1, "name": "Vinyl rips"}
    # What happens to its files is asked with its folder: no profile says it.
    assert (await client.post("/api/libraries", json=vinyl)).status == 400
    body = {**vinyl, "mode": "inplace"}
    response = await client.post("/api/libraries", json=body)
    assert response.status == 201
    added = (await response.json())["library"]
    assert (added["name"], added["mode"], added["players"]) == ("Vinyl rips", "inplace", ["lyrion"])
    assert added["profile"] == {"id": 1, "name": "Music"}
    # A name another library has, a profile that isn't there, a copy without a place.
    spare = {"folder": str(folders["spare"]), "mode": "inplace"}
    taken = {**spare, "profile": 1, "name": "VINYL RIPS"}
    assert (await client.post("/api/libraries", json=taken)).status == 409
    gone = {**spare, "profile": 9}
    assert (await client.post("/api/libraries", json=gone)).status == 404
    nowhere = {**spare, "mode": "copy", "profile": 1}
    refused = await client.post("/api/libraries", json=nowhere)
    assert refused.status == 422
    assert (await refused.json())["error"] == "copy_to"
    somewhere = {**nowhere, "copy_to": str(folders["copies"])}
    made = await (await client.post("/api/libraries", json=somewhere)).json()
    assert (made["library"]["mode"], made["library"]["folder"]) == (
        "inplace",
        str(folders["copies"]),
    )
    assert made["library"]["profile"] == {"id": 1, "name": "Music"}


async def test_a_shared_profile_changes_every_library_that_uses_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, folders = await start(aiohttp_client, tmp_path)
    await first_library(client, folders["music"])
    body = {"folder": str(folders["vinyl"]), "mode": "inplace", "profile": 1}
    await client.post("/api/libraries", json=body)
    changed = await client.post(
        "/api/profiles/1/players", json={"players": ["lyrion", "plex"], "favour": "plex"}
    )
    assert changed.status == 200
    assert (await client.post("/api/profiles/1/id3", json={"id3": "2.3"})).status == 200
    template = "%albumartist%/%album%/%track% %title%"
    assert (
        await client.post("/api/profiles/1/template", json={"template": template})
    ).status == 200
    shown = (await (await client.get("/api/libraries")).json())["libraries"]
    assert [(lib["players"], lib["favour"], lib["id3"], lib["template"]) for lib in shown] == [
        (["lyrion", "plex"], "plex", "2.3", template),
        (["lyrion", "plex"], "plex", "2.3", template),
    ]
    # What happens to the files is each library's own (decision 0090): one builds copies
    # while the other, of the same profile, is cleaned in place.
    copies = {"mode": "copy", "copy_to": str(folders["copies"])}
    assert (await client.post("/api/libraries/1/mode", json=copies)).status == 200
    assert (await client.post("/api/profiles/1/mode", json=copies)).status == 404
    shown = (await (await client.get("/api/libraries")).json())["libraries"]
    assert [(lib["mode"], lib["copy_to"], lib["source_for"]) for lib in shown] == [
        ("copy", str(folders["copies"]), 3),
        ("inplace", None, None),
        ("inplace", None, None),
    ]
    # The folder its music comes from is written as the library's profile says.
    assert [(lib["profile"] or {}).get("id") for lib in shown] == [None, 1, 1]
    assert shown[0]["set_by"] == 3


async def test_profiles_are_made_renamed_and_removed_once_unused(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, folders = await start(aiohttp_client, tmp_path)
    await first_library(client, folders["music"])
    await client.post("/api/matching?profile=1", json={"threshold": 0.02})
    made = await client.post("/api/profiles", json={"name": " Classical ", "from": 1})
    assert made.status == 201
    copy = (await made.json())["profile"]
    assert (copy["name"], copy["threshold"], copy["libraries"]) == ("Classical", 0.02, [])
    assert (await client.post("/api/profiles", json={"name": "music", "from": 1})).status == 409
    assert (await client.post("/api/profiles", json={"name": "", "from": 1})).status == 422
    assert (await client.post("/api/profiles", json={"name": "x", "from": 7})).status == 404
    renamed = await client.post(f"/api/profiles/{copy['id']}/name", json={"name": "Orchestral"})
    assert (await renamed.json())["profile"]["name"] == "Orchestral"
    assert (await client.post("/api/profiles/1/name", json={"name": "orchestral"})).status == 409
    used = await client.post("/api/profiles/1/remove", json={})
    assert (used.status, (await used.json())["error"]) == (409, "used")
    # The library moves to the copy; the first one is then unused and goes.
    switched = await client.post("/api/libraries/1/profile", json={"profile": copy["id"]})
    assert switched.status == 200
    assert (await switched.json())["library"]["profile"]["name"] == "Orchestral"
    assert (await client.post("/api/profiles/1/remove", json={})).status == 200
    assert list(await profiles(client)) == ["Orchestral"]


async def test_a_library_works_with_its_profile_s_settings(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, folders = await start(aiohttp_client, tmp_path)
    await first_library(client, folders["music"])
    made = await (await client.post("/api/profiles", json={"name": "Other", "from": 1})).json()
    other = made["profile"]["id"]
    await client.post(
        "/api/libraries",
        json={"folder": str(folders["vinyl"]), "mode": "inplace", "profile": other},
    )
    changed = await client.post(
        f"/api/matching?profile={other}", json={"threshold": 0.1, "sure": "apply"}
    )
    assert await changed.json() == {"threshold": 0.1, "sure": "apply", "same": "leave"}
    assert (await client.post(f"/api/lyrics?profile={other}", json={"on": True})).status == 200
    sound = await client.post(f"/api/sound?profile={other}", json={"sure": "any"})
    assert (await sound.json())["settings"]["sure"] == "any"
    # A profile holds only the sound analysis's level; the rest is the curator's.
    assert (await client.post(f"/api/sound?profile={other}", json={"at": 1})).status == 422
    order = [
        {"id": "theaudiodb", "on": True},
        {"id": "fanart", "on": False},
        {"id": "commons", "on": True},
    ]
    kept = await client.post(
        f"/api/sources?profile={other}", json={"topic": "picture", "sources": order}
    )
    assert kept.status == 200
    types = {"types": ["Album"], "extras": [], "unofficial": False}
    assert (
        await client.post(f"/api/artists/release-types?profile={other}", json=types)
    ).status == 200

    matches, lyrics, sound_service = (
        client.app[MATCH_KEY],
        client.app[LYRICS_KEY],
        client.app[SOUND_KEY],
    )
    assert (matches.threshold(1), matches.applies(1), lyrics.on(1), sound_service.sure(1)) == (
        0.04,
        False,
        False,
        "sure",
    )
    assert (matches.threshold(2), matches.applies(2), lyrics.on(2), sound_service.sure(2)) == (
        0.1,
        True,
        True,
        "any",
    )
    shown = (await profiles(client))["Other"]
    assert shown["sources"]["picture"][:2] == [
        {"id": "theaudiodb", "on": True},
        {"id": "fanart", "on": False},
    ]
    assert shown["release_types"] == types
    assert (await profiles(client))["Music"]["release_types"] != types
    # A profile that isn't there is refused, not taken for the curator's settings.
    assert (await client.get("/api/matching?profile=9")).status == 404
    assert (await client.post("/api/lyrics?profile=9", json={"on": True})).status == 404


async def test_another_profile_leaves_a_library_s_folders_alone(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, folders = await start(aiohttp_client, tmp_path)
    await first_library(client, folders["music"])
    made = await (await client.post("/api/profiles", json={"name": "Other", "from": 1})).json()
    copies = {"mode": "copy", "copy_to": str(folders["copies"])}
    assert (await client.post("/api/libraries/1/mode", json=copies)).status == 200
    body = {"profile": made["profile"]["id"]}
    switched = await client.post("/api/libraries/2/profile", json=body)
    assert switched.status == 200
    library = (await switched.json())["library"]
    assert library["profile"]["name"] == "Other"
    shown = (await (await client.get("/api/libraries")).json())["libraries"]
    assert [(lib["folder"], lib["mode"], lib["copy_to"]) for lib in shown] == [
        (str(folders["music"]), "copy", str(folders["copies"])),
        (str(folders["copies"]), "inplace", None),
    ]


def test_what_happens_to_the_files_goes_back_to_each_library(tmp_path: Path) -> None:
    """Schema 28 (decision 0090): what a profile said, each library that used it says."""
    path = tmp_path / "curator.db"
    conn = sqlite3.connect(path, isolation_level=None)
    for statements in SCHEMA[:27]:
        for statement in statements:
            conn.execute(statement)
    conn.execute("PRAGMA user_version = 27")
    for number, mode in ((1, "copy"), (2, "inplace")):
        conn.execute(
            "INSERT INTO library_profiles (id, name, mode, players, created)"
            " VALUES (?, ?, ?, '[\"lyrion\"]', 'x')",
            (number, f"P{number}", mode),
        )
    # Their own columns weren't read while they had a profile, so they may say otherwise; a
    # watched folder has none and moves its albums.
    for name, mode, copy_to, profile in (
        ("A", "inplace", "/copies/a", 1),
        ("B", "inplace", "/copies/b", 1),
        ("C", "copy", None, 2),
        ("Incoming", "move", "/c", None),
    ):
        conn.execute(
            "INSERT INTO libraries (name, folder, mode, copy_to, players, created, profile_id)"
            " VALUES (?, ?, ?, ?, '[]', 'x', ?)",
            (name, f"/{name}", mode, copy_to, profile),
        )
    conn.close()
    upgraded = Libraries(open_database(path))
    assert [(lib["name"], lib["mode"], lib["copy_to"]) for lib in upgraded.all(counts=False)] == [
        ("A", "copy", "/copies/a"),
        ("B", "copy", "/copies/b"),
        ("C", "inplace", None),
        ("Incoming", "move", "/c"),
    ]
    assert [p["name"] for p in Profiles(upgraded.conn).all()] == ["P1", "P2"]


async def test_the_diagnostics_list_profiles_by_number_only(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, folders = await start(aiohttp_client, tmp_path)
    await first_library(client, folders["music"])
    await client.post("/api/profiles/1/name", json={"name": "Grandma's records"})
    response = await client.get("/api/diagnostics/zip")
    assert response.status == 200
    with zipfile.ZipFile(BytesIO(await response.read())) as zipped:
        shown = json.loads(zipped.read("profiles.json"))
        everything = b"".join(zipped.read(name) for name in zipped.namelist())
    assert shown == [
        {
            "profile": 1,
            "players": ["lyrion"],
            "favour": None,
            "id3": None,
            "names": "default",
            "settings": {},
            "libraries": [1],
        }
    ]
    assert b"Grandma" not in everything
