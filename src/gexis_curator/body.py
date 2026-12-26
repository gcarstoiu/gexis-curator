# SPDX-License-Identifier: GPL-3.0-or-later
"""Request bodies are checked against a declared shape before use (the wiki's Architecture page,
section 4): JSON, an object with exactly the declared keys, each of the declared type."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from aiohttp import web

# A refusal's message is the rest of a sentence the screens begin with what didn't happen,
# such as "Match didn’t start: " (decision 0061): lower case, what happened or why, then what
# to do. Never a name from the music; counts are fine.

# What a request may hold: every album of a library of any size, by name, for one that was let
# in (access.py says so on the request); for anyone else the megabyte aiohttp takes by itself.
LARGEST = 64 * 1024 * 1024
LET_IN = web.RequestKey("let_in", bool)

UNEXPECTED = "the screen sent something the curator didn’t expect. Reload the page and try again."
TOO_LARGE = "that is more than the curator takes at once. Choose fewer albums and try again."
NO_LIBRARY = "that library isn’t there any more. Reload the page."
NO_PROFILE = "that profile isn’t there any more. Reload the page."
NO_ALBUM = (
    "that album isn’t in the library any more: it may have moved or gone since the page was "
    "read. Reload the page."
)
NO_PROPOSAL = (
    "that album no longer waits in Identify or to be written: something else changed it. "
    "Reload the page."
)
LOOSE = (
    "that folder holds single tracks of many albums, so one release’s tags can’t be written over "
    "them. If it is one album, say so on its row first."
)
NO_JOB = "that job isn’t there any more. Reload the page."
NO_ARTIST = "that artist isn’t in the library any more. Reload the page."
NO_PLUGIN = "that plugin isn’t installed any more. Reload the page."
NO_FOLDER = "that folder can’t be found. It may have been moved, removed or unmounted."


# Where an album stands, as the rest of a sentence about "that album".
_WHERE = {
    "sure": "waits in Identify for Use",
    "picked": "waits in Identify for Use",
    "edited": "is being written now: see Jobs",
    "review": "waits in Identify: pick its release there first",
    "working": "is being looked up in Identify: wait for it to finish",
    "failed": "waits in Identify: no answer came when it was identified",
    "skipped": "was skipped in Identify",
    "applying": "is being written now: see Jobs",
    "applied": "has been written already",
    "editing": "is being edited now: wait for it to finish",
    "up to date": "is up to date already: nothing would change",
    "empty": "has no tracks the curator can read",
}


def album_is(state: str) -> str:
    """Why an album can’t take a change, from where it stands."""
    return f"that album {_WHERE.get(state, 'changed since the page was read. Reload the page')}."


def rest_of(sentence: str) -> str:
    """A whole sentence as the rest of one: its first letter lower case, with a full stop."""
    text = sentence.strip()
    if not text:
        return "something went wrong."
    text = text[0].lower() + text[1:]
    return text if text.endswith((".", "!", "?")) else text + "."


def refuse(error: str, message: str, status: int = 409, **extra: Any) -> web.Response:
    """A refusal: its code, which the screens read, and its message, which a person reads."""
    return web.json_response({"error": error, "message": message, **extra}, status=status)


def _bad(detail: str, status: int = 400) -> web.HTTPException:
    kind = web.HTTPUnsupportedMediaType if status == 415 else web.HTTPBadRequest
    return kind(
        text=json.dumps({"error": "body", "message": UNEXPECTED, "detail": detail}),
        content_type="application/json",
    )


async def read_json(
    request: web.Request, shape: dict[str, type], optional: tuple[str, ...] = ()
) -> dict[str, Any]:
    """The body, with every key of the shape but the optional ones."""
    if request.content_type != "application/json":
        raise _bad("send JSON", 415)
    if request.get(LET_IN):
        request = request.clone(client_max_size=LARGEST)
    try:
        data = await request.json()
    except web.HTTPRequestEntityTooLarge as error:
        error.content_type = "application/json"
        error.text = json.dumps({"error": "too large", "message": TOO_LARGE})
        raise
    except ValueError:
        raise _bad("not valid JSON") from None
    if not isinstance(data, dict) or not set(shape) - set(optional) <= set(data) <= set(shape):
        raise _bad("expected the keys " + ", ".join(sorted(shape)))
    for key, kind in shape.items():
        if key in data and not isinstance(data[key], kind):
            raise _bad(f"{key} must be a {kind.__name__}")
    return data


def why_held(
    state: Mapping[str, str],
    known: set[str],
    chosen: list[str],
    review_held: bool = True,
) -> str:
    """Why none of the chosen albums can be looked up, analysed or matched again: they wait
    in Review (not for a match), something else is changing them, or the index doesn't hold
    them, counted. state: each proposal's, by its folder."""
    picked = list(dict.fromkeys(f for f in chosen if isinstance(f, str)))
    gone = sum(1 for f in picked if f not in known)
    review = sum(1 for f in picked if f in known and state.get(f) == "review") if review_held else 0
    busy = sum(
        1 for f in picked if f in known and state.get(f) in ("working", "applying", "editing")
    )

    def one(n: int, a: str, b: str) -> str:
        return f"{n} {a if n == 1 else b}"

    parts = []
    if review:
        parts.append(
            f"{one(review, 'album waits', 'albums wait')} in Identify: pick a release there, "
            "or skip, first"
        )
    if busy:
        parts.append(
            f"{one(busy, 'album is', 'albums are')} being looked up, applied or edited now: "
            "wait for that to finish"
        )
    if gone:
        parts.append(
            f"{one(gone, 'album isn’t', 'albums aren’t')} in the library as the last check "
            "read it: run Check again"
        )
    if not parts:
        return "these albums have nothing to look up."
    return "; ".join(parts) + "."
