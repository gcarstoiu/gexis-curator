# SPDX-License-Identifier: GPL-3.0-or-later
"""What the scan reads of a file beyond the kept tags, for the Library's filters (decision
0053): its rate and depth, and whether it has lyrics, a tempo, a key and moods."""

import shutil
from pathlib import Path

from mediafile import MediaFile

from gexis_curator import several
from gexis_curator.scan import READ_VERSION, read_file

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
