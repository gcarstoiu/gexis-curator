# SPDX-License-Identifier: GPL-3.0-or-later
"""Covers put back by Undo could be read by the curator's own user alone, so that players which
run as another didn't show them (review of release candidate 31). Those put back before that
was put right are looked for once, as the service first starts with this, and get the rights
of their album's music, as every cover does."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import stat
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from functools import partial
from pathlib import Path
from typing import Any

from aiohttp import web

from . import writing
from .alone import aalone
from .applying import COVER_NAMES
from .away import away
from .library import SERVICE_KEY, Libraries
from .settings import Settings

log = logging.getLogger(__name__)
# The libraries still to be looked through; not there before the first start with this.
KEY = "covers.rights"


def _put_right(cover: Path, music: Path | None) -> bool:
    """One cover, if it is as Undo left them: the curator's own, for no one else, beside music
    others may read."""
    with contextlib.suppress(OSError):
        there = cover.lstat()
        if not stat.S_ISREG(there.st_mode) or stat.S_IMODE(there.st_mode) != 0o600:
            return False
        beside = (music or cover.parent).stat()
        if there.st_uid == os.geteuid() and beside.st_mode & 0o044:
            writing.like_its_neighbours(cover, music)
            return True
    return False


def looked_through(root: Path, albums: Iterable[tuple[str, str | None, str | None]]) -> int | None:
    """How many covers were put right; None where the library's folder isn't there now. albums:
    each folder, its cover file, or None for any, and one of its music files, if it has any."""
    if away(root, had=True):
        return None
    done = 0
    for folder, cover, music in albums:
        for name in [cover] if cover else sorted(COVER_NAMES):
            done += _put_right(root / folder / name, root / folder / music if music else None)
    return done


def _albums(libraries: Libraries, library: int) -> list[tuple[str, str | None, str | None]]:
    rows = libraries.conn.execute(
        "SELECT folder, cover, (SELECT MIN(name) FROM files WHERE files.library_id ="
        " folders.library_id AND files.folder = folders.folder) FROM folders WHERE library_id = ?",
        (library,),
    ).fetchall()
    found = [(str(f), str(c), m) for f, c, m in rows if str(c).lower() in COVER_NAMES]
    # An album of disc folders has its cover in the folder they are in, which isn't listed.
    return [*found, *((folder, None, None) for folder in libraries.discs(library))]


async def _once(app: web.Application) -> None:
    libraries, settings = app[SERVICE_KEY].libraries, Settings(app[SERVICE_KEY].libraries.conn)
    known = {int(one["id"]): one for one in libraries.all(counts=False)}
    left = settings.get(KEY)
    if left is None:
        # The originals of a clean copy are never written to, so none was put back there.
        left = [number for number, one in known.items() if one["mode"] != "copy"]
        settings.put(KEY, left)
    for number in list(left):
        if number in known:
            # One library that can't be looked at stays on the list for the next start.
            done = await aalone(
                partial(_looked_in, libraries, known[number], number),
                lambda _: None,
                log,
                "Covers put back by Undo couldn't be looked at",
                number,
            )
            if done is None:
                continue  # its disk isn't there, or it failed: at the next start
            if done:
                log.info("%d covers put back by Undo can be read by others again", done)
        left.remove(number)
        settings.put(KEY, left)


async def _looked_in(libraries: Libraries, library: Mapping[str, Any], number: int) -> int | None:
    """What one library's covers came to: how many were made readable, or None."""
    root = Path(str(library["folder"]))
    albums = await asyncio.to_thread(_albums, libraries, number)
    return await asyncio.to_thread(looked_through, root, albums)


def lifecycle() -> Callable[[web.Application], AsyncIterator[None]]:
    async def run(app: web.Application) -> AsyncIterator[None]:
        async def look() -> None:
            try:
                await _once(app)
            except Exception:
                log.exception("Looking for covers only the curator can read failed")

        task = asyncio.create_task(look())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    return run
