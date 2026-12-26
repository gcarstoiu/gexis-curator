# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether a file plays (decision 0113): where its music ends beside where it says it does, in
each sort of file; what is damaged inside; what is no fault; and what is known of a file as it
is written, renamed and copied."""

import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

import mutagen
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "integration"))

import sounds_for_tests as made

from gexis_curator import plays

HAS_FPCALC = shutil.which("fpcalc") is not None
HAS_FLAC = shutil.which("flac") is not None

SORTS = {
    "a.flac": made.flac(200, block=400),
    "a.mp3": made.mp3(200),
    "a.wav": made.wav(200),
    "a.aiff": made.aiff(200),
    "a.m4a": made.mp4(400_000),
    "a.wv": made.wavpack(200),
    "b.wv": made.closed(made.wavpack(200)),
    "a.wma": made.wma(400_000),
    "a.ape": made.ape(400_000),
    "a.dsf": made.dsf(400_000),
}


def why(path: Path, data: bytes, length: float = 200) -> str:
    path.write_bytes(data)
    found = plays.ends(path, length)
    return str(found["why"]) if found else ""


@pytest.mark.parametrize("name", SORTS)
def test_a_file_that_stops_early_says_how_much_is_there(tmp_path: Path, name: str) -> None:
    data = SORTS[name]
    assert why(tmp_path / name, data) == ""
    said = why(tmp_path / name, data[: len(data) * 7 // 10])
    # A frame's number takes more room the higher it is, so not quite at 2:20.
    assert re.fullmatch(r"Stops early: 2:(19|20|21|22) of 3:20 are there\.", said)
    # Zeros in place of the rest, as a download that never finished leaves: silence in a
    # sort whose sound is written as it is.
    at = len(data) * 6 // 10
    said = why(tmp_path / name, data[:at] + bytes(len(data) - at))
    if name in ("a.wav", "a.aiff", "a.dsf"):
        assert said == ""
    else:
        assert said.startswith("Stops early: the last 1:") and said.endswith(" are zeros.")


def test_an_ogg_file_that_stops_early(tmp_path: Path) -> None:
    data = made.ogg(200)
    assert why(tmp_path / "a.ogg", data) == ""
    # It doesn't say how long it was: only that it broke off.
    said = why(tmp_path / "a.ogg", data[:100_000], 120)
    assert said == "Stops early, after 2:00: the rest of it is missing."
    at = len(data) * 6 // 10
    assert why(tmp_path / "a.ogg", data[:at] + bytes(len(data) - at)).endswith("are zeros.")
    # Pages of a recording that never said which was the last, each whole.
    assert why(tmp_path / "a.ogg", made.ogg(200)[: 831 * 150]) == ""


TAGS = {
    "ID3v1": b"TAG" + b"x" * 125,
    "APE": b"x" * 968
    + b"APETAGEX"
    + (2000).to_bytes(4, "little")
    + (1000).to_bytes(4, "little")
    # its items, and its end, but no beginning
    + (1).to_bytes(4, "little")
    + bytes(12),
    "Lyrics3": b"LYRICSBEGIN" + b"a" * 410 + b"000421LYRICS200" + b"TAG" + b"x" * 125,
    "junk": bytes(range(256)) * 12,
    "zeros": bytes(3000),
}


@pytest.mark.parametrize("name", TAGS)
def test_what_stands_after_the_music_is_no_fault(tmp_path: Path, name: str) -> None:
    for sort in ("a.mp3", "a.flac"):
        assert why(tmp_path / sort, SORTS[sort] + TAGS[name]) == ""
        assert plays.whole(tmp_path / sort, 200) is None
    if name in ("junk", "zeros"):
        return
    # Nor is it music, where some of that is missing.
    said = why(tmp_path / "b.mp3", SORTS["a.mp3"][: len(SORTS["a.mp3"]) // 2] + TAGS[name])
    assert said == "Stops early: 1:40 of 3:20 are there."


def test_a_file_that_doesnt_say_how_long_it_is_isnt_called_short(tmp_path: Path) -> None:
    assert why(tmp_path / "a.wav", made.wav(20, says=False), 24000) == ""
    piped = made.wav(20)
    at = piped.index(b"data") + 4
    piped = piped[:at] + (0x7FFFF000).to_bytes(4, "little") + piped[at + 4 :]
    assert why(tmp_path / "a.wav", piped, 134217) == ""
    silent = made.mp3(200, says=False)
    assert why(tmp_path / "a.mp3", silent[: len(silent) // 2]) == ""
    # A part cut out by a program, frame by frame, with the old count left standing in it.
    said = made.mp3(200)
    frame = len(made.MP3_FRAME)
    assert why(tmp_path / "b.mp3", said[: 3000 * frame]) == ""
    assert why(tmp_path / "b.mp3", said[: 3000 * frame + 40]) != ""
    # Two frames short of its end, no one hears.
    assert why(tmp_path / "c.mp3", said[: -2 * frame + 40]) == ""


def test_an_mp3_of_varied_rate_is_timed_by_its_own_list() -> None:
    # Its first half takes a quarter of its bytes.
    places = bytes([round(n * 1.28) for n in range(50)] + [64 + round(n * 3.84) for n in range(50)])
    assert plays._time_at(0.25, places) == pytest.approx(0.5, abs=0.01)
    assert plays._time_at(0.625, places) == pytest.approx(0.75, abs=0.01)
    assert plays._time_at(0.4, b"") == 0.4


def test_what_is_damaged_inside(tmp_path: Path) -> None:
    data = bytearray(SORTS["a.mp3"])
    at = len(data) // 2
    data[at : at + 20000] = bytes(range(1, 251)) * 80
    (tmp_path / "a.mp3").write_bytes(data)
    assert plays.ends(tmp_path / "a.mp3", 200) is None  # not seen by its ends
    found = plays.whole(tmp_path / "a.mp3", 200)
    assert found is not None
    assert found["why"] == "Damaged 1:40 into it: players skip there, or stop."
    data[at // 2 : at // 2 + 20000] = bytes(range(1, 251)) * 80
    (tmp_path / "a.mp3").write_bytes(data)
    found = plays.whole(tmp_path / "a.mp3", 200)
    assert found is not None
    assert found["why"].startswith("Damaged at 2 places, the first 0:50 into it")
    # An ID3 tag between two files made one is no damage.
    tag = b"ID3\4\0\0\0\0\x20\0" + bytes(4096)
    (tmp_path / "b.mp3").write_bytes(made.mp3(60, says=False) + tag + made.mp3(60, says=False))
    assert plays.whole(tmp_path / "b.mp3", 120) is None


def test_the_pages_of_an_ogg_file() -> None:
    data = made.ogg(200)
    assert plays._pages(data, 199) is None
    changed = bytearray(data)
    changed[831 * 100 + 300] ^= 1
    found = plays._pages(bytes(changed), 199)
    assert found is not None and (round(found[0]), found[1:]) == (99, (True, True))
    # One page left out.
    found = plays._pages(data[: 831 * 50] + data[831 * 51 :], 199)
    assert found is not None and round(found[0]) == 49
    assert plays._pages(data[: 831 * 50], 49) == (49, False, False)


def test_a_wavpack_file_whose_last_block_holds_no_sound(tmp_path: Path) -> None:
    """The place it gives was taken for the end of the music: 0:00."""
    path = tmp_path / "a.wv"
    path.write_bytes(made.closed((made.SILENCE / "silence.wv").read_bytes()))
    media = mutagen.File(path)
    assert plays.whole(path, media.info.length) is None


def test_a_recording_of_a_station_that_was_playing(tmp_path: Path) -> None:
    """It begins with the pages that say what it is, and goes on where the station was."""
    data = made.ogg(200)
    pages, at = [], 0
    while at < len(data):
        end = at + 27 + data[at + 26] + sum(data[at + 27 : at + 27 + data[at + 26]])
        pages.append(data[at:end])
        at = end
    heads = sum(1 for p in pages if not int.from_bytes(p[6:14], "little"))
    assert heads
    live = pages[:heads] + pages[len(pages) // 2 :]
    assert plays._pages(b"".join(live), 100) is None
    # A page of the music missing is damage as ever, there and in any file.
    gap = len(live) * 3 // 4
    for held in (live[:gap] + live[gap + 1 :], pages[: heads + 3] + pages[heads + 9 :]):
        found = plays._pages(b"".join(held), 100)
        assert found is not None and found[1] is True


@pytest.mark.skipif(not HAS_FLAC, reason="needs flac, which the image has")
def test_a_flac_files_own_checksum(tmp_path: Path) -> None:
    path = tmp_path / "a.flac"
    path.write_bytes(SORTS["a.flac"])
    assert plays.whole(path, 200) is None
    other = bytearray(SORTS["a.flac"])
    other[30] ^= 1
    path.write_bytes(other)
    found = plays.whole(path, 200)
    assert found is not None and found["kind"] == "checksum"
    other = bytearray(SORTS["a.flac"])
    at = len(other) // 4
    other[at : at + 900] = bytes(range(1, 251)) * 3 + bytes(150)
    path.write_bytes(other)
    found = plays.whole(path, 200)
    assert found is not None and found["why"].startswith("Damaged 0:")


@pytest.mark.skipif(not HAS_FPCALC, reason="needs fpcalc, which the image has")
def test_the_first_seconds_of_a_folder(tmp_path: Path) -> None:
    names = ("silence.mp3", "silence.flac", "silence.ogg", "silence.wv")
    for name in names:
        shutil.copyfile(made.SILENCE / name, tmp_path / name)
    # One that begins as an M4A, and holds nothing of one, and a damaged one, long enough: the
    # decoder stops at each, and goes on with the rest.
    (tmp_path / "b.m4a").write_bytes(made.mp4(9000))
    damaged = bytearray(made.flac(20))
    damaged[42 + 14 * 9 : 42 + 14 * 9 + 20] = bytes(range(1, 21))
    (tmp_path / "c.flac").write_bytes(damaged)
    (tmp_path / "d.wav").write_bytes(made.wav(20))
    order = ("silence.mp3", "b.m4a", "d.wav", "c.flac", *names[1:])
    found = {p.name: w for p, w in plays.begin({tmp_path / n: None for n in order}).items()}
    assert {n: w["kind"] for n, w in found.items() if w} == {"b.m4a": "open", "c.flac": "damaged"}


def test_without_the_decoders_nothing_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", os.fspath(tmp_path))
    for name in ("a.flac", "a.mp3"):
        (tmp_path / name).write_bytes(SORTS[name])
        assert plays.begin({tmp_path / name: None}) == {tmp_path / name: None}
        assert plays.whole(tmp_path / name, 200) is None


def row(name: str, length: float, wrong: str | None = None, **more: Any) -> dict[str, Any]:
    return {
        "name": name,
        "format": "FLAC",
        "length": length,
        "size": 9,
        "mtime_ns": 1,
        "wrong": f'{{"why": "{wrong}"}}' if wrong else None,
        "played": None,
        "looked": True,
        **more,
    }


def test_what_is_known_of_a_file_goes_with_it() -> None:
    was = [
        row("1.flac", 200.0, "Damaged"),
        row("2.flac", 180.5, played="2026-12-26"),
        row("3.flac", 90.0),
        row("4.flac", 90.0),
    ]

    def known(name: str, length: float, **more: Any) -> tuple[Any, ...]:
        f = {"name": name, "format": "FLAC", "length": length, "size": 10, "mtime_ns": 2, **more}
        [found] = plays.carried([f], was)
        return (found.wrong and found.wrong["why"], found.played, found.looked)

    assert known("1.flac", 200.0) == ("Damaged", None, True)
    # Renamed: the one as long; of several as long, only what is known of them all.
    assert known("01 Ebb.flac", 200.0) == ("Damaged", None, True)
    assert known("02 Tide.flac", 180.5) == (None, "2026-12-26", True)
    assert known("03 Kite.flac", 90.0) == (None, None, True)
    was[2:] = [row(f"{n}.flac", 90.0, played=f"2026-12-2{n}") for n in (3, 4)]
    assert known("03 Kite.flac", 90.0) == (None, "2026-12-23", True)
    was[3] = row("4.flac", 90.0, "Damaged", played="2026-12-24")
    assert known("03 Kite.flac", 90.0) == (None, None, False)
    # As long as one that is still there, it is another.
    beside = [{"name": n, "format": "FLAC", "length": 200.0, "size": 9} for n in ("1.flac", "new")]
    assert [k.looked for k in plays.carried(beside, was)] == [True, False]
    # From elsewhere: to be looked at.
    assert known("9.flac", 77.0) == (None, None, False)
    # Changed by another program, and just read: what was known of it is no more.
    assert known("1.flac", 200.0, wrong=None) == (None, None, True)
    assert known("2.flac", 180.5, wrong=None) == (None, None, True)
    # Read again as it was: what playing it whole came to stays.
    assert known("2.flac", 180.5, wrong=None, size=9, mtime_ns=1) == (None, "2026-12-26", True)


def test_what_the_user_left_stays_left_while_the_same_is_wrong_with_it() -> None:
    def left(why: str, kind: str, **more: Any) -> dict[str, Any]:
        wrong = {"kind": kind, "why": why, "left": True}
        return {**row("1.flac", 90.0, **more), "wrong": json.dumps(wrong)}

    def now(was: dict[str, Any], wrong: Any, length: float = 90.0, **more: Any) -> Any:
        f = {"name": "1.flac", "format": "FLAC", "length": length, "size": 10, "mtime_ns": 2}
        return plays.carried([{**f, "wrong": wrong, **more}], [was])[0].wrong

    short, other = {"kind": "short", "why": "Stops early"}, {"kind": "open", "why": "Not opened"}
    assert now(left("Stops early", "short"), short) == {**short, "left": True}
    assert now(left("Stops early", "short"), other) == other
    # A whole one in its place, as its end tells.
    assert now(left("Stops early", "short", played="2026-12-26"), None) is None
    # Damage inside is heard only by playing it whole: tags changed by another program say
    # nothing of it, music of another length does.
    inside = left("Damaged 0:50", "damaged", played="2026-12-26")
    kept = now(inside, None)
    assert (kept["why"], kept["left"], kept["unheard"]) == ("Damaged 0:50", True, True)
    again = {**inside, "wrong": json.dumps(kept), "played": None}
    assert now(again, None) == kept
    assert now(inside, None, length=95.0) is None
    # Played once more, it is known again.
    assert now(again, None, played="2026-12-27") is None
    same = {"kind": "damaged", "why": "Damaged 0:50"}
    assert now(again, same, played="2026-12-27") == {**same, "left": True}
