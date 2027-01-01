# SPDX-License-Identifier: GPL-3.0-or-later
# ruff: noqa: F811
"""History: one row for each action taken, and the Undo of each, on the actions the curator
really ran over made-up music (test_every_action.py, test_refresh_artists.py), and on rows put
in by hand for paging, age and size."""

import json
import time
from pathlib import Path
from typing import Any

import pytest
from albums_for_tests import MB, begin
from albums_for_tests import idle as settled
from loose_for_tests import begun, single
from loose_for_tests import idle as loose_idle
from test_each_album_goes import pressed, two
from test_every_action import CHECKS, Curator, curator, folders_of, snapshot  # noqa: F401
from test_refresh_artists import BAND, DUETS, KITE, NEW, OLD, ClientMaker, Setup, drawn, idle
from test_refresh_artists import of as of_setup  # noqa: F401

from gexis_curator import apply
from gexis_curator.app import JOBS_KEY
from gexis_curator.artists import ARTISTS_KEY, album_hooks, queue_albums
from gexis_curator.jobs import SCHEDULER_KEY


async def rows(c: Curator, library: int | None = None, query: str = "") -> list[dict[str, Any]]:
    got = await c.ask(f"/api/history?library={library or c.library}{query}")
    return list(got["actions"])


async def items(c: Curator, job: int) -> list[dict[str, Any]]:
    got = await c.ask(f"/api/history/{job}?library={c.library}")
    assert got["total"] == len(got["items"])
    return list(got["items"])


def of_job(found: list[dict[str, Any]], title: str) -> dict[str, Any]:
    return next(a for a in found if a["title"] == title)


def of_job_id(found: list[dict[str, Any]], job: int) -> dict[str, Any]:
    return next(a for a in found if a["id"] == job)


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, str | None, Any]]:
    """What the question is asked, and a plain answer."""
    seen: list[tuple[int, str | None, Any]] = []

    async def question(service: Any, of: dict[str, Any], folder: str | None, album: Any) -> Any:
        seen.append((of["id"], folder, album))
        return {
            "how": "copy" if of["params"].get("copies") else "back",
            "albums": 1 if folder else 3,
            "title": None,
            "files": None,
            "from": None,
            "what": of["params"].get("what") or [],
            "when": of["created"],
            "later": [],
            "more": 0,
            "stays": [],
            "seen": 4711,
        }

    monkeypatch.setattr(apply, "question", question)
    return seen


async def test_real_actions_are_rows_that_go_back(curator: Curator, asked: list[Any]) -> None:
    before = snapshot(curator.root)
    folders = (await folders_of(curator))[:3]
    started = {}
    for action in ("lyrics", "rename", "clean", "artists"):
        started[action] = await curator.start(action, folders)
        await curator.idle()
    found = await rows(curator)
    lyrics = of_job(found, "Look up lyrics for 3 albums")
    assert (lyrics["id"], lyrics["icon"], lyrics["act"]) == (
        started["lyrics"],
        "lyrics",
        "Look up lyrics",
    )
    assert lyrics["line"] == "3 written" and lyrics["opens"] and lyrics["can"] == 3
    assert (lyrics["undone"], lyrics["undone_at"], lyrics["why"], lyrics["undoing"]) == (
        0,
        None,
        None,
        [],
    )
    clean = of_job(found, "Clean up 3 albums")
    assert (clean["icon"], clean["line"], clean["act"]) == ("clean", "Old tags removed", "Clean up")
    pictures = of_job(found, "Look up pictures and biographies for 3 artists")
    assert (pictures["icon"], pictures["can"], pictures["line"]) == ("artists", 3, "3 written")
    # Newest first, by when they began and then by number.
    assert [a["id"] for a in found] == sorted((a["id"] for a in found), reverse=True)
    one = await items(curator, lyrics["id"])
    assert [i["can"] for i in one] == [True] * 3 and all(i["title"] and i["artist"] for i in one)
    assert {i["undoing"] for i in one} == {False}
    # The question of a whole row, and of one album of it.
    if "move" not in {a["icon"] for a in found}:
        said = await curator.ask(f"/api/history/{lyrics['id']}/undo?library={curator.library}")
        assert said["title"] is None and said["albums"] == 3
        said = await curator.ask(
            f"/api/history/{lyrics['id']}/undo?library={curator.library}&key={one[0]['key']}"
        )
        assert said["title"] == one[0]["title"] and said["seen"] == 4711
        assert asked[-1][0:2] == (lyrics["id"], folders[0])
    # One album of it goes back: the row says so, the others stay.
    done = await curator.ask(f"/api/history/{lyrics['id']}/undo", {"key": one[0]["key"]})
    assert done["job"]["kind"] == "undo" and done["stays"] == []
    await curator.idle()
    row = of_job(await rows(curator), "Look up lyrics for 3 albums")
    assert (row["can"], row["undone"]) == (2, 1) and row["undone_at"]
    assert f"undone for {one[0]['title']}" in row["line"]
    again = await items(curator, lyrics["id"])
    assert (again[0]["can"], bool(again[0]["undone_at"])) == (False, True) or any(
        i["undone_at"] for i in again
    )
    # All of every row goes back, each by itself.
    nothing = []
    for action in ("lyrics", "rename", "clean", "artists"):
        job = started[action]
        if not of_job_id(await rows(curator), job)["can"]:
            # Music copied in with the right names has none to write: the row says so.
            assert of_job_id(await rows(curator), job)["why"] == "No files changed"
            nothing.append(job)
            continue
        await curator.ask(f"/api/history/{job}/undo", {})
        await curator.idle()
    assert curator.failures() == [] and len(nothing) <= 1
    for a in await rows(curator):
        if a["id"] in started.values() and a["id"] not in nothing:
            assert (a["can"], a["why"], a["undoing"]) == (0, None, []), a
            assert a["undone"] == 3 and a["undone_at"], a
    assert snapshot(curator.root) == before


async def test_a_copy_names_where_it_came_from(curator: Curator, asked: list[Any]) -> None:
    if curator.library == 1:
        pytest.skip("this one is in place")
    found = await rows(curator)
    copy = of_job(found, "Copy 13 albums into the library")
    assert (copy["icon"], copy["act"], copy["line"], copy["can"]) == (
        "move",
        "Copy",
        "From old",
        13,
    )
    said = await curator.ask(f"/api/history/{copy['id']}/undo?library=2")
    assert said["title"] is None  # of several: none is named
    assert asked[-1][1:] == (None, None)
    one = await items(curator, copy["id"])
    assert len(one) == 13 and one[0]["title"]


async def test_an_undo_under_way_is_told_of_the_row_and_of_its_album(
    curator: Curator,
) -> None:
    folders = (await folders_of(curator))[:2]
    job = await curator.start("lyrics", folders)
    await curator.idle()
    one = await items(curator, job)
    jobs = curator.client.app[JOBS_KEY]
    # Two Undos, each for an album of its own, held so that they are under way.
    first = await curator.ask(f"/api/history/{job}/undo", {"key": one[0]["key"]})
    second = await curator.ask(f"/api/history/{job}/undo", {"key": one[1]["key"]})
    for made in (first, second):
        jobs.set_state(made["job"]["id"], "paused")
    now = await items(curator, job)
    assert [i["undoing"] for i in now] == [True, True]
    assert of_job(await rows(curator), "Look up lyrics for 2 albums")["undoing"] == [
        first["job"]["id"],
        second["job"]["id"],
    ]
    jobs.set_state(first["job"]["id"], "cancelled")
    assert [i["undoing"] for i in await items(curator, job)] == [False, True]
    # The whole of it, under way: every album shows it.
    jobs.set_state(second["job"]["id"], "cancelled")
    whole = await curator.ask(f"/api/history/{job}/undo", {})
    jobs.set_state(whole["job"]["id"], "paused")
    assert [i["undoing"] for i in await items(curator, job)] == [True, True]
    jobs.set_state(whole["job"]["id"], "cancelled")
    curator.client.app[SCHEDULER_KEY].poke()


async def test_a_job_whose_records_were_cleared_says_so(curator: Curator) -> None:
    job = await curator.start("lyrics", (await folders_of(curator))[:2])
    await curator.idle()
    undo = curator.client.app[apply.APPLY_KEY].undo
    undo.conn.execute("DELETE FROM undo WHERE job_id = ?", (job,))
    row = of_job(await rows(curator), "Look up lyrics for 2 albums")
    assert (row["can"], row["undone"], row["why"]) == (0, 0, "Its undo records were cleared")
    one = await items(curator, job)
    assert {i["why"] for i in one} == {"Its undo records were cleared"}
    assert not any(i["can"] for i in one)


async def test_a_question_for_a_key_that_isnt_its_own_is_refused(curator: Curator) -> None:
    job = await curator.start("lyrics", (await folders_of(curator))[:2])
    await curator.idle()
    client = curator.client
    got = await client.get(f"/api/history/{job}/undo?library={curator.library}&key=nonsense")
    assert got.status == 422
    bad = await client.post(f"/api/history/{job}/undo", json={"key": "nonsense"})
    assert bad.status == 422
    assert (await client.get("/api/history/999?library=1")).status == 404
    assert (await client.get("/api/history?library=99")).status == 404
    assert (await client.get("/api/history")).status == 422
    assert (await client.get("/api/history?library=1&before=garbage")).status == 400
    assert (await client.get("/api/history?library=1&limit=0")).status == 422


# ---- rows put in by hand ----


def put(
    c: Curator,
    kind: str,
    queue: str,
    params: dict[str, Any],
    units: list[tuple[str, str, Any]],
    at: str,
    state: str = "finished",
) -> int:
    conn = c.client.app[JOBS_KEY].conn
    cursor = conn.execute(
        "INSERT INTO jobs (library, kind, state, params, created, started, finished)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (queue, kind, state, json.dumps(params), at, at, at),
    )
    job = int(cursor.lastrowid or 0)
    conn.executemany(
        "INSERT INTO units (job_id, seq, subject, state, result, finished) VALUES (?,?,?,?,?,?)",
        [
            (job, n, s, st, r if isinstance(r, str) else json.dumps(r), at)
            for n, (s, st, r) in enumerate(units)
        ],
    )
    return job


def day(n: int, minute: int = 0) -> str:
    return f"2026-12-{n:02d}T10:{minute:02d}:00+00:00"


async def test_each_kind_is_a_row_or_not(curator: Curator) -> None:
    lib = curator.library
    root = {"library": lib}
    own = f"{lib}"
    made = {
        "match": put(
            curator,
            "match",
            own,
            root,
            [
                ("A", "done", {"state": "sure"}),
                ("B", "done", {"state": "picked"}),
                ("C", "done", {"state": "review"}),
            ],
            day(1),
        ),
        "extras": put(curator, "match", own, {**root, "extras": True}, [("A", "done", {})], day(2)),
        "health": put(
            curator,
            "health",
            f"{lib}:health",
            root,
            [
                ("A", "done", {"state": "plays"}),
                ("B", "done", {"state": "plays"}),
                ("C", "done", {"state": "hurt"}),
            ],
            day(3),
        ),
        "models": put(
            curator,
            "models",
            "sound:models",
            {},
            [("/m/a", "done", {}), ("/m/b", "done", {})],
            day(4),
        ),
        "delete": put(
            curator,
            "delete-copies",
            own,
            root,
            [
                ("Aldo/One", "done", {"state": "deleted", "deleted": 3}),
                ("Aldo/Two", "done", {"state": "deleted", "deleted": 3}),
            ],
            day(5),
        ),
        "load": put(
            curator, "scan", own, {**root, "load": True}, [("A", "done", {"read": 1})], day(6)
        ),
        "checked": put(curator, "scan", own, root, [], day(7)),
        "after": put(
            curator, "scan", own, {**root, "group": 3}, [("A", "done", {"read": 1})], day(8)
        ),
        "edit": put(curator, "edit", f"{lib}:you", root, [("A", "done", {})], day(9)),
        "pick": put(curator, "pick", f"{lib}:you", root, [("A", "done", {})], day(10)),
        "report": put(curator, "report", own, root, [("report", "done", {})], day(11)),
        "undo": put(
            curator,
            "undo",
            f"{lib}:you",
            {**root, "of": 1},
            [("A", "done", {"state": "undone"})],
            day(12),
        ),
        "remove": put(
            curator,
            "artist-files",
            f"{lib}:you",
            {**root, "action": "remove"},
            [("1", "done", {"state": "removed", "removed": []})],
            day(13),
        ),
        "write": put(
            curator,
            "artist-files",
            f"{lib}:you",
            {**root, "action": "write"},
            [("1", "done", {"state": "written", "written": []})],
            day(14),
        ),
        "cancelled": put(
            curator,
            "scan",
            own,
            {**root, "load": True},
            [("A", "done", {"read": 1}), ("B", "pending", None)],
            day(15),
            "cancelled",
        ),
        "nothing done": put(
            curator,
            "scan",
            own,
            {**root, "load": True},
            [("A", "pending", None)],
            day(16),
            "cancelled",
        ),
        "running": put(
            curator,
            "health",
            f"{lib}:health",
            root,
            [("A", "done", {"state": "plays"})],
            day(17),
            "paused",
        ),
    }
    found = {a["id"]: a for a in await rows(curator, query="&limit=200")}
    shown = {name for name, job in made.items() if job in found}
    assert shown == {"match", "health", "models", "delete", "load", "checked", "write", "cancelled"}
    match = found[made["match"]]
    assert (match["icon"], match["title"], match["line"], match["why"], match["opens"]) == (
        "identify",
        "Identify 3 folders",
        "2 with a match, 1 to pick",
        "No files changed",
        False,
    )
    health = found[made["health"]]
    assert (health["icon"], health["line"]) == ("health", "2 play, 1 is damaged")
    models = found[made["models"]]
    assert (models["icon"], models["title"], models["why"]) == (
        "models",
        "Download the mood and style models",
        "No files changed",
    )
    delete = found[made["delete"]]
    assert (delete["icon"], delete["line"], delete["why"], delete["can"]) == (
        "dupes",
        "One and Two",
        "Deleted for good",
        0,
    )
    assert found[made["load"]]["line"] == "1 folder read"
    assert found[made["checked"]]["line"] == "Nothing new or changed"
    assert found[made["checked"]]["icon"] == "check"
    assert found[made["cancelled"]]["line"] == "1 folder read · stopped after 1 of 2"
    # A write of artists' files that wrote nothing says why.
    assert (found[made["write"]]["can"], found[made["write"]]["why"]) == (0, "No files changed")


async def test_a_watched_folder_and_a_second_library_stay_apart(curator: Curator) -> None:
    lib = curator.library
    conn = curator.client.app[JOBS_KEY].conn
    libraries = curator.client.app[apply.APPLY_KEY].libraries
    root = conn.execute("SELECT folder FROM libraries WHERE id = ?", (lib,)).fetchone()[0]
    other = libraries.add(root + "-other", "inplace", None, ["lyrion"], None, "Other")
    watched = libraries.add(root + "-watched", "inplace", None, ["lyrion"], None, "New music")
    conn.execute("UPDATE libraries SET watched_for = ? WHERE id = ?", (lib, watched))
    mine = put(
        curator,
        "health",
        f"{lib}:health",
        {"library": lib},
        [("A", "done", {"state": "plays"})],
        day(1),
    )
    theirs = put(
        curator,
        "health",
        f"{other}:health",
        {"library": other},
        [("A", "done", {"state": "plays"})],
        day(2),
    )
    by_hand = put(
        curator, "scan", f"{watched}", {"library": watched}, [("A", "done", {"read": 1})], day(3)
    )
    own = put(curator, "scan", f"{lib}", {"library": lib}, [("A", "done", {"read": 1})], day(4))
    moved = put(
        curator,
        "apply",
        f"{watched}:you",
        {"library": watched, "moves": True, "find": "sort", "what": ["sort"], "albums": 1},
        [
            (
                "Corner Shop",
                "done",
                {
                    "state": "applied",
                    "mode": "move",
                    "what": "sort",
                    "written": 3,
                    "renamed": 0,
                    "moved": 1,
                    "to": "Corner Shop",
                    "into": lib,
                },
            )
        ],
        day(5),
    )
    written = {"state": "applied", "mode": "move", "what": "identify", "written": 3, "into": lib}
    itself = put(
        curator,
        "apply",
        f"{watched}",
        {"library": watched, "moves": True, "what": ["identify"], "after": 1, "tags_only": True},
        [("Tin Kites", "done", {**written, "to": "Tin Kites"})],
        day(6),
    )
    here = {a["id"] for a in await rows(curator, query="&limit=200")}
    assert {mine, own, moved, itself} <= here and theirs not in here and by_hand not in here
    found = {a["id"]: a for a in await rows(curator, query="&limit=200")}
    # Pressed in Identify, it came from there; written as identifying ended, the folder did it.
    name = found[moved]["line"].removeprefix("From ")
    assert name != found[moved]["line"] and found[itself]["line"] == f"By the watched folder {name}"
    away = {a["id"] for a in await rows(curator, other, "&limit=200")}
    assert theirs in away and mine not in away and moved not in away


async def test_pages_come_newest_first_even_with_equal_times(curator: Curator) -> None:
    lib = curator.library
    made = [
        put(
            curator,
            "health",
            f"{lib}:health",
            {"library": lib},
            [("A", "done", {"state": "plays"})],
            day(1 + n // 5, 0),
        )
        for n in range(23)
    ]
    seen: list[int] = []
    query = "&limit=10"
    pages = 0
    while True:
        got = await curator.ask(f"/api/history?library={lib}{query}")
        pages += 1
        seen += [a["id"] for a in got["actions"]]
        if got["next"] is None:
            break
        query = f"&limit=10&before={got['next']}"
    everything = [a["id"] for a in await rows(curator, query="&limit=200")]
    assert seen == everything
    assert set(made) <= set(seen) and len(seen) == len(set(seen))
    by_time = [(day(1 + made.index(i) // 5), i) for i in seen if i in made]
    assert by_time == sorted(by_time, reverse=True)


async def test_a_unit_whose_result_is_broken_spoils_only_its_row(curator: Curator) -> None:
    lib = curator.library
    good = put(
        curator,
        "health",
        f"{lib}:health",
        {"library": lib},
        [("A", "done", {"state": "plays"})],
        day(1),
    )
    bad = put(
        curator,
        "apply",
        f"{lib}:you",
        {"library": lib, "find": "lyrics", "what": ["lyrics"]},
        [("Aldo/One", "done", "{not json")],
        day(2),
    )
    weird = put(
        curator,
        "apply",
        f"{lib}:you",
        {"library": lib, "find": "lyrics", "what": ["lyrics"]},
        [("Aldo/One", "done", ["a list"])],
        day(3),
    )
    put(curator, "undo", f"{lib}:you", {"of": good}, [("A", "done", "{nor this")], day(4))
    found = {a["id"]: a for a in await rows(curator, query="&limit=200")}
    assert found[good]["line"] == "It plays"
    assert (found[bad]["line"], found[bad]["why"]) == ("", "Its record couldn’t be read")
    assert (found[bad]["can"], found[bad]["opens"]) == (0, False)
    for path in (f"/api/history/{bad}", f"/api/history/{bad}/undo"):
        refused = await curator.client.get(f"{path}?library={lib}")
        assert refused.status == 409 and "couldn’t be read" in (await refused.json())["message"]
    assert weird in found


async def test_rows_also_undone_along_with_another(curator: Curator) -> None:
    job = await curator.start("lyrics", (await folders_of(curator))[:2])
    await curator.idle()
    one = await items(curator, job)
    lib = curator.library
    folder = (await folders_of(curator))[0]
    # The first album is put back by that other Undo.
    curator.client.app[apply.APPLY_KEY].undo.conn.execute(
        "DELETE FROM undo WHERE job_id = ? AND folder = ?", (job, folder)
    )
    # An Undo of another write that took this one along (agent A writes "also").
    put(
        curator,
        "undo",
        f"{lib}:you",
        {"library": lib, "of": job - 1 if job > 1 else 1},
        [
            (
                "Elsewhere",
                "done",
                {
                    "state": "undone",
                    "left": [],
                    "also": [{"job": job, "library": lib, "folder": folder}],
                },
            )
        ],
        day(20),
    )
    row = of_job(await rows(curator), "Look up lyrics for 2 albums")
    assert (row["can"], row["undone"]) == (1, 1)
    assert [bool(i["undone_at"]) for i in await items(curator, job)] == [True, False]
    assert one[0]["key"]


async def test_three_thousand_jobs_and_forty_thousand_units_make_a_page_fast(
    curator: Curator,
) -> None:
    lib = curator.library
    conn = curator.client.app[JOBS_KEY].conn
    kinds = [
        ("health", {"library": lib}),
        ("apply", {"library": lib, "find": "clean", "what": ["clean"]}),
    ]
    for n in range(3000):
        kind, params = kinds[n % 2]
        at = day(1 + n % 28, n % 60)
        cursor = conn.execute(
            "INSERT INTO jobs (library, kind, state, params, created, started, finished)"
            " VALUES (?, ?, 'finished', ?, ?, ?, ?)",
            (f"{lib}:you", kind, json.dumps(params), at, at, at),
        )
        number = cursor.lastrowid
        result = json.dumps(
            {"state": "plays"}
            if kind == "health"
            else {"state": "applied", "mode": "inplace", "written": 2, "to": "x"}
        )
        conn.executemany(
            "INSERT INTO units (job_id, seq, subject, state, result, finished)"
            " VALUES (?,?,?,'done',?,?)",
            [(number, u, f"Artist {n}/Album {u}", result, at) for u in range(13)],
        )
    for _ in range(2):
        start = time.perf_counter()
        got = await curator.ask(f"/api/history?library={lib}")
        took = time.perf_counter() - start
    assert len(got["actions"]) == 40 and got["next"]
    assert took < 0.3, took


# ---- artists' files, of the artists' own tests ----


async def hist(of: Setup, path: str, body: dict[str, Any] | None = None) -> Any:
    got = await (of.client.get(path) if body is None else of.client.post(path, json=body))
    assert got.status < 300, (path, got.status, await got.text())
    return await got.json()


async def test_artists_written_by_a_run_and_by_a_refresh_go_back(of_setup: Setup) -> None:
    of = of_setup
    of.has(BAND, OLD, picture=drawn(400), background=drawn(500))
    of.has(KITE, OLD, picture=drawn(300))
    await of.looked_up(BAND, KITE)
    before = of.files()
    found = (await hist(of, "/api/history?library=1"))["actions"]
    run = next(a for a in found if a["icon"] == "artists")
    assert run["title"] == "Look up pictures and biographies for 2 artists"
    # Kite has no folder of its own: what was found for it shows in the curator alone.
    assert (run["can"], run["opens"]) == (1, True)
    assert run["line"] == "1 written, 1 without a picture to find"
    listed = (await hist(of, f"/api/history/{run['id']}?library=1"))["items"]
    assert [(i["title"], i["can"]) for i in listed] == [("Band", True), ("Kite", False)]
    assert listed[1]["why"]
    # The question, and then the Undo of one artist of the run.
    said = await hist(of, f"/api/history/{run['id']}/undo?library=1&key={listed[0]['key']}")
    assert (said["how"], said["albums"], said["what"], said["seen"]) == (
        "artists",
        1,
        ["artists"],
        0,
    )
    assert said["title"] == "Band"
    made = await hist(of, f"/api/history/{run['id']}/undo", {"key": listed[0]["key"]})
    assert made["job"]["kind"] == "artist-files" and made["stays"] == []
    await idle(of.client)
    row = next(
        a for a in (await hist(of, "/api/history?library=1"))["actions"] if a["id"] == run["id"]
    )
    assert (row["can"], row["undone"], row["why"]) == (0, 1, None) and row["undone_at"]
    again = await of.client.post(f"/api/history/{run['id']}/undo", json={})
    assert again.status == 409
    assert not [f for f in of.files() if f.endswith(("folder.jpg", "artist.nfo"))], of.files()
    assert before
    # A refresh of the same artist, undone by its own job.
    of.has(BAND, OLD, picture=drawn(400), background=drawn(500))
    await of.looked_up(BAND)
    of.has(BAND, NEW, picture=drawn(900), background=drawn(950))
    refresh = await of.refresh(BAND)
    found = (await hist(of, "/api/history?library=1"))["actions"]
    row = next(a for a in found if a["id"] == refresh)
    assert row["icon"] == "artists" and row["can"] == 1 and row["title"].startswith("Refresh")
    assert row["title"].endswith("of Band")
    # One part of it undone where the refresh is shown: the rest can go back still.
    first, *rest = of.stands(BAND, refresh)
    assert rest and await of.undo(BAND, refresh, first)
    found = (await hist(of, "/api/history?library=1"))["actions"]
    row = next(a for a in found if a["id"] == refresh)
    assert (row["can"], row["undone"], row["why"]) == (1, 0, None)
    item = (await hist(of, f"/api/history/{refresh}?library=1"))["items"][0]
    made = await hist(of, f"/api/history/{refresh}/undo", {"key": item["key"]})
    assert made["job"]["kind"] == "artist-files" and made["job"]["params"]["action"] == "undo"
    await idle(of.client)
    found = (await hist(of, "/api/history?library=1"))["actions"]
    row = next(a for a in found if a["id"] == refresh)
    assert (row["can"], row["undone"]) == (0, 1)
    # Nothing is left to put back for what was undone.
    again = await of.client.post(
        f"/api/history/{refresh}/undo?library=1", json={"key": item["key"]}
    )
    assert again.status == 409


async def test_an_album_of_several_artists_given_a_picture_goes_back(of_setup: Setup) -> None:
    of = of_setup
    of.has(BAND, {"Wikipedia": "Band were a trio."}, picture=drawn(400))
    of.has(KITE, {"Wikipedia": "Kite."}, picture=drawn(300))
    await of.looked_up(BAND, KITE)
    service = of.client.app[ARTISTS_KEY]
    hooks: Any = of.client.app[SCHEDULER_KEY].hooks
    hooks["album-artist"] = album_hooks(service)
    job = queue_albums(service, 1, [DUETS], "write")
    of.client.app[SCHEDULER_KEY].poke()
    await idle(of.client)
    found = (await hist(of, "/api/history?library=1"))["actions"]
    row = next(a for a in found if a["id"] == job)
    assert (row["icon"], row["can"], row["undone"]) == ("artists", 1, 0), row
    assert row["title"].startswith("Write artist pictures to")
    item = (await hist(of, f"/api/history/{job}?library=1"))["items"][0]
    assert item["can"] and item["title"] == "Duets"
    made = await hist(of, f"/api/history/{job}/undo", {"key": item["key"]})
    assert made["job"]["kind"] == "album-artist"
    await idle(of.client)
    row = next(a for a in (await hist(of, "/api/history?library=1"))["actions"] if a["id"] == job)
    assert (row["can"], row["undone"]) == (0, 1)


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_a_mixed_folder_sorted_out_is_a_row_of_its_albums(
    aiohttp_client: ClientMaker, tmp_path: Any, mode: str, asked: list[Any]
) -> None:
    away = await begun(aiohttp_client, tmp_path, mode)
    job = await away.went(singles=single("albums", 3))
    got = await away.client.get(f"/api/history?library={away.home}")
    found = (await got.json())["actions"]
    row = next(a for a in found if a["id"] == job)
    assert (row["icon"], row["act"], row["can"], row["why"]) == (
        "move",
        mode.capitalize(),
        1,
        None,
    ), row
    assert row["line"] == "From old" and not row["opens"]
    assert row["title"] == f"{mode.capitalize()} 1 single song into the library"
    shown = await (await away.client.get(f"/api/history/{job}?library={away.home}")).json()
    assert shown["total"] == 1 and shown["items"][0]["can"]
    key = shown["items"][0]["key"]
    said = await away.client.get(f"/api/history/{job}/undo?library={away.home}&key={key}")
    assert said.status == 200
    assert asked[-1][1] == "Many" and asked[-1][2]["folder"]
    made = await away.client.post(f"/api/history/{job}/undo", json={"key": key})
    assert made.status == 202
    await loose_idle(away.client)
    got = await away.client.get(f"/api/history?library={away.home}")
    row = next(a for a in (await got.json())["actions"] if a["id"] == job)
    assert (row["can"], row["undone"]) == (0, 1) and row["undone_at"]


async def test_the_groups_of_a_mixed_folder_are_items_of_their_own(curator: Curator) -> None:
    lib = curator.library
    groups = [
        {
            "key": "a",
            "kind": "album",
            "title": "Tin Kites",
            "artist": "Marram",
            "asked": 7,
            "went": 7,
            "to": "Marram/Tin Kites",
            "why": None,
        },
        {
            "key": "loose",
            "kind": "songs",
            "title": None,
            "artist": None,
            "asked": 12,
            "went": 12,
            "to": "Various/Singles",
            "why": None,
        },
        {
            "key": "b",
            "kind": "album",
            "title": "Kite Season",
            "artist": "Marram",
            "asked": 6,
            "went": 0,
            "to": None,
            "why": "6 files are damaged, and stayed.",
        },
    ]
    job = put(
        curator,
        "apply",
        f"{lib}:you",
        {"library": lib, "find": "sort", "what": ["sort"], "albums": 1},
        [
            (
                "Many",
                "done",
                {
                    "state": "applied",
                    "mode": "inplace",
                    "what": "sort",
                    "written": 19,
                    "groups": groups,
                },
            )
        ],
        day(3),
    )
    found = next(a for a in await rows(curator, query="&limit=200") if a["id"] == job)
    assert (found["icon"], found["opens"], found["can"]) == ("sort", True, 0)
    shown = await items(curator, job)
    assert [(i["title"], i["artist"]) for i in shown] == [
        ("Tin Kites", "Marram"),
        ("12 single songs", None),
        ("Kite Season", "Marram"),
    ]
    assert shown[2]["why"] == "6 files are damaged, and stayed." and "not written" in found[
        "line"
    ].replace("not written", "not written")
    assert "1 not written" in found["line"]


async def test_an_album_renamed_since_has_its_name_and_says_what_was_left(curator: Curator) -> None:
    """An older row named it by the folder it had then, which isn't there any more."""
    folders = (await folders_of(curator))[:3]
    await curator.start("lyrics", folders[:1])
    await curator.idle()
    before = (await rows(curator))[0]
    was = (await items(curator, before["id"]))[0]
    rename = await curator.start("rename", folders)
    await curator.idle()
    found = {a["id"]: a for a in await rows(curator)}
    assert found[before["id"]]["title"] == before["title"]
    now = (await items(curator, before["id"]))[0]
    assert (now["title"], now["artist"]) == (was["title"], was["artist"]) and was["artist"]
    if not found[rename]["can"]:  # copied, they have the library's names already
        assert found[rename]["line"] == "Nothing to change" and found[rename]["why"]
        return
    assert found[rename]["line"] == "Folder and file names"
    # Undone, it has its old folder again.
    await curator.ask(f"/api/jobs/{rename}/undo", {})
    await curator.idle()
    found = {a["id"]: a for a in await rows(curator)}
    assert found[before["id"]]["title"] == before["title"] and found[rename]["undone"] == 3


async def test_a_copy_undone_takes_along_what_it_named_and_history_says_so(
    curator: Curator,
) -> None:
    """The whole way: asked, named, undone, and each row tells it."""
    folders = (await folders_of(curator))[:2]
    for action in ("lyrics", "clean"):
        await curator.start(action, folders)
        await curator.idle()
    copy = next((a for a in await rows(curator) if a["icon"] == "move"), None)
    if copy is None:
        return  # in place, nothing was copied
    cleaned = {i["title"] for i in await items(curator, (await rows(curator))[0]["id"])}
    one = next(i for i in await items(curator, copy["id"]) if i["title"] in cleaned)
    path = f"/api/history/{copy['id']}/undo"
    said = await curator.ask(f"{path}?library={curator.library}&key={one['key']}")
    assert (said["how"], said["albums"], said["title"]) == ("copy", 1, one["title"])
    [later] = said["later"]
    assert [w["act"] for w in later["writes"]] == ["Clean up", "Look up lyrics"]
    before = snapshot(curator.root)
    await curator.ask(path, {"key": one["key"], "along": said["seen"]})
    await curator.idle()
    assert len(before) - len(snapshot(curator.root)) >= said["files"]
    found = {a["act"]: a for a in await rows(curator)}
    for act in ("Clean up", "Look up lyrics"):
        assert (found[act]["can"], found[act]["undone"]) == (1, 1)
        assert found[act]["line"].endswith(f"undone for {one['title']}")
    assert found[copy["act"]]["undone"] == 1


async def test_an_artists_files_that_went_with_the_last_album_are_undone(curator: Curator) -> None:
    """Their Undo stayed offered, and could do nothing."""
    copy = next((a for a in await rows(curator) if a["icon"] == "move"), None)
    if copy is None:
        return  # in place, no album leaves the library
    named = {i["title"]: i for i in await items(curator, copy["id"])}
    artists = [i["artist"] for i in named.values()]
    one = next(
        i for i in named.values() if artists.count(i["artist"]) == 1 and "&" not in i["artist"]
    )
    listed = (await curator.ask("albums"))["albums"]
    folder = next(a["folder"] for a in listed if a["title"] == one["title"])
    run = await curator.start("artists", [folder])
    await curator.idle()
    row = next(a for a in await rows(curator) if a["id"] == run)
    assert (row["can"], row["undone"]) == (1, 0)
    path = f"/api/history/{copy['id']}/undo"
    said = await curator.ask(f"{path}?library={curator.library}&key={one['key']}")
    await curator.ask(path, {"key": one["key"], "along": said["seen"]})
    await curator.idle()
    row = next(a for a in await rows(curator) if a["id"] == run)
    assert (row["can"], row["undone"], row["why"]) == (0, 1, None) and row["undone_at"]


@pytest.mark.parametrize("mode", ["copy", "move"])
@pytest.mark.parametrize("taken", [False, True])
async def test_an_album_of_a_mixed_folder_is_followed_to_the_name_it_has(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str, taken: bool
) -> None:
    """Its Undo was of whichever album had the folder it was copied to by now."""
    mb = MB()
    away, server = await begin(aiohttp_client, tmp_path, mb, {"Mixed": two(mb)}, mode=mode)
    job, _ = await pressed(away)

    async def edit(folder: str, album: dict[str, Any], **more: Any) -> None:
        body = {"folders": [folder], "album": album, **more}
        made = await away.client.post(f"/api/libraries/{away.home}/edit", json=body)
        assert made.status == 202, await made.text()
        await settled(away.client)

    async def listed() -> list[dict[str, Any]]:
        answer = await away.client.get(f"/api/history/{job}")
        return list((await answer.json())["items"])

    first, second = "Ann Example/2001 - First Light", "Bob Sample/2005 - Second Wind"
    await edit(first, {"album": "Dawn"}, write=True)
    await edit(first, {}, rename=True)
    if taken:  # the second has the first one's folder now
        named = {"album": "First Light", "albumartist": "Ann Example", "year": 2001}
        await edit(second, named, write=True)
        await edit(second, {}, rename=True)
    theirs = {k: v for k, v in snapshot(away.new).items() if "Dawn" not in k}
    one, other = await listed()
    assert (one["title"], other["title"]) == ("Dawn", "First Light" if taken else "Second Wind")
    path = f"/api/history/{job}/undo"
    said = await (await away.client.get(path, params={"key": one["key"]})).json()
    assert said["title"] == "Dawn" and said["files"] == 4
    assert [w["act"] for w in said["later"][0]["writes"]] == ["Rename", "Edit"]
    await away.client.post(path, json={"key": one["key"], "along": said["seen"]})
    await settled(away.client)
    after = snapshot(away.new)
    assert {k: v for k, v in after.items() if "Dawn" not in k} == theirs  # the other as it was
    gone = not any("Dawn" in k for k in after)
    assert gone is not taken  # its old folder is another's: it stays, with why
    one, other = await listed()
    assert (one["can"], bool(one["undone_at"])) == (taken, not taken)
    assert other["can"] and not other["undone_at"]
    await server.close()


async def test_an_undo_that_was_refused_says_why_on_its_album(curator: Curator) -> None:
    """Its Undo stays, as what stood in the way may go; the reason is there without pressing."""
    copy = next((a for a in await rows(curator) if a["icon"] == "move"), None)
    if copy is None:
        return  # in place, an Undo needs no original
    one, other, *_ = await items(curator, copy["id"])
    assert one["note"] is None
    folders = {u["subject"] for u in curator.client.app[JOBS_KEY].results(copy["id"])}
    path = f"/api/history/{copy['id']}/undo"
    said = await curator.ask(f"{path}?library={curator.library}")
    conn = curator.client.app[JOBS_KEY].conn
    ((subject,),) = conn.execute(
        "SELECT subject FROM units WHERE job_id = ? ORDER BY seq LIMIT 1", (copy["id"],)
    ).fetchall()
    assert subject in folders
    source = Path((await curator.ask("/api/libraries"))["libraries"][0]["folder"]) / subject
    kept = {p: p.read_bytes() for p in source.iterdir() if p.is_file()}
    for file in kept:
        file.unlink()  # the originals go after the question was asked
    await curator.ask(path, {"along": said["seen"]})
    await curator.idle()
    found = {i["key"]: i for i in await items(curator, copy["id"])}
    assert found[one["key"]]["can"] and "original" in found[one["key"]]["note"]
    assert found[other["key"]]["undone_at"] and found[other["key"]]["note"] is None
    for file, data in kept.items():
        file.write_bytes(data)
    said = await curator.ask(f"{path}?library={curator.library}")
    await curator.ask(path, {"along": said["seen"]})
    await curator.idle()
    last = next(i for i in await items(curator, copy["id"]) if i["key"] == one["key"])
    assert (last["can"], last["note"]) == (False, None) and last["undone_at"]


async def test_health_says_all_it_played_and_a_deleted_duplicate_is_that(curator: Curator) -> None:
    lib = curator.library
    played = [("A", "plays"), ("B", "plays"), ("C", "hurt"), ("D", "broken"), ("E", "broken")]
    units = [(name, "done", {"state": state}) for name, state in played]
    health = put(curator, "health", f"{lib}:health", {"library": lib}, units, day(1))
    one = put(curator, "health", f"{lib}:you", {"library": lib}, units[3:4], day(2))
    written = {"state": "applied", "mode": "inplace", "to": "Gone", "written": 2, "what": "lyrics"}
    lyrics = put(
        curator,
        "apply",
        f"{lib}:you",
        {"library": lib, "find": "lyrics", "what": ["lyrics"]},
        [("Gone", "done", written)],
        day(3),
    )
    conn = curator.client.app[JOBS_KEY].conn
    gone = put(curator, "delete-copies", f"{lib}", {"library": lib}, [("Gone", "done", {})], day(4))
    conn.execute(
        "INSERT INTO deletions (job_id, library_id, folder, keep, phase, result, created)"
        " VALUES (?, ?, 'Gone', 'Kept', 'done', ?, ?)",
        (gone, lib, json.dumps({"state": "deleted"}), day(4)),
    )
    found = {a["id"]: a for a in await rows(curator, query="&limit=200")}
    assert found[health]["line"] == "2 play, 1 is damaged, 2 don’t play"
    assert found[one]["line"] == "It doesn’t play"
    assert found[lyrics]["why"] == "Deleted since, as a duplicate"


async def test_songs_that_went_to_several_folders_can_always_go_back(curator: Curator) -> None:
    """They have no folder of their own to be undone by: the action still offers its Undo."""
    lib = curator.library
    # Told by the first of the folders they went to.
    songs = {"key": "loose", "kind": "songs", "asked": 3, "went": 3, "to": "A/One", "why": None}
    others = [{"library": lib, "folder": f, "kind": "single"} for f in ("A/One", "B/Two")]
    stays = {"key": "b", "kind": "album", "title": "Kite Season", "artist": "Marram", "asked": 6}
    stays |= {"went": 0, "to": None, "why": "6 files are damaged, and stayed."}
    params = {"library": lib, "find": "sort", "what": ["sort"], "copies": True, "songs": 3}
    result = {"state": "applied", "mode": "copy", "what": "sort", "written": 3}
    result["loose"] = {"home": None, "others": others}
    jobs = [
        put(
            curator,
            "apply",
            f"{lib}:you",
            params,
            [("Many", "done", {**result, "groups": groups})],
            day(n),
        )
        for n, groups in ((3, [songs, stays]), (4, [songs]))
    ]
    conn = curator.client.app[JOBS_KEY].conn
    for job in jobs:
        conn.execute(
            "INSERT INTO undo (job_id, library_id, folder, action, path_after, detail, images,"
            " state, created) VALUES (?, ?, 'Many', 'copy', '/x/1.mp3', '{}', '[]', 'written', ?)",
            (job, lib, day(4)),
        )
    found = {a["id"]: a for a in await rows(curator, query="&limit=200")}
    assert [(found[j]["can"], found[j]["why"]) for j in jobs] == [(1, None), (1, None)]
    (first, other), (alone,) = [await items(curator, j) for j in jobs]
    assert (first["can"], first["why"]) == (False, "Goes back only with the whole action")
    assert (other["can"], other["why"]) == (False, "6 files are damaged, and stayed.")
    assert (alone["can"], alone["why"], alone["title"]) == (True, None, "3 single songs")
    said = await curator.ask(f"/api/history/{jobs[1]}/undo?key={alone['key']}")
    assert said["albums"] and said["songs"] == 3
