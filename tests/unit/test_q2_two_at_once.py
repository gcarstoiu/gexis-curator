# SPDX-License-Identifier: GPL-3.0-or-later
"""Q2: two threads at one thing: what undo holds asked for while a tidying removes it, and what
a refresh came to asked for by two pages while the refresh goes on."""

import hashlib
import threading
import time
from pathlib import Path
from typing import Any

from gexis_curator import fresh
from gexis_curator.db import open_database
from gexis_curator.undo import UndoStore


def test_what_undo_holds_while_it_is_tidied(tmp_path: Path) -> None:
    """GET /api/undo, which Settings and Home ask for again as a job ends, just as apply.tidied
    has the images of what was put back removed in a thread."""
    store = UndoStore(open_database(tmp_path / "curator.db"), tmp_path / "images")
    errors: list[str] = []
    for _ in range(20):
        for n in range(400):
            data = f"{n}".encode()
            (tmp_path / "images" / hashlib.sha256(data).hexdigest()).write_bytes(data)
        tidying = threading.Thread(target=store.prune)
        tidying.start()
        while tidying.is_alive():
            try:
                store.space()
            except Exception as error:
                errors.append(type(error).__name__)
        tidying.join()
    assert not errors, f"{len(errors)} times {errors[0]}"


def test_a_refresh_shown_on_two_pages(tmp_path: Path) -> None:
    """GET …/refresh/{group} reads in a thread (every two seconds, for each page open), all by
    one connection."""
    store = fresh.Store(tmp_path / "refresh")
    said = {"changes": [], "kept": [], "same": {"cover": 1}}
    for job in (1, 2):
        for n in range(20):
            store.note(job, f"Album {job}-{n:04}", said)
    errors: list[str] = []
    until = time.monotonic() + 6

    def page(job: int) -> None:
        while time.monotonic() < until and not errors:
            try:
                found: dict[str, Any] = store.of(job)
            except Exception as error:
                errors.append(f"{type(error).__name__}: {error}")
                return
            if len(found) != 20 or any(not s.startswith(f"Album {job}-") for s in found):
                others = sum(not s.startswith(f"Album {job}-") for s in found)
                errors.append(f"job {job}: {len(found)} albums, {others} of the other job")
                return

    pages = [threading.Thread(target=page, args=(1 + n % 2,)) for n in range(4)]
    for each in pages:
        each.start()
    for each in pages:
        each.join()
    assert not errors, errors[0]
