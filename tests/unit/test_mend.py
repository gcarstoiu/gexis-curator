# SPDX-License-Identifier: GPL-3.0-or-later
"""Files that play and were called unreadable (rc.29 findings): each made here as another
program leaves it. They are opened, written with their music byte for byte, copied, and put
back as they were; and what doesn't play is still refused."""

import io
import random
import shutil
import struct
from pathlib import Path
from typing import Any

import mutagen
import pytest
from mediafile import MediaFile
from mutagen.id3 import APIC, ID3, TALB, TIT2
from test_in_place import Records

from gexis_curator import applying, copying, editing, mend, writing
from gexis_curator.scan import read_file

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
JUNK = random.Random(3).randbytes


def bare() -> bytes:
    """An MP3's frames alone."""
    data = (SILENCE / "silence.mp3").read_bytes()
    return data[writing.layout(SILENCE / "silence.mp3").start :]


def tag(picture: bytes = b"") -> bytes:
    made = ID3()  # type: ignore[no-untyped-call]
    made.add(TIT2(encoding=3, text="Star"))  # type: ignore[no-untyped-call]
    made.add(TALB(encoding=3, text="Sky"))  # type: ignore[no-untyped-call]
    if picture:
        made.add(APIC(encoding=0, mime="image/jpeg", type=3, desc="", data=picture))  # type: ignore[no-untyped-call]
    out = io.BytesIO()
    made.save(out)
    return out.getvalue()


def synchsafe(n: int) -> bytes:
    return bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127])


def flac(change: Any = None) -> bytes:
    """The FLAC silence, its blocks changed: each (kind, what it holds)."""
    data = (SILENCE / "silence.flac").read_bytes()
    pos, blocks = 4, []
    while True:
        kind, length = data[pos], int.from_bytes(data[pos + 1 : pos + 4], "big")
        blocks.append((kind & 127, data[pos + 4 : pos + 4 + length]))
        pos += 4 + length
        if kind & 128:
            break
    blocks = [b for b in blocks if b[0] in (0, 3)]
    text = b"".join(struct.pack("<I", len(c)) + c for c in (b"title=Star", b"album=Sky"))
    blocks.append((4, struct.pack("<I", 4) + b"test" + struct.pack("<I", 2) + text))
    blocks = change(blocks) if change else blocks
    made = b"".join(
        bytes([k | (128 if i == len(blocks) - 1 else 0)]) + len(b).to_bytes(3, "big") + b
        for i, (k, b) in enumerate(blocks)
    )
    return b"fLaC" + made + data[pos:]


PICTURE = b"\xff\xd8\xff\xe0" + JUNK(1_400_000)
T = tag(PICTURE)
PLAYS: dict[str, bytes] = {
    "junk before it.mp3": JUNK(1_500_000) + bare(),
    "nothing before it.mp3": tag() + bytes(1_500_000) + bare(),
    "its tag says less.mp3": T[:6] + synchsafe(2000) + T[10:] + bare(),
    "its tag says it otherwise.mp3": T[:6] + struct.pack(">I", len(T) - 10) + T[10:] + bare(),
    "a version there never was.mp3": b"ID3\x05\x00\x00" + T[6:] + bare(),
    "junk before it.flac": bytes(200) + flac(),
    "a broken picture.flac": flac(
        lambda b: [*b, (6, struct.pack(">II", 3, 999) + b"image/jpeg" + PICTURE[:3000])]
    ),
    "comments that never end.flac": flac(
        lambda b: [*b[:-1], (4, b[-1][1][:8] + struct.pack("<I", 900) + b[-1][1][12:])]
    ),
}
# Tags that could be made out of each.
SAID = {
    "junk before it.mp3": (None, 0),
    "nothing before it.mp3": ("Star", 0),
    "its tag says less.mp3": ("Star", 1),
    "its tag says it otherwise.mp3": ("Star", 1),
    "a version there never was.mp3": ("Star", 1),
}


@pytest.fixture(params=list(PLAYS))
def broken(request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    path = tmp_path / "A" / str(request.param)
    path.parent.mkdir()
    path.write_bytes(PLAYS[path.name])
    return path


def test_mutagen_alone_refuses_them(broken: Path) -> None:
    """Else there is nothing to mend, and the test says nothing."""
    try:
        opened = mend._REAL(str(broken))
    except mutagen.MutagenError:
        return
    assert opened is None


def test_a_file_that_plays_is_read(broken: Path) -> None:
    before = broken.read_bytes()
    read = read_file(broken)
    assert "error" not in read, read
    whole = MediaFile(str(SILENCE / f"silence{broken.suffix}")).length
    assert read["length"] == pytest.approx(whole, abs=0.1)
    title, pictures = SAID.get(broken.name, ("Star", 0))
    assert (read["tags"].get("title"), read["images"]) == (title, pictures)
    assert broken.read_bytes() == before


def test_it_is_never_written_as_it_is(broken: Path) -> None:
    before = broken.read_bytes()
    media = MediaFile(str(broken))
    media.title = "Other"
    with pytest.raises(Exception, match="written as a copy"):
        media.save()
    assert broken.read_bytes() == before


def test_its_tags_are_written_and_put_back(broken: Path) -> None:
    before = broken.read_bytes()
    music = writing.examine(broken).digest
    params = {
        "job": 1,
        "library": 1,
        "root": str(broken.parents[1]),
        "target": str(broken.parents[1]),
        "mode": "inplace",
        "changes": [
            {
                "file": broken.name,
                "tags": [{"field": "artist", "from": None, "to": "Band"}],
                "path": None,
            }
        ],
        "cover": None,
        "release": None,
        "cover_file": "cover.jpg",
        "id3v23": False,
        "user_agent": "test",
    }
    records = Records()
    done = applying.apply_album("A", params, records)  # type: ignore[arg-type]
    assert done["state"] == "applied", done
    assert mend._REAL(str(broken)) is not None  # as any program opens it now
    media = MediaFile(str(broken))
    assert (media.artist, media.title) == ("Band", SAID.get(broken.name, ("Star", 0))[0])
    assert writing.examine(broken).digest == music
    given = {"records": list(reversed(records.all)), "images": records.images}
    results = applying.undo_album("A", given, records)["results"]  # type: ignore[arg-type]
    assert {r["outcome"] for r in results} == {"undone"}
    assert broken.read_bytes() == before


def test_a_copy_of_it_begins_as_it_should(broken: Path, tmp_path: Path) -> None:
    (tmp_path / "new").mkdir()
    dest = tmp_path / "new" / broken.name
    copier = copying.Copier(lambda _dest, _found: None)
    assert applying._to_mend(broken)
    copier.add(broken, dest, applying._nothing)
    copier.finish()
    assert mend._REAL(str(dest)) is not None
    assert writing.examine(dest).digest == writing.examine(broken).digest


@pytest.mark.parametrize(("sort", "name"), [("flac", "01.mp3"), ("mp3", "01.flac")])
def test_another_sort_s_ending(tmp_path: Path, sort: str, name: str) -> None:
    """Opened and written as what it is; a new name has the ending it should have."""
    path = tmp_path / "A" / name
    path.parent.mkdir()
    shutil.copyfile(SILENCE / f"silence.{sort}", path)
    assert "error" not in read_file(path)
    media = MediaFile(str(path))
    media.title, media.album, media.albumartist, media.track = "Star", "Sky", "Band", 1
    media.save()
    assert MediaFile(str(path)).title == "Star" and mend.ending(path) == f".{sort}"
    asked = {"root": str(tmp_path), "album": {}, "tracks": {}, "rename": True}
    [change] = editing.edit_album("A", asked, None)["changes"]  # type: ignore[arg-type]
    assert change["path"]["to"].endswith(f"/01 Star.{sort}")


def test_what_doesn_t_play_is_still_refused(tmp_path: Path) -> None:
    for name, data in (
        ("noise.mp3", JUNK(400_000)),
        ("zeros.mp3", bytes(400_000)),
        ("a picture.mp3", PICTURE),
        ("a page.mp3", b"<html><body>not found</body></html>" * 40),
        ("empty.mp3", b""),
        ("a tag alone.mp3", T),
        ("nothing said.flac", flac(lambda b: [(0, bytes(34)), *b[1:]])),
        ("noise.flac", b"fLaC" + JUNK(50_000)),
        ("a cut header.flac", flac()[:30]),
        (
            "a video.mp3",
            JUNK(1_300_000) + b"".join(bare()[:2600] + JUNK(60_000) for _ in range(40)),
        ),
    ):
        path = tmp_path / name
        path.write_bytes(data)
        assert "error" in read_file(path), name


def test_a_sound_file_is_opened_as_ever(tmp_path: Path) -> None:
    for path in sorted(SILENCE.glob("silence*")):
        opened = mutagen.File(str(path))
        assert mend.of(opened) is None
        assert type(opened) is type(mend._REAL(str(path)))
        assert mend.ending(path) == path.suffix
