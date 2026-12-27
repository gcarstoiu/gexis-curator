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

from gexis_curator import hear, plays

HAS_FPCALC = shutil.which("fpcalc") is not None
HAS_FLAC = shutil.which("flac") is not None
HAS_HEAR = shutil.which(hear.PROGRAM) is not None
needs_hear = pytest.mark.skipif(not HAS_HEAR, reason="needs curator-hear (native/hear.c)")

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
    # How likely that is heard: hardly under two seconds, clearly from ten on.
    assert [found(n)["grade"] for n in (1.2, 4, 12)] == [1, 2, 3]
    # A tenth of a short one is much.
    data = made.mp3(30)
    assert [found(n, 30)["grade"] for n in (2.5, 4)] == [2, 3]


def test_an_mp3_of_varied_rate_is_timed_by_its_own_list() -> None:
    # Its first half takes a quarter of its bytes.
    places = bytes([round(n * 1.28) for n in range(50)] + [64 + round(n * 3.84) for n in range(50)])
    assert plays._time_at(0.25, places) == pytest.approx(0.5, abs=0.01)
    assert plays._time_at(0.625, places) == pytest.approx(0.75, abs=0.01)
    assert plays._time_at(0.4, b"") == 0.4


def said(found: dict[str, Any] | None) -> tuple[Any, ...]:
    """How many places, how much is lost, where it begins, and how likely it is heard."""
    if found is None:
        return ()
    return (found["count"], round(found["lost"], 1), found["at"], found["grade"])


@needs_hear
def test_what_is_damaged_inside(tmp_path: Path) -> None:
    data = bytearray(SORTS["a.mp3"])
    at = len(data) // 2
    spot = len(made.MP3_FRAME) * 100  # 2.6 seconds of it
    lost = (bytes(range(1, 251)) * (spot // 250 + 1))[:spot]
    data[at : at + 9 * spot // 10] = lost[: 9 * spot // 10]
    (tmp_path / "a.mp3").write_bytes(data)
    assert plays.ends(tmp_path / "a.mp3", 200) is None  # not seen by its ends
    found = plays.whole(tmp_path / "a.mp3", 200)
    assert said(found) == (1, 2.4, 100, 3)
    assert found is not None and found["why"] == "A dropout of 2.4 s, 1:40 into it."
    data[at // 2 : at // 2 + spot] = lost
    (tmp_path / "a.mp3").write_bytes(data)
    found = plays.whole(tmp_path / "a.mp3", 200)
    assert said(found) == (2, 5.0, 50, 3)
    assert found is not None and found["small"] and found["plays"]
    assert [round(at) for at, _took in found["places"]] == [50, 100]
    # Less than that is less likely heard.
    data = bytearray(SORTS["a.mp3"])
    data[at : at + spot // 5] = lost[: spot // 5]
    (tmp_path / "a.mp3").write_bytes(data)
    assert said(plays.whole(tmp_path / "a.mp3", 200)) == (1, 0.5, 100, 2)
    # A tag between two files made one is no damage.
    for tag in (b"ID3\4\0\0\0\0\x20\0" + bytes(4096), TAGS["ID3v1"], b"APETAGEX" + bytes(9000)):
        (tmp_path / "b.mp3").write_bytes(made.mp3(60, says=False) + tag + made.mp3(60, says=False))
        assert plays.whole(tmp_path / "b.mp3", 120) is None


def test_a_wavpack_file_whose_last_block_holds_no_sound(tmp_path: Path) -> None:
    """The place it gives was taken for the end of the music: 0:00."""
    path = tmp_path / "a.wv"
    path.write_bytes(made.closed((made.SILENCE / "silence.wv").read_bytes()))
    media = mutagen.File(path)
    assert plays.whole(path, media.info.length) is None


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
    assert found is not None and found["kind"] == ("damaged" if HAS_HEAR else "checksum")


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


@needs_hear
@pytest.mark.parametrize(
    ("gone", "spots", "lost"),
    [
        ((0, 0), (100,), (1, 0.05, 5, 1)),
        ((0, 0), (100, 300, 320, 900), (4, 0.2, 5, 1)),
        ((0, 0), (0,), (1, 0.05, 0, 1)),
        ((0, 0), range(0, 780, 20), (39, 1.95, 0, 1)),
        ((0, 0), range(100, 1000, 20), (45, 2.25, 5, 3)),
        # Those in a row are one place, and a second without a sound is clearly heard.
        ((0, 0), range(100, 110), (1, 0.5, 5, 2)),
        ((0, 0), range(100, 139), (1, 1.95, 5, 3)),
        ((100, 104), (), (1, 0.2, 5, 1)),
        ((100, 160), (), (1, 3.0, 5, 3)),
        ((0, 10), (), (1, 0.5, 0, 2)),
        ((0, 60), (900,), (2, 3.05, 0, 3)),
        # In its last moment, which no one hears: only its checksum tells.
        ((0, 0), (1195,), ()),
        ((0, 0), (), ()),
    ],
)
def test_what_damage_takes_of_a_flac_file(
    tmp_path: Path, gone: tuple[int, int], spots: Iterable[int], lost: tuple[Any, ...]
) -> None:
    """Hundreds of damaged FLAC files that play were said not to (rc.33 findings)."""
    (tmp_path / "a.flac").write_bytes(hurt_flac(gone, spots))
    found = plays.whole(tmp_path / "a.flac", 60)
    if not lost:
        assert found == (plays.ANOTHER if HAS_FLAC else None)
        return
    assert found is not None and found["small"] is found["plays"] is True
    count, seconds, at, grade = lost
    assert (found["count"], found["at"], found["grade"]) == (count, at, grade)
    assert found["lost"] == pytest.approx(seconds, abs=0.06)
    # Where it is, for its line on the page.
    assert len(found["places"]) == count and round(found["places"][0][0]) == at


@pytest.mark.skipif(not (HAS_HEAR and HAS_FPCALC), reason="needs both, which the image has")
def test_a_damaged_flac_file_is_measured_as_it_is_loaded(tmp_path: Path) -> None:
    for name, gone in (("little", (20, 23)), ("much", (20, 70))):
        (tmp_path / f"{name}.flac").write_bytes(hurt_flac(gone))
    found = plays.begin(dict.fromkeys(sorted(tmp_path.iterdir())))
    assert [w and w["grade"] for w in found.values()] == [1, 3]


@needs_hear
def test_every_sort_of_file_is_heard_to_its_end(tmp_path: Path) -> None:
    """Whole ones have no gap, and what isn't one isn't opened."""
    # Monkey's Audio and Musepack are headers alone there (make_rare.py).
    files = [p for p in made.SILENCE.glob("silence*") if p.suffix not in (".ape", ".mpc")]
    whole = sorted(files)
    assert len(whole) >= 8
    for path in whole:
        came = hear.hear(path, 60)
        assert came is not None and came.opened, path.name
        assert (came.places, came.grade()) == (0, 0), path.name
    (tmp_path / "a.mp3").write_bytes(b"nothing of the sort" * 900)
    came = hear.hear(tmp_path / "a.mp3", 60)
    assert came is not None and (came.opened, came.grade()) == (False, 4)
    assert plays.whole(tmp_path / "a.mp3", 60) == plays.NOT_OPENED


def heard(*gaps: tuple[float, float, float], **more: Any) -> hear.Heard:
    each = tuple(hear.Gap(*g) for g in gaps)
    lost, longest = sum(g.took for g in each), max((g.took for g in each), default=0.0)
    ways: dict[str, Any] = {"opened": True, "length": 200.0, "end": 200.0, "more": 0, "errors": 1}
    return hear.Heard(
        **{**ways, "gaps": each, "lost": lost, "longest": longest, "peak": 1.0, **more}
    )


def test_how_likely_damage_is_heard() -> None:
    short, loud, quiet = 0.09, -14.0, -62.0
    assert heard().grade() == 0
    assert heard(*[(n, short, loud) for n in range(4)]).grade() == 1
    # Many of them, longer ones, or more of it in all.
    assert heard(*[(n, short, loud) for n in range(10)]).grade() == 2
    assert heard((1, 0.3, loud)).grade() == heard(*[(n, 0.2, loud) for n in range(6)]).grade() == 2
    assert heard((1, 1.2, loud)).grade() == heard(*[(n, 0.2, loud) for n in range(11)]).grade() == 3
    # In silence no one notices short ones; a long one is one all the same.
    assert heard(*[(n, short, quiet) for n in range(15)]).grade() == 1
    assert heard((1, 0.3, quiet)).grade() == 2
    # Far louder than music can be; but whole MP3s go over full scale too.
    assert heard((1, short, loud), peak=4.6).grade() == 3
    assert heard(peak=2.2, errors=0).grade() == 0


def test_the_line_of_a_file_damaged_everywhere() -> None:
    line = heard(*[(n / 5, 0.05, -14.0) for n in range(1000)]).line()
    assert len(line) <= hear.KEPT and line[0][0] == 0
    assert line[-1][0] + line[-1][1] == pytest.approx(199.85, abs=0.1)
    assert heard((3.14159, 0.0934, -14.0)).line() == [[3.14, 0.093]]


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
