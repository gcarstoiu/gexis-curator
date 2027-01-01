# SPDX-License-Identifier: GPL-3.0-or-later
"""What a worker asked to be kept just before it was killed is there before its album is taken
up again."""

import asyncio
import sys
import time
from typing import Any

from gexis_curator.limits import Limiter
from gexis_curator.slots import SlotServer

ASKS = """
import sys, time
from multiprocessing.connection import Client
conn = Client(sys.argv[1], family="AF_UNIX", authkey=bytes.fromhex(sys.argv[2]))
conn.send(eval(sys.argv[3]))
print("asked", flush=True)
time.sleep(60)
"""


async def asked(server: SlotServer, message: tuple[Any, ...]) -> asyncio.subprocess.Process:
    """A worker that sent this, and waits for its answer."""
    given = (server.address, server.authkey.hex(), repr(message))
    worker = await asyncio.create_subprocess_exec(
        sys.executable, "-c", ASKS, *given, stdout=asyncio.subprocess.PIPE
    )
    assert worker.stdout is not None
    assert await worker.stdout.readline() == b"asked\n"
    return worker


async def test_what_a_killed_worker_asked_for_is_waited_for() -> None:
    """Its record was kept after what it left half way had been put back, and stood in the way
    of the album's Undo for good: it looked written to since."""
    server = SlotServer(Limiter(), asyncio.get_running_loop())
    kept: list[str] = []

    def keep(record: str) -> int:
        time.sleep(0.4)
        kept.append(record)
        return 1

    server.calls["undo.keep"] = keep
    try:
        worker = await asked(server, ("call", "undo.keep", "a record"))
        worker.kill()
        await worker.wait()
        assert kept == []
        await server.settled(worker.pid)
        assert kept == ["a record"]
        began = time.monotonic()
        await server.settled(worker.pid)  # nothing of it is left: at once
        await server.settled(None)
        assert time.monotonic() - began < 0.2 and not server.open
    finally:
        server.close()


async def test_a_turn_a_killed_worker_waits_for_is_not(monkeypatch: Any) -> None:
    """A service asked slowly, or not at all for a while, holds up no album for that."""
    limiter = Limiter()
    server = SlotServer(limiter, asyncio.get_running_loop())
    free = asyncio.Event()

    async def slot(*_: Any, **__: Any) -> int:
        await free.wait()
        return 1

    monkeypatch.setattr(limiter, "slot", slot)
    try:
        worker = await asked(server, ("slot", "musicbrainz.org", False))
        while server.open:
            await asyncio.sleep(0.01)
        worker.kill()
        await worker.wait()
        began = time.monotonic()
        await server.settled(worker.pid)
        assert time.monotonic() - began < 0.2
    finally:
        free.set()
        server.close()
