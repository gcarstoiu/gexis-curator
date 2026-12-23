# SPDX-License-Identifier: GPL-3.0-or-later
"""The sound analysis through the preview and apply, two albums at once (Phase 16;
decision 0047), with Essentia's part stood in for by fixed values."""

import asyncio
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import jobs, several, sound
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.proposals import MATCH_KEY
from gexis_curator.sound import SOUND_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


async def never_breached(_password: str) -> bool:
    return False


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    music = tmp_path / "music"
    for album in ("One", "Two", "Three"):
        (music / album).mkdir(parents=True)
        for name, source in (("01 a.flac", "silence.flac"), ("02 b.mp3", "silence.mp3")):
            shutil.copyfile(AUDIO / source, music / album / name)
            media = MediaFile(str(music / album / name))
            media.album, media.genre = album, "Rock"
            media.save()
    media = MediaFile(str(music / "One" / "01 a.flac"))
    media.bpm = 98
    media.save()
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    kinds = {**jobs.KINDS, "sound": "kinds_for_tests:fake_sound"}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=kinds)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    assert (await client.post("/api/libraries", json=body)).status == 201
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return client


async def idle(client: Client) -> None:
    for _ in range(600):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def test_albums_are_analysed_side_by_side_and_wait_in_the_preview(
    client: Client, tmp_path: Path
) -> None:
    assert (await client.post("/api/sound", json={"at": 2})).status == 200
    shown = await (await client.get("/api/libraries/1/sound")).json()
    assert shown["albums"] == 3 and shown["job"] is None and shown["models"] == "missing"
    started = await client.post("/api/libraries/1/sound", json={})
    assert started.status == 202 and (await started.json())["albums"] == 3
    assert (await client.post("/api/libraries/1/sound", json={})).status == 409
    await idle(client)
    marks = tmp_path / "sound-marks"
    spans = sorted(
        (float((marks / f"{a}.start").read_text()), float((marks / f"{a}.end").read_text()))
        for a in ("One", "Two", "Three")
    )
    # Two at once: the second began before the first ended; the third waited for one.
    assert spans[1][0] < spans[0][1] and spans[2][0] >= min(spans[0][1], spans[1][1]) - 0.05
    found = client.app[MATCH_KEY].proposals.find(1, "One")
    assert found is not None and found["state"] == "edited" and found["chosen"]["sound"]
    flac = next(c for c in found["chosen"]["changes"] if c["file"] == "01 a.flac")
    # The tempo already there is kept; key, mood and style are added.
    assert {t["field"]: t["to"] for t in flac["tags"]} == {
        "initial_key": "Am",
        "mood": ["Happy"],
        "genre": ["Rock", "Indie Rock"],
    }
    album = await (
        await client.get("/api/libraries/1/sound/album", params={"folder": "One"})
    ).json()
    assert album["sound"]["state"] == "proposed"
    assert album["sound"]["styles"] == [{"name": "Indie Rock", "sure": True}]
    assert (await (await client.get("/api/libraries/1/sound")).json())["albums"] == 0
    applied = await client.post(f"/api/proposals/{found['id']}/apply", json={})
    assert applied.status == 202
    await idle(client)
    music = tmp_path / "music"
    mp3 = MediaFile(str(music / "One" / "02 b.mp3"))
    assert (mp3.bpm, mp3.initial_key) == (120, "Am")
    assert several.read(music / "One" / "02 b.mp3") == {
        "genre": ["Rock", "Indie Rock"],
        "mood": ["Happy"],
    }
    assert MediaFile(str(music / "One" / "01 a.flac")).bpm == 98


async def test_an_analysis_kept_while_its_album_was_busy_is_proposed_by_itself(
    client: Client,
) -> None:
    """George's diagnostics, 18 December 2026: an analysis that ended while its album was
    being written waited for another run started by hand, so the albums were analysed and
    applied twice. Now a run of its own proposes it once nothing else works on the library,
    from what was kept, in the group of the analysis."""
    assert (await client.post("/api/libraries/1/sound", json={"folders": ["One"]})).status == 202
    await idle(client)
    proposals = client.app[MATCH_KEY].proposals
    found = proposals.find(1, "One")
    assert found is not None
    # As an analysis that ended while the album was being written leaves it.
    proposals.forget(found["id"])
    store = client.app[SOUND_KEY].sound
    kept = store.get(1, "One")
    assert kept is not None
    store.keep(1, "One", "waiting", kept["sound"])
    queue = client.app[JOBS_KEY]
    first = queue.newest("1:sound")
    await client.post("/api/libraries/1/scan", json={})
    for _ in range(200):
        held = [j for j in queue.all() if j["params"].get("held")]
        if held and held[0]["state"] == "finished" and not queue.runnable():
            break
        await asyncio.sleep(0.05)
    assert [(j["kind"], j["params"].get("group"), j["outcomes"]) for j in held] == [
        ("sound", first, {"proposed": 1})
    ]
    again = proposals.find(1, "One")
    assert again is not None and again["state"] == "edited" and again["chosen"]["sound"]


async def test_the_preview_knows_which_albums_the_analysis_still_has_to_do(
    client: Client,
) -> None:
    """Decision 0066: the preview says what still runs on its albums before they are
    applied; the proposals list names, for each album, what is still to do to it."""
    assert (await client.post("/api/sound", json={"at": 1})).status == 200
    assert (await client.post("/api/libraries/1/sound", json={})).status == 202
    listed = await (await client.get("/api/libraries/1/proposals")).json()
    assert listed["running"]
    assert set(listed["running"]) <= {"One", "Two", "Three"}
    assert all(kinds == ["sound"] for kinds in listed["running"].values())
    await idle(client)
    assert (await (await client.get("/api/libraries/1/proposals")).json())["running"] == {}


async def test_outside_its_hours_the_analysis_waits(client: Client) -> None:
    assert (await client.post("/api/sound", json={"when": "paused"})).status == 200
    started = await client.post("/api/libraries/1/sound", json={})
    number = (await started.json())["job"]["id"]
    scheduler = client.app[SCHEDULER_KEY]
    for _ in range(100):
        if number in scheduler.waiting:
            break
        await asyncio.sleep(0.05)
    listed = await (await client.get("/api/jobs")).json()
    job = next(j for j in listed["jobs"] if j["id"] == number)
    assert job["waiting"] == "" and job["units"]["done"] == 0
    assert (await client.post("/api/sound", json={"when": "any"})).status == 200
    await idle(client)
    finished = client.app[JOBS_KEY].get(number)
    assert finished is not None and finished["units"]["done"] == 3


async def test_settings_and_models(client: Client) -> None:
    shown = await (await client.get("/api/sound")).json()
    assert shown["settings"]["at"] == 1 and shown["settings"]["sure"] == "sure"
    assert shown["server"]["cores"] >= 1 and shown["models"] == "missing"
    assert (await client.post("/api/sound", json={"at": 0})).status == 422
    removed = await client.post("/api/sound/models/remove", json={})
    assert (await removed.json())["models"] == "missing"


async def test_chosen_albums_are_analysed_again_and_join_a_run(client: Client) -> None:
    assert (await client.post("/api/libraries/1/sound", json={})).status == 202
    await idle(client)
    # Analysed already: chosen again, it runs again (George's rc.6 findings).
    again = await client.post("/api/libraries/1/sound", json={"folders": ["Two", "Nowhere"]})
    assert again.status == 202 and (await again.json())["albums"] == 1
    await idle(client)
    # While a run is held by its schedule, chosen albums join it instead of a second run.
    assert (await client.post("/api/sound", json={"when": "paused"})).status == 200
    started = await (await client.post("/api/libraries/1/sound", json={"folders": ["One"]})).json()
    joined = await (await client.post("/api/libraries/1/sound", json={"folders": ["Three"]})).json()
    assert joined["job"]["id"] == started["job"]["id"] and joined["job"]["units"]["total"] == 2
    assert (await client.post("/api/sound", json={"when": "any"})).status == 200
    await idle(client)
    finished = client.app[JOBS_KEY].get(started["job"]["id"])
    assert finished is not None and finished["units"]["done"] == 2


async def test_albums_joining_a_run_are_analysed_side_by_side(
    client: Client, tmp_path: Path
) -> None:
    """George's rc.13 findings: albums added to a run after its idle lanes had ended were
    analysed one at a time, by the one lane still busy."""
    assert (await client.post("/api/sound", json={"at": 3})).status == 200
    assert (await client.post("/api/libraries/1/sound", json={"folders": ["One"]})).status == 202
    await asyncio.sleep(0.1)  # the lanes with nothing to take have looked and found nothing
    joined = await client.post("/api/libraries/1/sound", json={"folders": ["Two", "Three"]})
    assert joined.status == 202
    await idle(client)
    marks = tmp_path / "sound-marks"
    span = {
        a: (float((marks / f"{a}.start").read_text()), float((marks / f"{a}.end").read_text()))
        for a in ("Two", "Three")
    }
    # Side by side: each began before the other ended.
    assert span["Two"][0] < span["Three"][1] and span["Three"][0] < span["Two"][1]


async def test_a_running_job_names_the_album_it_is_on(client: Client) -> None:
    assert (await client.post("/api/libraries/1/sound", json={})).status == 202
    seen: set[str] = set()
    for _ in range(200):
        listed = await (await client.get("/api/jobs")).json()
        for job in listed["jobs"]:
            seen.update(job.get("now") or [])
        if not client.app[JOBS_KEY].runnable():
            break
        await asyncio.sleep(0.05)
    assert seen and seen <= {"One", "Two", "Three"}


async def test_the_models_download_shows_files_and_bytes(client: Client) -> None:
    from gexis_curator import analysis
    from gexis_curator.sound import MODELS_JOB

    jobs = client.app[JOBS_KEY]
    files = [path for path, _ in analysis.MODEL_FILES]
    number = jobs.add(MODELS_JOB, "models", files, {"library": None})
    jobs.set_state(number, "paused")
    jobs.set_state(number, "queued")
    jobs.unit_finished(number, 0, "done", {"state": "downloaded", "bytes": 1000})
    jobs.unit_finished(number, 1, "done", {"state": "downloaded", "bytes": 500})
    shown = await (await client.get("/api/sound")).json()
    assert shown["models"] == "downloading"
    assert shown["download"] == {"files": 2, "of": 22, "bytes": 1500, "total": analysis.MODEL_BYTES}
    jobs.set_state(number, "cancelled")


async def test_albums_that_cant_be_analysed_again_say_why(client: Client) -> None:
    """Analysing chosen albums again refuses those waiting in Review or gone from the index,
    and says so, counted (decision 0061)."""
    client.app[MATCH_KEY].proposals.keep(1, "One", "review", [], None, {}, None)
    refused = await client.post("/api/libraries/1/sound", json={"folders": ["One", "Gone"]})
    assert (refused.status, await refused.json()) == (
        422,
        {
            "error": "nothing",
            "message": "1 album waits in Identify: pick a release there, or skip, first; "
            "1 album isn’t in the library as the last check read it: run Check again.",
        },
    )


async def test_one_album_asked_for_now_runs_whatever_the_schedule(client: Client) -> None:
    """Decision 0079: one album's Analyse… in its panel runs at once, on the user's queue,
    beside a run held by its hours, and what it finds waits for its sheet to write."""
    assert (await client.post("/api/sound", json={"when": "paused"})).status == 200
    held = await (await client.post("/api/libraries/1/sound", json={"folders": ["One"]})).json()
    started = await client.post("/api/libraries/1/sound", json={"folders": ["Two"], "now": True})
    assert started.status == 202
    job = (await started.json())["job"]
    assert job["id"] != held["job"]["id"] and job["library"] == "1:you"
    for _ in range(200):
        now = client.app[JOBS_KEY].get(job["id"])
        if now is not None and now["state"] == "finished":
            break
        await asyncio.sleep(0.05)
    finished = client.app[JOBS_KEY].get(job["id"])
    assert finished is not None and finished["units"]["done"] == 1
    held_now = client.app[JOBS_KEY].get(held["job"]["id"])
    assert held_now is not None and held_now["units"]["done"] == 0
    found = client.app[MATCH_KEY].proposals.find(1, "Two")
    assert found is not None and found["state"] == "edited"
    assert (await client.post("/api/sound", json={"when": "any"})).status == 200
    await idle(client)


async def test_an_album_discarded_from_a_run_is_left_as_it_was(client: Client) -> None:
    """Decision 0081: Discard for one album of a Sound run leaves it as it was, the others
    still waiting with the run."""
    started = await client.post("/api/libraries/1/sound", json={"folders": ["Two", "Three"]})
    job = (await started.json())["job"]["id"]
    await idle(client)
    shown = (await (await client.get("/api/libraries/1/proposals")).json())["proposals"]
    rows = {p["folder"]: p for p in shown if p["state"] == "edited"}
    assert {f: (r["job"], r["action"]) for f, r in rows.items()} == {
        "Two": (job, "sound"),
        "Three": (job, "sound"),
    }
    out = await client.post("/api/libraries/1/unedit", json={"proposals": [rows["Two"]["id"]]})
    assert (await out.json()) == {"discarded": 1}
    shown = (await (await client.get("/api/libraries/1/proposals")).json())["proposals"]
    assert {p["folder"] for p in shown if p["state"] == "edited"} == {"Three"}


async def test_what_was_discarded_is_offered_again_from_what_was_kept(
    client: Client, tmp_path: Path
) -> None:
    """rc.20 findings: an analysis written and undone waits again with its run; discarded,
    it counts as not analysed, and the next run proposes it again from what was kept."""
    proposals = client.app[MATCH_KEY].proposals
    await client.post("/api/libraries/1/sound", json={})
    await idle(client)
    one = proposals.find(1, "One")
    assert one is not None
    applied = await client.post(f"/api/proposals/{one['id']}/apply", json={})
    job = (await applied.json())["job"]["id"]
    await idle(client)
    mp3 = tmp_path / "music" / "One" / "02 b.mp3"
    assert MediaFile(str(mp3)).initial_key == "Am"
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    assert MediaFile(str(mp3)).initial_key is None
    # Undone, it waits again to be written, with its run.
    one = proposals.find(1, "One")
    assert one is not None and one["state"] == "edited" and one["chosen"]["sound"]
    assert (await (await client.get("/api/libraries/1/sound")).json())["albums"] == 0

    # Discarded, One (undone) and Two (never written) are to be analysed again.
    two = proposals.find(1, "Two")
    assert two is not None
    out = await client.post("/api/libraries/1/unedit", json={"proposals": [one["id"], two["id"]]})
    assert (await out.json()) == {"discarded": 2}
    assert (await (await client.get("/api/libraries/1/sound")).json())["albums"] == 2
    listed = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    assert {a["folder"]: a["analysed"] for a in listed} == {
        "One": None,
        "Two": None,
        "Three": "proposed",
    }
    # Taken from what was kept: not analysed again.
    hooks = sound.sound_hooks(client.app[SOUND_KEY])
    assert hooks.prepare is not None
    prepared = hooks.prepare({"id": 0, "params": {"library": 1}}, "One")
    assert prepared["stored"] is not None
    started = await client.post("/api/libraries/1/sound", json={})
    assert (await started.json())["albums"] == 2
    await idle(client)
    for folder in ("One", "Two"):
        found = proposals.find(1, folder)
        assert found is not None and found["state"] == "edited" and found["chosen"]["sound"]


def test_an_analysis_kept_from_before_is_proposed_again_once_its_files_lack_it() -> None:
    """Analyses proposed before rc.20 and since undone or discarded weren't marked: one
    whose files have no tempo, key or mood, and that nothing waits to write, is proposed
    again."""
    edited = {"state": "edited"}
    applied = {"state": "applied"}
    bare = {"bpm": 0, "key": 0, "mood": 0}
    assert sound.proposed_again("proposed", applied, bare)
    assert sound.proposed_again("proposed", None, bare)
    assert not sound.proposed_again("proposed", edited, bare)
    assert not sound.proposed_again("proposed", applied, {**bare, "key": 2})
    assert not sound.proposed_again("nothing", applied, bare)
    assert not sound.proposed_again("waiting", applied, bare)
