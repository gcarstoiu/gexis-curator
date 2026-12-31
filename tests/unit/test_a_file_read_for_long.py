# SPDX-License-Identifier: GPL-3.0-or-later
"""Pause and Cancel end a file that a worker has been reading for long, at once, and nothing else."""

import asyncio
import time

from gexis_curator.jobs import Worker
from gexis_curator.limits import Limiter
from gexis_curator.slots import SlotServer

KINDS = {"quick": "stuck_unit:quick", "stuck": "stuck_unit:stuck"}


async def test_a_job_paused_lets_go_of_the_file_and_the_worker_goes_on() -> None:
    server = SlotServer(Limiter(), asyncio.get_running_loop())
    worker = Worker(KINDS, server)
    try:
        worker.give_up()  # before it has answered once: nothing is sent to it
        assert (await worker.run("quick", "", {}))[0] == "done"
        task = asyncio.create_task(worker.run("stuck", "", {}))
        await asyncio.sleep(1.5)
        began = time.monotonic()
        worker.give_up()
        outcome, result, _ = await asyncio.wait_for(task, 10)
        assert outcome == "done" and "paused or cancelled" in result["let_go"]
        assert time.monotonic() - began < 3
        assert (await worker.run("quick", "", {}))[0] == "done"  # the same worker
    finally:
        await asyncio.to_thread(worker.stop)
        server.close()
