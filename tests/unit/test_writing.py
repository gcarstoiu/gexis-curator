# SPDX-License-Identifier: GPL-3.0-or-later
"""Writing a copy and swapping it in, and putting a file back (decision 0018; Phase 6,
criteria 1 and 4), on one generated file in every format mediafile 0.18.0 lists."""

from __future__ import annotations

import hashlib
import os
import random
import shutil
import stat
import struct
import zlib
from pathlib import Path

import mutagen.apev2
import mutagen.id3
import pytest
from mediafile import Image, ImageType, MediaFile

from gexis_curator import writing

AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
FILES = sorted(p.name for p in AUDIO.glob("silence*"))


def png(side: int, seed: int) -> bytes:
    """A noisy PNG, so it doesn't compress: big enough to spill over Ogg pages."""
    rnd = random.Random(seed)
    rows = b"".join(b"\0" + rnd.randbytes(side * 3) for _ in range(side))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    header = struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


COVER = png(160, 1)
BACK = png(120, 2)


def tagged(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    shutil.copyfile(AUDIO / name, path)
    media = MediaFile(str(path))
    media.title = "Before"
    media.images = [Image(COVER, type=ImageType.front)]
    media.save()
    return path


def kept(path: Path) -> tuple[writing.Examined, writing.Packed, dict[str, bytes]]:
    before = writing.examine(path)
    head, tail = writing.envelope(path, before.layout)
    images = [image.data for image in MediaFile(str(path)).images]
    packed, pieces = writing.pack(head, tail, images, before.layout.ogg)
    return before, packed, pieces


def test_every_format_is_here() -> None:
    kinds = {MediaFile(str(AUDIO / name)).type for name in FILES}
    from mediafile import TYPES

    assert kinds == set(TYPES)


@pytest.mark.parametrize("v23", [False, True], ids=["id3v24", "id3v23"])
@pytest.mark.parametrize("name", FILES)
def test_a_write_keeps_the_audio_and_undo_gives_the_file_back(
    tmp_path: Path, name: str, v23: bool
) -> None:
    path = tagged(tmp_path, name)
    before, packed, pieces = kept(path)

    def edit(copy: Path) -> None:
        media = MediaFile(str(copy), id3v23=v23)
        media.title = "After " + "x" * 3000  # big enough to move the audio
        media.album = "Ünïcode"
        media.track = 2
        media.images = [Image(COVER, type=ImageType.front), Image(BACK, type=ImageType.back)]
        media.save()

    after = writing.write_copy(path, path, edit, before)
    assert after.digest == before.digest
    assert after.sha256 != before.sha256
    assert MediaFile(str(path)).title.startswith("After")
    # The cover is kept once, outside the record, in every format, Ogg's included.
    assert list(pieces) == [hashlib.sha256(COVER).hexdigest()] or (
        name.endswith((".ogg", ".opus")) and len(pieces) == 1
    )
    assert len(packed.head) + len(packed.tail) < 8000

    head, tail = writing.unpack(packed, pieces)
    restored = writing.rebuild(path, head, tail, before.digest)
    assert restored.sha256 == before.sha256
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before.sha256
    assert not list(tmp_path.glob(".*"))


def test_a_write_that_would_change_the_audio_is_refused(tmp_path: Path) -> None:
    path = tagged(tmp_path, "silence.flac")
    before = writing.examine(path)

    def spoil(copy: Path) -> None:
        with copy.open("r+b") as f:
            f.seek(before.layout.start + 10)
            f.write(b"\x55")

    with pytest.raises(writing.AudioChanged):
        writing.write_copy(path, path, spoil, before)
    assert writing.examine(path).sha256 == before.sha256
    assert not list(tmp_path.glob(".*"))


def test_undo_refuses_other_audio(tmp_path: Path) -> None:
    path = tagged(tmp_path, "silence.mp3")
    before, packed, pieces = kept(path)
    head, tail = writing.unpack(packed, pieces)
    with pytest.raises(writing.AudioChanged):
        writing.rebuild(path, head, tail, "0" * 64)
    assert writing.examine(path).sha256 == before.sha256


def test_tags_at_the_end_of_an_mp3_stay_outside_the_audio(tmp_path: Path) -> None:
    path = tagged(tmp_path, "silence.mp3")
    ape = mutagen.apev2.APEv2()  # type: ignore[no-untyped-call]
    ape["Title"] = "APE title"
    ape.save(str(path))
    id3 = mutagen.id3.ID3(str(path))  # type: ignore[no-untyped-call]
    id3.save(str(path), v1=mutagen.id3.ID3v1SaveOptions.CREATE)
    before, packed, pieces = kept(path)
    assert path.read_bytes()[before.layout.end :].startswith(b"APETAGEX")

    def edit(copy: Path) -> None:
        media = MediaFile(str(copy))
        media.title = "Changed"
        media.save()

    after = writing.write_copy(path, path, edit, before)
    assert after.digest == before.digest
    head, tail = writing.unpack(packed, pieces)
    assert writing.rebuild(path, head, tail, before.digest).sha256 == before.sha256


def test_a_copy_keeps_the_permissions(tmp_path: Path) -> None:
    path = tagged(tmp_path, "silence.m4a")
    path.chmod(0o640)
    before = writing.examine(path)
    target = tmp_path / "copy" / "new.m4a"
    target.parent.mkdir()
    writing.write_copy(path, target, lambda _copy: None, before)
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert writing.examine(target).digest == before.digest
    assert writing.examine(path).sha256 == before.sha256


def test_a_move_never_overwrites(tmp_path: Path) -> None:
    one, two = tmp_path / "a.mp3", tmp_path / "b.mp3"
    one.write_bytes(b"1")
    two.write_bytes(b"2")
    with pytest.raises(FileExistsError):
        writing.move(one, two)
    assert two.read_bytes() == b"2"
    made = writing.move(one, tmp_path / "x" / "y" / "a.mp3")
    assert made == [tmp_path / "x", tmp_path / "x" / "y"]
    assert (tmp_path / "x" / "y" / "a.mp3").read_bytes() == b"1"


def test_a_file_it_cant_lay_out_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "notes.mp3"
    path.write_bytes(b"not audio at all")
    with pytest.raises(writing.Unsupported):
        writing.layout(path)


def test_what_the_curator_makes_is_readable_as_the_rest(tmp_path: Path) -> None:
    """George, 16 December 2026: an album's new folder was drwx------ beside drwxrwxrwx
    ones, from the service's umask of 077. Folders take their parent's permissions, and a
    file made beside an album's takes theirs, whatever the umask."""
    was = os.umask(0o077)
    try:
        library = tmp_path / "music"
        library.mkdir()
        os.chmod(library, 0o2775)
        song = library / "a.mp3"
        song.write_bytes(b"x")
        os.chmod(song, 0o664)
        source = tmp_path / "source.mp3"
        source.write_bytes(b"y")
        made = writing.move(source, library / "Band" / "2020 - Album" / "01.mp3")
        assert [stat.S_IMODE(f.stat().st_mode) for f in made] == [0o2775, 0o2775]
        cover = library / "cover.jpg"
        cover.write_bytes(b"jpg")
        writing.like_its_neighbours(cover, song)
        assert stat.S_IMODE(cover.stat().st_mode) == 0o664
        alone = library / "Band" / "folder.jpg"
        alone.write_bytes(b"jpg")
        writing.like_its_neighbours(alone, None)
        assert stat.S_IMODE(alone.stat().st_mode) == 0o664
    finally:
        os.umask(was)
