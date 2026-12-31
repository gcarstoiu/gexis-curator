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
import logging
import os
import resource
import signal
from collections.abc import Callable, Mapping
from multiprocessing.connection import Connection
from typing import Any

from . import logs, media
from .slots import SlotClient

# How many files a worker may have open: a folder of loose tracks that go to hundreds of artists
# holds a lock for each folder on their way (applying._Around), and many systems allow 1,024.
FILES = 4096
Unit = Callable[[str, Mapping[str, Any], SlotClient], Any]
# In place of a list that came ahead of its unit, a piece at a time (jobs.Worker).
MORE = "\0more"


class _Names(logging.Filter):
    """Gives each record the names of the unit in progress, which the service's log
    blanks (decision 0061): its folder's parts, as albums are named in them."""

    def __init__(self) -> None:
        super().__init__()
        self.names: list[str] = []

    def set(self, subject: str) -> None:
        parts = [p for p in subject.split("/") if p]
        self.names = [subject, *parts, *(q for p in parts for q in p.split(" - "))]

    def filter(self, record: logging.LogRecord) -> bool:
        record.names = [*getattr(record, "names", []), *self.names]
        return True


def _load(path: str) -> Unit:
    module, _, name = path.partition(":")
    function: Unit = getattr(importlib.import_module(module), name)
    return function


def _more_files() -> None:
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    most = FILES if hard == resource.RLIM_INFINITY else min(FILES, hard)
    if soft != resource.RLIM_INFINITY and soft < most:
        resource.setrlimit(resource.RLIMIT_NOFILE, (most, hard))


def main(
    kinds: Mapping[str, str],
    units: Connection,
    address: str,
    authkey: bytes,
    urgent: bool = False,
    nice: int = 0,
    log_queue: Any = None,
    debug: bool = False,
) -> None:
    # Its records go to the service's log, cleaned there; never to the output raw.
    logs.in_worker(log_queue, debug)
    names = _Names()
    for handler in logging.getLogger().handlers:
        handler.addFilter(names)
    # `kill -USR1 <worker>` prints every thread's stack to the service's log, for diagnosis.
    faulthandler.register(signal.SIGUSR1, all_threads=True)
    # The service lets go of a file that has been read for long when its job is paused or cancelled.
    signal.signal(signal.SIGUSR2, media.give_up)
    _more_files()
    if nice > 0:
        # Lowest priority, for the sound analysis (0047); a process can't raise it again.
        os.nice(nice)
    slots = SlotClient(address, authkey, urgent)
    loaded: dict[str, Unit] = {}
    ahead: dict[str, list[Any]] = {}
    while True:
        try:
            message = units.recv()
        except EOFError:
            return  # the service stopped
        if message[0] == "stop":
            return
        if message[0] == "more":
            ahead.setdefault(message[1], []).extend(message[2])
            continue
        _, kind, subject, params = message
        params = {k: ahead.pop(k, []) if v == MORE else v for k, v in params.items()}
        slots.job = params.pop("_job", None)
        names.set(str(subject))
        slots.take()
        try:
            if kind not in loaded:
                loaded[kind] = _load(kinds[kind])
            result = loaded[kind](subject, params, slots)
        except Exception as error:  # any failure fails only this unit
            why = slots.asked_to_wait or f"{type(error).__name__}: {error}"
            units.send(("failed", why, slots.take()))
        else:
            if slots.asked_to_wait and isinstance(result, dict) and result.get("code") == "service":
                result["reason"] = slots.asked_to_wait
            # With what the unit asked of each outside service, for the job's progress.
            units.send(("done", result, slots.take()))
