# SPDX-License-Identifier: GPL-3.0-or-later
"""What the scan reads of a file beyond the kept tags, for the Library's filters (decision
0053): its rate and depth, and whether it has lyrics, a tempo, a key and moods."""

import os
import shutil
from pathlib import Path

import mutagen
import pytest
from mediafile import MediaFile

from gexis_curator import scan, several
from gexis_curator.scan import READ_VERSION, read_file, read_folder

AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


def test_the_extra_facts(tmp_path: Path) -> None:
    path = tmp_path / "01.flac"
    shutil.copyfile(AUDIO / "silence.flac", path)
    bare = read_file(path)
    assert bare["read_v"] == READ_VERSION
    assert bare["extra"]["samplerate"] > 0 and bare["extra"]["bitdepth"] > 0
    # Values since read version 3 (decision 0056); none reads as not having one.
    assert {k: bare["extra"][k] for k in ("lyrics", "bpm", "key", "mood", "old")} == {
        "lyrics": "",
        "bpm": 0,
        "key": "",
        "mood": [],
        "old": [],
    }
    assert bare["extra"]["bitrate"] > 0
    media = MediaFile(str(path))
    media.bpm, media.initial_key = 98, "Am"
    media.save()
    several.write(path, {"mood": ["calm"]}, False)
    path.with_suffix(".txt").write_text("words\n")
    tagged = read_file(path)["extra"]
    assert (tagged["bpm"], tagged["key"], tagged["mood"]) == (98, "Am", ["calm"])
    assert tagged["lyrics"] == "plain"
    path.with_suffix(".lrc").write_text("[00:00.10] la\n")
    assert read_file(path)["extra"]["lyrics"] == "synced"


def test_the_album_artists_a_file_credits(tmp_path: Path) -> None:
    """Read version 4 (rc.19 findings): the album artists a file credits, as Rename files
    the album (decision 0062), in its album artists' list or its album artist's several
    values; one name alone isn't kept."""
    for ext in ("flac", "mp3"):
        path = tmp_path / f"01.{ext}"
        shutil.copyfile(AUDIO / f"silence.{ext}", path)
        media = MediaFile(str(path))
        media.albumartist = "Tin Roof & Kite Season"
        media.save()
        assert "albumartists" not in read_file(path)["tags"]
        media.albumartists = ["Tin Roof", "Kite Season"]
        media.save()
        assert read_file(path)["tags"]["albumartists"] == ["Tin Roof", "Kite Season"]
        # Read version 5 (decision 0080): their MusicBrainz artists, in the same order.
        assert "mbartists" not in read_file(path)["tags"]
        media.mb_albumartistids = ["a1", "k2"]
        media.save()
        assert read_file(path)["tags"]["mbartists"] == ["a1", "k2"]
    several_values = tmp_path / "02.flac"
    shutil.copyfile(AUDIO / "silence.flac", several_values)
    several.write(several_values, {"albumartist": ["Tin Roof", "Kite Season"]}, False)
    assert read_file(several_values)["tags"]["albumartists"] == ["Tin Roof", "Kite Season"]


def test_a_part_that_cant_be_read_is_left_out_and_named(tmp_path: Path) -> None:
    """A damaged picture, or lyrics no one may open: the file's album failed whole, and was
    neither in the library nor listed."""
    for name in ("01.ogg", "02.ogg", "03.mp3"):
        shutil.copyfile(AUDIO / f"silence{Path(name).suffix}", tmp_path / name)
    song = mutagen.File(tmp_path / "02.ogg")
    song["title"], song["metadata_block_picture"] = "Song", "not a picture at all"
    song.save()
    words = tmp_path / "03.lrc"
    words.write_text("[00:00.10] la\n")
    os.chmod(words, 0)
    found = read_folder("", {"root": str(tmp_path), "known": {}, "stale": []}, None)["files"]  # type: ignore[arg-type]
    assert [f.get("error") for f in found] == [None] * 3
    assert [f["extra"].get("unread") for f in found] == [
        None,
        ["a picture"],
        ["the lyrics beside it"],
    ]
    assert (found[1]["tags"]["title"], found[1]["images"]) == ("Song", 0)
    # The disk may give them another time; a damaged picture stays damaged.
    assert [f["read_v"] - READ_VERSION for f in found] == [0, 0, -1]


def test_a_file_the_tag_layer_stumbles_over_is_one_that_cant_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("01.mp3", "02.mp3"):
        shutil.copyfile(AUDIO / "silence.mp3", tmp_path / name)
    real = MediaFile

    def stumbles(path: str) -> MediaFile:
        if path.endswith("02.mp3"):
            raise IndexError("list index out of range")
        return real(path)

    monkeypatch.setattr(scan, "MediaFile", stumbles)
    found = read_folder("", {"root": str(tmp_path), "known": {}, "stale": []}, None)["files"]  # type: ignore[arg-type]
    assert [f.get("error") for f in found] == [None, "IndexError: list index out of range"]
