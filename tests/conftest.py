# SPDX-License-Identifier: GPL-3.0-or-later
"""Every answer the curator gives a test is held against the description of its API
(openapi.yaml, decision 0140): a stable call's against what is promised of it, and any call's
against the statuses it is said to answer."""

from __future__ import annotations

from typing import Any

from aiohttp.test_utils import TestClient

from promise_for_tests import unkept

plain = TestClient._request


async def held_to_it(self: TestClient[Any, Any], method: str, path: Any, **given: Any) -> Any:
    response = await plain(self, method, path, **given)
    if why := await unkept(method, str(path), response):
        raise AssertionError(f"openapi.yaml says otherwise: {why}")
    return response


TestClient._request = held_to_it  # type: ignore[method-assign]
