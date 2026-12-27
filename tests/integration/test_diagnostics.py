# SPDX-License-Identifier: GPL-3.0-or-later
"""The log, the status and the zip (decision 0061): nothing of the music, no key."""

import asyncio
import io
import json
import threading
import time
import zipfile
from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered
from audio_for_tests import make

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, LIMITER_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.diagnostics import DIAGNOSTICS_KEY
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.keys import KEYS_KEY
from gexis_curator.library import Libraries

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]

# Unmistakable names: none may appear anywhere the log reaches.
ARTIST = "Zqxartist"
ALBUM = "Zqxalbum"
TITLE = "Zqxtitle"
SEARCH = "Zqxsearch"
KEY = "zqxkey-5f1d2c9a7b"
FOLDER = f"{ARTIST}/2020 - {ALBUM}"
CANARIES = (ARTIST, ALBUM, TITLE, SEARCH, KEY, "pytest-of")


async def never_breached(_password: str) -> bool:
    return False


@pytest.fixture
def music(tmp_path: Path) -> Path:
    root = tmp_path / "music"
    make(root / FOLDER / f"01 {TITLE}.mp3", title=TITLE, artist=ARTIST, album=ALBUM, track=1)
    make(root / FOLDER / "02 Other.mp3", title="Other", artist=ARTIST, album=ALBUM, track=2)
    return root


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path, music: Path) -> Client:
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    app = create_app(
        config,
        cost=Scrypt(n=2**10),
        breach_check=never_breached,
        kinds={"leaky": "kinds_for_tests:leaky"},
    )
    client = await aiohttp_client(app)
    password = "a fairly long test passphrase"
    made = await client.post("/api/setup", json={"password": password, "again": password})
    assert made.status == 200
    return client


async def until(check: Callable[[], bool]) -> None:
    for _ in range(600):
        if check():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def leaks(text: str) -> list[str]:
    folded = text.casefold()
    return [c for c in CANARIES if c.casefold() in folded]


async def test_nothing_of_the_music_or_a_key_reaches_the_log_or_the_zip(
    client: Client,
    music: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    on = await (await client.post("/api/diagnostics/debug", json={"on": True})).json()
    assert on.get("debug_until") is not None, on
    (music / FOLDER / f"09 {TITLE}: x.mp3").write_bytes(bytes(range(256)) * 40)
    (music / FOLDER / f"10 {TITLE}.flac").write_bytes(b"nothing" * 40)
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    library = (await (await client.post("/api/libraries", json=body)).json())["library"]["id"]
    assert (await client.post(f"/api/libraries/{library}/scan", json={})).status == 202
    jobs = client.app[JOBS_KEY]
    await until(lambda: not jobs.runnable())
    client.app[KEYS_KEY].keys.put("fanart", KEY)

    # What the screens ask with names in the address.
    asked = {"q": f"{SEARCH} {ARTIST}"}
    assert (await client.get(f"/api/libraries/{library}/albums/search", params=asked)).status == 200
    shown = await client.get(f"/api/libraries/{library}/album", params={"folder": FOLDER})
    assert shown.status == 200

    # A unit failing with a path, the names and a key; its worker logging some of them.
    params = {
        "library": library,
        "root": str(music),
        "title": TITLE,
        "artist": ARTIST,
        "secret": KEY,
    }
    job = jobs.add(str(library), "leaky", [FOLDER], params)
    client.app[SCHEDULER_KEY].poke()
    await until(lambda: jobs.state(job) == "finished")

    # A request that fails unexpectedly, its error holding what it was asked for.
    def broken(_self: Libraries, _library: int, folder: str) -> None:
        raise RuntimeError(f"cannot read {folder} in {music}/{folder}")

    monkeypatch.setattr(Libraries, "album", broken)
    failed = await client.get(f"/api/libraries/{library}/album", params={"folder": FOLDER})
    assert failed.status == 500
    answer = await failed.json()
    assert answer["error"] == "internal"
    assert answer["ref"].startswith("E-") and answer["ref"] in answer["message"]
    monkeypatch.undo()

    entries = (await (await client.get("/api/diagnostics/log", params={"limit": "1000"})).json())[
        "entries"
    ]
    status = await (await client.get("/api/diagnostics/status")).json()
    zipped = await client.get("/api/diagnostics/zip")
    assert zipped.status == 200
    assert zipped.headers["Content-Type"] == "application/zip"
    assert "gexis-curator-diagnostics-" in zipped.headers["Content-Disposition"]
    made = zipfile.ZipFile(io.BytesIO(await zipped.read()))
    names = made.namelist()
    for name in ("README.txt", "about.json", "settings.json", "libraries.json", "jobs.json"):
        assert name in names
    assert {"plugins.json", "status.json"} <= set(names)
    [kept] = json.loads(made.read("libraries.json"))
    assert kept["not_read"] == {
        ".mp3: UnreadableFileError: can't sync to MPEG frame": 1,
        ".flac: UnreadableFileError: is not a valid FLAC file": 1,
    }
    assert kept["not_playing"] == {}
    assert any(n.startswith("logs/curator-") for n in names)
    out, err = capfd.readouterr()

    # Nowhere: the log API, the files, the zip, the container's output.
    files = sorted((tmp_path / "config" / "logs").glob("curator-*.jsonl"))
    assert files
    leaking = [e["message"] for e in entries if leaks(json.dumps(e, ensure_ascii=False))]
    assert leaking == []
    for path in files:
        assert leaks(path.read_text(encoding="utf-8")) == [], path.name
    for name in names:
        assert leaks(made.read(name).decode("utf-8")) == [], name
    assert leaks(out) == []
    assert leaks(err) == []

    # What is there instead: the album by number, the error by its reference, the
    # request by its route, the worker's records, the service by name.
    messages = [e["message"] for e in entries]
    unit = next(e for e in entries if e["level"] == "info" and "(work on)" in e["message"])
    assert "failed: " in unit["message"] and isinstance(unit["album"], int)
    assert f"album {unit['album']}" in unit["message"] and unit["job"] == job
    number = await client.get(f"/api/libraries/{library}/albums/by-number/{unit['album']}")
    assert (await number.json()) == {"folder": FOLDER}
    gone = await client.get(f"/api/libraries/{library}/albums/by-number/999999")
    assert gone.status == 404 and (await answered(gone)) == {"error": "gone"}
    error = next(e for e in entries if e.get("ref") == answer["ref"])
    assert error["level"] == "error" and "detail" in error
    assert "gexis_curator/" in error["detail"]
    wanted = {
        "the request by its route": "GET /api/libraries/{id}/album · 200",
        "the worker's record": "Worker read <name> by <name>",
        "the worker's request": "LRCLIB answered 200",
        "the job's start": f"Job {job} running: work on 1 album",
        "the key's saving": "Key saved for fanart",
    }
    missing = [what for what, text in wanted.items() if not any(text in m for m in messages)]
    assert missing == [], messages
    by_ref = await client.get("/api/diagnostics/log", params={"q": answer["ref"].lower()})
    assert [e["ref"] for e in (await by_ref.json())["entries"]] == [answer["ref"]]

    assert status["debug_until"] == on["debug_until"]
    assert status["storage"][0]["what"] == "data" and status["storage"][0]["writable"]
    assert status["database"]["schema"] > 0 and status["log"]["bytes"] > 0
    assert any(s["name"] == "LRCLIB" and s["last"]["result"] == "ok" for s in status["services"])
    in_zip = json.loads(made.read("status.json"))
    assert "name" not in json.dumps(in_zip["storage"])


async def test_the_log_reads_by_level_text_and_pages(client: Client) -> None:
    async def read(**query: str) -> dict[str, Any]:
        found: dict[str, Any] = await (
            await client.get("/api/diagnostics/log", params=query)
        ).json()
        return found

    # Debugging on: each request has an entry.
    assert (await client.post("/api/diagnostics/debug", json={"on": True})).status == 200
    for _ in range(3):
        assert (await client.get("/api/libraries")).status == 200
    every = (await read(limit="1000"))["entries"]
    assert len(every) >= 5
    assert [e["seq"] for e in every] == sorted((e["seq"] for e in every), reverse=True)
    assert {e["level"] for e in (await read(level="warning"))["entries"]} <= {"warning", "error"}
    first = await read(limit="2")
    assert len(first["entries"]) == 2 and first["more"]
    after = await read(limit="2", before=str(first["entries"][-1]["seq"]))
    assert after["entries"][0]["seq"] < first["entries"][-1]["seq"]
    started = (await read(q="STARTED"))["entries"]
    assert started and all("started" in e["message"].casefold() for e in started)
    assert (await client.get("/api/diagnostics/log", params={"level": "loud"})).status == 422


async def test_debugging_switches_off_and_ends_by_itself(client: Client) -> None:
    on = await (await client.post("/api/diagnostics/debug", json={"on": True})).json()
    assert on["debug_until"]
    off = await (await client.post("/api/diagnostics/debug", json={"on": False})).json()
    assert off == {"debug_until": None}
    found = client.app
    from gexis_curator.logs import DEBUG_KEY

    found[DIAGNOSTICS_KEY].settings.put(DEBUG_KEY, "2020-01-01T00:00:00+00:00")
    status = await (await client.get("/api/diagnostics/status")).json()
    assert status["debug_until"] is None
    said = (await (await client.get("/api/diagnostics/log", params={"q": "itself"})).json())[
        "entries"
    ]
    assert said and said[0]["message"] == "Debugging switched itself off after 24 hours"


async def test_reading_the_log_doesnt_fill_it(client: Client) -> None:
    """Settings → Diagnostics reads the log and the status every few seconds: at Debug,
    those reads are left out of the request entries, which every other request makes."""
    assert (await client.post("/api/diagnostics/debug", json={"on": True})).status == 200
    for _ in range(3):
        assert (await client.get("/api/diagnostics/log")).status == 200
        assert (await client.get("/api/diagnostics/status")).status == 200
    assert (await client.get("/api/libraries")).status == 200
    messages = [
        e["message"]
        for e in (
            await (await client.get("/api/diagnostics/log", params={"limit": "1000"})).json()
        )["entries"]
    ]
    assert any(m.startswith("GET /api/libraries ·") for m in messages)
    assert not any(
        m.startswith(("GET /api/diagnostics/log", "GET /api/diagnostics/status")) for m in messages
    )


async def test_an_unexpected_stop_is_noticed_at_the_next_start(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    config_dir = tmp_path / "config"
    (config_dir / "logs").mkdir(parents=True)
    (config_dir / "logs" / ".running").write_text("2026-12-18T09:00:00+00:00")
    config = Config(8484, config_dir, tmp_path / "no-ui", folders=())
    app = create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    client = await aiohttp_client(app)
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    entries = (await (await client.get("/api/diagnostics/log")).json())["entries"]
    assert any(
        e["level"] == "warning" and e["message"].startswith("The service stopped unexpectedly")
        for e in entries
    )


async def test_the_page_reports_its_own_errors(client: Client) -> None:
    # rc.14: a screen failed to draw and nothing reached the log. The page sends its error;
    # the log keeps the message and the built page's frames, nothing of their address.
    firefox = (
        "each_key_duplicate@http://192.0.2.7:8484/assets/index-DfNISApY.js:1:2345\n"
        "update_effect@http://192.0.2.7:8484/assets/index-DfNISApY.js:1:9876\n"
        "notours@moz-extension://abc/content.js:3:4"
    )
    sent = await client.post(
        "/api/diagnostics/page-error",
        json={
            "message": "Error: https://svelte.dev/e/each_key_duplicate",
            "stack": firefox,
            "page": "review",
        },
    )
    assert sent.status == 200
    answer = await sent.json()
    assert answer["ref"].startswith("E-") and answer["ref"] in answer["message"]
    chrome = (
        f"TypeError: cannot read '{TITLE}'\n"
        "    at shown (http://nas.example:8484/assets/index-X1.js:1:200)\n"
        "    at http://nas.example:8484/assets/index-X1.js:1:300"
    )
    other = await client.post(
        "/api/diagnostics/page-error",
        json={"message": f"cannot read '{TITLE}'", "stack": chrome, "page": "<b>"},
    )
    assert other.status == 200
    entries = (await (await client.get("/api/diagnostics/log")).json())["entries"]
    first = next(e for e in entries if e.get("ref") == answer["ref"])
    assert first["level"] == "error" and first["area"] == "Page"
    assert first["message"] == "The page failed on review: Error: Svelte's each_key_duplicate"
    assert first["detail"].splitlines() == [
        "each_key_duplicate index-DfNISApY.js:1:2345",
        "update_effect index-DfNISApY.js:1:9876",
    ]
    other_ref = (await other.json())["ref"]
    second = next(e for e in entries if e.get("ref") == other_ref)
    assert second["message"] == "The page failed on ?: cannot read '<text>'"
    assert second["detail"].splitlines() == ["shown index-X1.js:1:200", "? index-X1.js:1:300"]
    assert leaks(json.dumps(entries)) == [] and "192.0.2.7" not in json.dumps(entries)

    # A page failing again and again fills no log: ten a minute.
    for _ in range(8):
        again = {"message": "again", "page": "home"}
        assert (await client.post("/api/diagnostics/page-error", json=again)).status == 200
    once_more = {"message": "x", "page": "home"}
    refused = await client.post("/api/diagnostics/page-error", json=once_more)
    assert refused.status == 429


async def test_what_an_earlier_version_left_of_a_name_stays_out_of_the_zip(
    client: Client, tmp_path: Path
) -> None:
    """An apostrophe ended a path (rc.27 findings): the days kept from before go in without
    what was left of a file's name, and whole otherwise."""
    kept = {"seq": 1, "time": "2026-12-20T10:00:00.000+00:00", "level": "warning", "area": "Jobs"}
    said = ["error reading <library 1>/…'ve Got It.mp3: can't sync", "'<library 1>/…' is gone"]
    lines = [json.dumps({**kept, "message": m}, ensure_ascii=False) + "\n" for m in said]
    lines.append("not an entry <library 1>/…'s\n")
    (tmp_path / "config" / "logs" / "curator-2026-12-20-01.jsonl").write_text("".join(lines))
    zipped = await client.get("/api/diagnostics/zip")
    made = zipfile.ZipFile(io.BytesIO(await zipped.read()))
    shown = made.read("logs/curator-2026-12-20-01.jsonl").decode().splitlines()
    assert json.loads(shown[0]) == {**kept, "message": "error reading <library 1>/…"}
    assert shown[1:] == [line.rstrip("\n") for line in lines[1:]]


async def test_a_files_name_with_brackets_or_a_colon_reaches_neither_log_nor_zip(
    client: Client, tmp_path: Path
) -> None:
    """A damaged file's name was kept up to its first bracket, in the log and in jobs.json."""
    names = (f"03 {TITLE} (Wumpus Mix).flac", f"04 {TITLE}: Wumpus.mp3")
    music = tmp_path / "music"
    for name in names:
        (music / FOLDER / name).write_bytes(b"nothing" * 40)
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    library = (await (await client.post("/api/libraries", json=body)).json())["library"]["id"]
    assert (await client.post(f"/api/libraries/{library}/scan", json={})).status == 202
    jobs = client.app[JOBS_KEY]
    await until(lambda: not jobs.runnable())
    edit = {"folders": [FOLDER], "album": {"genre": ["Quux"]}}
    assert (await client.post(f"/api/libraries/{library}/edit", json=edit)).status == 202
    await until(lambda: not jobs.runnable())
    # And one that fails with it: a unit's error, as jobs.json gives it.
    job = jobs.add(str(library), "leaky", [FOLDER], {"library": library})
    await until(lambda: jobs.state(job) == "finished")
    jobs.conn.execute(
        "UPDATE units SET error = ? WHERE job_id = ?", (f"{names[1]}: the disk gave an error", job)
    )
    # What release candidate 31 wrote of it.
    kept = {"seq": 1, "time": "2026-12-20T10:00:00.000+00:00", "level": "info", "area": "Jobs"}
    before = f"Job 5 (edit), album 1: left as they are: 03 {TITLE} (<file> can’t be read"
    (tmp_path / "config" / "logs" / "curator-2026-12-20-01.jsonl").write_text(
        json.dumps({**kept, "message": before}, ensure_ascii=False) + "\n"
    )
    made = zipfile.ZipFile(io.BytesIO(await (await client.get("/api/diagnostics/zip")).read()))
    for name in made.namelist():
        text = made.read(name).decode()
        assert leaks(text) == [] and "wumpus" not in text.casefold(), name
    assert (
        "left as they are: <file> can’t be read"
        in made.read("logs/curator-2026-12-20-01.jsonl").decode()
    )
    [failed] = [j for j in json.loads(made.read("jobs.json")) if j["job"] == job]
    assert failed["failures"] == [{"reason": "<file>: the disk gave an error", "count": 1}]


async def test_a_line_cut_inside_a_sign_stops_neither_log_nor_zip(
    client: Client, tmp_path: Path
) -> None:
    kept = {"seq": 0, "time": "2026-12-20T10:00:00.000+00:00", "level": "info", "area": "Jobs"}
    line = json.dumps({**kept, "message": "it couldn’t"}, ensure_ascii=False).encode() + b"\n"
    cut = line[: line.index("’".encode()) + 1]
    file = "curator-2026-12-20-01.jsonl"
    (tmp_path / "config" / "logs" / file).write_bytes(cut + b"\n" + line)
    assert (await client.get("/api/diagnostics/status")).status == 200
    found = await client.get("/api/diagnostics/log", params={"q": "it couldn"})
    assert [e["message"] for e in (await found.json())["entries"]] == ["it couldn’t"]
    zipped = await client.get("/api/diagnostics/zip")
    assert zipped.status == 200
    made = zipfile.ZipFile(io.BytesIO(await zipped.read())).read(f"logs/{file}").decode()
    assert made.splitlines()[0].endswith("it couldn�") and made.encode().endswith(line)


async def test_why_many_artists_failed_is_cleaned_once_and_in_the_background(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A look-up of 2,000 artists that MusicBrainz failed held every page for 5 seconds: each
    failure was compared with every artist's name, on the service's own thread."""
    named = {f"{n:08x}-0000-4000-8000-000000000000": f"Zqxartist {n:04d}" for n in range(400)}
    jobs = client.app[JOBS_KEY]
    job = jobs.add("1:artists", "artists", list(named), {"library": 1, "names": named})
    jobs.set_state(job, "cancelled")
    jobs.conn.execute(
        "UPDATE units SET state = 'failed', error = 'Failed: MusicBrainz answered HTTP 503'"
        " WHERE job_id = ?",
        (job,),
    )
    # Two hold an artist's name: their own, and another's.
    for seq, name in ((3, "Zqxartist 0003"), (5, "Zqxartist 0399")):
        jobs.conn.execute(
            "UPDATE units SET error = ? WHERE job_id = ? AND seq = ?", (f"{name} is gone", job, seq)
        )
    cleaner = client.app[DIAGNOSTICS_KEY].pipeline.cleaner
    here = threading.get_ident()
    asked: list[bool] = []
    plain = cleaner.text

    def text(said: str, names: Iterable[str] = ()) -> str:
        if "HTTP 503" in said or "is gone" in said:
            asked.append(threading.get_ident() == here)
        return plain(said, names)

    monkeypatch.setattr(cleaner, "text", text)
    made = zipfile.ZipFile(io.BytesIO(await (await client.get("/api/diagnostics/zip")).read()))
    assert asked == [False] * 3
    [shown] = [j for j in json.loads(made.read("jobs.json")) if j["job"] == job]
    assert shown["failures"] == [
        {"reason": "Failed: MusicBrainz answered HTTP 503", "count": 198},
        {"reason": "<name> is gone", "count": 2},
    ]
    assert leaks(made.read("jobs.json").decode()) == []


async def test_a_service_named_by_its_address_is_blanked_in_the_zip(client: Client) -> None:
    # A MusicBrainz mirror on the home network is a lane named by its IP address: the
    # screen shows it, the zip shows <ip> as the log does.
    lane = client.app[LIMITER_KEY].lane("192.0.2.7")
    lane.last_at = time.time()
    lane.last_status = 200
    shown = await (await client.get("/api/diagnostics/status")).json()
    assert any(s["name"] == "192.0.2.7" for s in shown["services"])
    made = zipfile.ZipFile(io.BytesIO(await (await client.get("/api/diagnostics/zip")).read()))
    in_zip = made.read("status.json").decode("utf-8")
    assert "192.0.2.7" not in in_zip
    assert any(s["name"] == "<ip>" for s in json.loads(in_zip)["services"])
