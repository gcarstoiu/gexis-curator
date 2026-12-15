# SPDX-License-Identifier: GPL-3.0-or-later
"""The service over HTTP, with a stand-in for the built screens."""

from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient

from gexis_curator import __version__
from gexis_curator.app import SECURITY_HEADERS, create_app
from gexis_curator.config import Config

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
    config = Config(port=8484, config_dir=tmp_path / "config", ui_dir=ui_dir)
    return await aiohttp_client(create_app(config))


async def test_health(client: TestClient[web.Request, web.Application]) -> None:
    response = await client.get("/api/health")
    assert response.status == 200
    assert await response.json() == {"status": "ok", "version": __version__}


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


async def test_unknown_api_path_is_json_404(
    client: TestClient[web.Request, web.Application],
) -> None:
    response = await client.post("/api/nothing-here")
    assert response.status == 404
    assert await response.json() == {"error": "not found"}


@pytest.mark.parametrize("path", ["/", "/api/health", "/api/nothing-here", "/assets/missing.js"])
async def test_security_headers_on_every_response(
    client: TestClient[web.Request, web.Application], path: str
) -> None:
    response = await client.get(path)
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value


async def test_unbuilt_screens_say_so(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    config = Config(port=8484, config_dir=tmp_path / "config", ui_dir=tmp_path / "missing")
    client = await aiohttp_client(create_app(config))
    response = await client.get("/")
    assert response.status == 503
    assert (await client.get("/api/health")).status == 200
