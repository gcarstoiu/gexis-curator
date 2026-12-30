# SPDX-License-Identifier: GPL-3.0-or-later
"""What the curator keeps beside the music, put in order as it starts and once a day (the
review of release candidate 31): artists' pictures replaced by others, and the small covers of
folders that are gone, go from its data folder; and files it wrote into an album before a
rename are known as its own again. Nothing in a library's folder is written or removed, and
no picture of the user's own that the curator keeps for Put back is."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path

from aiohttp import web

from .artists import (
    ARTISTS_KEY,
    ArtistService,
    _same,
    album_artists,
    let_go_of_refreshes,
    small_key,
)
from .covers import COVERS_KEY
from .fresh import FRESH_KEY

log = logging.getLogger(__name__)

# How soon after the start, and how often (seconds).
SOON = 60.0
DAILY = 24 * 3600.0
# What is younger is left: a picture just chosen may be still to be written.
YOUNG = 24 * 3600.0
# How long the service, as it stops, waits for what this is at (seconds): a share that doesn't
# answer holds its thread for minutes.
PATIENT = 2.0
# Those of the user's own that gave way to one of them (artists.keep_own) aren't among these:
# each may be the only one there is, whatever is recorded of it. Put back alone lets one go.
_KEPT = re.compile(r"[0-9a-f]{64}\.jpg")


def pictures(service: ArtistService) -> int:
    """Artists' pictures no artist has any more, of any library; how many went."""
    if not service.staging.is_dir():
        return 0
    before = time.time() - YOUNG
    old = [
        path
        for path in service.staging.iterdir()
        if _KEPT.fullmatch(path.name) and path.stat().st_ctime < before
    ]
    # Read after the folder: one chosen in between is young again (artists.keep_picture).
    used = {
        name
        for (detail,) in service.artists.conn.execute("SELECT detail FROM artists")
        for name in _KEPT.findall(str(detail))
    }
    gone = [p for p in old if p.name not in used and p.stat().st_ctime < before]
    for path in gone:
        path.unlink(missing_ok=True)
    return len(gone)


Found = tuple[int, str, dict[str, str], str]


def renamed(service: ArtistService) -> list[Found]:
    """The files written into albums for the artist shown with them that are no longer where
    they were written, and are, byte for byte, in another folder of the same release: as before
    a rename took its record along. The library, the release, the file as recorded, and where
    it is now."""
    out: list[Found] = []
    for library in service.libraries.all(counts=False):
        number, root = int(library["id"]), Path(library["folder"])
        rows = {r: a["written"] for r, a in service.artists.albums(number).items() if a["written"]}
        if not rows:
            continue
        folders: dict[str, list[str]] = {}
        for album in service.credited(number):
            folders.setdefault(album["release"], []).append(album["folder"])
        for release, written in rows.items():
            taken = {(w.get("folder"), w["name"]) for w in written}
            now = folders.get(release, [])
            for w in written:
                # The disk is asked only where the album is no longer there: it may sleep.
                was = str(w.get("folder"))
                if was in now or (root / was / w["name"]).exists():
                    continue
                for folder in now:
                    if (folder, w["name"]) not in taken and _same(
                        root / folder / w["name"], w["sha256"]
                    ):
                        out.append((number, release, w, folder))
                        taken.add((folder, w["name"]))
                        break
    return out


async def once(app: web.Application) -> None:
    service, covers = app[ARTISTS_KEY], app[COVERS_KEY]
    for library, release, file, folder in await asyncio.to_thread(renamed, service):
        service.artists.found_again(library, release, file, folder)
    let_go_of_refreshes(service)
    went = await asyncio.to_thread(pictures, service)

    def there() -> set[tuple[int, str]]:
        out: set[tuple[int, str]] = set()
        for number in (int(lib["id"]) for lib in service.libraries.all(counts=False)):
            out |= {(number, folder) for folder in service.libraries.folders(number)}
            for mbid, artist in album_artists(service.credited(number)).items():
                out |= {(number, small_key(of)) for of in (mbid, artist["folder"]) if of}
        return out

    small = await covers.prune(await asyncio.to_thread(there))
    await asyncio.to_thread(app[FRESH_KEY].tidy)
    if went or small:
        log.info("%d replaced artist pictures and %d former small covers cleared", went, small)


def daily(soon: float = SOON) -> Callable[[web.Application], AsyncIterator[None]]:
    async def run(app: web.Application) -> AsyncIterator[None]:
        stopping = asyncio.Event()

        async def loop() -> None:
            wait = soon
            while True:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stopping.wait(), wait)
                    return
                try:
                    await once(app)
                except Exception:  # what is left over goes another day
                    log.exception("What is no longer used couldn't be cleared")
                wait = DAILY

        task = asyncio.create_task(loop())
        yield
        stopping.set()
        await asyncio.wait({task}, timeout=PATIENT)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    return run
