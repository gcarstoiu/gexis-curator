# SPDX-License-Identifier: GPL-3.0-or-later
"""Transactions: what several threads and jobs at once do to the database (rc.29 findings,
seen as six of Library's actions ran beside each other)."""

import re
import sqlite3
import threading
from pathlib import Path

import pytest

import gexis_curator
from gexis_curator.db import open_database, whole


def test_what_reads_first_and_writes_then_isn_t_refused(tmp_path: Path) -> None:
    """A thread writes between the two: a transaction that had only read by then was refused
    at once, as SQLite can't let it write on what it had read."""
    conn = open_database(tmp_path / "x.db")
    conn.execute("CREATE TABLE t (n INTEGER)")
    began, wrote = threading.Event(), threading.Event()

    def other() -> None:
        began.wait(5)
        conn.execute("INSERT INTO t VALUES (1)")  # its own connection, as a thread's is
        wrote.set()

    thread = threading.Thread(target=other)
    thread.start()
    with whole(conn):
        assert conn.execute("SELECT COUNT(*) FROM t").fetchone() == (0,)
        began.set()
        assert not wrote.wait(0.3)  # it waits its turn
        conn.execute("INSERT INTO t VALUES (2)")
    thread.join()
    assert conn.execute("SELECT COUNT(*) FROM t").fetchone() == (2,)
    conn.close()


def test_a_transaction_that_fails_is_closed(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "x.db")
    conn.execute("CREATE TABLE t (n INTEGER UNIQUE)")
    with pytest.raises(sqlite3.IntegrityError), whole(conn):
        conn.execute("INSERT INTO t VALUES (1)")
        conn.execute("INSERT INTO t VALUES (1)")
    assert not conn.within()
    assert conn.execute("SELECT COUNT(*) FROM t").fetchone() == (0,)
    conn.close()


def test_every_transaction_goes_through_the_one_helper() -> None:
    """One begun by hand, and an error in it, left the rest of the service writing into a
    transaction that never ended."""
    here = Path(gexis_curator.__file__).parent
    by_hand = [
        path.name
        for path in here.rglob("*.py")
        if path.name != "db.py"
        and re.search(r'execute\("(BEGIN|COMMIT|ROLLBACK)', path.read_text())
    ]
    assert by_hand == []
