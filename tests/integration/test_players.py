# SPDX-License-Identifier: GPL-3.0-or-later
"""A library's players over HTTP: the form its artist tags take, the preview reshaped when
the players change, and what applying writes (Phase 7, criteria 1 and 3)."""

import asyncio
import hashlib
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import mutagen.id3
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import profiles, several
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.matching import FIELDS
from gexis_curator.players import PLAYERS_KEY
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
FILES = {"01.flac": "silence.flac", "02.m4a": "silence.m4a", "03.mp3": "silence.mp3"}
PRINTED, APART = "Tryad feat. Joana Smith", ["Tryad", "Joana Smith"]


async def never_breached(_password: str) -> bool:
    return False


async def idle(client: Client) -> None:
    for _ in range(600):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def snapshot(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def credit(path: Path) -> dict[str, Any]:
    """What the worker records for a file credited to Tryad and Joana Smith."""
    return {
        "kind": type(mutagen.File(str(path))).__name__,
        "artist": {"printed": PRINTED, "values": APART},
        "albumartist": {"printed": "Tryad", "values": ["Tryad"]},
        "now": several.read(path),
    }


async def setup(
    aiohttp_client: ClientMaker, tmp_path: Path, players: list[str], now: Any = "Tryad"
) -> tuple[Client, Path]:
    music, other = tmp_path / "music", tmp_path / "other"
    (music / "Piano").mkdir(parents=True)
    other.mkdir()
    for name, source in FILES.items():
        shutil.copyfile(AUDIO / source, music / "Piano" / name)
        media = MediaFile(str(music / "Piano" / name))
        media.title, media.albumartist = name[:2], "Tryad"
        media.artist = now if isinstance(now, str) else now[0]
        media.save()
        if isinstance(now, list):
            several.write(music / "Piano" / name, {"artist": now}, v23=False)
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music, other))
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": players}
    assert (await client.post("/api/libraries", json=body)).status == 201
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    # A sure match, as the worker would record it with the library's forms.
    library = client.app[MATCH_KEY].libraries.get(1)
    assert library is not None
    forms, v23 = client.app[PLAYERS_KEY].forms(library)
    changes = [
        profiles.reshaped(
            {"file": name, "tags": [], "path": None, "credit": credit(music / "Piano" / name)},
            forms,
            v23,
            FIELDS,
        )
        for name in FILES
    ]
    chosen = {"release": "rel-1", "changes": changes, "cover": None}
    state = "sure" if any(c["tags"] for c in changes) else "up to date"
    client.app[MATCH_KEY].proposals.keep(1, "Piano", state, [], chosen, {}, None)
    return client, music


async def listed(client: Client) -> dict[str, Any]:
    found = await (await client.get("/api/libraries/1/proposals")).json()
    return {p["folder"]: p for p in found["proposals"]}


def artists(client: Client) -> dict[str, Any]:
    chosen = client.app[MATCH_KEY].proposals.all(1)[0]["chosen"]
    return {
        c["file"]: next((t["to"] for t in c["tags"] if t["field"] == "artist"), "unchanged")
        for c in chosen["changes"]
    }


async def test_the_players_on_offer(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    client, _music = await setup(aiohttp_client, tmp_path, ["lyrion"])
    offered = await (await client.get("/api/players")).json()
    assert offered["players"] == [
        {"id": "gexis-player", "name": "Gexis Player"},
        {"id": "lyrion", "name": "Lyrion"},
        {"id": "jellyfin", "name": "Jellyfin"},
        {"id": "plex", "name": "Plex"},
    ]


async def use_all(client: Client) -> dict[str, Any]:
    """Use every album's release, as Identify does (decision 0079): its tags written."""
    ids = [p["id"] for p in client.app[MATCH_KEY].proposals.all(1)]
    response = await client.post("/api/libraries/1/use", json={"proposals": ids})
    return dict(await response.json())


async def test_a_built_in_profile_stays_on(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    client, _music = await setup(aiohttp_client, tmp_path, ["lyrion"])
    assert (await client.post("/api/plugins/plex/switch", json={"on": False})).status == 409


async def test_lyrion_gets_each_artist_apart_and_undo_puts_it_back(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, music = await setup(aiohttp_client, tmp_path, ["gexis-player", "lyrion"])
    before = snapshot(music)
    assert artists(client) == {"01.flac": APART, "02.m4a": "Tryad; Joana Smith", "03.mp3": APART}
    job = (await use_all(client))["job"]["id"]
    await idle(client)
    piano = music / "Piano"
    assert several.read(piano / "01.flac")["artist"] == APART
    assert several.read(piano / "02.m4a")["artist"] == ["Tryad; Joana Smith"]
    assert several.read(piano / "03.mp3")["artist"] == APART
    assert mutagen.id3.ID3(str(piano / "03.mp3")).version[:2] == (2, 4)  # type: ignore[no-untyped-call]
    await client.post(f"/api/jobs/{job}/undo", json={})
    await idle(client)
    assert snapshot(music) == before


async def test_favouring_plex_reshapes_the_preview_without_asking_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, music = await setup(aiohttp_client, tmp_path, ["lyrion", "plex"])
    assert artists(client)["01.flac"] == APART  # Lyrion is favoured first
    body = {"players": ["lyrion", "plex"], "favour": "plex"}
    response = await (await client.post("/api/libraries/1/players", json=body)).json()
    assert response["reshaped"] == 1
    assert response["library"]["several"]["favour"] == "plex"
    assert set(artists(client).values()) == {PRINTED}
    await use_all(client)
    await idle(client)
    assert several.read(music / "Piano" / "01.flac")["artist"] == [PRINTED]


async def test_an_album_already_apart_is_up_to_date_until_plex_is_favoured(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, _music = await setup(aiohttp_client, tmp_path, ["jellyfin"], now=APART)
    assert (await listed(client))["Piano"]["state"] == "up to date"
    await client.post(
        "/api/libraries/1/players", json={"players": ["jellyfin", "plex"], "favour": "plex"}
    )
    shown = (await listed(client))["Piano"]
    assert (shown["state"], shown["changed_files"]) == ("sure", 3)
    await client.post("/api/libraries/1/players", json={"players": ["jellyfin"], "favour": None})
    assert (await listed(client))["Piano"]["state"] == "up to date"


async def test_id3v2_3_writes_what_lyrion_splits(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, music = await setup(aiohttp_client, tmp_path, ["lyrion"])
    response = await client.post("/api/libraries/1/id3", json={"id3": "2.3"})
    assert (await response.json())["library"]["id3"] == "2.3"
    assert artists(client)["03.mp3"] == "Tryad; Joana Smith"
    await use_all(client)
    await idle(client)
    mp3 = music / "Piano" / "03.mp3"
    assert mutagen.id3.ID3(str(mp3)).version[:2] == (2, 3)  # type: ignore[no-untyped-call]
    assert several.read(mp3)["artist"] == ["Tryad; Joana Smith"]


async def test_a_file_changed_since_the_match_is_caught_with_several_values(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, music = await setup(aiohttp_client, tmp_path, ["plex"], now=APART)
    several.write(music / "Piano" / "01.flac", {"artist": ["Tryad", "Someone"]}, v23=False)
    await use_all(client)
    await idle(client)
    assert (await listed(client))["Piano"]["state"] == "sure"
    assert several.read(music / "Piano" / "01.flac")["artist"] == ["Tryad", "Someone"]


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        ("players", {"players": ["winamp"], "favour": None}, 422),
        ("players", {"players": [], "favour": None}, 422),
        ("players", {"players": ["lyrion"], "favour": "plex"}, 422),
        ("id3", {"id3": "2.2"}, 422),
        ("players", {"players": ["lyrion"], "favour": None}, 409),
    ],
)
async def test_what_a_library_s_players_refuse(
    aiohttp_client: ClientMaker, tmp_path: Path, path: str, body: dict[str, Any], status: int
) -> None:
    client, music = await setup(aiohttp_client, tmp_path, ["lyrion"])
    library = 1
    if status == 409:
        # A clean copy built in another library's folder is written that library's way.
        other = tmp_path / "other"
        add = {"folder": str(other), "mode": "inplace", "copy_to": None, "players": ["plex"]}
        await client.post("/api/libraries", json=add)
        conn = client.app[MATCH_KEY].libraries.conn
        # What the library does with the files is its profile's (decision 0070).
        conn.execute("UPDATE libraries SET copy_to = ? WHERE id = 1", (str(other),))
        conn.execute(
            "UPDATE library_profiles SET mode = 'copy'"
            " WHERE id = (SELECT profile_id FROM libraries WHERE id = 1)"
        )
        shown = await (await client.get("/api/libraries")).json()
        assert shown["libraries"][0]["set_by"] == 2
    response = await client.post(f"/api/libraries/{library}/{path}", json=body)
    assert response.status == status
    assert music.is_dir()
