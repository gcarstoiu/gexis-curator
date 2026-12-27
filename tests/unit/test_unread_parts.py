# SPDX-License-Identifier: GPL-3.0-or-later
"""What is said of a file that can't be read, and that one that plays is said to play (rc.29
findings: twelve kinds of made-up files that play were called damaged)."""

import math
import shutil
import sys
import time
import wave
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "integration"))

import sounds_for_tests as made

from gexis_curator import __version__, diagnostics, faults, plays, unread

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


def said(path: Path, seconds: float = 30) -> dict[str, object]:
    return faults.why(path, time.monotonic() + seconds)


def adts(frames: int) -> bytes:
    """Frames of AAC as a stream has them, each saying it is 200 bytes long."""
    head = bytes([0xFF, 0xF1, 0x50, 0x80 | (200 >> 11), (200 >> 3) & 255, (200 & 7) << 5, 0])
    return (head + bytes(193)) * frames


@pytest.mark.parametrize("name", ["01.mp3", "01.aac", "01.m4a"])
def test_aac_without_a_file_around_it_plays(tmp_path: Path, name: str) -> None:
    (tmp_path / name).write_bytes(adts(40))
    found = said(tmp_path / name)
    assert found["plays"] is True and "AAC sound without an M4A" in str(found["why"])
    # Such a stream doesn't say how long it is.
    assert str(found["why"]).startswith("Its beginning plays, but it is AAC sound")
    (tmp_path / name).write_bytes(adts(200) + bytes(40000))
    found = said(tmp_path / name)
    assert (found.get("plays"), found["why"]) == (
        None,
        "Stops early: the last 39 KB of 78 KB are zeros.",
    )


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
    assert faults._plays(tmp_path / "01.wav")
    assert not faults._plays(tmp_path / "02.flac")


@pytest.mark.parametrize("name", ["01.ogg", "01.opus", "01.oga"])
def test_an_ogg_file_that_ends_in_zeros_stops_early(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Its beginning plays, and it was said that it can stay."""
    monkeypatch.setattr(faults, "_plays", lambda _path: True)
    whole = made.ogg(200)
    data = whole[: len(whole) * 6 // 10]
    (tmp_path / name).write_bytes(data + bytes(len(whole) - len(data)))
    found = said(tmp_path / name)
    assert "plays" not in found and str(found["why"]).startswith("Stops early: the last ")
    (tmp_path / name).write_bytes(whole)
    assert str(said(tmp_path / name)["why"]).startswith("It plays, but the curator can’t")


def test_a_kind_whose_length_isnt_known_is_said_to_begin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(faults, "_plays", lambda _path: True)
    (tmp_path / "01.wav").write_bytes(b"RF64" + bytes(range(1, 250)) * 90 + bytes(1 << 16))
    found = said(tmp_path / "01.wav")
    assert found["plays"] is True and str(found["why"]).startswith("Its beginning plays, but")


@pytest.mark.parametrize(
    ("ending", "begins"),
    [
        (".mp4", b"\0\0\0\x18ftypM4A \0\0\0\0M4A isom" + (1 << 20).to_bytes(4, "big") + b"moov"),
        (".aif", b"FORM\0\0\x50\0AIFFCOMM"),
        (".oga", b"OggS\0\2"),
    ],
)
def test_other_right_endings_of_a_sort(tmp_path: Path, ending: str, begins: bytes) -> None:
    path = tmp_path / f"01{ending}"
    path.write_bytes(begins + b"\xfe\x01" * 9000)
    why = str(said(path)["why"])
    assert "With the ending" not in why
    assert why.startswith("It was cut short:" if ending == ".mp4" else "Its beginning is damaged")


def test_trying_again_plays_as_many_as_there_is_time_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Those it doesn't come to are as they were, not said to play; and come first next time."""
    data = bytearray(made.mp3(80))
    at = len(data) // 2
    data[at : at + 9000] = bytes(range(1, 251)) * 36
    files = []
    for n in range(4):
        path = tmp_path / f"{n}.mp3"
        path.write_bytes(data)
        stat = path.stat()
        wrong = {"kind": "damaged", "why": "Damaged 0:40 into it: players skip there, or stop."}
        files.append(
            {"folder": "", "name": path.name, "unread": False, "size": stat.st_size}
            | {"mtime_ns": stat.st_mtime_ns, "wrong": wrong, "played": f"2026-12-2{4 - n}"}
        )
    clock = iter(range(100))
    monkeypatch.setattr(time, "monotonic", lambda: float(next(clock)))
    monkeypatch.setattr(unread, "LONG", 2.5)
    played: list[str] = []
    monkeypatch.setattr(plays, "whole", lambda p, _length, _how: played.append(p.name))
    looked = unread.look("", {"root": str(tmp_path), "files": files, "again": True}, None)  # type: ignore[arg-type]
    assert played == ["3.mp3", "2.mp3"]
    assert [(f["name"], f["kind"], f.get("before", False)) for f in looked] == [
        ("0.mp3", "damaged", True),
        ("1.mp3", "damaged", True),
        ("2.mp3", "well", False),
        ("3.mp3", "well", False),
    ]


def test_what_diagnostics_say_of_files_that_dont_play() -> None:
    """By sort and by what is wrong, without a name: a log said how many, and not why."""

    def one(name: str, unread: bool = False, **wrong: object) -> dict[str, object]:
        return {"name": name, "unread": unread, "wrong": wrong or None}

    files = [
        one("Song.MP3", kind="short", of=241, have=238, plays=True, small=True),
        one("Other.mp3", kind="short", of=200, have=197, plays=True, small=True),
        one("Third.mp3", kind="short", of=241, have=120, left=True),
        one("A.flac", kind="damaged", at=0),
        one("B.flac", kind="short", of=60, have=45),
        one("C.mp3", unread=True, kind="file"),
        {**one("D.flac", kind="damaged", at=0), "looked": False},
    ]
    assert diagnostics._not_playing(files) == {
        ".mp3: short, up to 5 s missing, small": 2,
        ".mp3: short, more than a minute missing, left": 1,
        ".flac: damaged": 1,
        ".flac: short, up to 30 s missing": 1,
        "to be looked at again": 1,
    }


def test_the_release_that_runs_says_its_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every candidate called itself 0.1.0 (rc.33 findings)."""
    for built, name in (
        ("v0.1.0-rc.33+2300b39450b464cfc075b959fb10ac807b9ec653", "0.1.0-rc.33"),
        ("v1.2.0+2300b39", "1.2.0"),
        ("2300b39450b464cfc075b959fb10ac807b9ec653", __version__),
        ("", __version__),
    ):
        monkeypatch.setenv("CURATOR_BUILD", built)
        assert diagnostics.release() == name
    monkeypatch.delenv("CURATOR_BUILD")
    assert diagnostics.release() == __version__
