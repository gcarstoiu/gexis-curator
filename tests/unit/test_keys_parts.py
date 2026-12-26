# SPDX-License-Identifier: GPL-3.0-or-later
"""The key store and the log filter, without HTTP."""

import logging
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from gexis_curator.db import open_database
from gexis_curator.keys import Keys, Redact, hide, scrub


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_database(tmp_path / "curator.db")
    yield connection
    connection.close()


def test_a_key_is_kept_once_per_service(conn: sqlite3.Connection) -> None:
    keys = Keys(conn)
    assert keys.get("acoustid") is None
    assert keys.shown("acoustid") == {"set": False, "end": None}
    keys.put("acoustid", "FIRSTKEY12")
    keys.put("acoustid", "SECONDKEY9")
    assert keys.get("acoustid") == "SECONDKEY9"
    assert keys.shown("acoustid") == {"set": True, "end": "KEY9"}
    keys.remove("acoustid")
    assert keys.get("acoustid") is None


def test_stored_keys_are_hidden_from_logs_after_a_restart(tmp_path: Path) -> None:
    first = open_database(tmp_path / "curator.db")
    first.execute("INSERT INTO keys VALUES ('acoustid', 'STOREDKEY7', 'now')")
    first.close()
    second = open_database(tmp_path / "curator.db")
    Keys(second)
    assert scrub("key STOREDKEY7 here") == "key [key] here"
    second.close()


def test_the_database_is_readable_by_the_service_only(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "curator.db")
    Keys(conn).put("acoustid", "MODEKEY123")
    for name in ("curator.db", "curator.db-wal", "curator.db-shm"):
        assert (tmp_path / name).stat().st_mode & 0o777 == 0o600, name
    conn.close()


def test_short_and_common_texts_are_left_readable() -> None:
    line = "Job 3 finished: identify 12 folders, all is well at nas.lan:8080"
    for value in ("i", "12", "all"):
        hide(value, whole=True)
    assert scrub(line) == line
    # A longer one only as a word of its own; a secret wherever it stands.
    hide("well", whole=True)
    hide("nas.lan:8080", whole=True)
    assert scrub(line) == "Job 3 finished: identify 12 folders, all is [key] at [key]"
    assert scrub("swells, farewell; http://nas.lan:8080/x") == "swells, farewell; http://[key]/x"
    hide("ZQ9")
    assert scrub("tokenZQ9x") == "token[key]x"


def _record(msg: str, *args: object) -> logging.LogRecord:
    return logging.LogRecord("t", logging.WARNING, __file__, 1, msg, args, None)


def test_redact_scrubs_messages_arguments_and_tracebacks() -> None:
    hide("SECRETKEY42")
    record = _record("sent %s to %s", "SECRETKEY42", "AcoustID")
    assert Redact().filter(record)
    assert record.getMessage() == "sent [key] to AcoustID"
    try:
        raise ValueError("bad key SECRETKEY42")
    except ValueError:
        import sys

        failing = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    Redact().filter(failing)
    assert failing.exc_text is not None
    assert "SECRETKEY42" not in failing.exc_text
    assert "bad key [key]" in failing.exc_text
    plain = _record("nothing to hide %d", 3)
    Redact().filter(plain)
    assert plain.getMessage() == "nothing to hide 3"
