# SPDX-License-Identifier: GPL-3.0-or-later
"""A job's progress per service and its time left (Phase 8, criterion 1)."""

from __future__ import annotations

from pathlib import Path

from gexis_curator.db import open_database
from gexis_curator.jobs import Jobs, plain, progress
from gexis_curator.limits import Limiter, named


def jobs_with(tmp_path: Path, total: int, finished: list[str]) -> tuple[Jobs, int]:
    jobs = Jobs(open_database(tmp_path / "curator.db"))
    job = jobs.add("1", "match", [f"album {i}" for i in range(total)])
    for seq, when in enumerate(finished):
        jobs.unit_finished(job, seq, "done", {"state": "sure"})
        jobs.conn.execute(
            "UPDATE units SET finished = ? WHERE job_id = ? AND seq = ?", (when, job, seq)
        )
    return jobs, job


def test_requests_left_follow_the_job_s_own_average(tmp_path: Path) -> None:
    jobs, job = jobs_with(tmp_path, 10, ["2026-12-15T22:00:00+00:00", "2026-12-15T22:00:12+00:00"])
    jobs.count_requests(job, {"musicbrainz.org": 7, "coverartarchive.org": 1})
    jobs.count_requests(job, {"musicbrainz.org": 5, "ia800.us.archive.org": 1})
    limiter = Limiter({"musicbrainz.org": 2.0, "coverartarchive.org": 1.0})
    shown = progress(jobs, limiter, jobs.get(job) or {})
    services = {s["name"]: s for s in shown["services"]}
    # 12 requests over 2 albums: 6 an album, 8 albums left, 2 seconds apart.
    assert services["MusicBrainz"] == {
        "name": "MusicBrainz",
        "done": 12,
        "left": 48,
        "every": 2.0,
        "busy": False,
        "until": None,
        "seconds_left": 96,
    }
    assert services["Cover Art Archive"]["done"] == 2
    # The last two albums finished 12 seconds apart: 8 left take about 96 seconds.
    assert shown["seconds_left"] == 96


def test_a_refusing_service_has_no_time_left(tmp_path: Path) -> None:
    jobs, job = jobs_with(tmp_path, 4, ["2026-12-15T22:00:00+00:00"])
    jobs.count_requests(job, {"musicbrainz.org": 6})
    limiter = Limiter({"musicbrainz.org": 2.0})
    limiter.answered("musicbrainz.org", 503)
    [service] = progress(jobs, limiter, jobs.get(job) or {})["services"]
    assert service["busy"] and service["seconds_left"] is None and service["every"] == 4.0


def test_a_job_with_nothing_done_has_no_estimate(tmp_path: Path) -> None:
    jobs, job = jobs_with(tmp_path, 4, [])
    assert progress(jobs, Limiter(), jobs.get(job) or {}) == {
        "services": [],
        "waiting_for": [],
        "seconds_left": None,
    }


def test_hosts_are_named_as_their_services() -> None:
    assert named("musicbrainz.org") == "MusicBrainz"
    assert named("ia601605.us.archive.org") == "Cover Art Archive"
    assert named("example.org") == "example.org"


def test_the_user_s_mirror_is_named_as_that(tmp_path: Path) -> None:
    jobs, job = jobs_with(tmp_path, 4, ["2026-12-15T22:00:00+00:00"])
    jobs.count_requests(job, {"192.0.2.7": 6})
    limiter = Limiter()
    limiter.names["192.0.2.7"] = "MusicBrainz (your mirror)"
    [service] = progress(jobs, limiter, jobs.get(job) or {})["services"]
    assert service["name"] == "MusicBrainz (your mirror)"


def test_a_host_refusing_lately_is_busy_whatever_its_gap(tmp_path: Path) -> None:
    jobs, job = jobs_with(tmp_path, 4, ["2026-12-15T22:00:00+00:00"])
    jobs.count_requests(job, {"mirror.local": 6})
    now = [100.0]
    limiter = Limiter({"mirror.local": 0.0}, clock=lambda: now[0])
    limiter.answered("mirror.local", 503)
    [service] = progress(jobs, limiter, jobs.get(job) or {})["services"]
    assert service["busy"] and service["seconds_left"] is None
    # Answering again, it has no gap again either.
    now[0] += 31
    for _ in range(20):
        limiter.answered("mirror.local", 200)
    [service] = progress(jobs, limiter, jobs.get(job) or {})["services"]
    assert not service["busy"]
    assert service["seconds_left"] is None  # no limit: no time to give


def test_errors_are_shown_without_the_exceptions_they_passed_through() -> None:
    assert plain("Failed: TokenMissing: Discogs needs your token.") == "Discogs needs your token."
    assert plain("Failed: MusicBrainz answered HTTP 503") == "MusicBrainz answered HTTP 503"
    assert plain("The worker stopped.") == "The worker stopped."
    assert (
        plain(
            "Failed: ConnectionError: HTTPSConnectionPool(host='musicbrainz.org', port=443): Max"
            " retries exceeded with url: /ws/2/release/1 (Caused by NewConnectionError(...))"
        )
        == "MusicBrainz couldn’t be reached."
    )
