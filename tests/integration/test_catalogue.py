# SPDX-License-Identifier: GPL-3.0-or-later
"""The plugin catalogue over HTTP (Phase 9): a signed index read from a stand-in for
GitHub's release, refused when its signature or serial doesn't check out; plugins
installed, updated, withdrawn, blocked and removed from it."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from gexis_curator import catalogue, packages
from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.config import Config
from gexis_curator.outside import CLIENT_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
FIXTURES = Path(__file__).parents[1] / "plugins"
PASSWORD = "a fairly long test passphrase"


class Keys:
    """Throwaway signing keys, made with gpg as the catalogue's real one was."""

    def __init__(self, home: Path) -> None:
        self.home = home

    def make(self, name: str) -> tuple[str, str]:
        home = self.home / name
        home.mkdir(mode=0o700)
        gpg = ["gpg", "--homedir", str(home), "--batch", "--quiet", "--passphrase", ""]
        subprocess.run([*gpg, "--quick-gen-key", name, "ed25519", "sign", "never"], check=True)
        armoured = subprocess.run(
            [*gpg, "--armor", "--export", name], check=True, capture_output=True, text=True
        ).stdout
        return str(home), armoured

    @staticmethod
    def sign(home: str, data: bytes) -> bytes:
        return subprocess.run(
            ["gpg", "--homedir", home, "--batch", "--quiet", "--detach-sign", "--output", "-"],
            input=data,
            check=True,
            capture_output=True,
        ).stdout


@pytest.fixture(scope="module")
def keys(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, tuple[str, str]]]:
    made = Keys(tmp_path_factory.mktemp("gnupg"))
    found = {"good": made.make("catalogue"), "other": made.make("someone else")}
    yield found
    for home, _ in found.values():
        subprocess.run(["gpgconf", "--homedir", home, "--kill", "gpg-agent"], check=False)


def plugin_folder(root: Path, version: str, hosts: list[dict[str, Any]] | None = None) -> Path:
    folder = root / f"short-tracks-{version}"
    shutil.copytree(FIXTURES / "short-tracks", folder)
    manifest = json.loads((folder / "plugin.json").read_text())
    manifest.update(version=version, hosts=hosts or [])
    (folder / "plugin.json").write_text(json.dumps(manifest))
    return folder


class Release:
    """The stand-in for the catalogue's release: what it serves, signed or not."""

    def __init__(self, root: Path, key_home: str) -> None:
        self.root = root
        self.files: dict[str, bytes] = {}
        self.key_home = key_home
        self.serial = 0
        self.versions: list[dict[str, Any]] = []
        self.pulled: dict[str, str] = {}

    def add_version(self, version: str, **extra: Any) -> bytes:
        archive = packages.pack(plugin_folder(self.root, version))
        name = f"short-tracks-{version}.tar.gz"
        self.files[name] = archive
        entry = {
            "version": version,
            "url": f"PACKAGES/{name}",
            "sha256": hashlib.sha256(archive).hexdigest(),
            "size": len(archive),
            "contract": 1,
            "curator": "0.1.0",
            "kinds": ["report_check"],
            "hosts": [],
            **extra,
        }
        self.versions.append(entry)
        return archive

    def publish(self, serial: int | None = None, key_home: str | None = None) -> bytes:
        self.serial = serial if serial is not None else self.serial + 1
        listing = {
            "id": "short-tracks",
            "name": "Short tracks",
            "summary": "Lists tracks shorter than a length you set.",
            "author": "example-author",
            "source": "https://github.com/example-author/short-tracks",
            "licence": "GPL-3.0-or-later",
            "versions": self.versions,
            **self.pulled,
        }
        index = {
            "format": 1,
            "serial": self.serial,
            "date": "2026-12-16T00:00:00Z",
            "plugins": [listing],
        }
        data = json.dumps(index).encode()
        self.files["catalogue.json"] = data
        self.files[f"catalogue-{self.serial}.json.sig"] = Keys.sign(key_home or self.key_home, data)
        return data


@pytest.fixture
async def release(
    tmp_path: Path, keys: dict[str, tuple[str, str]]
) -> AsyncIterator[tuple[Release, str]]:
    served = Release(tmp_path / "authors", keys["good"][0])
    served.root.mkdir()

    async def handle(request: web.Request) -> web.Response:
        name = request.match_info["name"]
        if name not in served.files:
            return web.Response(status=404)
        return web.Response(body=served.files[name])

    app = web.Application()
    app.router.add_get("/index/{name}", handle)
    app.router.add_get("/packages/{name}", handle)
    server = TestServer(app)
    await server.start_server()
    base = str(server.make_url(""))
    yield served, base
    await server.close()


def fix_urls(served: Release, base: str) -> None:
    for version in served.versions:
        version["url"] = version["url"].replace("PACKAGES", base + "/packages")


@pytest.fixture
def config_dir(tmp_path: Path, keys: dict[str, tuple[str, str]]) -> Path:
    path = tmp_path / "config"
    (path / "plugins").mkdir(parents=True)
    (tmp_path / "key.asc").write_text(keys["good"][1])
    return path


async def start(aiohttp_client: ClientMaker, config_dir: Path, base: str) -> Client:
    config = Config(
        8484,
        config_dir,
        config_dir / "no-ui",
        catalogue_url=base + "/index/",
        catalogue_key=config_dir.parent / "key.asc",
    )
    app = create_app(
        config,
        cost=Scrypt(n=2**10),
        breach_check=lambda _p: _never(),
        intervals={"127.0.0.1": 0.0},
    )
    client = await aiohttp_client(app)
    if (
        await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    ).status != 200:
        assert (await client.post("/api/login", json={"password": PASSWORD})).status == 200
    return client


async def _never() -> bool:
    return False


async def read(client: Client) -> dict[str, Any]:
    response = await client.get("/api/catalogue?refresh=1")
    assert response.status == 200
    return dict(await response.json())


async def plugin(client: Client, plugin_id: str = "short-tracks") -> dict[str, Any] | None:
    listed = await (await client.get("/api/plugins")).json()
    return next((p for p in listed["plugins"] if p["id"] == plugin_id), None)


async def test_the_catalogue_needs_a_login(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    _, base = release
    config = Config(
        8484,
        config_dir,
        config_dir / "no-ui",
        catalogue_url=base + "/index/",
        catalogue_key=config_dir.parent / "key.asc",
    )
    client = await aiohttp_client(create_app(config, cost=Scrypt(n=2**10)))
    assert (await client.get("/api/catalogue")).status == 401
    assert (await client.post("/api/catalogue/install", json={"id": "x"})).status == 401


async def test_a_signed_catalogue_is_read_and_listed(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    served, base = release
    served.add_version("0.1.0")
    fix_urls(served, base)
    served.publish()
    client = await start(aiohttp_client, config_dir, base)
    shown = await read(client)
    assert shown["error"] is None and shown["serial"] == 1 and shown["read"]
    [tile] = shown["plugins"]
    assert tile | {"source": None} == {
        "id": "short-tracks",
        "name": "Short tracks",
        "summary": "Lists tracks shorter than a length you set.",
        "author": "example-author",
        "source": None,
        "licence": "GPL-3.0-or-later",
        "version": "0.1.0",
        "kinds": ["report_check"],
        "hosts": [],
        "contacts": "",
        "installed": None,
        "origin": None,
        "update": None,
        "ever": False,
    }


@pytest.mark.parametrize("how", ["another key", "a changed byte"])
async def test_a_copy_whose_signature_doesn_t_check_out_is_refused(
    aiohttp_client: ClientMaker,
    config_dir: Path,
    release: tuple[Release, str],
    keys: dict[str, tuple[str, str]],
    how: str,
) -> None:
    served, base = release
    served.add_version("0.1.0")
    fix_urls(served, base)
    served.publish()
    client = await start(aiohttp_client, config_dir, base)
    assert (await read(client))["serial"] == 1
    if how == "another key":
        served.publish(key_home=keys["other"][0])
    else:
        served.publish()
        data = served.files["catalogue.json"]
        served.files["catalogue.json"] = data.replace(b"tracks shorter", b"tracks SHORTER")
    shown = await read(client)
    assert shown["error"]["kind"] == "signature"
    assert shown["error"]["reason"] == (
        "The catalogue’s latest copy was refused: its signature doesn’t check out."
    )
    # The last good copy stays in use.
    assert shown["serial"] == 1 and [p["id"] for p in shown["plugins"]] == ["short-tracks"]


async def test_with_no_good_copy_nothing_is_listed(
    aiohttp_client: ClientMaker,
    config_dir: Path,
    release: tuple[Release, str],
    keys: dict[str, tuple[str, str]],
) -> None:
    served, base = release
    served.add_version("0.1.0")
    fix_urls(served, base)
    served.publish(key_home=keys["other"][0])
    client = await start(aiohttp_client, config_dir, base)
    shown = await read(client)
    assert shown["error"]["kind"] == "signature"
    assert (shown["serial"], shown["read"], shown["plugins"]) == (0, None, [])
    response = await client.post("/api/catalogue/install", json={"id": "short-tracks"})
    assert response.status == 409
    assert not (config_dir / "plugins" / "short-tracks").exists()


async def test_an_older_copy_is_refused(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    served, base = release
    served.add_version("0.1.0")
    fix_urls(served, base)
    served.publish(serial=5)
    client = await start(aiohttp_client, config_dir, base)
    assert (await read(client))["serial"] == 5
    served.publish(serial=4)
    shown = await read(client)
    assert shown["error"]["kind"] == "older" and shown["serial"] == 5


async def test_an_unreachable_catalogue_keeps_the_last_copy(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    served, base = release
    served.add_version("0.1.0")
    fix_urls(served, base)
    served.publish()
    client = await start(aiohttp_client, config_dir, base)
    await read(client)
    served.files.clear()
    shown = await read(client)
    assert shown["error"]["kind"] == "unreachable" and shown["serial"] == 1


async def test_install_update_and_remove(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    served, base = release
    served.add_version("0.1.0")
    fix_urls(served, base)
    served.publish()
    client = await start(aiohttp_client, config_dir, base)
    await read(client)
    response = await client.post("/api/catalogue/install", json={"id": "short-tracks"})
    assert response.status == 200
    shown = (await response.json())["plugin"]
    assert (shown["version"], shown["enabled"], shown["origin"]) == ("0.1.0", False, "catalogue")
    assert sorted(p.name for p in (config_dir / "plugins" / "short-tracks").iterdir()) == [
        "plugin.json",
        "short_tracks.py",
    ]
    assert [p.name for p in (config_dir / "plugins").iterdir()] == ["short-tracks"]
    # Switched on, with a setting: an update keeps both.
    assert (await client.post("/api/plugins/short-tracks/switch", json={"on": True})).status == 200
    await client.post("/api/plugins/short-tracks/settings", json={"key": "seconds", "value": 12})
    served.add_version("0.2.0")
    fix_urls(served, base)
    served.publish()
    tile = (await read(client))["plugins"][0]
    assert (tile["installed"], tile["version"], tile["update"], tile["ever"]) == (
        "0.1.0",
        "0.2.0",
        "0.2.0",
        True,
    )
    assert (await plugin(client) or {})["update"] == "0.2.0"
    response = await client.post("/api/catalogue/install", json={"id": "short-tracks"})
    shown = (await response.json())["plugin"]
    assert (shown["version"], shown["enabled"], shown["update"]) == ("0.2.0", True, None)
    assert next(s for s in shown["settings"] if s["key"] == "seconds")["value"] == 12
    # Removed: the folder goes, the settings stay for a reinstall, which arrives off.
    assert (await client.post("/api/plugins/short-tracks/remove", json={})).status == 200
    assert await plugin(client) is None
    assert not (config_dir / "plugins" / "short-tracks").exists()
    assert (await read(client))["plugins"][0]["ever"] is True
    response = await client.post("/api/catalogue/install", json={"id": "short-tracks"})
    shown = (await response.json())["plugin"]
    assert shown["enabled"] is False
    assert next(s for s in shown["settings"] if s["key"] == "seconds")["value"] == 12
    # Switched on, removed, and one of the same id placed by hand: it starts switched off.
    assert (await client.post("/api/plugins/short-tracks/switch", json={"on": True})).status == 200
    assert (await client.post("/api/plugins/short-tracks/remove", json={})).status == 200
    shutil.copytree(FIXTURES / "short-tracks", config_dir / "plugins" / "short-tracks")
    by_hand = await plugin(client) or {}
    assert (by_hand["origin"], by_hand["enabled"]) == ("hand", False)
    assert next(s for s in by_hand["settings"] if s["key"] == "seconds")["value"] == 12


async def test_the_daily_look_goes_on_after_a_failure(caplog: pytest.LogCaptureFixture) -> None:
    """A full disk at the wrong moment ended it until the next restart."""
    reads = 0

    class Stand:
        tried_at = read_at = None

        def clock(self) -> float:
            return 0.0

        async def read(self, _client: object) -> None:
            nonlocal reads
            reads += 1
            if reads == 2:
                raise OSError(28, "No space left on device")

    app: Any = {catalogue.CATALOGUE_KEY: Stand(), CLIENT_KEY: None}
    running = catalogue.daily(within=-1, pause=0.01)(app)
    await anext(running)
    for _ in range(200):
        if reads > 3:
            break
        await asyncio.sleep(0.01)
    await running.aclose()
    assert reads > 3
    assert [r.message for r in caplog.records] == ["Looking at the plugin catalogue failed"]


async def test_a_download_that_doesn_t_match_changes_nothing(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    served, base = release
    served.add_version("0.1.0")
    fix_urls(served, base)
    served.publish()
    served.files["short-tracks-0.1.0.tar.gz"] = packages.pack(plugin_folder(served.root, "0.1.9"))
    client = await start(aiohttp_client, config_dir, base)
    await read(client)
    response = await client.post("/api/catalogue/install", json={"id": "short-tracks"})
    assert response.status == 409
    assert (await response.json())["reason"] == (
        "The download didn’t match the checksum the catalogue lists. Nothing was changed."
    )
    assert list((config_dir / "plugins").iterdir()) == []


async def test_a_package_that_differs_from_its_listing_is_refused(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    served, base = release
    # The listing says it contacts nothing; its package names a host.
    archive = packages.pack(
        plugin_folder(served.root, "0.1.0", [{"host": "example.org", "per_second": 1}])
    )
    served.files["short-tracks-0.1.0.tar.gz"] = archive
    served.versions.append(
        {
            "version": "0.1.0",
            "url": base + "/packages/short-tracks-0.1.0.tar.gz",
            "sha256": hashlib.sha256(archive).hexdigest(),
            "size": len(archive),
            "contract": 1,
            "curator": "0.1.0",
            "kinds": ["report_check"],
            "hosts": [],
        }
    )
    served.publish()
    client = await start(aiohttp_client, config_dir, base)
    await read(client)
    response = await client.post("/api/catalogue/install", json={"id": "short-tracks"})
    assert response.status == 409
    assert "doesn’t say what its listing says" in (await response.json())["reason"]
    assert list((config_dir / "plugins").iterdir()) == []


async def test_a_plugin_added_by_hand_is_left_alone(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    served, base = release
    served.add_version("0.1.0")
    fix_urls(served, base)
    served.publish()
    shutil.copytree(FIXTURES / "short-tracks", config_dir / "plugins" / "mine")
    client = await start(aiohttp_client, config_dir, base)
    await read(client)
    assert (await plugin(client) or {})["origin"] == "hand"
    response = await client.post("/api/catalogue/install", json={"id": "short-tracks"})
    assert response.status == 409
    assert (await client.post("/api/plugins/short-tracks/remove", json={})).status == 409
    assert (config_dir / "plugins" / "mine" / "plugin.json").is_file()


async def test_withdrawn_and_blocked(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    served, base = release
    served.add_version("0.1.0")
    fix_urls(served, base)
    served.publish()
    client = await start(aiohttp_client, config_dir, base)
    await read(client)
    await client.post("/api/catalogue/install", json={"id": "short-tracks"})
    await client.post("/api/plugins/short-tracks/switch", json={"on": True})
    served.pulled = {"withdrawn": "Its author no longer looks after it."}
    served.publish()
    shown = await read(client)
    assert shown["plugins"] == []  # no longer offered
    row = await plugin(client) or {}
    assert (row["withdrawn"], row["blocked"], row["enabled"]) == (
        "Its author no longer looks after it.",
        None,
        True,
    )
    served.pulled = {"blocked": "Found to send more than it declares."}
    served.publish()
    await read(client)
    row = await plugin(client) or {}
    assert (row["blocked"], row["enabled"]) == ("Found to send more than it declares.", False)
    response = await client.post("/api/plugins/short-tracks/switch", json={"on": True})
    assert response.status == 409
    assert (await response.json())["reason"] == "Found to send more than it declares."
    plugins = client.app[catalogue.CATALOGUE_KEY].plugins
    assert plugins.running("report_check") == []
    # Withdrawn instead of blocked: it stays off until the user switches it on.
    served.pulled = {"withdrawn": "Its author no longer looks after it."}
    served.publish()
    await read(client)
    row = await plugin(client) or {}
    assert (row["blocked"], row["withdrawn"], row["enabled"]) == (
        None,
        "Its author no longer looks after it.",
        False,
    )
    assert (await client.post("/api/plugins/short-tracks/switch", json={"on": True})).status == 200
    # A blocked plugin can still be removed.
    assert (await client.post("/api/plugins/short-tracks/remove", json={})).status == 200


async def test_versions_this_curator_can_t_run_are_not_offered(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    served, base = release
    served.add_version("0.1.0")
    served.add_version("0.2.0", curator="9.0.0")
    served.add_version("0.3.0", contract=2)
    served.add_version("0.4.0", withdrawn="Broken on some files.")
    fix_urls(served, base)
    served.publish()
    client = await start(aiohttp_client, config_dir, base)
    assert (await read(client))["plugins"][0]["version"] == "0.1.0"


async def test_the_accepted_copy_is_kept_and_checked_again_at_start(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    served, base = release
    served.add_version("0.1.0")
    fix_urls(served, base)
    served.publish()
    client = await start(aiohttp_client, config_dir, base)
    await read(client)
    await client.close()
    served.files.clear()  # no reading at the next start: the kept copy is used
    client = await start(aiohttp_client, config_dir, base)
    shown = await (await client.get("/api/catalogue")).json()
    assert shown["serial"] == 1 and shown["plugins"]
    await client.close()
    kept = config_dir / "catalogue" / "catalogue.json"
    kept.write_bytes(kept.read_bytes().replace(b"tracks shorter", b"tracks SHORTER"))
    client = await start(aiohttp_client, config_dir, base)
    assert client.app[catalogue.CATALOGUE_KEY].index is None


def test_dearmor_gives_what_gpg_gives(tmp_path: Path, keys: dict[str, tuple[str, str]]) -> None:
    home, armoured = keys["good"]
    binary = subprocess.run(
        ["gpg", "--homedir", home, "--batch", "--dearmor"],
        input=armoured.encode(),
        check=True,
        capture_output=True,
    ).stdout
    assert catalogue.dearmor(armoured) == binary
    assert catalogue.dearmor(catalogue.KEY.read_text()) != b""


async def test_a_package_larger_than_one_read_is_installed_whole(
    aiohttp_client: ClientMaker, config_dir: Path, release: tuple[Release, str]
) -> None:
    """A body arrives in pieces: a package of 2 MB must be read to its end, not to the
    first piece (the notifier's package was refused so, 16 December 2026)."""
    served, base = release
    folder = plugin_folder(served.root, "0.1.0")
    (folder / "data.bin").write_bytes(os.urandom(2 * 1024 * 1024))
    archive = packages.pack(folder)
    served.files["short-tracks-0.1.0.tar.gz"] = archive
    served.versions.append(
        {
            "version": "0.1.0",
            "url": base + "/packages/short-tracks-0.1.0.tar.gz",
            "sha256": hashlib.sha256(archive).hexdigest(),
            "size": len(archive),
            "contract": 1,
            "curator": "0.1.0",
            "kinds": ["report_check"],
            "hosts": [],
        }
    )
    served.publish()
    client = await start(aiohttp_client, config_dir, base)
    await read(client)
    response = await client.post("/api/catalogue/install", json={"id": "short-tracks"})
    assert response.status == 200, await response.text()
    assert (config_dir / "plugins" / "short-tracks" / "data.bin").stat().st_size == 2 * 1024 * 1024
