# SPDX-License-Identifier: GPL-3.0-or-later
"""A new library's last step (rc.21 findings): loaded and identified, or just loaded, by the
service alone, with no browser asking for the next step."""

import asyncio
import hashlib
import shutil
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY, Worker
from gexis_curator.notify import NOTIFY_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
Setup = tuple[Client, Path]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"


PASSWORD = "a fairly long test passphrase"


async def never_breached(_password: str) -> bool:
    return False


def made(root: Path) -> web.Application:
    config = Config(8484, root / "config", root / "no-ui", folders=(root,))
    kinds = {**jobs.KINDS, "match": "kinds_for_tests:fake_match"}
    return create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=kinds)


@pytest.fixture
async def setup(aiohttp_client: ClientMaker, tmp_path: Path) -> Setup:
    music = tmp_path / "music"
    # Named's files name their release already; the others are to be identified.
    for album, release in (("Sure", None), ("Hard", None), ("Named", "rel-1")):
        (music / album).mkdir(parents=True)
        shutil.copyfile(SILENCE, music / album / "01.mp3")
        media = MediaFile(str(music / album / "01.mp3"))
        media.title, media.album, media.mb_albumid = "tmp", album, release
        media.save()
    (tmp_path / "config").mkdir()
    client = await aiohttp_client(made(tmp_path))
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    return client, music


async def add(client: Client, music: Path, **more: object) -> Any:
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    return await client.post("/api/libraries", json={**body, **more})


async def idle(client: Client) -> None:
    for _ in range(600):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def ran(client: Client) -> list[tuple[str, str]]:
    """Every job, oldest first: its kind and its name."""
    return [
        (j["kind"], f"{j['name']['act']} {j['name']['what']}")
        for j in reversed(client.app[JOBS_KEY].all())
    ]


def held(music: Path) -> dict[str, str]:
    return {
        str(p.relative_to(music)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(music.rglob("*"))
        if p.is_file()
    }


async def test_load_and_identify_carry_on_by_themselves_and_write_nothing(setup: Setup) -> None:
    client, music = setup
    before = held(music)
    added = await add(client, music, load="identify")
    assert added.status == 201
    answer = await added.json()
    # Answered at once, before its folders are found (rc.23 findings).
    assert answer["job"]["name"] == {"act": "Load", "what": "the library"}
    assert answer["identifies"] is True and answer["library"]["id"] == 1
    # Nothing else is asked of the service from here on.
    await idle(client)
    assert ran(client) == [
        ("scan", "Load 3 folders"),
        ("report", "Write the health report"),
        ("match", "Identify 2 folders"),
    ]
    queue = client.app[JOBS_KEY]
    [match, _report, scan] = queue.all()
    assert match["params"]["group"] == scan["id"]
    assert sorted(u["subject"] for u in queue.results(match["id"])) == ["Hard", "Sure"]
    rows = (await (await client.get("/api/libraries/1/matches")).json())["rows"]
    # What names its release stays in Library; the sure one waits for Use.
    assert {r["folder"]: (r["state"], r["place"]) for r in rows} == {
        "Sure": ("sure", "identify"),
        "Hard": ("review", "identify"),
        "Named": ("new", "library"),
    }
    assert held(music) == before
    # A check started later is only a check.
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert [kind for kind, _ in ran(client)].count("match") == 1


async def test_identifying_follows_a_load_that_a_restart_interrupted(
    aiohttp_client: ClientMaker, setup: Setup
) -> None:
    """The service stopped as the load began: the next start finishes it, and identifies."""
    client, music = setup
    assert (await add(client, music, load="identify")).status == 201
    assert client.app[JOBS_KEY].all()[-1]["state"] != "finished"
    await client.close()
    client = await aiohttp_client(made(music.parent))
    await idle(client)
    assert [name for kind, name in ran(client) if kind == "match"] == ["Identify 2 folders"]


async def test_just_load_reads_and_stops_there(setup: Setup) -> None:
    client, music = setup
    answer = await (await add(client, music, load="load")).json()
    assert answer["identifies"] is False
    await idle(client)
    assert ran(client) == [("scan", "Load 3 folders"), ("report", "Write the health report")]


async def test_without_musicbrainz_it_loads_and_says_nothing_is_identified(setup: Setup) -> None:
    client, music = setup
    switched = await client.post("/api/plugins/musicbrainz/switch", json={"on": False})
    assert switched.status == 200, await switched.text()
    answer = await (await add(client, music, load="identify")).json()
    assert answer["identifies"] is False
    await idle(client)
    assert [kind for kind, _ in ran(client)] == ["scan", "report"]


async def test_what_follows_is_one_of_the_two(setup: Setup) -> None:
    client, music = setup
    assert (await add(client, music, load="everything")).status == 422
    assert (await (await client.get("/api/libraries")).json())["libraries"] == []
    # As first start adds one: nothing is read until it is asked for.
    added = await add(client, music)
    assert added.status == 201 and (await added.json())["job"] is None
    assert ran(client) == []


async def test_the_answer_comes_before_the_folders_are_looked_through(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """New library waited while a large library was listed, and every page with it (rc.23
    findings): the service itself never lists the music."""
    client, music = setup

    def never(*_a: object, **_k: object) -> None:
        raise AssertionError("the service listed the library itself")

    monkeypatch.setattr("gexis_curator.scan.walking", never)
    monkeypatch.setattr("gexis_curator.scan.walk_one", never)
    monkeypatch.setattr("gexis_curator.watch.walking", never)
    added = await add(client, music, load="load")
    job = (await added.json())["job"]
    assert job["units"]["total"] == 0 and job["params"]["listing"] is True
    await idle(client)
    # Its worker, a process of its own, listed it and read it.
    done = client.app[JOBS_KEY].get(job["id"])
    assert done is not None and done["units"] == {"total": 3, "done": 3, "failed": 0}
    assert "listing" not in done["params"] and done["params"]["load"] is True
    assert ran(client)[0] == ("scan", "Load 3 folders")
    # Each folder was summed up as it was read: nothing is left for the screens to wait for.
    conn = client.app[JOBS_KEY].conn
    assert conn.execute("SELECT COUNT(*) FROM folders WHERE named IS NULL").fetchone()[0] == 0


@pytest.mark.parametrize(("kills", "state"), [(2, "done"), (3, "failed")])
async def test_a_library_is_listed_again_where_its_worker_was_killed(
    setup: Setup, monkeypatch: pytest.MonkeyPatch, kills: int, state: str
) -> None:
    """As one short of memory does: twice at most, as each album is. The check failed at once,
    and said that the worker had stopped."""
    client, music = setup
    left, run = [kills], Worker.run

    async def killed(self: Worker, kind: str, subject: str, params: Mapping[str, Any]) -> Any:
        if kind == "listing" and left[0]:
            left[0] -= 1
            self.process.kill()
        return await run(self, kind, subject, params)

    monkeypatch.setattr(Worker, "run", killed)
    job = (await (await add(client, music, load="load")).json())["job"]["id"]
    await idle(client)
    jobs = client.app[JOBS_KEY]
    assert left == [0] and {u["state"] for u in jobs.results(job)} == {state}
    assert len(jobs.results(job)) == (3 if state == "done" else 1)


async def test_a_library_whose_folder_is_gone_keeps_its_index(setup: Setup) -> None:
    """A share that isn't mounted: before, the check forgot every album of it."""
    client, music = setup
    await add(client, music, load="load")
    await idle(client)
    music.rename(music.parent / "unmounted")
    answer = await (await client.post("/api/libraries/1/scan", json={})).json()
    await idle(client)
    failed = client.app[JOBS_KEY].results(answer["job"]["id"])
    assert [(u["subject"], u["state"]) for u in failed] == [("/", "failed")]
    assert "can’t be read" in failed[0]["error"] and "mounted" in failed[0]["error"]
    shown = (await (await client.get("/api/libraries")).json())["libraries"][0]
    assert shown["counts"]["albums"] == 3
    # Its notification says why, and names no album.
    said = client.app[NOTIFY_KEY].compose(client.app[JOBS_KEY].all()[0])
    assert said is not None and said.message["title"] == "Library check failed · Music"
    assert "mounted" in said.message["body"] and not said.covers
    # Back again, the next check goes on as if nothing had happened.
    (music.parent / "unmounted").rename(music)
    answer = await (await client.post("/api/libraries/1/scan", json={})).json()
    await idle(client)
    again = client.app[JOBS_KEY].get(answer["job"]["id"])
    assert again is not None and again["units"]["total"] == 0


async def test_a_check_goes_ahead_of_a_job_that_waits_for_the_folder(setup: Setup) -> None:
    """Behind it on the library's own queue, it would never run, and nothing would tell why."""
    client, music = setup
    await add(client, music, load="load")
    await idle(client)
    jobs, scheduler = client.app[JOBS_KEY], client.app[SCHEDULER_KEY]
    music.rename(music.parent / "unmounted")
    waits = jobs.add("1", "match", ["One"], {"library": 1, "root": str(music)})
    scheduler.poke()
    for _ in range(200):
        await asyncio.sleep(0.02)
        if waits in scheduler.away:
            break
    check = (await (await client.post("/api/libraries/1/scan", json={})).json())["job"]["id"]
    for _ in range(300):
        await asyncio.sleep(0.02)
        if jobs.state(check) == "finished" and jobs.pending("1") == [("match", "running")]:
            break
    [unit] = jobs.results(check)
    assert unit["state"] == "failed" and "mounted" in unit["error"]
    # Its report too; and the job goes on once the folder is back.
    assert jobs.pending("1") == [("match", "running")] and waits in scheduler.away
    jobs.set_state(waits, "cancelled")
    (music.parent / "unmounted").rename(music)
    await idle(client)


async def test_a_load_paused_or_cancelled_while_its_folders_are_found(setup: Setup) -> None:
    client, music = setup
    job = (await (await add(client, music, load="load")).json())["job"]["id"]
    assert (await client.post(f"/api/jobs/{job}/pause", json={})).status == 200
    await asyncio.sleep(1.0)
    queue = client.app[JOBS_KEY]
    assert queue.state(job) == "paused"
    assert (await client.post(f"/api/jobs/{job}/resume", json={})).status == 200
    await idle(client)
    done = queue.get(job)
    assert done is not None and done["units"] == {"total": 3, "done": 3, "failed": 0}
    second = (await (await client.post("/api/libraries/1/scan", json={})).json())["job"]["id"]
    await client.post(f"/api/jobs/{second}/cancel", json={})
    await idle(client)
    assert queue.state(second) in ("cancelled", "finished")
