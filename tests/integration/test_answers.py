# SPDX-License-Identifier: GPL-3.0-or-later
"""Long lists sent compressed, once, and kept until something changes (decision 0094)."""

import asyncio
import json
import sqlite3
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, make_mocked_request

from gexis_curator.answers import ANSWERS_KEY, Answers, compressed, worked_out
from gexis_curator.db import open_database

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
ROWS: dict[str, Any] = {
    "rows": [{"n": n, "name": f"Ålbum “{n}”", "none": None} for n in range(450)],
    "short": [1, 2],
    "counts": {"new": 3},
    "empty": [],
}


async def serving(
    aiohttp_client: ClientMaker,
    conn: sqlite3.Connection,
    work: Callable[[], Mapping[str, Any]],
    lasting: bool,
) -> Client:
    app = web.Application(middlewares=[compressed])
    app[ANSWERS_KEY] = Answers(conn)

    async def rows(request: web.Request) -> web.Response:
        return await worked_out(request, work, lasting)

    async def plain(_request: web.Request) -> web.Response:
        return web.json_response({"text": "x" * 5000})

    app.router.add_get("/rows", rows)
    app.router.add_get("/plain", plain)
    return await aiohttp_client(app)


async def test_a_list_is_the_same_json_compressed_or_not(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    conn = open_database(tmp_path / "curator.db")
    client = await serving(aiohttp_client, conn, lambda: ROWS, lasting=False)
    small = await client.get("/rows", headers={"Accept-Encoding": "gzip"})
    assert small.headers["Content-Encoding"] == "gzip" and await small.json() == ROWS
    whole = await client.get("/rows", headers={"Accept-Encoding": "identity"})
    assert "Content-Encoding" not in whole.headers and await whole.json() == ROWS
    assert int(small.headers["Content-Length"]) * 5 < int(whole.headers["Content-Length"])
    assert small.headers["ETag"] == whole.headers["ETag"]
    assert small.headers["Cache-Control"] == "no-store"
    # Any other answer of some length is compressed too.
    other = await client.get("/plain", headers={"Accept-Encoding": "gzip"})
    assert other.headers["Content-Encoding"] == "gzip"
    assert await other.json() == {"text": "x" * 5000}
    conn.close()


async def test_a_screen_that_has_the_list_is_told_so(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    conn = open_database(tmp_path / "curator.db")
    held = dict(ROWS)
    client = await serving(aiohttp_client, conn, lambda: held, lasting=False)
    tag = (await client.get("/rows")).headers["ETag"]
    same = await client.get("/rows", headers={"If-None-Match": tag})
    assert (same.status, await same.read()) == (304, b"")
    held["short"] = [1, 2, 3]
    new = await client.get("/rows", headers={"If-None-Match": tag})
    assert new.status == 200 and (await new.json())["short"] == [1, 2, 3]
    conn.close()


async def test_an_answer_from_the_database_is_kept_until_anything_there_changes(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    conn = open_database(tmp_path / "curator.db")
    asked = 0

    def work() -> dict[str, Any]:
        nonlocal asked
        asked += 1
        rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
        return {"rows": [list(row) for row in rows]}

    client = await serving(aiohttp_client, conn, work, lasting=True)

    async def rows() -> Any:
        return json.loads(await (await client.get("/rows")).read())["rows"]

    assert await rows() == [] == await rows()
    assert asked == 1
    conn.execute("INSERT INTO settings VALUES ('a', '1')")
    assert await rows() == [["a", "1"]] == await rows()
    assert asked == 2
    # Written in a thread, which has a connection of its own.
    await asyncio.to_thread(conn.execute, "UPDATE settings SET value = '2'")
    assert await rows() == [["a", "2"]] == await rows()
    assert asked == 3
    # Asked for by several at once, it is worked out once.
    conn.execute("INSERT INTO settings VALUES ('b', '1')")
    assert len(await asyncio.gather(*(rows() for _ in range(5)))) == 5
    assert asked == 4
    conn.close()


async def test_an_answer_just_worked_out_is_not_worked_out_again(tmp_path: Path) -> None:
    """Asked for in the moment between its being ready and the first request's having it."""
    conn = open_database(tmp_path / "curator.db")
    answers, asked = Answers(conn), 0

    def work() -> dict[str, Any]:
        nonlocal asked
        asked += 1
        return {"rows": []}

    def give() -> Coroutine[Any, Any, web.Response]:
        return answers.give(make_mocked_request("GET", "/rows"), work, True)

    at_once: list[bool] = []

    def again(_task: object) -> None:
        second = give()
        try:
            second.send(None)
        except StopIteration:
            at_once.append(True)  # given without a wait
        else:
            at_once.append(False)
            second.close()

    first = asyncio.create_task(give())
    while not answers.coming:
        await asyncio.sleep(0)
    [task] = answers.coming.values()
    task.add_done_callback(again)
    assert (await first).status == 200
    assert (at_once, asked) == ([True], 1)
    conn.close()


async def test_many_rows_are_kept_all_or_none(tmp_path: Path) -> None:
    """Rows handed over together wait for the disk once, not once each."""
    conn = open_database(tmp_path / "curator.db")

    def fill() -> None:
        rows = [("a", "1"), ("b", "2"), ("a", "3")]
        with pytest.raises(sqlite3.IntegrityError):
            conn.executemany("INSERT INTO settings VALUES (?, ?)", rows)

    fill()
    await asyncio.to_thread(fill)  # a thread has a connection of its own
    assert conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0
    assert conn.executemany("INSERT INTO settings VALUES (?, '')", [("a",), ("b",)]).rowcount == 2
    # Inside a transaction, it is that one's.
    conn.execute("BEGIN")
    conn.executemany("INSERT INTO settings VALUES (?, '')", [("c",)])
    conn.execute("ROLLBACK")
    assert conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 2
    conn.close()


async def test_counts_and_undo_are_asked_of_an_index_alone(tmp_path: Path) -> None:
    """Asked for all the time, they never read the rows, which fill several pages each."""
    conn = open_database(tmp_path / "curator.db")
    for query in (
        "SELECT state, COUNT(*), MAX(updated), MAX(id) FROM proposals"
        " WHERE library_id = 1 GROUP BY state",
        "SELECT job_id, COUNT(DISTINCT folder) FROM undo WHERE library_id = 1"
        " AND state IN ('kept', 'written') GROUP BY job_id",
        "SELECT COUNT(DISTINCT library_id || ':' || folder) FROM undo"
        " WHERE state IN ('kept', 'written') AND library_id IN (1)",
    ):
        plan = " ".join(str(r[3]) for r in conn.execute(f"EXPLAIN QUERY PLAN {query}"))
        assert "COVERING INDEX" in plan, plan
    conn.close()


async def _counted_app(
    aiohttp_client: ClientMaker,
    conn: sqlite3.Connection,
    calls: list[str],
    state: dict[str, Any],
) -> Client:
    """/rows, with a prelude that writes to the database and a mark the test sets."""
    app = web.Application(middlewares=[compressed])
    app[ANSWERS_KEY] = Answers(conn)

    def prelude() -> None:
        calls.append("prelude")
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES ('prelude', ?)", (str(len(calls)),)
        )
        conn.commit()

    def work() -> Mapping[str, Any]:
        calls.append("work")
        return {"n": state["n"]}

    async def rows(request: web.Request) -> web.Response:
        return await worked_out(
            request,
            work,
            lasting=True,
            prelude=prelude if state.get("prelude") else None,
            mark=(lambda: state["mark"]) if "mark" in state else None,
        )

    app.router.add_get("/rows", rows)
    return await aiohttp_client(app)


async def test_what_the_prelude_writes_doesnt_make_its_own_answer_old(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    conn = open_database(tmp_path / "curator.db")
    calls: list[str] = []
    client = await _counted_app(aiohttp_client, conn, calls, {"n": 1, "prelude": True})
    first = await client.get("/rows")
    second = await client.get("/rows")
    assert calls == ["prelude", "work"] and first.headers["ETag"] == second.headers["ETag"]
    # Something else written: the answer is worked out again, prelude first.
    conn.execute("INSERT INTO settings (key, value) VALUES ('other', '1')")
    conn.commit()
    await client.get("/rows")
    assert calls == ["prelude", "work", "prelude", "work"]


async def test_an_answer_with_the_same_mark_outlives_other_writes(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    conn = open_database(tmp_path / "curator.db")
    calls: list[str] = []
    state: dict[str, Any] = {"n": 1, "mark": "a"}
    client = await _counted_app(aiohttp_client, conn, calls, state)
    first = await client.get("/rows")
    for n in range(3):
        conn.execute("INSERT INTO settings (key, value) VALUES (?, '1')", (f"other{n}",))
        conn.commit()
        again = await client.get("/rows", headers={"If-None-Match": first.headers["ETag"]})
        assert again.status == 304
    assert calls == ["work"]
    # The mark changes with what the answer is made of: it is worked out again.
    state["mark"], state["n"] = "b", 2
    conn.execute("INSERT INTO settings (key, value) VALUES ('what it is made of', '1')")
    conn.commit()
    changed = await client.get("/rows", headers={"If-None-Match": first.headers["ETag"]})
    assert (
        changed.status == 200 and (await changed.json()) == {"n": 2} and calls == ["work", "work"]
    )
    # And is kept under the new mark.
    conn.execute("INSERT INTO settings (key, value) VALUES ('late', '1')")
    conn.commit()
    assert (await client.get("/rows")).status == 200 and calls == ["work", "work"]
