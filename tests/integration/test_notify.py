# SPDX-License-Identifier: GPL-3.0-or-later
"""Notifications (Phase 10, decision 0031): a notifier plugin is told when a match
finishes and when a test message is asked for, in a worker of its own, and its last
result is kept for its row. A message names its albums and brings a strip of their covers,
which never costs it its words."""

import asyncio
import io
import json
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from audio_for_tests import make
from PIL import Image

from gexis_curator import messages, notify
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
KINDS = {"match": "kinds_for_tests:fake_match", "pick": "kinds_for_tests:fake_pick"}

# Hands on the whole message as JSON, knowing nothing of a picture, as a notifier written
# before there was one may; what the path it got held is kept beside it for the tests.
NOTIFIER = """
import json, shutil

class FileNotifier:
    def __init__(self, settings):
        self.settings = settings

    def notify(self, message):
        if self.settings["fail"]:
            raise RuntimeError("the server refused the token (401)")
        with open(self.settings["to"], "a") as out:
            out.write(json.dumps(message) + "\\n")
        if message.get("picture"):
            shutil.copyfile(message["picture"], self.settings["to"] + ".jpg")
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


async def start(aiohttp_client: ClientMaker, tmp_path: Path, strip: str | None = None) -> Client:
    music = tmp_path / "music"
    for album in ("Sure", "Hard", "Busy"):
        make(music / album / "01.mp3", title="tmp", album=album)
        cover(music / album)
    config_dir = tmp_path / "config"
    notifier(config_dir / "plugins" / "file-notifier")
    config = Config(8484, config_dir, tmp_path / "no-ui", folders=(music,), acoustid_app_key="K")
    kinds = {**KINDS, **({"strip": f"strips_for_tests:{strip}"} if strip else {})}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=lambda _p: _never(), kinds=kinds)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return client


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    return await start(aiohttp_client, tmp_path)


def cover(folder: Path, kind: str = "JPEG") -> None:
    Image.new("RGB", (300, 300), (200, 40, 40)).save(folder / "cover.jpg", kind)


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
    assert sent(tmp_path) == [messages.TEST]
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
    assert said["event"] == "match" and said["library"] == "Music"
    # The second match took only the album MusicBrainz was too busy for (Phase 8).
    assert said["title"] == "Nothing identified, 1 failed · Music"
    assert said["body"] == "1 got no answer: Busy. It is tried again next time."
    assert said["picture"] is None  # nothing was identified
    # Nothing about notifications shows on the Jobs page.
    kinds = {job["kind"] for job in client.app[JOBS_KEY].all()}
    assert "notify" not in kinds


async def matched(client: Client, tmp_path: Path) -> dict[str, Any]:
    """The message about a match of all three albums."""
    await set_to(client, tmp_path)
    await client.post("/api/plugins/file-notifier/switch", json={"on": True})
    await client.post("/api/libraries/1/match", json={})
    await idle(client)
    [said] = sent(tmp_path)
    assert said["title"] == "Identified 2 folders, 1 failed · Music"
    assert said["body"] == (
        "1 has a match and waits for Use. 1 waits for you to pick a release: Hard. "
        "1 got no answer: Busy. It is tried again next time."
    )
    # The message was sent, whatever became of its picture.
    assert (await row(client))["last"]["ok"] is True
    return said


async def test_a_message_brings_a_strip_of_its_albums_covers(
    client: Client, tmp_path: Path
) -> None:
    said = await matched(client, tmp_path)
    picture = Path(said["picture"])
    assert picture.name == "covers.jpg" and not picture.parent.exists()  # gone once sent
    image = Image.open(io.BytesIO((tmp_path / "sent.jsonl.jpg").read_bytes()))
    assert image.format == "JPEG" and round(image.width / image.height) == 2


async def test_a_picture_s_format_is_not_taken_from_its_name(
    client: Client, tmp_path: Path
) -> None:
    for album in ("Sure", "Hard", "Busy"):
        cover(tmp_path / "music" / album, "TIFF")
    assert (await matched(client, tmp_path))["picture"] is None


async def test_albums_without_covers(client: Client, tmp_path: Path) -> None:
    for album in ("Sure", "Hard", "Busy"):
        (tmp_path / "music" / album / "cover.jpg").unlink()
    assert (await matched(client, tmp_path))["picture"] is None


@pytest.mark.parametrize("wrong", ["crash", "fail", "hang"])
async def test_a_picture_that_goes_wrong_leaves_the_words(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wrong: str
) -> None:
    monkeypatch.setattr(notify, "PATIENCE", 3.0)
    client = await start(aiohttp_client, tmp_path, strip=wrong)
    began = time.monotonic()
    assert (await matched(client, tmp_path))["picture"] is None
    assert time.monotonic() - began < 20
    # And the next message is sent as ever.
    answer = await (await client.post("/api/plugins/file-notifier/test", json={})).json()
    assert answer["result"] == {"ok": True, "error": None}


async def test_a_notifier_that_never_answers_doesnt_silence_the_others(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(notify, "SENDING", 2.0)
    await set_to(client, tmp_path)
    plugins = tmp_path / "config" / "plugins"
    slow = plugins / "a-slow"
    slow.mkdir()
    (slow / "a_slow.py").write_text(
        "import time\nclass Slow:\n    def __init__(self, settings): pass\n"
        "    def notify(self, message): time.sleep(600)\n"
    )
    manifest = json.loads((plugins / "file-notifier" / "plugin.json").read_text())
    manifest |= {"id": "a-slow", "name": "Slow", "entry": "a_slow:Slow", "settings": []}
    (slow / "plugin.json").write_text(json.dumps(manifest))
    for plugin in ("a-slow", "file-notifier"):
        await client.post(f"/api/plugins/{plugin}/switch", json={"on": True})
    began = time.monotonic()
    assert (await client.post("/api/libraries/1/match", json={})).status == 202
    await idle(client)
    assert [m["event"] for m in sent(tmp_path)] == ["match"]
    shown = await (await client.get("/api/plugins")).json()
    last = {p["id"]: p["last"] for p in shown["plugins"] if "notifier" in p["kinds"]}
    assert (last["a-slow"]["ok"], last["a-slow"]["error"]) == (False, "it didn’t answer")
    assert last["file-notifier"]["ok"] is True
    answer = await (await client.post("/api/plugins/a-slow/test", json={})).json()
    assert answer["result"] == {"ok": False, "error": "it didn’t answer"}
    assert time.monotonic() - began < 30


async def test_messages_go_in_the_order_their_jobs_finished(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(notify, "PATIENCE", 1.0)
    client = await start(aiohttp_client, tmp_path, strip="hang")
    await set_to(client, tmp_path)
    await client.post("/api/plugins/file-notifier/switch", json={"on": True})
    service, scheduler = client.app[notify.NOTIFY_KEY], client.app[SCHEDULER_KEY]
    slow = notify.Said({**messages.TEST, "title": "first"}, [{"folder": "x", "file": None}], 1)
    quick = notify.Said({**messages.TEST, "title": "second"})
    await asyncio.gather(service.send(scheduler, slow), service.send(scheduler, quick))
    assert [m["title"] for m in sent(tmp_path)] == ["first", "second"]


async def test_a_check_names_what_it_read(client: Client, tmp_path: Path) -> None:
    await set_to(client, tmp_path)
    await client.post("/api/plugins/file-notifier/switch", json={"on": True})
    make(tmp_path / "music" / "New" / "01.mp3", title="One", album="New Leaves")
    cover(tmp_path / "music" / "New")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    [said] = sent(tmp_path)
    assert said["title"] == "Library checked · Music"
    assert said["body"].startswith("4 albums checked; files were read in 1: New Leaves. ")
    assert " The health report lists " in said["body"] and " findings: Albums " in said["body"]
    assert said["picture"] is not None


async def test_an_apply_and_its_undo_name_the_albums_where_they_are_now(
    client: Client, tmp_path: Path
) -> None:
    await set_to(client, tmp_path)
    await client.post("/api/plugins/file-notifier/switch", json={"on": True})
    proposals = client.app[MATCH_KEY].proposals
    for old, new in (("Sure", "Paper Boats"), ("Hard", "Low Tide")):
        change = {
            "file": "01.mp3",
            "tags": [{"field": "album", "from": old, "to": new}],
            "path": {"from": f"{old}/01.mp3", "to": f"Kites/{new}/01 Star.mp3"},
        }
        chosen = {"release": None, "changes": [change], "cover": None}
        proposals.keep(1, old, "edited", [], chosen, {}, None)
    # Its file is gone since: it can't be written.
    gone = {"release": None, "cover": None, "changes": [{**change, "file": "02.mp3"}]}
    proposals.keep(1, "Busy", "edited", [], gone, {}, None)
    job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]
    await idle(client)
    said = sent(tmp_path)
    assert [m["event"] for m in said] == ["apply", "check"]
    assert said[0]["title"] == "Albums renamed, 1 failed · Music"
    assert said[0]["body"] == (
        "Low Tide and Paper Boats have their new names. 1 album couldn’t be written: Busy. "
        "Open the curator to see why."
    )
    assert said[0]["picture"] is not None  # drawn from the folders they moved to
    await client.post(f"/api/jobs/{job}/undo", json={})
    await idle(client)
    [undone] = [m for m in sent(tmp_path)[2:] if m["event"] == "undo"]
    assert undone["title"] == "Rename undone · Music"
    assert undone["body"] == "Sure and Hard are as they were before."
    assert undone["picture"] is not None


async def test_a_message_goes_though_its_albums_can_t_be_looked_up(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: Any) -> None:
        raise RuntimeError("the index")

    monkeypatch.setattr(notify, "_Index", broken)
    # Named by their folders, which here are their names.
    assert (await matched(client, tmp_path))["picture"] is None
