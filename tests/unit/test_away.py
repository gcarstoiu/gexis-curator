# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether a library's folder is really there (away.py)."""

from pathlib import Path

import pytest

from gexis_curator.away import away, says


def test_a_folder_that_is_not_there(tmp_path: Path) -> None:
    assert away(tmp_path / "music", had=False) == "gone"


@pytest.mark.parametrize("left", [(), ("lost+found",), (".Trash-1000", "lost+found")])
def test_a_mount_point_without_its_disk(tmp_path: Path, left: tuple[str, ...]) -> None:
    for name in left:
        (tmp_path / name).mkdir()
    assert away(tmp_path, had=True) == "empty"
    assert away(tmp_path, had=False) is None  # a new library may well be empty


def test_what_marks_a_mount_point_is_nothing_and_a_dotted_artist_is_something(
    tmp_path: Path,
) -> None:
    (tmp_path / ".mounted").write_bytes(b"")
    assert away(tmp_path, had=True) == "empty"
    (tmp_path / ".38 Made Up").mkdir()
    assert away(tmp_path, had=True) is None


def test_a_library_with_something_in_it(tmp_path: Path) -> None:
    (tmp_path / "Band").mkdir()
    assert away(tmp_path, had=True) is None


def test_the_reason_ends_in_a_question_the_user_can_answer() -> None:
    assert all(says(why).endswith("Is its disk or share connected?") for why in ("gone", "empty"))
