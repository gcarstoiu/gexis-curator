# SPDX-License-Identifier: GPL-3.0-or-later
"""TheAudioDB, for artist pictures, backgrounds, biographies and album covers (Phase 15;
George, 16 December 2026).

Its v2 API takes a paid key in the `X-API-KEY` header, so the key is never put in a URL
(keys.py); its free test key is refused there ("Invalid Premium API key", HTTP 400, tried
on 16 December 2026). Its terms ask that what it gives is credited to it.
"""

from __future__ import annotations

import logging

from aiohttp import ClientError, ClientSession

log = logging.getLogger(__name__)

API = "https://www.theaudiodb.com/api/v2/json/"
# An artist TheAudioDB knows, asked only to check a key: The Beatles on MusicBrainz.
PROBE = "b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d"


async def key_state(client: ClientSession, key: str, api: str = API) -> str | None:
    """'approved' when TheAudioDB takes the key, 'unknown' when it doesn't, None when it
    couldn't be asked."""
    try:
        async with client.get(
            f"{api}lookup/artist_mb/{PROBE}", headers={"X-API-KEY": key}
        ) as response:
            status = response.status
            text = await response.text()
    except (ClientError, TimeoutError) as error:
        log.warning("TheAudioDB couldn't be reached (%s)", type(error).__name__)
        return None
    if status == 200:
        return "approved"
    if status in (400, 401, 403) and "key" in text.lower():
        return "unknown"
    log.warning("TheAudioDB answered HTTP %d to a key check", status)
    return None
