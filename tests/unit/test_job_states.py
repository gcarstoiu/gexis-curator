# SPDX-License-Identifier: GPL-3.0-or-later
"""What a job came to says what each kind of job really ended in: an Undo that put an album back
is not a failure, nor is any other state a kind ends in that isn't one."""

from typing import Any

import pytest

from gexis_curator.jobs import CAME, KINDS, came

W, WITHOUT, KEPT, FAILED, LEFT, NONE = "written", "without", "kept", "failed", "left", None
# Every state each kind of job ends a unit in, and where it counts.
ENDS: dict[str, dict[str, str | None]] = {
    "scan": {},
    "listing": {},
    "report": {},
    "match": {"sure": NONE, "review": NONE, "picked": NONE, "empty": NONE},
    "pick": {"picked": NONE, "review": NONE, "empty": NONE},
    "find": {},
    "editions": {},
    "heard": {},
    "songs": {},
    "song": {},
    "song-tags": {},
    "versions": {},
    "apply": {"applied": W, "not applied": FAILED, "refused": FAILED, "failed": FAILED},
    "undo": {"undone": W, "partly undone": FAILED, "not undone": FAILED},
    "edit": {
        "edited": W,
        "nothing": WITHOUT,
        "no old tags": WITHOUT,
        "already named": WITHOUT,
        "kept": KEPT,
        "refused": FAILED,
    },
    "artists": {"found": W, "nothing": WITHOUT, "refused": FAILED},
    "artist-files": {
        "written": W,
        "removed": W,
        "undone": W,
        "kept": KEPT,
        "not done": FAILED,
        "refused": FAILED,
    },
    "album-artist": {"written": W, "removed": W, "kept": KEPT, "refused": FAILED},
    "notify": {},
    "sound": {"analysed": W, "nothing": WITHOUT, "part": FAILED, "failed": FAILED},
    "models": {"downloaded": W, "failed": FAILED},
    "lyrics": {"looked": W, "proposed": W, "nothing": WITHOUT, "waiting": LEFT},
    "release-tags": {
        "edited": W,
        "nothing": WITHOUT,
        "not edited": FAILED,
        "refused": FAILED,
    },
    "delete-copies": {"deleted": W, "partly deleted": FAILED, "refused": FAILED},
    "health": {"plays": NONE, "broken": NONE, "hurt": NONE},
    "unread": {},
}


def unit(state: str, **more: Any) -> dict[str, Any]:
    return {"subject": "A", "state": "done", "error": None, "result": {"state": state, **more}}


def test_every_kind_of_job_is_known() -> None:
    assert set(ENDS) == set(KINDS)


def test_every_state_the_log_names_is_known_to_a_kind() -> None:
    known = {state for ends in ENDS.values() for state in ends}
    assert set(CAME) <= known | {"proposed", "edited"}


@pytest.mark.parametrize(
    ("kind", "state", "where"),
    [(k, s, w) for k, ends in ENDS.items() for s, w in ends.items()],
)
def test_each_state_a_kind_ends_in_counts_where_it_belongs(
    kind: str, state: str, where: str | None
) -> None:
    found = came([unit(state, reason="a reason" if where == FAILED else "")])
    counted = {k: found[k] for k in ("written", "without", "kept", "failed", "left")}
    assert counted == {k: int(k == where) for k in counted}, kind


def test_an_undone_album_is_put_back_not_failed() -> None:
    found = came([unit("undone", left=[])])
    assert (found["written"], found["failed"], found["whys"]) == (1, 0, [])


def test_one_put_back_in_part_says_what_stayed() -> None:
    left = ["02 Two.flac couldn’t be put back: the disk is full. Undo tries it again."]
    found = came([unit("partly undone", left=left)])
    assert (found["written"], found["failed"], found["changed"]) == (0, 1, 1)
    assert [(w["kind"], w["why"]) for w in found["whys"]] == [("failed", left[0])]
