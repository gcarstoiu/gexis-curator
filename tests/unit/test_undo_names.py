# SPDX-License-Identifier: GPL-3.0-or-later
"""What an Undo says, in names and numbers: the album it is of, the files it couldn't put back,
and a copy deleted by hand."""

from types import SimpleNamespace
from typing import Any

from gexis_curator.apply import LATER, Since, _came_to, _first, _notes
from gexis_curator.messages import Facts


def gone(name: str) -> dict[str, Any]:
    note = f"{name} isn’t there any more: it was deleted or moved since."
    return {"id": 1, "outcome": "undone", "note": note}


def test_a_copy_deleted_by_hand_is_one_sentence_with_a_number() -> None:
    came = _came_to([gone(f"{n:02d}.flac") for n in range(1, 13)])
    assert came["said"] == ["12 files aren’t there any more: they were deleted or moved since."]
    one = _came_to([gone("01.flac")])
    assert one["said"] == ["01.flac isn’t there any more: it was deleted or moved since."]


def test_files_left_that_are_gone_are_said_once_too() -> None:
    results = [
        {"id": n, "outcome": "left", "note": f"{n}.mp3 is gone: it was deleted or moved since."}
        for n in range(3)
    ]
    assert _came_to(results)["left"] == [
        "3 files aren’t there any more: they were deleted or moved since."
    ]


def test_which_of_four_files_couldnt_be_put_back_is_named() -> None:
    why = "the curator may not write there"
    again = [{"id": 3, "outcome": "again", "note": why, "file": "03 Three.flac"}]
    done = [{"id": n, "outcome": "undone", "note": ""} for n in (1, 2, 4)]
    assert _notes([*done, *again]) == [
        f"03 Three.flac couldn’t be put back: {why}. Undo tries it again."
    ]
    two = [*again, {"id": 4, "outcome": "again", "note": why, "file": "04 Four.flac"}]
    assert _notes(two) == [
        f"03 Three.flac and 04 Four.flac (2 files) couldn’t be put back: {why}. "
        "Undo tries them again."
    ]


def test_an_album_put_back_out_of_a_folder_of_several_is_called_by_its_own_folder() -> None:
    facts = Facts(called={"Backup 2": "Feali"})
    assert facts.title("Backup 2") == "Feali"
    assert Facts().title("Backup 2") == "Backup 2"


def test_an_album_isnt_told_to_undo_what_was_written_to_itself() -> None:
    results = {(7, "Band/Ebb"): {"to": "Band/2001 - Ebb"}, (8, "Band/Neap"): {"to": "Band/Neap"}}
    service: Any = SimpleNamespace(jobs=SimpleNamespace(result=lambda j, f: results[(j, f)]))
    others = [(7, "Band/Ebb"), (8, "Band/Neap")]
    after = Since("Band/2001 - Ebb", [], True, False, [("1", "Band/Ebb")], others)
    # Its own, under the name a rename gave it, is passed over: the other album's is named.
    assert "“Neap” had some of the same files" in _first(service, after)
    itself = Since("Band/2001 - Ebb", [], True, False, [("1", "Band/Ebb")], [(7, "Band/Ebb")])
    assert _first(service, itself) == LATER
