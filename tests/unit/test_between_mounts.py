# SPDX-License-Identifier: GPL-3.0-or-later
"""An album moved between two folders mounted apart: a stop at any moment never costs a track,
and what a disk refuses is taken back (found by the review of release candidate 31)."""

from __future__ import annotations

import contextlib
import errno
import os
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from test_applying import AUDIO, Slots, snapshot

from gexis_curator import applying, writing


class Stopped(BaseException):
    """The power going."""


@pytest.fixture
def mounts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """Two folders nothing can be renamed between, as two mounts are."""
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    real = os.rename

    def rename(one: Any, other: Any) -> None:
        if (old in Path(one).parents) != (old in Path(other).parents):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        real(one, other)

    monkeypatch.setattr(os, "rename", rename)
    return old, new


def album(old: Path, scans: bool = False) -> None:
    folder = old / "Rip"
    folder.mkdir()
    for n in range(1, 4):
        shutil.copyfile(AUDIO / "silence.flac", folder / f"{n}.flac")
    if scans:
        (folder / "Scans" / "Inside").mkdir(parents=True)
        (folder / "Scans" / "back.jpg").write_bytes(b"back" * 999)
        (folder / "Scans" / "Inside" / "1.png").write_bytes(b"one" * 999)


def params(old: Path, new: Path, tags: bool = False, **more: Any) -> dict[str, Any]:
    changes = [
        {
            "file": f"{n}.flac",
            "tags": [{"field": "title", "from": None, "to": f"Song {n}"}] if tags else [],
            "path": {"from": f"Rip/{n}.flac", "to": f"Band/Tide/0{n}.flac"},
        }
        for n in range(1, 4)
    ]
    return {
        "job": 1,
        "library": 1,
        "root": str(old),
        "target": str(new),
        "mode": "move",
        "place": "move",
        "changes": changes,
        "cover": None,
        "release": None,
        "id3v23": False,
        "cover_file": None,
        "user_agent": "test",
    } | more


def begun(slots: Slots) -> list[dict[str, Any]]:
    records = [r | {"id": n} for n, r in slots.records.items() if r["state"] in ("kept", "written")]
    return sorted(records, key=lambda r: -r["id"])


def undone(slots: Slots) -> list[dict[str, Any]]:
    images: dict[str, bytes] = {}
    for record in begun(slots):
        images.update(record.get("images") or {})
    across = applying._across(slots)  # type: ignore[arg-type]
    done = applying.undo_records(begun(slots), images, across=across)
    return [r for r in done if r["outcome"] != "undone"]


def names(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


WHOLE = [f"Band/Tide/0{n}.flac" for n in range(1, 4)]


@contextlib.contextmanager
def stopped_at(
    monkeypatch: pytest.MonkeyPatch, last: Path, then: Callable[[], None] = lambda: None
) -> Iterator[None]:
    """The power goes as this file is about to be removed: nothing is, from there on. then:
    what the disks lost with it."""
    real = Path.unlink
    off: list[Path] = []

    def unlink(path: Path, missing_ok: bool = False) -> None:
        if path == last or off:
            off.append(path)
            raise Stopped
        real(path, missing_ok=missing_ok)

    with monkeypatch.context() as patch, pytest.raises(Stopped):
        patch.setattr(Path, "unlink", unlink)
        yield
    then()


@pytest.mark.parametrize("tags", [False, True])
def test_a_stop_before_the_old_file_is_removed(
    mounts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, tags: bool
) -> None:
    old, new = mounts
    album(old)
    before = snapshot(old)
    slots = Slots()
    with stopped_at(monkeypatch, old / "Rip" / "2.flac"):
        applying.apply_album("Rip", params(old, new, tags), slots)  # type: ignore[arg-type]
    assert (old / "Rip" / "2.flac").exists() and (new / WHOLE[1]).exists()
    again = params(old, new, tags, begun=begun(slots), images={})
    out = applying.apply_album("Rip", again, slots)  # type: ignore[arg-type]
    assert out["state"] == "applied", out
    assert names(new) == WHOLE and names(old) == []
    assert undone(slots) == []
    assert snapshot(old) == before and names(new) == []


@pytest.mark.parametrize("name", [".02.curator-new.flac", ".02.flac.curator-new"])
@pytest.mark.parametrize("tags", [False, True])
def test_a_file_left_only_under_its_hidden_name_is_never_deleted(
    mounts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, tags: bool, name: str
) -> None:
    """What release candidate 31 could leave: the old disk had forgotten the file, the new one
    hadn't kept its name yet."""
    old, new = mounts
    album(old)
    before = snapshot(old)
    slots = Slots()

    def forgotten() -> None:
        (old / "Rip" / "2.flac").unlink()
        os.rename(new / WHOLE[1], (new / WHOLE[1]).with_name(name))

    with stopped_at(monkeypatch, old / "Rip" / "2.flac", forgotten):
        applying.apply_album("Rip", params(old, new, tags), slots)  # type: ignore[arg-type]
    again = params(old, new, tags, begun=begun(slots), images={})
    out = applying.apply_album("Rip", again, slots)  # type: ignore[arg-type]
    assert out["state"] == "applied", out
    assert names(new) == WHOLE and names(old) == []
    assert undone(slots) == []
    assert snapshot(old) == before


def test_the_old_file_goes_once_the_disk_has_the_new_ones_name(
    mounts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    old, new = mounts
    one = old / "a.flac"
    one.write_bytes(b"music")
    seen = []
    real = writing.settled

    def settled(path: Path) -> None:
        seen.append((path, one.exists()))
        real(path)

    monkeypatch.setattr(writing, "settled", settled)
    writing.move(one, new / "b.flac")
    assert (new, True) in seen
    assert not one.exists() and (new / "b.flac").read_bytes() == b"music"


@pytest.mark.parametrize("tags", [False, True])
def test_an_old_file_that_cant_be_removed_stays_and_the_copy_goes(
    mounts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, tags: bool
) -> None:
    old, new = mounts
    album(old)
    before = snapshot(old)
    real = Path.unlink

    def unlink(path: Path, missing_ok: bool = False) -> None:
        if path == old / "Rip" / "2.flac":
            raise PermissionError(errno.EACCES, "Permission denied")
        real(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    slots = Slots()
    out = applying.apply_album("Rip", params(old, new, tags), slots)  # type: ignore[arg-type]
    assert out["state"] == "failed" and out["code"] == "disk"
    assert out["reason"] == (
        "2.flac: the curator may not remove it from its old folder, so the album stays there. "
        "What was written was put back."
    )
    assert snapshot(old) == before and list(new.iterdir()) == []
    monkeypatch.setattr(Path, "unlink", real)
    out = applying.apply_album("Rip", params(old, new, tags), Slots())  # type: ignore[arg-type]
    assert out["state"] == "applied" and names(new) == WHOLE


def test_a_new_disk_that_doesnt_take_the_file_leaves_the_old_one(
    mounts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    old, new = mounts
    album(old)
    before = snapshot(old)
    real = writing.settled

    def settled(path: Path) -> None:
        if path.name == "Tide" and (path / "02.flac").exists():
            raise OSError(errno.ENOSPC, "No space left on device")
        real(path)

    monkeypatch.setattr(writing, "settled", settled)
    out = applying.apply_album("Rip", params(old, new), Slots())  # type: ignore[arg-type]
    assert out["code"] == "room"
    assert out["reason"].startswith("2.flac: there is no room left on the disk.")
    assert snapshot(old) == before and list(new.iterdir()) == []


def test_an_undo_stopped_between_the_two_is_finished(
    mounts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    old, new = mounts
    album(old)
    before = snapshot(old)
    slots = Slots()
    out = applying.apply_album("Rip", params(old, new, True), slots)  # type: ignore[arg-type]
    assert out["state"] == "applied"
    with stopped_at(monkeypatch, new / WHOLE[1]):
        undone(slots)
    assert (old / "Rip" / "2.flac").exists() and (new / WHOLE[1]).exists()
    assert undone(slots) == []
    assert snapshot(old) == before and names(new) == []


def test_another_file_in_the_old_place_is_left(mounts: tuple[Path, Path]) -> None:
    old, new = mounts
    album(old)
    slots = Slots()
    applying.apply_album("Rip", params(old, new), slots)  # type: ignore[arg-type]
    (old / "Rip").mkdir()
    (old / "Rip" / "1.flac").write_bytes(b"another")
    # A link to where the file is now is no second copy of it.
    (old / "Rip" / "2.flac").symlink_to(new / WHOLE[1])
    left = [r for r in undone(slots) if r["note"]]
    assert len(left) == 2 and all("another file has its old name" in r["note"] for r in left)
    # They are tried again, with what waits for them.
    assert {r["outcome"] for r in left} == {"again"}
    assert names(new) == WHOLE[:2]


def test_an_album_goes_with_its_scans_and_comes_back(mounts: tuple[Path, Path]) -> None:
    old, new = mounts
    album(old, scans=True)
    before = snapshot(old)
    slots = Slots()
    out = applying.apply_album("Rip", params(old, new), slots)  # type: ignore[arg-type]
    assert out["state"] == "applied", out
    assert out["moved"] == 2 and out["with"] == {"scans": 2}
    assert names(new) == [*WHOLE, "Band/Tide/Scans/Inside/1.png", "Band/Tide/Scans/back.jpg"]
    assert list(old.iterdir()) == []
    assert undone(slots) == []
    assert snapshot(old) == before and list(new.iterdir()) == []


def test_scans_that_cant_go_put_the_album_back(
    mounts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    old, new = mounts
    album(old, scans=True)
    before = snapshot(old)
    real = shutil.copyfile

    def full(source: Any, target: Any, **more: Any) -> Any:
        if Path(source).name == "back.jpg":
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(source, target, **more)

    monkeypatch.setattr(shutil, "copyfile", full)
    out = applying.apply_album("Rip", params(old, new), Slots())  # type: ignore[arg-type]
    assert out["state"] == "failed" and out["code"] == "room"
    assert out["reason"].startswith("back.jpg: there is no room left on the disk.")
    assert snapshot(old) == before and list(new.iterdir()) == []


@pytest.mark.parametrize("apart", [False, True], ids=["one disk", "two mounts"])
def test_the_same_album_put_into_its_old_folder_again_takes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, apart: bool
) -> None:
    """The tracks can't go back, as their names are taken. The cover and the scans are the same
    in both places, but were never on their way: the library keeps its own."""
    if apart:
        old, new = tmp_path / "old", tmp_path / "new"
        real = os.rename

        def rename(one: Any, other: Any) -> None:
            if (old in Path(one).parents) != (old in Path(other).parents):
                raise OSError(errno.EXDEV, "Invalid cross-device link")
            real(one, other)

        monkeypatch.setattr(os, "rename", rename)
    else:
        old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    album(old, scans=True)
    (old / "Rip" / "cover.jpg").write_bytes(b"cover" * 99)
    shutil.copytree(old / "Rip", tmp_path / "again")
    slots = Slots()
    out = applying.apply_album("Rip", params(old, new, True), slots)  # type: ignore[arg-type]
    assert out["state"] == "applied", out
    there = snapshot(new)
    assert {Path(n).name for n in there} >= {"cover.jpg", "back.jpg", "1.png", "01.flac"}
    shutil.copytree(tmp_path / "again", old / "Rip")
    before = snapshot(old)
    # The tracks are tried again; the scans, which go back into the folder there, may be left.
    assert {"again"} <= {r["outcome"] for r in undone(slots)} <= {"again", "left"}
    assert snapshot(new) == there and snapshot(old) == before
