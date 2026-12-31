# SPDX-License-Identifier: GPL-3.0-or-later
"""Q2: a database from before profiles (schema 22 and older) whose libraries have names that the
step to 23 makes the same: the service doesn't start."""

from pathlib import Path

import pytest

from gexis_curator import db


def test_libraries_named_alike_come_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    newest = db.SCHEMA
    monkeypatch.setattr(db, "SCHEMA", newest[:22])
    conn = db.open_database(tmp_path / "x.db")
    for number, name in enumerate(("Music", "Music (3)", "Music"), start=1):
        conn.execute(
            "INSERT INTO libraries (id, name, folder, mode, players, created)"
            " VALUES (?, ?, ?, 'inplace', '[]', '2026-01-01T00:00:00Z')",
            (number, name, f"/music/{number}"),
        )
    conn.close()
    monkeypatch.setattr(db, "SCHEMA", newest)
    assert db.open_database(tmp_path / "x.db")
