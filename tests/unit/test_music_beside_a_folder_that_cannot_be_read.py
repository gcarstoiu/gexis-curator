# SPDX-License-Identifier: GPL-3.0-or-later
"""An album's folder that holds a folder the curator may not read."""

import os
import shutil
from pathlib import Path

import pytest

from gexis_curator import beside

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
@pytest.mark.parametrize("name", ["@eaDir", "Scans"])
def test_the_music_beside_a_folder_that_cannot_be_read(name: str, tmp_path: Path) -> None:
    """A check of the library passes over such a folder (listing.walking); an album that is to go
    into the folder above it, or lies in it, asks beside.others and tracks_in."""
    top = tmp_path / "Duo" / "One"
    (top / name).mkdir(parents=True)
    shutil.copyfile(SILENCE, top / "01.mp3")
    (top / name).chmod(0)
    try:
        assert beside.others(top, []) == [top / "01.mp3"]
    finally:
        (top / name).chmod(0o755)
