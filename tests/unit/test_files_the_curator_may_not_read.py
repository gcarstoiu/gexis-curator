# SPDX-License-Identifier: GPL-3.0-or-later
"""A file the curator may not read, or that went damaged in another folder, costs itself: it is
left out, named with why, and the folder is identified by the others."""

import os
import shutil
from pathlib import Path

import pytest

from gexis_curator import matching

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
def test_a_file_without_rights_is_left_out_and_named(tmp_path: Path) -> None:
    for n in range(3):
        shutil.copyfile(SILENCE, tmp_path / f"{n}.mp3")
    (tmp_path / "1.mp3").chmod(0)
    left: dict[str, str] = {}
    items = matching._items(tmp_path, "", unreadable=left)
    assert [matching._name(i) for i in items] == ["0.mp3", "2.mp3"]
    assert list(left) == ["1.mp3"]
    assert "may not read" in left["1.mp3"]


def test_a_damaged_file_is_left_out_without_a_word(tmp_path: Path) -> None:
    """As before: it can be read by the disk, and the scan names it among those that don't play."""
    shutil.copyfile(SILENCE, tmp_path / "0.mp3")
    (tmp_path / "1.mp3").write_bytes(b"\0" * 4096)
    left: dict[str, str] = {}
    assert [matching._name(i) for i in matching._items(tmp_path, "", unreadable=left)] == ["0.mp3"]
    assert left == {}


def test_a_track_pulled_from_another_folder_that_is_damaged_by_now(tmp_path: Path) -> None:
    """A damaged file of the folder itself is left out (rc.27 findings); one found for it in
    another folder (0078) is too, and the others are looked up."""
    (tmp_path / "North").mkdir()
    (tmp_path / "Quiet").mkdir()
    shutil.copyfile(SILENCE, tmp_path / "North" / "01.mp3")
    (tmp_path / "Quiet" / "n2.mp3").write_bytes(b"\0" * 4096)
    items = matching._items(tmp_path, "North", extra=["Quiet/n2.mp3"])
    assert [matching._name(i) for i in items] == ["01.mp3"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
def test_a_track_pulled_from_another_folder_that_may_not_be_read(tmp_path: Path) -> None:
    (tmp_path / "North").mkdir()
    (tmp_path / "Quiet").mkdir()
    shutil.copyfile(SILENCE, tmp_path / "North" / "01.mp3")
    shutil.copyfile(SILENCE, tmp_path / "Quiet" / "n2.mp3")
    (tmp_path / "Quiet" / "n2.mp3").chmod(0)
    left: dict[str, str] = {}
    items = matching._items(tmp_path, "North", extra=["Quiet/n2.mp3"], unreadable=left)
    assert [matching._name(i) for i in items] == ["01.mp3"]
    assert list(left) == ["Quiet/n2.mp3"]
