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
from collections.abc import Callable, Coroutine
from functools import partial
from pathlib import Path
from typing import Any

from aiohttp import web

from .alone import aalone

log = logging.getLogger(__name__)

# Twice the width a cover has in the list, for screens that show two points for each.
SIDE = 360
QUALITY = 82
# How often a kept one is compared with what it was made from (seconds).
LOOK = 600.0
# How many are made at once: each decodes a whole picture. And of those no one waits for,
# made ahead as an album is read or written.
AT_ONCE = 6
AHEAD = 2
# What is younger isn't cleared away: it may be of an album just come in (seconds).
YOUNG = 24 * 3600.0
# How long a list waits for a new one where it can show the album's last (seconds).
SOON = 0.5

# What a small cover is made from: its bytes, and when the file they are in was written.
Source = tuple[bytes, int]


# A part of every small cover's version. Raised, each is made once more as a list asks for it,
# the one there shown meanwhile: up to 1, photos taken upright lay on their side.
MADE = "2"


def _hash(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "surrogateescape"), digest_size=12).hexdigest()


class Covers:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(mode=0o700, exist_ok=True)
        self.making = asyncio.Semaphore(AT_ONCE)
        # Those being made now, by name: asked for again meanwhile, they are made once.
        self.coming: dict[str, asyncio.Task[bool]] = {}
        # Those to be made that no one waits for, by name: for which album, and from what.
        self.later: dict[str, tuple[str, Callable[[], Source | None]]] = {}
        self.at_it = 0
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

    def _kept(self, key: str) -> Path | None:
        name = self._known().get(key)
        path = self.folder / name if name else None
        return path if path is not None and path.is_file() else None

    async def small(
        self,
        library: int,
        album: str,
        version: str,
        written: Callable[[], int | None],
        read: Callable[[], Source | None],
    ) -> tuple[Path | None, bool]:
        """The album's small cover, made if there is none for this version of it; none when
        its picture can't be made small. written: when its file was, read: its bytes too.
        And whether it is this version's: where its disk is busy, a list shows the last one it
        had while the new one is made. Made anew after each change of an album's state, and
        waited for, covers stayed blank just as an action went through the albums (rc.30
        findings)."""
        key = f"{library}-{_hash(album)}"
        name = f"{key}-{_hash(MADE + version)}.jpg"
        last = self._kept(key)
        if last is not None and last.name == name:
            if time.monotonic() - self.looked.get(name, -LOOK) >= LOOK:
                self.looked[name] = time.monotonic()
                self._behind(self._look(last, written, read))
            return last, True
        busy = len(self.coming) >= AT_ONCE
        self.later.pop(name, None)
        made = self._come(key, name, read)
        if last is not None:
            if not busy:
                await asyncio.wait({made}, timeout=SOON)
            if not made.done():
                return last, False
        return (self.folder / name if await asyncio.shield(made) else None), True

    def ahead(
        self,
        library: int,
        album: str,
        version: str,
        written: Callable[[], int | None],
        read: Callable[[], Source | None],
    ) -> None:
        """An album's small cover made before a list asks for it: as its files were just read
        or written, the disk has them at hand."""
        with contextlib.suppress(RuntimeError):
            asyncio.get_running_loop()
            self._ahead(library, album, version, written, read)

    def _ahead(
        self,
        library: int,
        album: str,
        version: str,
        written: Callable[[], int | None],
        read: Callable[[], Source | None],
    ) -> None:
        key = f"{library}-{_hash(album)}"
        name = f"{key}-{_hash(MADE + version)}.jpg"
        if self._known().get(key) == name:
            # The same by its name, and maybe not by what is in it.
            self.looked[name] = time.monotonic()
            self._behind(self._look(self.folder / name, written, read))
            return
        self.later[name] = (key, read)
        if self.at_it < AHEAD:
            self.at_it += 1
            self._behind(self._all_later())

    async def _all_later(self) -> None:
        try:
            while self.later:
                name = next(iter(self.later))
                key, read = self.later.pop(name)
                # One cover that can't be made leaves the others to be made.
                await aalone(
                    partial(self._come, key, name, read),
                    lambda _: False,
                    log,
                    "A cover couldn't be made",
                )
        finally:
            self.at_it -= 1

    def _behind(self, what: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(what)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def _come(self, key: str, name: str, read: Callable[[], Source | None]) -> asyncio.Task[bool]:
        """One being made, or about to be."""
        task = self.coming.get(name)
        if task is None:
            task = self.coming[name] = asyncio.create_task(self._made(key, name, read))
            task.add_done_callback(lambda _done: self.coming.pop(name, None))
        return task

    async def _made(self, key: str, name: str, read: Callable[[], Source | None]) -> bool:
        async with self.making:
            if not await asyncio.to_thread(_make, self.folder / name, read):
                return False
        before = self._known().get(key)
        if before and before != name:
            (self.folder / before).unlink(missing_ok=True)
        self._known()[key] = name
        self.looked[name] = time.monotonic()
        return True

    async def _look(
        self, path: Path, written: Callable[[], int | None], read: Callable[[], Source | None]
    ) -> None:
        """Its file was changed by another program, or its tags were: made again, in place of
        the one there."""

        def changed() -> bool:
            with contextlib.suppress(OSError):
                now = written()
                return now is not None and now != path.stat().st_mtime_ns
            return False

        if await asyncio.to_thread(changed):
            async with self.making:
                await asyncio.to_thread(_make, path, read)

    async def stop(self) -> None:
        """With the service: what is being made is made another time."""
        self.later.clear()
        tasks = [*self.tasks, *self.coming.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def prune(self, used: set[tuple[int, str]]) -> int:
        """The covers of albums that are gone or have another folder by now, each a day old at
        least; how many went. used: every album there is, by its library and folder."""
        keys = {f"{library}-{_hash(album)}" for library, album in used}
        known = self._known()
        for key in [k for k in known if k not in keys]:
            del known[key]
        names, before = set(known.values()), time.time() - YOUNG

        def cleared() -> int:
            # Their own time is their picture's: when they were made is the other one.
            gone = [
                p
                for p in self.folder.iterdir()
                if p.name not in names and p.stat().st_ctime < before
            ]
            for path in gone:
                path.unlink(missing_ok=True)
            return len(gone)

        return await asyncio.to_thread(cleared)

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
