# SPDX-License-Identifier: GPL-3.0-or-later
"""Workers ask the service for a turn before each request (docs/ARCHITECTURE.md,
section 2), so one limit per host holds across every library and job.

They talk over Python's multiprocessing.connection on a Unix socket, in a folder
only the service's user can open, with a key made fresh at each start: nothing
outside the container, and nothing without the key, can ask.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
import shutil
import tempfile
import threading
from multiprocessing.connection import Client, Connection, Listener
from pathlib import Path

from .limits import Limiter

log = logging.getLogger(__name__)


class SlotServer:
    """The service's side: hands out turns from the limiter."""

    def __init__(self, limiter: Limiter, loop: asyncio.AbstractEventLoop) -> None:
        self.limiter = limiter
        self.loop = loop
        self.folder = Path(tempfile.mkdtemp(prefix="curator-slots-"))  # mode 0700
        self.address = str(self.folder / "slots")
        self.authkey = secrets.token_bytes(32)
        self.listener = Listener(self.address, family="AF_UNIX", authkey=self.authkey)
        self.closing = False
        threading.Thread(target=self._accept, name="slots", daemon=True).start()

    def _accept(self) -> None:
        while not self.closing:
            try:
                conn = self.listener.accept()
            except OSError:
                if self.closing:
                    return
                log.warning("A connection to the slot socket failed its handshake")
                continue
            if self.closing:
                conn.close()
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: Connection) -> None:
        try:
            while True:
                message = conn.recv()
                if message[0] == "slot":
                    _, host, urgent = message
                    turn = asyncio.run_coroutine_threadsafe(
                        self.limiter.slot(host, urgent=urgent), self.loop
                    )
                    turn.result()
                    conn.send("go")
                elif message[0] == "answered":
                    _, host, status, wait = message
                    self.loop.call_soon_threadsafe(self.limiter.answered, host, status, wait)
        except EOFError, OSError, RuntimeError:
            pass  # the worker stopped, or the service is stopping
        finally:
            conn.close()

    def close(self) -> None:
        self.closing = True
        with contextlib.suppress(OSError):  # wake the accepting thread
            Client(self.address, family="AF_UNIX", authkey=self.authkey).close()
        self.listener.close()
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

    def _conn(self) -> Connection:
        conn: Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            conn = Client(self.address, family="AF_UNIX", authkey=self.authkey)
            self._local.conn = conn
        return conn

    def slot(self, host: str, *, urgent: bool | None = None) -> None:
        """Block until a request to this host may leave."""
        conn = self._conn()
        conn.send(("slot", host, self.urgent if urgent is None else urgent))
        conn.recv()

    def answered(self, host: str, status: int, wait: float | None = None) -> None:
        self._conn().send(("answered", host, status, wait))
