# SPDX-License-Identifier: GPL-3.0-or-later
"""What an album was before each write that stands, and is again once it is undone
(standing.py): written by this version, or by one that kept less of it."""

from __future__ import annotations

import itertools
import json
from typing import Any

import pytest

from gexis_curator import standing

SURE: dict[str, Any] = {
    "release": "rel",
    "cover": None,
    "changes": [{"file": "1.mp3", "tags": [], "path": None}],
}
FOUND = [{"release": "rel"}]


def edit(n: int, release: str | None, **more: Any) -> dict[str, Any]:
    changes = [{"file": "1.mp3", "tags": [{"field": "genre", "to": str(n)}], "path": None}]
    return {"release": release, "changes": changes, "by_hand": [], **more}


def wrote(album: dict[str, Any], job: int, chosen: dict[str, Any] | None = None) -> dict[str, Any]:
    """The album once a job wrote to it: an edit's changes, or the release it was found as."""
    detail, was = album["detail"], album["state"]
    if chosen is not None:
        pre = None if was == "none" else {"state": was, "chosen": album["chosen"]}
        detail, was = {**detail, "pre_edit": pre}, "edited"
    now = {**album, "detail": detail, "chosen": chosen or album["chosen"]}
    hand = sorted({*(detail.get("hand") or []), *(now["chosen"].get("by_hand") or [])})
    kept = {k: v for k, v in detail.items() if k not in ("pre_edit", "before", "was")}
    kept |= {"before": standing.before_write(now, was), "applied_by": job, "from": "Tide"}
    return {**now, "state": "applied", "detail": {**kept, **({"hand": hand} if hand else {})}}


def none() -> dict[str, Any]:
    return {"state": "none", "chosen": None, "candidates": [], "detail": {}}


def without(album: dict[str, Any], job: int, alone: bool = True) -> dict[str, Any] | None:
    now = standing.undone(album, job, lambda: alone)
    return None if now is None else {**album, **json.loads(json.dumps(now))}


def writes(album: dict[str, Any], jobs: tuple[int, ...]) -> dict[str, Any]:
    """Four writes, of which these: the second by hand, the third a Rename."""
    for job in jobs:
        release = (album["chosen"] or {}).get("release") if album["state"] == "applied" else None
        chosen = edit(job, release)
        if job == 2:
            chosen["by_hand"] = ["genre"]
        if job == 3:
            chosen["changes"][0]["path"] = {"from": "a", "to": "b"}
        album = wrote(album, job, chosen)
    return album


@pytest.mark.parametrize("first", ["none", "sure", "used"])
def test_whichever_writes_stand_it_is_as_if_there_had_been_no_others(first: str) -> None:
    known = {"candidates": FOUND, "chosen": SURE, "state": "sure", "detail": {"files": 1}}
    album = none() if first == "none" else known
    if first == "used":
        album = wrote(album, 9)
    whole = (1, 2, 3, 4)
    for order in itertools.permutations(whole):
        now: dict[str, Any] | None = writes(album, whole)
        for n, job in enumerate(order, 1):
            assert now is not None
            now = without(now, job)
            left = tuple(j for j in whole if j not in order[:n])
            expected = writes(album, left)
            if not left:
                assert now == (None if first == "none" else album), order
                continue
            assert now is not None
            # What the writes under the last changed is kept no longer than it is needed.
            assert (now["state"], now["chosen"]["release"]) == ("applied", expected_release(first))
            assert now["detail"].get("hand") == expected["detail"].get("hand"), (order, n)
            assert now["detail"]["applied_by"] == left[-1]
            if now["chosen"]["changes"]:
                assert now["chosen"]["changes"] == expected["chosen"]["changes"]
        if first == "used":
            assert now is not None
            assert without(now, 9) == known


def expected_release(first: str) -> str | None:
    return "rel" if first == "used" else None


def test_a_hundred_writes_are_enough_to_remember() -> None:
    album = none()
    for job in range(1, 151):
        album = wrote(album, job, edit(job, None))
    assert len(album["detail"]["before"]["each"]) == standing.MOST
    assert len(json.dumps(album["detail"])) < 20_000
    for job in range(150, 0, -1):
        now = without(album, job, alone=job == 1)
        if now is None:
            assert job == 1
            break
        album = now


@pytest.mark.parametrize(
    ("detail", "chosen", "candidates", "expected"),
    [
        ({"was": "edited", "before_edit": None}, edit(1, None), [], None),
        ({"was": "sure"}, SURE, FOUND, ("sure", SURE)),
        # Undone once by the earlier version, which kept nothing of what was before.
        ({}, edit(1, None), [], None),
        ({}, SURE, FOUND, ("sure", SURE)),
        ({}, edit(1, "rel"), FOUND, ("review", None)),
        ({}, SURE, [], None),
    ],
)
def test_written_by_an_earlier_version(
    detail: dict[str, Any], chosen: Any, candidates: list[Any], expected: Any
) -> None:
    """It went to Identify, sure of no release, where that wasn't kept."""
    by = {"applied_by": 1, "from": "Tide"} if detail else {}
    album = {"state": "applied", "chosen": chosen, "candidates": candidates}
    now = without({**album, "detail": {**detail, **by}}, 1)
    assert (now and (now["state"], now["chosen"])) == expected
    assert now is None or not set(now["detail"]) - {"hand"}
    if not detail:
        # In Library by its files, whatever was once found for it.
        assert standing.undone({**album, "detail": {}}, 1, lambda: True, named=True) is None


def test_an_earlier_version_s_write_under_another_that_stands() -> None:
    """The last undone: the one before, of which nothing is known, still stands."""
    before = {"state": "applied", "chosen": {"release": None}, "tags_only": False}
    detail = {"was": "edited", "before_edit": before, "applied_by": 2, "from": "Tide"}
    album = {"state": "applied", "chosen": edit(2, None), "candidates": [], "detail": detail}
    now = without(album, 2)
    assert now is not None and now["state"] == "applied"
    assert without(now, 1, alone=False) == now
    assert without(now, 1) is None
    # The older one first.
    now = without(album, 1)
    assert now is not None and (now["state"], now["detail"]["applied_by"]) == ("applied", 2)
    assert without(now, 2) is None


def test_a_field_counts_as_edited_by_hand_while_an_edit_of_it_stands() -> None:
    """The genre, the label and the genre again: both edits of the genre undone, the older one
    first, it still counted, and no look-up filled it in any more."""

    def edits(jobs: tuple[int, ...]) -> dict[str, Any]:
        album = none()
        for job in jobs:
            album = wrote(album, job, edit(job, None, by_hand=["label" if job == 2 else "genre"]))
        return album

    for order in itertools.permutations((1, 2, 3)):
        now: dict[str, Any] | None = edits((1, 2, 3))
        for n, job in enumerate(order[:2], 1):
            assert now is not None
            now = without(now, job)
            left = tuple(j for j in (1, 2, 3) if j not in order[:n])
            assert now is not None
            assert now["detail"]["hand"] == edits(left)["detail"]["hand"], (order, n)


@pytest.mark.parametrize("writes_since", [1, 2, 3])
def test_used_by_an_earlier_version_and_written_to_since(writes_since: int) -> None:
    """All undone, it is sure of its release again, as before it was used: with two writes on
    top, nothing told that any more."""
    detail = {"applied_by": 1, "from": "Tide", "tags_only": True}
    album = {"state": "applied", "chosen": SURE, "candidates": FOUND, "detail": detail}
    jobs = range(2, 2 + writes_since)
    for job in jobs:
        album = wrote(album, job, edit(job, "rel"))
    for job in reversed(jobs):
        album = without(album, job, alone=False) or {}
    now = without(album, 1)
    assert now is not None and (now["state"], now["chosen"]) == ("sure", SURE)


def test_undone_under_an_edit_that_waits() -> None:
    """Dropped, that edit gave an album back as written by what was undone meanwhile."""
    album = writes(none(), (1,))
    waits = {"pre_edit": {"state": "applied", "chosen": album["chosen"]}, "apply_error": "why"}
    album = {**album, "state": "edited", "chosen": edit(2, None)}
    album["detail"] = {**album["detail"], **waits}
    now = without(album, 1)
    assert now is not None and (now["state"], now["chosen"]) == ("edited", album["chosen"])
    assert now["detail"] == {"pre_edit": None, "apply_error": "why"}


def test_what_use_left_for_rename_is_there_again() -> None:
    """Used up by a Rename, which is undone: also under a later write."""
    rest = {"release": "rel", "strays": [], "parts": [], "left": ["x.mp3"]}
    used = wrote({"candidates": FOUND, "chosen": SURE, "state": "sure", "detail": {}}, 1)
    used["detail"]["for_rename"] = rest
    named = edit(2, "rel")
    named["changes"][0]["path"] = {"from": "a", "to": "b"}
    renamed = wrote(used, 2, named)
    renamed["detail"].pop("for_rename")
    album = wrote(renamed, 3, edit(3, "rel"))
    for order in ((3, 2), (2, 3)):
        now: dict[str, Any] = album
        for job in order:
            undone = standing.undone(now, job, lambda: False, rest=rest if job == 2 else None)
            assert undone is not None
            now = {**album, **undone}
            assert now["detail"].get("for_rename") == (
                rest if 2 in order[: order.index(job) + 1] else None
            )
        assert now["detail"] == used["detail"]
