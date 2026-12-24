# SPDX-License-Identifier: GPL-3.0-or-later
"""Answers about a whole library (decision 0094): worked out in a thread, sent compressed,
and with a tag by which a screen that holds the same list already is told so, rather than
sent it again. One that comes from the database alone is kept as it was sent, and given
again until anything in the database has changed: with 10,000 albums, opening Home asked for
28 MB and took the service some seconds, every time."""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import sqlite3
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from aiohttp import web

# How many answers are kept: the long lists of a few libraries, compressed.
KEPT = 24
# Compression level: 11 MB of albums became 1.4 MB in 22 ms; a higher one took longer and
# saved next to nothing.
LEVEL = 3
# An answer shorter than this (bytes) is sent as it is.
SHORT = 1024


@dataclass(frozen=True)
class Answer:
    tag: str
    body: bytes  # compressed


def _written(answer: Mapping[str, Any]) -> str:
    """JSON, a long list a row at a time: written in one go, the screens' other requests
    would wait for it."""
    parts = []
    for key, value in answer.items():
        if isinstance(value, list) and len(value) > 200:
            text = "[" + ",".join(json.dumps(row, separators=(",", ":")) for row in value) + "]"
        else:
            text = json.dumps(value, separators=(",", ":"))
        parts.append(f"{json.dumps(key)}:{text}")
    return "{" + ",".join(parts) + "}"


def _answer(work: Callable[[], Mapping[str, Any]]) -> Answer:
    data = _written(work()).encode()
    tag = hashlib.blake2b(data, digest_size=12).hexdigest()
    return Answer(f'"{tag}"', gzip.compress(data, LEVEL, mtime=0))


def takes_gzip(request: web.Request) -> bool:
    return "gzip" in request.headers.get("Accept-Encoding", "").lower()


class Answers:
    """The answers kept, by what was asked."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.kept: OrderedDict[str, tuple[tuple[int, int], Answer]] = OrderedDict()
        # Those being worked out now: asked for again meanwhile, they are worked out once.
        self.coming: dict[tuple[str, tuple[int, int]], asyncio.Task[Answer]] = {}

    def version(self) -> tuple[int, int]:
        """Changes with anything written: by the service's own connection, or by another,
        such as a thread's."""
        others = self.conn.execute("PRAGMA data_version").fetchone()[0]
        return (self.conn.total_changes, int(others))

    async def give(
        self, request: web.Request, work: Callable[[], Mapping[str, Any]], lasting: bool
    ) -> web.Response:
        if not lasting:
            return _sent(request, await asyncio.to_thread(_answer, work))
        asked, version = request.path_qs, self.version()
        kept = self.kept.get(asked)
        if kept is None or kept[0] != version:
            key = (asked, version)
            task = self.coming.get(key)
            if task is None:
                task = self.coming[key] = asyncio.create_task(asyncio.to_thread(_answer, work))
                task.add_done_callback(lambda done: self._came(key, done))
            # One screen going away doesn't take it from another that waits for it.
            return _sent(request, await asyncio.shield(task))
        self.kept.move_to_end(asked)
        return _sent(request, kept[1])

    def _came(self, key: tuple[str, tuple[int, int]], done: asyncio.Task[Answer]) -> None:
        """Kept in the moment it stops coming: asked for between the two, it would be worked
        out again."""
        self.coming.pop(key, None)
        if done.cancelled() or done.exception() is not None:
            return
        asked, version = key
        self.kept[asked] = (version, done.result())
        self.kept.move_to_end(asked)
        while len(self.kept) > KEPT:
            self.kept.popitem(last=False)


ANSWERS_KEY = web.AppKey("answers", Answers)


def _sent(request: web.Request, answer: Answer) -> web.Response:
    # Nothing of a library is left in the browser's own store: the screens keep the list
    # they show, with its tag.
    headers = {"ETag": answer.tag, "Cache-Control": "no-store", "Vary": "Accept-Encoding"}
    if request.headers.get("If-None-Match") == answer.tag:
        return web.Response(status=304, headers=headers)
    body = answer.body
    if takes_gzip(request):
        headers["Content-Encoding"] = "gzip"
    else:
        body = gzip.decompress(body)
    return web.Response(body=body, headers=headers, content_type="application/json")


async def worked_out(
    request: web.Request, work: Callable[[], Mapping[str, Any]], lasting: bool = False
) -> web.Response:
    """An answer about a whole library, worked out and written in a thread, so that no other
    request waits for it (rc.23 findings). `work` only reads, but for summaries kept.
    lasting: it comes from the database alone, not from the disk or from what runs now."""
    return await request.app[ANSWERS_KEY].give(request, work, lasting)


@web.middleware
async def compressed(
    request: web.Request, handler: Callable[[web.Request], Awaitable[web.StreamResponse]]
) -> web.StreamResponse:
    """Every other JSON answer, but for the short ones."""
    response = await handler(request)
    if (
        isinstance(response, web.Response)
        and response.content_type == "application/json"
        and "Content-Encoding" not in response.headers
        and isinstance(response.body, bytes)
        and len(response.body) >= SHORT
        and takes_gzip(request)
    ):
        response.headers["Vary"] = "Accept-Encoding"
        response.enable_compression(web.ContentCoding.gzip)
    return response
