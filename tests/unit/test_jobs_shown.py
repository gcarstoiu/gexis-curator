# SPDX-License-Identifier: GPL-3.0-or-later
"""The jobs the screens are sent: what runs and what ended last, not every job there ever was
(the review of release candidate 31), and what they go by of the rest."""

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from gexis_curator.db import SharedConnection, open_database
from gexis_curator.jobs import RECENT, Jobs

OLD, NEW = "2026-01-01T10:00:{:02d}+00:00", "2026-03-01T10:00:{:02d}+00:00"


@pytest.fixture
def jobs(tmp_path: Path) -> Jobs:
    conn: SharedConnection = open_database(tmp_path / "x.db")
    conn.execute(
        "INSERT INTO libraries (id, name, folder, mode, players, created) VALUES"
        " (1, 'Music', '/m', 'inplace', '[]', 'x')"
    )
    return Jobs(conn)


def put(jobs: Jobs, kind: str, state: str, at: str = "", queue: str = "1", **params: Any) -> int:
    return int(
        jobs.conn.execute(
            "INSERT INTO jobs (library, kind, state, params, created, started, finished)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (queue, kind, state, json.dumps(params), at or NEW.format(0), at or None, at or None),
        ).lastrowid
        or 0
    )


def test_what_runs_what_ended_last_and_what_the_screens_go_by(jobs: Jobs) -> None:
    first = put(jobs, "scan", "finished", OLD.format(1))
    report = put(jobs, "report", "finished", OLD.format(2), group=first)
    match = put(jobs, "match", "finished", OLD.format(3))
    waits = put(jobs, "apply", "paused", after=match)
    many = [put(jobs, "pick", "finished", NEW.format(n % 60), queue="1:you") for n in range(300)]
    cancelled = put(jobs, "edit", "cancelled", queue="1:you")
    runs = put(jobs, "apply", "running", queue="1:covers", find="covers")
    shown = [job["id"] for job in jobs.shown()]
    assert shown == sorted(shown, reverse=True)
    # Whatever is under way, with what it followed from; the library's newest check.
    assert {waits, match, runs, first, report} <= set(shown)
    assert cancelled in shown
    ended = [n for n in shown if n in many]
    assert len(ended) == RECENT and len(shown) == RECENT + 6
    # Those that ended last, whatever their numbers.
    left_out = {jobs.get(n)["finished"] for n in set(many) - set(shown)}  # type: ignore[index]
    there = {jobs.get(n)["finished"] for n in ended}  # type: ignore[index]
    assert max(left_out) <= min(there)
    # Undo and an album's Changes find every job by its number still.
    assert all(jobs.get(n) for n in many)


def test_a_library_loaded_long_ago_is_known_as_loaded(jobs: Jobs) -> None:
    assert jobs.facts()["loaded"] == {}
    first = put(jobs, "scan", "finished", OLD.format(1))
    put(jobs, "scan", "finished", NEW.format(1))
    assert jobs.facts()["loaded"] == {"1": {"id": first, "finished": OLD.format(1)}}


def test_how_many_ended_counts_on(jobs: Jobs) -> None:
    put(jobs, "apply", "finished", OLD.format(1), cover_only="x.jpg")
    put(jobs, "artists", "cancelled")
    assert jobs.facts()["ended"] == {"finished": 1, "cancelled": 1, "covers": 1, "artists": 1}
    for kind, params in (("apply", {"cover_only": "y"}), ("artist-files", {}), ("scan", {})):
        jobs.set_state(jobs.add("1", kind, ["a"], params), "finished")
    jobs.set_state(jobs.add("1", "apply", ["a"], {"cover_only": "z"}), "cancelled")
    counted = {"finished": 4, "cancelled": 2, "covers": 2, "artists": 2}
    assert jobs.facts()["ended"] == counted
    assert Jobs(jobs.conn).facts()["ended"] == counted


def test_thousands_of_old_jobs_cost_nothing(jobs: Jobs) -> None:
    names = {str(n): f"Artist {n}" for n in range(300)}
    jobs.conn.executemany(
        "INSERT INTO jobs (library, kind, state, params, created, started, finished)"
        " VALUES (?, 'artists', 'finished', ?, ?, ?, ?)",
        [
            ("1:artists", json.dumps({"names": names}), *(OLD.format(n % 60),) * 3)
            for n in range(9000)
        ],
    )
    put(jobs, "scan", "running")
    jobs.shown(), jobs.facts()
    began = time.perf_counter()
    for _ in range(10):
        shown = jobs.shown()
        jobs.facts()
    assert len(shown) == RECENT + 1
    assert (time.perf_counter() - began) / 10 < 0.05


def test_nothing_that_shows_a_job_changes_the_one_kept(jobs: Jobs) -> None:
    """Whoever is handed a finished job may change it (the jobs list takes `sort` out of its
    params): the next to ask gets it whole (F8 point 2)."""
    number = put(
        jobs,
        "apply",
        "finished",
        OLD.format(1),
        sort={"/m/a": {"groups": [1, 2]}},
        names={"x": "y"},
        listing=[{"id": 1}],
    )
    whole = json.loads(json.dumps(jobs.get(number)))

    def spoil(job: dict[str, Any]) -> None:
        job["params"].pop("sort", None)
        job["params"]["names"]["z"] = "w"
        job["params"]["listing"].append({"id": 2})
        job["params"]["added"] = 1
        job["units"]["total"] = 99
        job["outcomes"]["x"] = 1

    asks: list[Callable[[], dict[str, Any] | None]] = [
        lambda: jobs.get(number),
        lambda: next(j for j in jobs.all() if j["id"] == number),
        lambda: next(j for j in jobs.shown() if j["id"] == number),
    ]
    for ask in asks:
        got = ask()
        assert got is not None
        spoil(got)
        assert ask() == whole


def test_what_the_user_started_within_a_day_is_sent_however_many_came_after(jobs: Jobs) -> None:
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)

    def ago(minutes: int) -> str:
        return (now - timedelta(minutes=minutes)).isoformat()

    mine = [put(jobs, "artist-files", "finished", ago(600 + n), "1:you") for n in range(40)]
    older = put(jobs, "artist-files", "finished", ago(3 * 24 * 60), "1:you")
    other = [put(jobs, "edit", "finished", ago(5), queue="1:copy") for _ in range(RECENT + 50)]
    # A release picked for each of many albums, a job each: only the last of them.
    picks = [put(jobs, "pick", "finished", ago(1), "1:you") for _ in range(RECENT + 300)]
    shown = {job["id"] for job in jobs.shown()}
    assert set(mine) <= shown
    # Nothing of another's, or of a day ago, but the last that ended.
    assert older not in shown and not shown & set(other)
    assert len(shown & set(picks)) == RECENT
