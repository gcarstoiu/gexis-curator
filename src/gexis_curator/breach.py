# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether a password has turned up in a data breach (decision 0028).

Asks Have I Been Pwned's Pwned Passwords range API. Only the first 5
characters of the password's SHA-1 hash are sent; the answer lists hash
endings with counts, and the match is made here. Answers are padded with
entries whose count is 0, which are ignored.
"""

from __future__ import annotations

import hashlib
import logging

from aiohttp import ClientError, ClientSession, ClientTimeout

RANGE_URL = "https://api.pwnedpasswords.com/range/"

log = logging.getLogger(__name__)


def split_hash(password: str) -> tuple[str, str]:
    """The SHA-1 hash's first 5 characters, sent, and the rest, kept."""
    # SHA-1 because the API is keyed on it; it protects nothing here.
    digest = hashlib.sha1(password.encode("utf-8"), usedforsecurity=False).hexdigest().upper()
    return digest[:5], digest[5:]


def found_in(answer: str, suffix: str) -> bool:
    for line in answer.splitlines():
        ending, _, count = line.strip().partition(":")
        if ending.upper() == suffix and count.strip().isdigit() and int(count) > 0:
            return True
    return False


async def seen_in_breach(password: str, client: ClientSession, url: str = RANGE_URL) -> bool | None:
    """True if breached, False if not, None if the service couldn't be asked."""
    prefix, suffix = split_hash(password)
    try:
        async with client.get(
            url + prefix, headers={"Add-Padding": "true"}, timeout=ClientTimeout(total=5)
        ) as response:
            if response.status != 200:
                log.warning(
                    "Pwned Passwords answered %d; only the length is checked", response.status
                )
                return None
            answer = await response.text()
    except (ClientError, TimeoutError) as error:
        log.warning(
            "Pwned Passwords couldn't be reached (%s); only the length is checked",
            type(error).__name__,
        )
        return None
    return found_in(answer, suffix)
