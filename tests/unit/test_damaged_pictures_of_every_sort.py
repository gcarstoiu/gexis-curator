# SPDX-License-Identifier: GPL-3.0-or-later
"""A picture that can't be read in each sort of file that holds them goes through the one reader
(media.py): no picture where one is looked for, and the file's own bytes kept as they are when
its tags are written, when it is copied and renamed, when a new cover is put in, and by Undo.

Which damage each sort can have and still open is the sort's own: mutagen refuses a FLAC file
whose picture block is cut off, an ID3 tag with a frame that stops, an MP4 whose atom is cut. What
opens is a picture that isn't one (an APIC, a covr atom, a "Cover Art" item holding what is not
an image) and, for Vorbis comments and WMA, text that doesn't decode (test_damaged_pictures)."""

import shutil
from pathlib import Path
from typing import Any

import mutagen
import mutagen.apev2
import mutagen.flac
import mutagen.id3
import mutagen.mp4
import pytest
from mediafile import MediaFile
from test_undoing import Curator

from gexis_curator import albums, applying, editing, scan

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


def _flac(song: Any) -> None:
    picture = mutagen.flac.Picture()  # type: ignore[no-untyped-call]
    picture.data, picture.mime = b"not an image", "image/jpeg"
    song.add_picture(picture)


def _mp4(song: Any) -> None:
    song["covr"] = [
        mutagen.mp4.MP4Cover(  # type: ignore[no-untyped-call]
            b"not an image", imageformat=mutagen.mp4.MP4Cover.FORMAT_JPEG
        )
    ]


def _mp3(song: Any) -> None:
    if song.tags is None:
        song.add_tags()
    apic = mutagen.id3.APIC(  # type: ignore[no-untyped-call]
        encoding=0, mime="image/jpeg", type=3, desc="", data=b"junk"
    )
    song.tags.add(apic)


def _ape(song: Any) -> None:
    if song.tags is None:
        song.add_tags()
    song["Cover Art (Front)"] = mutagen.apev2.APEValue(b"junk", mutagen.apev2.BINARY)  # type: ignore[no-untyped-call]


SORTS = {".flac": _flac, ".m4a": _mp4, ".mp3": _mp3, ".ape": _ape, ".wv": _ape}


def made(path: Path, title: str, odd: bool) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SILENCE / f"silence{path.suffix}", path)
    media = MediaFile(str(path))
    media.title, media.album, media.artist = title, "Tide", "Band"
    media.save()
    if odd:
        song: Any = mutagen.File(path)
        SORTS[path.suffix](song)
        song.save()
    return path


@pytest.fixture(params=sorted(SORTS))
def album(request: Any, tmp_path: Path) -> tuple[Path, str]:
    kind: str = request.param
    here = tmp_path / "music" / "Old"
    made(here / f"1{kind}", "Song 1", True)
    made(here / f"2{kind}", "Song 2", False)
    return here, kind


def change(name: str, was: str, to: str, new: str | None = None) -> dict[str, Any]:
    return {
        "file": name,
        "tags": [{"field": "title", "from": was, "to": to}] if was != to else [],
        "path": {"from": f"Old/{name}", "to": f"{new}/{name}"} if new else None,
    }


def test_the_check_reads_the_file_all_the_same(album: tuple[Path, str]) -> None:
    here, kind = album
    read = scan.read_file(here / f"1{kind}")
    assert "error" not in read and read["tags"]["title"] == "Song 1"


def test_tags_written_a_copy_made_and_undone(album: tuple[Path, str], tmp_path: Path) -> None:
    here, kind = album
    first = here / f"1{kind}"
    before = first.read_bytes()
    curator = Curator(tmp_path)
    done = curator.apply("Old", [change(f"1{kind}", "Song 1", "One")], tags_only=True, release="r")
    assert done["state"] == "applied", done
    assert MediaFile(str(first)).title == "One"
    curator.undo(1, "Old")
    assert first.read_bytes() == before


def test_it_is_copied_into_the_library(album: tuple[Path, str], tmp_path: Path) -> None:
    _here, kind = album
    (tmp_path / "library").mkdir()
    changes = [change(f"{n}{kind}", f"Song {n}", f"Song {n}", "Band/Tide") for n in (1, 2)]
    done = Curator(tmp_path).apply(
        "Old", changes, mode="copy", target=str(tmp_path / "library"), lands=True
    )
    assert done["state"] == "applied", done
    assert (tmp_path / "library" / "Band" / "Tide" / f"1{kind}").exists()


def test_it_is_renamed(album: tuple[Path, str], tmp_path: Path) -> None:
    _here, kind = album
    changes = [change(f"{n}{kind}", f"Song {n}", f"Song {n}", "Band/Tide") for n in (1, 2)]
    assert Curator(tmp_path).apply("Old", changes)["state"] == "applied"


def test_a_new_cover_is_put_in_and_undone(album: tuple[Path, str], tmp_path: Path) -> None:
    from test_small_covers import picture

    here, kind = album
    first = here / f"1{kind}"
    before = first.read_bytes()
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
    assert new in [i.data for i in MediaFile(str(first)).images or []]
    curator.undo(1, "Old")
    assert first.read_bytes() == before


def test_covers_are_looked_for_and_shown_without_a_failure(album: tuple[Path, str]) -> None:
    """None of these raises: a list shows a cover or none, never a 500."""
    here, kind = album
    names = sorted(p.name for p in here.iterdir())
    editing._cover_there(here, [], names, True)
    albums.embedded(here)
    assert [f["name"] for f in applying._audio(here)] == [f"1{kind}", f"2{kind}"]


@pytest.mark.parametrize("kind", [".flac", ".m4a", ".mp3", ".ape", ".wv", ".ogg", ".opus", ".wma"])
def test_another_picture_of_an_unknown_kind_stays_beside_a_new_cover(
    kind: str, tmp_path: Path
) -> None:
    """A back cover in a kind of image nobody told mediafile of is the user's all the same."""
    from mediafile import Image, ImageType
    from test_small_covers import picture

    from gexis_curator.media import as_it_is

    here = tmp_path / "music" / "Old"
    song = made(here / f"1{kind}", "Song 1", False)
    back = b"of a kind to come" * 50
    media = MediaFile(str(song))
    old = Image(picture(300), type=ImageType.front)
    media.images = [old, as_it_is(Image(back, desc="the back", type=ImageType.back))]
    media.save()
    before, new = song.read_bytes(), picture(600)
    (tmp_path / "new.jpg").write_bytes(new)
    curator = Curator(tmp_path)
    changes = [change(f"1{kind}", "x", "x")]
    cover = str(tmp_path / "new.jpg")
    done = curator.apply("Old", changes, cover_path=cover, by_hand=True)
    assert done["state"] == "applied", done
    assert [i.data for i in MediaFile(str(song)).images] == [new, back]
    curator.undo(1, "Old")
    assert song.read_bytes() == before
