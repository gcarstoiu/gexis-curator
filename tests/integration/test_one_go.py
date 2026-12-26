# SPDX-License-Identifier: GPL-3.0-or-later
"""Library's actions in one go (decision 0107): what they do about an album something else is
on, one that is gone, and one that can't be written; what they came to, as their sheet shows
it; and what a version before left waiting. What they write is in test_every_action.py."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from test_every_action import Curator, curator  # noqa: F401  (a fixture)
from world_for_tests import ident

from gexis_curator import one_go
from gexis_curator.app import JOBS_KEY
from gexis_curator.apply import APPLY_KEY, write_waiting
from gexis_curator.jobs import SCHEDULER_KEY, came
from gexis_curator.proposals import MATCH_KEY

pytestmark = pytest.mark.parametrize("curator", ["inplace"], indirect=True)
OWN = "Aldo/2001 - Own Tags"


async def test_an_album_something_else_is_on_is_passed_over_and_come_back_to(
    curator: Curator,  # noqa: F811
) -> None:
    app = curator.client.app
    jobs, proposals = app[JOBS_KEY], app[MATCH_KEY].proposals
    # As while another job has it: an album being written.
    proposals.keep(
        1,
        OWN,
        "applying",
        [],
        {"release": None, "changes": [], "cover": None},
        {"was": "applied"},
        None,
    )
    other = jobs.add("1", "apply", [OWN], {"library": 1})
    jobs.set_state(other, "paused")
    started = await curator.start("clean", [OWN, "Cyd/2004 - Alone", "Aldo/2002 - Second"])
    for _ in range(200):
        await asyncio.sleep(0.05)
        if not jobs.runnable():
            break
    results = {u["subject"]: u["result"] for u in jobs.results(started)}
    # The others were done; the job that has it is paused, so it is left, with why.
    assert results["Cyd/2004 - Alone"]["state"] == "applied"
    assert (results[OWN]["state"], results[OWN]["code"]) == ("not applied", "busy")
    found = came(jobs.results(started))
    assert (found["written"], found["failed"], found["left"]) == (2, 1, 0)
    assert found["whys"][0]["subjects"] == [OWN]
    # Free again, Try again does it.
    jobs.set_state(other, "cancelled")
    row = proposals.find(1, OWN)
    assert row is not None
    proposals.forget(row["id"])
    again = await curator.start("clean", [OWN])
    await curator.idle()
    assert jobs.results(again)[0]["result"]["state"] == "applied"


async def test_an_album_gone_since_is_no_failure(curator: Curator) -> None:  # noqa: F811
    libraries = curator.client.app[MATCH_KEY].libraries
    curator.client.app[SCHEDULER_KEY].on[("1", OWN)] = 99  # held, until it is gone
    started = await curator.start("rename", [OWN])
    await asyncio.sleep(0.2)
    libraries.left(1, OWN, [])
    curator.client.app[SCHEDULER_KEY].on.clear()
    await curator.idle()
    [unit] = curator.client.app[JOBS_KEY].results(started)
    assert unit["result"]["state"] == "nothing" and "gone" in unit["result"]["reason"]


async def test_what_couldnt_be_written_leaves_the_album_as_it_was(
    curator: Curator,  # noqa: F811
) -> None:
    """The service down as covers are fetched: why, by reason, and nothing held."""
    world = curator.root.parents[1] / "world" / "world.json"
    world.write_text(
        world.read_text().replace('{"covers"', '{"down": ["coverartarchive.org"], "covers"')
    )
    started = await curator.start("covers", [OWN, "Kim/2013 - Nothing Known"])
    await curator.idle()
    shown = await curator.ask(f"/api/jobs/{started}/came")
    assert (shown["written"], shown["without"], shown["failed"]) == (0, 0, 2)
    [why] = shown["whys"]
    assert (why["kind"], why["n"]) == ("failed", 2) and "Cover Art Archive" in why["why"]
    assert sorted(why["names"]) == ["Nothing Known", "Own Tags"]
    assert curator.client.app[MATCH_KEY].proposals.find(1, OWN) is None
    # And one no source has a cover for is no failure.
    world.write_text(world.read_text().replace('"coverartarchive.org"', ""))
    started = await curator.start("covers", ["Kim/2013 - Nothing Known"])
    await curator.idle()
    shown = await curator.ask(f"/api/jobs/{started}/came")
    assert (shown["without"], shown["failed"], shown["whys"][0]["kind"]) == (1, 0, "without")


async def test_what_a_version_before_left_waiting_is_done_at_its_start(
    curator: Curator,  # noqa: F811
) -> None:
    app = curator.client.app
    matches, jobs = app[MATCH_KEY], app[JOBS_KEY]
    conn = matches.proposals.conn
    # Lyrics asked for, which waited for a clean-up to be written; and a cover found, which
    # waited to be checked: its address names its release, as nothing else did.
    conn.execute(
        "INSERT INTO asked (library_id, folder, action, waits, created) VALUES"
        " (1, ?, 'lyrics', 'clean', 'now'), (1, 'Gone/Album', 'lyrics', 'clean', 'now')",
        ("Aldo/2002 - Second",),
    )
    release = ident("Own Tags")
    cover = {"source": "caa", "url": f"http://coverartarchive.org/release/{release}/1.jpg"}
    names = sorted(p.name for p in (curator.root / OWN).iterdir())
    chosen: dict[str, Any] = {
        "release": None,
        "changes": [{"file": n, "tags": [], "path": None} for n in names],
        "cover": cover,
    }
    matches.proposals.keep(1, OWN, "edited", [], chosen, {"pre_edit": None}, None)
    one_go.adopt(matches, jobs, write_waiting(app[APPLY_KEY]))
    app[SCHEDULER_KEY].poke()
    await curator.idle()
    assert (curator.root / OWN / "cover.jpg").is_file()
    assert (curator.root / "Aldo/2002 - Second" / "01 Song 1.lrc").is_file()
    assert conn.execute("SELECT COUNT(*) FROM asked").fetchone() == (0,)
    assert curator.failures() == []
    before = len(jobs.all())
    one_go.adopt(matches, jobs, write_waiting(app[APPLY_KEY]))  # once only
    assert len(jobs.all()) == before
    assert Path(curator.root / OWN).is_dir()


async def test_clean_up_goes_by_what_the_check_read_several_at_once(
    curator: Curator,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decision 0110: which files have the old tags is known, so they aren't read for it; and
    several albums are written at once, each by a worker of its own."""
    app = curator.client.app
    scheduler, jobs = app[SCHEDULER_KEY], app[JOBS_KEY]
    asked, abreast = [], []
    real = scheduler._asked

    async def watched(key: str, number: int, job: Any, subject: str, made: Any) -> Any:
        asked.append((job["kind"], key))
        abreast.append(len(scheduler.current.get(number) or []))
        return await real(key, number, job, subject, made)

    monkeypatch.setattr(scheduler, "_asked", watched)
    old = [OWN, "Cyd/2004 - Alone", "Aldo/2002 - Second", "Aldo/2003 - Third"]
    rows = (await curator.ask("/api/libraries/1/albums"))["albums"]
    old = [a["folder"] for a in rows if a["folder"] in old and a["old"]]
    assert len(old) >= 3
    started = await curator.start("clean", old)
    await curator.idle()
    ours = [(kind, key) for kind, key in asked if key.startswith("1:clean")]
    assert {kind for kind, _ in ours} == {"apply"}  # none was read for what it has
    assert max(abreast) == 3 and {key for _, key in ours} == {f"1:clean#{n}" for n in range(3)}
    assert all(u["result"]["state"] == "applied" for u in jobs.results(started))
    # Asked again, there is nothing left to clear, and no worker is asked at all.
    asked.clear()
    tags = (jobs.get(started) or {})["params"]["clean"]
    body = {"folders": old[:1], "album": {}, "clean": tags, "keep": []}
    again = (await curator.ask("/api/libraries/1/edit", body))["job"]["id"]
    await curator.idle()
    assert jobs.results(again)[0]["result"]["state"] == "no old tags"
    assert not [key for _, key in asked if key.startswith("1:clean")]
