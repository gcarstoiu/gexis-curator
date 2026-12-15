# SPDX-License-Identifier: GPL-3.0-or-later
"""Phase 8's scale check: the curator, in-process, on a generated library, with beets
pointed at the stand-in MusicBrainz (fake_mb.py) and no limit on asking it, so what is
measured is the curator's own time. Prints counts and timings only.

Usage: run_scale.py <work folder> <music folder> <fake MusicBrainz port> scan
       run_scale.py <work folder> <music folder> <port> match <albums, 0 for all> [pause]
With CURATOR_SCALE_UI=<built screens folder>, the curator is also served on 127.0.0.1:8495,
so a browser can follow the run.
'scan' checks the library (the scan, then its health report). 'match' matches until that
many albums are done, then cancels; with 'pause' it pauses half way, checks that nothing
more is handed out, and resumes."""

import asyncio
import os
import sys
import time
from pathlib import Path

PASSWORD = "a fairly long test passphrase"


class Client:
    """The curator served on 127.0.0.1:8495, asked as the screens ask it."""

    def __init__(self, app, session):
        self.app, self.session = app, session

    def post(self, path, json=None):
        return self.session.post("http://127.0.0.1:8495" + path, json=json)

    def get(self, path):
        return self.session.get("http://127.0.0.1:8495" + path)


async def idle(client, jobs_key, limit=24 * 3600):
    start = time.monotonic()
    while client.app[jobs_key].runnable():
        if time.monotonic() - start > limit:
            raise TimeoutError
        await asyncio.sleep(0.5)


async def main(work: Path, music: Path, port: int, mode: str, args: list[str]) -> None:
    import aiohttp
    from aiohttp import web

    from gexis_curator import limits
    from gexis_curator.access import Scrypt
    from gexis_curator.app import JOBS_KEY, create_app
    from gexis_curator.config import Config

    config = work / "config"
    config.mkdir(parents=True, exist_ok=True)
    intervals = {**limits.INTERVALS, "127.0.0.1": 0.0}
    ui = Path(os.environ.get("CURATOR_SCALE_UI", "/nonexistent"))
    app = create_app(Config(8495, config, ui, folders=(music,)), cost=Scrypt(n=2**10),
                     breach_check=lambda _p: asyncio.sleep(0, False), intervals=intervals)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 8495).start()
    async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as session:
        client = Client(app, session)
        first = (await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})).status == 200
        if not first:
            await client.post("/api/login", json={"password": PASSWORD})
        libraries = (await (await client.get("/api/libraries")).json())["libraries"]
        if not libraries:
            body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
            assert (await client.post("/api/libraries", json=body)).status == 201
            await client.post("/api/plugins/caa/switch", json={"on": False})
        if mode == "scan":
            start = time.monotonic()
            await client.post("/api/libraries/1/scan", json={})
            await idle(client, JOBS_KEY)
            jobs = (await (await client.get("/api/jobs")).json())["jobs"]
            for job in jobs[:2]:
                print(job["kind"], job["state"], job["units"], job["started"], job["finished"])
            print(f"scan and report: {time.monotonic() - start:.0f} s")
            return
        want = int(args[0])
        pause = len(args) > 1 and args[1] == "pause"
        start = time.monotonic()
        response = await client.post("/api/libraries/1/match", json={})
        if response.status == 409:  # a match is already running: follow it, as after a restart
            number = (await response.json())["job"]
            job = next(j for j in (await (await client.get("/api/jobs")).json())["jobs"] if j["id"] == number)
            print(f"following match job {number}, carried on after a restart: {job['units']}", flush=True)
        else:
            job = (await response.json())["job"]
        number, total = job["id"], job["units"]["total"]
        want = want or total
        print(f"match job {number}: {total} albums to match", flush=True)
        marks, paused_at = [], None
        while True:
            shown = next(j for j in (await (await client.get("/api/jobs")).json())["jobs"] if j["id"] == number)
            done = shown["units"]["done"] + shown["units"]["failed"]
            elapsed = time.monotonic() - start
            if not marks or done - marks[-1][1] >= max(1, want // 20):
                marks.append((elapsed, done))
                extra = {k: shown[k] for k in ("services", "left") if k in shown}
                print(f"{elapsed:7.0f} s  {done:6d} albums  {extra}", flush=True)
            if pause and paused_at is None and done >= want // 2:
                await client.post(f"/api/jobs/{number}/pause", json={})
                paused_at = done
                await asyncio.sleep(5)
                held = next(j for j in (await (await client.get("/api/jobs")).json())["jobs"] if j["id"] == number)
                after = held["units"]["done"] + held["units"]["failed"]
                await asyncio.sleep(10)
                still = next(j for j in (await (await client.get("/api/jobs")).json())["jobs"] if j["id"] == number)
                later = still["units"]["done"] + still["units"]["failed"]
                print(f"paused at {paused_at}; {after} after the album in progress; {later} ten seconds later; state {still['state']}", flush=True)
                await client.post(f"/api/jobs/{number}/resume", json={})
            if done >= want or shown["state"] in ("finished", "cancelled"):
                break
            await asyncio.sleep(1)
        elapsed = time.monotonic() - start
        if shown["state"] != "finished":
            await client.post(f"/api/jobs/{number}/cancel", json={})
        counts = (await (await client.get("/api/libraries/1/proposals")).json())["counts"]
        print(f"{done} albums in {elapsed:.0f} s, {elapsed / max(done, 1):.3f} s per album; proposals {counts}")
        await idle(client, JOBS_KEY, limit=120)
    await runner.cleanup()


if __name__ == "__main__":
    work, music, port = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    # beets in the workers reads this, so it asks the stand-in, as fast as it answers.
    beets = work / "beets"
    beets.mkdir(parents=True, exist_ok=True)
    (beets / "config.yaml").write_text(
        f"musicbrainz:\n  host: 127.0.0.1:{port}\n  https: no\n  ratelimit: 1000\n  ratelimit_interval: 1\n"
    )
    os.environ["BEETSDIR"] = str(beets)
    asyncio.run(main(work, music, port, sys.argv[4], sys.argv[5:]))
