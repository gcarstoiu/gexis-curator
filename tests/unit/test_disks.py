# SPDX-License-Identifier: GPL-3.0-or-later
"""What a disk does to writing: it runs full, it can't give a file two names, it takes no
longer name, another program writes to it too (found by the review of release candidate 31)."""

from __future__ import annotations

import errno
import hashlib
import os
import shutil
import stat
from pathlib import Path
from typing import Any

import pytest
from mediafile import MediaFile
from test_applying import AUDIO, Slots, snapshot
from test_writing import png

from gexis_curator import applying, artists, beside, in_place, matching, writing


def album(root: Path, name: str = "Old", kinds: tuple[str, ...] = ("flac", "mp3")) -> list[str]:
    folder = root / name
    folder.mkdir(parents=True)
    files = []
    for n, kind in enumerate(kinds, 1):
        files.append(f"{n}.{kind}")
        shutil.copyfile(AUDIO / f"silence.{kind}", folder / files[-1])
    return files


def params(root: Path, files: list[str], to: str | None = None, **more: Any) -> dict[str, Any]:
    changes: list[dict[str, Any]] = [
        {"file": f, "tags": [], "path": {"from": f"Old/{f}", "to": f"{to}/{f}"} if to else None}
        for f in files
    ]
    return {
        "job": 1,
        "library": 1,
        "root": str(root),
        "target": str(root),
        "mode": "inplace",
        "changes": changes,
        "cover": None,
        "release": None,
        "id3v23": False,
        "cover_file": None,
        "user_agent": "test",
    } | more


def apply(given: dict[str, Any], slots: Slots | None = None) -> dict[str, Any]:
    return applying.apply_album("Old", given, slots or Slots())  # type: ignore[arg-type]


def undone(slots: Slots) -> list[dict[str, Any]]:
    records = [r | {"id": n} for n, r in slots.records.items() if r["state"] in ("kept", "written")]
    records.sort(key=lambda r: -r["id"])
    images = {k: v for r in slots.records.values() for k, v in (r.get("images") or {}).items()}
    return [r for r in applying.undo_records(records, images) if r["outcome"] != "undone"]


@pytest.fixture
def full(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The disk runs full as a file whose name holds one of these is waited for."""
    names: list[str] = []
    real = os.fsync

    def fsync(fd: int) -> None:
        if any(name in os.path.basename(os.readlink(f"/proc/self/fd/{fd}")) for name in names):
            raise OSError(errno.ENOSPC, "No space left on device")
        real(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    return names


@pytest.mark.parametrize("mode", ["copy", "move"])
def test_a_full_disk_leaves_nothing_hidden_and_the_album_goes_later(
    tmp_path: Path, full: list[str], mode: str
) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    new.mkdir()
    files = album(old)
    cover = tmp_path / "chosen.png"
    cover.write_bytes(png(500, 1))
    before = snapshot(old)
    given = params(
        old, files, "Band/Tide", target=str(new), mode=mode, place=mode, cover_path=str(cover)
    )
    full.append("cover")
    out = apply(given)
    assert (out["state"], out["code"]) == ("failed", "room")
    assert snapshot(old) == before and list(new.iterdir()) == []
    full.clear()
    assert apply(given)["state"] == "applied"
    assert sorted(os.listdir(new / "Band" / "Tide")) == ["1.flac", "2.mp3", "cover.png"]


def test_a_full_disk_leaves_no_hidden_file_beside_a_track(tmp_path: Path, full: list[str]) -> None:
    files = album(tmp_path)
    before = snapshot(tmp_path)
    given = params(tmp_path, files)
    given["changes"][0]["tags"] = [{"field": "comments", "from": None, "to": "x" * 9000}]
    given["changes"][1]["sidecars"] = [{"ext": ".lrc", "text": "[00:01.00]la"}]
    for name in ("1.curator-new", "2.curator-new"):
        full[:] = [name]
        assert apply(given)["code"] == "room"
        assert snapshot(tmp_path) == before


def test_a_copy_cut_short_by_a_full_disk_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = album(tmp_path)
    before = snapshot(tmp_path)

    def copyfile(source: Any, target: Any, **_more: Any) -> None:
        Path(target).write_bytes(Path(source).read_bytes()[:500])
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(shutil, "copyfile", copyfile)
    given = params(tmp_path, files)
    given["changes"][0]["tags"] = [{"field": "comments", "from": None, "to": "x" * 9000}]
    assert apply(given)["code"] == "room"
    assert snapshot(tmp_path) == before


def test_a_folder_with_leftovers_alone_counts_as_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    files = album(old)
    there = new / "Band" / "Tide"
    there.mkdir(parents=True)
    given = params(old, files, "Band/Tide", target=str(new), mode="move", place="move")
    (there / "notes.txt").write_text("someone's")
    (there / ".cover.png.curator-new").write_bytes(b"x")
    # One written a moment ago may be another job's, with notes beside it or not.
    assert apply(given)["code"] == "there"
    (there / "notes.txt").rename(new / "notes.txt")
    assert apply(given)["code"] == "there"
    monkeypatch.setattr(applying, "LEFT", -1.0)
    # What someone's notes lie in is no album: they stay, and it goes in beside them.
    (new / "notes.txt").rename(there / "notes.txt")
    assert apply(given)["state"] == "applied"
    assert {"1.flac", "2.mp3", "notes.txt"} <= set(os.listdir(there))
    assert (there / "notes.txt").read_text() == "someone's"
    assert not (old / "Old").exists()


def test_a_folder_left_with_leftovers_goes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applying, "LEFT", -1.0)
    files = album(tmp_path)
    old = tmp_path / "Old"
    (old / ".cover.png.curator-new").write_bytes(b"x")
    (old / ".1.curator-new.flac").write_bytes(b"half of track one")
    assert apply(params(tmp_path, files, "New"))["state"] == "applied"
    assert not old.exists() and sorted(os.listdir(tmp_path / "New")) == files
    # Hidden music that is none of the album's may be a track's only copy: it stays.
    shutil.move(tmp_path / "New", old)
    (old / ".7.curator-new.flac").write_bytes(b"whose")
    assert apply(params(tmp_path, files, "New"))["state"] == "applied"
    assert os.listdir(old) == [".7.curator-new.flac"]


def test_new_files_on_a_disk_that_gives_a_file_one_name_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def link(*_args: Any, **_more: Any) -> None:
        raise OSError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(os, "link", link)
    files = album(tmp_path)
    given = params(tmp_path, files)
    given["changes"][0]["sidecars"] = [{"ext": ".lrc", "text": "[00:01.00]la"}]
    before = snapshot(tmp_path)
    slots = Slots()
    out = apply(given, slots)
    assert out["state"] == "applied", out
    assert (tmp_path / "Old" / "1.lrc").read_text() == "[00:01.00]la"
    assert undone(slots) == [] and snapshot(tmp_path) == before
    assert artists._new_file(tmp_path / "artist.jpg", b"picture") == (
        hashlib.sha256(b"picture").hexdigest()
    )
    # Never over one that is there, as with a link.
    assert artists._new_file(tmp_path / "artist.jpg", b"another") is None
    (tmp_path / "a").write_bytes(b"a")
    with pytest.raises(FileExistsError):
        writing.named(tmp_path / "a", tmp_path / "artist.jpg")
    assert (tmp_path / "artist.jpg").read_bytes() == b"picture"
    assert not [n for n in os.listdir(tmp_path) if n.startswith(".")]


@pytest.mark.parametrize("much", [1, 9000], ids=["in the file", "whole"])
def test_what_another_program_wrote_meanwhile_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, much: int
) -> None:
    files = album(tmp_path)
    for name in files:
        media = MediaFile(str(tmp_path / "Old" / name))
        media.artist = "Ann"
        media.save()
    before = snapshot(tmp_path)
    one = tmp_path / "Old" / "2.mp3"

    def meanwhile() -> None:
        media = MediaFile(str(one))
        media.artist = "Bob"
        media.save()
        before["Old/2.mp3"] = snapshot(tmp_path)["Old/2.mp3"]

    class Another(Slots):
        """Saves the file as soon as the curator has read it and kept what it read."""

        def call(self, name: str, payload: Any) -> Any:
            out = super().call(name, payload)
            if name == "undo.keep" and payload["path_before"] == str(one):
                meanwhile()
            return out

    given = params(tmp_path, files)
    for change in given["changes"]:
        change["tags"] = [{"field": "title", "from": None, "to": "x" * much}]
    slots = Another()
    out = apply(given, slots)
    assert (out["state"], out["code"]) == ("failed", "changed")
    assert out["reason"] == (
        "2.mp3: another program changed it at the same moment, so it was left as it is. "
        "What was written was put back."
    )
    assert snapshot(tmp_path) == before
    assert MediaFile(str(one)).artist == "Bob" and MediaFile(str(one)).title is None
    assert undone(slots) == [] and snapshot(tmp_path) == before


def test_a_write_cut_short_is_still_put_right(tmp_path: Path) -> None:
    """Only a file the curator knows it hasn't touched is left: one whose tags are half new,
    after a power cut, gets the old ones back."""
    files = album(tmp_path, kinds=("flac",))
    before = snapshot(tmp_path)
    given = params(tmp_path, files)
    given["changes"][0]["tags"] = [{"field": "title", "from": None, "to": "Song"}]

    class Off(BaseException):
        pass

    def cut(_fd: int, _at: Any, head: bytes, _tail: bytes) -> None:
        with (tmp_path / "Old" / "1.flac").open("r+b") as f:
            f.write(head[: len(head) - 9000])
        raise Off

    slots = Slots()
    with pytest.MonkeyPatch.context() as patch, pytest.raises(Off):
        patch.setattr(in_place, "_over", cut)
        apply(given, slots)
    assert snapshot(tmp_path) != before
    assert undone(slots) == [] and snapshot(tmp_path) == before


LONG = "Симфония № 9: " + "Allegro ma non troppo, un poco maestoso — " * 6
KOREAN = "교향곡 " * 60
FIELDS = {"albumartist": "Band", "album": "Tide", "year": 2001, "track": 4, "title": LONG}


def jpeg(side: int) -> bytes:
    """Enough of one for its size to be read."""
    size = side.to_bytes(2, "big")
    return b"\xff\xd8\xff\xc0\x00\x11\x08" + size + size + bytes(90)


def lengths(path: str) -> list[int]:
    return [len(part.encode()) for part in path.split("/")]


def test_a_name_is_cut_to_what_a_disk_takes(tmp_path: Path) -> None:
    template = "%albumartist%/%year% - %album%/%track% %title%"
    path = matching.path_for(template, FIELDS, ".flac")
    assert max(lengths(path)) <= writing.NAME_MADE and lengths(path)[-1] > 230
    assert path.startswith("Band/2001 - Tide/04 Симфония № 9") and path.endswith(".flac")
    # The number stays where it stands behind the title, and no letter is halved.
    path = matching.path_for("%title% - %track%", {**FIELDS, "title": KOREAN}, ".flac")
    assert path.endswith(" - 04.flac") and lengths(path)[0] <= writing.NAME_MADE
    # An accent stays with its letter; and where the two make one, they are one.
    for letter, whole, n in (
        ("q\N{COMBINING ACUTE ACCENT}", "q\N{COMBINING ACUTE ACCENT}", 80),
        ("e\N{COMBINING ACUTE ACCENT}", "\N{LATIN SMALL LETTER E WITH ACUTE}", 120),
    ):
        path = matching.path_for("%album%/%track%", {**FIELDS, "album": letter * 200}, ".mp3")
        assert path.split("/")[0] == whole * n
    two = {**FIELDS, "artist": "A" * 200, "title": "B" * 190}
    path = matching.path_for("%track% %artist% - %title%", two, ".mp3")
    assert path.startswith("04 A") and path.count("B") > 40 and lengths(path) == [240]
    # Room for a number, a format, and a lyrics file's second ending.
    assert writing.NAME_MADE + len(" (99)") + len(".lrc") <= writing.NAME_MAX
    short = matching.path_for(template, {**FIELDS, "title": "Song"}, ".flac")
    assert short == "Band/2001 - Tide/04 Song.flac"


def test_an_edition_too_long_beside_a_long_name_goes_unsaid(tmp_path: Path) -> None:
    top = tmp_path / ("T" * 240)
    top.mkdir()
    mine = {"release": "1", "edition": "edition of twenty-five", "format": "MP3"}
    theirs = {"release": "2", "edition": "", "format": "FLAC"}
    assert beside.name(top, mine, theirs).name == "T" * 240 + " (MP3)"
    assert beside.name(top, mine, {**theirs, "format": "MP3"}).name == "T" * 240 + " (2)"
    assert applying.numbered("s" * 251 + ".jpg", {"s" * 251 + ".jpg"}) == "s" * 247 + " (2).jpg"


@pytest.mark.parametrize("mode", ["inplace", "copy", "move"])
def test_an_album_with_long_names_is_written(tmp_path: Path, mode: str) -> None:
    """Also one whose names were worked out by an earlier version, uncut; and a file whose own
    name is as long as a disk takes can be written whole."""
    old, new = tmp_path / "old", tmp_path / "new"
    new.mkdir()
    folder = old / "Old"
    folder.mkdir(parents=True)
    name = "s" * 250 + ".flac"
    shutil.copyfile(AUDIO / "silence.flac", folder / name)
    (folder / ("s" * 250 + ".lrc")).write_text("[00:01.00]la")
    before = snapshot(old)
    given = params(old, [name], mode=mode, target=str(new if mode != "inplace" else old))
    given["changes"][0]["tags"] = [{"field": "title", "from": None, "to": LONG * 40}]
    slots = Slots()
    assert apply(given, slots)["state"] == "applied"
    if mode == "inplace":
        assert undone(slots) == [] and snapshot(old) == before
        given["changes"][0]["path"] = {"from": "", "to": f"Band/2001 - Tide/04 {LONG}.flac"}
        slots = Slots()
        out = apply(given, slots)
        assert out["state"] == "applied", out
        assert MediaFile(str(old / out["to"] / out["files"][0]["name"])).title == LONG * 40
        assert [Path(n).suffix for n in out["names"]] == [".flac", ".lrc"]
    assert undone(slots) == []
    assert snapshot(old) == before


@pytest.mark.parametrize("new", ["cover.jpg", "cover.png"])
def test_an_undone_cover_can_be_read_by_those_who_could(tmp_path: Path, new: str) -> None:
    files = album(tmp_path)
    folder = tmp_path / "Old"
    chosen = tmp_path / "chosen"
    chosen.write_bytes(png(500, 1) if new.endswith("png") else jpeg(600))
    was = os.umask(0o077)  # the service's own (__main__.py)
    try:
        for name in files:
            (folder / name).chmod(0o664)
        (folder / "cover.jpg").write_bytes(b"old")
        (folder / "cover.jpg").chmod(0o646)
        slots = Slots()
        out = apply(params(tmp_path, files, cover_path=str(chosen)), slots)
        assert out["cover"] == new
        # A record an earlier version kept says nothing of them: then as the music has them.
        kept = [r["detail"].pop("rights", None) for r in slots.records.values()]
        assert undone(slots) == [] and (folder / "cover.jpg").read_bytes() == b"old"
        now = stat.S_IMODE((folder / "cover.jpg").stat().st_mode)
        assert now == (0o646 if new == "cover.jpg" else 0o664)
        if new == "cover.png":
            slots = Slots()
            apply(params(tmp_path, files, cover_path=str(chosen)), slots)
            assert undone(slots) == [] and any(kept)
            assert stat.S_IMODE((folder / "cover.jpg").stat().st_mode) == 0o664
            (folder / "cover.jpg").chmod(0o604)
            slots = Slots()
            apply(params(tmp_path, files, cover_path=str(chosen)), slots)
            assert undone(slots) == []
            assert stat.S_IMODE((folder / "cover.jpg").stat().st_mode) == 0o604
    finally:
        os.umask(was)
