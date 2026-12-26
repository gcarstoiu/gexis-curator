# SPDX-License-Identifier: GPL-3.0-or-later
"""The plugin catalogue (Phase 9, decision 0030).

The catalogue is a signed index of reviewed plugin listings, published on the release
`index` of gcarstoiu/gexis-curator-plugins as `catalogue.json` with its signature,
`catalogue-<serial>.json.sig`. The service reads it when the Plugins page opens (at most
hourly, unless asked to read again) and once a day, so a plugin the catalogue blocks is
switched off on servers whose page nobody opens.

A copy is accepted only if its signature checks out against the key the curator
carries (`catalogue-key.asc`, checked with gpgv) and its serial is not lower than the
copy already accepted. A refused copy is kept out, the reason is kept for the screens,
and the last good copy stays in use.

Installing downloads the newest version this curator can run, compares its size and
SHA-256 with the listing, checks the package as the catalogue's own check does
(packages.py), and only then puts it in the plugins folder, under the plugin's id.
A plugin arrives switched off. Updating replaces the folder and keeps the switch and
settings; removing deletes the folder and keeps the settings for a reinstall. Only
plugins installed from the catalogue are removed or updated from the screens; one placed
in the plugins folder by hand is listed as added by hand and left alone.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import re
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout, web

from . import __version__, packages
from .body import read_json, refuse, rest_of
from .outside import CLIENT_KEY
from .plugins import CONTRACTS, PLUGINS_KEY, Plugin, PluginService, Refused

log = logging.getLogger(__name__)

INDEX = "https://github.com/gcarstoiu/gexis-curator-plugins/releases/download/index/"
KEY = Path(__file__).parent / "catalogue-key.asc"
FORMAT = 1
# What the catalogue and its signature may weigh.
MAX_INDEX = 5 * 1024 * 1024
MAX_SIGNATURE = 64 * 1024
# A read older than this is read again when the Plugins page opens; a day for the
# service's own read, so a block reaches servers whose page nobody opens.
STALE = 3600
DAILY = 24 * 3600
_RELEASE = re.compile(r"\d+\.\d+\.\d+")
NOT_DOWNLOADED = "Its package couldn’t be downloaded. Nothing was changed."


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def dearmor(text: str) -> bytes:
    """An ASCII-armoured OpenPGP key as the binary keyring gpgv reads."""
    lines = text.strip().splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith("-----BEGIN PGP"))
        end = next(i for i, line in enumerate(lines) if line.startswith("-----END PGP"))
    except StopIteration:
        raise ValueError("not an armoured OpenPGP block") from None
    body = lines[start + 1 : end]
    # Armour headers end at the first empty line, if there are any.
    if "" in body:
        body = body[body.index("") + 1 :]
    data = [line for line in body if line and not line.startswith("=")]
    return base64.b64decode("".join(data), validate=True)


def verify(data: bytes, signature: bytes, keyring: bytes) -> bool:
    """Whether `signature` is a good signature of `data` by the key in `keyring`.
    gpgv runs in a private folder of its own, so no keyring of the user's is read."""
    gpgv = shutil.which("gpgv")
    if gpgv is None:
        raise Unreadable("signature", "The curator can’t check signatures here: gpgv is missing.")
    with tempfile.TemporaryDirectory(prefix="curator-gpgv-") as work:
        folder = Path(work)
        (folder / "key.gpg").write_bytes(keyring)
        (folder / "data").write_bytes(data)
        (folder / "data.sig").write_bytes(signature)
        result = subprocess.run(  # noqa: S603 - fixed program, arguments are our own files
            [
                gpgv,
                "--homedir",
                str(folder),
                "--keyring",
                str(folder / "key.gpg"),
                str(folder / "data.sig"),
                str(folder / "data"),
            ],
            capture_output=True,
            timeout=30,
            check=False,
        )
        return result.returncode == 0


class Unreadable(Exception):
    """Why a copy of the catalogue wasn't accepted, in words for the screens. `kind` is
    signature, older, format or unreachable."""

    def __init__(self, kind: str, reason: str) -> None:
        super().__init__(reason)
        self.kind = kind
        self.reason = reason


class NotInstalled(Exception):
    """Why an install, update or removal didn't happen; nothing was changed."""


async def _body(response: Any, limit: int) -> bytes | None:
    """The whole body, or None once it passes `limit` bytes. A body arrives in pieces:
    one read gives only what has arrived so far."""
    chunks: list[bytes] = []
    total = 0
    async for chunk in response.content.iter_chunked(1 << 16):
        total += len(chunk)
        if total > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _release(text: str) -> tuple[int, ...]:
    return tuple(int(n) for n in text.split("."))


def _form(data: bytes) -> dict[str, Any]:
    """The catalogue's outer form; each listing's own form is the catalogue's check."""
    try:
        index = json.loads(data)
    except UnicodeDecodeError, json.JSONDecodeError:
        raise Unreadable("format", "The catalogue’s latest copy can’t be read.") from None
    if not isinstance(index, dict) or index.get("format") != FORMAT:
        raise Unreadable(
            "format", "The catalogue’s latest copy is in a form this curator doesn’t read."
        )
    serial = index.get("serial")
    if not isinstance(serial, int) or isinstance(serial, bool) or serial < 1:
        raise Unreadable("format", "The catalogue’s latest copy has no serial number.")
    if not isinstance(index.get("plugins"), list):
        raise Unreadable("format", "The catalogue’s latest copy lists no plugins.")
    return index


def _suits(version: Mapping[str, Any]) -> bool:
    """A version this curator can run: a contract it serves, a release no newer than
    this one, and not pulled."""
    if "withdrawn" in version or "blocked" in version:
        return False
    if version.get("contract") not in CONTRACTS:
        return False
    wanted = str(version.get("curator", ""))
    return bool(_RELEASE.fullmatch(wanted)) and _release(wanted) <= _release(__version__)


def newest(listing: Mapping[str, Any]) -> dict[str, Any] | None:
    """The newest version offered: the last one listed that suits this curator, unless
    the whole plugin is pulled."""
    if "withdrawn" in listing or "blocked" in listing:
        return None
    versions = [v for v in listing.get("versions", []) if isinstance(v, dict)]
    return next((dict(v) for v in reversed(versions) if _suits(v)), None)


def pulled(listing: Mapping[str, Any] | None, version: str) -> tuple[str, str] | None:
    """('blocked' or 'withdrawn', reason) when the catalogue pulled this plugin or this
    version of it."""
    if listing is None:
        return None
    entry: Mapping[str, Any] = next(
        (v for v in listing.get("versions", []) if v.get("version") == version), {}
    )
    for kind in ("blocked", "withdrawn"):
        for source in (listing, entry):
            if isinstance(source.get(kind), str):
                return kind, str(source[kind])
    return None


def _same(plugin: Plugin, listing: Mapping[str, Any], version: Mapping[str, Any]) -> bool:
    """A package's manifest says what its listing says."""
    hosts = sorted(
        (str(h.get("host", "")).lower(), float(h.get("per_second", 0)))
        for h in version.get("hosts", [])
    )
    return (
        plugin.id == listing.get("id")
        and plugin.name == listing.get("name")
        and plugin.licence == listing.get("licence")
        and plugin.version == version.get("version")
        and list(plugin.kinds) == list(version.get("kinds", []))
        and sorted(plugin.hosts) == hosts
        and plugin.contacts == str(version.get("contacts", ""))
    )


class Installs:
    """Plugins installed from the catalogue, kept in the database (schema 13): the version
    and checksum installed, and when; a removed one keeps its row, so a reinstall
    doesn't ask again."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get(self, plugin_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT version, sha256, installed, removed FROM plugin_installs WHERE id = ?",
            (plugin_id,),
        ).fetchone()
        if row is None:
            return None
        return {"version": row[0], "sha256": row[1], "installed": row[2], "removed": row[3]}

    def put(self, plugin_id: str, version: str, sha256: str) -> None:
        self.conn.execute(
            "INSERT INTO plugin_installs (id, version, sha256, installed, removed)"
            " VALUES (?, ?, ?, ?, NULL) ON CONFLICT (id) DO UPDATE SET version = excluded.version,"
            " sha256 = excluded.sha256, installed = excluded.installed, removed = NULL",
            (plugin_id, version, sha256, _now()),
        )

    def removed(self, plugin_id: str) -> None:
        self.conn.execute(
            "UPDATE plugin_installs SET removed = ? WHERE id = ?", (_now(), plugin_id)
        )


@dataclass
class Catalogue:
    """The accepted copy of the catalogue, its reads, and installing from it."""

    folder: Path
    plugins: PluginService
    installs: Installs
    url: str = INDEX
    key: Path = KEY
    clock: Callable[[], float] = lambda: datetime.now(UTC).timestamp()

    def __post_init__(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.keyring = dearmor(self.key.read_text(encoding="ascii"))
        self.lock = asyncio.Lock()
        self.index: dict[str, Any] | None = None
        self.tried_at: float | None = None
        state = self._state()
        self.read_at: float | None = state.get("read_at")
        self.error: dict[str, str] | None = state.get("error")
        data, signature = self.folder / "catalogue.json", self.folder / "catalogue.json.sig"
        # The accepted copy is checked again at each start: a changed file is dropped.
        if data.is_file() and signature.is_file():
            try:
                if verify(data.read_bytes(), signature.read_bytes(), self.keyring):
                    self.index = _form(data.read_bytes())
            except Unreadable, OSError:
                self.index = None
        self.plugins.about = self.about
        self._switch_off_blocked()

    def _switch_off_blocked(self) -> None:
        """A blocked plugin's own switch goes off too, so that if the catalogue lifts the
        block, the plugin stays off until the user switches it on."""
        for plugin in self.plugins.scan()[0]:
            if self.about(plugin)["blocked"] and self.plugins.store.enabled(plugin.id):
                self.plugins.store.switch(plugin.id, False)
                log.warning("catalogue: %s is blocked and was switched off", plugin.id)

    # The accepted copy and the last read, kept beside it.

    def _state(self) -> dict[str, Any]:
        try:
            loaded = json.loads((self.folder / "state.json").read_text(encoding="utf-8"))
        except OSError, ValueError:
            return {}
        return loaded if isinstance(loaded, dict) else {}

    def _save_state(self) -> None:
        state = {"read_at": self.read_at, "error": self.error}
        path = self.folder / "state.json"
        (self.folder / "state.json.new").write_text(json.dumps(state), encoding="utf-8")
        (self.folder / "state.json.new").replace(path)

    @property
    def serial(self) -> int:
        return int(self.index["serial"]) if self.index else 0

    def listing(self, plugin_id: str) -> dict[str, Any] | None:
        if not self.index:
            return None
        return next(
            (p for p in self.index["plugins"] if isinstance(p, dict) and p.get("id") == plugin_id),
            None,
        )

    async def _get(self, client: ClientSession, name: str, limit: int) -> bytes:
        try:
            async with client.get(self.url + name, timeout=ClientTimeout(total=60)) as response:
                if response.status != 200:
                    raise Unreadable("unreachable", "The catalogue couldn’t be reached.")
                data = await _body(response, limit)
        except ClientError, TimeoutError:
            raise Unreadable("unreachable", "The catalogue couldn’t be reached.") from None
        if data is None:
            raise Unreadable("format", "The catalogue’s latest copy is larger than it may be.")
        return data

    async def read(self, client: ClientSession) -> None:
        """Read the catalogue and accept it if it checks out; otherwise keep the reason."""
        async with self.lock:
            self.tried_at = self.clock()
            try:
                data = await self._get(client, "catalogue.json", MAX_INDEX)
                index = _form(data)
                signature = await self._get(
                    client, f"catalogue-{index['serial']}.json.sig", MAX_SIGNATURE
                )
                good = await asyncio.to_thread(verify, data, signature, self.keyring)
                if not good:
                    raise Unreadable(
                        "signature",
                        "The catalogue’s latest copy was refused: its signature doesn’t check out.",
                    )
                if index["serial"] < self.serial:
                    raise Unreadable(
                        "older",
                        "The catalogue’s latest copy was refused: "
                        "it is older than the copy already read.",
                    )
            except Unreadable as refused:
                self.error = {"kind": refused.kind, "reason": refused.reason, "at": _now()}
                log.warning("catalogue: %s", refused.reason)
                self._save_state()
                return
            for name, content in (("catalogue.json", data), ("catalogue.json.sig", signature)):
                (self.folder / f"{name}.new").write_bytes(content)
                (self.folder / f"{name}.new").replace(self.folder / name)
            self.index = index
            self.read_at = self.clock()
            self.error = None
            self._save_state()
            self._switch_off_blocked()

    def stale(self, within: float) -> bool:
        if self.read_at is None or self.error is not None:
            return True
        return self.clock() - self.read_at > within

    # What the screens show.

    def about(self, plugin: Plugin) -> dict[str, Any]:
        """Where an installed plugin came from, and what the catalogue says of it."""
        if plugin.builtin:
            return {"origin": "builtin", "update": None, "withdrawn": None, "blocked": None}
        install = self.installs.get(plugin.id)
        from_catalogue = (
            install is not None
            and install["removed"] is None
            and install["version"] == plugin.version
            and Path(plugin.folder).name == plugin.id
        )
        if not from_catalogue:
            return {"origin": "hand", "update": None, "withdrawn": None, "blocked": None}
        listing = self.listing(plugin.id)
        state = pulled(listing, plugin.version)
        offer = newest(listing) if listing else None
        update = None
        if offer and offer["version"] != plugin.version:
            order = [v.get("version") for v in (listing or {}).get("versions", [])]
            if plugin.version not in order or order.index(offer["version"]) > order.index(
                plugin.version
            ):
                update = offer["version"]
        return {
            "origin": "catalogue",
            "update": update,
            "withdrawn": state[1] if state and state[0] == "withdrawn" else None,
            "blocked": state[1] if state and state[0] == "blocked" else None,
        }

    def shown(self) -> dict[str, Any]:
        found = {p.id: p for p in self.plugins.scan()[0]}
        tiles = []
        for listing in (self.index or {}).get("plugins", []):
            if not isinstance(listing, dict):
                continue
            offer = newest(listing)
            if offer is None:
                continue
            have = found.get(str(listing.get("id")))
            about = self.about(have) if have else None
            install = self.installs.get(str(listing.get("id")))
            tiles.append(
                {
                    "id": listing.get("id"),
                    "name": listing.get("name"),
                    "summary": listing.get("summary"),
                    "author": listing.get("author"),
                    "source": listing.get("source"),
                    "licence": listing.get("licence"),
                    "version": offer["version"],
                    "kinds": offer.get("kinds", []),
                    "hosts": offer.get("hosts", []),
                    "contacts": offer.get("contacts", ""),
                    "installed": have.version if have else None,
                    "origin": about["origin"] if about else None,
                    "update": about["update"] if about else None,
                    # The notice comes before a first install only.
                    "ever": install is not None,
                }
            )
        read = (
            datetime.fromtimestamp(self.read_at, UTC).isoformat(timespec="seconds")
            if self.read_at
            else None
        )
        return {
            "read": read if self.index else None,
            "serial": self.serial,
            "error": self.error,
            "plugins": tiles,
        }

    # Installing, updating and removing.

    async def install(self, client: ClientSession, plugin_id: str) -> Plugin:
        """Install the newest offered version, or update to it."""
        async with self.lock:
            listing = self.listing(plugin_id)
            offer = newest(listing) if listing else None
            if listing is None or offer is None:
                raise NotInstalled("The catalogue doesn’t offer this plugin.")
            found = {p.id: p for p in self.plugins.scan()[0]}
            have = found.get(plugin_id)
            if have is not None and self.about(have)["origin"] != "catalogue":
                raise NotInstalled(
                    "A plugin added by hand already has this id; it is left as it is."
                )
            if have is not None and have.version == offer["version"]:
                return have
            try:
                async with client.get(offer["url"], timeout=ClientTimeout(total=300)) as response:
                    if response.status != 200:
                        raise NotInstalled(NOT_DOWNLOADED)
                    archive = await _body(response, packages.MAX_BYTES)
            except ClientError, TimeoutError:
                raise NotInstalled(NOT_DOWNLOADED) from None
            if archive is None:
                raise NotInstalled(
                    "Its package is larger than a package may be. Nothing was changed."
                )
            digest = hashlib.sha256(archive).hexdigest()
            if len(archive) != offer.get("size") or digest != offer.get("sha256"):
                raise NotInstalled(
                    "The download didn’t match the checksum the catalogue lists. "
                    "Nothing was changed."
                )
            root = self.plugins.root
            root.mkdir(parents=True, exist_ok=True)
            staged = root / f".staging-{plugin_id}-{secrets.token_hex(4)}"
            try:
                checked = await asyncio.to_thread(packages.unpack, archive, staged)
            except Refused as reason:
                raise NotInstalled(
                    f"Its package was refused: {reason} Nothing was changed."
                ) from None
            if not _same(checked.plugin, listing, offer):
                shutil.rmtree(staged, ignore_errors=True)
                raise NotInstalled(
                    "Its package doesn’t say what its listing says. Nothing was changed."
                )
            first = have is None
            packages.replace_folder(staged, root / plugin_id)
            self.installs.put(plugin_id, offer["version"], digest)
            if first:
                # It arrives switched off; its settings, if kept from before, stay.
                self.plugins.store.switch(plugin_id, False)
            log.info("catalogue: %s %s installed", plugin_id, offer["version"])
        plugin = next(p for p in self.plugins.scan()[0] if p.id == plugin_id)
        return plugin

    async def remove(self, plugin_id: str) -> None:
        async with self.lock:
            plugin = next((p for p in self.plugins.scan()[0] if p.id == plugin_id), None)
            if plugin is None:
                raise NotInstalled("There is no such plugin.")
            if self.about(plugin)["origin"] != "catalogue":
                raise NotInstalled("Only plugins installed from the catalogue are removed here.")
            folder = Path(plugin.folder)
            aside = folder.with_name(f".removed-{plugin_id}-{secrets.token_hex(4)}")
            folder.replace(aside)
            shutil.rmtree(aside, ignore_errors=True)
            self.installs.removed(plugin_id)
            # One of this id placed by hand later starts switched off (decision 0030).
            self.plugins.store.switch(plugin_id, False)
            log.info("catalogue: %s removed", plugin_id)


CATALOGUE_KEY = web.AppKey("catalogue", Catalogue)


async def show_catalogue(request: web.Request) -> web.Response:
    catalogue = request.app[CATALOGUE_KEY]
    if request.query.get("refresh") == "1" or catalogue.stale(STALE):
        await catalogue.read(request.app[CLIENT_KEY])
    return web.json_response(catalogue.shown())


async def install_plugin(request: web.Request) -> web.Response:
    catalogue = request.app[CATALOGUE_KEY]
    plugin_id = (await read_json(request, {"id": str}))["id"]
    try:
        plugin = await catalogue.install(request.app[CLIENT_KEY], plugin_id)
    except NotInstalled as reason:
        return refuse("not installed", rest_of(str(reason)), 409, reason=str(reason))
    return web.json_response({"plugin": request.app[PLUGINS_KEY].shown(plugin)})


async def remove_plugin(request: web.Request) -> web.Response:
    catalogue = request.app[CATALOGUE_KEY]
    try:
        await catalogue.remove(request.match_info["id"])
    except NotInstalled as reason:
        return refuse("not removed", rest_of(str(reason)), 409, reason=str(reason))
    return web.json_response({"removed": request.match_info["id"]})


def daily(within: float = DAILY, pause: float = 600) -> Callable[[web.Application], Any]:
    """Read the catalogue once a day for the life of the service, first ten minutes after
    it starts."""

    async def run(app: web.Application) -> Any:
        async def loop() -> None:
            await asyncio.sleep(pause)
            while True:
                catalogue = app[CATALOGUE_KEY]
                last = catalogue.tried_at or catalogue.read_at
                if last is None or catalogue.clock() - last > within:
                    try:
                        await catalogue.read(app[CLIENT_KEY])
                    except Exception:  # such as a full disk: it looks again the next time
                        log.exception("Looking at the plugin catalogue failed")
                await asyncio.sleep(pause)

        task = asyncio.create_task(loop())
        yield
        task.cancel()

    return run


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/catalogue", show_catalogue)
    app.router.add_post("/api/catalogue/install", install_plugin)
    app.router.add_post(r"/api/plugins/{id:[a-z][a-z0-9_-]*}/remove", remove_plugin)
