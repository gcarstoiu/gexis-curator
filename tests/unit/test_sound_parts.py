# SPDX-License-Identifier: GPL-3.0-or-later
"""The sound analysis's parts (Phase 16; decisions 0046 and 0047): several genres and moods
in each format, what counts as sure at each level, what would be written, and the
schedule."""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import mutagen.id3
import pytest
from mediafile import MediaFile

from gexis_curator import analysis, several, sound, writing
from gexis_curator.applying import _edit

AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
FORMATS = sorted(p.name for p in AUDIO.glob("silence*"))


def _copy(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    shutil.copyfile(AUDIO / name, path)
    return path


@pytest.mark.parametrize("name", FORMATS)
def test_several_genres_and_moods_are_written_and_read_back(tmp_path: Path, name: str) -> None:
    path = _copy(tmp_path, name)
    audio = writing.examine(path).digest
    several.write(path, {"genre": ["Rock", "Indie Rock"], "mood": ["Happy", "Party"]}, v23=False)
    found = several.read(path)
    assert found["genre"] == ["Rock", "Indie Rock"]
    assert found["mood"] == ["Happy", "Party"]
    assert writing.examine(path).digest == audio
    assert MediaFile(str(path)).genre == "Rock"


def test_id3v2_3_keeps_moods_in_a_user_text_frame(tmp_path: Path) -> None:
    path = _copy(tmp_path, "silence.mp3")
    several.write(path, {"mood": ["Happy", "Sad"]}, v23=True)
    tags = mutagen.id3.ID3(str(path))  # type: ignore[no-untyped-call]
    assert tags.version[:2] == (2, 3)
    assert "TMOO" not in tags and tags["TXXX:MOOD"].text == ["Happy/Sad"]
    assert several.read(path)["mood"] == ["Happy/Sad"]
    # Back to ID3v2.4: TMOO, and the user text frame goes.
    several.write(path, {"mood": ["Happy"]}, v23=False)
    tags = mutagen.id3.ID3(str(path))  # type: ignore[no-untyped-call]
    assert tags["TMOO"].text == ["Happy"] and "TXXX:MOOD" not in tags
    several.write(path, {"mood": []}, v23=False)
    assert "mood" not in several.read(path)


def test_apply_writes_a_mood_to_an_id3v2_3_file(tmp_path: Path) -> None:
    path = _copy(tmp_path, "silence.mp3")
    _edit([{"field": "mood", "from": None, "to": "Happy/Party"}], None, True)(path)
    assert several.read(path)["mood"] == ["Happy/Party"]


TRACK: dict[str, Any] = {
    "bpm": 121.6,
    "bpm_confidence": 1.2,
    "keys": {
        "bgate": ["A", "minor", 0.8],
        "edma": ["A", "minor", 0.8],
        "temperley": ["C", "major", 0.6],
    },
    "moods": {"mood_happy": 0.7, "mood_party": 0.9, "voice_instrumental": 0.55},
}


def test_levels_follow_finding_011() -> None:
    assert not analysis.tempo_sure(TRACK, "sure")
    assert analysis.tempo_sure(TRACK, "fairly") and analysis.tempo_sure(TRACK, "any")
    assert not analysis.tempo_sure({**TRACK, "bpm_confidence": 1.5}, "sure")
    assert analysis.tempo_sure({**TRACK, "bpm_confidence": 1.51}, "sure")
    assert not analysis.key_sure(TRACK, "sure")
    assert analysis.key_sure(TRACK, "fairly")
    assert analysis.moods_sure(TRACK, "sure") == ["Party"]
    assert analysis.moods_sure(TRACK, "fairly") == ["Happy", "Party"]
    assert analysis.moods_sure(TRACK, "any") == ["Happy", "Party", "Instrumental"]
    styles = [
        ["Rock---Indie Rock", 0.4],
        ["Electronic---Industrial", 0.35],
        ["Rock---Industrial", 0.33],
    ]
    styles += [["Pop---Indie Pop", 0.31], ["Jazz---Swing", 0.15]]
    # One name once; at most three; the album's mean activation against the level.
    assert analysis.styles_sure(styles, "sure") == ["Indie Rock", "Industrial", "Indie Pop"]
    assert analysis.styles_sure(styles[3:], "any") == ["Indie Pop", "Swing"]


def test_notation() -> None:
    assert analysis.notation(["A", "minor", 0.8]) == "Am"
    assert analysis.notation(["F#", "major", 0.8]) == "F#"


def test_a_tempo_or_key_already_there_is_kept_and_moods_are_added(tmp_path: Path) -> None:
    path = _copy(tmp_path, "silence.flac")
    media = MediaFile(str(path))
    media.bpm = 98
    media.save()
    several.write(path, {"mood": ["party"], "genre": ["Rock"]}, v23=False)
    want = analysis.wanted(path, TRACK, ["Indie Rock"], "fairly", v23=False)
    assert want == {
        "initial_key": "Am",
        "mood": ["party", "Happy"],
        "genre": ["Rock", "Indie Rock"],
    }


def test_an_id3v2_3_file_gets_one_joined_value(tmp_path: Path) -> None:
    path = _copy(tmp_path, "silence.mp3")
    media = MediaFile(str(path), id3v23=True)
    media.genre = "Rock"
    media.save()
    want = analysis.wanted(path, TRACK, ["Indie Rock"], "fairly", v23=True)
    assert want["genre"] == "Rock/Indie Rock" and want["mood"] == "Happy/Party"
    assert want["bpm"] == 122


def test_settings_are_checked() -> None:
    current = dict(sound.DEFAULTS)
    assert sound.clean({"when": "between", "from": "22:30", "until": "06:00"}, current)
    assert sound.clean({"from": "25:00"}, current) is None
    assert sound.clean({"at": 0}, current) is None
    assert sound.clean({"at": True}, current) is None
    assert sound.clean({"at": sound.cores() + 1}, current) is None
    assert sound.clean({"priority": "normal", "sure": "any"}, current)
    assert sound.clean({"from": "07:00"}, current) is None  # the same as until
    assert sound.clean({"colour": "red"}, current) is None


@pytest.mark.parametrize(
    ("start", "end", "at", "now"),
    [
        ("01:00", "07:00", "03:00", True),
        ("01:00", "07:00", "07:00", False),
        ("22:00", "06:00", "23:30", True),
        ("22:00", "06:00", "05:59", True),
        ("22:00", "06:00", "12:00", False),
    ],
)
def test_the_window(start: str, end: str, at: str, now: bool) -> None:
    chosen = {**sound.DEFAULTS, "when": "between", "from": start, "until": end}
    hour, minute = (int(p) for p in at.split(":"))
    pace = sound.pace(chosen, datetime(2026, 12, 17, hour, minute))
    assert pace.now is now
    assert pace.until == (None if now else start)
    assert pace.nice == 19


def test_paused_and_full_power() -> None:
    assert not sound.pace({**sound.DEFAULTS, "when": "paused"}).now
    full = sound.pace({**sound.DEFAULTS, "priority": "normal", "at": sound.cores()})
    assert full.now and full.nice == 0 and full.at == sound.cores()
