# SPDX-License-Identifier: GPL-3.0-or-later
"""One file of an album that the tag layer stumbles over, where the check has minded that
(scan._Parts, "read without a part of it") and what comes after it doesn't."""

import shutil
import struct
from pathlib import Path
from typing import Any

import mutagen
import pytest
from mediafile import MediaFile
from mutagen.apev2 import BINARY, EXTERNAL, APEValue

from gexis_curator import editing, plays, scan, tags

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


def song(path: Path, title: str) -> Path:
    shutil.copyfile(SILENCE / f"silence{path.suffix}", path)
    media = MediaFile(str(path))
    media.title, media.album, media.artist, media.track = title, "Tide", "Band", 1
    media.save()
    return path


@pytest.fixture(params=[(".ape", BINARY), (".wv", EXTERNAL)], ids=["binary", "external"])
def album(request: Any, tmp_path: Path) -> Path:
    """An APEv2 tag's item has a kind: text, binary, or an address (external). One of a text
    field that isn't text, by a program's choice or a damaged byte."""
    ending, kind = request.param
    song(tmp_path / f"1{ending}", "One")
    odd = song(tmp_path / f"2{ending}", "Two")
    opened: Any = mutagen.File(odd)
    opened["Year"] = APEValue(b"2001" if kind == BINARY else "2001", kind)  # type: ignore[no-untyped-call]
    opened.save()
    assert scan.read_file(odd)["extra"]["unread"] == ["a tag"]
    return tmp_path


def item(opened: Any) -> tuple[int, str]:
    """The kind of the Year item and what it holds."""
    return opened["Year"].kind, repr(opened["Year"].value)


def test_all_its_tags_are_shown(album: Path) -> None:
    """GET …/album/tags."""
    names = sorted(p.name for p in album.iterdir())
    read = tags.read_album(album, names)
    assert len(read) == 2
    assert [f.get("unshown") for f in read] == [None, ["year", "month", "day"]]


@pytest.mark.parametrize("asked", [{"album": {"genre": "Rock"}}, {"rename": True}])
def test_it_can_be_edited_and_renamed(album: Path, asked: dict[str, Any]) -> None:
    """Edit, Rename, Covers and Lyrics all go through edit_album; the album fails whole."""
    odd = next(album.glob("2.*"))
    before: Any = mutagen.File(odd)
    held = item(before)
    done = editing.edit_album("", {"root": str(album), **asked}, None)  # type: ignore[arg-type]
    assert done["state"] == "edited", done
    after: Any = mutagen.File(odd)
    assert item(after) == held
    assert tags.read_file(next(album.glob("2.*")))["unshown"] == ["year", "month", "day"]


def test_a_header_gone_bad_since_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The health check is for files that went bad on the disk, whose size and time are the
    same: such a WMA took what is known of the other tracks of its album with it, and none is
    named."""
    monkeypatch.setattr(plays, "whole", lambda *_: None)
    good, bad = song(tmp_path / "1.wma", "One"), song(tmp_path / "2.wma", "Two")
    data = bytearray(bad.read_bytes())
    data[46:54] = struct.pack("<Q", 10)  # how long the first object of its header is
    bad.write_bytes(data)
    files = [{"folder": "", "name": p.name, "length": 0.5} for p in (good, bad)]
    done = plays.play_album("", {"root": str(tmp_path), "files": files}, None)  # type: ignore[arg-type]
    assert [f["name"] for f in done["files"]] == ["1.wma", "2.wma"]
