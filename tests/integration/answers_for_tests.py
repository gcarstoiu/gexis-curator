# SPDX-License-Identifier: GPL-3.0-or-later
"""A refusal's answer without its message, once the message is checked (decision 0061): every
refusal says why in words, as the rest of a sentence the screens begin. And a library whose
albums are identified."""

from __future__ import annotations

from typing import Any

from aiohttp import ClientResponse, web
from aiohttp.test_utils import TestClient

from gexis_curator.library import SERVICE_KEY

# A message may begin with a service's or a format's own name, whose case is its own.
NAMES = ("MusicBrainz", "AcoustID", "TheAudioDB", "LRCLIB", "JPEG")


async def answer(response: ClientResponse) -> dict[str, Any]:
    """The answer's JSON; a refusal's without its message, which must be there and read as
    the rest of a sentence."""
    data: dict[str, Any] = await response.json()
    if "error" in data:
        message = data.pop("message", None)
        assert isinstance(message, str) and message, data
        assert message.endswith((".", "…")), message
        # A count may begin it too, such as "2 albums wait in Review".
        assert message[0].islower() or message[0] in "0123456789" or message.startswith(NAMES), (
            message
        )
    return data


def in_library(client: TestClient[web.Request, web.Application]) -> None:
    """Every file of the first library names a release: its albums are Library's, no longer
    Identify's."""
    libraries = client.app[SERVICE_KEY].libraries
    libraries.conn.execute(
        "UPDATE files SET tags = json_set(tags, '$.mb_albumid', 'rel-' || folder)"
    )
    libraries.conn.execute("UPDATE folders SET named = NULL")
    libraries.touched(1)
