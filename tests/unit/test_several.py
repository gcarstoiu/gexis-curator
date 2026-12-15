# SPDX-License-Identifier: GPL-3.0-or-later
"""Several artists and album artists in every format mediafile writes (Phase 7)."""

from __future__ import annotations

import shutil
from pathlib import Path

import mutagen.id3
import pytest
from mediafile import MediaFile

from gexis_curator import several, writing

AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
FORMATS = sorted(p.name for p in AUDIO.glob("silence*"))


@pytest.mark.parametrize("name", FORMATS)
def test_several_values_are_written_and_read_back(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    shutil.copyfile(AUDIO / name, path)
    media = MediaFile(str(path))
    media.artist, media.albumartist = "Old", "Old album artist"
    media.save()
    sound = writing.examine(path).digest
    several.write(path, {"artist": ["A", "B"], "albumartist": ["C", "D"]}, v23=False)
    assert several.read(path) == {"artist": ["A", "B"], "albumartist": ["C", "D"]}
    assert writing.examine(path).digest == sound
    # beets and mediafile read the first value, as before.
    assert (MediaFile(str(path)).artist, MediaFile(str(path)).albumartist) == ("A", "C")


def test_a_file_without_the_tags_reads_as_none(tmp_path: Path) -> None:
    path = tmp_path / "silence.flac"
    shutil.copyfile(AUDIO / "silence.flac", path)
    assert several.read(path) == {}


def test_id3v2_3_joins_several_values_with_a_slash(tmp_path: Path) -> None:
    path = tmp_path / "silence.mp3"
    shutil.copyfile(AUDIO / "silence.mp3", path)
    several.write(path, {"artist": ["A", "B"]}, v23=True)
    tags = mutagen.id3.ID3(str(path))  # type: ignore[no-untyped-call]
    assert tags.version[:2] == (2, 3)
    assert several.read(path) == {"artist": ["A/B"]}


@pytest.mark.parametrize(
    ("kind", "v23", "family"),
    [
        ("MP3", False, "id3v24"),
        ("AIFF", True, "id3v23"),
        ("OggOpus", False, "vorbis"),
        ("MP4", True, "mp4"),
        ("WavPack", False, "ape"),
        ("ASF", False, "asf"),
    ],
)
def test_each_kind_has_its_family(kind: str, v23: bool, family: str) -> None:
    assert several.family(kind, v23) == family
