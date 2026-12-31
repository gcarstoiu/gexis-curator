# SPDX-License-Identifier: GPL-3.0-or-later
"""A file whose header is damaged where the tag layer doesn't mind it, but what is read of it
after that does: the check of its folder fails whole, and the well one beside it isn't read."""

import shutil
import struct
from pathlib import Path

import pytest

from gexis_curator import scan

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


@pytest.mark.parametrize(
    ("ending", "at", "bad"),
    [
        # How long the header is: plays._asf_end goes there, unguarded (plays.ends).
        pytest.param(".wma", 16, struct.pack("<Q", 0xFF00_0000_0000_0000), id="wma"),
        # The sampling frequency, of the "fmt " part: scan._extra asks for the bit rate.
        pytest.param(".dsf", 56, bytes(4), id="dsf"),
    ],
)
def test_the_well_one_beside_it_is_read(tmp_path: Path, ending: str, at: int, bad: bytes) -> None:
    source = SILENCE / f"silence{ending}"
    data = bytearray(source.read_bytes())
    data[at : at + len(bad)] = bad
    (tmp_path / f"1{ending}").write_bytes(data)
    shutil.copyfile(source, tmp_path / f"2{ending}")
    params = {"root": str(tmp_path), "known": {}, "stale": []}
    done = scan.read_folder("", params, None)  # type: ignore[arg-type]
    by = {f["name"]: f for f in done["files"]}
    assert set(by) == {f"1{ending}", f"2{ending}"}
    assert "error" not in by[f"2{ending}"] and by[f"2{ending}"]["length"] > 0
    assert "wrong" in by[f"1{ending}"]
