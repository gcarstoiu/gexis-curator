# SPDX-License-Identifier: GPL-3.0-or-later
"""The curator's own settings, kept in the database (schema 15) as JSON values by key.
Plugins' settings have their own table (plugins.py); a library's are on its row, and those
of its profile (decision 0070) on the profile's (library_profiles.py)."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Mapping
from typing import Any

log = logging.getLogger(__name__)
# Settings whose change has an entry of its own (decision 0061).
QUIET = frozenset(
    {
        "diagnostics.debug_until",
        "covers.rights",
        "first.start",
        "match.changed_before",
        "one_go.adopted",
        "players.reworking",
    }
)
# The settings a library profile holds (decision 0070), kept in its row's settings: until
# then they were the same for every library. "sound.sure" is the sound analysis's level,
# the rest of whose settings stay the curator's.
PROFILE_KEYS = frozenset(
    {
        "match.threshold",
        "match.sure",
        "match.same_folder",
        "loose.files",
        "loose.share",
        "loose.sure",
        "sources.order",
        "lyrics.on",
        "sound.sure",
        "artists.release_types",
    }
)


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

    def of_profile(self, profile: int) -> ProfileSettings | None:
        """The settings as a profile holds them; None for a profile that doesn't exist."""
        found = self.conn.execute(
            "SELECT 1 FROM library_profiles WHERE id = ?", (profile,)
        ).fetchone()
        return ProfileSettings(self.conn, profile) if found else None

    def of_library(self, library: int) -> Settings:
        """The settings a library works with: its profile's, or for a watched folder, or
        one its music comes from, the profile of the library it is for. A library without
        one (none is, once the database is upgraded) works with the curator's."""
        row = self.conn.execute(
            "SELECT COALESCE(l.profile_id, t.profile_id) FROM libraries l"
            " LEFT JOIN libraries t ON t.id = COALESCE(l.watched_for, l.source_for) WHERE l.id = ?",
            (library,),
        ).fetchone()
        return ProfileSettings(self.conn, int(row[0])) if row and row[0] is not None else self


class ProfileSettings(Settings):
    """A profile's settings: those it holds read and written on its row, any other the
    curator's. A setting the profile hasn't got is its default, never the curator's."""

    def __init__(self, conn: sqlite3.Connection, profile: int) -> None:
        super().__init__(conn)
        self.profile = profile

    def _held(self) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT settings FROM library_profiles WHERE id = ?", (self.profile,)
        ).fetchone()
        held = json.loads(row[0]) if row and row[0] else {}
        return held if isinstance(held, dict) else {}

    def get(self, key: str, default: Any = None) -> Any:
        if key not in PROFILE_KEYS:
            return super().get(key, default)
        held = self._held()
        return held.get(key, default)

    def put(self, key: str, value: Any) -> None:
        if key not in PROFILE_KEYS:
            super().put(key, value)
            return
        held = self._held()
        held[key] = value
        self.conn.execute(
            "UPDATE library_profiles SET settings = ? WHERE id = ?",
            (json.dumps(held), self.profile),
        )
        log.info("Profile %d: setting changed: %s", self.profile, key)


def asked(settings: Settings | None, query: Mapping[str, str]) -> Settings | None:
    """The settings a request reads or changes: with ?profile=, that profile's (None when
    there is no such profile); else the curator's own."""
    if settings is None or "profile" not in query:
        return settings
    profile = query["profile"]
    return settings.of_profile(int(profile)) if profile.isdigit() else None
