# SPDX-License-Identifier: GPL-3.0-or-later
"""The job queue with real worker processes (Phase 3, criterion 5)."""

import asyncio
import itertools
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]

KINDS = {
    "record": "kinds_for_tests:record",
    "ask": "kinds_for_tests:ask",
    "fussy": "kinds_for_tests:fussy",
}


async def never_breached(_password: str) -> bool:
    return False


def make_app(config_dir: Path, intervals: dict[str, float] | None = None) -> web.Application:
    config = Config(8484, config_dir, config_dir / "no-ui")
    return create_app(
        config,
        cost=Scrypt(n=2**10),
        breach_check=never_breached,
        kinds=KINDS,
        intervals=intervals or {},
    )


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    path = tmp_path / "config"
    path.mkdir()
    return path


async def until(check: Callable[[], bool], timeout: float = 20) -> None:
    for _ in range(int(timeout / 0.05)):
        if check():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def add(client: Client, library: str, kind: str, subjects: list[str], **params: object) -> int:
    job = client.app[JOBS_KEY].add(library, kind, subjects, params)
    client.app[SCHEDULER_KEY].poke()
    return job


def state(client: Client, job: int) -> str | None:
    return client.app[JOBS_KEY].state(job)


def done(client: Client, job: int) -> int:
    shown = client.app[JOBS_KEY].get(job)
    assert shown is not None
    return int(shown["units"]["done"])


async def test_a_job_runs_its_units_in_order(
    aiohttp_client: ClientMaker, config_dir: Path, tmp_path: Path
) -> None:
    client = await aiohttp_client(make_app(config_dir))
    log = tmp_path / "log"
    job = add(client, "music", "record", ["a", "b", "c", "d"], log=str(log))
    await until(lambda: state(client, job) == "finished")
    assert log.read_text().split() == ["a", "b", "c", "d"]
    results = client.app[JOBS_KEY].results(job)
    assert [(r["state"], r["result"]) for r in results] == [("done", {"album": x}) for x in "abcd"]


async def test_a_failed_unit_doesnt_stop_the_job(
    aiohttp_client: ClientMaker, config_dir: Path
) -> None:
    client = await aiohttp_client(make_app(config_dir))
    job = add(client, "music", "fussy", ["a", "bad", "c"])
    await until(lambda: state(client, job) == "finished")
    results = client.app[JOBS_KEY].results(job)
    assert [r["state"] for r in results] == ["done", "failed", "done"]
    assert results[1]["error"] == "ValueError: no such album"


async def test_workers_for_every_library_share_one_limit_per_host(
    aiohttp_client: ClientMaker, config_dir: Path, tmp_path: Path
) -> None:
    client = await aiohttp_client(make_app(config_dir, {"example.test": 0.25}))
    log = tmp_path / "log"
    jobs = [
        add(client, library, "ask", ["x", "y"], log=str(log), host="example.test", asks=2)
        for library in ("music", "downloads")
    ]
    await until(lambda: all(state(client, job) == "finished" for job in jobs))
    lines = log.read_text().splitlines()
    assert {line.split()[1] for line in lines} == {"x", "y"}
    times = sorted(float(line.split()[0]) for line in lines)
    assert len(times) == 8
    assert min(b - a for a, b in itertools.pairwise(times)) >= 0.24


async def test_a_job_carries_on_after_a_restart(
    aiohttp_client: ClientMaker, config_dir: Path, tmp_path: Path
) -> None:
    log = tmp_path / "log"
    first = await aiohttp_client(make_app(config_dir))
    job = add(first, "music", "record", [f"album {n}" for n in range(6)], log=str(log), sleep=0.3)
    await until(lambda: done(first, job) >= 2)
    await first.close()
    stopped = log.read_text().splitlines()
    second = await aiohttp_client(make_app(config_dir))
    await until(lambda: state(second, job) == "finished")
    assert done(second, job) == 6
    lines = log.read_text().splitlines()
    assert set(lines) == {f"album {n}" for n in range(6)}
    # Albums finished before the restart are never done again; only the one in
    # progress when the service stopped is started again.
    assert lines.count("album 0") == lines.count("album 1") == 1
    assert len(lines) - 6 <= 1
    assert len(stopped) < 6


async def test_pause_resume_and_cancel(
    aiohttp_client: ClientMaker, config_dir: Path, tmp_path: Path
) -> None:
    client = await aiohttp_client(make_app(config_dir))
    password = "a fairly long test passphrase"
    assert (
        await client.post("/api/setup", json={"password": password, "again": password})
    ).status == 200
    job = add(client, "music", "record", list("abcde"), log=str(tmp_path / "log"), sleep=0.2)
    await until(lambda: done(client, job) >= 1)
    paused = await client.post(f"/api/jobs/{job}/pause", json={})
    assert (await paused.json())["job"]["state"] == "paused"
    await asyncio.sleep(0.5)
    held = done(client, job)
    assert held < 5
    await asyncio.sleep(0.5)
    assert done(client, job) == held
    assert (await client.post(f"/api/jobs/{job}/pause", json={})).status == 409
    assert (await client.post(f"/api/jobs/{job}/resume", json={})).status == 200
    await until(lambda: state(client, job) == "finished")
    assert (await client.post(f"/api/jobs/{job}/cancel", json={})).status == 409
    assert (await client.post("/api/jobs/999/cancel", json={})).status == 404
    listed = await (await client.get("/api/jobs")).json()
    assert listed["jobs"][0]["units"] == {"total": 5, "done": 5, "failed": 0}


async def test_jobs_need_a_login(aiohttp_client: ClientMaker, config_dir: Path) -> None:
    client = await aiohttp_client(make_app(config_dir))
    assert (await client.get("/api/jobs")).status == 401
    assert (await client.post("/api/jobs/1/pause", json={})).status == 401


async def test_what_the_user_waits_for_goes_ahead_of_background_work(
    aiohttp_client: ClientMaker, config_dir: Path, tmp_path: Path
) -> None:
    client = await aiohttp_client(make_app(config_dir, {"example.test": 0.3}))
    log = tmp_path / "log"
    background = add(client, "music", "ask", ["bg"], log=str(log), host="example.test", asks=5)
    await until(lambda: log.exists() and len(log.read_text().splitlines()) >= 1)
    mine = add(client, "music:you", "ask", ["you"], log=str(log), host="example.test", asks=1)
    await until(lambda: all(state(client, job) == "finished" for job in (background, mine)))
    order = [
        line.split()[1]
        for line in sorted(log.read_text().splitlines(), key=lambda entry: float(entry.split()[0]))
    ]
    # The pick's one request leaves before most of the five background ones.
    assert order.index("you") <= 3
