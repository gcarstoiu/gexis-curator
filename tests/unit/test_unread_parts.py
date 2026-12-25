# SPDX-License-Identifier: GPL-3.0-or-later
"""What is said of a file that can't be read, and that one that plays is said to play (rc.29
findings: twelve kinds of made-up files that play were called damaged)."""

import math
import shutil
import time
import wave
from pathlib import Path

import pytest

from gexis_curator import unread

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


def said(path: Path, seconds: float = 30) -> dict[str, object]:
    return unread.look_at(path, time.monotonic() + seconds)


def adts(frames: int) -> bytes:
    """Frames of AAC as a stream has them, each saying it is 200 bytes long."""
    head = bytes([0xFF, 0xF1, 0x50, 0x80 | (200 >> 11), (200 >> 3) & 255, (200 & 7) << 5, 0])
    return (head + bytes(193)) * frames


@pytest.mark.parametrize("name", ["01.mp3", "01.aac", "01.m4a"])
def test_aac_without_a_file_around_it_plays(tmp_path: Path, name: str) -> None:
    (tmp_path / name).write_bytes(adts(40))
    found = said(tmp_path / name)
    assert found["plays"] is True and "AAC sound without an M4A" in str(found["why"])


def test_flac_in_an_ogg_file_plays(tmp_path: Path) -> None:
    page = b"OggS" + bytes(22) + bytes([1, 51]) + b"\x7fFLAC\x01\x00" + bytes(5000)
    (tmp_path / "01.ogg").write_bytes(page)
    assert "FLAC sound in an Ogg file" in str(said(tmp_path / "01.ogg")["why"])


def test_an_m4a_cut_short_says_how_much_is_there(tmp_path: Path) -> None:
    whole = (SILENCE / "silence.m4a").read_bytes()
    # The part that says what it holds comes last, as most programs write it.
    media = b"\0\0\0\x18ftypM4A \0\0\2\0M4A mp42" + (3 << 20).to_bytes(4, "big") + b"mdat"
    (tmp_path / "01.m4a").write_bytes(media + whole * 40)
    found = said(tmp_path / "01.m4a")
    assert str(found["why"]).startswith("It was cut short: ") and "of 3.0 MB" in str(found["why"])
    assert "plays" not in found


@pytest.mark.skipif(shutil.which("fpcalc") is None, reason="needs fpcalc, which the image has")
def test_the_decoder_has_the_last_word(tmp_path: Path) -> None:
    with wave.open(str(tmp_path / "01.wav"), "wb") as sound:
        sound.setparams((1, 2, 8000, 0, "NONE", ""))
        tone = (int(9000 * math.sin(n * (1 + n / 90000) / 4)) for n in range(60000))
        sound.writeframes(b"".join(t.to_bytes(2, "little", signed=True) for t in tone))
    (tmp_path / "02.flac").write_bytes(bytes(100) + b"nothing of the sort" * 900)
    assert unread._plays(tmp_path / "01.wav")
    assert not unread._plays(tmp_path / "02.flac")
