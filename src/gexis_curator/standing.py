# SPDX-License-Identifier: GPL-3.0-or-later
"""What an album was before each of the curator's writes to it that still stand, for Undo
(decision 0082): undone in any order, it ends as it was before the first of them. Its proposal is
as it was then, or gone if it had none.

A written album's detail keeps this under "before": the newest write's first, and each says by
which write it had come to be so. One write alone was remembered: an album written to twice went
to Identify, sure of no release, once both were undone."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .proposals import WAITS

BEFORE = "before"
# Before a release was used: the same changes, not written yet, which aren't kept twice.
SAME = "same"
# What of a written album's detail its last write gave it, and its Undo takes back.
_OF_A_WRITE = ("applied_by", "from", "tags_only", "hand", "for_rename")
# What says how it was written or how an earlier version kept it: of no use once it is undone.
_OF_WRITING = ("was", "at", "before_edit", "edit_error")
# More writes to one album than this, and the oldest aren't told apart any more.
MOST = 100

Level = dict[str, Any]


def _written(level: Mapping[str, Any] | None) -> bool:
    return level is not None and level.get("state") == "applied"


def _first(pre: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    """An album before an edit that waits: before the first of them, where one was made on top
    of another that waited, as they are written together."""
    while pre and pre.get("state") == "edited":
        if "pre_edit" not in pre:
            # Kept before rc.22, which said no more: identified if a release was written.
            chosen = pre.get("chosen") or {}
            return {"state": "applied", "chosen": chosen} if chosen.get("release") else None
        pre = pre["pre_edit"]
    return pre or None


def before_write(found: Mapping[str, Any], was: str) -> dict[str, Any]:
    """What an album was before the write that has just ended, and before those under it: to be
    kept in its detail as it is now. was: its state as the write was asked for."""
    detail = found["detail"]
    hand = {"hand": list(detail.get("hand") or [])}
    if was != "edited":
        return {"each": [{"state": was, SAME: True, **hand}]}
    pre = _first(detail.get("pre_edit"))
    if pre is None:
        return {"each": [None]}
    level = {"state": pre["state"], "chosen": pre.get("chosen"), **hand}
    if not _written(level):
        return {"each": [level]}
    level |= {k: detail[k] for k in _OF_A_WRITE if detail.get(k) is not None}
    under = _under(detail)
    # What a write changed isn't needed once another is on top, only what it was.
    if len(under) > 1 and _written(under[0]) and not (under[1] or {}).get(SAME):
        under[0] = _lean(under[0] or {})
    return {"each": [level, *under][:MOST]}


def _lean(level: Level) -> Level:
    chosen = level.get("chosen")
    if not chosen or not chosen.get("changes"):
        return level
    named = _named(level)
    return {**level, "chosen": {**chosen, "changes": []}, **({"named": True} if named else {})}


def _named(level: Mapping[str, Any]) -> bool:
    """Whether the write an album was left so by gave its files their names."""
    changes = (level.get("chosen") or {}).get("changes") or []
    return bool(level.get("named") or any(c.get("path") for c in changes))


def _under(detail: Mapping[str, Any]) -> list[Level | None]:
    """What a written album was before each of its writes, the newest first; as an earlier
    version kept it, before the last alone."""
    if BEFORE in detail:
        return list(detail[BEFORE]["each"])
    if "before_edit" in detail:
        return [detail["before_edit"]]
    if detail.get("was") in ("sure", "picked"):
        return [{"state": detail["was"], SAME: True}]
    return []


def used_before(detail: Mapping[str, Any]) -> Mapping[str, Any]:
    """The release an album had before its last write, where that wrote its tags alone."""
    under = _under(detail)
    before = (under[0] if under else None) or {}
    return (before.get("chosen") or {}) if before.get("tags_only") else {}


def undone(
    found: Mapping[str, Any],
    job: int,
    alone: Callable[[], bool],
    named: bool = False,
    rest: Any = None,
    moved: Mapping[int, str] | None = None,
) -> dict[str, Any] | None:
    """An album without what a job wrote: its state, changes and detail; None where it is to
    have no proposal. One not written, or by another job alone, stays as it is.
    alone: whether nothing that was written before that job still stands; and named, whether its
    files name a release: both for where an earlier version didn't keep what was.
    rest: what Use had left for Rename and that job used up; moved: the folder each later write
    is known by now."""
    detail = dict(found["detail"])
    waits = found["state"] in WAITS and detail.get("pre_edit")
    top = _first(detail["pre_edit"]) if waits else found
    same = {"state": found["state"], "chosen": found["chosen"], "detail": detail}
    if top is None or not _written(top):
        return same
    own = {k: detail[k] for k in _OF_A_WRITE if detail.get(k) is not None}
    levels: list[Level | None] = [
        {"state": "applied", "chosen": top.get("chosen"), **own},
        *_under(detail),
    ]
    at = _at(levels, job, alone)
    if at is None:
        return same
    if at == len(levels) - 1:
        levels.append(None if named else _guessed(found, levels[at] or {}))
    left = _without(levels, at, rest)
    for level in left:
        if level is not None and (level.get("applied_by") or 0) in (moved or {}):
            level["from"] = (moved or {})[level["applied_by"]]
    return _as_kept(found, detail, left, bool(waits))


def _at(levels: list[Level | None], job: int, alone: Callable[[], bool]) -> int | None:
    """Which of these a job left the album as."""
    for n, level in enumerate(levels):
        if _written(level) and (level or {}).get("applied_by") == job:
            whole = n + 1 < len(levels)
            return n if whole or alone() else None
    # Written before it was kept by whom: by this one, if nothing older stands.
    last = levels[-1]
    unknown = _written(last) and (last or {}).get("applied_by") is None
    return len(levels) - 1 if unknown and alone() else None


def _guessed(found: Mapping[str, Any], level: Level) -> Level | None:
    """What an album was before its first write, where an earlier version didn't keep that: it had
    a proposal only if it was looked up."""
    if not found["candidates"]:
        return None
    chosen = level.get("chosen") or {}
    # An edit's changes name who made them; what a match found has none of that.
    if chosen.get("release") and chosen.get("changes") and "by_hand" not in chosen:
        return {"state": "sure", SAME: True}
    return {"state": "review", "chosen": None}


def _without(levels: list[Level | None], at: int, rest: Any) -> list[Level | None]:
    """These without the one a write left: what is above it is on top of what was before it."""
    gone, before = levels[at] or {}, levels[at + 1]
    if before is not None and before.get(SAME):
        before = {k: v for k, v in before.items() if k != SAME} | {"chosen": gone.get("chosen")}
    above = [dict(level or {}) for level in levels[:at]]
    chosen = gone.get("chosen") or {}
    still, fields = set((before or {}).get("hand") or []), set(chosen.get("by_hand") or [])
    # Those a refresh wrote over (decision 0131) are by hand again.
    freed = set(chosen.get("freed") or [])
    had = (before or {}).get("chosen") or {} if _written(before) else {}
    release = chosen.get("release")
    for level in reversed(above):
        # The fields edited by hand have their old values again, but for those edited before it
        # or up to this write too; and the release is no more than what the album had without it.
        still |= set((level.get("chosen") or {}).get("by_hand") or [])
        if hand := sorted(set(level.pop("hand", None) or []) - (fields - still) | freed):
            level["hand"] = hand
        theirs = level.get("chosen") or {}
        if release and theirs.get("release") == release != had.get("release"):
            level["chosen"] = {**theirs, "release": had.get("release")}
        if rest and not level.get("for_rename"):
            if _named(level):
                rest = None
            else:
                level["for_rename"] = rest
    if not above and rest and _written(before) and "applied_by" not in (before or {}):
        before = {**(before or {}), "for_rename": rest}  # an earlier version didn't keep it
    if not above and before is not None and "hand" not in before:
        left = set(gone.get("hand") or []) - set(chosen.get("by_hand") or [])
        before = {**before, "hand": sorted(left)}
    return [*above, before, *levels[at + 2 :]]


def _instead(pre: Mapping[str, Any], now: Level | None) -> Level | None:
    """What an album was before the edits that wait for it, with that before the first of them."""
    if pre.get("state") == "edited" and pre.get("pre_edit"):
        return {**pre, "pre_edit": _instead(pre["pre_edit"], now)}
    return now


def _as_kept(
    found: Mapping[str, Any], detail: dict[str, Any], left: list[Level | None], waits: bool
) -> dict[str, Any] | None:
    """An album's proposal, from what it is and was before each write that stands."""
    now = left[0]
    if now is None and not waits:
        return None
    gone = (BEFORE, *_OF_WRITING, *_OF_A_WRITE)
    kept = {k: v for k, v in detail.items() if k not in gone}
    kept |= {k: now[k] for k in _OF_A_WRITE if now and now.get(k)}
    if _written(now) and left[1:]:
        kept[BEFORE] = {"each": left[1:]}
    if waits:
        said = {k: detail[k] for k in ("was", "at") if k in detail}
        pre = None if now is None else {"state": now["state"], "chosen": now.get("chosen")}
        return {
            "state": found["state"],
            "chosen": found["chosen"],
            "detail": {**kept, **said, "pre_edit": _instead(detail["pre_edit"], pre)},
        }
    assert now is not None
    return {"state": now["state"], "chosen": now.get("chosen"), "detail": kept}
