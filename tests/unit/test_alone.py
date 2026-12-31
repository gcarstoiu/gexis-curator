# SPDX-License-Identifier: GPL-3.0-or-later
"""One item that fails stands aside for the others, and its log entry names nothing of the user's."""

import logging
import sqlite3

import pytest

from gexis_curator import alone as module
from gexis_curator.alone import alone
from gexis_curator.logs import Cleaner, entry_of

LOG = logging.getLogger("gexis_curator.lists")


@pytest.fixture(autouse=True)
def nothing_told() -> None:
    module._told.clear()


def fails() -> str:
    raise ValueError("no such track in Band - Tide")


def test_the_one_that_fails_has_a_stand_in_and_is_told_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    for _ in range(3):
        assert alone(fails, str, LOG, "A folder couldn't be listed", 7, "Band - Tide")
    assert [r.levelname for r in caplog.records] == ["ERROR", "DEBUG", "DEBUG"]
    # Another folder with the same fault is another entry.
    alone(fails, str, LOG, "A folder couldn't be listed", 7, "Band - Ebb")
    assert caplog.records[-1].levelname == "ERROR"


def test_its_entry_names_no_folder(caplog: pytest.LogCaptureFixture) -> None:
    alone(fails, str, LOG, "A folder couldn't be listed", 7, "Band - Tide")
    entry = entry_of(caplog.records[-1], Cleaner(), 1)
    assert entry["message"] == "A folder couldn't be listed (7)"
    assert "Tide" not in str(entry) and "Band" not in str(entry)


def test_what_is_wrong_with_everything_goes_on_up() -> None:
    def full() -> str:
        raise sqlite3.OperationalError("database or disk is full")

    with pytest.raises(sqlite3.OperationalError):
        alone(full, str, LOG, "A folder couldn't be listed")
