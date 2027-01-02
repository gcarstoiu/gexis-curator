# SPDX-License-Identifier: GPL-3.0-or-later
"""A program that knows the curator by its API alone (decision 0140): it uses nothing but
stable calls, and of their answers nothing but what openapi.yaml promises. Every answer is
held against the description by conftest.py."""

import asyncio
import shutil
from pathlib import Path
from typing import Any

from test_moving import PASSWORD, SILENCE, Client, ClientMaker, add, albums_in, service, share

from calls_for_tests import described
from promise_for_tests import call_of


class Program:
    """What it asked, which can only be stable calls."""

    def __init__(self, client: Client) -> None:
        self.client = client
        self.asked: set[tuple[str, str]] = set()

    async def ask(self, method: str, path: str, body: Any = None, status: int = 200) -> Any:
        found = call_of(method, path)
        assert found is not None and found[1]["x-stability"] == "stable", path
        self.asked.add((method, found[0]))
        given: dict[str, Any] = {} if method == "GET" else {"json": body or {}}
        response = await self.client.request(method, path, **given)
        assert response.status == status, (path, await response.text())
        if response.content_type != "application/json":
            return await response.read()
        return await response.json()

    async def done(self, started: dict[str, Any]) -> dict[str, Any]:
        """A job it started, once it has ended."""
        number = started["job"]["id"]
        for _ in range(1200):
            jobs: list[dict[str, Any]] = (await self.ask("GET", "/api/jobs"))["jobs"]
            # Whatever followed from it has ended too.
            if all(j["state"] in ("finished", "cancelled") for j in jobs):
                return next(j for j in jobs if j["id"] == number)
            await asyncio.sleep(0.05)
        raise TimeoutError


async def test_a_program_needs_nothing_but_the_stable_calls(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = share(tmp_path) / "old", tmp_path / "share" / "new"
    (old / "Mixed").mkdir()
    for name in ("01.mp3", "02.mp3"):
        shutil.copyfile(SILENCE, old / "Mixed" / name)
    # As its user has set the curator up, in the browser.
    client = await service(aiohttp_client, tmp_path)
    await add(client, tmp_path, "copy")
    await client.post("/api/logout", json={})
    it = Program(client)

    assert (await it.ask("GET", "/api/health"))["status"] == "ok"
    assert (await it.ask("GET", "/api/session"))["state"] == "login"
    assert (await it.ask("GET", "/api/libraries", status=401))["error"] == "login"
    await it.ask("POST", "/api/login", {"password": PASSWORD})
    libraries = (await it.ask("GET", "/api/libraries"))["libraries"]
    home = next(lib for lib in libraries if lib["source_for"] is None)
    source = next(lib for lib in libraries if lib["source_for"] == home["id"])
    at, into = f"/api/libraries/{source['id']}", f"/api/libraries/{home['id']}"

    # What changes comes by itself.
    events = await client.get("/api/events")
    it.asked.add(("GET", "/api/events"))
    checked = await it.done(await it.ask("POST", f"{at}/scan", status=202))
    assert checked["state"] == "finished" and checked["units"]["failed"] == 0
    told = await asyncio.wait_for(events.content.readuntil(b"event: jobs\n"), 10)
    assert told
    events.close()

    await it.done(await it.ask("POST", f"{at}/match", status=202))
    waits = await it.ask("GET", f"{at}/matches?counts=1")
    assert waits == {"identify": 5, "counts": {"match": 5}}
    listed = await it.ask("GET", f"{at}/matches")
    assert {k: listed[k] for k in waits} == waits
    stands = [row["stands"] for row in listed["rows"]]
    assert {k: stands.count(k) for k in stands} == waits["counts"]
    found = next(row for row in listed["rows"] if row["folder"] == "Mixed")
    assert found["stands"] == "match" and found["release"]["title"]
    used = await it.ask("POST", f"{at}/use", {"proposals": [found["proposal"]]}, 202)
    assert used["albums"] == 1 and (await it.done(used))["units"]["failed"] == 0
    assert albums_in(new) == ["A", "B"]

    await it.done(await it.ask("POST", f"{into}/scan", status=202))
    albums = (await it.ask("GET", f"{into}/albums"))["albums"]
    assert sorted(a["folder"] for a in albums) == ["A", "B"]
    whole = await it.ask("GET", f"{into}/album?folder=A")
    assert whole["files"] and all(f["error"] is None for f in whole["files"])
    # Silence has no cover.
    assert (await it.ask("GET", f"{into}/album/cover?folder=A", status=404))["message"]
    in_library = [a for a in albums if a["place"] == "library"]
    assert (await it.ask("GET", f"{into}/facts"))["albums"] == len(in_library) > 0
    assert (await it.ask("GET", f"{into}/report"))["report"]["summary"]["albums"] == 2
    assert isinstance((await it.ask("GET", f"{into}/artists"))["artists"], list)

    history = await it.ask("GET", f"/api/history?library={home['id']}&limit=5")
    copied = next(a for a in history["actions"] if a["id"] == used["job"]["id"])
    assert copied["can"] and copied["why"] is None
    one = f"/api/history/{copied['id']}"
    items = (await it.ask("GET", one))["items"]
    assert items and all(i["can"] for i in items)
    asked = await it.ask("GET", f"{one}/undo")
    undone = await it.ask("POST", f"{one}/undo", {"along": asked["seen"]}, 202)
    assert undone["stays"] == [] and (await it.done(undone))["state"] == "finished"
    assert albums_in(new) == []
    gone = {"error": "state", "state": "finished"}
    late = await it.ask("POST", f"/api/jobs/{undone['job']['id']}/pause", status=409)
    assert gone.items() <= late.items()
    await it.ask("POST", "/api/logout")

    promised = {
        (method.upper(), path)
        for path, of in described()["paths"].items()
        for method, told in of.items()
        if told["x-stability"] == "stable"
    }
    assert it.asked == promised
