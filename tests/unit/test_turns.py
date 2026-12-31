# SPDX-License-Identifier: GPL-3.0-or-later
"""What takes its turn, and what doesn't (decision 0110)."""

import asyncio
import threading
import time
from pathlib import Path

from gexis_curator.db import open_database
from gexis_curator.jobs import _took
from gexis_curator.library import Libraries
from gexis_curator.limits import Limiter
from gexis_curator.slots import SlotClient, SlotServer


async def test_files_are_written_whole_by_one_worker_at_a_time() -> None:
    server = SlotServer(Limiter(), asyncio.get_running_loop())
    inside, most = [0], [0]

    def work(what: str) -> None:
        with SlotClient(server.address, server.authkey).alone(what):
            inside[0] += 1
            most[0] = max(most[0], inside[0])
            time.sleep(0.05)
            inside[0] -= 1

    try:
        for names, at_once in ((["library-1"] * 3, 1), (["library-1", "library-2"], 2)):
            inside[0] = most[0] = 0
            threads = [threading.Thread(target=work, args=(name,)) for name in names]
            for thread in threads:
                thread.start()
            for thread in threads:
                await asyncio.to_thread(thread.join)
            assert most[0] == at_once
    finally:
        server.close()


def _file(name: str, size: int = 1) -> dict[str, object]:
    return {"name": name, "size": size, "mtime_ns": 1, "tags": {"album": "A"}, "read_v": 5}


def test_the_folders_are_gone_through_again_only_when_they_change(tmp_path: Path) -> None:
    """What is in a folder changes with each album an action writes; which there are doesn't."""
    libraries = Libraries(open_database(tmp_path / "curator.db"))
    one = libraries.add(tmp_path, "inplace", None, ["lyrion"])
    for disc in ("A/CD1", "A/CD2"):
        libraries.moved(one, disc, disc, [_file("1.mp3")], None)
    assert libraries.discs(one) == {"A": ["A/CD1", "A/CD2"]}
    shape, stamp = libraries.shapes[one], libraries.stamps[one]
    libraries.moved(one, "A/CD1", "A/CD1", [_file("1.mp3", 2)], None)
    libraries.keep(one, "A/CD2", [_file("1.mp3", 3)])
    assert libraries.shapes[one] == shape and libraries.stamps[one] > stamp
    assert libraries.get(one)["counts"]["bytes"] == 5  # type: ignore[index]
    assert "counts" not in (libraries.found(one) or {"counts": 0})
    # A new folder, one that is gone, one renamed.
    libraries.keep(one, "B", [_file("1.mp3")])
    assert libraries.folders(one) == ["A/CD1", "A/CD2", "B"]
    libraries.moved(one, "A/CD2", "C", [_file("1.mp3")], None)
    assert libraries.folders(one) == ["A/CD1", "B", "C"] and libraries.discs(one) == {}
    libraries.left(one, "B", [])
    assert libraries.folders(one) == ["A/CD1", "C"]
    libraries.moved(one, "C", "C", [], None)
    assert libraries.folders(one) == ["A/CD1"]


def test_the_log_says_where_an_actions_time_went() -> None:
    took = {"small": 336, "read": 7.4, "disk": 17.1, "whole": 0, "whole_time": 0}
    assert _took(took) == (
        "; 336 files changed where they are (7 s reading, 17 s until the disk had them)"
    )
    assert _took({**took, "small": 0, "whole": 14, "whole_time": 61.0}) == (
        "; 14 written whole (61 s)"
    )
    assert _took({}) == ""


async def test_what_is_kept_for_an_undo_is_done_in_a_thread_not_on_the_loop() -> None:
    server = SlotServer(Limiter(), asyncio.get_running_loop())
    server.calls["undo.keep"] = lambda _payload: threading.get_ident()
    server.calls["match.heard"] = lambda _payload: threading.get_ident()
    try:
        here = threading.get_ident()
        kept = await server._call("undo.keep", None)
        other = await server._call("match.heard", None)
        assert kept[0] == other[0] == "ok"
        assert kept[1] != here and other[1] == here
    finally:
        server.close()


async def test_what_two_workers_keep_at_once_is_kept_one_after_the_other() -> None:
    """Two albums with one picture: its file is made once, and whole."""
    server = SlotServer(Limiter(), asyncio.get_running_loop())
    inside, most = [0], [0]

    def keep(payload: int) -> int:
        inside[0] += 1
        most[0] = max(most[0], inside[0])
        time.sleep(0.02)
        inside[0] -= 1
        return payload

    server.calls["undo.keep"] = keep
    try:
        kept = await asyncio.gather(*(server._call("undo.keep", n) for n in range(6)))
        assert kept == [("ok", n) for n in range(6)] and most[0] == 1
    finally:
        server.close()
