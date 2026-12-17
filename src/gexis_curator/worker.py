# SPDX-License-Identifier: GPL-3.0-or-later
"""A library's worker process (the wiki's Architecture page, section 1).

The service starts one per library with work to do. It runs one unit (one
album) at a time and returns the result as data; it never writes to a
user's file, and asks the service for a turn before each outside request.
A job's kind names the function that does one unit, as 'module:function';
it is called with the unit's subject, the job's parameters and the slot
client.
"""

from __future__ import annotations

import faulthandler
import importlib
import os
import signal
from collections.abc import Callable, Mapping
from multiprocessing.connection import Connection
from typing import Any

from .slots import SlotClient

Unit = Callable[[str, Mapping[str, Any], SlotClient], Any]


def _load(path: str) -> Unit:
    module, _, name = path.partition(":")
    function: Unit = getattr(importlib.import_module(module), name)
    return function


def main(
    kinds: Mapping[str, str],
    units: Connection,
    address: str,
    authkey: bytes,
    urgent: bool = False,
    nice: int = 0,
) -> None:
    # `kill -USR1 <worker>` prints every thread's stack to the service's log, for diagnosis.
    faulthandler.register(signal.SIGUSR1, all_threads=True)
    if nice > 0:
        # Lowest priority, for the sound analysis (0047); a process can't raise it again.
        os.nice(nice)
    slots = SlotClient(address, authkey, urgent)
    loaded: dict[str, Unit] = {}
    while True:
        try:
            message = units.recv()
        except EOFError:
            return  # the service stopped
        if message[0] == "stop":
            return
        _, kind, subject, params = message
        slots.take()
        try:
            if kind not in loaded:
                loaded[kind] = _load(kinds[kind])
            result = loaded[kind](subject, params, slots)
        except Exception as error:  # any failure fails only this unit
            units.send(("failed", f"{type(error).__name__}: {error}", slots.take()))
        else:
            # With what the unit asked of each outside service, for the job's progress.
            units.send(("done", result, slots.take()))
