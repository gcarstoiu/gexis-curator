# SPDX-License-Identifier: GPL-3.0-or-later
"""Covers small enough for a list, kept in the data folder (decision 0096). Library shows a
couple of hundred at once; each was sent whole, and read from the music's disk each time, as
often as not out of an audio file. One at a time they took 2 to 3.5 seconds on George's server.

A small cover is given at once if there is one, and looked at again behind it, at most every
few minutes: a disk that sleeps is not woken to show what is known already."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

from aiohttp import web

log = logging.getLogger(__name__)

# Twice the width a cover has in the list, for screens that show two points for each.
SIDE = 360
QUALITY = 82
# How often a kept one is compared with what it was made from (seconds).
LOOK = 600.0
# How many are made at once: each decodes a whole picture.
AT_ONCE = 6

# What a small cover is made from: its bytes, and when the file they are in was written.
Source = tuple[bytes, int]


def _hash(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "surrogateescape"), digest_size=12).hexdigest()


class Covers:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(mode=0o700, exist_ok=True)
        self.making = asyncio.Semaphore(AT_ONCE)
        # When each was last compared with what it was made from.
        self.looked: dict[str, float] = {}
        # The one kept for each album, by its library and folder; read from the disk once.
        self.names: dict[str, str] | None = None
        self.tasks: set[asyncio.Task[None]] = set()

    def _known(self) -> dict[str, str]:
        if self.names is None:
            self.names = {
                p.name.rsplit("-", 1)[0]: p.name
                for p in self.folder.iterdir()
                if p.suffix == ".jpg"
            }
        return self.names

    async def small(
        self,
        library: int,
        album: str,
        version: str,
        written: Callable[[], int | None],
        read: Callable[[], Source | None],
    ) -> Path | None:
        """The album's small cover, made if there is none for this version of it; none when
        its picture can't be made small. written: when its file was, read: its bytes too."""
        key = f"{library}-{_hash(album)}"
        name = f"{key}-{_hash(version)}.jpg"
        path = self.folder / name
        if self._known().get(key) == name and path.is_file():
            if time.monotonic() - self.looked.get(name, -LOOK) >= LOOK:
                self.looked[name] = time.monotonic()
                task = asyncio.create_task(self._look(key, path, written))
                self.tasks.add(task)
                task.add_done_callback(self.tasks.discard)
            return path
        async with self.making:
            if self._known().get(key) == name and path.is_file():
                return path  # made while this one waited
            made = await asyncio.to_thread(_make, path, read)
        if not made:
            return None
        before = self._known().get(key)
        if before and before != name:
            (self.folder / before).unlink(missing_ok=True)
        self._known()[key] = name
        self.looked[name] = time.monotonic()
        return path

    async def _look(self, key: str, path: Path, written: Callable[[], int | None]) -> None:
        """Its file was changed by another program: made again the next time."""

        def changed() -> bool:
            with contextlib.suppress(OSError):
                now = written()
                return now is not None and now != path.stat().st_mtime_ns
            return False

        if await asyncio.to_thread(changed):
            self._known().pop(key, None)
            path.unlink(missing_ok=True)

    def forget(self, libraries: set[int]) -> None:
        """The covers of libraries that are gone."""
        for path in list(self.folder.iterdir()):
            head = path.name.split("-", 1)[0]
            if head.isdigit() and int(head) in libraries:
                path.unlink(missing_ok=True)
        self.names = None


def _make(path: Path, read: Callable[[], Source | None]) -> bool:
    # Imported here: Pillow is loaded once a cover is made, and strip builds on the lists' module.
    from .strip import square

    try:
        found = read()
        if found is None:
            return False
        data, written = found
        out = io.BytesIO()
        square(data, SIDE).save(out, "JPEG", quality=QUALITY, optimize=True)
        part = path.with_name(f".{path.name}.part")
        part.write_bytes(out.getvalue())
        os.utime(part, ns=(written, written))
        part.replace(path)
    except Exception as error:  # whatever a file holds, it is sent as it is instead
        log.debug("A cover wasn't made small: %s", type(error).__name__)
        return False
    return True


COVERS_KEY = web.AppKey("covers", Covers)
