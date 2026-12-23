# SPDX-License-Identifier: GPL-3.0-or-later
"""Lyrics and the sound analysis on the same albums (rc.21 findings): the albums one leaves
out while the other's finds wait to be written are taken up by themselves afterwards, and an
analysis whose album changed under it is proposed in the same job. The real workers write the
files; LRCLIB and Essentia are stood in for."""

import asyncio
import shutil
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from mediafile import MediaFile

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.asked import WAITING_KEY
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
ServerMaker = Callable[[web.Application], Awaitable[TestServer]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"
SYNCED = "[00:00.10] la la\n[00:00.60] la la la"
PASSWORD = "a fairly long test passphrase"
ALBUMS = [f"Album {n:02}" for n in range(1, 17)]


async def never_breached(_password: str) -> bool:
    return False


@dataclass
class Curator:
    """A curator on a made-up library of sixteen albums, that can be stopped and started."""

    start: Callable[[], Awaitable[Client]]
    root: Path
    asked: list[str]
    client: Client

    @property
    def jobs(self) -> jobs.Jobs:
        return self.client.app[JOBS_KEY]

    def of(self, kind: str) -> list[dict[str, Any]]:
        """Its jobs of a kind, oldest first."""
        return [j for j in reversed(self.jobs.all()) if j["kind"] == kind]

    def state(self, folder: str) -> str | None:
        found = self.client.app[MATCH_KEY].proposals.find(1, folder)
        return found["state"] if found else None

    def chosen(self, folder: str) -> dict[str, Any]:
        found = self.client.app[MATCH_KEY].proposals.find(1, folder)
        assert found is not None and found["chosen"] is not None
        return dict(found["chosen"])

    async def post(self, path: str, body: dict[str, Any], status: int = 202) -> dict[str, Any]:
        answer = await self.client.post(f"/api/libraries/1/{path}", json=body)
        assert answer.status == status, await answer.text()
        return dict(await answer.json())

    async def shown(self) -> dict[str, Any]:
        return dict(await (await self.client.get("/api/jobs")).json())

    async def albums(self) -> dict[str, dict[str, Any]]:
        listed = (await (await self.client.get("/api/libraries/1/albums")).json())["albums"]
        return {a["folder"]: a for a in listed}

    async def write(self, folders: list[str]) -> dict[str, Any]:
        listed = (await (await self.client.get("/api/libraries/1/proposals")).json())["proposals"]
        ids = [p["id"] for p in listed if p["folder"] in folders and p["state"] == "edited"]
        assert len(ids) == len(folders)
        return dict((await self.post("apply", {"proposals": ids}))["job"])

    async def idle(self) -> None:
        """Nothing runs, and the scheduler has looked for more since."""
        for _ in range(1200):
            if not self.jobs.runnable():
                self.client.app[SCHEDULER_KEY].poke()
                await asyncio.sleep(0.15)
                if not self.jobs.runnable():
                    return
            await asyncio.sleep(0.05)
        raise TimeoutError

    async def restart(self) -> None:
        await self.client.close()
        self.client = await self.start()


@pytest.fixture
async def curator(
    aiohttp_client: ClientMaker, aiohttp_server: ServerMaker, tmp_path: Path
) -> AsyncIterator[Curator]:
    asked: list[str] = []

    async def lrclib(request: web.Request) -> web.Response:
        asked.append(request.query["track_name"])
        return web.json_response({"id": 1, "syncedLyrics": SYNCED, "plainLyrics": "la la"})

    fake = web.Application()
    fake.router.add_get("/api/get", lrclib)
    server = await aiohttp_server(fake)
    music = tmp_path / "music"
    for album in ALBUMS:
        (music / album).mkdir(parents=True)
        shutil.copyfile(SILENCE, music / album / "01 Song.mp3")
        media = MediaFile(str(music / album / "01 Song.mp3"))
        # Identified, so Library's actions take them.
        media.title, media.artist, media.albumartist = f"Song of {album}", "Band", "Band"
        media.album, media.track, media.year = album, 1, 2020
        media.mb_albumid = f"rel-{album[-2:]}"
        media.save()
    (tmp_path / "config").mkdir()
    (tmp_path / "gate").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    kinds = {**jobs.KINDS, "sound": "kinds_for_tests:gated_sound"}

    async def start() -> Client:
        client = await aiohttp_client(
            create_app(
                config,
                cost=Scrypt(n=2**10),
                breach_check=never_breached,
                kinds=kinds,
                lyrics_api=str(server.make_url("/api/")),
                intervals={},
            )
        )
        await client.post("/api/login", json={"password": PASSWORD})
        return client

    client = await start()
    await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    added = await client.post("/api/libraries", json={**body, "load": "load"})
    assert added.status == 201
    await client.post("/api/lyrics?profile=1", json={"on": True})
    await client.post("/api/sound", json={"at": 2})
    made = Curator(start, tmp_path, asked, client)
    await made.idle()
    yield made


def gate(curator: Curator, name: str = "go") -> None:
    (curator.root / "gate" / name).touch()


def analysed(curator: Curator) -> list[str]:
    noted = curator.root / "gate" / "analysed"
    return noted.read_text().splitlines() if noted.exists() else []


async def until(check: Callable[[], bool]) -> None:
    for _ in range(600):
        if check():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def test_thirteen_of_sixteen_are_looked_up_and_the_other_three_follow(
    curator: Curator,
) -> None:
    """George's rc.21 diagnostics: lyrics asked for sixteen albums, three of which had what
    the sound analysis found waiting to be written, were looked up for thirteen, and nothing
    said so. The three are kept as asked for, said, and looked up once theirs is written."""
    gate(curator)
    three = ALBUMS[:3]
    await curator.post("sound", {"folders": three})
    await curator.idle()
    # Another album waits with what Sound found, and nobody asks lyrics for it.
    other = ALBUMS[3]
    await curator.post("sound", {"folders": [other]})
    await curator.idle()
    wanted = [a for a in ALBUMS if a != other]

    started = await curator.post("lyrics", {"folders": wanted})
    assert (started["albums"], started["waiting"]) == (12, 3)
    assert started["job"]["name"] == {"act": "Look up lyrics for", "what": "12 albums"}
    number = started["job"]["id"]
    # With the run under way, the jobs say how many wait and for what; nothing apart from it.
    live = await curator.shown()
    mine = next(j for j in live["jobs"] if j["id"] == number)
    assert (mine["left"], live["later"]) == ({"sound": 3}, [])
    await curator.idle()

    # The run has ended: they wait on their own, named as the job they become.
    waits = (await curator.shown())["later"]
    assert waits == [
        {
            "library": 1,
            "action": "lyrics",
            "albums": 3,
            "waits": {"sound": 3},
            "name": {"act": "Look up lyrics for", "what": "3 albums"},
        }
    ]
    listed = await curator.albums()
    assert {f: (listed[f]["waits"], listed[f]["asked"]) for f in [*three, other]} == {
        **{f: ("sound", ["lyrics"]) for f in three},
        other: ("sound", []),
    }
    assert len(curator.asked) == 12 and [j["id"] for j in curator.of("lyrics")] == [number]

    # Written, they are looked up without another click, in one run; the other isn't.
    await curator.write([*three, other])
    await curator.idle()
    [first, second] = curator.of("lyrics")
    assert [u["subject"] for u in curator.jobs.results(second["id"])] == three
    assert second["outcomes"] == {"proposed": 3} and first["id"] == number
    assert all(curator.chosen(f)["lyrics"] for f in three)
    assert curator.state(other) == "applied"
    assert len(curator.asked) == 15
    assert (await curator.shown())["later"] == []
    # And only once.
    await curator.idle()
    assert len(curator.of("lyrics")) == 2


async def test_discarded_they_follow_too_and_a_restart_forgets_nothing(curator: Curator) -> None:
    gate(curator)
    await curator.post("sound", {"folders": ALBUMS[:2]})
    await curator.idle()
    # Every album asked for waits: nothing runs yet, and that is an answer, not a refusal.
    started = await curator.post("lyrics", {"folders": ALBUMS[:2]})
    assert started == {"job": None, "albums": 0, "waiting": 2}
    await curator.restart()
    assert [w["albums"] for w in (await curator.shown())["later"]] == [2]
    assert curator.of("lyrics") == []
    listed = (await (await curator.client.get("/api/libraries/1/proposals")).json())["proposals"]
    ids = [p["id"] for p in listed if p["state"] == "edited"]
    assert (await curator.post("unedit", {"proposals": ids}, 200)) == {"discarded": 2}
    await until(lambda: bool(curator.of("lyrics")))
    await curator.idle()
    [job] = curator.of("lyrics")
    assert job["outcomes"] == {"proposed": 2}
    # The analysis discarded isn't taken up by itself: nobody asked for it again.
    assert len(curator.of("sound")) == 1


async def test_a_sound_analysis_waits_for_a_rename_and_follows_the_album(curator: Curator) -> None:
    """What waits can be any action's; written, Rename moves the album, and what it was asked
    for goes with it."""
    gate(curator)
    folder = ALBUMS[0]
    await curator.post("edit", {"folders": [folder], "album": {}, "rename": True})
    await curator.idle()
    assert curator.state(folder) == "edited"
    started = await curator.post("sound", {"folders": ALBUMS[:2]})
    assert (started["albums"], started["waiting"]) == (1, 1)
    await curator.idle()
    assert (await curator.shown())["later"][0]["waits"] == {"rename": 1}
    job = await curator.write([folder])
    assert job["name"] == {"act": "Rename", "what": "1 album"}
    await curator.idle()
    moved = "Band/2020 - Album 01"
    assert (curator.root / "music" / moved).is_dir()
    assert [u["subject"] for u in curator.jobs.results(curator.of("sound")[-1]["id"])] == [moved]
    assert curator.chosen(moved)["sound"] and (await curator.shown())["later"] == []


async def test_what_was_left_for_later_can_be_cancelled(curator: Curator) -> None:
    gate(curator)
    await curator.post("sound", {"folders": ALBUMS[:3]})
    await curator.idle()
    waiting = curator.client.app[WAITING_KEY]
    # With the run it was asked with…
    await curator.client.post("/api/sound", json={"when": "paused"})
    first = await curator.post("lyrics", {"folders": ALBUMS[:4]})
    await curator.client.post(f"/api/jobs/{first['job']['id']}/pause", json={})
    if curator.jobs.state(first["job"]["id"]) == "paused":
        cancelled = await curator.client.post(f"/api/jobs/{first['job']['id']}/cancel", json={})
        assert cancelled.status == 200
        assert waiting.asked.all() == []
    # …or on its own.
    await curator.idle()
    await curator.post("lyrics", {"folders": ALBUMS[:3]})
    forgotten = await curator.post("asked/forget", {"action": "lyrics"}, 200)
    assert forgotten == {"forgotten": 3} and waiting.asked.all() == []
    runs = len(curator.of("lyrics"))
    await curator.write(ALBUMS[:3])
    await curator.idle()
    assert len(curator.of("lyrics")) == runs
    refused = await curator.client.post(
        "/api/libraries/1/asked/forget", json={"action": "anything"}
    )
    assert refused.status == 422


async def test_an_album_queued_before_a_stop_isnt_queued_twice(curator: Curator) -> None:
    """The service stopped between queueing the albums and forgetting that they wait: the job
    is there at the next start, and so is what it was made from."""
    waiting = curator.client.app[WAITING_KEY]
    waiting.asked.keep(1, "lyrics", {ALBUMS[0]: "sound"}, None)
    curator.jobs.add("1:lyrics", "lyrics", [ALBUMS[0]], {"library": 1})
    await curator.idle()
    assert len(curator.of("lyrics")) == 1 and waiting.asked.all() == []
    # An album gone from the library, and one of a library with lyrics off since, are dropped.
    waiting.asked.keep(1, "lyrics", {"Nowhere": "sound"}, None)
    await curator.idle()
    assert waiting.asked.all() == [] and len(curator.of("lyrics")) == 1
    await curator.client.post("/api/lyrics?profile=1", json={"on": False})
    waiting.asked.keep(1, "lyrics", {ALBUMS[1]: "sound"}, None)
    await curator.idle()
    assert waiting.asked.all() == [] and len(curator.of("lyrics")) == 1


async def test_lyrics_found_during_the_analysis_leave_it_one_job(curator: Curator) -> None:
    """George's rc.21 diagnostics: Lyrics, started a minute into the sound analysis, found
    something for eight albums while they were analysed, and a second job proposed them. They
    are proposed in the same job, analysing nothing again, and written together."""
    four = ALBUMS[:4]
    started = await curator.post("sound", {"folders": four})
    number = started["job"]["id"]
    await until(lambda: len(analysed(curator)) == 2)
    live = next(j for j in (await curator.shown())["jobs"] if j["id"] == number)
    # It says how many it does at once, and which.
    assert live["at"] == 2 and sorted(live["now"]) == four[:2]
    await curator.post("lyrics", {"folders": four})
    await until(lambda: all(curator.state(f) == "edited" for f in four))
    gate(curator)
    await curator.idle()
    [job] = curator.of("sound")
    assert (job["id"], job["units"], job["outcomes"]) == (
        number,
        {"total": 4, "done": 4, "failed": 0},
        {"proposed": 4},
    )
    # Each album was analysed once.
    assert sorted(analysed(curator)) == four
    assert all(curator.chosen(f)["sound"] and curator.chosen(f)["lyrics"] for f in four)
    listed = (await (await curator.client.get("/api/libraries/1/proposals")).json())["proposals"]
    rows = [p for p in listed if p["state"] == "edited"]
    assert {(p["job"], p["action"], p["sound"], p["lyrics"]) for p in rows} == {
        (number, "sound", True, True)
    }
    wrote = await curator.write(four)
    assert wrote["name"] == {"act": "Write lyrics and sound analysis to", "what": "4 albums"}
    assert wrote["params"]["what"] == ["lyrics", "sound"]
    await curator.idle()
    media = MediaFile(str(curator.root / "music" / four[0] / "01 Song.mp3"))
    assert (media.bpm, media.lyrics) == (120, SYNCED)
    changes = await curator.client.get("/api/libraries/1/album/changes", params={"folder": four[0]})
    assert (await changes.json())["changes"][0]["wrote"] == ["sound", "lyrics"]
    undone = await curator.client.post(f"/api/jobs/{wrote['id']}/undo", json={"folder": four[0]})
    assert (await undone.json())["job"]["name"] == {
        "act": "Undo lyrics and sound analysis in",
        "what": "1 album",
    }
    await curator.idle()
    # Undone, neither waits to be written again (decision 0082): it had no proposal before.
    assert curator.state(four[0]) is None and curator.state(four[1]) == "applied"
    assert MediaFile(str(curator.root / "music" / four[0] / "01 Song.mp3")).lyrics is None


async def test_an_album_busy_when_analysed_is_proposed_before_the_job_ends(
    curator: Curator,
) -> None:
    """Being written when its analysis ended, and free before the others are done: the same
    job proposes it last. Still busy when the job ends, a run of its own does, as before."""
    proposals = curator.client.app[MATCH_KEY].proposals
    await curator.client.post("/api/sound", json={"at": 1})
    one, two, three = ALBUMS[:3]
    await curator.post("sound", {"folders": [one, two, three]})
    await until(lambda: analysed(curator) == [one])
    for folder in (one, two):
        proposals.keep(1, folder, "applying", [], None, {}, None)
    gate(curator, f"go {one}")
    await until(lambda: analysed(curator) == [one, two])
    number = curator.of("sound")[0]["id"]
    assert curator.jobs.result(number, one) == {"state": "waiting"}
    found = proposals.find(1, one)
    assert found is not None
    proposals.forget(found["id"])
    gate(curator)
    await until(lambda: curator.jobs.state(number) == "finished")
    [job] = [j for j in curator.of("sound") if j["id"] == number]
    assert job["outcomes"] == {"proposed": 2, "waiting": 1}
    assert curator.chosen(one)["sound"] and curator.state(two) == "applying"
    # Free after the job ended: today's follow-up, its finds counted with the run's.
    found = proposals.find(1, two)
    assert found is not None
    proposals.forget(found["id"])
    await curator.client.post("/api/libraries/1/scan", json={})
    await until(lambda: len(curator.of("sound")) == 2)
    await curator.idle()
    follow = curator.of("sound")[1]
    assert follow["name"] == {"act": "Propose the sound analysis of", "what": "1 album"}
    listed = (await (await curator.client.get("/api/libraries/1/proposals")).json())["proposals"]
    assert {p["job"] for p in listed if p["state"] == "edited"} == {number}
    assert sorted(analysed(curator)) == [one, two, three]


async def test_what_the_other_left_is_its_own_again_once_the_rest_is_discarded(
    curator: Curator,
) -> None:
    """Sound's finds discarded from an album whose lyrics waited before: the lyrics still
    wait, as Lyrics', not as Sound's."""
    folder = ALBUMS[0]
    await curator.post("sound", {"folders": [folder]})
    await until(lambda: len(analysed(curator)) == 1)
    await curator.post("lyrics", {"folders": [folder]})
    await until(lambda: curator.state(folder) == "edited")
    gate(curator)
    await curator.idle()
    listed = (await (await curator.client.get("/api/libraries/1/proposals")).json())["proposals"]
    [row] = [p for p in listed if p["state"] == "edited"]
    assert row["action"] == "sound"
    await curator.post("unedit", {"proposals": [row["id"]]}, 200)
    listed = (await (await curator.client.get("/api/libraries/1/proposals")).json())["proposals"]
    [row] = [p for p in listed if p["state"] == "edited"]
    assert (row["action"], row["sound"], row["lyrics"]) == ("lyrics", False, True)
    # Those discarded too, the album is as it was before either.
    await curator.post("unedit", {"proposals": [row["id"]]}, 200)
    assert curator.state(folder) is None


async def test_two_finds_in_one_second_both_show(curator: Curator) -> None:
    """The mark the screens compare before reading the list again counts every change: an
    album found for on top of what waits, within the same second, changed no count or time,
    and Library went on showing the list from before it."""
    proposals = curator.client.app[MATCH_KEY].proposals
    marks = []
    for release in ("a", "b", "c"):
        chosen: dict[str, Any] = {"release": release, "changes": []}
        proposals.keep(1, ALBUMS[0], "edited", [], chosen, {}, None)
        marks.append(proposals.counts(1)[1])
    assert len(set(marks)) == 3


async def test_jobs_from_before_are_named_from_what_they_have(curator: Curator) -> None:
    """An apply queued before rc.22 kept no record of what it wrote."""
    kept = curator.jobs
    results = kept.add("9", "apply", ["A", "B"], {"library": 9, "albums": 2})
    kept.unit_finished(results, 0, "done", {"state": "applied", "what": "sound"})
    kept.unit_finished(results, 1, "done", {"state": "applied", "what": "lyrics"})
    used = kept.add("9", "apply", ["A"], {"library": 9, "albums": 1, "tags_only": True})
    sure = kept.add("9", "apply", ["A"], {"library": 9, "albums": 1, "after": 4})
    bare = kept.add("9", "apply", ["A"], {"library": 9, "albums": 1})
    undo = kept.add("9", "undo", ["A"], {"library": 9, "of": results, "albums": 1})
    names = {}
    for job in (results, used, sure, bare, undo):
        shown = kept.get(job)
        assert shown is not None
        names[job] = f"{shown['name']['act']} {shown['name']['what']}"
        kept.set_state(job, "cancelled")
    assert names == {
        results: "Write lyrics and sound analysis to 2 albums",
        used: "Write release tags to 1 album",
        sure: "Write release tags to 1 album",
        bare: "Write changes to 1 album",
        undo: "Undo lyrics and sound analysis in 1 album",
    }


async def test_an_undo_is_named_by_what_its_own_album_had_written(curator: Curator) -> None:
    """One job may write more to one album than to another: undone alone, each says what it
    had (the walk before rc.22)."""
    less, more = ALBUMS[:2]
    await curator.post("sound", {"folders": [more]})
    await until(lambda: len(analysed(curator)) == 1)
    await curator.post("lyrics", {"folders": [less, more]})
    await until(lambda: all(curator.state(f) == "edited" for f in (less, more)))
    gate(curator)
    await curator.idle()
    wrote = await curator.write([less, more])
    assert wrote["name"] == {"act": "Write lyrics and sound analysis to", "what": "2 albums"}
    await curator.idle()
    acts = {}
    for folder in (less, more):
        undone = await curator.client.post(f"/api/jobs/{wrote['id']}/undo", json={"folder": folder})
        acts[folder] = (await undone.json())["job"]["name"]["act"]
        await curator.idle()
    assert acts == {less: "Undo lyrics in", more: "Undo lyrics and sound analysis in"}
