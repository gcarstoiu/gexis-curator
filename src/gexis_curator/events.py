# SPDX-License-Identifier: GPL-3.0-or-later
"""What changed, told to the screens the moment it does (rc.13 findings: the menu learnt of
jobs and of what waits in the preview only when it next asked, up to 20 seconds later).

The stores tell the broadcaster what changed: a job, a library's proposals or artists, a
health report, the libraries. It gathers what comes within a quarter of a second and sends
each kind once to every open stream, `GET /api/events` (server-sent events), so a running
job's units make a few events a second at most. An event carries a kind and a library's
number, never a name or a path. The screens still poll, more slowly, should the stream drop.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Callable

from aiohttp import web

# What comes within this many seconds goes as one event of each kind.
GATHER = 0.25
# A comment this often keeps proxies and the browser from closing a quiet stream.
KEEPALIVE = 20.0
# A stream that has stopped reading drops what it hasn't read past this many events.
WAITING = 100
# The route, which the request log treats as a stream (diagnostics.requests_logged).
ROUTE = "/api/events"


class Events:
    """The open streams, and what changed since the last send."""

    def __init__(self) -> None:
        self.streams: set[asyncio.Queue[str | None]] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.pending: set[tuple[str, int | None]] = set()
        self.sending = False

    def emit(self, kind: str, library: int | None = None) -> None:
        """Something of this kind changed; from the service's loop or any thread."""
        loop = self.loop
        if loop is None or not self.streams or loop.is_closed():
            return
        try:
            here = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        if here is loop:
            self._gather(kind, library)
        else:
            with contextlib.suppress(RuntimeError):  # the loop closing as the service stops
                loop.call_soon_threadsafe(self._gather, kind, library)

    def store(self, kind: str) -> Callable[[int | None], None]:
        """What a store calls when it changes something of a library."""

        def changed(library: int | None = None) -> None:
            self.emit(kind, library)

        return changed

    def _gather(self, kind: str, library: int | None) -> None:
        self.pending.add((kind, library))
        if not self.sending and self.loop is not None:
            self.sending = True
            self.loop.call_later(GATHER, self._send)

    def _send(self) -> None:
        self.sending = False
        pending, self.pending = self.pending, set()
        for kind, library in sorted(pending, key=lambda p: (p[0], p[1] or 0)):
            data = json.dumps({"library": library} if library is not None else {})
            message = f"event: {kind}\ndata: {data}\n\n"
            for stream in list(self.streams):
                if stream.qsize() < WAITING:
                    stream.put_nowait(message)

    def close(self) -> None:
        """The service is stopping: every stream ends."""
        for stream in list(self.streams):
            stream.put_nowait(None)


EVENTS_KEY = web.AppKey("events", Events)


async def stream(request: web.Request) -> web.StreamResponse:
    """The events, as they happen, for as long as the page stays open."""
    events = request.app[EVENTS_KEY]
    response = web.StreamResponse(
        headers={
            "Content-Type": "text/event-stream",
            "Cache-Control": "no-cache",
            # Proxies that buffer would hold the events back.
            "X-Accel-Buffering": "no",
        }
    )
    await response.prepare(request)
    queue: asyncio.Queue[str | None] = asyncio.Queue()
    events.streams.add(queue)
    try:
        # A dropped stream is opened again after 3 seconds by the browser itself.
        await response.write(b"retry: 3000\n: open\n\n")
        while True:
            try:
                message = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE)
            except TimeoutError:
                message = ": still here\n\n"
            if message is None:
                break
            await response.write(message.encode())
    except ConnectionResetError, ConnectionError:
        pass
    finally:
        events.streams.discard(queue)
    return response


def lifecycle() -> Callable[[web.Application], AsyncIterator[None]]:
    """The broadcaster knows the service's loop while it runs, and ends the streams when
    it stops, so stopping doesn't wait on open pages."""

    async def run(app: web.Application) -> AsyncIterator[None]:
        events = app[EVENTS_KEY]
        events.loop = asyncio.get_running_loop()
        yield
        events.close()
        events.loop = None

    return run


async def _shutdown(app: web.Application) -> None:
    app[EVENTS_KEY].close()


def add_routes(app: web.Application) -> None:
    app.router.add_get(ROUTE, stream)
    # Before the handlers are waited for: open streams end at once.
    app.on_shutdown.append(_shutdown)
