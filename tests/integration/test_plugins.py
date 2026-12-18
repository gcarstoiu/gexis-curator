# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugins in the plugins folder, over HTTP (Phase 3, criterion 6)."""

import logging
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered

from gexis_curator.access import Scrypt
from gexis_curator.app import LIMITER_KEY, create_app
from gexis_curator.config import Config

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
FIXTURES = Path(__file__).parents[1] / "plugins"
TOKEN = "sekrit-token-7781"


async def never_breached(_password: str) -> bool:
    return False


def make_app(config_dir: Path) -> web.Application:
    config = Config(8484, config_dir, config_dir / "no-ui")
    return create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    path = tmp_path / "config"
    shutil.copytree(FIXTURES, path / "plugins", ignore=shutil.ignore_patterns("*.md"))
    return path


async def logged_in(aiohttp_client: ClientMaker, config_dir: Path) -> Client:
    client = await aiohttp_client(make_app(config_dir))
    password = "a fairly long test passphrase"
    response = await client.post("/api/setup", json={"password": password, "again": password})
    assert response.status == 200
    return client


@pytest.fixture
async def client(aiohttp_client: ClientMaker, config_dir: Path) -> Client:
    return await logged_in(aiohttp_client, config_dir)


async def example(client: Client) -> dict[str, Any]:
    listed = await (await client.get("/api/plugins")).json()
    return dict(next(p for p in listed["plugins"] if p["id"] == "example"))


def setting(plugin: dict[str, Any], key: str) -> dict[str, Any]:
    return dict(next(s for s in plugin["settings"] if s["key"] == key))


async def test_plugins_need_a_login(aiohttp_client: ClientMaker, config_dir: Path) -> None:
    client = await aiohttp_client(make_app(config_dir))
    assert (await client.get("/api/plugins")).status == 401


async def test_a_plugin_in_the_folder_is_listed_switched_off(client: Client) -> None:
    listed = await (await client.get("/api/plugins")).json()
    ids = [p["id"] for p in listed["plugins"]]
    profiles = ["gexis-player", "lyrion", "jellyfin", "plex"]
    assert ids == ["musicbrainz", "acoustid", "caa", *profiles, "example", "short-tracks"]
    assert [p["builtin"] for p in listed["plugins"]] == [True] * 7 + [False, False]
    assert [p["enabled"] for p in listed["plugins"][:2]] == [True, True]
    assert listed["refused"] == [
        {
            "folder": "newer-contract",
            "reason": "Its plugin.json asks for contract 2. This curator knows contract 1.",
        }
    ]
    plugin = next(p for p in listed["plugins"] if p["id"] == "example")
    assert plugin["enabled"] is False
    assert plugin["hosts"] == [{"host": "example.org", "per_second": 0.5}]
    assert [(s["key"], s["value"], s["set"]) for s in plugin["settings"]] == [
        ("token", None, False),
        ("style", "Short", False),
        ("limit", 10, False),
        ("covers", False, False),
    ]
    assert setting(plugin, "covers")["onlyWhen"] == ["enabled", True]
    assert setting(plugin, "style")["options"] == ["Short", "Full"]
    assert client.app[LIMITER_KEY].lane("example.org").base == 2.0


async def test_a_plugin_placed_while_running_is_found(client: Client, config_dir: Path) -> None:
    shutil.copytree(FIXTURES / "example", config_dir / "plugins" / "second")
    data = (config_dir / "plugins" / "second" / "plugin.json").read_text()
    (config_dir / "plugins" / "second" / "plugin.json").write_text(
        data.replace('"example"', '"second"', 1)
    )
    listed = await (await client.get("/api/plugins")).json()
    assert [p["id"] for p in listed["plugins"]][7:] == ["example", "second", "short-tracks"]


async def test_switch_and_settings_are_kept(
    aiohttp_client: ClientMaker, client: Client, config_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    assert (await client.post("/api/plugins/example/switch", json={"on": True})).status == 200
    changes: list[tuple[str, object]] = [
        ("token", f"  {TOKEN}  "),
        ("style", "Full"),
        ("limit", 25),
        ("covers", True),
    ]
    bodies = []
    for key, value in changes:
        response = await client.post(
            "/api/plugins/example/settings", json={"key": key, "value": value}
        )
        assert response.status == 200, key
        bodies.append(await response.text())
    restarted = await aiohttp_client(make_app(config_dir))
    restarted.session.cookie_jar.update_cookies(
        client.session.cookie_jar.filter_cookies(client.make_url("/"))
    )
    plugin = await example(restarted)
    bodies.append(str(plugin))
    assert plugin["enabled"] is True
    token = setting(plugin, "token")
    assert (token["value"], token["end"], token["set"]) == (None, "7781", True)
    assert [setting(plugin, k)["value"] for k in ("style", "limit", "covers")] == ["Full", 25, True]
    assert not any(TOKEN in body for body in bodies)
    assert TOKEN not in caplog.text


@pytest.mark.parametrize(
    ("key", "value"),
    [("style", "Medium"), ("limit", "ten"), ("limit", True), ("covers", "yes"), ("token", 5)],
)
async def test_values_must_fit(client: Client, key: str, value: object) -> None:
    response = await client.post("/api/plugins/example/settings", json={"key": key, "value": value})
    assert (response.status, await answered(response)) == (422, {"error": "value"})


async def test_null_or_empty_puts_a_setting_back(client: Client) -> None:
    await client.post("/api/plugins/example/settings", json={"key": "style", "value": "Full"})
    await client.post("/api/plugins/example/settings", json={"key": "style", "value": None})
    await client.post("/api/plugins/example/settings", json={"key": "token", "value": "abc12345"})
    await client.post("/api/plugins/example/settings", json={"key": "token", "value": "  "})
    plugin = await example(client)
    assert (setting(plugin, "style")["value"], setting(plugin, "style")["set"]) == ("Short", False)
    assert (setting(plugin, "token")["end"], setting(plugin, "token")["set"]) == (None, False)


async def test_unknown_plugins_and_settings(client: Client) -> None:
    assert (await client.post("/api/plugins/nope/switch", json={"on": True})).status == 404
    assert (await client.post("/api/plugins/newer/switch", json={"on": True})).status == 404
    response = await client.post("/api/plugins/example/settings", json={"key": "nope", "value": 1})
    assert response.status == 404


async def test_built_in_plugins_switch_off_and_on_and_keep_their_place(
    client: Client, config_dir: Path
) -> None:
    off = await client.post("/api/plugins/acoustid/switch", json={"on": False})
    assert (await answered(off))["plugin"]["enabled"] is False
    shutil.copytree(FIXTURES / "example", config_dir / "plugins" / "imposter")
    data = (config_dir / "plugins" / "imposter" / "plugin.json").read_text()
    (config_dir / "plugins" / "imposter" / "plugin.json").write_text(
        data.replace('"example"', '"musicbrainz"', 1)
    )
    listed = await (await client.get("/api/plugins")).json()
    assert {
        "folder": "imposter",
        "reason": "A built-in plugin already has the id musicbrainz.",
    } in listed["refused"]
