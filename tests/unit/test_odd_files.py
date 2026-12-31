# SPDX-License-Identifier: GPL-3.0-or-later
"""Files and albums as they are found: a damaged tag at the end, covers of several megabytes,
several pictures in an M4A, access lists and other programs' notes, links (found by the review
of release candidate 31)."""

from __future__ import annotations

import contextlib
import errno
import os
import resource
import shutil
import signal
import struct
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import mutagen
import pytest
from mediafile import Image, ImageType, MediaFile
from test_applying import AUDIO, Slots, snapshot
from test_disks import apply, params, undone
from test_writing import FILES, png

from gexis_curator import applying, copying, editing, jobs, writing

TITLE = [{"field": "title", "from": None, "to": "Song"}]
LONG = [{"field": "comments", "from": None, "to": "la " * 4000}]


def song(root: Path, kind: str = "flac", name: str = "1") -> Path:
    (root / "Old").mkdir(parents=True, exist_ok=True)
    path = root / "Old" / f"{name}.{kind}"
    shutil.copyfile(AUDIO / f"silence.{kind}", path)
    return path


def written(root: Path, tags: Any, *names: str, **more: Any) -> tuple[dict[str, Any], Slots]:
    given = params(root, list(names), **more)
    for change in given["changes"]:
        change["tags"] = tags
    slots = Slots()
    return apply(given, slots), slots


@contextlib.contextmanager
def within(seconds: int) -> Iterator[None]:
    def late(*_args: Any) -> None:
        raise TimeoutError("it never ends")

    was = signal.signal(signal.SIGALRM, late)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, was)


@pytest.mark.parametrize("length", [0, 31, 0x7FFFFFFF])
@pytest.mark.parametrize("kind", ["mp3", "flac"])
@pytest.mark.parametrize("tags", [TITLE, LONG], ids=["small", "large"])
def test_a_damaged_tag_at_the_end_holds_nothing_up(
    tmp_path: Path, kind: str, length: int, tags: Any
) -> None:
    """An APEv2 footer that says its tag is shorter than the footer itself. In the formats that
    carry APEv2 tags, mutagen doesn't open such a file: it is listed as one."""
    path = song(tmp_path, kind)
    footer = b"APETAGEX" + struct.pack("<IIII", 2000, length, 0, 0) + bytes(8)
    with path.open("ab") as f:
        f.write(footer)
    before = snapshot(tmp_path)
    with within(20):
        out, slots = written(tmp_path, tags, path.name)
        assert out["state"] == "applied", out
        assert undone(slots) == [] and snapshot(tmp_path) == before


def test_large_covers_go_a_few_files_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(applying, "IN_MEMORY", 1 << 20)
    paths = [song(tmp_path, name=str(n)) for n in range(6)]
    for path in paths[:4]:
        media = MediaFile(str(path))
        media.images = [Image(png(430, 1), type=ImageType.front)]  # half a megabyte
        media.save()
    taken: list[int] = []

    class Counting(Slots):
        def call(self, name: str, payload: Any) -> Any:
            if name == "undo.keep_all":
                taken.append(len(payload))
            return super().call(name, payload)

    before, slots = snapshot(tmp_path), Counting()
    given = params(tmp_path, [p.name for p in paths])
    for change in given["changes"]:
        change["tags"] = TITLE
    assert apply(given, slots)["state"] == "applied"
    assert taken == [1, 1, 1, 3]
    assert undone(slots) == [] and snapshot(tmp_path) == before


def test_a_new_cover_takes_the_first_pictures_place_in_an_m4a(tmp_path: Path) -> None:
    """MP4 says of no picture that it is the front: all were kept, and the file grew by one
    each time."""
    path = song(tmp_path, "m4a")
    back, covers = png(120, 9), [png(500, n) for n in (1, 2, 3)]
    media = MediaFile(str(path))
    media.images = [Image(covers[0]), Image(back)]
    media.save()
    before = snapshot(tmp_path)
    slots = []
    for cover in (covers[1], covers[2], covers[2], back):
        chosen = tmp_path.parent / f"{tmp_path.name}.png"
        chosen.write_bytes(cover)
        out, kept = written(tmp_path, [], path.name, cover_path=str(chosen))
        assert out["state"] == "applied"
        slots.append(kept)
        there = [i.data for i in MediaFile(str(path)).images]
        assert there == ([cover, back] if cover != back else [back])
    for kept in reversed(slots):
        assert undone(kept) == []
    assert snapshot(tmp_path) == before


ACL = "system.posix_acl_access"


def access_list(user: int) -> bytes:
    """rw for the owner, r for this user, nothing for the others."""
    entries = ((1, 6, -1), (2, 4, user), (4, 0, -1), (16, 4, -1), (32, 0, -1))
    return struct.pack("<I", 2) + b"".join(
        struct.pack("<HHI", tag, may, who & 0xFFFFFFFF) for tag, may, who in entries
    )


def noted(path: Path) -> None:
    try:
        os.setxattr(path, "user.other.program", b"a note")
        os.setxattr(path, ACL, access_list(1234))
    except OSError as error:
        pytest.skip(f"this disk takes no notes: {error}")


@pytest.mark.parametrize("name", FILES)
def test_a_file_written_anew_keeps_its_access_list_and_notes(tmp_path: Path, name: str) -> None:
    folder = tmp_path / "Old"
    folder.mkdir()
    path = folder / name
    shutil.copyfile(AUDIO / name, path)
    noted(path)
    had = {key: os.getxattr(path, key) for key in ("user.other.program", ACL)}
    mode, before = path.stat().st_mode, path.stat().st_ino
    out, slots = written(tmp_path, LONG, name)
    assert out["state"] == "applied" and path.stat().st_ino != before
    assert {key: os.getxattr(path, key) for key in had} == had
    assert path.stat().st_mode == mode
    assert undone(slots) == []
    assert {key: os.getxattr(path, key) for key in had} == had


def test_a_file_without_a_list_gets_none_from_its_folder(tmp_path: Path) -> None:
    path = song(tmp_path)
    noted(path)
    os.removexattr(path, ACL)
    path.chmod(0o640)
    os.setxattr(path.parent, "system.posix_acl_default", access_list(4321))
    out, _ = written(tmp_path, LONG, path.name)
    assert out["state"] == "applied"
    assert ACL not in os.listxattr(path) and path.stat().st_mode & 0o777 == 0o640


def test_a_disk_that_takes_no_notes_is_written_all_the_same(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = song(tmp_path)

    def no(*_args: Any, **_more: Any) -> Any:
        raise OSError(errno.EOPNOTSUPP, "Operation not supported")

    for name in ("getxattr", "setxattr", "listxattr", "removexattr"):
        monkeypatch.setattr(os, name, no)
    out, slots = written(tmp_path, LONG, path.name)
    assert out["state"] == "applied" and undone(slots) == []


@pytest.mark.parametrize("name", [n for n in FILES if "alac" not in n])
def test_a_disk_that_fails_as_tags_go_in_is_the_reason(tmp_path: Path, name: str) -> None:
    """The copy fitted, its new cover no longer: "it can't be read as music"."""
    folder = tmp_path / "Old"
    folder.mkdir()
    shutil.copyfile(AUDIO / name, folder / name)
    chosen = tmp_path / "chosen.png"
    chosen.write_bytes(png(500, 1))
    before = snapshot(tmp_path)
    given = params(tmp_path, [name], cover_path=str(chosen))
    was = resource.getrlimit(resource.RLIMIT_FSIZE)
    most = (folder / name).stat().st_size + 100_000
    resource.setrlimit(resource.RLIMIT_FSIZE, (most, was[1]))
    try:
        out = apply(given)
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, was)
    assert out["state"] == "failed" and out["code"] == "disk", out
    assert out["reason"].startswith(f"{name}: the disk gave an error (File too large)"), out
    assert snapshot(tmp_path) == before


def test_no_room_for_the_tags_counts_among_those_without_room() -> None:
    @applying._as_the_disk_said()
    def edit() -> None:
        try:
            raise OSError(errno.ENOSPC, "No space left on device")
        except OSError as error:
            raise mutagen.MutagenError(str(error)) from error

    with pytest.raises(OSError) as said:
        edit()
    assert applying._code(said.value) == "room"
    assert applying.why_not(said.value) == "There is no room left on the disk"


def test_a_link_to_another_albums_track_is_left_alone(tmp_path: Path) -> None:
    other = song(tmp_path / "library" / "Other", name="9")
    root = tmp_path / "library"
    mine = song(root)
    link = root / "Old" / "2.flac"
    link.symlink_to(other)
    before, theirs = mine.read_bytes(), other.read_bytes()
    assert editing.tracks_of(root / "Old", {}) == ["1.flac"]
    # As an edit from before took them both.
    out, slots = written(root, LONG, "1.flac", "2.flac")
    assert out["state"] == "applied" and [f["name"] for f in out["files"]] == ["1.flac"]
    assert link.is_symlink() and other.read_bytes() == theirs and mine.read_bytes() != before
    assert undone(slots) == [] and mine.read_bytes() == before and link.is_symlink()


def test_a_clean_copy_has_what_a_link_points_to(tmp_path: Path) -> None:
    other = song(tmp_path / "library" / "Other", name="9")
    root, copies = tmp_path / "library", tmp_path / "copies"
    copies.mkdir()
    song(root)
    link = root / "Old" / "2.flac"
    link.symlink_to(other)
    given = params(root, ["1.flac", "2.flac"], mode="copy", place="copy", target=str(copies))
    assert apply(given)["state"] == "applied"
    copy = copies / "Old" / "2.flac"
    assert not copy.is_symlink() and copy.read_bytes() == other.read_bytes()
    assert link.is_symlink()


def test_the_audio_is_found_past_a_damaged_tag(tmp_path: Path) -> None:
    path = song(tmp_path, "mp3")
    end = path.stat().st_size
    with path.open("ab") as f:
        f.write(b"APETAGEX" + struct.pack("<IIII", 2000, 0, 0, 0) + bytes(8))
    assert writing.layout(path).end == end + 32


def pages(data: bytes) -> list[bytes]:
    out, pos = [], 0
    while pos < len(data):
        table = data[pos + 27 : pos + 27 + data[pos + 26]]
        end = pos + 27 + len(table) + sum(table)
        out.append(data[pos:end])
        pos = end
    return out


def numbered(page: bytes, number: int, serial: bytes = b"") -> bytes:
    blank = page[:14] + (serial or page[14:18]) + struct.pack("<I", number) + bytes(4) + page[26:]
    return blank[:22] + writing._ogg_checksum(blank) + blank[26:]


def odd_ogg(kind: str, what: str) -> bytes:
    """An Ogg file as a broken-off download, a joined recording or a bad spot leaves it."""
    data = (AUDIO / f"silence.{kind}").read_bytes()
    first, second, *rest = pages(data)
    # More pages than the second of silence has: the last ones once more, numbered on.
    many = [first, second, *rest]
    for _ in range(6):
        many += [numbered(rest[-1], len(many))]
    if what == "cut off":
        return b"".join(many)[:-5]
    if what == "a page lost":
        return b"".join(many[:-3] + many[-2:])
    if what == "two streams":
        return data + b"".join(numbered(p, n, b"abcd") for n, p in enumerate(pages(data)))
    if what == "numbers from elsewhere":
        far = 0xFFFFFFFE  # and on, past the last number there is
        return b"".join(
            many[:-4] + [numbered(p, (far + n) % (1 << 32)) for n, p in enumerate(many[-4:])]
        )
    bad = many[-2]
    return b"".join([*many[:-2], bad[:22] + b"\x01\x02\x03\x04" + bad[26:], many[-1]])


ODD = ["cut off", "a page lost", "two streams", "numbers from elsewhere", "a wrong checksum"]


@pytest.mark.parametrize("kind", ["ogg", "opus"])
@pytest.mark.parametrize("what", ODD)
def test_a_damaged_ogg_file_comes_back_byte_for_byte(tmp_path: Path, kind: str, what: str) -> None:
    path = song(tmp_path, kind)
    path.write_bytes(odd_ogg(kind, what))
    states = [path.read_bytes()]
    done = []
    album = [{"field": "album", "from": None, "to": "x" * 30000}]
    # One cut off takes only what needs no further page: mutagen can't number it.
    for tags in (TITLE, LONG, album) if what != "cut off" else (TITLE,):
        out, slots = written(tmp_path, tags, path.name)
        assert out["state"] == "applied", out
        done.append(slots)
        states.append(path.read_bytes())
    # One after the other, each from what the one before left.
    for slots in reversed(done):
        states.pop()
        assert undone(slots) == [] and path.read_bytes() == states[-1]


def test_an_ogg_file_that_isnt_damaged_has_nothing_odd(tmp_path: Path) -> None:
    for kind in ("ogg", "opus"):
        path = song(tmp_path, kind)
        where = writing.layout(path)
        assert writing.odd_pages(path, where, writing.envelope(path, where)[0]) == {}


def test_an_undo_that_isnt_exact_says_so(tmp_path: Path) -> None:
    """A record kept by an earlier version, which didn't keep what was unusual."""
    path = song(tmp_path, "ogg")
    path.write_bytes(odd_ogg("ogg", "a wrong checksum"))
    _, slots = written(tmp_path, LONG, path.name)
    records = [r | {"id": n} for n, r in slots.records.items()]
    assert records[0]["detail"].pop("odd")["sums"]
    [result] = applying.undo_records(records, {})
    assert result["outcome"] == "undone"
    assert result["note"] == (
        "1.ogg has its old tags and its sound again, but isn’t the same byte for byte: it was "
        "damaged before the curator wrote to it."
    )


def test_a_hard_linked_odd_file_keeps_its_pages(tmp_path: Path) -> None:
    path = song(tmp_path, "ogg")
    path.write_bytes(odd_ogg("ogg", "a page lost"))
    written(tmp_path, TITLE, path.name)  # which leaves room in it for the next
    # That set the numbers right: they are made odd again.
    *rest, last = pages(path.read_bytes())
    path.write_bytes(b"".join([*rest, numbered(last, 99)]))
    before = path.read_bytes()
    again = [{"field": "title", "from": "Song", "to": "Tune"}]
    _, slots = written(tmp_path, again, path.name)
    assert "in_place" in slots.records[1]["detail"]
    os.link(path, tmp_path / "other.ogg")
    assert undone(slots) == [] and path.read_bytes() == before
    assert (tmp_path / "other.ogg").read_bytes() != before


def of_another(monkeypatch: pytest.MonkeyPatch, *paths: Path) -> None:
    """Files another user put there."""
    theirs, real = {p.stat().st_ino for p in paths}, Path.stat
    for path in paths:  # their numbers aren't given to a new file while they are open
        monkeypatch.setattr(sys, f"curator_{path.name}", path.open("rb"), raising=False)

    def stat(path: Path, **more: Any) -> os.stat_result:
        found = real(path, **more)
        if found.st_ino not in theirs:
            return found
        parts: Any = found.__reduce__()
        fields, named = parts[1]
        return os.stat_result((*fields[:4], 7, *fields[5:]), named)

    monkeypatch.setattr(Path, "stat", stat)


def test_files_of_another_user_are_written_and_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [song(tmp_path, name=str(n)) for n in (1, 2, 3)]
    of_another(monkeypatch, *paths[:2])
    assert paths[0].stat().st_uid == 7 and paths[2].stat().st_uid != 7
    # A small change goes into the file itself, which stays theirs.
    out, slots = written(tmp_path, TITLE, *(p.name for p in paths))
    assert out["state"] == "applied" and "owners" not in out
    undone(slots)
    out, _ = written(tmp_path, LONG, *(p.name for p in paths))
    assert out["state"] == "applied" and out["owners"] == 2
    unit = {"state": "done", "error": None, "subject": "Old", "result": out}
    assert jobs.came([unit, unit])["owners"] == 4


@pytest.mark.parametrize("refusal", [errno.EPERM, errno.EINVAL, errno.ENOTSUP])
def test_an_owner_that_cant_be_given_stops_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refusal: int
) -> None:
    """Not allowed, not known to the container, or not kept by the disk."""
    path = song(tmp_path, name="1")

    def refused(*_: Any, **__: Any) -> None:
        raise OSError(refusal, os.strerror(refusal))

    monkeypatch.setattr(os, "chown", refused)
    out, _ = written(tmp_path, LONG, path.name)
    assert out["state"] == "applied"


@pytest.mark.parametrize("fails", [1, 99])
@pytest.mark.parametrize("tags_only", [False, True])
def test_a_disk_that_fails_once_all_is_written_is_asked_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fails: int, tags_only: bool
) -> None:
    paths = [song(tmp_path, name=str(n)) for n in (1, 2)]
    monkeypatch.setattr(copying, "WAITS", (0.0, 0.0))
    real, left = applying._audio, [fails]

    def failing(folder: Path) -> list[dict[str, Any]]:
        left[0] -= 1
        if left[0] >= 0:
            raise OSError(errno.EIO, "Input/output error")
        return real(folder)

    monkeypatch.setattr(applying, "_audio", failing)
    given = params(tmp_path, [p.name for p in paths], None if tags_only else "New")
    for change in given["changes"]:
        change["tags"] = TITLE
    slots = Slots()
    out = apply({**given, "tags_only": tags_only}, slots)
    assert out["state"] == "applied"
    files = out["read"][0]["files"] if tags_only else out["files"]
    assert [f["name"] for f in files] == ["1.flac", "2.flac"]
    assert bool(out.get("unread")) == (fails > 1) == (files[0]["size"] == 0)
    assert undone(slots) == []
