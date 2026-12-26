# SPDX-License-Identifier: GPL-3.0-or-later
"""Copying an album into another folder (decision 0104): the files George's log of 25 December
2026 showed refused though nothing was wrong with them, each made here; what goes with the
tracks; and a disk that fails."""

from __future__ import annotations

import errno
import shutil
import struct
import time
from pathlib import Path
from typing import Any

import mutagen.id3
import pytest
from mediafile import MediaFile, UnreadableFileError
from mutagen.flac import FLAC, Picture

from gexis_curator import applying, copying, scan, writing

AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
MP3, FLAC_ = (AUDIO / "silence.mp3").read_bytes(), (AUDIO / "silence.flac").read_bytes()
TITLE = [{"field": "title", "from": None, "to": "A new title, a good deal longer than before"}]


class Slots:
    """Keeps undo records as the service would."""

    def __init__(self) -> None:
        self.kept: list[dict[str, Any]] = []

    def call(self, name: str, payload: Any) -> Any:
        if name == "undo.keep":
            self.kept.append(dict(payload))
        return len(self.kept)


def bare(data: bytes) -> bytes:
    """An MP3's audio, without the tags around it."""
    while data[:3] == b"ID3":
        data = data[writing._id3v2_size(data[:10]) :]
    return data[:-128] if data[-128:-125] == b"TAG" else data


def id3(tmp_path: Path) -> bytes:
    """An ID3v2 tag on its own."""
    path = tmp_path / "tag.mp3"
    path.write_bytes(bare(MP3))
    tags = mutagen.id3.ID3()  # type: ignore[no-untyped-call]
    tags.add(mutagen.id3.TIT2(encoding=3, text="Old"))  # type: ignore[no-untyped-call]
    tags.save(path)
    data = path.read_bytes()
    path.unlink()
    return data[: writing._id3v2_size(data[:10])]


def id3v1(length: int = 128) -> bytes:
    whole = b"TAG" + b"Old".ljust(30, b"\0") + b"Ann".ljust(30, b"\0") + b"Tide".ljust(30, b"\0")
    return whole + b"2001"[: length - 124] + b"\0" * 30 + b"\x01"


def with_picture(tmp_path: Path, more: int) -> bytes:
    """A FLAC whose picture block states a length that is this many bytes off."""
    path = tmp_path / "picture.flac"
    path.write_bytes(FLAC_)
    opened = FLAC(path)  # type: ignore[no-untyped-call]
    picture = Picture()  # type: ignore[no-untyped-call]
    picture.data, picture.type, picture.mime = b"\xff\xd8" + b"x" * 3000, 3, "image/jpeg"
    opened.add_picture(picture)  # type: ignore[no-untyped-call]
    opened.save()
    data, pos = bytearray(path.read_bytes()), 4
    path.unlink()
    while True:
        size = int.from_bytes(data[pos + 1 : pos + 4], "big")
        if data[pos] & 0x7F == 6:
            data[pos + 1 : pos + 4] = (size + more).to_bytes(3, "big")
        last, pos = data[pos] & 0x80, pos + 4 + size
        if last:
            return bytes(data)


def params(root: Path, folder: str, names: list[str], tags: Any = (), **more: Any) -> Any:
    return {
        "job": 1,
        "library": 1,
        "root": str(root / "old"),
        "target": str(root / "new"),
        "mode": "copy",
        "lands": True,
        "changes": [
            {
                "file": n,
                "tags": list(tags),
                "path": {"from": f"{folder}/{n}", "to": f"{folder.split('/')[0]}/New/{n}"},
            }
            for n in names
        ],
        "cover": None,
        "release": None,
        "id3v23": False,
        "cover_file": None,
        "user_agent": "test",
        "template": "%albumartist%/%album%/%track%",
    } | more


def copied(tmp_path: Path, name: str, data: bytes, tags: Any = TITLE, **more: Any) -> Any:
    old = tmp_path / "old" / "Ann" / "Tide"
    old.mkdir(parents=True, exist_ok=True)
    (tmp_path / "new").mkdir(exist_ok=True)
    (old / name).write_bytes(data)
    given = params(tmp_path, "Ann/Tide", [name], tags, **more)
    result = applying.apply_album("Ann/Tide", given, Slots())  # type: ignore[arg-type]
    assert (old / name).read_bytes() == data  # the original is never touched
    return result, tmp_path / "new" / "Ann" / "New" / name


@pytest.mark.parametrize("v23", [False, True], ids=["id3v24", "id3v23"])
@pytest.mark.parametrize(
    "what",
    ["flac after id3", "mp3 after zeros", "short id3v1", "footer", "picture +8", "picture -8"],
)
def test_files_that_were_refused_are_copied_with_their_new_tags(
    tmp_path: Path, what: str, v23: bool
) -> None:
    tag = id3(tmp_path)
    name, data = {
        # Taken for an MP3 under its hidden name, which had another ending.
        "flac after id3": ("1.flac", tag + FLAC_),
        "mp3 after zeros": ("1.mp3", bytes(3000) + bare(MP3)),
        # Written over by mutagen, and taken for audio.
        "short id3v1": ("1.mp3", tag + bare(MP3) + id3v1(126)),
        "footer": ("1.mp3", tag[:5] + b"\x10" + tag[6:] + b"3DI" + tag[3:10] + bare(MP3)),
        "picture +8": ("1.flac", with_picture(tmp_path, 8)),
        "picture -8": ("1.flac", with_picture(tmp_path, -8)),
    }[what]
    path = tmp_path / name
    path.write_bytes(data)
    title = [{**TITLE[0], "from": MediaFile(str(path)).title}]
    result, new = copied(tmp_path, name, data, title, id3v23=v23)
    assert result["state"] == "applied", result
    assert MediaFile(str(new)).title == TITLE[0]["to"]
    assert not list(new.parent.glob(".*"))
    # In place too, where the old tags are kept for Undo.
    before = writing.examine(path)
    writing.write_copy(path, path, applying._edit(TITLE, None, v23), before)
    assert writing.examine(path).digest == before.digest


def wav(audio: bytes, length: int | None = None) -> bytes:
    size = len(audio) if length is None else length
    body = b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 8000, 1, 8)
    body += b"data" + struct.pack("<I", size) + audio
    return b"RIFF" + struct.pack("<I", len(body)) + body


@pytest.mark.parametrize("data", [wav(bytes(8001)), wav(bytes(8000), 9000)], ids=["odd", "long"])
def test_tags_a_file_would_lose_are_refused_and_a_plain_copy_is_not(
    tmp_path: Path, data: bytes
) -> None:
    result, new = copied(tmp_path, "1.wav", data)
    assert (result["state"], result["code"]) == ("refused", "file")
    assert "1.wav can’t be written safely" in result["reason"] and not new.exists()
    result, new = copied(tmp_path, "1.wav", data, ())
    assert result["state"] == "applied" and new.read_bytes() == data


def test_a_copy_with_no_tag_to_change_is_the_same_file(tmp_path: Path) -> None:
    data = id3(tmp_path) + bare(MP3) + id3v1()
    result, new = copied(tmp_path, "1.mp3", data, ())
    assert result["state"] == "applied" and new.read_bytes() == data


@pytest.mark.parametrize(
    ("field", "value", "read"),
    [
        ("composers", "Ann; Bob", ["Ann", "Bob"]),
        ("albumtypes", "album; live", ["album", "live"]),
        ("year", "99999999999999999999", None),
    ],
)
def test_a_file_no_one_touched_has_not_changed(
    tmp_path: Path, field: str, value: str, read: Any
) -> None:
    """beets reads several names out of one, and no number out of one too long."""
    path = tmp_path / "old" / "Ann" / "Tide" / "1.flac"
    path.parent.mkdir(parents=True)
    path.write_bytes(FLAC_)
    tags = FLAC(path)  # type: ignore[no-untyped-call]
    tags[{"composers": "COMPOSER", "albumtypes": "RELEASETYPE", "year": "DATE"}[field]] = value
    tags.save()
    change = [{"field": field, "from": read, "to": None if field == "year" else ["Cy"]}]
    result, _ = copied(tmp_path, "1.flac", path.read_bytes(), change)
    assert result["state"] == "applied", result
    # One that did change is refused, as before.
    change = [{"field": field, "from": ["Dee"], "to": ["Cy"]}]
    shutil.rmtree(tmp_path / "new")
    result, _ = copied(tmp_path, "1.flac", path.read_bytes(), change)
    assert (result["state"], result["code"]) == ("refused", "changed")


def album(root: Path, name: str, n: int = 3) -> list[str]:
    folder = root / "old" / "Ann" / name
    folder.mkdir(parents=True)
    (root / "new").mkdir(exist_ok=True)
    names = [f"{i + 1}.flac" for i in range(n)]
    for each in names:
        (folder / each).write_bytes(FLAC_)
    return names


def test_what_goes_with_the_tracks_is_counted_by_kind(tmp_path: Path) -> None:
    names = album(tmp_path, "Tide")
    here = tmp_path / "old" / "Ann" / "Tide"
    for extra in ("cover.jpg", "booklet.pdf", "Tide.cue", "1.lrc", "2.txt"):
        (here / extra).write_text(extra)
    (here / "Scans").mkdir()
    for scan_ in ("1.jpg", "2.jpg"):
        (here / "Scans" / scan_).write_text(scan_)
    for theirs in ("artist.jpg", "artist.nfo", ".DS_Store"):
        (here.parent / theirs).write_text(theirs)
    (here / "broken.mp3").write_bytes(b"")
    more = {"cover_file": "cover.jpg", "of_the_artist": True, "theirs": [("Ann", True)]}
    slots = Slots()
    given = params(tmp_path, "Ann/Tide", names, **more)
    result = applying.apply_album("Ann/Tide", given, slots)  # type: ignore[arg-type]
    assert result["with"] == {"covers": 1, "scans": 3, "lyrics": 2, "artist": 2, "other": 1}
    assert result["took"]["bytes"] > 3 * len(FLAC_) - 1
    new = tmp_path / "new" / "Ann"
    assert sorted(p.relative_to(new).as_posix() for p in new.rglob("*") if p.is_file()) == [
        "New/1.flac",
        "New/1.lrc",
        "New/2.flac",
        "New/2.txt",
        "New/3.flac",
        "New/Scans/1.jpg",
        "New/Scans/2.jpg",
        "New/Tide.cue",
        "New/booklet.pdf",
        "New/cover.jpg",
        "artist.jpg",
        "artist.nfo",
    ]
    # Another album of the artist's is there: undone, this one leaves the artist's files.
    (new / "Other").mkdir()
    (new / "Other" / "1.flac").write_bytes(FLAC_)
    records = [{**r, "id": n, "state": "written"} for n, r in enumerate(reversed(slots.kept))]
    assert {r["outcome"] for r in applying.undo_records(records, {})} == {"undone"}
    assert sorted(p.name for p in new.iterdir()) == ["Other", "artist.jpg", "artist.nfo"]
    # The last one takes them.
    shutil.rmtree(new / "Other")
    applying.undo_records(records, {})
    assert not new.exists() or not list(new.iterdir())


def test_the_artist_s_files_move_with_the_last_album(tmp_path: Path) -> None:
    names = album(tmp_path, "Tide")
    album(tmp_path, "Reeds")
    picture = tmp_path / "old" / "Ann" / "artist.jpg"
    picture.write_text("a picture")
    for folder, left in (("Ann/Tide", True), ("Ann/Reeds", False)):
        given = params(tmp_path, folder, names, mode="move", theirs=[("Ann", True)])
        for change in given["changes"]:
            change["path"]["to"] = f"{folder}/{change['file']}"
        result = applying.apply_album(folder, given, Slots())  # type: ignore[arg-type]
        assert result["state"] == "applied", result
        assert picture.exists() is left
    assert (tmp_path / "new" / "Ann" / "artist.jpg").read_text() == "a picture"
    assert not (tmp_path / "old" / "Ann").exists()


def failing(monkeypatch: pytest.MonkeyPatch, times: int, code: int = errno.EIO) -> list[int]:
    monkeypatch.setattr(copying, "WAITS", (0.0, 0.0))
    real, failed = copying._through, list[int]()

    def through(source: Path, *rest: Any) -> Any:
        if source.name == "2.flac" and len(failed) < times:
            failed.append(1)
            raise OSError(code, "Input/output error")
        return real(source, *rest)

    monkeypatch.setattr(copying, "_through", through)
    return failed


def test_a_disk_that_fails_once_is_asked_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = album(tmp_path, "Tide", 6)
    failed = failing(monkeypatch, 2)
    given = params(tmp_path, "Ann/Tide", names)
    result = applying.apply_album("Ann/Tide", given, Slots())  # type: ignore[arg-type]
    assert result["state"] == "applied" and len(failed) == 2
    assert len(list((tmp_path / "new").rglob("*.flac"))) == 6


@pytest.mark.parametrize(
    ("code", "said", "word"),
    [
        (errno.EIO, "2.flac: the disk gave an error (Input/output error)", "disk"),
        (errno.ENOSPC, "2.flac: there is no room left on the disk", "room"),
    ],
)
def test_a_disk_that_keeps_failing_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int, said: str, word: str
) -> None:
    names = album(tmp_path, "Tide", 12)
    failing(monkeypatch, 99, code)
    given = params(tmp_path, "Ann/Tide", names)
    result = applying.apply_album("Ann/Tide", given, Slots())  # type: ignore[arg-type]
    assert (result["state"], result["code"]) == ("failed", word)
    assert result["reason"] == f"{said}. What was written was put back."
    assert not list((tmp_path / "new").iterdir())


def test_a_file_that_appears_meanwhile_is_not_written_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = album(tmp_path, "Tide")
    dest = tmp_path / "new" / "Ann" / "New" / "3.flac"
    real = writing.settled

    def settled(path: Path) -> None:
        if ".curator-new" in path.name and not dest.exists():
            dest.write_text("someone else’s")
        real(path)

    monkeypatch.setattr(writing, "settled", settled)
    given = params(tmp_path, "Ann/Tide", names)
    result = applying.apply_album("Ann/Tide", given, Slots())  # type: ignore[arg-type]
    assert (result["state"], result["code"]) == ("failed", "there")
    assert dest.read_text() == "someone else’s"
    assert [p.name for p in dest.parent.iterdir()] == ["3.flac"]


def test_a_hidden_name_keeps_its_ending() -> None:
    temp = writing.beside(Path("/x/01. A song.flac"))
    assert temp.name == ".01. A song.curator-new.flac"
    assert writing.is_temp(temp.name) and writing.is_temp(".01 A.flac.curator-new")
    assert not writing.is_temp("01 A.flac") and not writing.is_temp(".hidden.flac")


def test_a_disk_that_failed_once_is_no_damaged_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "1.flac"
    path.write_bytes(FLAC_)
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    real, calls = MediaFile, list[str]()

    def opened(name: str) -> Any:
        calls.append(name)
        if len(calls) == 1:
            raise UnreadableFileError(name, "[Errno 5] Input/output error")
        return real(name)

    monkeypatch.setattr(scan, "MediaFile", opened)
    assert "error" not in scan.read_file(path)
    assert len(calls) == 2


def test_a_disk_that_didn_t_take_a_file_gets_it_anew(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Asked once more, it may say that it has what it lost: the file is written again."""
    names = album(tmp_path, "Tide")
    monkeypatch.setattr(copying, "WAITS", (0.0, 0.0))
    real, through = writing.settled, copying._through
    failed, written = list[str](), list[str]()

    def settled(path: Path) -> None:
        if path.name.startswith(".2.") and not failed:
            failed.append(path.name)
            path.write_bytes(b"what a disk may have left of it")
            raise OSError(errno.EIO, "Input/output error")
        real(path)

    def copy(source: Path, *rest: Any) -> Any:
        written.append(source.name)
        return through(source, *rest)

    monkeypatch.setattr(writing, "settled", settled)
    monkeypatch.setattr(copying, "_through", copy)
    given = params(tmp_path, "Ann/Tide", names)
    result = applying.apply_album("Ann/Tide", given, Slots())  # type: ignore[arg-type]
    assert result["state"] == "applied" and len(failed) == 1
    assert sorted(written) == ["1.flac", "2.flac", "2.flac", "3.flac"]
    new = tmp_path / "new" / "Ann" / "New"
    assert {p.name: p.read_bytes() for p in new.iterdir()} == {n: FLAC_ for n in names}


def test_two_discs_with_the_same_cover_give_one(tmp_path: Path) -> None:
    root = tmp_path / "old" / "Ann" / "Tide"
    (tmp_path / "new").mkdir()
    changes = []
    for disc in (1, 2):
        (root / f"CD{disc}").mkdir(parents=True)
        (root / f"CD{disc}" / "1.flac").write_bytes(FLAC_)
        (root / f"CD{disc}" / "cover.jpg").write_bytes(b"the same cover" * 5000)
        (root / f"CD{disc}" / "back.jpg").write_bytes(f"another {disc}".encode() * 5000)
        to = {"from": f"Ann/Tide/CD{disc}/1.flac", "to": f"Ann/New/{disc}-1.flac"}
        changes.append({"file": f"CD{disc}/1.flac", "tags": [], "path": to})
    given = params(tmp_path, "Ann/Tide", [], pieces=["CD1", "CD2"], cover_file="cover.jpg")
    given["changes"] = changes
    result = applying.apply_album("Ann/Tide", given, Slots())  # type: ignore[arg-type]
    assert result["state"] == "applied", result
    names = sorted(p.name for p in (tmp_path / "new" / "Ann" / "New").iterdir())
    assert names == ["1-1.flac", "2-1.flac", "back (2).jpg", "back.jpg", "cover.jpg"]
