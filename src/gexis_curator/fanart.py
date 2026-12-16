# SPDX-License-Identifier: GPL-3.0-or-later
"""fanart.tv, for artist pictures (Phase 15, S7; decision 0042).

Its key is the user's own, entered in Settings → Services and keys (George, 16 December
2026). fanart.tv reads it from the `api-key` header as well as from the address, so it is
sent as a header and never put in a URL (keys.py). A key it doesn't know answers 401.
"""

from __future__ import annotations

import logging

from aiohttp import ClientError, ClientSession

log = logging.getLogger(__name__)

API = "https://webservice.fanart.tv/v3/"
# An artist fanart.tv has pictures for, asked only to check a key: The Beatles on MusicBrainz.
PROBE = "b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d"


async def key_state(client: ClientSession, key: str, api: str = API) -> str | None:
    """'approved' when fanart.tv takes the key, 'unknown' when it doesn't, None when it
    couldn't be asked."""
    try:
        async with client.get(f"{api}music/{PROBE}", headers={"api-key": key}) as response:
            status = response.status
    except (ClientError, TimeoutError) as error:
        log.warning("fanart.tv couldn't be reached (%s)", type(error).__name__)
        return None
    if status in (200, 404):
        return "approved"
    if status == 401:
        return "unknown"
    log.warning("fanart.tv answered HTTP %d to a key check", status)
    return None
