# SPDX-License-Identifier: GPL-3.0-or-later
"""The last Folder worked out for a proposal is kept (LooseBook.folder). It must be renewed at
once when anything it is made of changes: what was found, what was said, the jobs asked, the
library's files and what the library its music goes to has, the damage marks, the limits."""

import json
import shutil
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from loose_for_tests import SILENCE, ClientMaker, begun, idle
from mediafile import MediaFile

from gexis_curator.apply import APPLY_KEY
from gexis_curator.damage import DAMAGE_KEY
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.loose import Limits
from gexis_curator.loose_rows import Folder, LooseBook


class Reader:
    """The folder as the book gives it, and as it is worked out with nothing kept."""

    def __init__(self, away: Any, number: int) -> None:
        self.book: LooseBook = away.client.app[APPLY_KEY].book
        self.store = away.client.app[APPLY_KEY].proposals
        self.number = number

    def kept(self) -> Folder:
        found = self.store.get(self.number)
        assert found is not None
        of = self.book.folder(found, fresh=True)
        assert of is not None
        return of

    def anew(self) -> Folder:
        kept = dict(self.book._folders)
        self.book._folders.clear()
        try:
            return self.kept()
        finally:
            self.book._folders.update(kept)

    def same(self) -> bool:
        return repr(self.kept()) == repr(self.anew())


async def reader(aiohttp_client: ClientMaker, tmp_path: Path) -> tuple[Any, Reader]:
    away = await begun(aiohttp_client, tmp_path)
    number = (await away.row())["proposal"]
    seen = Reader(away, number)
    seen.kept()
    return away, seen


async def test_asked_twice_it_is_worked_out_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    _, seen = await reader(aiohttp_client, tmp_path)
    first = seen.kept()
    assert seen.kept().piles is first.piles and seen.same()


async def test_what_was_found_renews_it(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    _, seen = await reader(aiohttp_client, tmp_path)
    before = repr(seen.kept())
    each = seen.store.found(seen.number) or {}
    each["files"]["4.mp3"] |= {"recordings": ["recording-0"], "own": "Whole", "said": True}
    for release in each["albums"]["Whole"]["releases"].values():
        release["files"].append("4.mp3")
    seen.store.keep_found(seen.number, each)
    assert seen.same() and repr(seen.kept()) != before


async def test_what_is_said_renews_it(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    away, seen = await reader(aiohttp_client, tmp_path)
    before = repr(seen.kept())
    await away.ask("/say", files=["5.mp3"], **{"as": "left"})
    assert seen.same() and repr(seen.kept()) != before


async def test_the_state_and_the_jobs_asked_renew_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away, seen = await reader(aiohttp_client, tmp_path)
    before = repr(seen.kept())
    await away.ask(songs=["3.mp3"])
    assert seen.same() and repr(seen.kept()) != before
    # The job that was asked has ended: its file isn't on its way any more.
    found = seen.store.get(seen.number)
    assert found is not None
    detail = {**found["detail"], "asked": {"999": ["4.mp3"]}}
    seen.store.set_state(seen.number, found["state"], detail)
    assert seen.same() and "4.mp3" not in seen.kept().asked  # no such job is alive


async def test_the_files_of_the_folder_renew_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away, seen = await reader(aiohttp_client, tmp_path)
    before = seen.kept().sound["4.mp3"]
    libraries = away.client.app[APPLY_KEY].libraries
    libraries.conn.execute(
        "UPDATE files SET length = 1.5, extra = ? WHERE library_id = ? AND name = '4.mp3'",
        (json.dumps({"samplerate": 96000, "bitdepth": 24}), away.source),
    )
    libraries.touched(away.source, shape=False)
    assert seen.same() and seen.kept().sound["4.mp3"] != before


async def test_the_songs_the_library_has_renew_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away, seen = await reader(aiohttp_client, tmp_path)
    before = repr(seen.kept())
    for n in (3, 4):
        path = away.new / "Mix" / f"{n}.mp3"
        path.parent.mkdir(exist_ok=True)
        shutil.copyfile(SILENCE, path)
        media = MediaFile(str(path))
        media.title, media.album = f"Song {n}", "Mix"
        media.mb_trackid, media.mb_albumid = f"recording-{n}", "mix"
        media.mb_releasegroupid = "mixes"
        media.save()
    await away.client.post(f"/api/libraries/{away.home}/scan", json={})
    await idle(away.client)
    assert seen.same() and repr(seen.kept()) != before


async def test_the_damage_marks_renew_it(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    away, seen = await reader(aiohttp_client, tmp_path)
    assert seen.kept().aside == []
    libraries, damage = away.client.app[APPLY_KEY].libraries, away.client.app[DAMAGE_KEY]
    damage.choose_level(away.source, 2, "tracks")
    wrong = json.dumps({"kind": "damaged", "grade": 2, "why": "x"})
    libraries.conn.execute(
        "UPDATE files SET wrong = ?, played = '2026-12-29' WHERE library_id = ? AND name = '4.mp3'",
        (wrong, away.source),
    )
    libraries.touched(away.source, shape=False)
    assert seen.same() and seen.kept().aside == ["4.mp3"]
    # The user's choice changes the marks only, not the library's files.
    choice = {"folder": "Many", "name": "4.mp3", "aside": False}
    chosen = await away.client.post(f"/api/libraries/{away.source}/damage/choices", json=choice)
    assert chosen.status == 200
    assert seen.same() and seen.kept().aside == []


async def test_the_limits_renew_it(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    _, seen = await reader(aiohttp_client, tmp_path)
    book, was = seen.book, seen.book.limits
    seen_by = {repr(seen.kept().piles)}
    try:
        for limits in (Limits(1, 0.1, 1), Limits(50, 0.9, 100), Limits(1, 0.1, 100)):
            book.limits = lambda library, limits=limits: limits  # type: ignore[misc]
            assert seen.same()
            seen_by.add(repr(seen.kept().piles))
    finally:
        book.limits = was
    assert len(seen_by) > 1  # the limits do show in the rows


async def test_a_pass_over_many_folders_reads_the_library_once(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, seen = await reader(aiohttp_client, tmp_path)
    book = seen.book
    library = away.client.app[APPLY_KEY].libraries.found(away.source)
    assert library is not None
    reads: list[bool] = []
    real = book._there

    def counting(library: Any, fresh: bool) -> Any:
        reads.append(fresh)
        return real(library, fresh)

    monkeypatch.setattr(book, "_there", counting)
    monkeypatch.setattr(book, "stale", lambda library, home=None: [seen.number] * 5)
    book.keep_up(library)
    assert reads == [True]


async def test_a_large_library_isnt_read_again_while_an_undo_runs_either(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away, seen = await reader(aiohttp_client, tmp_path)
    book = seen.book
    library = away.client.app[APPLY_KEY].libraries.found(away.source)
    assert library is not None
    kept = book._there(library, True)
    long_ago = replace(kept, at=time.monotonic(), took=1.0)
    conn = book.libraries.conn
    for kind, soon in (("scan", False), ("apply", True), ("undo", True)):
        conn.execute("DELETE FROM jobs")
        conn.execute(
            "INSERT INTO jobs (library, kind, state, params, created) VALUES"
            " ('1', ?, 'running', '{}', '2026-01-01')",
            (kind,),
        )
        assert book._soon(long_ago, time.monotonic()) is soon, kind


async def test_what_identifying_found_is_kept_without_waiting_for_the_disk(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """A folder identified is identified again if a power cut loses it: its result, its unit and
    its requests are kept relaxed (db.relaxed); what a job writes of the files is not."""
    away, _ = await reader(aiohttp_client, tmp_path)
    scheduler = away.client.app[SCHEDULER_KEY]
    conn = scheduler.jobs.conn
    waits: dict[str, int] = {}
    for kind in ("match", "scan", "apply", "undo", "pick"):
        with scheduler._lasting({"kind": kind}):
            waits[kind] = int(conn.execute("PRAGMA synchronous").fetchone()[0])
    assert waits == {"match": 1, "scan": 1, "apply": 2, "undo": 2, "pick": 2}
    assert int(conn.execute("PRAGMA synchronous").fetchone()[0]) == 2
