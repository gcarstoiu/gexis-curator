# SPDX-License-Identifier: GPL-3.0-or-later
"""First start, log in and log out over HTTP (decisions 0019, 0026, 0027, 0028)."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from aiohttp import ClientResponse, web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered

from gexis_curator.access import ACCESS_KEY, COOKIE, COOKIE_MAX_AGE, Scrypt
from gexis_curator.app import SECURITY_HEADERS, create_app
from gexis_curator.config import Config

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]

GOOD = "a fairly long test passphrase"
BREACHED = "breached but long enough"


async def stand_in_check(password: str) -> bool:
    return password == BREACHED


def make_app(config_dir: Path) -> web.Application:
    config = Config(port=8484, config_dir=config_dir, ui_dir=config_dir / "no-ui")
    return create_app(config, cost=Scrypt(n=2**10), breach_check=stand_in_check)


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    path = tmp_path / "config"
    path.mkdir()
    return path


@pytest.fixture
async def client(aiohttp_client: ClientMaker, config_dir: Path) -> Client:
    return await aiohttp_client(make_app(config_dir))


async def state(client: Client) -> str:
    return str((await (await client.get("/api/session")).json())["state"])


async def set_password(
    client: Client, password: str = GOOD, again: str | None = None
) -> ClientResponse:
    return await client.post("/api/setup", json={"password": password, "again": again or password})


async def test_first_start_asks_for_a_password(client: Client) -> None:
    assert await state(client) == "setup"


@pytest.mark.parametrize(
    ("password", "again", "answer"),
    [
        ("only nine", "only nine", {"error": "short", "length": 9}),
        ("fourteen chars", "fourteen chars", {"error": "short", "length": 14}),
        (GOOD, GOOD + "!", {"error": "differ"}),
        (BREACHED, BREACHED, {"error": "breached"}),
    ],
)
async def test_refused_passwords(
    client: Client, password: str, again: str, answer: dict[str, object]
) -> None:
    response = await set_password(client, password, again)
    assert response.status == 422
    assert await answered(response) == answer
    assert await state(client) == "setup"


async def test_fifteen_characters_are_enough_and_long_ones_work(client: Client) -> None:
    assert (await set_password(client, "fifteen chars!!")).status == 200


async def test_setting_the_password_logs_in(client: Client, config_dir: Path) -> None:
    response = await set_password(client)
    assert response.status == 200
    assert await answered(response) == {"state": "in"}
    cookie = response.cookies[COOKIE]
    assert cookie["httponly"]
    assert cookie["samesite"] == "Strict"
    assert cookie["max-age"] == str(COOKIE_MAX_AGE)
    assert cookie["path"] == "/"
    assert await state(client) == "in"
    assert (config_dir / "password").is_file()


async def test_the_password_is_set_only_once(client: Client) -> None:
    await set_password(client)
    response = await set_password(client, "another long passphrase")
    assert response.status == 409
    client.session.cookie_jar.clear()
    assert (await client.post("/api/login", json={"password": GOOD})).status == 200


async def test_log_out_and_in(client: Client) -> None:
    await set_password(client)
    assert (await client.post("/api/logout")).status == 200
    assert await state(client) == "login"
    assert (await client.post("/api/logout")).status == 401
    wrong = await client.post("/api/login", json={"password": "not the password at all"})
    assert wrong.status == 401
    assert await answered(wrong) == {"error": "wrong"}
    right = await client.post("/api/login", json={"password": GOOD})
    assert right.status == 200
    assert await state(client) == "in"


async def test_fifth_wrong_password_starts_the_wait(client: Client) -> None:
    await set_password(client)
    await client.post("/api/logout")
    now = [1000.0]
    client.app[ACCESS_KEY].throttle.clock = lambda: now[0]
    for _ in range(4):
        assert (
            await client.post("/api/login", json={"password": "wrong but long enough"})
        ).status == 401
    fifth = await client.post("/api/login", json={"password": "wrong but long enough"})
    assert fifth.status == 429
    assert await answered(fifth) == {"error": "wait", "seconds": 30}
    assert (await (await client.get("/api/session")).json()) == {"state": "login", "wait": 30}
    # Even the right password waits.
    early = await client.post("/api/login", json={"password": GOOD})
    assert early.status == 429
    now[0] += 30
    assert (await client.post("/api/login", json={"password": GOOD})).status == 200


async def test_a_login_survives_a_restart(aiohttp_client: ClientMaker, config_dir: Path) -> None:
    first = await aiohttp_client(make_app(config_dir))
    response = await set_password(first)
    token = response.cookies[COOKIE].value
    second = await aiohttp_client(make_app(config_dir))
    second.session.cookie_jar.update_cookies({COOKIE: token})
    assert await state(second) == "in"


async def test_a_new_password_ends_every_login(client: Client, config_dir: Path) -> None:
    await set_password(client)
    (config_dir / "password").unlink()
    assert await state(client) == "setup"
    old = client.session.cookie_jar.filter_cookies(client.make_url("/"))[COOKIE].value
    await set_password(client, "a different long passphrase")
    assert not client.app[ACCESS_KEY].sessions.valid(old)


@pytest.mark.parametrize(
    ("kwargs", "status"),
    [
        ({"data": "password=x"}, 415),
        ({"data": "{not json", "headers": {"Content-Type": "application/json"}}, 400),
        ({"json": ["a list"]}, 400),
        ({"json": {"password": GOOD}}, 400),
        ({"json": {"password": GOOD, "again": GOOD, "extra": 1}}, 400),
        ({"json": {"password": 123456789012345, "again": GOOD}}, 400),
    ],
)
async def test_bodies_are_checked(client: Client, kwargs: dict[str, object], status: int) -> None:
    response = await client.post("/api/setup", **kwargs)  # type: ignore[arg-type]
    assert response.status == status
    assert (await answered(response))["error"] == "body"
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value
    assert await state(client) == "setup"


async def change(
    client: Client, current: str, password: str, again: str | None = None
) -> ClientResponse:
    body = {"current": current, "password": password, "again": again or password}
    return await client.post("/api/password", json=body)


async def test_changing_the_password(
    aiohttp_client: ClientMaker, client: Client, config_dir: Path
) -> None:
    await set_password(client)
    other = await aiohttp_client(make_app(config_dir))
    assert (await other.post("/api/login", json={"password": GOOD})).status == 200
    response = await change(client, GOOD, "a brand new long passphrase")
    assert (response.status, await answered(response)) == (200, {"state": "in"})
    assert response.cookies[COOKIE]["max-age"] == str(COOKIE_MAX_AGE)
    assert await state(client) == "in"
    assert await state(other) == "login"
    client.session.cookie_jar.clear()
    assert (await client.post("/api/login", json={"password": GOOD})).status == 401
    assert (
        await client.post("/api/login", json={"password": "a brand new long passphrase"})
    ).status == 200


@pytest.mark.parametrize(
    ("current", "password", "again", "status", "answer"),
    [
        ("not the password at all", GOOD + "x", None, 403, {"error": "wrong"}),
        (GOOD, "only eleven", None, 422, {"error": "short", "length": 11}),
        (GOOD, GOOD + "x", GOOD + "y", 422, {"error": "differ"}),
        (GOOD, BREACHED, None, 422, {"error": "breached"}),
    ],
)
async def test_changes_refused(
    client: Client,
    current: str,
    password: str,
    again: str | None,
    status: int,
    answer: dict[str, object],
) -> None:
    await set_password(client)
    response = await change(client, current, password, again)
    assert (response.status, await answered(response)) == (status, answer)
    assert await state(client) == "in"
    client.session.cookie_jar.clear()
    assert (await client.post("/api/login", json={"password": GOOD})).status == 200


async def test_wrong_current_passwords_share_the_wait_with_log_in(client: Client) -> None:
    await set_password(client)
    now = [1000.0]
    client.app[ACCESS_KEY].throttle.clock = lambda: now[0]
    for _ in range(4):
        assert (await change(client, "wrong but long enough", GOOD)).status == 403
    fifth = await change(client, "wrong but long enough", GOOD)
    assert (fifth.status, await answered(fifth)) == (429, {"error": "wait", "seconds": 30})
    assert (await change(client, GOOD, "a brand new long passphrase")).status == 429


async def test_changing_needs_a_login(client: Client) -> None:
    await set_password(client)
    client.session.cookie_jar.clear()
    assert (await change(client, GOOD, "a brand new long passphrase")).status == 401


# At home without the password (decision 0033). The test client connects from 127.0.0.1,
# which is home.


async def test_the_password_is_asked_at_home_unless_turned_off(client: Client) -> None:
    await set_password(client)
    shown = await (await client.get("/api/session")).json()
    assert shown == {
        "state": "in",
        "home": False,
        "askAtHome": True,
        "address": "127.0.0.1",
        "first": True,
    }
    await client.post("/api/logout")
    assert await state(client) == "login"
    assert (await client.get("/api/libraries")).status == 401


async def test_stopping_asking_needs_the_password_and_asking_again_doesn_t(
    client: Client,
) -> None:
    await set_password(client)
    wrong = await client.post("/api/access/home", json={"ask": False, "password": "not it at all"})
    assert (wrong.status, await answered(wrong)) == (403, {"error": "wrong"})
    missing = await client.post("/api/access/home", json={"ask": False})
    assert missing.status == 403
    right = await client.post("/api/access/home", json={"ask": False, "password": GOOD})
    assert (right.status, await answered(right)) == (200, {"askAtHome": False})
    await client.post("/api/logout")
    # Logged out, but at home: let in, with nothing to log out of.
    shown = await (await client.get("/api/session")).json()
    assert (shown["state"], shown["home"], shown["askAtHome"]) == ("in", True, False)
    assert (await client.get("/api/libraries")).status == 200
    # Through a reverse proxy, never: it makes every visitor look local.
    for header in ("X-Forwarded-For", "Forwarded", "X-Real-IP", "Via"):
        proxied = {header: "203.0.113.9"}
        assert (await client.get("/api/libraries", headers=proxied)).status == 401, header
        shown = await (await client.get("/api/session", headers=proxied)).json()
        assert shown["state"] == "login", header
    # Asking again takes effect at once, with no password.
    again = await client.post("/api/access/home", json={"ask": True})
    assert again.status == 200
    assert await state(client) == "login"
    assert (await client.get("/api/libraries")).status == 401


async def test_the_setting_needs_a_login(client: Client) -> None:
    await set_password(client)
    await client.post("/api/logout")
    response = await client.post("/api/access/home", json={"ask": False, "password": GOOD})
    assert response.status == 401


async def test_first_start_is_never_skipped(client: Client) -> None:
    client.app[ACCESS_KEY].settings.put("access.ask_at_home", False)  # type: ignore[union-attr]
    assert await state(client) == "setup"
    assert (await client.get("/api/libraries")).status == 401


@pytest.mark.parametrize(
    ("remote", "home"),
    [
        ("192.168.1.20", True),
        ("10.1.2.3", True),
        ("172.20.0.5", True),
        ("127.0.0.1", True),
        ("::1", True),
        ("fd12:3456::1", True),
        ("fe80::1", True),
        ("::ffff:192.168.1.2", True),
        ("172.32.0.1", False),
        ("100.64.1.1", False),
        ("8.8.8.8", False),
        ("2001:db8::1", False),
        ("not an address", False),
    ],
)
def test_what_counts_as_home(remote: str, home: bool) -> None:
    from aiohttp.test_utils import make_mocked_request

    from gexis_curator.access import at_home

    request = make_mocked_request("GET", "/api/session").clone(remote=remote)
    assert at_home(request) is home


# Under which name the curator is called, and from whose page a change comes (rc.31 findings).
# A web page made for it can have its own name lead to the curator's address, and is then,
# for the browser, a page of the curator.

HOME = (
    "192.168.1.20:8484",
    "8.8.8.8",
    "[fd12:3456::1]:8484",
    "[fe80::1%25eth0]:8484",
    "localhost:8484",
    "NAS:8484",
    "curator",
    "nas.local",
    "nas.local.:8484",
    "nas.lan",
    "nas.home",
    "nas.home.arpa",
    "nas.internal",
    "nas.fritz.box:8484",
)
OTHER = (
    "rebound.example.net:8484",
    "curator.example.net",
    "local.example.net",
    "nas.notfritz.box",
    "fritz.box.example.net",
    "192.168.1.20.example.net",
    "[bad",
)


@pytest.mark.parametrize(
    ("host", "home"),
    [*((h, True) for h in HOME), *((h, False) for h in OTHER)],
)
async def test_without_a_password_only_under_an_address_or_a_home_name(
    client: Client, host: str, home: bool
) -> None:
    await set_password(client)
    await client.post("/api/access/home", json={"ask": False, "password": GOOD})
    await client.post("/api/logout")
    under = {"Host": host}
    shown = await (await client.get("/api/session", headers=under)).json()
    asked = await client.get("/api/libraries", headers=under)
    checked = await client.post("/api/access/home", json={"ask": True}, headers=under)
    if home:
        assert (shown["state"], shown["home"]) == ("in", True)
        assert (asked.status, checked.status) == (200, 200)
        return
    # The page says why it asks; with the password it opens under this name too.
    assert shown == {"state": "login", "otherName": True}
    assert (asked.status, checked.status) == (401, 401)
    assert (await client.post("/api/login", json={"password": GOOD}, headers=under)).status == 200
    assert (await client.get("/api/libraries", headers=under)).status == 200


async def test_asking_everywhere_or_from_outside_says_nothing_of_the_name(client: Client) -> None:
    await set_password(client)
    under = {"Host": "curator.example.net"}
    assert (await client.get("/api/libraries", headers=under)).status == 200  # logged in
    await client.post("/api/logout")
    assert await (await client.get("/api/session", headers=under)).json() == {"state": "login"}
    await client.post("/api/login", json={"password": GOOD})
    await client.post("/api/access/home", json={"ask": False, "password": GOOD})
    await client.post("/api/logout")
    # Through a proxy: never told that a device at home gets in without it.
    proxied = {**under, "X-Forwarded-For": "203.0.113.9"}
    assert await (await client.get("/api/session", headers=proxied)).json() == {"state": "login"}


async def test_first_start_only_under_an_address_or_a_home_name(client: Client) -> None:
    under = {"Host": "rebound.example.net:8484"}
    shown = await (await client.get("/api/session", headers=under)).json()
    assert shown == {"state": "login", "otherName": True}
    body = {"password": GOOD, "again": GOOD}
    for path, sent in (("/api/setup", body), ("/api/login", {"password": GOOD})):
        refused = await client.post(path, json=sent, headers=under)
        assert (refused.status, (await refused.json())["error"]) == (403, "name")
    assert await state(client) == "setup"
    assert (await client.post("/api/setup", json=body, headers={"Host": "nas.lan"})).status == 200


@pytest.mark.parametrize(
    ("headers", "taken"),
    [
        ({}, True),  # a program, not a web page: no browser leaves these out
        ({"Origin": "http://nas.lan:8484"}, True),
        ({"Origin": "https://NAS.lan:8484"}, True),
        ({"Sec-Fetch-Site": "same-origin", "Origin": "https://curator.example.net"}, True),
        # The curator's own page, behind a proxy that passes another name on.
        ({"Origin": "http://curator.example.net", "X-Curator": "1"}, True),
        ({"Origin": "http://evil.example.net"}, False),
        ({"Origin": "http://nas.lan:9000"}, False),
        ({"Origin": "null"}, False),
        ({"Origin": "http://["}, False),
        ({"Sec-Fetch-Site": "cross-site"}, False),
        ({"Sec-Fetch-Site": "same-site", "Origin": "http://nas.lan:9000"}, False),
    ],
)
async def test_changes_come_only_from_the_curators_own_pages(
    client: Client, headers: dict[str, str], taken: bool
) -> None:
    await set_password(client)
    await client.post("/api/access/home", json={"ask": False, "password": GOOD})
    for logged_in in (True, False):
        if not logged_in:
            client.session.cookie_jar.clear()
        sent = {"Host": "nas.lan:8484", **headers}
        answer = await client.post("/api/logout", headers=sent)
        assert answer.status == (200 if taken else 403), logged_in
        if not taken:
            assert (await answer.json())["error"] == "page"
        # Reading stays as it was: a browser lets no other page have what it reads.
        assert (await client.get("/api/libraries", headers=sent)).status == 200


async def test_the_address_the_curator_sees(client: Client) -> None:
    await set_password(client)

    async def seen(**headers: str) -> object:
        return (await (await client.get("/api/session", headers=headers)).json())["address"]

    assert await seen() == "127.0.0.1"
    # Behind a proxy that says for whom it asks: the last it names, which it saw itself.
    assert await seen(**{"X-Forwarded-For": "10.9.9.9, 203.0.113.9"}) == "203.0.113.9"
    assert await seen(**{"X-Forwarded-For": "<b>"}) == "127.0.0.1"


async def test_the_wait_holds_for_tries_sent_at_the_same_time(client: Client) -> None:
    await set_password(client)
    await client.post("/api/logout")
    access = client.app[ACCESS_KEY]
    compared: list[str] = []
    matches = access.password.matches

    def counted(password: str) -> bool:
        compared.append(password)
        return matches(password)

    access.password.matches = counted  # type: ignore[method-assign]
    tries = [f"wrong but long enough {n}" for n in range(39)]
    sent = [client.post("/api/login", json={"password": p}) for p in [*tries, GOOD]]
    answers = await asyncio.gather(*sent)
    assert len(compared) == 5
    assert sorted(a.status for a in answers) == [401] * 4 + [429] * 36
    # The other two ways to try the password look at the same wait.
    access.throttle.right()
    client.session.cookie_jar.update_cookies({COOKIE: access.sessions.start()})
    body = {"current": tries[0], "password": GOOD, "again": GOOD}
    sent = [client.post("/api/password", json=body) for _ in range(9)]
    sent += [client.post("/api/access/home", json={"ask": False, "password": "x"}) for _ in "123"]
    assert sorted(a.status for a in await asyncio.gather(*sent)) == [403] * 4 + [429] * 8
    assert len(compared) == 10
    said = await (await client.get("/api/diagnostics/log", params={"q": "access"})).json()
    assert [(e["level"], e["message"]) for e in said["entries"][:2]] == [
        ("warning", "Wrong passwords were tried, 5 in a row: each try now waits 30 seconds"),
        ("info", "A wrong password was tried"),
    ]


async def test_a_password_file_that_cant_be_read_is_said(
    client: Client, config_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    await set_password(client)
    await client.post("/api/logout")
    (config_dir / "password").chmod(0)
    for _ in range(6):
        answer = await client.post("/api/login", json={"password": GOOD})
        assert (answer.status, (await answer.json())["error"]) == (503, "unreadable")
    assert "chmod -R u+rwX password\n" in capsys.readouterr().err
    (config_dir / "password").chmod(0o600)
    assert (await client.post("/api/login", json={"password": GOOD})).status == 200
