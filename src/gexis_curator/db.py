# SPDX-License-Identifier: GPL-3.0-or-later
"""The service's one SQLite database (the wiki's Architecture page, section 3).

Only the service opens it. Each schema version is a list of statements,
applied in order and recorded in SQLite's user_version.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Hashable, Iterable, Iterator
from pathlib import Path
from typing import Any

SCHEMA: list[list[str]] = [
    # 1: logins (decision 0027). Only a hash of each login's token is kept.
    [
        """CREATE TABLE sessions (
            token_hash TEXT PRIMARY KEY,
            created TEXT NOT NULL,
            seen TEXT NOT NULL
        )""",
    ],
    # 2: keys for outside services (Phase 3, criterion 3), one per service.
    [
        """CREATE TABLE keys (
            service TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            added TEXT NOT NULL
        )""",
    ],
    # 3: the job queue (Phase 3, criterion 5): jobs and their one-album units.
    [
        """CREATE TABLE jobs (
            id INTEGER PRIMARY KEY,
            library TEXT NOT NULL,
            kind TEXT NOT NULL,
            state TEXT NOT NULL,
            params TEXT NOT NULL,
            created TEXT NOT NULL,
            started TEXT,
            finished TEXT
        )""",
        """CREATE TABLE units (
            job_id INTEGER NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
            seq INTEGER NOT NULL,
            subject TEXT NOT NULL,
            state TEXT NOT NULL,
            result TEXT,
            error TEXT,
            finished TEXT,
            PRIMARY KEY (job_id, seq)
        )""",
    ],
    # 4: plugins from the plugins folder (Phase 3, criterion 6): each one's switch,
    # and the values set for its settings, as JSON.
    [
        "CREATE TABLE plugins (id TEXT PRIMARY KEY, enabled INTEGER NOT NULL)",
        """CREATE TABLE plugin_settings (
            plugin TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            PRIMARY KEY (plugin, key)
        )""",
    ],
    # 5: libraries and the index of their files (Phase 4). An album is a folder;
    # tags are kept as mediafile names them, in JSON.
    [
        """CREATE TABLE libraries (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            folder TEXT NOT NULL UNIQUE,
            mode TEXT NOT NULL,
            copy_to TEXT,
            players TEXT NOT NULL,
            created TEXT NOT NULL
        )""",
        """CREATE TABLE folders (
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            cover TEXT,
            PRIMARY KEY (library_id, folder)
        )""",
        """CREATE TABLE files (
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            name TEXT NOT NULL,
            size INTEGER NOT NULL,
            mtime_ns INTEGER NOT NULL,
            format TEXT,
            length REAL,
            tags TEXT NOT NULL,
            images INTEGER NOT NULL,
            front INTEGER NOT NULL,
            error TEXT,
            read_at TEXT NOT NULL,
            PRIMARY KEY (library_id, folder, name)
        )""",
    ],
    # 6: health reports (Phase 4), as the report unit returns them, in JSON.
    [
        """CREATE TABLE reports (
            id INTEGER PRIMARY KEY,
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            job_id INTEGER,
            created TEXT NOT NULL,
            report TEXT NOT NULL
        )""",
    ],
    # 7: proposals (Phase 5): each album's candidates, its state and the chosen changes, in JSON.
    [
        """CREATE TABLE proposals (
            id INTEGER PRIMARY KEY,
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            state TEXT NOT NULL,
            candidates TEXT NOT NULL,
            chosen TEXT,
            detail TEXT,
            job_id INTEGER,
            updated TEXT NOT NULL,
            UNIQUE (library_id, folder)
        )""",
    ],
    # 8: undo records (Phase 6), each kept before its change is made. What a file had
    # around its audio is kept as it was; images once each, in the undo-images folder.
    # A library's naming template and ID3 version: empty means the default.
    [
        """CREATE TABLE undo (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL,
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            action TEXT NOT NULL,
            path_before TEXT,
            path_after TEXT,
            detail TEXT NOT NULL,
            head BLOB,
            tail BLOB,
            pages BLOB,
            images TEXT NOT NULL,
            state TEXT NOT NULL,
            created TEXT NOT NULL,
            changed TEXT
        )""",
        "CREATE INDEX undo_by_job ON undo (job_id, folder)",
        "ALTER TABLE libraries ADD COLUMN template TEXT",
        "ALTER TABLE libraries ADD COLUMN id3 TEXT",
    ],
    # 9: Phase 7, player profiles. Players are kept by their profile plugin's id, and a
    # library favours one of them where they disagree.
    [
        "ALTER TABLE libraries ADD COLUMN favour TEXT",
        """UPDATE libraries SET players = replace(replace(replace(replace(players,
            '"Gexis Player"', '"gexis-player"'), '"Lyrion"', '"lyrion"'),
            '"Jellyfin"', '"jellyfin"'), '"Plex"', '"plex"')""",
    ],
    # 10: Phase 8, library scale. Requests per job and host, for each service's progress
    # and time left; units found by state without reading the whole job.
    [
        """CREATE TABLE job_requests (
            job_id INTEGER NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
            host TEXT NOT NULL,
            requests INTEGER NOT NULL,
            PRIMARY KEY (job_id, host)
        )""",
        "CREATE INDEX units_by_state ON units (job_id, state, seq)",
    ],
    # 11: each album's name as the screens show it, kept with its folder and worked out
    # again only when its files are read again, so a list of 10,000 albums doesn't read
    # the whole index.
    [
        "ALTER TABLE folders ADD COLUMN named TEXT",
    ],
    # 12: a proposal's summary for the lists, kept when it is written, so a list of
    # 10,000 doesn't read every file's changes.
    [
        "ALTER TABLE proposals ADD COLUMN brief TEXT",
    ],
    # 13: Phase 9, the plugin catalogue. Plugins installed from it, with the version and
    # checksum installed; a removed one keeps its row, so a reinstall doesn't ask again.
    [
        """CREATE TABLE plugin_installs (
            id TEXT PRIMARY KEY,
            version TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            installed TEXT NOT NULL,
            removed TEXT
        )""",
    ],
    # 14: Phase 10, notifications. Each notifier's last result: when, and whether it was
    # sent, or why not.
    [
        """CREATE TABLE notify_results (
            plugin TEXT PRIMARY KEY,
            at TEXT NOT NULL,
            ok INTEGER NOT NULL,
            error TEXT
        )""",
    ],
    # 15: the curator's own settings by key, as JSON (settings.py): first, whether the
    # password is asked at home (decision 0033).
    [
        "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    ],
    # 16: Phase 12, the Library page. When each album folder first came in, for its Recently
    # added; folders already known take the time their files were first read.
    [
        "ALTER TABLE folders ADD COLUMN added TEXT",
        """UPDATE folders SET added = (SELECT MIN(read_at) FROM files
            WHERE files.library_id = folders.library_id AND files.folder = folders.folder)""",
    ],
    # 17: Phase 12, files that can't be read and are left as they are, at the user's choice:
    # no longer flagged, and skipped by matching and editing.
    [
        """CREATE TABLE ignored (
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            name TEXT NOT NULL,
            created TEXT NOT NULL,
            PRIMARY KEY (library_id, folder, name)
        )""",
    ],
    # 18: Phase 15, what was found for each album artist: its facts, picture, background
    # and biography, with their sources, waiting to be written into the artist's folder.
    [
        """CREATE TABLE artists (
            id INTEGER PRIMARY KEY,
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            mbid TEXT NOT NULL,
            state TEXT NOT NULL,
            detail TEXT NOT NULL,
            updated TEXT NOT NULL,
            UNIQUE (library_id, mbid)
        )""",
    ],
    # 19: Phase 16, what each album's sound analysis found, by its folder.
    [
        """CREATE TABLE sound (
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            state TEXT NOT NULL,
            result TEXT NOT NULL,
            analysed TEXT NOT NULL,
            PRIMARY KEY (library_id, folder)
        )""",
    ],
    # 20: Phase 17, what each album's lyrics look-up found, by its folder.
    [
        """CREATE TABLE lyrics (
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            state TEXT NOT NULL,
            result TEXT NOT NULL,
            looked TEXT NOT NULL,
            PRIMARY KEY (library_id, folder)
        )""",
    ],
    # 21: the Library's filters (decision 0053). Each file's rate, depth and whether it has
    # lyrics, a tempo, a key and moods; files read before this are read once more.
    [
        "ALTER TABLE files ADD COLUMN extra TEXT",
        "ALTER TABLE files ADD COLUMN read_v INTEGER NOT NULL DEFAULT 1",
    ],
    # 22: a library's watched folder for new music (decision 0056): a library of its own,
    # linked to the one it is watched for, whose albums move there when applied; looked at
    # every so many minutes.
    [
        "ALTER TABLE libraries ADD COLUMN watched_for INTEGER",
        "ALTER TABLE libraries ADD COLUMN every INTEGER",
    ],
    # 23: library profiles (decision 0070). How a library's files are written, and what is
    # looked up for them, move to a profile several libraries can share. Each library gets
    # one of its own, named after it and holding its settings and those that were the same
    # for every library, which then leave the curator's settings; a watched folder has none
    # and follows its library's. The library's own columns stay, unread while it has one.
    [
        """CREATE TABLE library_profiles (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            mode TEXT NOT NULL,
            players TEXT NOT NULL,
            favour TEXT,
            template TEXT,
            id3 TEXT,
            settings TEXT NOT NULL DEFAULT '{}',
            created TEXT NOT NULL
        )""",
        "ALTER TABLE libraries ADD COLUMN profile_id INTEGER REFERENCES library_profiles (id)",
        """INSERT INTO library_profiles (id, name, mode, players, favour, template, id3, settings,
            created)
        SELECT l.id,
            CASE WHEN NOT EXISTS (SELECT 1 FROM libraries o WHERE o.name = l.name
                AND o.id < l.id AND o.watched_for IS NULL) THEN l.name
            -- A name that is there is made another by the id, unless that is there too.
            WHEN NOT EXISTS (SELECT 1 FROM libraries o WHERE o.name = l.name || ' (' || l.id || ')')
                THEN l.name || ' (' || l.id || ')'
            ELSE l.name || ' (' || l.id || '-' || hex(randomblob(4)) || ')' END,
            l.mode, l.players, l.favour, l.template, l.id3,
            (SELECT json_group_object(key, json(value)) FROM settings WHERE key IN
                ('match.threshold', 'match.sure', 'sources.order', 'lyrics.on',
                 'artists.release_types')),
            l.created
        FROM libraries l WHERE l.watched_for IS NULL""",
        """UPDATE library_profiles SET settings = json_set(settings, '$."sound.sure"',
            (SELECT json_extract(value, '$.sure') FROM settings WHERE key = 'sound'))
        WHERE (SELECT json_extract(value, '$.sure') FROM settings WHERE key = 'sound')
            IS NOT NULL""",
        "UPDATE libraries SET profile_id = id WHERE watched_for IS NULL",
        """DELETE FROM settings WHERE key IN ('match.threshold', 'match.sure', 'sources.order',
            'lyrics.on', 'artists.release_types')""",
        "UPDATE settings SET value = json_remove(value, '$.sure') WHERE key = 'sound'",
    ],
    # 24: what the user chose for how a library's folders make albums (decisions 0076 to
    # 0078), by folder: "apart", disc folders matched each on its own.
    [
        """CREATE TABLE folder_hints (
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            hint TEXT NOT NULL,
            created TEXT NOT NULL,
            PRIMARY KEY (library_id, folder, hint)
        )""",
    ],
    # 25: albums credited to several artists (decision 0080), by release: the artist the user
    # picked to show with it, and the files written into its folders for that artist.
    [
        """CREATE TABLE album_artists (
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            release TEXT NOT NULL,
            mbid TEXT,
            written TEXT NOT NULL DEFAULT '[]',
            updated TEXT NOT NULL,
            PRIMARY KEY (library_id, release)
        )""",
    ],
    # 26: albums asked for lyrics or a sound analysis while what another action found for them
    # waits to be written (asked.py): taken up once it is written or discarded.
    [
        """CREATE TABLE asked (
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            action TEXT NOT NULL,
            waits TEXT NOT NULL,
            job_id INTEGER,
            created TEXT NOT NULL,
            PRIMARY KEY (library_id, folder, action)
        )""",
    ],
    # 27: releases in more than one folder (decision 0087): the copies the user keeps beside
    # each other, by release; and each copy asked to be deleted, its plan as it was shown,
    # how far the worker got with it, and what came of it.
    [
        """CREATE TABLE kept_copies (
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            release TEXT NOT NULL,
            folder TEXT NOT NULL,
            created TEXT NOT NULL,
            PRIMARY KEY (library_id, release, folder)
        )""",
        """CREATE TABLE deletions (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL,
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            keep TEXT NOT NULL,
            plan TEXT,
            phase TEXT NOT NULL,
            result TEXT,
            created TEXT NOT NULL
        )""",
        "CREATE INDEX deletions_by_job ON deletions (job_id, folder)",
    ],
    # 28: what happens to a library's files is the library's own again, with its folders
    # (decision 0090): a profile asked for them, and then each library of it did.
    [
        "UPDATE libraries SET mode = (SELECT p.mode FROM library_profiles p"
        " WHERE p.id = libraries.profile_id) WHERE profile_id IS NOT NULL",
        "ALTER TABLE library_profiles DROP COLUMN mode",
    ],
    # 29: the folder a library's music comes from, moved or copied into it (decision 0092): a
    # library of its own, like a watched folder's, and the one it is for. Libraries that build
    # a clean copy become that as the service starts (moving.adopt).
    ["ALTER TABLE libraries ADD COLUMN source_for INTEGER"],
    # 30: how many proposals are in each state, and which albums can be undone, are asked for
    # all the time (decision 0094): counted from an index, never from the rows, whose
    # candidates and kept bytes fill several pages each.
    [
        "CREATE INDEX proposals_by_state ON proposals (library_id, state, updated, id)",
        "CREATE INDEX undo_by_library ON undo (library_id, state, job_id, folder, created)",
    ],
    # 31: loose tracks (decision 0097): what was found for each track of such a folder, which
    # only sorting it out reads; and what becomes of them in a library, and whether to ask.
    [
        "ALTER TABLE proposals ADD COLUMN sorted TEXT",
        "ALTER TABLE libraries ADD COLUMN loose TEXT",
        "ALTER TABLE libraries ADD COLUMN loose_ask INTEGER",
    ],
    # 32: what the lists show of a proposal, and its large parts, apart (decision 0100): the
    # releases it could be, what each changes, what AcoustID heard of its files, and what it
    # was before an edit. SQLite reads a row from its start and writes it whole, so that every
    # list read all of them, 71 MB for 1,824 albums, and each new state wrote an album's anew.
    [
        "DROP INDEX proposals_by_state",
        "ALTER TABLE proposals RENAME TO proposals_31",
        """CREATE TABLE proposals (
            id INTEGER PRIMARY KEY,
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            state TEXT NOT NULL,
            job_id INTEGER,
            updated TEXT NOT NULL,
            brief TEXT,
            detail TEXT,
            UNIQUE (library_id, folder)
        )""",
        """CREATE TABLE proposal_parts (
            id INTEGER PRIMARY KEY REFERENCES proposals (id) ON DELETE CASCADE,
            candidates TEXT NOT NULL,
            chosen TEXT,
            sorted TEXT,
            kept TEXT
        )""",
        # Other large parts of a detail stand apart from the next time it is written.
        "INSERT INTO proposals (id, library_id, folder, state, job_id, updated, brief, detail)"
        " SELECT id, library_id, folder, state, job_id, updated, brief,"
        " CASE WHEN json_type(detail, '$.heard') = 'object'"
        " THEN json_set(detail, '$.heard', json('{\"_kept\": true}')) ELSE detail END"
        " FROM proposals_31",
        "INSERT INTO proposal_parts (id, candidates, chosen, sorted, kept)"
        " SELECT id, candidates, chosen, sorted,"
        " CASE WHEN json_type(detail, '$.heard') = 'object'"
        " THEN json_object('heard', json_extract(detail, '$.heard')) END"
        " FROM proposals_31",
        "DROP TABLE proposals_31",
        "CREATE INDEX proposals_by_state ON proposals (library_id, state, updated, id)",
    ],
    # 33: whether each file plays (decision 0113): what keeps it from playing, in JSON, and when
    # it was last played from beginning to end; and how long an album's release says each of its
    # recordings is.
    [
        "ALTER TABLE files ADD COLUMN wrong TEXT",
        "ALTER TABLE files ADD COLUMN played TEXT",
        "ALTER TABLE folders ADD COLUMN lengths TEXT",
    ],
    # 34: whether a library's last check found nothing where it had albums, which waits for the
    # user's word; and what it had to leave out, in JSON. And two sorts of files are looked at
    # again by the next check, and no other: WavPack files said to stop early, as whole ones were
    # (plays.py), and those whose lyrics count as plain, as synced ones under a title line did
    # (lrc.py).
    [
        "ALTER TABLE libraries ADD COLUMN empty INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE libraries ADD COLUMN passed TEXT",
        "UPDATE files SET read_v = MIN(read_v, 5), played = NULL"
        " WHERE wrong IS NOT NULL AND name LIKE '%.wv'"
        " AND json_extract(wrong, '$.kind') = 'short'",
        "UPDATE files SET read_v = MIN(read_v, 5) WHERE error IS NULL AND wrong IS NULL"
        " AND json_extract(extra, '$.lyrics') = 'plain'",
    ],
    # 35: the jobs that run, those that ended last, and a library's newest check are asked for
    # every second, and found without reading every job there ever was.
    [
        "CREATE INDEX jobs_by_state ON jobs (state, finished)",
        "CREATE INDEX jobs_by_queue ON jobs (library, kind)",
    ],
    # 36: what was written to an album is found by its files' own paths, and by its
    # folder (trail.py): a few records of each file, however many are kept. And an album among
    # a job's, by its name.
    [
        "CREATE INDEX undo_by_first ON undo (COALESCE(path_before, path_after))",
        "CREATE INDEX undo_by_last ON undo (COALESCE(path_after, path_before))",
        "CREATE INDEX undo_by_folder ON undo (folder, library_id)",
        "CREATE INDEX units_by_subject ON units (job_id, subject, seq)",
    ],
    # 37: files said to stop early, to be damaged at their beginning or not to open are looked at
    # again, as whole ones were among them (plays.py, decision 0124); and one that only has another
    # checksum plays.
    [
        "UPDATE files SET read_v = MIN(read_v, 5), played = NULL"
        " WHERE error IS NULL AND wrong IS NOT NULL"
        " AND (json_extract(wrong, '$.kind') IN ('short', 'open')"
        " OR (json_extract(wrong, '$.kind') = 'damaged' AND played IS NULL))",
        "UPDATE files SET wrong ="
        " json_set(wrong, '$.plays', json('true'), '$.small', json('true'))"
        " WHERE error IS NULL AND json_extract(wrong, '$.kind') = 'checksum'",
    ],
    # 38: files said to be damaged, or to stop early, are looked at once more: how much of their
    # music is lost is measured now, and how likely it is heard (hear.py, decision 0125). And
    # what the user marks of them, by album and by file; a name of "" is the album's folder.
    [
        """CREATE TABLE damage_marks (
            library_id INTEGER NOT NULL REFERENCES libraries (id) ON DELETE CASCADE,
            folder TEXT NOT NULL,
            name TEXT NOT NULL,
            marked INTEGER NOT NULL,
            PRIMARY KEY (library_id, folder, name)
        ) WITHOUT ROWID""",
        "UPDATE files SET read_v = MIN(read_v, 5) WHERE error IS NULL"
        " AND json_extract(wrong, '$.kind') IN ('short', 'damaged', 'checksum', 'open')",
        # Their albums are counted again, by what is known of their files now.
        "UPDATE folders SET named = NULL WHERE EXISTS (SELECT 1 FROM files"
        " WHERE files.library_id = folders.library_id AND files.folder = folders.folder"
        " AND files.error IS NULL AND files.wrong IS NOT NULL AND files.read_v < 6)",
    ],
    # 39: loose tracks waiting to be sorted out are looked at again (decision 0128): what was
    # found before doesn't say how each was recognised, nor which editions its album has.
    [
        "UPDATE proposals SET"
        " detail = json_set(detail, '$.loose', json('{\"again\": true}'), '$.seen', '')"
        " WHERE state = 'review' AND json_type(detail, '$.loose') = 'object'"
        " AND NOT EXISTS (SELECT 1 FROM folder_hints h WHERE h.library_id = proposals.library_id"
        " AND h.folder = proposals.folder AND h.hint = 'whole')",
    ],
]


class SharedConnection(sqlite3.Connection):
    """The service's connection, for the thread that opened it. A request that reads in
    a worker thread (asyncio.to_thread) can run while another reads on the service's
    thread; sharing one connection, they share its statements, and each gets part of
    the other's rows or an error. Another thread gets a connection of its own to the
    same file, set up alike."""

    # What was done to the file as it was opened, for the log, which starts after it.
    opened = ""

    def __init__(self, database: Path, **kwargs: Any) -> None:
        super().__init__(database, **kwargs)
        self._database, self._kwargs = database, kwargs
        self._owner = threading.get_ident()
        self._local = threading.local()
        self._lock = threading.Lock()
        self._others: list[sqlite3.Connection] = []

    def _theirs(self) -> sqlite3.Connection | None:
        if threading.get_ident() == self._owner:
            return None
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            # Its turn to write may take a while to come: nothing waits for a thread but the
            # answer it works out, and after 5 seconds, SQLite's own patience, that failed.
            conn = sqlite3.connect(self._database, **{**self._kwargs, "timeout": 60})
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA cache_size = -8192")
            self._local.conn = conn
            with self._lock:
                self._others.append(conn)
        return conn

    def within(self) -> bool:
        """Whether the thread that asks is in a transaction."""
        theirs = self._theirs()
        return self.in_transaction if theirs is None else theirs.in_transaction

    def after(self, key: Hashable, what: Callable[[], None]) -> bool:
        """what, called once the transaction the thread that asks is in has ended, kept or not,
        and once for a key; whether it is in one."""
        if not self.within():
            return False
        waits: dict[Hashable, Callable[[], None]] | None = getattr(self._local, "waits", None)
        if waits is None:
            waits = self._local.waits = {}
        waits[key] = what
        return True

    def ended(self) -> None:
        """A transaction of the thread that asks has ended."""
        waits, self._local.waits = getattr(self._local, "waits", None), None
        for what in (waits or {}).values():
            what()

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        theirs = self._theirs()
        if theirs is not None:
            return theirs.execute(sql, parameters)
        return super().execute(sql, parameters)

    def executemany(self, sql: str, parameters: Iterable[Any], /) -> sqlite3.Cursor:
        """All of them, or none, and one wait for the disk: each on its own waited for it,
        some minutes for 10,000 albums on a slow one (decision 0094)."""
        theirs = self._theirs()
        conn: sqlite3.Connection = super() if theirs is None else theirs  # type: ignore[assignment]
        if self.in_transaction if theirs is None else theirs.in_transaction:
            return conn.executemany(sql, parameters)
        conn.execute("BEGIN IMMEDIATE")
        try:
            cursor = conn.executemany(sql, parameters)
        except BaseException:
            _undone(conn)
            raise
        conn.execute("COMMIT")
        return cursor

    def close(self) -> None:
        """A thread that is still at work is told to stop, and its connection goes with it:
        closed under it, the whole service crashed as it stopped."""
        with self._lock:
            others, self._others = self._others, []
        for conn in others:
            with contextlib.suppress(sqlite3.Error):
                conn.interrupt()
        super().close()


def _undone(conn: sqlite3.Connection) -> None:
    """A transaction that failed, closed. SQLite has done so itself where the disk is full, and
    an error of its own then stood in place of that one."""
    with contextlib.suppress(sqlite3.OperationalError):
        conn.execute("ROLLBACK")


@contextlib.contextmanager
def whole(conn: sqlite3.Connection) -> Iterator[None]:
    """What is written inside is kept together or not at all; inside a transaction already
    under way, as part of that. Its turn to write is taken as it begins: one that read first
    and wrote then was refused at once ("database is locked") when a thread had written in
    between, however long it would have waited; and left open after such an error, nothing
    more was kept until a restart (seen as six actions ran at once)."""
    within = conn.within() if isinstance(conn, SharedConnection) else conn.in_transaction
    if within:
        yield
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        _undone(conn)
        raise
    finally:
        if isinstance(conn, SharedConnection):
            conn.ended()


def once_over(conn: sqlite3.Connection, key: Hashable, what: Callable[[], None]) -> bool:
    """Has this called as the transaction under way ends; whether there is one. A mark that says
    something changed, set inside a transaction, is seen by other threads before the change is:
    what they worked out in between was kept as new, and was old for as long as nothing else
    changed. So each such mark is set again then, and the pages are told then."""
    return isinstance(conn, SharedConnection) and conn.after(key, what)


@contextlib.contextmanager
def at_once(conn: sqlite3.Connection) -> Iterator[None]:
    """All that is read inside is as it is now, whatever is written meanwhile: half of it from
    before a write and half from after it says what never was. Nothing is held up by it."""
    within = conn.within() if isinstance(conn, SharedConnection) else conn.in_transaction
    if within:
        yield
        return
    conn.execute("BEGIN")
    try:
        yield
    finally:
        _undone(conn)


@contextlib.contextmanager
def relaxed(conn: sqlite3.Connection) -> Iterator[None]:
    """What is committed inside doesn't wait for the disk to have it: a power cut may lose
    the last of it, and never harms the rest (WAL mode, SQLite's documentation of
    synchronous=NORMAL). For what is only read again if lost, such as a check's units:
    waiting for the disk several times a folder held up every screen while a large library
    loaded (rc.23 findings). Never for anything about files written or deleted, whose undo
    records must be on the disk first. Not inside a transaction."""
    conn.execute("PRAGMA synchronous = NORMAL")
    try:
        yield
    finally:
        if conn.in_transaction:  # what was being kept failed half-way
            conn.execute("ROLLBACK")
        conn.execute("PRAGMA synchronous = FULL")


def open_database(path: Path) -> SharedConnection:
    """Open the database, creating or upgrading it to the current schema."""
    conn = sqlite3.connect(
        path, isolation_level=None, check_same_thread=False, timeout=30, factory=SharedConnection
    )
    # It holds logins and keys: readable by the service's user only, whatever the umask.
    # SQLite gives its -wal and -shm files the same permissions.
    os.chmod(path, 0o600)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    # 32 MB of it kept in memory: the 2 MB it starts with are less than one long list reads.
    conn.execute("PRAGMA cache_size = -32768")
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version > len(SCHEMA):
        conn.close()
        raise RuntimeError(
            f"The database {path} is from a newer version of the curator (schema {version})."
        )
    for number, statements in enumerate(SCHEMA[version:], start=version + 1):
        conn.execute("BEGIN")
        for statement in statements:
            conn.execute(statement)
        conn.execute(f"PRAGMA user_version = {number}")
        conn.execute("COMMIT")
    _compacted(conn)
    return conn


# Rewritten at the start only when at least half of it is empty, and this much (bytes).
EMPTY = 64 * 1024 * 1024


def _compacted(conn: SharedConnection) -> None:
    """The file made as small as what it holds: SQLite keeps the room of what was deleted,
    and after a large library was removed the file stayed at 963 MB (George's diagnostics
    of 24 December 2026). Only as the service starts, since nothing can be written
    meanwhile; where it can't be done, as on a full disk, the file stays as it is."""
    pages, free, size = (
        int(conn.execute(f"PRAGMA {name}").fetchone()[0])
        for name in ("page_count", "freelist_count", "page_size")
    )
    if free * size < EMPTY or free * 2 < pages:
        return
    began = time.monotonic()
    try:
        conn.execute("VACUUM")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.Error as error:
        conn.opened = f"The database couldn't be made smaller: {error}"
        return
    before, after = pages * size // 2**20, (pages - free) * size // 2**20
    took = time.monotonic() - began
    conn.opened = f"The database went from {before} to {after} MB in {took:.1f} s"
