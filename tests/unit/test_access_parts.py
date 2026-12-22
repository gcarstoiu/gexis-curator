# SPDX-License-Identifier: GPL-3.0-or-later
import sqlite3
import stat
import threading
from pathlib import Path
from typing import Any

import pytest

from gexis_curator.access import WAIT_SECONDS, PasswordFile, Scrypt, Sessions, Throttle
from gexis_curator.db import SCHEMA, open_database

CHEAP = Scrypt(n=2**10)


def test_password_file_keeps_only_a_hash(tmp_path: Path) -> None:
    store = PasswordFile(tmp_path / "password", CHEAP)
    assert not store.exists()
    store.write("correct horse battery staple")
    text = (tmp_path / "password").read_text()
    assert "correct horse" not in text
    assert text.startswith("scrypt:1024:8:1:")
    assert stat.S_IMODE((tmp_path / "password").stat().st_mode) == 0o600
    assert store.matches("correct horse battery staple")
    assert not store.matches("correct horse battery stapl")
    assert not list(tmp_path.glob("*.new"))


def test_the_default_cost_is_owasps_minimum() -> None:
    assert (Scrypt().n, Scrypt().r, Scrypt().p) == (2**17, 8, 1)


def test_each_password_gets_its_own_salt(tmp_path: Path) -> None:
    first = PasswordFile(tmp_path / "a", CHEAP)
    second = PasswordFile(tmp_path / "b", CHEAP)
    first.write("the same password twice")
    second.write("the same password twice")
    assert first.path.read_text() != second.path.read_text()


def test_damaged_password_file_matches_nothing(tmp_path: Path) -> None:
    (tmp_path / "password").write_text("not a hash\n")
    assert not PasswordFile(tmp_path / "password", CHEAP).matches("anything at all here")


def test_wait_starts_at_the_fifth_wrong_password() -> None:
    now = [100.0]
    throttle = Throttle(clock=lambda: now[0])
    for _ in range(4):
        throttle.wrong()
        assert throttle.seconds_left() == 0
    throttle.wrong()
    assert throttle.seconds_left() == WAIT_SECONDS == 30
    now[0] += 29.5
    assert throttle.seconds_left() == 1
    now[0] += 1
    assert throttle.seconds_left() == 0
    throttle.wrong()
    assert throttle.seconds_left() == 30
    throttle.right()
    assert throttle.seconds_left() == 0
    throttle.wrong()
    assert throttle.seconds_left() == 0


def test_sessions_keep_only_a_hash_of_the_token(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "curator.db")
    sessions = Sessions(conn)
    token = sessions.start()
    assert sessions.valid(token)
    assert not sessions.valid(token + "x")
    assert not sessions.valid(None)
    stored = [row[0] for row in conn.execute("SELECT token_hash FROM sessions")]
    assert token not in stored
    other = sessions.start()
    sessions.end(token)
    assert not sessions.valid(token)
    assert sessions.valid(other)
    sessions.end_all()
    assert not sessions.valid(other)


def test_database_is_created_at_the_current_schema(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "curator.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(SCHEMA)
    conn.close()
    # Opening again changes nothing.
    assert open_database(tmp_path / "curator.db").execute("PRAGMA user_version").fetchone()[
        0
    ] == len(SCHEMA)


def test_database_from_a_newer_curator_is_refused(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "curator.db")
    conn.execute(f"PRAGMA user_version = {len(SCHEMA) + 1}")
    conn.close()
    with pytest.raises(RuntimeError, match="newer version"):
        open_database(tmp_path / "curator.db")


def test_reads_in_another_thread_get_every_row(tmp_path: Path) -> None:
    # The Library page reads its albums in a worker thread while Folders reads on the
    # service's thread: over one connection, each got part of the other's rows.
    conn = open_database(tmp_path / "curator.db")
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    short: list[int] = []

    def reads() -> None:
        for _ in range(3000):
            rows = conn.execute("SELECT name FROM sqlite_master WHERE type = ?", ("table",))
            got = rows.fetchall()
            if got != tables:
                short.append(len(got))

    other = threading.Thread(target=reads)
    other.start()
    reads()
    other.join()
    assert not short
    # The other thread's connection is set up alike, sees what this one wrote, and closes
    # with it.
    seen: list[Any] = []
    conn.execute("INSERT INTO settings (key, value) VALUES ('probe', '1')")
    worker = threading.Thread(
        target=lambda: seen.extend(
            [
                conn.execute("PRAGMA foreign_keys").fetchone()[0],
                conn.execute("SELECT value FROM settings WHERE key = 'probe'").fetchone()[0],
            ]
        )
    )
    worker.start()
    worker.join()
    assert seen == [1, "1"]
    conn.close()
