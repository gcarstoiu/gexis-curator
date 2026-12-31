# SPDX-License-Identifier: GPL-3.0-or-later
"""A refresh of an artist's files undone leaves no empty folder behind it."""

import hashlib
from pathlib import Path

from gexis_curator.artists import _undone


def test_a_folder_the_files_were_all_that_was_in_goes_with_them(tmp_path: Path) -> None:
    (tmp_path / "Band").mkdir()
    data = b"a picture"
    (tmp_path / "Band" / "artist.jpg").write_bytes(data)
    written = [{"name": "artist.jpg", "sha256": hashlib.sha256(data).hexdigest()}]
    params = {
        "folders": ["Band"],
        "written": written,
        "files": [],
        "nfo": None,
        "names": ["artist.jpg"],
        "own": [],
    }
    done = _undone(tmp_path, tmp_path / "staging", params)
    assert done["state"] == "undone" and not (tmp_path / "Band").exists()


def test_a_folder_with_anything_else_in_it_stays(tmp_path: Path) -> None:
    (tmp_path / "Band").mkdir()
    data = b"a picture"
    (tmp_path / "Band" / "artist.jpg").write_bytes(data)
    (tmp_path / "Band" / "mine.txt").write_bytes(b"x")
    written = [{"name": "artist.jpg", "sha256": hashlib.sha256(data).hexdigest()}]
    params = {
        "folders": ["Band"],
        "written": written,
        "files": [],
        "nfo": None,
        "names": ["artist.jpg"],
        "own": [],
    }
    _undone(tmp_path, tmp_path / "staging", params)
    assert [p.name for p in (tmp_path / "Band").iterdir()] == ["mine.txt"]
