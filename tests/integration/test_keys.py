# SPDX-License-Identifier: GPL-3.0-or-later
"""The AcoustID key over HTTP, against a stand-in for AcoustID (Phase 3, criterion 3)."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from answers_for_tests import answer as answered

from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.config import Config
from gexis_curator.keys import KEYS_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
ServerMaker = Callable[[web.Application], Awaitable[TestServer]]

APP_KEY = "APPKEYabc123"
PASTED = "PASTEDkey4567"
LINKED = "LINKEDkey8901"
# Noted as the run begins, which may be long before these tests.
SOON = datetime.now(UTC) + timedelta(days=1)


async def never_breached(_password: str) -> bool:
    return False


@dataclass
class AcoustID:
    """Answers as AcoustID's page documents, for the keys it is told about."""

    states: dict[str, str] = field(default_factory=lambda: {PASTED: "approved"})
    down: bool = False
    calls: list[str] = field(default_factory=list)

    async def handle(self, request: web.Request) -> web.Response:
        self.calls.append(request.match_info["method"])
        if self.down:
            return web.Response(status=503, text="busy")
        if request.headers.get("Acoustid-App-Key") != APP_KEY:
            return web.json_response({"status": "error", "error": {"code": 4}}, status=400)
        if request.match_info["method"] == "request_link":
            self.states[LINKED] = "pending"
            link = {
                "code": "C",
                "url": "https://acoustid.org/link?code=C",
                "expires": SOON.isoformat(),
            }
            return web.json_response({"status": "ok", "user": {"apikey": LINKED, "link": link}})
        state = self.states.get(request.headers.get("Acoustid-User-Key", ""), "unknown")
        return web.json_response(
            {"status": "ok", "key": {"state": state, "expires": SOON.isoformat()}}
        )


@pytest.fixture
async def fake(aiohttp_server: ServerMaker) -> tuple[AcoustID, str]:
    acoustid = AcoustID()
    app = web.Application()
    app.router.add_post("/v2/user/{method}", acoustid.handle)
    server = await aiohttp_server(app)
    return acoustid, str(server.make_url("/v2/"))


def make_app(config_dir: Path, api: str, app_key: str | None = APP_KEY) -> web.Application:
    config = Config(8484, config_dir, config_dir / "no-ui", acoustid_app_key=app_key)
    return create_app(
        config,
        cost=Scrypt(n=2**10),
        breach_check=never_breached,
        acoustid_api=api,
        # The stand-in for AcoustID needs no gap between requests.
        intervals={"127.0.0.1": 0.0},
    )


async def logged_in(aiohttp_client: ClientMaker, app: web.Application) -> Client:
    client = await aiohttp_client(app)
    password = "a fairly long test passphrase"
    response = await client.post("/api/setup", json={"password": password, "again": password})
    assert response.status == 200
    return client


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path, fake: tuple[AcoustID, str]) -> Client:
    return await logged_in(aiohttp_client, make_app(tmp_path, fake[1]))


async def shown(client: Client) -> dict[str, object]:
    return dict(await (await client.get("/api/keys")).json())


async def test_keys_need_a_login(
    aiohttp_client: ClientMaker, tmp_path: Path, fake: tuple[AcoustID, str]
) -> None:
    client = await aiohttp_client(make_app(tmp_path, fake[1]))
    assert (await client.get("/api/keys")).status == 401
    assert (await client.post("/api/keys/acoustid", json={"key": PASTED})).status == 401
    assert fake[0].calls == []


async def test_a_pasted_key_is_checked_then_kept(
    client: Client, fake: tuple[AcoustID, str]
) -> None:
    assert await shown(client) == {
        "acoustid": {"set": False, "end": None},
        "fanart": {"set": False, "end": None},
        "theaudiodb": {"set": False, "end": None},
        "linking": None,
    }
    response = await client.post("/api/keys/acoustid", json={"key": f"  {PASTED}\n"})
    assert response.status == 200
    assert await answered(response) == {"acoustid": {"set": True, "end": "4567"}}
    assert await shown(client) == {
        "acoustid": {"set": True, "end": "4567"},
        "fanart": {"set": False, "end": None},
        "theaudiodb": {"set": False, "end": None},
        "linking": None,
    }
    assert fake[0].calls == ["link_status"]


@pytest.mark.parametrize("key", ["", "has a space", "x" * 129, "naïve"])
async def test_what_cant_be_a_key_isnt_sent(
    client: Client, fake: tuple[AcoustID, str], key: str
) -> None:
    response = await client.post("/api/keys/acoustid", json={"key": key})
    assert (response.status, await answered(response)) == (422, {"error": "unknown"})
    assert fake[0].calls == []


async def test_a_key_acoustid_doesnt_know_is_refused(client: Client) -> None:
    response = await client.post("/api/keys/acoustid", json={"key": "NOTAKEY0000"})
    assert (response.status, await answered(response)) == (422, {"error": "unknown"})
    assert (await shown(client))["acoustid"] == {"set": False, "end": None}


async def test_acoustid_unreachable(client: Client, fake: tuple[AcoustID, str]) -> None:
    fake[0].down = True
    response = await client.post("/api/keys/acoustid", json={"key": PASTED})
    assert (response.status, await answered(response)) == (503, {"error": "unreachable"})
    response = await client.post("/api/keys/acoustid/link", json={})
    assert (response.status, await answered(response)) == (503, {"error": "unreachable"})


async def test_a_build_without_the_app_key_says_so(
    aiohttp_client: ClientMaker, tmp_path: Path, fake: tuple[AcoustID, str]
) -> None:
    client = await logged_in(aiohttp_client, make_app(tmp_path, fake[1], app_key=None))
    for path in ("/api/keys/acoustid", "/api/keys/acoustid/link"):
        body = {"key": PASTED} if path.endswith("acoustid") else {}
        response = await client.post(path, json=body)
        assert (response.status, await answered(response)) == (503, {"error": "unavailable"})
    assert fake[0].calls == []


async def test_remove(client: Client) -> None:
    await client.post("/api/keys/acoustid", json={"key": PASTED})
    response = await client.post("/api/keys/acoustid/remove", json={})
    assert await answered(response) == {"acoustid": {"set": False, "end": None}}


async def test_connect_waits_for_approval(client: Client, fake: tuple[AcoustID, str]) -> None:
    assert await (await client.get("/api/keys/acoustid/link")).json() == {"state": "none"}
    start = await (await client.post("/api/keys/acoustid/link", json={})).json()
    assert start == {"url": "https://acoustid.org/link?code=C", "expires": SOON.isoformat()}
    assert (await shown(client))["linking"] == start
    assert await (await client.get("/api/keys/acoustid/link")).json() == {
        "state": "pending",
        **start,
    }
    fake[0].states[LINKED] = "approved"
    approved = await (await client.get("/api/keys/acoustid/link")).json()
    assert approved == {"state": "approved", "acoustid": {"set": True, "end": "8901"}}
    assert await shown(client) == {
        "acoustid": {"set": True, "end": "8901"},
        "fanart": {"set": False, "end": None},
        "theaudiodb": {"set": False, "end": None},
        "linking": None,
    }


@pytest.mark.parametrize(
    ("answer", "state"), [("declined", "declined"), ("revoked", "expired"), ("unknown", "expired")]
)
async def test_connect_declined_or_gone(
    client: Client, fake: tuple[AcoustID, str], answer: str, state: str
) -> None:
    await client.post("/api/keys/acoustid/link", json={})
    fake[0].states[LINKED] = answer
    assert await (await client.get("/api/keys/acoustid/link")).json() == {"state": state}
    assert await shown(client) == {
        "acoustid": {"set": False, "end": None},
        "fanart": {"set": False, "end": None},
        "theaudiodb": {"set": False, "end": None},
        "linking": None,
    }


async def test_a_link_past_its_time_isnt_asked_about(
    client: Client, fake: tuple[AcoustID, str]
) -> None:
    await client.post("/api/keys/acoustid/link", json={})
    client.app[KEYS_KEY].clock = lambda: SOON
    calls = len(fake[0].calls)
    assert await (await client.get("/api/keys/acoustid/link")).json() == {"state": "expired"}
    assert len(fake[0].calls) == calls


async def test_a_key_is_entered_once(
    aiohttp_client: ClientMaker, tmp_path: Path, fake: tuple[AcoustID, str]
) -> None:
    first = await logged_in(aiohttp_client, make_app(tmp_path, fake[1]))
    await first.post("/api/keys/acoustid", json={"key": PASTED})
    second = await aiohttp_client(make_app(tmp_path, fake[1]))
    second.session.cookie_jar.update_cookies(
        first.session.cookie_jar.filter_cookies(first.make_url("/"))
    )
    assert (await shown(second))["acoustid"] == {"set": True, "end": "4567"}


async def test_no_key_reaches_a_response_or_a_log(
    client: Client, fake: tuple[AcoustID, str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    bodies = []
    for method, path, body in [
        ("post", "/api/keys/acoustid", {"key": PASTED}),
        ("post", "/api/keys/acoustid", {"key": "NOTAKEY0000"}),
        ("get", "/api/keys", None),
        ("post", "/api/keys/acoustid/link", {}),
        ("get", "/api/keys/acoustid/link", None),
    ]:
        response = (
            await getattr(client, method)(path, json=body)
            if body is not None
            else await getattr(client, method)(path)
        )
        bodies.append(await response.text())
    fake[0].down = True
    bodies.append(await (await client.get("/api/keys/acoustid/link")).text())
    for secret in (PASTED, LINKED, APP_KEY):
        assert not any(secret in body for body in bodies), secret
        assert secret not in caplog.text, secret


FANART = "FANARTkey2468"


@dataclass
class FanartTv:
    """Answers as fanart.tv did on 16 December 2026: 401 for a key it doesn't know."""

    down: bool = False
    keys: list[str] = field(default_factory=list)

    async def handle(self, request: web.Request) -> web.Response:
        key = request.headers.get("api-key", "")
        self.keys.append(key)
        assert "api_key" not in request.query, "the key goes in a header, never the address"
        if self.down:
            return web.Response(status=502, text="bad gateway")
        if key != FANART:
            return web.json_response({"error": "invalid API key"}, status=401)
        return web.json_response({"name": "The Beatles", "artistthumb": []})


async def test_a_fanart_key_is_checked_then_kept_and_removed(
    aiohttp_client: ClientMaker, aiohttp_server: ServerMaker, tmp_path: Path
) -> None:
    fanart = FanartTv()
    site = web.Application()
    site.router.add_get("/v3/music/{mbid}", fanart.handle)
    server = await aiohttp_server(site)
    config = Config(8484, tmp_path, tmp_path / "no-ui", acoustid_app_key=APP_KEY)
    app = create_app(
        config,
        cost=Scrypt(n=2**10),
        breach_check=never_breached,
        fanart_api=str(server.make_url("/v3/")),
        intervals={"127.0.0.1": 0.0},
    )
    client = await logged_in(aiohttp_client, app)
    wrong = await client.post("/api/keys/fanart", json={"key": "not-a-key"})
    assert (wrong.status, await answered(wrong)) == (422, {"error": "unknown"})
    assert (await shown(client))["fanart"] == {"set": False, "end": None}
    fanart.down = True
    busy = await client.post("/api/keys/fanart", json={"key": FANART})
    assert (busy.status, await answered(busy)) == (503, {"error": "unreachable"})
    fanart.down = False
    right = await client.post("/api/keys/fanart", json={"key": f" {FANART} "})
    assert (right.status, await answered(right)) == (200, {"fanart": {"set": True, "end": "2468"}})
    assert (await shown(client))["fanart"] == {"set": True, "end": "2468"}
    assert app[KEYS_KEY].keys.get("fanart") == FANART
    removed = await client.post("/api/keys/fanart/remove", json={})
    assert await answered(removed) == {"fanart": {"set": False, "end": None}}
    assert fanart.keys == ["not-a-key", FANART, FANART]


ADB = "ADBkey1357"


async def test_a_paid_theaudiodb_key_is_checked_then_kept(
    aiohttp_client: ClientMaker, aiohttp_server: ServerMaker, tmp_path: Path
) -> None:
    sent: list[str] = []

    async def lookup(request: web.Request) -> web.Response:
        key = request.headers.get("X-API-KEY", "")
        sent.append(key)
        if key != ADB:
            # As TheAudioDB's v2 answered the free test key on 16 December 2026.
            return web.json_response({"Message": "Invalid Premium API key"}, status=400)
        return web.json_response({"lookup": [{"strArtist": "The Beatles"}]})

    site = web.Application()
    site.router.add_get("/api/v2/json/lookup/artist_mb/{mbid}", lookup)
    server = await aiohttp_server(site)
    config = Config(8484, tmp_path, tmp_path / "no-ui", acoustid_app_key=APP_KEY)
    app = create_app(
        config, cost=Scrypt(n=2**10), breach_check=never_breached, intervals={"127.0.0.1": 0.0}
    )
    app[KEYS_KEY].theaudiodb_api = str(server.make_url("/api/v2/json/"))
    client = await logged_in(aiohttp_client, app)
    free = await client.post("/api/keys/theaudiodb", json={"key": "123"})
    assert (free.status, await answered(free)) == (422, {"error": "unknown"})
    paid = await client.post("/api/keys/theaudiodb", json={"key": ADB})
    assert await answered(paid) == {"theaudiodb": {"set": True, "end": "1357"}}
    assert (await shown(client))["theaudiodb"] == {"set": True, "end": "1357"}
    assert sent == ["123", ADB]
    removed = await client.post("/api/keys/theaudiodb/remove", json={})
    assert await answered(removed) == {"theaudiodb": {"set": False, "end": None}}
