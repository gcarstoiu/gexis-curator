# SPDX-License-Identifier: GPL-3.0-or-later
"""Workers ask the service for a turn before each request (the wiki's Architecture page,
section 2), so one limit per host holds across every library and job. They also hand
the service what it must keep before they go on, such as a file's undo record before
the file is changed (section 3): the call returns once the service has kept it.

They talk over Python's multiprocessing.connection on a Unix socket, in a folder
only the service's user can open, with a key made fresh at each start: nothing
outside the container, and nothing without the key, can ask.
"""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import logging
import os
import secrets
import shutil
import socket
import struct
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import CancelledError, ThreadPoolExecutor
from multiprocessing.connection import Client, Connection, Listener
from pathlib import Path
from typing import Any

from .limits import AskedToWait, Limiter
from .trouble import UNKEPT, trouble

log = logging.getLogger(__name__)

# The answer that lets a request leave; any other says why it may not.
GO = "go"
# The calls of a worker that are done in a thread, one at a time, by the start of their names.
THREADED = ("undo.",)
# How long what a worker asked for before it ended may take (seconds).
SETTLES = 60.0


def _process(conn: Connection) -> int:
    """The process at the other end of a connection."""
    with socket.socket(fileno=os.dup(conn.fileno())) as other:
        kept = other.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return int(struct.unpack("3i", kept)[0])


class SlotServer:
    """The service's side: hands out turns from the limiter."""

    def __init__(self, limiter: Limiter, loop: asyncio.AbstractEventLoop) -> None:
        self.limiter = limiter
        self.loop = loop
        # Calls workers may make, by name; each runs in the service's event loop, but those named
        # in THREADED, which run in a thread of their own, one after another as they came: two
        # albums with one picture would else write its file at once.
        self.calls: dict[str, Callable[[Any], Any]] = {}
        self.keeper = ThreadPoolExecutor(max_workers=1, thread_name_prefix="undo")
        self.folder = Path(tempfile.mkdtemp(prefix="curator-slots-"))  # mode 0700
        self.address = str(self.folder / "slots")
        self.authkey = secrets.token_bytes(32)
        self.listener = Listener(self.address, family="AF_UNIX", authkey=self.authkey)
        self.closing = False
        # By the process of a worker, how many of its connections may hold a call that isn't done:
        # all that are open, but those that wait for a turn.
        self.open: Counter[int] = Counter()
        self._opening = threading.Lock()
        threading.Thread(target=self._accept, name="slots", daemon=True).start()

    def _accept(self) -> None:
        while not self.closing:
            try:
                conn = self.listener.accept()
            except Exception:
                # Whatever is wrong with one greeting, such as a worker killed in the middle
                # of it: the next worker is answered, or every job would stand still.
                if self.closing:
                    return
                log.warning("A connection to the slot socket failed its handshake")
                time.sleep(0.05)  # one that fails each time doesn't fill the log
                continue
            if self.closing:
                conn.close()
                return
            of = _process(conn)
            self._opened(of, 1)
            threading.Thread(target=self._serve, args=(conn, of), daemon=True).start()

    def _opened(self, of: int, by: int) -> None:
        with self._opening:
            self.open[of] += by
            if not self.open[of]:
                del self.open[of]

    async def settled(self, of: int | None) -> None:
        """Until all that a worker which has ended asked for is done (of: its process). Killed
        just after it asked for a record to be kept, it had what it left half way put back before
        that record was there; which then stood in the way of an Undo for good."""
        until = time.monotonic() + SETTLES
        while of in self.open and not self.closing and time.monotonic() < until:
            await asyncio.sleep(0.01)

    def _serve(self, conn: Connection, of: int) -> None:
        # How long this connection's last request waited for its turn, for the log.
        waited: float | None = None
        # The turn whose request has no answer yet, and its host.
        sent: tuple[str, int] | None = None
        try:
            while True:
                message = conn.recv()
                if message[0] == "slot":
                    _, host, urgent, *rest = message
                    began = time.monotonic()
                    turn = asyncio.run_coroutine_threadsafe(
                        self.limiter.slot(host, urgent=urgent, job=rest[0] if rest else None),
                        self.loop,
                    )
                    self._opened(of, -1)
                    try:
                        token = turn.result()
                    except AskedToWait as error:
                        conn.send(str(error))
                        continue
                    finally:
                        self._opened(of, 1)
                    if sent is not None:  # one asked for and not answered: the worker went on
                        self.loop.call_soon_threadsafe(self.limiter.dropped, *sent)
                    sent = (host, token)
                    waited = time.monotonic() - began
                    conn.send(GO)
                elif message[0] == "answered":
                    _, host, status, wait, *rest = message
                    took = rest[0] if rest else None
                    given = sent[1] if sent is not None and sent[0] == host else None
                    self.loop.call_soon_threadsafe(
                        self.limiter.answered, host, status, wait, took, waited, given
                    )
                    waited, sent = None, None
                    conn.send(GO)
                elif message[0] == "call":
                    _, name, payload = message
                    done = asyncio.run_coroutine_threadsafe(self._call(name, payload), self.loop)
                    conn.send(done.result())
        except EOFError, OSError, RuntimeError, CancelledError:
            pass  # the worker stopped, or the service is stopping
        finally:
            if sent is not None:
                with contextlib.suppress(RuntimeError):
                    self.loop.call_soon_threadsafe(self.limiter.dropped, *sent)
            self._opened(of, -1)
            conn.close()

    async def _call(self, name: str, payload: Any) -> tuple[str, Any]:
        handler = self.calls.get(name)
        if handler is None:
            return ("error", f"no call named {name}")
        try:
            # What is kept for an Undo writes files and waits for the disk, once for each album
            # of a long job: the loop doesn't wait for it.
            if name.startswith(THREADED):
                return ("ok", await self.loop.run_in_executor(self.keeper, handler, payload))
            return ("ok", handler(payload))
        except Exception as error:
            log.exception("A worker's %s call failed", name)
            why = trouble(error)
            return ("error", f"{UNKEPT}{why}" if why else str(error))

    def close(self) -> None:
        self.closing = True
        # Wakes the accepting thread. Without a greeting: that thread may have ended just now,
        # as with a worker stopped in the middle of its own, and none would ever answer.
        with contextlib.suppress(OSError), socket.socket(socket.AF_UNIX) as wake:
            wake.settimeout(1)
            wake.connect(self.address)
        self.listener.close()
        self.keeper.shutdown()  # what is being kept is kept
        shutil.rmtree(self.folder, ignore_errors=True)


class SlotClient:
    """A worker's side. beets runs its searches in threads, so each thread has its own
    connection, and a thread waiting for a turn holds up no other."""

    def __init__(self, address: str, authkey: bytes, urgent: bool = False) -> None:
        self.address = address
        self.authkey = authkey
        # A worker doing what the user waits for (a pick) asks ahead of background work.
        self.urgent = urgent
        self._local = threading.local()
        # Requests per host since the last take(): what a unit asked of each service.
        self._counts: dict[str, int] = {}
        self._counting = threading.Lock()
        # Why a request of the unit may not leave, where one mayn't: what it fails with, as
        # what asked for it says only that a service couldn't be reached.
        self.asked_to_wait = ""
        # The job whose unit this worker is on, which the service tells with it.
        self.job: int | None = None

    def _conn(self) -> Connection:
        conn: Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            conn = Client(self.address, family="AF_UNIX", authkey=self.authkey)
            self._local.conn = conn
        return conn

    def slot(self, host: str, *, urgent: bool | None = None) -> None:
        """Block until a request to this host may leave."""
        conn = self._conn()
        conn.send(("slot", host, self.urgent if urgent is None else urgent, self.job))
        if (answer := conn.recv()) != GO:
            self.asked_to_wait = str(answer)
            raise AskedToWait(self.asked_to_wait)
        with self._counting:
            self._counts[host] = self._counts.get(host, 0) + 1

    def answered(
        self, host: str, status: int, wait: float | None = None, took: float | None = None
    ) -> None:
        """What the host answered (0: nothing), its Retry-After, and how long it took. Returns
        once the service has it: what the unit came to would else be there first, and its album
        fail for a service not known to be down yet."""
        conn = self._conn()
        conn.send(("answered", host, status, wait, took))
        conn.recv()

    @contextlib.contextmanager
    def alone(self, what: str, shared: bool = False) -> Iterator[None]:
        """What one worker does at a time, such as writing whole files into a library: the
        others wait here. shared: what several may do at once, but not while one does it alone.
        Let go of as the worker ends, however it does."""
        with Path(self.address).with_name(f"alone-{what}").open("w") as turn:
            fcntl.flock(turn, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
            yield

    def take(self) -> dict[str, int]:
        """The requests counted per host since the last time, and start again."""
        self.asked_to_wait = ""
        with self._counting:
            counts, self._counts = self._counts, {}
        return counts

    def call(self, name: str, payload: Any) -> Any:
        """Hand the service something to keep; returns its answer once it is kept."""
        conn = self._conn()
        conn.send(("call", name, payload))
        outcome, answer = conn.recv()
        if outcome != "ok":
            raise CallFailed(answer)
        return answer


class CallFailed(Exception):
    """The service couldn't do what a worker asked."""


def in_turn(
    slots: SlotClient | None, what: str, shared: bool = False
) -> contextlib.AbstractContextManager[None]:
    """What one worker does at a time (SlotClient.alone); at once where there is no service."""
    alone = getattr(slots, "alone", None)
    return alone(what, shared) if alone is not None else contextlib.nullcontext()
