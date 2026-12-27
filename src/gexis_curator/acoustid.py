# SPDX-License-Identifier: GPL-3.0-or-later
"""AcoustID's user keys (Finding 001; https://acoustid.org/webservice, read 15 December 2026).

Keys travel in headers, never in a URL: AcoustID's page says a key in a URL
ends up in server and proxy logs. link_status answers for any user key: one
copied from acoustid.org is 'approved', one AcoustID doesn't know 'unknown'.
Connecting asks request_link for a new key and a page where the user approves
it; the key works once approved, so link_status is asked every few seconds
until then.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession

API = "https://api.acoustid.org/v2/"
# Shown to the user on acoustid.org when they approve the link.
DEVICE = "gexis-curator"
STATES = frozenset({"pending", "approved", "declined", "expired", "revoked", "unknown"})

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Link:
    key: str
    url: str
    expires: datetime


async def _call(
    client: ClientSession,
    api: str,
    method: str,
    app_key: str,
    user_key: str | None = None,
    form: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    """AcoustID's answer, or None when it couldn't be had. Only error codes are logged."""
    headers = {"Acoustid-App-Key": app_key}
    if user_key is not None:
        headers["Acoustid-User-Key"] = user_key
    try:
        async with client.post(
            api + method, data={"format": "json", **(form or {})}, headers=headers
        ) as response:
            status = response.status
            answer = await response.json(content_type=None)
    except (ClientError, TimeoutError, ValueError) as error:
        log.warning("AcoustID %s couldn't be reached (%s)", method, type(error).__name__)
        return None
    if not isinstance(answer, dict) or answer.get("status") != "ok":
        problem = answer.get("error") if isinstance(answer, dict) else None
        code = problem.get("code") if isinstance(problem, dict) else None
        log.warning("AcoustID %s answered HTTP %d, error code %s", method, status, code)
        return None
    return answer


async def key_state(
    client: ClientSession, app_key: str, user_key: str, api: str = API
) -> str | None:
    """The user key's state, one of STATES, or None if AcoustID couldn't be asked."""
    answer = await _call(client, api, "user/link_status", app_key, user_key)
    key = answer.get("key") if answer else None
    state = key.get("state") if isinstance(key, dict) else None
    return state if isinstance(state, str) and state in STATES else None


async def request_link(
    client: ClientSession, app_key: str, api: str = API, back: str | None = None
) -> Link | None:
    """A new user key and the acoustid.org page where the user approves it. back: where that
    page sends the user once they have decided."""
    form = {"device": DEVICE, **({"return_url": back} if back else {})}
    answer = await _call(client, api, "user/request_link", app_key, form=form)
    if answer is None:
        return None
    try:
        user = answer["user"]
        key, url = str(user["apikey"]), str(user["link"]["url"])
        link = Link(key, url, datetime.fromisoformat(user["link"]["expires"]))
    except KeyError, TypeError, ValueError:
        log.warning("AcoustID user/request_link gave an answer without a usable link")
        return None
    # The page opens from the screens, so only an https page on acoustid.org is accepted.
    parts = urlsplit(link.url)
    if parts.scheme != "https" or parts.hostname != "acoustid.org" or link.expires.tzinfo is None:
        log.warning("AcoustID user/request_link gave a link that isn't an acoustid.org page")
        return None
    return link
