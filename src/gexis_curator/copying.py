# SPDX-License-Identifier: GPL-3.0-or-later
"""Copying an album's files into another folder, in a worker (decision 0104).

Each file is read once, from beginning to end, and written to a hidden file beside its place;
its tags are changed there; what was written is read back and compared with what was read;
and only then does it get its name, once the disk has it. While one file waits for the disk,
the next is read: on George's server a file was read, checked and waited for in turn, and the
disk it came from stood idle while the one it went to was busy.

- One file at a time is read from the old folder, and one at a time is waited for in the new
  one: a disk that turns loses more by going back and forth than it gains.
- A file no tag of which changes is copied byte for byte.
- A disk that fails once is asked again, before the album is given up.
"""

from __future__ import annotations

import errno
import hashlib
import logging
import os
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import mend, writing

log = logging.getLogger(__name__)

# Files written and checked that may wait for the disk, before the next is read.
AHEAD = 4
# What a disk or a share says when it fails for a moment; and how long to wait before each
# further try, in seconds.
PASSING = frozenset(
    {errno.EIO, errno.ESTALE, errno.ETIMEDOUT, errno.EREMOTEIO, errno.EAGAIN, errno.ENOTCONN}
)
WAITS = (2.0, 10.0)

Edit = Callable[[Path], None]
# The files about to be copied, each what it is of and its place; and whether all told of before
# are there by now.
Coming = Callable[[Sequence[tuple[Path, Path]], bool], None]


def _untold(_files: Sequence[tuple[Path, Path]], _first: bool) -> None:
    """No one is to know what a stop may leave."""


class NotWhole(Exception):
    """What was read back isn't what was read."""


def patiently[T](what: Callable[[], T]) -> T:
    """Do it, again after a while where the disk failed in a way that may pass."""
    for wait in WAITS:
        try:
            return what()
        except OSError as error:
            if error.errno not in PASSING:
                raise
            log.info("The disk failed (%s); tried again in %.0f s", error.strerror, wait)
            time.sleep(wait)
    return what()


def _through(source: Path, temp: Path, start: int, end: int) -> tuple[str, str]:
    """source written to temp as it is read: the SHA-256 of all of it, and of bytes start to
    end. Only one of the two is worked out: the second where end isn't 0."""
    whole, audio = hashlib.sha256(), hashlib.sha256()
    pos = 0
    with source.open("rb") as old, temp.open("wb") as new:
        while chunk := old.read(writing.CHUNK):
            new.write(chunk)
            if end:
                lo, hi = max(start - pos, 0), min(end - pos, len(chunk))
                if lo < hi:
                    audio.update(memoryview(chunk)[lo:hi])
            else:
                whole.update(chunk)
            pos += len(chunk)
    return whole.hexdigest(), audio.hexdigest()


def sha_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(writing.CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


class Copier:
    """Copies files, several under way at once. keep is told of each just before it gets its
    name: its place, and what an undo needs to know it by. coming is told before any is begun: a
    stop leaves it under a hidden name, which no undo record is of yet."""

    def __init__(
        self, keep: Callable[[Path, dict[str, Any]], None], coming: Coming = _untold
    ) -> None:
        self.keep = keep
        self._coming = coming
        self._told: set[Path] = set()
        # Two, so that one is read while the other's tags are written and checked.
        self._work = ThreadPoolExecutor(2, "copy")
        self._disk = ThreadPoolExecutor(1, "settle")
        self._reading = threading.Lock()
        self._room = threading.Semaphore(AHEAD)
        self._failed = threading.Event()
        self._under_way: list[Future[Any]] = []
        self._names: dict[Path, set[str]] = {}
        # Where each file on its way comes from, by its place.
        self.coming: dict[Path, Path] = {}
        # Bytes copied, and the seconds spent reading, checking and waiting for the disk.
        self.took: dict[str, float] = defaultdict(float)
        self._timing = threading.Lock()

    def _spent(self, on: str, since: float) -> None:
        with self._timing:
            self.took[on] += time.monotonic() - since

    def names(self, folder: Path) -> set[str]:
        """The names a folder has, or gets from what is still on its way."""
        there = set(os.listdir(folder)) if folder.is_dir() else set()
        return there | self._names.get(folder, set())

    def expects(self, files: Sequence[tuple[Path, Path]]) -> None:
        """These are to be copied, each what it is of and its place: told at once for many."""
        new = [(source, dest) for source, dest in files if dest not in self._told]
        if new:
            self._coming(new, not self._told)
            self._told.update(dest for _, dest in new)

    def add(
        self,
        source: Path,
        dest: Path,
        edit: Edit | None = None,
        more: Mapping[str, Any] | None = None,
    ) -> None:
        """Copy a file; edit changes the tags of the copy; more is for its undo record. Waits
        while many are under way."""
        self.expects([(source, dest)])
        self._names.setdefault(dest.parent, set()).add(dest.name)
        self.coming[dest] = source
        self._room.acquire()
        if self._failed.is_set():
            self._room.release()
            return  # finish() says why
        self._under_way.append(self._work.submit(self._copy, source, dest, edit, more or {}))

    def finish(self) -> None:
        """Wait for every file; raises what the first that failed did."""
        errors = []
        try:
            for work in self._under_way:
                try:
                    settled = work.result()
                    if settled is not None:
                        settled.result()
                except Exception as error:
                    errors.append(error)
        finally:
            self._work.shutdown()
            self._disk.shutdown()
        if errors:
            raise errors[0]
        for folder in self._names:
            writing.settled(folder)

    def _copy(
        self, source: Path, dest: Path, edit: Edit | None, more: Mapping[str, Any]
    ) -> Future[Any] | None:
        temp = writing.beside(dest)
        try:
            if self._failed.is_set():
                self._room.release()
                return None
            found = patiently(lambda: self._written(source, temp, edit))
            # An Undo deletes the copy only while what it is of is there (undoing.py).
            found = {**found, "of": str(source), **more}
            return self._disk.submit(self._settle, source, temp, dest, edit, found)
        except BaseException as error:
            self._gone(source, temp, error)
            self._room.release()
            raise

    def _written(self, source: Path, temp: Path, edit: Edit | None) -> dict[str, Any]:
        """The copy written beside its place, and checked."""
        if edit is None:
            with self._reading:
                began = time.monotonic()
                whole, _ = _through(source, temp, 0, 0)
                self._spent("read", began)
            writing.same_owner(source, temp)
            if sha_of(temp) != whole:
                raise NotWhole("what was read back isn’t what was copied")
            return {"sha_after": whole}
        where = writing.layout(source)
        if where.mended is not None:
            return self._mended(source, temp, edit, where)
        with self._reading:
            began = time.monotonic()
            # An Ogg file's audio is compared page by page, so as the copy has it.
            whole, audio = _through(source, temp, where.start, 0 if where.ogg else where.end)
            self._spent("read", began)
        if where.ogg:
            as_read = writing.examine(temp, where)
            if as_read.sha256 != whole:
                raise NotWhole("what was read back isn’t what was copied")
            audio = as_read.digest
        writing.same_owner(source, temp)
        edit(temp)
        after = writing.examine(temp)
        if after.digest != audio:
            raise writing.AudioChanged("writing the tags would have changed the audio")
        return {"digest": audio, "sha_after": after.sha256}

    def _mended(
        self, source: Path, temp: Path, edit: Edit, where: writing.Layout
    ) -> dict[str, Any]:
        """The copy of a file that doesn't begin as it should, which does (mend.py)."""
        assert where.mended is not None
        with self._reading:
            began = time.monotonic()
            audio = writing.examine(source, where).digest
            mend.write(source, temp, where.mended)
            self._spent("read", began)
        writing.same_owner(source, temp)
        edit(temp)
        after = writing.examine(temp)
        if after.digest != audio:
            raise writing.AudioChanged("writing the tags would have changed the audio")
        return {"digest": audio, "sha_after": after.sha256}

    def _settle(
        self, source: Path, temp: Path, dest: Path, edit: Edit | None, found: dict[str, Any]
    ) -> None:
        def again() -> None:
            # The first time the copy is there. A disk that failed to take it may say that it
            # has it when only asked once more, and have lost it: it is written anew.
            if not temp.exists():
                found.update(self._written(source, temp, edit))
            try:
                writing.settled(temp)
            except OSError:
                temp.unlink(missing_ok=True)
                raise

        try:
            if self._failed.is_set():
                temp.unlink(missing_ok=True)
                return
            began = time.monotonic()
            patiently(again)
            self._spent("disk", began)
            with self._timing:
                self.took["bytes"] += temp.stat().st_size
            if os.path.lexists(dest):
                raise FileExistsError(errno.EEXIST, "is already there", str(dest))
            self.keep(dest, found)
            os.replace(temp, dest)
        except BaseException as error:
            self._gone(source, temp, error)
            raise
        finally:
            self._room.release()

    def _gone(self, source: Path, temp: Path, error: BaseException) -> None:
        self._failed.set()
        if not hasattr(error, "curator_file"):
            error.curator_file = source.name  # type: ignore[attr-defined]
        writing.gone(temp)
