# SPDX-License-Identifier: GPL-3.0-or-later
"""The service over HTTP, with a stand-in for the built screens."""

from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered

from gexis_curator import __version__
from gexis_curator.access import Scrypt
from gexis_curator.app import SECURITY_HEADERS, create_app
from gexis_curator.config import Config

CHEAP = Scrypt(n=2**10)


async def never_breached(_password: str) -> bool:
    return False


ClientMaker = Callable[[web.Application], Awaitable[TestClient[web.Request, web.Application]]]


@pytest.fixture
def ui_dir(tmp_path: Path) -> Path:
    ui = tmp_path / "ui"
    (ui / "assets").mkdir(parents=True)
    (ui / "index.html").write_text("<!doctype html><title>shell</title>")
    (ui / "assets" / "app.js").write_text("console.log('app')")
    (ui / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("outside the screens")
    return ui


@pytest.fixture
async def client(
    aiohttp_client: ClientMaker, ui_dir: Path, tmp_path: Path
) -> TestClient[web.Request, web.Application]:
    (tmp_path / "config").mkdir()
    config = Config(port=8484, config_dir=tmp_path / "config", ui_dir=ui_dir)
    return await aiohttp_client(create_app(config, cost=CHEAP, breach_check=never_breached))


async def test_health(client: TestClient[web.Request, web.Application]) -> None:
    response = await client.get("/api/health")
    assert response.status == 200
    assert await answered(response) == {"status": "ok", "version": __version__}


@pytest.mark.parametrize("path", ["/", "/review", "/settings/libraries", "/index.html"])
async def test_screens_answer_every_page_path(
    client: TestClient[web.Request, web.Application], path: str
) -> None:
    response = await client.get(path)
    assert response.status == 200
    assert "<title>shell</title>" in await response.text()
    assert response.headers["Cache-Control"] == "no-cache"


async def test_built_files_are_served(client: TestClient[web.Request, web.Application]) -> None:
    assert await (await client.get("/assets/app.js")).text() == "console.log('app')"
    assert await (await client.get("/favicon.svg")).text() == "<svg/>"


@pytest.mark.parametrize(
    "path", ["/assets/../../secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt", "/..%2fsecret.txt"]
)
async def test_nothing_outside_the_screens_is_served(
    client: TestClient[web.Request, web.Application], path: str
) -> None:
    response = await client.get(path)
    assert "outside the screens" not in await response.text()


async def test_api_needs_a_login_before_anything_else(
    client: TestClient[web.Request, web.Application],
) -> None:
    response = await client.post("/api/nothing-here")
    assert response.status == 401
    assert await answered(response) == {"error": "login"}


@pytest.mark.parametrize("path", ["/", "/api/health", "/api/nothing-here", "/assets/missing.js"])
async def test_security_headers_on_every_response(
    client: TestClient[web.Request, web.Application], path: str
) -> None:
    response = await client.get(path)
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value


async def test_unbuilt_screens_say_so(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    config = Config(port=8484, config_dir=tmp_path / "config", ui_dir=tmp_path / "missing")
    client = await aiohttp_client(create_app(config, cost=CHEAP, breach_check=never_breached))
    response = await client.get("/")
    assert response.status == 503
    assert (await client.get("/api/health")).status == 200
