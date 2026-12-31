# SPDX-License-Identifier: GPL-3.0-or-later
"""An album with one Ogg or Opus file whose embedded picture is damaged. A check reads such a
file "without a part of it", keeps it and lists it; what works on its album goes on, and the
damaged picture is a picture that can't be read: no cover where one is looked for, and its bytes
as they are in the file, written, copied, moved and undone."""

import shutil
from pathlib import Path
from typing import Any

import mutagen
import pytest
from mediafile import MediaFile
from test_undoing import Curator

from gexis_curator import albums, applying, editing, scan

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


def damaged(path: Path, title: str = "Song") -> Path:
    """As scan's own test makes one: the picture isn't one, the rest is well."""
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SILENCE / f"silence{path.suffix}", path)
    song: Any = mutagen.File(path)
    song["title"], song["album"], song["artist"] = title, "Tide", "Band"
    song["metadata_block_picture"] = "not a picture at all"
    song.save()
    return path


def well(path: Path, title: str = "Song") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SILENCE / f"silence{path.suffix}", path)
    media = MediaFile(str(path))
    media.title, media.album, media.artist = title, "Tide", "Band"
    media.save()
    return path


@pytest.fixture(params=[".ogg", ".opus"])
def album(request: Any, tmp_path: Path) -> Path:
    here = tmp_path / "music" / "Old"
    damaged(here / f"1{request.param}", "Song 1")
    well(here / f"2{request.param}", "Song 2")
    # The check reads it, and only says so.
    read = scan.read_file(here / f"1{request.param}")
    assert "error" not in read and read["extra"]["unread"] == ["a picture"]
    return here


def change(name: str, was: str, to: str, new: str | None = None) -> dict[str, Any]:
    return {
        "file": name,
        "tags": [{"field": "title", "from": was, "to": to}] if was != to else [],
        "path": {"from": f"Old/{name}", "to": f"{new}/{name}"} if new else None,
    }


def test_its_tags_can_be_written(album: Path, tmp_path: Path) -> None:
    """Use, Edit, Clean up: applying._file."""
    kind = album.glob("1.*").__next__().suffix
    done = Curator(tmp_path).apply(
        "Old", [change(f"1{kind}", "Song 1", "One" * 2000)], tags_only=True, release="r"
    )
    assert done["state"] == "applied", done


def test_it_can_be_copied_into_the_library(album: Path, tmp_path: Path) -> None:
    """No cover file beside it: applying._embedded looks at its pictures."""
    kind = album.glob("1.*").__next__().suffix
    (tmp_path / "library").mkdir()
    changes = [change(f"{n}{kind}", f"Song {n}", f"Song {n}", "Band/Tide") for n in (1, 2)]
    done = Curator(tmp_path).apply(
        "Old", changes, mode="copy", target=str(tmp_path / "library"), lands=True
    )
    assert done["state"] == "applied", done


def test_it_can_be_renamed(album: Path, tmp_path: Path) -> None:
    kind = album.glob("1.*").__next__().suffix
    changes = [change(f"{n}{kind}", f"Song {n}", f"Song {n}", "Band/Tide") for n in (1, 2)]
    done = Curator(tmp_path).apply("Old", changes)
    assert done["state"] == "applied", done


def test_a_cover_can_take_the_damaged_ones_place(album: Path, tmp_path: Path) -> None:
    """Chosen by hand: applying._edit."""
    from test_small_covers import picture

    kind = album.glob("1.*").__next__().suffix
    (tmp_path / "new.jpg").write_bytes(picture(600))
    done = Curator(tmp_path).apply(
        "Old",
        [change(f"{n}{kind}", "x", "x") for n in (1, 2)],
        cover_path=str(tmp_path / "new.jpg"),
        by_hand=True,
    )
    assert done["state"] == "applied", done


def test_covers_look_at_what_it_has(album: Path) -> None:
    """Look up covers, and Refresh: editing._cover_there."""
    names = sorted(p.name for p in album.iterdir())
    assert editing._cover_there(album, [], names, True) is None


def test_its_cover_is_shown(album: Path) -> None:
    """GET …/album/cover, for each time a list shows it: albums.embedded."""
    assert albums.embedded(album) is None


def test_the_worker_reads_it(album: Path) -> None:
    assert [f["name"] for f in applying._audio(album)]


def raw(path: Path) -> list[str]:
    opened: Any = mutagen.File(path)
    return list(opened["metadata_block_picture"])


def test_its_bytes_stay_as_they_are_when_tags_are_written_and_when_undone(
    album: Path, tmp_path: Path
) -> None:
    kind = album.glob("1.*").__next__().suffix
    before = (album / f"1{kind}").read_bytes()
    curator = Curator(tmp_path)
    done = curator.apply("Old", [change(f"1{kind}", "Song 1", "One")], tags_only=True, release="r")
    assert done["state"] == "applied", done
    assert raw(album / f"1{kind}") == ["not a picture at all"]
    assert (album / f"1{kind}").read_bytes() != before
    curator.undo(1, "Old")
    assert (album / f"1{kind}").read_bytes() == before


def test_a_new_cover_takes_its_place_as_any_picture_is(album: Path, tmp_path: Path) -> None:
    from test_small_covers import picture

    kind = album.glob("1.*").__next__().suffix
    before = (album / f"1{kind}").read_bytes()
    new = picture(600)
    (tmp_path / "new.jpg").write_bytes(new)
    curator = Curator(tmp_path)
    done = curator.apply(
        "Old",
        [change(f"{n}{kind}", "x", "x") for n in (1, 2)],
        cover_path=str(tmp_path / "new.jpg"),
        by_hand=True,
    )
    assert done["state"] == "applied", done
    assert [i.data for i in MediaFile(str(album / f"1{kind}")).images or []] == [new]
    curator.undo(1, "Old")
    assert (album / f"1{kind}").read_bytes() == before


def test_the_check_names_what_it_couldnt_read(album: Path) -> None:
    kind = album.glob("1.*").__next__().suffix
    read = scan.read_file(album / f"1{kind}")
    assert read["images"] == 0 and read["extra"]["unread"] == ["a picture"]
