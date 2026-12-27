# SPDX-License-Identifier: GPL-3.0-or-later
"""First start after the password (decision 0123): kept in the service until the first library
is added, its profile made before it, and the way to acoustid.org and back."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from test_keys import LINKED, AcoustID, make_app

from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.config import Config

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
ServerMaker = Callable[[web.Application], Awaitable[TestServer]]
PASSWORD = "a fairly long test passphrase"
START = {
    "step": "library",
    "folder": "",
    "writable": True,
    "mode": "inplace",
    "copy_to": None,
    "profile": None,
}


async def never_breached(_password: str) -> bool:
    return False


def made(tmp_path: Path) -> web.Application:
    folders = tuple(tmp_path / name for name in ("music", "vinyl", "clean"))
    for folder in (*folders, tmp_path / "config"):
        folder.mkdir(exist_ok=True)
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=folders)
    return create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)


async def started(aiohttp_client: ClientMaker, app: web.Application) -> Client:
    client = await aiohttp_client(app)
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    return client


async def keep(client: Client, **what: Any) -> dict[str, Any]:
    response = await client.post("/api/first", json=what)
    assert response.status == 200
    return dict(await response.json())


async def profiles(client: Client) -> list[dict[str, Any]]:
    return list((await (await client.get("/api/profiles")).json())["profiles"])


async def test_it_carries_on_where_it_was_in_another_browser_and_after_a_restart(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, made(tmp_path))
    assert (await (await client.get("/api/session")).json())["first"] is True
    assert await (await client.get("/api/first")).json() == START
    music = str(tmp_path / "music")
    now = await keep(client, folder=music, writable=True, mode="inplace", copy_to=None)
    assert now == {**START, "folder": music, "profile": now["profile"]}
    now = await keep(client, step="identify")
    await client.close()

    again = await aiohttp_client(made(tmp_path))
    assert (await again.get("/api/first")).status == 401
    await again.post("/api/login", json={"password": PASSWORD})
    assert (await (await again.get("/api/session")).json())["first"] is True
    assert await (await again.get("/api/first")).json() == now
    assert now["step"] == "identify"


async def test_its_profile_is_there_before_the_library_and_is_the_one_it_gets(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client = await started(aiohttp_client, made(tmp_path))
    assert await profiles(client) == []
    first = await keep(client, folder=str(tmp_path / "vinyl"))
    (profile,) = await profiles(client)
    assert (profile["id"], profile["name"], profile["players"]) == (
        first["profile"],
        "Vinyl",
        ["lyrion"],
    )
    # Another folder is the same profile under its name, and what was set in it stays.
    changed = f"/api/profiles/{profile['id']}/players"
    await client.post(changed, json={"players": ["lyrion", "plex"], "favour": None})
    await client.post(f"/api/matching?profile={profile['id']}", json={"sure": "apply"})
    second = await keep(client, folder=str(tmp_path / "music"))
    assert second["profile"] == first["profile"]

    # A clean copy too: the library is the new folder, under the old one's name.
    clean = str(tmp_path / "clean")
    await keep(client, mode="copy", copy_to=clean)
    body = {"folder": str(tmp_path / "music"), "mode": "copy", "copy_to": clean}
    response = await client.post("/api/libraries", json={**body, "profile": first["profile"]})
    assert response.status == 201
    library = (await response.json())["library"]
    assert (library["name"], library["folder"]) == ("Music", clean)
    assert library["profile"] == {"id": first["profile"], "name": "Music"}
    assert library["players"] == ["lyrion", "plex"]
    (profile,) = await profiles(client)
    assert (profile["name"], profile["sure"]) == ("Music", "apply")
    # First start is over, and nothing of it is left.
    assert (await (await client.get("/api/session")).json())["first"] is False
    assert (await client.get("/api/first")).status == 409
    assert (await client.post("/api/first", json={"step": "load"})).status == 409


@pytest.mark.parametrize(
    "body", [{"step": "password"}, {"mode": "burn"}, {"copy_to": 3}, {"folder": 3}, {"name": "x"}]
)
async def test_what_it_doesnt_ask_for_isnt_kept(
    aiohttp_client: ClientMaker, tmp_path: Path, body: dict[str, Any]
) -> None:
    client = await started(aiohttp_client, made(tmp_path))
    assert (await client.post("/api/first", json=body)).status in (400, 422)
    assert await (await client.get("/api/first")).json() == START


@pytest.fixture
async def linked(
    aiohttp_client: ClientMaker, aiohttp_server: ServerMaker, tmp_path: Path
) -> tuple[Client, AcoustID, list[str]]:
    acoustid, backs = AcoustID(), []

    async def handle(request: web.Request) -> web.Response:
        if request.match_info["method"] == "request_link":
            backs.append(str((await request.post()).get("return_url", "")))
        return await acoustid.handle(request)

    app = web.Application()
    app.router.add_post("/v2/user/{method}", handle)
    server = await aiohttp_server(app)
    client = await started(aiohttp_client, make_app(tmp_path, str(server.make_url("/v2/"))))
    return client, acoustid, backs


async def test_acoustid_sends_the_user_back_to_the_page_they_left(
    linked: tuple[Client, AcoustID, list[str]],
) -> None:
    client, _, backs = linked
    for back in ("http://curator.lan:8484/start", "https://music.example/settings"):
        assert (await client.post("/api/keys/acoustid/link", json={"back": back})).status == 200
    assert (await client.post("/api/keys/acoustid/link", json={})).status == 200
    assert backs == ["http://curator.lan:8484/start", "https://music.example/settings", ""]


@pytest.mark.parametrize(
    "back",
    [
        "javascript:alert(1)//start",
        "ftp://curator.lan/start",
        "/start",
        "http://curator.lan:8484/api/keys",
        "http://curator.lan:8484/start?next=1",
        "http://someone@curator.lan/start",
        "http://[curator/start",
        "http://" + "a" * 300 + "/start",
    ],
)
async def test_acoustid_sends_nobody_anywhere_else(
    linked: tuple[Client, AcoustID, list[str]], back: str
) -> None:
    client, _, backs = linked
    assert (await client.post("/api/keys/acoustid/link", json={"back": back})).status == 422
    assert backs == []


async def test_a_second_page_is_told_it_was_approved_too(
    linked: tuple[Client, AcoustID, list[str]],
) -> None:
    client, acoustid, _ = linked
    await client.post("/api/keys/acoustid/link", json={})
    acoustid.states[LINKED] = "approved"
    said = [await (await client.get("/api/keys/acoustid/link")).json() for _ in range(2)]
    assert said[0] == said[1] == {"state": "approved", "acoustid": {"set": True, "end": "8901"}}
    # Not once that key is gone.
    await client.post("/api/keys/acoustid/remove", json={})
    assert await (await client.get("/api/keys/acoustid/link")).json() == {"state": "none"}
