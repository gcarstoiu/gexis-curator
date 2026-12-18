# SPDX-License-Identifier: GPL-3.0-or-later
"""The curator's own settings, kept in the database (schema 15) as JSON values by key.
Plugins' settings have their own table (plugins.py); a library's are on its row."""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any

log = logging.getLogger(__name__)
# Settings whose change has an entry of its own (decision 0061).
QUIET = frozenset({"diagnostics.debug_until"})


class Settings:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get(self, key: str, default: Any = None) -> Any:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
        if key not in QUIET:
            # Named, never its value: a value can hold a folder, an address or a name.
            log.info("Setting changed: %s", key)

    def names(self) -> list[str]:
        return [str(k) for (k,) in self.conn.execute("SELECT key FROM settings ORDER BY key")]
