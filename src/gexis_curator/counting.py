# SPDX-License-Identifier: GPL-3.0-or-later
"""What an album of the folder a library's music comes from counts as, decided once: by
Identify's rows, by the numbers Home and the menu say (to identify, ready, couldn't go, waits
for a choice, on its way, kept, done) and by Copy all. It is the decision that
ui/src/lib/folders.svelte.js makes of a row (stateOf, CHIP_OF, identifyCounts), with the same
names, over rows of the same shape: a test runs both on every kind of album and compares them."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from functools import partial
from typing import Any

from .alone import alone

log = logging.getLogger(__name__)

# Which of Identify's chips a row counts under, by what it shows.
CHIP_OF = {
    "new": "new",
    "looking": "new",
    "waiting": "new",
    "sure": "sure",
    "picked": "sure",
    "pick": "pick",
    "clash": "pick",
    "none": "none",
    "failed": "failed",
    "loose": "loose",
    # Being looked up, written or copied, or waiting its turn: nothing is asked of it.
    "working": "way",
    "writing": "way",
    "editing": "way",
    "going": "way",
    "edited": "edited",
    # A copy left as it is is no longer to do either.
    "kept": "kept",
    "stays": "kept",
    "left": "kept",
    # Identified, and still to go into the library from the folder its music comes from.
    "ready": "ready",
    # Asked for, and couldn't be written or copied: it says why.
    "stuck": "stuck",
    "done": "done",
    "copyhand": "done",
}
# What a damaged album is, while it waits for the user's choice or is set aside.
WAITS, ASIDE = "waits", "release"
# The chips nothing is asked of the user for.
QUIET = ("done", "kept", "way")
# What a mixed folder says whose groups couldn't be worked out (loose_rows.BROKEN).
BROKEN_SAYS = (
    "The curator couldn’t work out which albums its music is from. Its files are as they "
    "were. Identify it again; if it says the same, the diagnostics tell why."
)
# What an album says whose state couldn't be worked out.
COULDNT_SAYS = (
    "The curator couldn’t work out what state this folder is in. Its files are as they "
    "were. The diagnostics tell why."
)
# States a mixed folder is still worked on in.
_WORKED = ("review", "applying")


def stand(r: Mapping[str, Any]) -> str:
    """What a row of Identify shows, from its proposal's state (stateOf)."""
    loose, state = r.get("loose"), r["state"]
    if r["place"] == "identify" and loose and loose.get("broken") and state in _WORKED:
        return "failed"
    if r["place"] == "identify" and loose and loose.get("piles") is not None and state in _WORKED:
        if loose["piles"] or loose.get("loose"):
            return "loose"
        return "going" if loose.get("on") else "stays"
    if r["place"] == "library" and not r["goes"] and r.get("copy_waits"):
        return "copyhand"
    if r["place"] == "library" and not r["goes"]:
        return "done"
    if r["place"] == "library" and state in ("applying", "editing"):
        return "going"
    # Left where it is, as the user chose for one that couldn't go.
    if r["stuck"]:
        return "stays" if r["stays"] else "stuck"
    if r["place"] == "library":
        return "ready"
    # Kept beside a copy in Library, as the user chose: no longer to do.
    if r["keeps"]:
        return "kept"
    if state == "new":
        return "new"
    if r["hand"]:
        return "edited"
    # Two copies that wait for the user's choice, however sure each is.
    if (r.get("pair") or {}).get("how") == "wait" and state in ("sure", "picked", "review"):
        return "clash"
    if state in ("sure", "picked"):
        return str(state)
    if state == "review" and loose:
        return "loose"
    if state == "review":
        return "pick" if r["release"] else "none"
    return {
        "empty": "none",
        "skipped": "none",
        "failed": "failed",
        "left": "left",
        "working": "working",
        "applying": "writing",
        "editing": "editing",
        "edited": "waiting",
    }.get(str(state), "none")


# A copy made before that has left the library: it is ready to be copied again, but isn't an
# album that has a MusicBrainz ID in its own right.
GONE = "gone"


def chip(r: Mapping[str, Any]) -> str:
    """The chip a row counts under."""
    kind = stand(r)
    return GONE if kind == "ready" and r.get("copy_gone") else CHIP_OF[kind]


def held(r: Mapping[str, Any]) -> bool:
    """Whether a damaged album is set aside or waits for a choice, and so is in no count."""
    return (r.get("damage") or {}).get("how") in (WAITS, ASIDE) and chip(r) not in QUIET


# What a folder stands as, in the words the API promises (decision 0140): by its chip.
STANDS = {
    "new": "new",
    "sure": "match",
    "pick": "pick",
    "none": "no_match",
    "failed": "failed",
    "loose": "mixed",
    "edited": "edited",
    "stuck": "not_copied",
    "ready": "ready",
    GONE: "copy_gone",
    "way": "working",
    "kept": "kept",
    "done": "in_library",
}


def stands_as(r: Mapping[str, Any]) -> str:
    """How a row stands, for programs: a damaged album that is set aside or waits for a choice
    is that before all else, as it is in no other count."""

    def word() -> str:
        return "damaged" if held(r) else STANDS[chip(r)]

    return alone(word, _failed, log, "How an album stands couldn't be told")


def _failed(_error: Exception) -> str:
    return "failed"


def _not_held(_error: Exception) -> bool:
    return False


def tally(
    rows: Iterable[Mapping[str, Any]],
    held_by: Callable[[Mapping[str, Any]], bool] = held,
) -> Counter[str]:
    """How many albums each chip counts (identifyCounts). todo: those to identify, which Home and
    the menu count; all: with those ready to go into the library and those that couldn't,
    everything that asks something of the user; decide: damaged ones that wait for a choice;
    aside: those set aside. An album being looked up, written or copied asks nothing."""
    out: Counter[str] = Counter()
    for r in rows:
        # An album that can't be counted counts as one that failed, which asks something of the
        # user, and is not left out of the numbers.
        kind = alone(partial(chip, r), _failed, log, "An album couldn't be counted")
        if alone(partial(held_by, r), _not_held, log, "An album's damage couldn't be counted"):
            out["decide" if r["damage"]["how"] == WAITS else "aside"] += 1
            continue
        if kind == "loose" and (r.get("loose") or {}).get("piles") is not None:
            # One to do, whatever it holds, until nothing is left in it.
            out["loose"] += 1
            out["all"] += 1
            out["todo"] += 1
            continue
        out[kind] += 1
        if kind in QUIET:
            continue
        out["all"] += 1
        if kind not in ("ready", GONE) and not (kind == "stuck" and r["place"] == "library"):
            out["todo"] += 1
    return out
