# SPDX-License-Identifier: GPL-3.0-or-later
"""Notifications (Phase 10, decision 0031): a notifier plugin is told when a match
finishes and when a test message is asked for, in a worker of its own, and its last
result is kept for its row."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from audio_for_tests import make

from gexis_curator import notify
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
KINDS = {"match": "kinds_for_tests:fake_match", "pick": "kinds_for_tests:fake_pick"}

NOTIFIER = """
import json

class FileNotifier:
    def __init__(self, settings):
        self.settings = settings

    def notify(self, message):
        if self.settings["fail"]:
            raise RuntimeError("the server refused the token (401)")
        with open(self.settings["to"], "a") as out:
            out.write(json.dumps(message) + "\\n")
"""


def notifier(folder: Path) -> None:
    folder.mkdir(parents=True)
    (folder / "file_notifier.py").write_text(NOTIFIER)
    manifest = {
        "contract": 1,
        "id": "file-notifier",
        "name": "File notifier",
        "version": "0.1.0",
        "licence": "GPL-3.0-or-later",
        "kinds": ["notifier"],
        "form": "python",
        "entry": "file_notifier:FileNotifier",
        "contacts": "the file you set",
        "settings": [
            {"key": "to", "type": "text", "label": "File"},
            {"key": "fail", "type": "toggle", "label": "Fail"},
        ],
    }
    (folder / "plugin.json").write_text(json.dumps(manifest))


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    music = tmp_path / "music"
    for album in ("Sure", "Hard", "Busy"):
        make(music / album / "01.mp3", title="tmp", album=album)
    config_dir = tmp_path / "config"
    notifier(config_dir / "plugins" / "file-notifier")
    config = Config(8484, config_dir, tmp_path / "no-ui", folders=(music,), acoustid_app_key="K")
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=lambda _p: _never(), kinds=KINDS)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return client


async def _never() -> bool:
    return False


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable() and not client.app[notify.NOTIFY_KEY].tasks:
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def sent(tmp_path: Path) -> list[dict[str, Any]]:
    path = tmp_path / "sent.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


async def row(client: Client) -> dict[str, Any]:
    listed = await (await client.get("/api/plugins")).json()
    return dict(next(p for p in listed["plugins"] if p["id"] == "file-notifier"))


async def set_to(client: Client, tmp_path: Path, fail: bool = False) -> None:
    target = str(tmp_path / "sent.jsonl")
    await client.post("/api/plugins/file-notifier/settings", json={"key": "to", "value": target})
    await client.post("/api/plugins/file-notifier/settings", json={"key": "fail", "value": fail})


async def test_a_test_message_reaches_a_notifier_even_switched_off(
    client: Client, tmp_path: Path
) -> None:
    await set_to(client, tmp_path)
    shown = await row(client)
    assert (shown["enabled"], shown["last"], shown["contacts"]) == (False, None, "the file you set")
    response = await client.post("/api/plugins/file-notifier/test", json={})
    answer = await response.json()
    assert answer["result"] == {"ok": True, "error": None}
    assert sent(tmp_path) == [notify.TEST]
    last = (await row(client))["last"]
    assert last["ok"] is True and last["error"] is None and last["at"]


async def test_a_failed_message_is_kept_with_its_reason(client: Client, tmp_path: Path) -> None:
    await set_to(client, tmp_path, fail=True)
    answer = await (await client.post("/api/plugins/file-notifier/test", json={})).json()
    assert answer["result"]["ok"] is False
    assert answer["result"]["error"] == "the server refused the token (401)"
    assert (await row(client))["last"]["error"] == answer["result"]["error"]


async def test_a_finished_match_is_told_to_switched_on_notifiers(
    client: Client, tmp_path: Path
) -> None:
    await set_to(client, tmp_path)
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    assert sent(tmp_path) == []  # switched off: nothing sent
    await client.post("/api/plugins/file-notifier/switch", json={"on": True})
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    [said] = sent(tmp_path)
    assert said["event"] == "match" and said["title"] == "Identifying finished"
    # The second match took only the album MusicBrainz was too busy for (Phase 8).
    assert (
        said["body"] == "Music: 0 sure and waiting for Use, 0 waiting for a release to be picked, "
        "1 to try again."
    )
    # Nothing about notifications shows on the Jobs page.
    kinds = {job["kind"] for job in client.app[JOBS_KEY].all()}
    assert "notify" not in kinds


def test_messages_are_worded_by_the_curator() -> None:
    library = {"name": "Music", "counts": {"albums": 76}}

    def units(*states: str) -> list[dict[str, Any]]:
        return [
            {"state": "failed" if s == "failed" else "done", "result": {"state": s}} for s in states
        ]

    match = notify.message(
        {"kind": "match", "library": "1"}, library, units("sure", "sure", "review", "failed")
    )
    assert match == {
        "event": "match",
        "title": "Identifying finished",
        "body": "Music: 2 sure and waiting for Use, 1 waiting for a release to be picked, "
        "1 to try again.",
        "library": "Music",
    }
    # A match whose sure matches are applied when it ends says so (decision 0041).
    applying = notify.message(
        {"kind": "match", "library": "1", "params": {"apply": True}}, library, units("sure")
    )
    assert (
        applying
        and applying["body"]
        == "Music: 1 sure and being written, 0 waiting for a release to be picked."
    )
    applied = notify.message({"kind": "apply", "library": "1"}, library, units("applied"))
    assert applied and applied["body"] == "Music: 1 album written."
    check = notify.message(
        {"kind": "report", "library": "1"},
        library,
        [{"state": "done", "result": {"sections": 8, "findings": 12}}],
    )
    assert check and check["body"] == (
        "Music: 76 albums checked; the health report lists 12 findings."
    )
    assert notify.message({"kind": "scan", "library": "1"}, library, []) is None
    assert notify.message({"kind": "match", "library": "1:you"}, library, []) is None
