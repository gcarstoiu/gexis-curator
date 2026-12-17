# SPDX-License-Identifier: GPL-3.0-or-later
"""Request bodies are checked against a declared shape before use (the wiki's Architecture page,
section 4): JSON, an object with exactly the declared keys, each of the declared type."""

from __future__ import annotations

import json
from typing import Any

from aiohttp import web


def _bad(detail: str, status: int = 400) -> web.HTTPException:
    kind = web.HTTPUnsupportedMediaType if status == 415 else web.HTTPBadRequest
    return kind(
        text=json.dumps({"error": "body", "detail": detail}), content_type="application/json"
    )


async def read_json(
    request: web.Request, shape: dict[str, type], optional: tuple[str, ...] = ()
) -> dict[str, Any]:
    """The body, with every key of the shape but the optional ones."""
    if request.content_type != "application/json":
        raise _bad("send JSON", 415)
    try:
        data = await request.json()
    except ValueError:
        raise _bad("not valid JSON") from None
    if not isinstance(data, dict) or not set(shape) - set(optional) <= set(data) <= set(shape):
        raise _bad("expected the keys " + ", ".join(sorted(shape)))
    for key, kind in shape.items():
        if key in data and not isinstance(data[key], kind):
            raise _bad(f"{key} must be a {kind.__name__}")
    return data
