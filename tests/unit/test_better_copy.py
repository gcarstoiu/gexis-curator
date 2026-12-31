# SPDX-License-Identifier: GPL-3.0-or-later
"""Of two copies of one release the whole one is the better, before format and rate."""

from gexis_curator import duplicates
from gexis_curator.proposals import best_first


def member(name: str, tracks: int, written: bool = False) -> dict[str, object]:
    return {"id": name, "written": written, "tracks": {(1, n) for n in range(tracks)}}


def test_pairs_keep_the_whole_album_before_the_better_format() -> None:
    quality = {"flac part": (0, -900), "mp3 whole": (1, -128), "mp3 part": (1, -320)}
    copies = [member("flac part", 6), member("mp3 part", 6), member("mp3 whole", 12)]
    assert [m["id"] for m in best_first(copies, quality)] == ["mp3 whole", "flac part", "mp3 part"]
    # Of two whole ones, lossless then rate; a copy written already stays first.
    quality = {"a": (1, -320), "b": (0, -900)}
    assert [m["id"] for m in best_first([member("a", 12), member("b", 12)], quality)] == ["b", "a"]
    written = [member("a", 12), member("b", 12, written=True)]
    assert [m["id"] for m in best_first(written, quality)] == ["b", "a"]


def copy(folder: str, tracks: int, lossless: bool, kbps: int = 0) -> duplicates.Copy:
    made = duplicates.Copy(folder, "library", "rel", files=[f"{n}" for n in range(tracks)])
    made.tracks = {(1 + n // 6, n % 6 + 1): ("", 0.0) for n in range(tracks)}
    made.lossless, made.kbps = lossless, kbps
    return made


def test_duplicates_keep_the_whole_album_before_the_better_format() -> None:
    part, whole = copy("part", 6, True), copy("whole", 12, False, 128)
    ranked = sorted([part, whole], key=lambda c: c.rank(), reverse=True)
    assert [c.folder for c in ranked] == ["whole", "part"]
    assert duplicates.suggested(ranked) == {"part": "whole"}
