# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether a file plays (decisions 0113, 0124): where its music ends beside where it says it
does, in each sort of file; what is damaged inside; what is no fault; and what is known of a
file as it is written, renamed and copied."""

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterable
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


def says(data: bytes, frames: int = 0, size: int = 0) -> bytes:
    """An MP3 whose first frame says that it has so many more frames, and bytes, than it has."""
    at = data.index(b"Info") + 8
    more = (
        int.from_bytes(data[at + n : at + n + 4], "big") + m for n, m in ((0, frames), (4, size))
    )
    return data[:at] + b"".join(n.to_bytes(4, "big") for n in more) + data[at + 8 :]


# A tag as large as one with a cover in it, and what a program put after the music.
COVER = b"ID3\3\0\0\0\2\x20\0" + bytes(2 * 16384 + 32 * 128)
JUNK = b"made by some program" * 20


def test_a_whole_mp3_that_says_too_much_of_itself_plays(tmp_path: Path) -> None:
    """Hundreds of whole files were said not to play (rc.32 findings)."""
    data = made.mp3(200)
    # Its tag counted as music, and something after the last of it.
    counted = says(data, size=len(COVER) + 200_000)
    for whole in (counted, COVER + counted, counted + JUNK, COVER + counted + TAGS["ID3v1"]):
        assert why(tmp_path / "a.mp3", whole) == ""
    # Cut out of a longer one between two frames, with something after it.
    assert why(tmp_path / "a.mp3", says(data, 9000, 3_000_000) + JUNK, 435) == ""
    # Filled up with zeros after its last frame, whether it says how long it is or not.
    for whole in (data, counted, made.mp3(200, says=False)):
        assert why(tmp_path / "a.mp3", whole + bytes(300_000), 220) == ""
    # As long as it says, with zeros where the rest was to be, also from between two frames on.
    for at in (len(data) // 2, len(made.MP3_FRAME) * 4000):
        assert "zeros" in why(tmp_path / "a.mp3", data[:at] + bytes(len(data) - at))
    # One that broke off is told, by its frames, whatever it says of its bytes.
    for hurt in (data, counted, says(data, size=-(len(data) // 2))):
        said = why(tmp_path / "a.mp3", hurt[: len(data) // 2 + 90])
        assert said in ("Stops early: 1:40 of 3:20 are there.", "")
    assert why(tmp_path / "a.mp3", counted[: len(data) // 2 + 90]) != ""


def flac_info(data: bytes, least: int, most: int) -> bytes:
    return data[:8] + least.to_bytes(2, "big") + most.to_bytes(2, "big") + data[12:]


def test_a_whole_flac_file_that_says_the_wrong_block_sizes_plays(tmp_path: Path) -> None:
    data = SORTS["a.flac"]
    path = tmp_path / "a.flac"
    for least, most in ((16, 400), (100, 400), (16, 65535), (400, 4096)):
        other = flac_info(data, least, most)
        assert why(path, other) == ""
        assert why(path, other[: len(data) // 2]).startswith("Stops early: 1:4")
    # Cut out of a longer one as it is: the length it says is that one's, its last frame whole.
    at = data.index(b"\xff\xf8", len(data) // 2)
    assert why(path, data[:at]) == ""
    assert why(path, data[: at + 5]) != ""


def test_a_little_missing_is_a_small_fault(tmp_path: Path) -> None:
    data = made.mp3(200)
    frame = len(made.MP3_FRAME)

    def found(cut: float, length: float = 200) -> dict[str, Any]:
        gone = round(cut / made.MP3_SECONDS)
        (tmp_path / "a.mp3").write_bytes(data[: -gone * frame + 40])
        return plays.ends(tmp_path / "a.mp3", length) or {}

    few = found(4)
    assert few["why"] == "Stops a little early: 3:16 of 3:20 are there."
    assert few["plays"] is few["small"] is True
    assert "plays" not in found(12)
    # A tenth of a short one is much.
    data = made.mp3(30)
    assert "plays" not in found(4, 30) and found(2, 30)["small"]


def test_an_mp3_of_varied_rate_is_timed_by_its_own_list() -> None:
    # Its first half takes a quarter of its bytes.
    places = bytes([round(n * 1.28) for n in range(50)] + [64 + round(n * 3.84) for n in range(50)])
    assert plays._time_at(0.25, places) == pytest.approx(0.5, abs=0.01)
    assert plays._time_at(0.625, places) == pytest.approx(0.75, abs=0.01)
    assert plays._time_at(0.4, b"") == 0.4


def test_what_is_damaged_inside(tmp_path: Path) -> None:
    data = bytearray(SORTS["a.mp3"])
    at = len(data) // 2
    spot = len(made.MP3_FRAME) * 100  # 2.6 seconds of it
    lost = (bytes(range(1, 251)) * (spot // 250 + 1))[:spot]
    data[at : at + 9 * spot // 10] = lost[: 9 * spot // 10]
    (tmp_path / "a.mp3").write_bytes(data)
    assert plays.ends(tmp_path / "a.mp3", 200) is None  # not seen by its ends
    found = plays.whole(tmp_path / "a.mp3", 200)
    assert found is not None
    assert found["why"] == "Damaged 1:40 into it: players skip there, or stop."
    data[at // 2 : at // 2 + spot] = lost
    (tmp_path / "a.mp3").write_bytes(data)
    found = plays.whole(tmp_path / "a.mp3", 200)
    assert found is not None
    assert found["why"].startswith("Damaged at 2 places, the first 0:50 into it")
    # Less than two seconds of it is skipped, and the file plays.
    data = bytearray(SORTS["a.mp3"])
    data[at : at + spot // 5] = lost[: spot // 5]
    (tmp_path / "a.mp3").write_bytes(data)
    found = plays.whole(tmp_path / "a.mp3", 200)
    assert (
        found is not None
        and found["small"]
        and found["why"] == "Players skip for a moment 1:40 into it."
    )
    # A tag between two files made one is no damage.
    for tag in (b"ID3\4\0\0\0\0\x20\0" + bytes(4096), TAGS["ID3v1"], b"APETAGEX" + bytes(9000)):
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


def hurt_flac(gone: tuple[int, int] = (0, 0), spots: Iterable[int] = ()) -> bytes:
    """A minute of frames of a twentieth of a second, some of them gone, zeros in their place, and
    a byte changed in others. Its checksum isn't silence's, which FLAC's program puts there."""
    data = bytearray(made.flac(60, block=400))
    data[30] ^= 1
    at = [m.start() for m in re.finditer(rb"\xff\xf8", bytes(data))]
    assert len(at) == 1200
    for n in spots:
        data[at[n] + (at[n + 1] - at[n]) - 4] ^= 0x55  # its sound
    data[at[gone[0]] : at[gone[1]]] = bytes(at[gone[1]] - at[gone[0]])
    return bytes(data)


@pytest.mark.skipif(not HAS_FLAC, reason="needs flac, which the image has")
@pytest.mark.parametrize(
    ("gone", "spots", "why", "small"),
    [
        ((0, 0), (), plays.ANOTHER["why"], True),
        ((0, 0), (100,), "Players skip for a moment 0:05 into it.", True),
        ((0, 0), (100, 300, 302, 900), "Players skip at 4 places, the first 0:05 into it.", True),
        ((0, 0), (0,), "Players skip for a moment 0:00 into it.", True),
        ((0, 0), range(0, 780, 20), "Players skip at 39 places, the first 0:00 into it.", True),
        (
            (0, 0),
            range(100, 1000, 20),
            "Damaged at 45 places, the first 0:05 into it: players skip there.",
            False,
        ),
        # Those in a row are one place, told of once.
        ((0, 0), range(100, 139), "Players skip for a moment 0:05 into it.", True),
        ((0, 0), range(100, 145), "Damaged 0:05 into it: players skip there, or stop.", False),
        ((100, 130), (), "Players skip for a moment 0:05 into it.", True),
        ((100, 160), (), "Damaged 0:05 into it: players skip there, or stop.", False),
        ((100, 130), range(130, 145), "Damaged 0:05 into it: players skip there, or stop.", False),
        ((0, 60), (), "Damaged 0:00 into it: players skip there, or stop.", False),
        ((0, 30), (900, 902), "Players skip at 3 places, the first 0:00 into it.", True),
        ((100, 130), (900,), "Players skip at 2 places, the first 0:05 into it.", True),
        # In its last moment, which no one hears.
        ((0, 0), (1195,), plays.ANOTHER["why"], True),
    ],
)
def test_what_damage_takes_of_a_flac_file(
    tmp_path: Path, gone: tuple[int, int], spots: Iterable[int], why: str, small: bool
) -> None:
    """Hundreds of damaged FLAC files that play were said not to (rc.33 findings)."""
    (tmp_path / "a.flac").write_bytes(hurt_flac(gone, spots))
    found = plays.whole(tmp_path / "a.flac", 60)
    assert found is not None
    assert (found["why"], found.get("small", False), found.get("plays", False)) == (
        why,
        small,
        small,
    )


@pytest.mark.skipif(not (HAS_FLAC and HAS_FPCALC), reason="needs both, which the image has")
def test_a_damaged_flac_file_that_plays_is_told_apart_as_it_is_loaded(tmp_path: Path) -> None:
    for name, gone in (("little", (20, 50)), ("much", (20, 70))):
        (tmp_path / f"{name}.flac").write_bytes(hurt_flac(gone))
    found = plays.begin(dict.fromkeys(sorted(tmp_path.iterdir())))
    assert [w and (w["kind"], w.get("small", False)) for w in found.values()] == [
        ("damaged", True),
        ("damaged", False),
    ]


def test_which_of_a_flac_files_frames_are_gone(tmp_path: Path) -> None:
    path = tmp_path / "a.flac"
    data = made.flac(60, block=400)
    at = [m.start() for m in re.finditer(rb"\xff\xf8", data)]

    def walked(changed: bytes, total: int = 480_000) -> tuple[int, int, dict[int, int]]:
        path.write_bytes(changed)
        block, frames, gaps = plays._walked(path, total)
        ends = [f.end for f in frames.values()]
        assert ends.count(None) == len(gaps) - (0 in gaps)  # of the frame before each
        return block, len(frames), gaps

    # All but the last, shorter than any but silence is.
    assert walked(data) == (400, 1199, {})
    assert walked(data[: at[5]] + data[at[9] :]) == (400, 1195, {2000: 3600})
    # Something before its music, or bytes in it that look like a frame's, are no gap.
    assert walked(data[:42] + b"left" * 900 + data[42:]) == (400, 1199, {})
    like = data[at[900] : at[900] + 12]
    assert walked(data[: at[5]] + like + data[at[5] :]) == (400, 1199, {})
    # Its beginning gone is one; numbers that go on from a longer file's, whole, aren't.
    assert walked(data[:42] + bytes(at[9] - 42) + data[at[9] :]) == (400, 1190, {0: 3600})
    assert walked(data[:42] + data[at[9] :]) == (400, 1190, {})
    assert plays._walked(path, 480_000)[1][0].at == 42
    path.write_bytes(data[:42])
    assert plays._walked(path, 480_000) == (0, {}, {0: 480_000})


@pytest.mark.skipif(not (HAS_FLAC and HAS_FPCALC), reason="needs both, which the image has")
def test_a_flac_file_with_something_before_its_music_plays(tmp_path: Path) -> None:
    """fpcalc stops at the first it can't decode; players pass over it (rc.32 findings)."""
    data = made.flac(20)
    for name, before in (("zeros", bytes(4096)), ("junk", bytes(range(1, 251)) * 40)):
        (tmp_path / f"{name}.flac").write_bytes(data[:42] + before + data[42:])
    (tmp_path / "well.flac").write_bytes(data)
    # Hurt in its music, it is told. FLAC's program puts silence where it can't decode, which is
    # what these hold: another checksum says that they held something else.
    hurt = bytearray(data)
    hurt[30] ^= 1
    hurt[42 + 14 * 9 : 42 + 14 * 9 + 20] = bytes(range(1, 21))
    (tmp_path / "hurt.flac").write_bytes(hurt)
    files = sorted(tmp_path.iterdir())
    heard = [plays._decoded(p, 5, 25) for p in files]
    assert [h.fault for h in heard if h] == [True, True, False, True]  # hurt, junk, well, zeros
    found = {p.stem: w for p, w in plays.begin(dict.fromkeys(files)).items()}
    assert {n for n, w in found.items() if w} == {"hurt"}
    assert [plays.whole(p, 20) is None for p in files] == [False, True, True, True]
    # One without a checksum of its music, too.
    bare = bytearray((tmp_path / "junk.flac").read_bytes())
    bare[26:42] = bytes(16)
    (tmp_path / "junk.flac").write_bytes(bare)
    assert plays.begin({tmp_path / "junk.flac": None}) == {tmp_path / "junk.flac": None}


def test_what_the_decoder_stops_at_says_little_of_the_file(tmp_path: Path) -> None:
    """Killed, or at a loss with the sound it was given, it isn't the file that doesn't open."""

    def said(code: int, text: str) -> tuple[bool, bool]:
        heard = plays._said_by(subprocess.CompletedProcess([], code, b"", text.encode()))
        return heard.opened, heard.fault

    assert said(-9, "") == said(2, "ERROR: Empty fingerprint") == (True, False)
    assert said(2, "ERROR: Could not create an audio converter instance") == (True, False)
    assert said(2, "ERROR: Could not open the input file (Invalid data)") == (False, False)
    assert said(3, "ERROR: Error decoding the audio source (Invalid data)") == (True, True)


@pytest.mark.skipif(not HAS_FPCALC, reason="needs fpcalc, which the image has")
def test_the_first_seconds_of_a_folder(tmp_path: Path) -> None:
    names = ("silence.mp3", "silence.flac", "silence.ogg", "silence.wv")
    for name in names:
        shutil.copyfile(made.SILENCE / name, tmp_path / name)
    # One that begins as an M4A, and holds nothing of one, and a damaged one, long enough: the
    # decoder stops at each, and goes on with the rest.
    (tmp_path / "b.m4a").write_bytes(made.mp4(9000))
    damaged = bytearray(made.flac(20))
    damaged[30] ^= 1  # not silent, so that what is lost of it isn't what it held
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
