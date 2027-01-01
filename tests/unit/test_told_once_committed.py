# SPDX-License-Identifier: GPL-3.0-or-later
"""A change is seen by other threads once it is committed: what they work out in between is
worked out again, and the pages are told then."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from gexis_curator.db import once_over, open_database, whole
from gexis_curator.library import Libraries
from gexis_curator.proposals import Proposals


def test_what_waits_for_a_transaction_is_called_once_as_it_ends(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "curator.db")
    called: list[str] = []
    assert not once_over(conn, "a", lambda: called.append("a"))  # in none: nothing waits
    with whole(conn):
        assert once_over(conn, "a", lambda: called.append("a"))
        with whole(conn):
            assert once_over(conn, "a", lambda: called.append("a again"))
        assert once_over(conn, "b", lambda: called.append("b"))
        assert called == []
    assert called == ["a again", "b"]
    called.clear()
    with pytest.raises(ValueError, match="went wrong"), whole(conn):
        once_over(conn, "a", lambda: called.append("undone"))
        raise ValueError("went wrong")
    assert called == ["undone"]
    with whole(conn):
        pass
    assert called == ["undone"]


def test_a_transaction_of_another_thread_is_another_matter(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "curator.db")
    called: list[str] = []
    with ThreadPoolExecutor(1) as other, whole(conn):
        once_over(conn, "a", lambda: called.append("a"))
        assert other.submit(once_over, conn, "b", lambda: called.append("b")).result() is False


def file(name: str) -> dict[str, Any]:
    return {"name": name, "size": 1, "mtime_ns": 1, "format": "mp3", "length": 1.0, "tags": {}}


def test_a_page_read_while_an_album_is_kept_does_not_stay_as_it_was(tmp_path: Path) -> None:
    """The library said 6 albums while its list had 7, until something else changed: the count
    was taken between the mark of the change and the change itself."""
    conn = open_database(tmp_path / "curator.db")
    libraries = Libraries(conn)
    (tmp_path / "music").mkdir()
    number = libraries.add(tmp_path / "music", "inplace", None, ["lyrion"])

    def came(folder: str) -> None:
        conn.execute("INSERT INTO folders (library_id, folder) VALUES (?, ?)", (number, folder))
        libraries.keep(number, folder, [file("1.mp3")])

    came("One")

    def read() -> tuple[list[str], int, int]:
        shown = libraries.get(number)
        assert shown is not None
        return (
            libraries.folders(number),
            shown["counts"]["albums"],
            len(libraries.credited(number)),
        )

    with ThreadPoolExecutor(1) as page:
        assert page.submit(read).result() == (["One"], 1, 1)
        with whole(conn):
            came("Two")
            # As it is for everyone else until it is committed.
            assert page.submit(read).result() == (["One"], 1, 1)
        assert page.submit(read).result() == (["One", "Two"], 2, 2)


def test_the_pages_are_told_of_a_proposal_once_it_can_be_read(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "curator.db")
    (tmp_path / "music").mkdir()
    number = Libraries(conn).add(tmp_path / "music", "inplace", None, ["lyrion"])
    proposals = Proposals(conn)
    told: list[tuple[int | None, int]] = []

    def listed() -> int:
        return len(proposals.briefs(number))

    with ThreadPoolExecutor(1) as page:
        proposals.changed = lambda library: told.append((library, page.submit(listed).result()))
        proposals.keep(number, "One", "review", [], None, {}, None, {"files": {}})
        assert told == [(number, 1)]
        before = page.submit(proposals.counts, number).result()[1]
        with whole(conn):
            proposals.keep(number, "Two", "review", [], None, {}, None, {"files": {}})
            proposals.keep(number, "Three", "review", [], None, {}, None, {"files": {}})
            between = page.submit(proposals.counts, number).result()[1]
            rev = dict(proposals.found_rev)
            assert told == [(number, 1)]
        # Once for both, and the list has them by then.
        assert told == [(number, 1), (number, 3)]
        after = page.submit(proposals.counts, number).result()[1]
    assert len({before, between, after}) == 3
    assert all(proposals.found_rev[p] > n for p, n in rev.items() if n and p != 1)
    row = conn.execute("SELECT sorted FROM proposal_parts ORDER BY id LIMIT 1").fetchone()
    assert json.loads(row[0]) == {"files": {}}
