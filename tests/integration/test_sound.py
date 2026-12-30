# SPDX-License-Identifier: GPL-3.0-or-later
"""The sound analysis through the preview and apply, two albums at once (Phase 16;
decision 0047), with Essentia's part stood in for by fixed values."""

import asyncio
import json
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

import mutagen
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import fresh, jobs, one_go, several, sound
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, ONE_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.jobs import SCHEDULER_KEY, Hooks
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


async def test_albums_are_analysed_side_by_side_and_written(client: Client, tmp_path: Path) -> None:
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
    assert found is not None and found["state"] == "applied" and found["chosen"]["sound"]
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
    music = tmp_path / "music"
    mp3 = MediaFile(str(music / "One" / "02 b.mp3"))
    assert (mp3.bpm, mp3.initial_key) == (120, "Am")
    assert several.read(music / "One" / "02 b.mp3") == {
        "genre": ["Rock", "Indie Rock"],
        "mood": ["Happy"],
    }
    assert MediaFile(str(music / "One" / "01 a.flac")).bpm == 98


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
    """Decision 0079: one album's Analyse in its panel runs at once, on the user's queue,
    beside a run held by its hours, and is written."""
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
    assert found is not None and found["state"] == "applied"
    assert (await client.post("/api/sound", json={"when": "any"})).status == 200
    await idle(client)


async def test_what_was_undone_is_offered_again_from_what_was_kept(
    client: Client, tmp_path: Path
) -> None:
    """rc.20 findings and decision 0082: an analysis written and undone counts as not
    analysed, and the next run writes it again from what was kept."""
    proposals = client.app[MATCH_KEY].proposals
    started = await client.post("/api/libraries/1/sound", json={})
    job = (await started.json())["job"]["id"]
    await idle(client)
    mp3 = tmp_path / "music" / "One" / "02 b.mp3"
    assert MediaFile(str(mp3)).initial_key == "Am"
    for folder in ("One", "Two"):  # each album by itself, from its Changes
        undone = await client.post(f"/api/jobs/{job}/undo", json={"folder": folder})
        assert undone.status == 202
    await idle(client)
    assert MediaFile(str(mp3)).initial_key is None
    # Undone, nothing waits to be written again (decision 0082): it had no proposal before.
    assert proposals.find(1, "One") is None
    assert (await (await client.get("/api/libraries/1/sound")).json())["albums"] == 2
    listed = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    assert {a["folder"]: a["analysed"] for a in listed} == {
        "One": None,
        "Two": None,
        "Three": "proposed",
    }
    # Taken from what was kept: not analysed again.
    hooks = sound.sound_hooks(client.app[SOUND_KEY], client.app[ONE_KEY])
    assert hooks.prepare is not None
    prepared = hooks.prepare({"id": 0, "params": {"library": 1}}, "One")
    assert prepared["stored"] is not None
    started = await client.post("/api/libraries/1/sound", json={})
    assert (await started.json())["albums"] == 2
    await idle(client)
    for folder in ("One", "Two"):
        found = proposals.find(1, folder)
        assert found is not None and found["state"] == "applied" and found["chosen"]["sound"]


async def test_what_was_found_goes_with_the_files_new_names(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sound, Rename, Undo of Sound, then Sound again: nothing was written the second time, as
    what was kept went by the old names, and the albums counted as done."""
    queue, music = client.app[JOBS_KEY], tmp_path / "music"

    def by_name(folder: str) -> dict[str, object]:
        kept = client.app[SOUND_KEY].sound.get(1, folder)
        assert kept is not None
        return dict(kept["sound"]["tracks"])

    for path in music.rglob("0*"):
        media = MediaFile(str(path))
        media.title, media.track, media.year = f"Song {path.stem[3:]}", int(path.name[:2]), 2001
        media.artist = media.albumartist = "Band"
        media.save()
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    started = await client.post("/api/libraries/1/sound", json={})
    job = (await started.json())["job"]["id"]
    await idle(client)
    before = by_name("One")
    assert set(before) == {"01 a.flac", "02 b.mp3"}
    body = {"folders": ["One", "Two", "Three"], "album": {}, "rename": True}
    assert (await client.post("/api/libraries/1/edit", json=body)).status == 202
    await idle(client)
    folders = {
        next(f["tags"]["album"] for f in a["files"]): a["folder"]
        for a in client.app[MATCH_KEY].libraries.albums(1)
    }
    one = folders["One"]
    names = {p.name for p in (music / one).iterdir()}
    assert one != "One" and names.isdisjoint(before) and set(by_name(one)) == names
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    mp3 = next((music / one).glob("*.mp3"))
    assert MediaFile(str(mp3)).initial_key is None
    # Proposed again from what was kept, as the curator does it.
    monkeypatch.setitem(client.app[SCHEDULER_KEY].kinds, "sound", jobs.KINDS["sound"])
    started = await client.post("/api/libraries/1/sound", json={})
    again = (await started.json())["job"]["id"]
    await idle(client)
    assert (queue.get(again) or {})["outcomes"] == {"applied": 3}
    assert MediaFile(str(mp3)).initial_key == "Am"


@pytest.fixture
async def large(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    """A folder of seven tracks, analysed two at a time (kinds_for_tests.piece_of_sound)."""
    folder = tmp_path / "music" / "Podcast"
    folder.mkdir(parents=True)
    for n in range(1, 8):
        shutil.copyfile(AUDIO / "silence.mp3", folder / f"{n:02d}.mp3")
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "music",))
    kinds = {**jobs.KINDS, "sound": "kinds_for_tests:piece_of_sound"}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=kinds)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(tmp_path / "music"), "mode": "inplace", "players": ["lyrion"]}
    assert (await client.post("/api/libraries", json={**body, "load": "load"})).status == 201
    await idle(client)
    return client


async def begun(client: Client, pieces: int) -> int:
    """An analysis of the whole library, once so many pieces of its folder are kept."""
    started = await client.post("/api/libraries/1/sound", json={})
    job = int((await started.json())["job"]["id"])
    for _ in range(600):
        kept = client.app[SOUND_KEY].sound.get(1, "Podcast")
        if kept and len((kept["sound"].get("part") or kept["sound"])["tracks"]) >= 2 * pieces:
            return job
        await asyncio.sleep(0.02)
    raise TimeoutError


async def test_a_large_folder_is_analysed_a_piece_at_a_time(large: Client, tmp_path: Path) -> None:
    client, noted = large, tmp_path / "analysed"
    queue = client.app[JOBS_KEY]
    job = await begun(client, 1)
    assert (await client.post(f"/api/jobs/{job}/cancel", json={})).status == 200
    await idle(client)
    while client.app[SCHEDULER_KEY].current.get(job):
        await asyncio.sleep(0.02)
    done = noted.read_text().split()
    assert 2 <= len(done) < 7 and queue.state(job) == "cancelled"
    # In part, it isn't analysed yet: Library offers it, and another run goes on from there.
    assert (await (await client.get("/api/libraries/1/sound")).json())["albums"] == 1
    [listed] = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    assert listed["analysed"] is None
    shown = await client.get("/api/libraries/1/sound/album", params={"folder": "Podcast"})
    assert (await shown.json())["sound"] is None
    job = await begun(client, 2)
    assert (await client.post(f"/api/jobs/{job}/pause", json={})).status == 200
    while client.app[SCHEDULER_KEY].current.get(job):
        await asyncio.sleep(0.02)
    assert queue.results(job)[0]["state"] == "pending"
    assert (await client.post(f"/api/jobs/{job}/resume", json={})).status == 200
    await idle(client)
    # Each track once, and the styles by all of them: 0.1 to 0.7 come to 0.4 for the first.
    assert noted.read_text().split() == [f"{n:02d}" for n in range(1, 8)]
    kept = client.app[SOUND_KEY].sound.get(1, "Podcast")
    assert kept is not None and len(kept["sound"]["tracks"]) == 7
    assert kept["sound"]["styles"] == [["Rock---Indie", 0.4], ["Folk", 0.1]]
    assert (queue.get(job) or {})["outcomes"] == {"applied": 1}


async def test_a_folder_changed_since_a_piece_was_kept_is_analysed_anew(
    large: Client, tmp_path: Path
) -> None:
    job = await begun(large, 1)
    assert (await large.post(f"/api/jobs/{job}/cancel", json={})).status == 200
    while large.app[SCHEDULER_KEY].current.get(job):
        await asyncio.sleep(0.02)
    (tmp_path / "music" / "Podcast" / "01.mp3").unlink()
    await large.post("/api/libraries/1/scan", json={})
    await idle(large)
    (tmp_path / "analysed").unlink()
    await large.post("/api/libraries/1/sound", json={})
    await idle(large)
    assert (tmp_path / "analysed").read_text().split() == [f"{n:02d}" for n in range(2, 8)]


async def test_a_file_replaced_while_its_piece_is_analysed_is_analysed_anew(
    large: Client, tmp_path: Path
) -> None:
    await large.post("/api/libraries/1/sound", json={})
    noted = tmp_path / "analysed"
    for _ in range(600):
        if noted.exists():
            break
        await asyncio.sleep(0.01)
    # As a check finds it: the first piece, of two files, is still under way.
    conn = large.app[JOBS_KEY].conn
    conn.execute("UPDATE files SET mtime_ns = mtime_ns + 1 WHERE name = '01.mp3'")
    assert large.app[SOUND_KEY].sound.get(1, "Podcast") is None
    await idle(large)
    names = [f"{n:02d}" for n in range(1, 8)]
    assert noted.read_text().split() == [*names[:2], *names]


async def test_an_album_none_of_whose_tracks_could_be_analysed(
    large: Client, tmp_path: Path
) -> None:
    """It counted as analysed, with nothing found, and was never offered again."""
    queue = large.app[JOBS_KEY]
    (tmp_path / "broken").touch()

    async def came() -> tuple[str, int]:
        started = await large.post("/api/libraries/1/sound", json={"folders": ["Podcast"]})
        job = (await started.json())["job"]["id"]
        await idle(large)
        [why] = (await (await large.get(f"/api/jobs/{job}/came")).json())["whys"]
        assert why["kind"] == "failed" and (queue.get(job) or {})["outcomes"] == {"not analysed": 1}
        return why["why"], (await (await large.get("/api/libraries/1/sound")).json())["albums"]

    why = "None of its 7 tracks could be analysed: their sound couldn’t be decoded."
    # Still to do after the first time; after the second it stays out, and says so.
    assert await came() == (why, 1)
    again = f"{why} It isn’t offered again. Start Sound from its page to try once more."
    assert await came() == (again, 0)
    (tmp_path / "broken").unlink()
    await large.post("/api/libraries/1/sound", json={"folders": ["Podcast"]})
    await idle(large)
    kept = large.app[SOUND_KEY].sound.get(1, "Podcast")
    assert kept is not None and kept["state"] == "proposed"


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


async def refreshed(
    client: Client, store: fresh.Store, folder: str, mine: bool = False
) -> dict[str, Any]:
    """An album's sound refreshed: the job, and what it said of the album."""
    hooks = sound.sound_hooks(client.app[SOUND_KEY], client.app[ONE_KEY], store)
    cast("dict[str, Hooks]", client.app[SCHEDULER_KEY].hooks)["sound"] = hooks
    params = {"refresh": {"group": "g", "mine": mine}}
    job = one_go.start(client.app[JOBS_KEY], 1, "sound", [folder], params)
    client.app[SCHEDULER_KEY].poke()
    await idle(client)
    return {"job": job, **store.of(job)[folder]}


def rows(entries: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    return [(r["field"], r["was"], r["to"]) for e in entries for r in e["rows"]]


HEARD = {
    "track": {"bpm": 131.6, "moods": {"mood_happy": 0.1, "mood_sad": 0.9}},
    "styles": [["Electronic---Techno", 0.6]],
}


@pytest.mark.parametrize("noted", [True, False])
async def test_a_refresh_replaces_what_the_analysis_wrote_and_is_undone(
    client: Client, tmp_path: Path, noted: bool
) -> None:
    """noted: whether what was written is kept with the analysis, as it wasn't before."""
    store, two = fresh.Store(tmp_path / "fresh"), tmp_path / "music" / "Two"
    await client.post("/api/libraries/1/sound", json={"folders": ["Two"]})
    await idle(client)
    kept = client.app[SOUND_KEY].sound
    if not noted:
        found = kept.get(1, "Two")
        assert found is not None
        tracks = {
            n: {k: v for k, v in t.items() if k != "wrote"}
            for n, t in found["sound"]["tracks"].items()
        }
        kept.keep(1, "Two", "proposed", {**found["sound"], "tracks": tracks})
    before = {p.name: p.read_bytes() for p in two.iterdir()}
    came = await refreshed(client, store, "Two")
    assert came["changes"] == [] and came["same"] == {"sound": 2}
    assert {p.name: p.read_bytes() for p in two.iterdir()} == before
    (tmp_path / "heard.json").write_text(json.dumps(HEARD))
    came = await refreshed(client, store, "Two")
    # The genre that came with the files stays; the style is the new one alone.
    assert rows(came["changes"]) == [
        ("Tempo", "120", "132"),
        ("Moods", "Happy", "Sad"),
        ("Styles", "Rock, Indie Rock", "Rock, Techno"),
    ]
    assert came["changes"][0]["n"] == 2 and came["kept"] == [] and came["same"] == {"sound": 0}
    for name in ("01 a.flac", "02 b.mp3"):
        assert MediaFile(str(two / name)).bpm == 132
        assert several.read(two / name) == {"genre": ["Rock", "Techno"], "mood": ["Sad"]}
    assert (await client.post(f"/api/jobs/{came['job']}/undo", json={})).status == 202
    await idle(client)
    assert {p.name: p.read_bytes() for p in two.iterdir()} == before
    # As analysed as it was: not offered again for what it has.
    assert "Two" not in client.app[SOUND_KEY].wanted(1)
    came = await refreshed(client, store, "Two")
    assert rows(came["changes"])[2] == ("Styles", "Rock, Indie Rock", "Rock, Techno")


async def test_a_refresh_leaves_a_tempo_that_isnt_the_curators(
    client: Client, tmp_path: Path
) -> None:
    """Edited by hand, or in the file when it came: what the analysis says is told."""
    store, music = fresh.Store(tmp_path / "fresh"), tmp_path / "music"
    await client.post("/api/libraries/1/sound", json={"folders": ["One", "Two"]})
    await idle(client)
    tracks = {"02 b.mp3": {"bpm": 60}}
    body = {"folders": ["Two"], "album": {}, "tracks": tracks, "write": True}
    assert (await client.post("/api/libraries/1/edit", json=body)).status == 202
    await idle(client)
    came = await refreshed(client, store, "Two")
    assert came["changes"] == [] and came["same"] == {"sound": 1}
    assert rows(came["kept"]) == [("Tempo", "60", "120")]
    assert MediaFile(str(music / "Two" / "02 b.mp3")).bpm == 60
    came = await refreshed(client, store, "One")
    assert came["changes"] == [] and rows(came["kept"]) == [("Tempo", "98", "120")]
    came = await refreshed(client, store, "Two", mine=True)
    assert rows(came["changes"]) == [("Tempo", "60", "120")] and came["kept"] == []
    assert MediaFile(str(music / "Two" / "02 b.mp3")).bpm == 120


async def test_a_large_folder_is_refreshed_a_piece_at_a_time(large: Client, tmp_path: Path) -> None:
    store = fresh.Store(tmp_path / "fresh")
    await large.post("/api/libraries/1/sound", json={})
    await idle(large)
    (tmp_path / "analysed").unlink()
    came = await refreshed(large, store, "Podcast")
    # Each once more, and what was written before is still known for the curator's.
    assert (tmp_path / "analysed").read_text().split() == [f"{n:02d}" for n in range(1, 8)]
    assert came["changes"] == [] and came["kept"] == [] and came["same"] == {"sound": 7}
    kept = large.app[SOUND_KEY].sound.get(1, "Podcast")
    assert kept is not None and kept["state"] == "proposed"
    assert kept["sound"]["tracks"]["01.mp3"]["wrote"]["bpm"] == [120]


@pytest.mark.parametrize("known", [True, False])
async def test_a_mood_that_came_with_the_files_stays(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, known: bool
) -> None:
    """Heard, but not surely enough to be the curator's, in an album analysed before what it wrote
    was noted. known: whether its write says what it added."""
    store, two = fresh.Store(tmp_path / "fresh"), tmp_path / "music" / "Two"
    track = mutagen.File(str(two / "01 a.flac"))
    assert track is not None
    track["MOOD"] = ["Sad"]
    track.save()
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    heard = {"track": {"moods": {"mood_happy": 0.9, "mood_sad": 0.55}}}
    (tmp_path / "heard.json").write_text(json.dumps(heard))
    await client.post("/api/libraries/1/sound", json={"folders": ["Two"]})
    await idle(client)
    before = several.read(two / "01 a.flac")
    assert before["mood"] == ["Sad", "Happy"]
    app = client.app
    found = app[SOUND_KEY].sound.get(1, "Two")
    assert found is not None
    for each in found["sound"]["tracks"].values():
        each.pop("wrote", None)
    app[SOUND_KEY].sound.keep(1, "Two", "proposed", found["sound"])
    if not known:
        monkeypatch.setattr(sound, "_added_by", lambda _found: {})
    came = await refreshed(client, store, "Two")
    assert came["changes"] == [] and several.read(two / "01 a.flac") == before
