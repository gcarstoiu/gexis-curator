# SPDX-License-Identifier: GPL-3.0-or-later
"""Undo over real files and the service's own records, with stops, faults and other albums in
the way (the review of release candidate 31): no music goes, and no Undo is lost."""

from __future__ import annotations

import errno
import hashlib
import itertools
import os
import shutil
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from mediafile import Image, ImageType, MediaFile
from test_small_covers import picture
from test_writing import png

from gexis_curator import applying, in_place, undoing, writing
from gexis_curator.db import open_database
from gexis_curator.library import Libraries
from gexis_curator.trail import Trail
from gexis_curator.undo import AGAIN, UndoStore

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
Results = dict[tuple[int, str], dict[str, Any]]


class Stop(BaseException):
    """The power is cut."""


class Curator:
    """The service's side of a worker: the undo records in a database of their own."""

    def __init__(self, tmp_path: Path, *folders: str) -> None:
        self.root = tmp_path / (folders[0] if folders else "music")
        self.conn = open_database(tmp_path / "curator.db")
        libraries = Libraries(self.conn)
        for name in folders or ("music",):
            (tmp_path / name).mkdir(exist_ok=True)
            libraries.add(tmp_path / name, "inplace", None, ["lyrion"])
        self.roots = {lib["id"]: lib["folder"] for lib in libraries.all(counts=False)}
        self.store = UndoStore(self.conn, tmp_path / "images")
        self.results: Results = {}
        self.job = 0
        self.calls: list[str] = []
        self.stop_at = 0  # the call that isn't answered any more, counted from 1

    def call(self, name: str, given: Any) -> Any:
        self.calls.append(name)
        if self.stop_at and len(self.calls) == self.stop_at:
            raise Stop
        return getattr(self.store, name.removeprefix("undo."))(given)

    def apply(self, folder: str, changes: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
        self.job += 1
        params = {
            "job": self.job,
            "library": 1,
            "root": str(self.root),
            "target": str(self.root),
            "mode": "inplace",
            "changes": changes,
            "cover": None,
            "release": None,
            "id3v23": False,
            "cover_file": None,
            "user_agent": "test",
        } | more
        done = applying.apply_album(folder, params, self)  # type: ignore[arg-type]
        self.results[(self.job, folder)] = {"mode": params["mode"], **done}
        return done

    def undo(self, job: int, folder: str, **more: Any) -> dict[str, Any]:
        """One album put back, under what was written to it since, as the service has it done."""
        records, images = self.store.records(job, folder)
        after = Trail(self.conn, self.roots, lambda j, f: self.results.get((j, f))).after(
            job, folder
        )
        given: dict[str, Any] = {
            "records": records,
            "images": images,
            "left_empty": self.store.left_empty(records),
            "root": str(self.root),
            "roots": [(root, True) for root in self.roots.values()],
            "home_root": str(self.root),
            "stayed": self.results.get((job, folder), {}).get("stayed"),
            "back": self.store.back(job, folder),
        } | more
        if after.writes:
            later = []
            for write in after.writes:
                theirs, held = self.store.records(write.job, write.folder)
                later += theirs
                images.update(held)
            now = {str(Path(p).parent.relative_to(self.root)) for p in after.files}
            given |= {"later": later, "home": folder, "now": now.pop(), "before": {}}
        done = applying.undo_album(folder, given, self)  # type: ignore[arg-type]
        self.store.marked(done["results"])
        return done


@pytest.fixture
def curator(tmp_path: Path) -> Curator:
    return Curator(tmp_path)


def song(path: Path, title: str = "One", **tags: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SILENCE / f"silence{path.suffix}", path)
    media = MediaFile(str(path))
    media.title, media.album, media.artist = title, "Tide", "Band"
    for field, value in tags.items():
        setattr(media, field, value)
    media.save()
    return path


def album(root: Path, folder: str = "Old", names: tuple[str, ...] = ("1.flac", "2.mp3")) -> None:
    for n, name in enumerate(names, 1):
        song(root / folder / name, f"Song {n}")


def titled(name: str, was: str, to: str, path: tuple[str, str] | None = None) -> dict[str, Any]:
    return {
        "file": name,
        "tags": [{"field": "title", "from": was, "to": to}] if was != to else [],
        "path": {"from": path[0], "to": path[1]} if path else None,
    }


def renamed(folder: str, new: str, *names: str) -> list[dict[str, Any]]:
    return [
        {"file": n, "tags": [], "path": {"from": f"{folder}/{n}", "to": f"{new}/{n}"}}
        for n in names
    ]


def snapshot(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def outcomes(done: Mapping[str, Any]) -> set[str]:
    return {r["outcome"] for r in done["results"]}


# ── A copy, and what it is a copy of ─────────────────────────────────────────────


@pytest.fixture
def copied(tmp_path: Path) -> tuple[Curator, dict[str, Any]]:
    """An album copied into the library, other tags in the copy; and where it came from."""
    curator = Curator(tmp_path, "old", "new")
    album(tmp_path / "old")
    (tmp_path / "old" / "Old" / "booklet.txt").write_text("notes")
    changes = [titled("1.flac", "Song 1", "Other"), titled("2.mp3", "Song 2", "Song 2")]
    for change in changes:
        name = change["file"]
        change["path"] = {"from": f"Old/{name}", "to": f"New/{name}"}
    done = curator.apply("Old", changes, target=str(tmp_path / "new"), mode="copy", lands=True)
    assert done["state"] == "applied", done
    of = {"root": str(tmp_path / "old"), "had": True, "folder": "Old", "folders": ["Old"]}
    return curator, of


def test_the_first_copy_into_an_empty_library_that_fails_is_whole_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing is there then, as there was before: the library's disk isn't away for that."""
    curator = Curator(tmp_path, "old", "new")
    album(tmp_path / "old")
    real = applying.Album.copied

    def full(self: applying.Album, dest: Path, found: dict[str, Any]) -> None:
        real(self, dest, found)
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(applying.Album, "copied", full)
    more = {"target": str(tmp_path / "new"), "mode": "copy", "lands": True, "had": False}
    # Names without a folder: nothing else is in the library either.
    changes = [titled(n, "", "", (f"Old/{n}", n)) for n in ("1.flac", "2.mp3")]
    done = curator.apply("Old", changes, **more)
    assert done["state"] == "failed" and "part" not in done, done
    assert done["reason"].endswith("What was written was put back.")
    assert list((tmp_path / "new").iterdir()) == []


def before_this_version(curator: Curator) -> None:
    """The copy's records as release candidate 31 kept them: not where it was copied from."""
    curator.conn.execute("UPDATE undo SET detail = json_remove(detail, '$.of')")


@pytest.mark.parametrize("old", [False, True], ids=["now", "copied before"])
def test_a_copy_goes_while_its_original_is_there(
    copied: tuple[Curator, dict[str, Any]], tmp_path: Path, old: bool
) -> None:
    curator, of = copied
    before = snapshot(tmp_path / "old")
    if old:
        before_this_version(curator)
    # Its tags may be other ones since: the music is what counts.
    media = MediaFile(str(tmp_path / "old" / "Old" / "2.mp3"))
    media.title = "Written since"
    media.save()
    done = curator.undo(1, "Old", copied=of, home_root=None, root=None)
    assert outcomes(done) == {"undone"}
    assert snapshot(tmp_path / "new") == {}
    assert snapshot(tmp_path / "old").keys() == before.keys()


def damaged(path: Path, by: int = 0x55) -> None:
    data = path.read_bytes()
    path.write_bytes(data[:-900] + bytes(b ^ by for b in data[-900:]))


def test_a_copy_that_was_damaged_since_goes_while_its_original_is_as_it_was(
    copied: tuple[Curator, dict[str, Any]], tmp_path: Path
) -> None:
    """The copy's music isn't what it was (a file that went bad, a write that changed its
    audio): its original is, as the copy's record has it, so it goes (F8 point 3)."""
    curator, of = copied
    before = snapshot(tmp_path / "old")
    for name, left in (("1.flac", 0), ("2.mp3", 0.5)):
        bad = tmp_path / "new" / "New" / name
        data = bad.read_bytes()
        bad.write_bytes(data[: round(len(data) * left)])
    assert undoing.only_copy(curator.store.records(1, "Old")[0], of) == ""
    done = curator.undo(1, "Old", copied=of, home_root=None, root=None)
    assert outcomes(done) == {"undone"}, done
    assert snapshot(tmp_path / "new") == {}
    assert snapshot(tmp_path / "old") == before


@pytest.mark.parametrize("name", ["1.flac", "2.mp3"])
def test_a_damaged_copy_stays_where_its_original_is_not_what_it_was_either(
    copied: tuple[Curator, dict[str, Any]], tmp_path: Path, name: str
) -> None:
    """Never the only good copy: the original changed too, and the copy says why it stays."""
    curator, of = copied
    damaged(tmp_path / "new" / "New" / name)
    damaged(tmp_path / "old" / "Old" / name, 0x33)
    there = snapshot(tmp_path / "new")
    said = undoing.only_copy(curator.store.records(1, "Old")[0], of)
    assert "isn’t in" not in said and "only good one" in said, said
    curator.undo(1, "Old", copied=of, home_root=None, root=None)
    assert name in {Path(k).name for k in snapshot(tmp_path / "new")}
    assert snapshot(tmp_path / "new").keys() <= there.keys()


def gone(old: Path, new: Path) -> None:
    shutil.rmtree(old / "Old")
    song(old / "Another" / "1.flac")


def one_gone(old: Path, new: Path) -> None:
    (old / "Old" / "2.mp3").unlink()


def another(old: Path, new: Path) -> None:
    """Other music under the same name."""
    data = (old / "Old" / "2.mp3").read_bytes()
    (old / "Old" / "2.mp3").write_bytes(data[:-900] + bytes(b ^ 0x55 for b in data[-900:]))


def a_link(old: Path, new: Path) -> None:
    (old / "Old" / "1.flac").unlink()
    (old / "Old" / "1.flac").symlink_to(new / "New" / "1.flac")


def away(old: Path, new: Path) -> None:
    old.rename(old.with_name("elsewhere"))


def unmounted(old: Path, new: Path) -> None:
    away(old, new)
    old.mkdir()


@pytest.mark.parametrize("old", [False, True], ids=["now", "copied before"])
@pytest.mark.parametrize("what", [gone, one_gone, another, a_link, away, unmounted])
def test_the_only_copy_stays(
    copied: tuple[Curator, dict[str, Any]],
    tmp_path: Path,
    what: Callable[[Path, Path], None],
    old: bool,
) -> None:
    curator, of = copied
    if old:
        before_this_version(curator)
    before = snapshot(tmp_path / "new")
    what(tmp_path / "old", tmp_path / "new")
    done = curator.undo(1, "Old", copied=of, home_root=None, root=None)
    where = tmp_path / "old"
    if what in (away, unmounted):
        assert done["stays"] == (
            f"{where} isn’t there now, so the curator can’t tell whether the original is still "
            "in it. The copy stays."
        )
    else:
        assert done["stays"] == (
            f"its original isn’t in {where / 'Old'} any more, so this copy is the only one. "
            "It stays."
        )
    assert snapshot(tmp_path / "new") == before
    assert curator.store.can(1, "Old")
    # Asked for by a click, it is answered by a few reads.
    records = curator.store.records(1, "Old")[0]
    assert undoing.only_copy(records, of) == done["stays"]


@pytest.mark.parametrize("old", [False, True], ids=["now", "copied before"])
def test_what_came_with_the_music_stays_where_it_is_the_only_one(
    copied: tuple[Curator, dict[str, Any]], tmp_path: Path, old: bool
) -> None:
    """The booklet was cleared from the old folder, as the library has it."""
    curator, of = copied
    if old:
        before_this_version(curator)
    there, where = snapshot(tmp_path / "new"), tmp_path / "old" / "Old"
    given = {"copied": of, "home_root": None, "root": None}
    said = (
        f"booklet.txt is no longer in {where} as it was copied, so the one in the library may be "
        "the only one. The copy stays. Put it back there, or move it out of the copy, and Undo "
        "works again."
    )
    (where / "booklet.txt").unlink()
    assert curator.undo(1, "Old", **given)["stays"] == said
    assert undoing.only_copy(curator.store.records(1, "Old")[0], of) == said
    # Another file by now, of the same length.
    (where / "booklet.txt").write_text("other")
    assert curator.undo(1, "Old", **given)["stays"] == said
    assert snapshot(tmp_path / "new") == there and curator.store.can(1, "Old")
    # The same file, wherever in the old folder; or the user took the one of the copy away.
    if old:
        (where / "Scans").mkdir()
        (where / "Scans" / "a.txt").write_text("notes")
    else:
        (tmp_path / "new" / "New" / "booklet.txt").rename(tmp_path / "mine.txt")
    assert outcomes(curator.undo(1, "Old", **given)) == {"undone"}
    assert snapshot(tmp_path / "new") == {}


@pytest.mark.parametrize("old", [False, True], ids=["now", "copied before"])
def test_a_file_the_user_changed_in_the_copy_is_left(
    copied: tuple[Curator, dict[str, Any]], tmp_path: Path, old: bool
) -> None:
    curator, of = copied
    if old:
        before_this_version(curator)
    mine = tmp_path / "new" / "New" / "booklet.txt"
    mine.write_text("notes, and more of them")
    assert undoing.only_copy(curator.store.records(1, "Old")[0], of) == ""
    done = curator.undo(1, "Old", copied=of, home_root=None, root=None)
    said = {r["note"] for r in done["results"] if r["note"]}
    assert said == {"booklet.txt changed since it was written, so it was left as it is."}
    assert list(snapshot(tmp_path / "new")) == ["New/booklet.txt"]


@pytest.mark.parametrize("old", [False, True], ids=["now", "copied before"])
@pytest.mark.parametrize("name", ["all.m3u", "cover.jpg", "cover.png"])
def test_what_was_rewritten_as_it_was_copied_is_no_original_of_itself(
    tmp_path: Path, name: str, old: bool
) -> None:
    """A list corrected or a cover replaced in the copy, by the same write: Undo took it for a
    file the user had changed, and deleted the only cue sheet there was."""
    curator, where = Curator(tmp_path, "old", "new"), tmp_path / "old" / "Old"
    changes = listed(tmp_path / "old")
    mine = b"1.flac\n2.mp3\n" if name == "all.m3u" else b"the user's own"
    (where / name).write_bytes(mine)
    (tmp_path / "chosen.jpg").write_bytes(picture(1))
    if name != "all.m3u":
        (where / "all.m3u").unlink()
    more: dict[str, Any] = {"target": str(tmp_path / "new"), "mode": "copy", "lands": True}
    if name != "all.m3u":
        more["cover_path"] = str(tmp_path / "chosen.jpg")
    before = snapshot(tmp_path / "old")
    assert curator.apply("Old", changes, **more)["state"] == "applied"
    there = tmp_path / "new" / "Band" / "Tide"
    assert (there / name).is_file() == (name != "cover.png")
    assert name == "cover.png" or (there / name).read_bytes() != mine
    if old:
        before_this_version(curator)
    of = {"root": str(tmp_path / "old"), "had": True, "folder": "Old", "folders": ["Old"]}
    given = {"copied": of, "home_root": None, "root": None}
    (where / name).unlink()
    (where / "another.txt").write_bytes(mine[::-1])
    copy = snapshot(tmp_path / "new")
    said = f"{name} is no longer in {where} as it was copied, "
    said += (
        "and only the records of Undo have it still. The copy stays. Put it back there, and Undo "
        "works again."
        if name != "all.m3u"
        else "so the one in the library may be the only one. The copy stays. Put it back there, "
        "or move it out of the copy, and Undo works again."
    )
    assert undoing.only_copy(curator.store.records(1, "Old")[0], of) == said
    assert curator.undo(1, "Old", **given)["stays"] == said
    assert snapshot(tmp_path / "new") == copy
    if name == "all.m3u":
        # The user's own put back into the copy, it isn't its own original either.
        corrected = (there / name).read_bytes()
        (there / name).write_bytes(mine)
        assert undoing.only_copy(curator.store.records(1, "Old")[0], of) == said
        assert curator.undo(1, "Old", **given)["stays"] == said
        assert (there / name).read_bytes() == mine
        (there / name).write_bytes(corrected)
        # The user took the one of the copy away, as said.
        (there / name).rename(tmp_path / "taken.m3u")
    else:
        (there / "cover.jpg").unlink()  # the new one
        assert undoing.only_copy(curator.store.records(1, "Old")[0], of) == said
        (where / "mine").write_bytes(mine)  # there again, whatever its name
    assert undoing.only_copy(curator.store.records(1, "Old")[0], of) == ""
    assert outcomes(curator.undo(1, "Old", **given)) == {"undone"}
    assert snapshot(tmp_path / "new") == {}
    left = {k: v for k, v in snapshot(tmp_path / "old").items() if k != "Old/another.txt"}
    assert left.items() <= {**before, "Old/mine": before[f"Old/{name}"]}.items()


def test_a_list_the_user_changed_in_the_copy_is_left(tmp_path: Path) -> None:
    curator = Curator(tmp_path, "old", "new")
    changes = listed(tmp_path / "old")
    curator.apply("Old", changes, target=str(tmp_path / "new"), mode="copy", lands=True)
    mine = tmp_path / "new" / "Band" / "Tide" / "all.m3u"
    mine.write_text("in another order")
    of = {"root": str(tmp_path / "old"), "had": True, "folder": "Old", "folders": ["Old"]}
    (tmp_path / "old" / "Old" / "all.m3u").unlink()
    done = curator.undo(1, "Old", copied=of, home_root=None, root=None)
    assert "stays" not in done and mine.read_text() == "in another order"
    assert list(snapshot(tmp_path / "new")) == ["Band/Tide/all.m3u"]


def test_all_that_is_the_only_one_is_told_of() -> None:
    folder = Path("/new/Tide")
    records = [
        {"path_after": str(folder / name), "detail": {}}
        for name in ("video.mkv", "Scans/1.png", "Scans/2.png", "a.pdf")
    ]
    said = undoing._only_here(records[:2], {str(folder)}, Path("/old/Tide"))
    assert said.startswith(
        "Scans/1.png and video.mkv are no longer in /old/Tide as they were copied, so the ones "
        "in the library may be the only ones. "
    )
    said = undoing._only_here(records, {str(folder)}, Path("/old/Tide"))
    assert said.startswith("Scans/1.png, Scans/2.png and 2 more files are no longer in")


@pytest.mark.parametrize("old", [False, True], ids=["now", "copied before"])
@pytest.mark.parametrize("others", [False, True], ids=["alone", "beside others"])
def test_the_artists_picture_goes_only_where_the_old_folder_has_it(
    tmp_path: Path, old: bool, others: bool
) -> None:
    """It stays for another album of the artist's; the last one leaves it only if its own is
    there."""
    curator = Curator(tmp_path, "old", "new")
    album(tmp_path / "old", "Band/Old")
    picture, copy = (
        tmp_path / "old" / "Band" / "artist.jpg",
        tmp_path / "new" / "Band" / "artist.jpg",
    )
    picture.write_bytes(b"the band")
    more = {"target": str(tmp_path / "new"), "mode": "copy", "lands": True, "of_the_artist": True}
    more["theirs"] = [("Band", True)]
    done = curator.apply("Band/Old", renamed("Band/Old", "Band/New", "1.flac", "2.mp3"), **more)
    assert done["state"] == "applied" and copy.is_file()
    if old:
        before_this_version(curator)
    if others:
        song(tmp_path / "new" / "Band" / "Else" / "1.flac")
    of = {
        "root": str(tmp_path / "old"),
        "had": True,
        "folder": "Band/Old",
        "folders": ["Band/Old"],
    }
    given = {"copied": of, "home_root": None, "root": None}
    picture.unlink()
    done = curator.undo(1, "Band/Old", **given)
    if others:
        assert outcomes(done) == {"undone"} and copy.is_file()
        return
    assert done["stays"].startswith(f"artist.jpg is no longer in {picture.parent} as it was copied")
    picture.write_bytes(b"the band")
    assert outcomes(curator.undo(1, "Band/Old", **given)) == {"undone"}
    assert snapshot(tmp_path / "new") == {}


def test_an_artists_picture_handed_on_is_known_by_where_it_came_from(tmp_path: Path) -> None:
    """Albums in the library's own folder, by a template without artists: the picture of one
    artist goes with the last album of all."""
    curator = Curator(tmp_path, "old", "new")
    old, new = tmp_path / "old", tmp_path / "new"
    for name in ("Band/One", "Other/Two"):
        album(old, name)
    (old / "Band" / "artist.jpg").write_bytes(b"the band")
    more = {"target": str(new), "mode": "copy", "lands": True, "of_the_artist": True}
    for name in ("Band/One", "Other/Two"):
        more["theirs"] = [(name.split("/")[0], True)]
        changes = renamed(name, name.split("/")[1], "1.flac", "2.mp3")
        assert curator.apply(name, changes, **more)["state"] == "applied"
    before_this_version(curator)
    for job, name in ((1, "Band/One"), (2, "Other/Two")):
        of = {"root": str(old), "had": True, "folder": name, "folders": [name]}
        done = curator.undo(job, name, copied=of, home_root=None, root=None)
        assert outcomes(done) == {"undone"}, done
        assert (new / "artist.jpg").exists() == (job == 1)
    assert snapshot(new) == {}


@pytest.mark.parametrize("old", [False, True], ids=["now", "copied before"])
def test_an_original_by_another_name_is_there(
    copied: tuple[Curator, dict[str, Any]], tmp_path: Path, old: bool
) -> None:
    """And one can't be the original of two."""
    curator, of = copied
    if old:
        before_this_version(curator)
    where = tmp_path / "old" / "Old"
    data = (where / "1.flac").read_bytes()
    (where / "1.flac").rename(where / "01 Song 1.flac")
    records = curator.store.records(1, "Old")[0]
    assert undoing.only_copy(records, of) == ""
    shutil.copyfile(tmp_path / "new" / "New" / "1.flac", tmp_path / "new" / "New" / "9.flac")
    twin = next(r for r in records if r["path_after"].endswith("1.flac"))
    twins = [*records, {**twin, "path_after": str(tmp_path / "new" / "New" / "9.flac")}]
    assert "this copy is the only one" in undoing.only_copy(twins, of)
    (where / "02.flac").write_bytes(data)
    assert undoing.only_copy(twins, of) == ""
    done = curator.undo(1, "Old", copied=of, home_root=None, root=None)
    assert outcomes(done) == {"undone"} and "stays" not in done


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads anything")
def test_an_original_that_cant_be_read_is_said_to_be_that(
    copied: tuple[Curator, dict[str, Any]], tmp_path: Path
) -> None:
    curator, of = copied
    (tmp_path / "old" / "Old" / "1.flac").chmod(0)
    said = (
        "the original of 1.flac couldn’t be compared with it (Permission denied). The copy stays."
    )
    assert undoing.only_copy(curator.store.records(1, "Old")[0], of) == said
    assert curator.undo(1, "Old", copied=of, home_root=None, root=None)["stays"] == said


def test_the_originals_of_many_copies_are_each_read_once(
    copied: tuple[Curator, dict[str, Any]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Loose tracks by the hundred: every pair was compared."""
    curator, of = copied
    before_this_version(curator)
    [one] = [r for r in curator.store.records(1, "Old")[0] if r["path_after"].endswith("2.mp3")]
    records = []
    for n in range(60):
        for folder in ("old/Old", "new/New"):
            shutil.copyfile(tmp_path / folder / "2.mp3", tmp_path / folder / f"x{n}.mp3")
        records.append({**one, "path_after": str(tmp_path / "new" / "New" / f"x{n}.mp3")})
    asked: list[Path] = []
    real = undoing._quickly

    def quickly(path: Path) -> tuple[Any, ...]:
        asked.append(path)
        return real(path)

    monkeypatch.setattr(undoing, "_quickly", quickly)
    assert undoing.only_copy(records, of) == ""
    assert len(asked) <= 60 + 62


def test_half_a_copy_from_before_stays_where_its_original_went(tmp_path: Path) -> None:
    """The service stopped half way through a copy with release candidate 31, and the originals
    were cleared before it started again."""
    curator = Curator(tmp_path, "old", "new")
    album(tmp_path / "old")
    more = {"target": str(tmp_path / "new"), "mode": "copy", "lands": True}
    changes = renamed("Old", "New", "1.flac", "2.mp3")
    assert curator.apply("Old", changes, **more)["state"] == "applied"
    before_this_version(curator)
    whole = snapshot(tmp_path / "new")
    (tmp_path / "old" / "Old" / "1.flac").unlink()
    records, images = curator.store.records(1, "Old")
    done = curator.apply("Old", changes, begun=records, images=images, **more)
    assert done["state"] == "refused" and "stays: its original isn’t in" in done["reason"]
    assert snapshot(tmp_path / "new") == whole


def test_a_copy_deleted_by_hand_counts_as_gone(copied: tuple[Curator, dict[str, Any]]) -> None:
    curator, of = copied
    shutil.rmtree(Path(of["root"]).with_name("new") / "New")
    shutil.rmtree(Path(of["root"]) / "Old")
    (Path(of["root"]).with_name("new") / "other.txt").write_text("something")
    of["had"] = False
    done = curator.undo(1, "Old", copied=of, home_root=None, root=None)
    assert done["missing"] and outcomes(done) == {"undone"}
    assert not curator.store.can(1, "Old")


# ── A fault of the disk ──────────────────────────────────────────────────────────


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes anywhere")
def test_an_undo_that_met_a_fault_is_done_the_next_time(curator: Curator) -> None:
    root = curator.root
    album(root)
    before = snapshot(root)
    curator.apply(
        "Old",
        [
            titled("1.flac", "Song 1", "Other 1", ("Old/1.flac", "New/01.flac")),
            titled("2.mp3", "Song 2", "Other 2", ("Old/2.mp3", "New/02.mp3")),
        ],
    )
    (root / "New" / "02.mp3").chmod(0o444)
    done = curator.undo(1, "Old")
    said = {(r["outcome"], r["note"]) for r in done["results"] if r["note"]}
    assert said == {("again", "the curator may not write there")}
    assert (root / "Old" / "1.flac").is_file() and (root / "New" / "02.mp3").is_file()
    # It says so where it is offered, and is taken up where it was left.
    _when, tried = curator.store.about(1, "Old")
    assert tried is not None and tried["why"] == "the curator may not write there"
    curator.store.prune()
    (root / "New" / "02.mp3").chmod(0o644)
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    assert snapshot(root) == before and not (root / "New").exists()
    curator.store.prune()
    assert curator.conn.execute("SELECT COUNT(*) FROM undo").fetchone() == (0,)


def test_files_whose_librarys_folder_isnt_there_arent_given_up(
    curator: Curator, tmp_path: Path
) -> None:
    root = curator.root
    album(root)
    before = snapshot(root)
    curator.apply("Old", [titled("1.flac", "Song 1", "Other")])
    root.rename(tmp_path / "away")
    root.mkdir()
    done = curator.undo(1, "Old")
    assert done["stays"].startswith("the library’s folder is empty.") and not done["results"]
    # One that goes in the middle of it is told apart file by file.
    records, images = curator.store.records(1, "Old")
    roots = undoing.Roots([(str(root), True)])
    results = applying.undo_records(records, images, roots=roots)
    assert {(r["outcome"], r["note"]) for r in results} == {
        ("again", "the library’s folder is empty")
    }
    root.rmdir()
    (tmp_path / "away").rename(root)
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    assert snapshot(root) == before


def test_a_file_deleted_or_changed_is_given_up(curator: Curator) -> None:
    album(curator.root)
    curator.apply("Old", [titled("1.flac", "Song 1", "Other"), titled("2.mp3", "Song 2", "Other")])
    (curator.root / "Old" / "1.flac").unlink()
    song(curator.root / "Old" / "2.mp3", "Someone else's")
    done = curator.undo(1, "Old")
    assert sorted((r["outcome"], r["note"]) for r in done["results"]) == [
        (
            "left",
            "1.flac is gone, so its tags couldn’t be put back: it was deleted or moved since.",
        ),
        ("left", "2.mp3 changed since it was written, so it was left as it is."),
    ]
    assert not curator.store.can(1, "Old")


def test_a_picture_kept_for_undo_that_is_missing_keeps_only_its_own_record(
    curator: Curator, tmp_path: Path
) -> None:
    album(curator.root)
    (curator.root / "Old" / "cover.png").write_bytes(png(40, 1))
    new = tmp_path / "chosen.png"
    new.write_bytes(png(40, 2))
    curator.apply(
        "Old",
        [titled("1.flac", "Song 1", "Other")],
        cover_path=str(new),
        by_hand=True,
        cover_file="cover.png",
    )
    kept = hashlib.sha256(png(40, 1)).hexdigest()
    held = (tmp_path / "images" / kept).read_bytes()
    (tmp_path / "images" / kept).unlink()
    done = curator.undo(1, "Old")
    assert {(r["outcome"], r["note"]) for r in done["results"]} == {
        ("undone", ""),
        ("again", "the picture kept of it for Undo isn’t there any more"),
    }
    assert MediaFile(str(curator.root / "Old" / "1.flac")).title == "Song 1"
    (tmp_path / "images" / kept).write_bytes(held)
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    assert (curator.root / "Old" / "cover.png").read_bytes() == png(40, 1)


# ── A stop ───────────────────────────────────────────────────────────────────────


def test_an_album_cut_off_and_cancelled_leaves_no_folder(tmp_path: Path) -> None:
    """The file that was being copied as the service went has no record yet, and kept the
    folder made for it."""
    curator = Curator(tmp_path, "old", "new")
    album(tmp_path / "old")
    more = {"target": str(tmp_path / "new"), "mode": "copy", "lands": True}
    done = curator.apply("Old", renamed("Old", "Band/New", "1.flac", "2.mp3"), **more)
    assert done["state"] == "applied", done
    (tmp_path / "new" / "Band" / "New" / ".3.curator-new.mp3").write_bytes(b"half")
    records, images = curator.store.records(1, "Old")
    given = {"records": records, "images": images, "root": str(tmp_path / "old"), "cut_off": True}
    out = applying.undo_album("Old", {**given, "read": ["Old"]}, curator)  # type: ignore[arg-type]
    assert outcomes(out) == {"undone"} and not any(r.get("stays") for r in out["results"])
    assert not list((tmp_path / "new").iterdir())
    assert len(list((tmp_path / "old").rglob("*.*"))) == 2


def test_the_last_album_moved_out_and_cut_off_goes_whole(tmp_path: Path) -> None:
    """Every file was in the library and the folder it came from empty, as the service stopped
    before it was told: put back first, and moved once more."""
    curator = Curator(tmp_path, "old", "new")
    album(tmp_path / "old")
    changes = renamed("Old", "Band/New", "1.flac", "2.mp3")
    more = {"target": str(tmp_path / "new"), "mode": "move", "had": False}
    assert curator.apply("Old", changes, **more)["state"] == "applied"
    whole = snapshot(tmp_path / "new")
    assert not list((tmp_path / "old").iterdir())
    records, images = curator.store.records(1, "Old")
    curator.job = 0
    done = curator.apply("Old", changes, begun=records, images=images, **more)
    assert done["state"] == "applied", done
    assert snapshot(tmp_path / "new") == whole and not list((tmp_path / "old").iterdir())


def test_the_last_album_back_out_of_a_library_is_no_missing_disk(tmp_path: Path) -> None:
    """Moved in from a folder, and back; the service stopped before it was told."""
    curator = Curator(tmp_path, "old", "new")
    album(tmp_path / "old")
    before = snapshot(tmp_path / "old")
    more = {"target": str(tmp_path / "new"), "mode": "move", "had": False}
    done = curator.apply("Old", renamed("Old", "Band/New", "1.flac", "2.mp3"), **more)
    assert done["state"] == "applied", done
    records, images = curator.store.records(1, "Old")
    given = {
        "records": records,
        "images": images,
        "root": str(tmp_path / "old"),
        "home_root": str(tmp_path / "old"),
        "roots": [(str(tmp_path / "old"), False), (str(tmp_path / "new"), True)],
    }
    for _ in range(2):
        out = applying.undo_album("Old", given, curator)  # type: ignore[arg-type]
        assert "stays" not in out and outcomes(out) == {"undone"}, out
        assert snapshot(tmp_path / "old") == before and not list((tmp_path / "new").iterdir())


def test_what_is_back_already_is_known_again(curator: Curator, tmp_path: Path) -> None:
    """A cover replaced, names that follow each other and a folder left: a stop after the last
    of it, before the service was told, and it is all done once more."""
    root = curator.root
    album(root, names=("a.mp3", "b.flac", "c.mp3"))
    (root / "Old" / "cover.png").write_bytes(png(40, 1))
    before = snapshot(root)
    chosen = tmp_path / "chosen.png"
    chosen.write_bytes(png(40, 2))
    changes = [
        titled("a.mp3", "Song 1", "Other", ("Old/a.mp3", "Old/z.mp3")),
        titled("b.flac", "Song 2", "Song 2", ("Old/b.flac", "Old/a.mp3")),
        titled("c.mp3", "Song 3", "Song 3"),
    ]
    curator.apply("Old", changes, cover_path=str(chosen), by_hand=True, cover_file="cover.png")
    for first in (True, False):
        records, images = curator.store.records(1, "Old")
        given = {"records": records, "images": images, "roots": [(str(root), True)]}
        done = applying.undo_album("Old", given, curator)  # type: ignore[arg-type]
        assert outcomes(done) == {"undone"}, (first, done)
        assert snapshot(root) == before


@pytest.mark.parametrize("tags", [False, True], ids=["names", "tags too"])
def test_a_move_between_two_disks_cut_off_is_finished(
    curator: Curator, monkeypatch: pytest.MonkeyPatch, tags: bool
) -> None:
    """Copied to its old place, and the new one not gone yet."""
    root = curator.root
    album(root)
    before = snapshot(root)
    to = "Other" if tags else "Song 1"
    changes = [
        titled("1.flac", "Song 1", to, ("Old/1.flac", "New/1.flac")),
        titled("2.mp3", "Song 2", "Song 2", ("Old/2.mp3", "New/2.mp3")),
    ]
    curator.apply("Old", changes)

    def two_disks(_source: Any, _target: Any) -> None:
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    off: list[Path] = []
    real = Path.unlink

    def cut(path: Path, missing_ok: bool = False) -> None:
        if path == root / "New" / "1.flac" or off:
            off.append(path)  # nothing is removed after it, nor put right
            raise Stop
        real(path, missing_ok)

    monkeypatch.setattr(os, "rename", two_disks)
    monkeypatch.setattr(Path, "unlink", cut)
    with pytest.raises(Stop):
        curator.undo(1, "Old")
    monkeypatch.setattr(Path, "unlink", real)
    assert (root / "New" / "1.flac").is_file() and (root / "Old" / "1.flac").is_file()
    done = curator.undo(1, "Old")
    assert outcomes(done) == {"undone"} and "stays" not in done
    assert snapshot(root) == before and not (root / "New").exists()


def test_another_copy_of_the_same_files_is_another_album(curator: Curator) -> None:
    """The same, byte for byte, in the old folder: none of them is taken for the other."""
    root = curator.root
    album(root)
    before = snapshot(root)
    curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))
    album(root)
    now = snapshot(root)
    assert len(set(now.values())) == len(before)
    assert "holds another album now" in curator.undo(1, "Old")["stays"]
    # Nor by a file alone, were it to come in that very moment.
    records, images = curator.store.records(1, "Old")
    results = applying.undo_records(records, images)
    assert {r["outcome"] for r in results} == {"again", "undone"}
    assert snapshot(root) == now


def test_a_later_change_of_names_or_folder_stays_without_an_earlier_one(curator: Curator) -> None:
    """The album renamed, then its files alone: those names in its own folder. Its files, and
    then its folder: that folder, with the names they had in it."""
    root = curator.root
    for name in ("A", "B"):
        album(root, name, ("1.flac", "2.mp3"))
    before = snapshot(root)
    paths = [("1.flac", "New/01.flac"), ("2.mp3", "New/02.mp3")]
    curator.apply("A", [titled(n, "", "", (f"A/{n}", to)) for n, to in paths])
    paths = [("01.flac", "New/One.flac"), ("02.mp3", "New/Two.mp3")]
    curator.apply("New", [titled(n, "", "", (f"New/{n}", to)) for n, to in paths])
    assert outcomes(curator.undo(1, "A")) == {"undone"}
    assert set(snapshot(root)) == {"A/One.flac", "A/Two.mp3", "B/1.flac", "B/2.mp3"}
    curator.apply("B", [titled(n, "", "", (f"B/{n}", f"B/0{n}")) for n in ("1.flac", "2.mp3")])
    curator.apply("B", renamed("B", "Else", "01.flac", "02.mp3"))
    assert outcomes(curator.undo(3, "B")) == {"undone"}
    assert set(snapshot(root)) == {"A/One.flac", "A/Two.mp3", "Else/01.flac", "Else/02.mp3"}
    for job, folder in ((2, "New"), (4, "B")):
        assert outcomes(curator.undo(job, folder)) == {"undone"}
    assert snapshot(root) == before


COVERS = ("1.flac", "2.mp3")


@pytest.mark.parametrize("rename", [False, True], ids=["tags", "names"])
def test_a_stop_anywhere_in_an_undo_under_later_changes(tmp_path: Path, rename: bool) -> None:
    """Whatever the service was told last: once more, and it is as if nothing had happened;
    and the later change can still be undone (decision 0107)."""

    def ran(stop_at: int) -> tuple[int, dict[str, str], dict[str, str], dict[str, str]]:
        base = tmp_path / f"{stop_at}"
        base.mkdir()
        curator = Curator(base)
        root = curator.root
        album(root, names=COVERS)
        first = snapshot(root)
        old, new = ("Old", "New") if rename else ("Old", "Old")
        changes = [
            titled(n, f"Song {i}", f"Other {i}", (f"Old/{n}", f"New/{n}") if rename else None)
            for i, n in enumerate(COVERS, 1)
        ]
        curator.apply("Old", changes)
        genre = [{"field": "genre", "from": None, "to": "Folk"}]
        curator.apply(new, [{"file": n, "tags": genre, "path": None} for n in COVERS])
        curator.calls.clear()
        curator.stop_at = stop_at
        if stop_at:
            with pytest.raises(Stop):
                curator.undo(1, "Old")
        curator.stop_at = 0
        done = curator.undo(1, "Old")
        assert outcomes(done) == {"undone"} and "stays" not in done, (stop_at, done)
        calls = len(curator.calls)
        under = snapshot(root)
        for n, name in enumerate(COVERS, 1):
            media = MediaFile(str(root / old / name))
            assert (media.title, media.genre) == (f"Song {n}", "Folk")
        assert outcomes(curator.undo(2, new)) == {"undone"}
        assert not curator.conn.execute("SELECT 1 FROM undo WHERE state = 'next'").fetchone()
        return calls, first, under, snapshot(root)

    calls, first, under, last = ran(0)
    assert last == first != under
    for stop_at in range(1, calls + 1):
        assert ran(stop_at)[1:] == (first, under, first), stop_at


def test_a_stop_anywhere_in_an_undo_under_a_rename(tmp_path: Path) -> None:
    """Tags and a cover written, the album renamed twice since: what the later ones say of its
    files holds after a stop too."""

    def ran(stop_at: int) -> int:
        base = tmp_path / f"{stop_at}"
        base.mkdir()
        curator = Curator(base)
        root = curator.root
        album(root)
        before = snapshot(root)
        chosen = base / "chosen.png"
        chosen.write_bytes(png(600, 1))
        as_they_are: list[dict[str, Any]] = [
            {"file": n, "tags": [], "path": None} for n in ("1.flac", "2.mp3")
        ]
        curator.apply("Old", as_they_are, cover_path=str(chosen), by_hand=True)
        curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))
        curator.apply("New", renamed("New", "Else", "1.flac", "2.mp3"))
        curator.calls.clear()
        curator.stop_at = stop_at
        for job, folder in ((2, "Old"), (1, "Old"), (3, "New")):
            try:
                done = curator.undo(job, folder, **({"home": "Else"} if job != 3 else {}))
            except Stop:
                curator.stop_at = 0
                done = curator.undo(job, folder, **({"home": "Else"} if job != 3 else {}))
            assert outcomes(done) == {"undone"} and "stays" not in done, (stop_at, job, done)
        assert snapshot(root) == before, stop_at
        assert [p.name for p in root.iterdir()] == ["Old"], stop_at
        return len(curator.calls)

    for stop_at in range(1, ran(0) + 1):
        ran(stop_at)


def test_a_stop_between_the_file_and_its_records(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file took its place, and nothing more was kept."""
    album(curator.root)
    before = snapshot(curator.root)
    curator.apply("Old", [titled("1.flac", "Song 1", "Other")])
    genre = [{"field": "genre", "from": None, "to": "Folk"}]
    curator.apply("Old", [{"file": "1.flac", "tags": genre, "path": None}])
    real = os.replace

    def cut(source: Any, target: Any) -> None:
        real(source, target)
        if str(target).endswith("1.flac"):
            raise Stop

    monkeypatch.setattr(os, "replace", cut)
    with pytest.raises(Stop):
        curator.undo(1, "Old")
    monkeypatch.setattr(os, "replace", real)
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    media = MediaFile(str(curator.root / "Old" / "1.flac"))
    assert (media.title, media.genre) == ("Song 1", "Folk")
    assert outcomes(curator.undo(2, "Old")) == {"undone"}
    assert snapshot(curator.root) == before


# ── Why a file didn't go back ────────────────────────────────────────────────────


def move(before: Path, after: Path, state: str = "written") -> dict[str, Any]:
    return {
        "id": 1,
        "action": "move",
        "path_before": str(before),
        "path_after": str(after),
        "detail": {},
        "state": state,
    }


def test_only_a_name_that_is_taken_is_said_to_be(tmp_path: Path) -> None:
    here, there = tmp_path / "a.txt", tmp_path / "b.txt"
    roots = undoing.Roots([(str(tmp_path), True)])

    def back(record: dict[str, Any]) -> tuple[str, str]:
        [result] = applying.undo_records([record], {}, roots=roots)
        return result["outcome"], result["note"]

    here.write_text("one")
    assert back(move(here, there)) == ("undone", "")  # where it belongs
    assert back(move(here, here)) == ("undone", "")
    there.write_text("another's")
    # A move never goes onto another file: this one didn't begin.
    assert back(move(here, there, "kept")) == ("undone", "")
    assert (here.read_text(), there.read_text()) == ("one", "another's")
    # It stays as it is, and Undo is offered again once the name is free.
    assert back(move(here, there)) == ("again", "another file has its old name")
    here.unlink()
    there.unlink()
    tmp_path.joinpath("else.txt").write_text("the folder is there")
    assert back(move(here, there)) == (
        "left",
        "b.txt is gone: it was deleted or moved since.",
    )


# ── Another album in the way ─────────────────────────────────────────────────────


@pytest.mark.parametrize("old", [False, True], ids=["now", "renamed before"])
def test_nothing_goes_into_another_albums_folder(curator: Curator, old: bool) -> None:
    root = curator.root
    album(root)
    curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))
    song(root / "Old" / "01.mp3", "Else", album="Ebb", artist="Cove")
    now = snapshot(root)
    more = {"stayed": None} if old else {}
    done = curator.undo(1, "Old", **more)
    assert done["stays"] == (
        "its old folder, Old, holds another album now: “Ebb” by Cove. Nothing was put back. "
        "Once that album is somewhere else, Undo works again."
    )
    assert snapshot(root) == now and curator.store.can(1, "Old")
    shutil.rmtree(root / "Old")
    assert outcomes(curator.undo(1, "Old", **more)) == {"undone"}
    assert set(snapshot(root)) == {"Old/1.flac", "Old/2.mp3"}


def test_what_stayed_in_the_old_folder_isnt_in_the_way(curator: Curator) -> None:
    """A file on no track of the album stays where it is (decision 0072)."""
    root = curator.root
    album(root)
    song(root / "Old" / "memo.mp3", "Memo", album="Something else")
    before = snapshot(root)
    done = curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))
    assert done["stayed"] == ["memo.mp3"]
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    assert snapshot(root) == before


# ── Folders ──────────────────────────────────────────────────────────────────────


def test_an_old_folder_has_its_rights_again(curator: Curator) -> None:
    root = curator.root
    album(root, "Band/Old")
    (root / "Band" / "Old").chmod(0o750)
    (root / "Band").chmod(0o711)
    curator.apply("Band/Old", renamed("Band/Old", "Else/New", "1.flac", "2.mp3"))
    assert not (root / "Band").exists()
    assert outcomes(curator.undo(1, "Band/Old")) == {"undone"}
    assert (root / "Band").stat().st_mode & 0o7777 == 0o711
    assert (root / "Band" / "Old").stat().st_mode & 0o7777 == 0o750


@pytest.mark.parametrize("order", [("A", "B"), ("B", "A")])
def test_a_folder_made_for_several_albums_goes_with_the_last(
    curator: Curator, order: tuple[str, str]
) -> None:
    root = curator.root
    for name in ("A", "B"):
        album(root, name)
    before = snapshot(root)
    curator.apply("A", renamed("A", "Band/A", "1.flac", "2.mp3"))
    job, curator.job = curator.job, 0
    curator.apply("B", renamed("B", "Band/B", "1.flac", "2.mp3"))
    assert curator.job == job  # albums of one run
    for folder in order:
        assert outcomes(curator.undo(1, folder)) == {"undone"}
    assert snapshot(root) == before
    assert sorted(p.name for p in root.iterdir()) == ["A", "B"]


# ── What changes nothing ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("whole", [False, True], ids=["in the files", "copies"])
def test_a_write_that_changes_nothing_notes_nothing(
    curator: Curator, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, whole: bool
) -> None:
    album(curator.root)
    chosen = tmp_path / "chosen.png"
    chosen.write_bytes(png(600, 2))
    as_they_are: list[dict[str, Any]] = [
        {"file": n, "tags": [], "path": None} for n in ("1.flac", "2.mp3")
    ]
    if whole:
        monkeypatch.setattr(in_place, "worked_out", lambda *_: None)
    more = {"cover_path": str(chosen), "by_hand": True}
    curator.apply("Old", as_they_are, **more)
    before = snapshot(curator.root)
    inodes = {p: p.stat().st_ino for p in (curator.root / "Old").iterdir()}
    done = curator.apply("Old", as_they_are, **more)
    assert (done["state"], done["written"]) == ("applied", 0)
    assert snapshot(curator.root) == before
    assert {p: p.stat().st_ino for p in inodes} == inodes
    assert not curator.store.can(2, "Old")
    # What such a write renames, it renames.
    done = curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"), **more)
    assert (done["written"], done["renamed"]) == (0, 2)
    assert outcomes(curator.undo(3, "Old")) == {"undone"}
    assert snapshot(curator.root) == before


def test_a_note_of_nothing_kept_before_doesnt_block_an_undo(curator: Curator) -> None:
    """Release candidate 31 kept one when the cover an album had was chosen once more."""
    album(curator.root, names=("1.flac",))
    before = snapshot(curator.root)
    curator.apply("Old", [titled("1.flac", "Song 1", "Other")])
    path = curator.root / "Old" / "1.flac"
    made = in_place.worked_out(path, lambda _copy: None)
    assert made is not None and made.nothing
    packed, pieces = writing.pack(made.head, made.tail, [], False)
    curator.job = 2
    record = {
        "job": 2,
        "library": 1,
        "folder": "Old",
        "action": "tags",
        "path_before": str(path),
        "detail": {**made.detail(), "to": str(path), "cuts": packed.cuts},
        "head": packed.head,
        "tail": packed.tail,
        "pages": packed.pages,
        "uses": sorted(pieces),
        "images": pieces,
    }
    number = curator.store.keep(record)
    curator.store.written({"id": number, "path_after": str(path), "detail": {}})
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    assert outcomes(curator.undo(2, "Old")) == {"undone"}
    assert snapshot(curator.root) == before


# ── The pictures kept ────────────────────────────────────────────────────────────


def test_a_tidying_never_deletes_a_picture_kept_meanwhile(
    curator: Curator, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """New ones, and an old one that no record used until then."""
    store = curator.store
    data = [b"%d" % n * 2000 for n in range(6)]
    names = [hashlib.sha256(d).hexdigest() for d in data]

    def keep(n: int) -> int:
        record = {"job": 1, "library": 1, "folder": "Old", "action": "cover"}
        return store.keep({**record, "uses": [names[n]], "images": {names[n]: data[n]}})

    for n in (0, 1, 2):
        keep(n)
    curator.conn.execute("DELETE FROM undo WHERE images LIKE ? OR images LIKE ?", names_in(names))
    read, carry_on = threading.Event(), threading.Event()
    real = store._unused_images

    def between() -> None:
        # The records are read before the pictures are looked at one by one.
        monkeypatch.setattr(store, "_guard", Waits(store._guard, read, carry_on))
        real()

    monkeypatch.setattr(store, "_unused_images", between)
    tidying = threading.Thread(target=store.prune)
    tidying.start()
    assert read.wait(10)
    store._guard = store._guard.real  # type: ignore[attr-defined]
    for n in (1, 3, 4):  # one there already, unused; and two new ones
        keep(n)
    carry_on.set()
    tidying.join(10)
    assert {p.name for p in (tmp_path / "images").iterdir()} == {names[n] for n in (0, 1, 3, 4)}
    curator.conn.execute("DELETE FROM undo")
    monkeypatch.setattr(store, "_unused_images", real)
    store.prune()
    assert not list((tmp_path / "images").iterdir())


def names_in(names: list[str]) -> tuple[str, str]:
    return f"%{names[1]}%", f"%{names[2]}%"


class Waits:
    """A lock that waits the first time it is asked for, as the pictures' turn comes."""

    def __init__(self, real: Any, read: threading.Event, carry_on: threading.Event) -> None:
        self.real, self.read, self.carry_on = real, read, carry_on

    def __enter__(self) -> None:
        if not self.read.is_set():
            self.read.set()
            self.carry_on.wait(10)
        self.real.acquire()

    def __exit__(self, *_: object) -> None:
        self.real.release()


# ── Whose writes are whose ───────────────────────────────────────────────────────


def trail(curator: Curator) -> Trail:
    return Trail(curator.conn, curator.roots, lambda j, f: curator.results.get((j, f)))


def test_an_album_in_a_folder_used_before_has_its_own_changes_only(curator: Curator) -> None:
    root = curator.root
    album(root)
    curator.apply("Old", [titled("1.flac", "Song 1", "Other")])
    curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))
    album(root)  # another copy of it, from a backup
    assert [w.job for w in trail(curator).written(1, ["New"])] == [2, 1]
    assert trail(curator).written(1, ["Old"]) == []
    curator.apply("Old", [titled("2.mp3", "Song 2", "Third")])
    assert [w.job for w in trail(curator).written(1, ["Old"])] == [3]
    assert [w.job for w in trail(curator).written(1, ["New"])] == [2, 1]
    # And what was written there later isn't in the way of the first's Undo.
    assert [w.job for w in trail(curator).after(1, "Old").writes] == [2]


def test_both_albums_of_a_folder_taken_apart_have_their_changes(curator: Curator) -> None:
    root = curator.root
    album(root, names=("a1.flac", "a2.flac", "b1.mp3"))
    changes = [
        *renamed("Old", "Band/A", "a1.flac", "a2.flac"),
        *renamed("Old", "Band/B", "b1.mp3"),
    ]
    parts = [{"files": ["a1.flac", "a2.flac"]}, {"files": ["b1.mp3"]}]
    curator.apply("Old", changes, parts=[{"release": "r", **p} for p in parts])
    curator.apply("Band/B", [titled("b1.mp3", "Song 3", "Other")])
    found = trail(curator)
    assert [w.job for w in found.written(1, ["Band/A"])] == [1]
    assert [w.job for w in found.written(1, ["Band/B"])] == [2, 1]
    after = found.after(1, "Old")
    assert [(w.job, w.folder) for w in after.writes] == [(2, "Band/B")]
    assert after.homes == {(1, "Band/A"), (1, "Band/B")}


def test_what_was_written_to_the_albums_other_files_is_later_too(curator: Curator) -> None:
    root = curator.root
    album(root)
    curator.apply("Old", [titled("1.flac", "Song 1", "Other")])
    curator.apply("Old", [titled("2.mp3", "Song 2", "Other")])  # nothing of it before
    curator.apply("Old", renamed("Old", "New", "1.flac"))
    found = trail(curator)
    assert [w.job for w in found.after(2, "Old").writes] == [3]
    assert [w.job for w in found.after(1, "Old").writes] == [2, 3]


def test_a_track_in_another_albums_folder_is_known_by_its_path(curator: Curator) -> None:
    root = curator.root
    album(root, "Mine", ("1.flac",))
    album(root, "Guest", ("1 own.mp3", "2 mine.mp3"))
    stray = titled("2 mine.mp3", "Song 2", "Other")
    curator.apply("Mine", [titled("1.flac", "Song 1", "Other"), {**stray, "folder": "Guest"}])
    curator.apply("Guest", [titled("2 mine.mp3", "Other", "Third")])
    found = trail(curator)
    assert [(w.job, w.own) for w in found.after(1, "Mine").writes] == [(2, False)]
    assert [w.job for w in found.written(1, ["Guest"])] == [2, 1]
    assert [w.job for w in found.written(1, ["Mine"])] == [1]


def test_names_that_follow_each_other_in_one_write_are_told_apart(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One file gets the name another of the album had. What is written into the files where
    they are is kept before any gets its name, what is written whole as its turn comes."""
    root = curator.root
    album(root, names=("a.mp3", "b.flac"))
    before = snapshot(root)
    real = in_place.worked_out

    def worked_out(path: Path, *args: Any) -> in_place.Change | None:
        return None if path.name == "a.mp3" else real(path, *args)

    monkeypatch.setattr(in_place, "worked_out", worked_out)
    changes = [
        titled("a.mp3", "Song 1", "Other 1", ("Old/a.mp3", "Old/z.mp3")),
        titled("b.flac", "Song 2", "Other 2", ("Old/b.flac", "Old/a.mp3")),
    ]
    curator.apply("Old", changes)
    first = [Path(r["path_before"]).name for r in curator.store.records(1, "Old")[0]]
    assert first == ["a.mp3", "b.flac"]  # the newest first: b.flac's was kept before
    monkeypatch.setattr(in_place, "worked_out", real)
    genre = [{"field": "genre", "from": None, "to": "Folk"}]
    curator.apply("Old", [{"file": "a.mp3", "tags": genre, "path": None}])
    found = trail(curator)
    assert [w.job for w in found.after(1, "Old").writes] == [2]
    assert set(found.after(1, "Old").files) == {str(root / "Old" / n) for n in ("a.mp3", "z.mp3")}
    assert [len(w.mine) for w in found.written(1, ["Old"])] == [1, 2]
    # From under the later change, and by itself.
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    media = MediaFile(str(root / "Old" / "b.flac"))
    assert (media.title, media.genre) == ("Song 2", "Folk")
    assert outcomes(curator.undo(2, "Old")) == {"undone"}
    assert snapshot(root) == before
    monkeypatch.setattr(in_place, "worked_out", worked_out)
    curator.apply("Old", changes)
    assert outcomes(curator.undo(3, "Old")) == {"undone"}
    assert snapshot(root) == before


def test_the_artists_files_go_with_the_last_copy(tmp_path: Path) -> None:
    curator = Curator(tmp_path, "old", "new")
    old, new = tmp_path / "old", tmp_path / "new"
    for name in ("Ebb", "Tide"):
        album(old, f"Band/{name}")
    (old / "Band" / "artist.jpg").write_bytes(b"the band")
    for name in ("Ebb", "Tide"):
        curator.apply(
            f"Band/{name}",
            renamed(f"Band/{name}", f"The Band/{name}", "1.flac", "2.mp3"),
            target=str(new),
            mode="copy",
            of_the_artist=True,
            theirs=[("Band", True)],
        )
    of = {"root": str(old), "had": True}
    more: dict[str, Any] = {"home_root": None, "root": None}
    for job, name in ((1, "Ebb"), (2, "Tide")):
        assert (new / "The Band" / "artist.jpg").is_file()
        folder = f"Band/{name}"
        found = {**of, "folder": folder, "folders": [folder]}
        assert outcomes(curator.undo(job, folder, copied=found, **more)) == {"undone"}
        if job == 1:
            [mine] = trail(curator).written(2, ["The Band/Tide"])
            assert (mine.job, mine.folder) == (2, "Band/Tide")
    assert list(new.iterdir()) == []


def test_a_cover_replaced_in_the_folder_a_rename_made(curator: Curator, tmp_path: Path) -> None:
    """A Rename saves the cover the files carry; another is chosen then, and the Rename undone."""
    root = curator.root
    album(root)
    for path in (root / "Old").iterdir():
        media = MediaFile(str(path))
        media.images = [Image(png(600, 1), type=ImageType.front)]
        media.save()
    before = snapshot(root)
    assert curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))["cover"] == "cover.png"
    chosen = tmp_path / "chosen.png"
    chosen.write_bytes(png(600, 2))
    given: list[dict[str, Any]] = [
        {"file": n, "tags": [], "path": None} for n in ("1.flac", "2.mp3")
    ]
    more = {"cover_path": str(chosen), "by_hand": True, "cover_file": "cover.png"}
    curator.apply("New", given, **more)
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    assert set(snapshot(root)) == {"Old/1.flac", "Old/2.mp3", "Old/cover.png"}
    assert outcomes(curator.undo(2, "New")) == {"undone"}
    assert snapshot(root) == before


def test_discs_put_into_one_folder_and_that_renamed(curator: Curator) -> None:
    root = curator.root
    for disc in (1, 2):
        album(root, f"Old/CD{disc}", ("1.flac", "2.mp3"))
    before = snapshot(root)
    changes = [
        titled(f"CD{d}/{n}", "", "", (f"Old/CD{d}/{n}", f"New/{d}-{n}"))
        for d in (1, 2)
        for n in ("1.flac", "2.mp3")
    ]
    assert curator.apply("Old", changes, pieces=["CD1", "CD2"])["state"] == "applied"
    names = ("1-1.flac", "1-2.mp3", "2-1.flac", "2-2.mp3")
    curator.apply("New", renamed("New", "Else", *names))
    assert outcomes(curator.undo(1, "Old", home="Else")) == {"undone"}
    assert set(snapshot(root)) == {f"Else/{n}" for n in names}
    assert outcomes(curator.undo(2, "New")) == {"undone"}
    assert snapshot(root) == before


def test_a_cover_written_to_discs_in_one_folder_goes_beside_them(
    curator: Curator, tmp_path: Path
) -> None:
    root = curator.root
    for disc in (1, 2):
        album(root, f"Old/CD{disc}", ("1.flac",))
    before = snapshot(root)
    changes = [
        titled(f"CD{d}/1.flac", "", "", (f"Old/CD{d}/1.flac", f"New/{d}.flac")) for d in (1, 2)
    ]
    curator.apply("Old", changes, pieces=["CD1", "CD2"])
    chosen = tmp_path / "chosen.png"
    chosen.write_bytes(png(600, 1))
    given: list[dict[str, Any]] = [{"file": f"{d}.flac", "tags": [], "path": None} for d in (1, 2)]
    curator.apply("New", given, cover_path=str(chosen), by_hand=True)
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    assert set(snapshot(root)) == {"Old/CD1/1.flac", "Old/CD2/1.flac", "Old/cover.png"}
    assert outcomes(curator.undo(2, "New")) == {"undone"}
    assert snapshot(root) == before and [p.name for p in root.iterdir()] == ["Old"]


def test_a_cover_made_moved_and_made_anew(curator: Curator, tmp_path: Path) -> None:
    """The first one undone, there is none to have been moved: nothing is missed then."""
    root = curator.root
    album(root)
    before = snapshot(root)
    as_they_are: list[dict[str, Any]] = [
        {"file": n, "tags": [], "path": None} for n in ("1.flac", "2.mp3")
    ]
    for n, folder in ((1, "Old"), (2, "New")):
        chosen = tmp_path / f"{n}.png"
        chosen.write_bytes(png(600, n))
        more = {"cover_path": str(chosen), "by_hand": True, "cover_file": "cover.png"}
        curator.apply(folder, as_they_are, **more)
        if n == 1:
            curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))
    assert outcomes(curator.undo(1, "Old", home="New")) == {"undone"}
    assert (root / "New" / "cover.png").read_bytes() == png(600, 2)
    assert outcomes(curator.undo(3, "New")) == {"undone"}
    assert outcomes(curator.undo(2, "Old")) == {"undone"}
    assert snapshot(root) == before


def test_a_cover_that_moved_on_with_the_album_goes_where_it_does(
    curator: Curator, tmp_path: Path
) -> None:
    """Written in the folder a first Rename made, taken on by a second: without the first, it
    was written in the album's own."""
    root = curator.root
    album(root)
    before = snapshot(root)
    chosen = tmp_path / "chosen.png"
    chosen.write_bytes(png(600, 1))
    as_they_are: list[dict[str, Any]] = [
        {"file": n, "tags": [], "path": None} for n in ("1.flac", "2.mp3")
    ]
    curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))
    curator.apply("New", as_they_are, cover_path=str(chosen), by_hand=True)
    curator.apply("New", renamed("New", "Else", "1.flac", "2.mp3"))
    assert outcomes(curator.undo(1, "Old", home="Else")) == {"undone"}
    assert outcomes(curator.undo(3, "New")) == {"undone"}
    assert set(snapshot(root)) == {"Old/1.flac", "Old/2.mp3", "Old/cover.png"}
    assert outcomes(curator.undo(2, "New")) == {"undone"}
    assert snapshot(root) == before and [p.name for p in root.iterdir()] == ["Old"]


def test_names_that_follow_each_other_go_back_under_a_later_change(curator: Curator) -> None:
    root = curator.root
    album(root, names=("a.mp3", "b.mp3", "c.mp3"))
    before = snapshot(root)
    paths = [("a.mp3", "z.mp3"), ("b.mp3", "a.mp3"), ("c.mp3", "b.mp3")]
    changes = [
        titled(n, f"Song {i}", f"Song {i}", (f"Old/{n}", f"Old/{to}"))
        for i, (n, to) in enumerate(paths, 1)
    ]
    assert curator.apply("Old", changes)["renamed"] == 3
    genre = [{"field": "genre", "from": None, "to": "Folk"}]
    names = ("a.mp3", "b.mp3", "z.mp3")
    curator.apply("Old", [{"file": n, "tags": genre, "path": None} for n in names])
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    for i, name in enumerate(("a.mp3", "b.mp3", "c.mp3"), 1):
        media = MediaFile(str(root / "Old" / name))
        assert (media.title, media.genre) == (f"Song {i}", "Folk")
    assert outcomes(curator.undo(2, "Old")) == {"undone"}
    assert snapshot(root) == before


def test_two_albums_that_had_one_folder_after_another(curator: Curator) -> None:
    """Their files of one name even: what was written to the one is never taken for the
    other's, whichever is undone first (the walks over release candidate 31's fixes)."""
    root = curator.root
    album(root, "A")
    album(root, "B")
    before = snapshot(root)
    names = ("1.flac", "2.mp3")
    curator.apply("A", [titled("1.flac", "Song 1", "Other")])  # 1
    curator.apply("A", renamed("A", "C", *names))  # 2
    curator.apply("B", renamed("B", "A", *names))  # 3
    curator.apply("A", renamed("A", "D", *names))  # 4: the other one
    assert [w.job for w in trail(curator).written(1, ["C"])] == [2, 1]
    assert [w.job for w in trail(curator).written(1, ["D"])] == [4, 3]
    assert outcomes(curator.undo(2, "A")) == {"undone"}
    assert [w.job for w in trail(curator).written(1, ["A"])] == [1]
    assert trail(curator).after(1, "A").writes == []
    assert outcomes(curator.undo(1, "A")) == {"undone"}
    # The other's folder of then is the first one's again; from under it, it goes to its own.
    assert "holds another album" in curator.undo(4, "A")["stays"]
    for job, folder in ((3, "B"), (4, "A")):
        assert outcomes(curator.undo(job, folder)) == {"undone"}
    assert snapshot(root) == before


def test_a_cover_taken_away_for_another_is_back_under_later_changes(
    curator: Curator, tmp_path: Path
) -> None:
    root = curator.root
    album(root)
    (root / "Old" / "cover.jpg").write_bytes(b"\xff\xd8\xff a picture of old")
    (root / "Old" / "cover.jpg").chmod(0o640)
    before = snapshot(root)
    chosen = tmp_path / "chosen.png"
    chosen.write_bytes(png(600, 1))
    given: list[dict[str, Any]] = [
        {"file": n, "tags": [], "path": None} for n in ("1.flac", "2.mp3")
    ]
    curator.apply("Old", given, cover_path=str(chosen), by_hand=True)
    assert sorted(p.name for p in (root / "Old").iterdir()) == ["1.flac", "2.mp3", "cover.png"]
    curator.apply("Old", [titled("1.flac", "Song 1", "Other")])
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    assert sorted(p.name for p in (root / "Old").iterdir()) == ["1.flac", "2.mp3", "cover.jpg"]
    assert (root / "Old" / "cover.jpg").stat().st_mode & 0o777 == 0o640
    assert MediaFile(str(root / "Old" / "1.flac")).title == "Other"
    assert outcomes(curator.undo(2, "Old")) == {"undone"}
    assert snapshot(root) == before


@pytest.mark.parametrize("cut", [False, True], ids=["whole", "cut off"])
def test_an_album_back_in_a_folder_by_a_later_change_stays_there(
    curator: Curator, tmp_path: Path, cut: bool
) -> None:
    """Out of its folder, back into it, and out again: the first undone, the last still holds,
    and a cover written meanwhile goes where the album does."""
    root = curator.root
    album(root)
    before = snapshot(root)
    chosen = tmp_path / "chosen.png"
    chosen.write_bytes(png(600, 1))
    names = ("1.flac", "2.mp3")
    given: list[dict[str, Any]] = [{"file": n, "tags": [], "path": None} for n in names]
    curator.apply("Old", renamed("Old", "New", *names))
    curator.apply("New", given, cover_path=str(chosen), by_hand=True)
    curator.apply("New", renamed("New", "Old", *names))
    curator.apply("Old", renamed("Old", "New", *names))
    whole = {f"New/{n}" for n in (*names, "cover.png")}
    for job, folder in ((1, "Old"), (3, "New"), (2, "New"), (4, "Old")):
        curator.calls.clear()
        curator.stop_at = 3 if cut else 0
        try:
            done = curator.undo(job, folder, **({"home": "New"} if job != 4 else {}))
        except Stop:
            curator.stop_at = 0
            done = curator.undo(job, folder, **({"home": "New"} if job != 4 else {}))
        curator.stop_at = 0
        assert outcomes(done) == {"undone"} and "stays" not in done, (job, done)
        there = whole if job in (1, 3) else whole - {"New/cover.png"} if job == 2 else set(before)
        assert set(snapshot(root)) == there, job
    assert snapshot(root) == before and [p.name for p in root.iterdir()] == ["Old"]


def test_a_stop_once_all_that_changed_later_is_done(curator: Curator) -> None:
    """What is left then has nothing later: the file done with isn't taken for one that someone
    else changed, and the later change is known to be of it."""
    root = curator.root
    for disc in ("CD1", "CD2"):
        album(root, f"Old/{disc}", ("1.flac",))
    before = snapshot(root)
    both = [titled("CD1/1.flac", "Song 1", "A"), titled("CD2/1.flac", "Song 1", "B")]
    curator.apply("Old", both, pieces=["CD1", "CD2"])
    curator.apply("Old/CD1", renamed("Old/CD1", "New", "1.flac"))
    curator.stop_at = 3
    curator.calls.clear()
    with pytest.raises(Stop):
        curator.undo(1, "Old")
    curator.stop_at = 0
    assert [w.job for w in trail(curator).after(1, "Old").writes] == [2]
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    titles = {MediaFile(str(p)).title for p in root.rglob("*.flac")}
    assert titles == {"Song 1"} and (root / "New" / "1.flac").is_file()
    assert outcomes(curator.undo(2, "Old/CD1")) == {"undone"}
    assert snapshot(root) == before


# ── After the review of the merged code ─────────────────────────────────────────────


def test_a_rename_that_failed_half_way_is_listed_for_the_album(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its files are in both folders, and what wasn't put back is offered where the message
    sends the user."""
    root = curator.root
    album(root)
    curator.apply("Old", [titled("1.flac", "Song 1", "A"), titled("2.mp3", "Song 2", "B")])
    real = os.rename

    def rename(one: Any, other: Any, **more: Any) -> None:
        if {Path(one).name, Path(other).name} == {"2.mp3"}:
            raise PermissionError(errno.EACCES, "Permission denied")
        if Path(one).parent.name == "New" and Path(other).parent.name == "Old":
            raise PermissionError(errno.EACCES, "Permission denied")
        real(one, other, **more)

    monkeypatch.setattr(os, "rename", rename)
    half = curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))
    monkeypatch.undo()
    curator.store.marked(half["results"])
    assert half["state"] == "failed" and half["part"], half
    curator.apply("Old", [titled("2.mp3", "B", "C")])
    assert [w.job for w in trail(curator).written(1, ["Old"])] == [3, 2, 1]
    assert [w.job for w in trail(curator).written(1, ["New"])] == [2, 1]
    assert [w.job for w in trail(curator).after(1, "Old").writes] == [2, 3]


def test_a_copy_is_no_later_change_of_its_original(
    copied: tuple[Curator, dict[str, Any]], tmp_path: Path
) -> None:
    """The original's own changes can be undone whatever becomes of the copy; what quarantine
    or Rename did to the original comes before."""
    curator, _of = copied
    old = tmp_path / "old"
    curator.root = old
    curator.apply("Old", [titled("1.flac", "Song 1", "A")])
    changes = [titled("1.flac", "A", "Other", ("Old/1.flac", "Two/1.flac"))]
    curator.apply("Old", changes, target=str(tmp_path / "new"), mode="copy", lands=True)
    assert trail(curator).after(2, "Old").writes == []
    curator.apply("Old", renamed("Old", "Named", "1.flac", "2.mp3"))
    assert [w.job for w in trail(curator).after(2, "Old").writes] == [4]
    assert trail(curator).after(3, "Old").writes == []


def test_what_came_later_of_a_large_folder_is_found_quickly(curator: Curator) -> None:
    """2,000 loose tracks sorted out to 500 folders, each written to twice since."""
    rows, n = [], 0

    def write(job: int, folder: str, before: str, after: str) -> None:
        nonlocal n
        n += 1
        rows.append((n, job, folder, f"{curator.root}/{before}", f"{curator.root}/{after}"))

    for i in range(2000):
        write(1, "Loose", f"Loose/{i}.mp3", f"Artist {i % 500}/{i}.mp3")
    for job in (2, 3):
        for a in range(500):
            for i in range(a, 2000, 500):
                write(job, f"Artist {a}", f"Artist {a}/{i}.mp3", f"Artist {a}/{i}.mp3")
    curator.conn.executemany(
        "INSERT INTO undo (id, job_id, library_id, folder, action, path_before, path_after, detail,"
        " images, state, created) VALUES (?, ?, 1, ?, 'tags', ?, ?, '{}', '[]', 'written', 'x')",
        rows,
    )
    others = [{"library": 1, "folder": f"Artist {a}"} for a in range(500)]
    loose = {"others": others, "home": {"library": 1, "folder": "Loose"}}
    curator.results[(1, "Loose")] = {"state": "applied", "to": "Loose", "loose": loose}
    began = time.monotonic()
    found = trail(curator).after(1, "Loose").writes
    assert time.monotonic() - began < 5  # 14 s for half as many, before
    assert [w.job for w in found] == [2] * 500 + [3] * 500
    assert len({w.folder for w in found}) == 500


RECORD: dict[str, Any] = {"job": 1, "library": 1, "folder": "Old", "action": "tags"}


def test_the_number_of_a_record_that_went_is_no_other_records(curator: Curator) -> None:
    """Clear and the tidying go by numbers they noted before."""
    store = curator.store
    numbers = [store.keep({**RECORD, "folder": str(n)}) for n in range(5)]
    curator.conn.execute("DELETE FROM undo WHERE id > ?", (numbers[2],))
    assert store.keep({**RECORD, "folder": "new"}) == numbers[-1] + 1


def test_clear_leaves_what_was_kept_since_it_was_pressed(curator: Curator) -> None:
    """Whole albums: one a job was at then, and has ended since, too."""
    store = curator.store
    for n in range(3):
        store.keep({**RECORD, "job": 1, "folder": "Before", "path_before": f"/{n}"})
    store.keep({**RECORD, "job": 2, "folder": "Begun", "path_before": "/a"})
    pressed = store.newest()
    store.keep({**RECORD, "job": 2, "folder": "Begun", "path_before": "/b"})
    store.keep({**RECORD, "job": 3, "folder": "After", "path_before": "/c"})
    store.clear(set(), pressed)
    rows = curator.conn.execute("SELECT folder, COUNT(*) FROM undo GROUP BY folder").fetchall()
    assert sorted(map(tuple, rows)) == [("After", 1), ("Begun", 2)]
    store.clear({3})
    rows = curator.conn.execute("SELECT DISTINCT folder FROM undo").fetchall()
    assert [r[0] for r in rows] == ["After"]


def test_clear_waits_for_a_tidying_and_no_job_loses_by_it(curator: Curator) -> None:
    """A job goes on writing, while what was undone is forgotten and Clear was pressed."""
    curator.conn.executemany(
        "INSERT INTO undo (id, job_id, library_id, folder, action, path_before, path_after, detail,"
        " images, state, created) VALUES (?, ?, 1, ?, 'tags', '/a', '/a', '{}', '[]', ?, 'x')",
        [
            (n, *((1, f"A{n}", "written") if n < 2000 else (2, f"B{n}", "undone")))
            for n in range(1, 6001)
        ],
    )
    store = curator.store
    tidying = threading.Thread(target=store.prune)
    clearing = threading.Thread(target=lambda: store.clear({9}, store.newest()))
    tidying.start()
    clearing.start()
    kept = []
    while clearing.is_alive():
        kept.append(store.keep({**RECORD, "job": 9, "folder": "New"}))
        time.sleep(0.002)
    tidying.join()
    rows = curator.conn.execute("SELECT id FROM undo ORDER BY id").fetchall()
    assert [r[0] for r in rows] == kept and kept


def renamed_to(folder: str, paths: list[str]) -> list[dict[str, Any]]:
    """Changes that give an album's files other names in the folder they are in."""
    return [
        {"file": Path(p).name, "tags": [], "path": {"from": p, "to": p.replace("Song", "No.")}}
        for p in paths
    ]


def listed(root: Path) -> list[dict[str, Any]]:
    """An album with a playlist, and the changes that rename it."""
    album(root)
    (root / "Old" / "all.m3u").write_text("1.flac\n2.mp3\n")
    return [
        {
            "file": name,
            "tags": [],
            "path": {"from": f"Old/{name}", "to": f"Band/Tide/0{n} Song {n}{Path(name).suffix}"},
        }
        for n, name in enumerate(("1.flac", "2.mp3"), 1)
    ]


def test_a_playlist_that_couldnt_be_put_back_is_at_the_next_try(
    curator: Curator, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its names are corrected where it went: it goes back only once it has its old ones."""
    changes = listed(curator.root)
    before = snapshot(curator.root)
    curator.apply("Old", changes)
    new = curator.root / "Band" / "Tide" / "all.m3u"
    assert new.read_text() == "01 Song 1.flac\n02 Song 2.mp3\n"
    real = writing.write_new

    def full(path: Path, *given: Any, **more: Any) -> None:
        if path.suffix == ".m3u":
            raise OSError(errno.ENOSPC, "No space left on device")
        real(path, *given, **more)

    monkeypatch.setattr(writing, "write_new", full)
    done = curator.undo(1, "Old")
    assert outcomes(done) == {"undone", AGAIN} and new.is_file()
    assert [r["note"] for r in done["results"] if r["note"]] == [
        "there is no room left on the disk"
    ]
    monkeypatch.setattr(writing, "write_new", real)
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    assert snapshot(curator.root) == before and not (curator.root / "Band").exists()


@pytest.mark.parametrize("what", ["cover", "playlist"])
def test_what_an_earlier_write_replaced_is_kept_for_the_later_one(
    curator: Curator, tmp_path: Path, what: str
) -> None:
    """Undone from under it, its record is gone, and with that what the user had: the tidying
    after each Undo deleted it."""
    root = curator.root
    changes = listed(root)
    (root / "Old" / "cover.png").write_bytes(b"the user's own")
    before = snapshot(root)
    if what == "cover":
        for n in (1, 2):
            (tmp_path / f"{n}.png").write_bytes(png(600, n))
            same = [{**c, "path": None} for c in changes]
            curator.apply(
                "Old", same, cover_path=str(tmp_path / f"{n}.png"), cover_file="cover.png"
            )
    else:
        curator.apply("Old", changes)
        curator.apply("Band/Tide", renamed_to("Band/Tide", [c["path"]["to"] for c in changes]))
    folder = "Old" if what == "cover" else "Band/Tide"
    assert outcomes(curator.undo(1, "Old")) == {"undone"}
    curator.store.prune()
    assert outcomes(curator.undo(2, folder)) == {"undone"}
    curator.store.prune()
    assert snapshot(root) == before


@pytest.mark.parametrize("what", ["cover", "made", "playlist"])
@pytest.mark.parametrize("order", [(1, 2), (2, 1)], ids=["older first", "newest first"])
def test_what_the_user_put_there_between_two_writes_is_kept(
    curator: Curator, tmp_path: Path, what: str, order: tuple[int, int]
) -> None:
    """The later write's record alone has it: the older one undone first put its own there, and
    the user's was nowhere."""
    root, mine = curator.root, b"#EXTM3U\n#the user's notes\n01 Song 1.flac\n02 Song 2.mp3\n"
    changes = listed(root)
    if what == "cover":
        (root / "Old" / "cover.png").write_bytes(b"the first")
    at = {1: "Old", 2: "Old"}
    if what == "playlist":
        curator.apply("Old", changes)
        at[2] = "Band/Tide"
        there = root / at[2] / "all.m3u"
        there.write_bytes(mine)
        paths = [c["path"]["to"] for c in changes]
        curator.apply("Band/Tide", renamed_to("Band/Tide", paths))
        assert b"notes" in there.read_bytes() and there.read_bytes() != mine
    else:
        there = root / "Old" / "cover.png"
        for n in (1, 2):
            (tmp_path / f"{n}.png").write_bytes(png(600, n))
            same = [{**c, "path": None} for c in changes]
            more = {"cover_path": str(tmp_path / f"{n}.png"), "cover_file": "cover.png"}
            curator.apply("Old", same, **more)
            if n == 1:
                there.write_bytes(mine)
    for job in order:
        done = curator.undo(job, at[job])
        curator.store.prune()
        kept = [p for p in root.rglob("*") if p.is_file() and b"the user's" in p.read_bytes()]
        assert kept or job == order[0] == 1
        if job == 1:
            name = there.name
            assert {r["note"] for r in done["results"]} - {""} == {
                f"{name} changed since it was saved, so it was left as it is."
            }
    assert kept[0].read_bytes() == mine


def test_a_folder_handed_on_leaves_the_later_write_its_date(curator: Curator) -> None:
    """Changes had the later Rename on the day of the one undone from under it."""
    album(curator.root, "Old/Tide", ("1.mp3",))
    curator.apply("Old/Tide", renamed("Old/Tide", "Band/Tide", "1.mp3"))
    curator.apply("Band/Tide", renamed("Band/Tide", "The Band/Tide", "1.mp3"))
    for job in (1, 2):
        curator.conn.execute(
            "UPDATE undo SET created = ? WHERE job_id = ?", (f"2026-12-{job}0", job)
        )
    assert outcomes(curator.undo(1, "Old/Tide")) == {"undone"}
    dates = "SELECT DISTINCT job_id, created FROM undo WHERE state = 'written'"
    assert [tuple(row) for row in curator.conn.execute(dates)] == [(2, "2026-12-20")]


# ── What lies in a folder that went as a whole ──────────────────────────────────────


class Told:
    """An album with a list in a folder beside its tracks, which goes along as a whole: the
    list is written by some jobs, the album renamed by others. What it is to be once only some
    of them stand is what these alone would have made of it."""

    def __init__(self, curator: Curator, steps: str) -> None:
        self.curator, self.at = curator, "Old"
        self.held = {0: b"as the user wrote it\n"}
        root = curator.root
        album(root)
        (root / "Old" / "Scans" / "Inside").mkdir(parents=True)
        (root / "Old" / "Scans" / "back.png").write_bytes(b"back")
        (root / "Old" / "Scans" / "Inside" / "all.m3u").write_bytes(self.held[0])
        self.before = snapshot(root)
        self.folders: dict[int, str] = {}  # what each rename called it
        self.named: dict[int, str] = {}  # the folder each job's records are under
        for step in steps:
            self.named[curator.job + 1] = self.at
            if step == "w":
                self._written()
            else:
                self._renamed(f"New {curator.job + 1}")
        self.open = set(range(1, curator.job + 1))

    def _written(self) -> None:
        curator = self.curator
        curator.job += 1
        path = curator.root / self.at / "Scans" / "Inside" / "all.m3u"
        base = {"job": curator.job, "library": 1, "root": str(curator.root), "mode": "inplace"}
        album_ = applying.Album(self.at, base, curator)  # type: ignore[arg-type]
        self.held[curator.job] = f"by job {curator.job}\n".encode()
        old, held = hashlib.sha256(path.read_bytes()).hexdigest(), path.read_bytes()
        record = album_.keep("file", path, path, {"replaced": old}, pieces={old: held})
        writing.write_new(path, self.held[curator.job], path, over=True)
        now = hashlib.sha256(self.held[curator.job]).hexdigest()
        album_.written(record, path, {"sha_after": now})
        result = {"state": "applied", "mode": "inplace", "to": self.at}
        curator.results[(curator.job, self.at)] = result

    def _renamed(self, to: str) -> None:
        done = self.curator.apply(self.at, renamed(self.at, to, "1.flac", "2.mp3"))
        assert done["state"] == "applied", done
        self.folders[self.curator.job] = self.at = to

    def undo(self, job: int, stop_at: int = 0) -> None:
        curator = self.curator
        self.open.discard(job)
        homes = [f for j, f in sorted(self.folders.items()) if j in self.open and j > job]
        folder = self.named[job]
        home = homes[-1] if homes else folder
        curator.calls.clear()
        curator.stop_at = stop_at
        try:
            done = curator.undo(job, folder, home=home)
        except Stop:
            curator.stop_at = 0
            if not curator.store.can(job, folder):
                self._handed(job, folder)
                return
            done = curator.undo(job, folder, home=home)
        curator.stop_at = 0
        assert outcomes(done) == {"undone"} and "stays" not in done, (job, done)
        self._handed(job, folder)

    def _handed(self, job: int, folder: str) -> None:
        """The later jobs' records are under the folder the album has without this one
        (apply._taken_out)."""
        curator, at = self.curator, folder
        for later in sorted(j for j in self.open if j > job):
            theirs = self.named[later]
            result = curator.results.pop((later, theirs))
            to = at if result["to"] == theirs else result["to"]
            curator.store.rehoused(later, theirs, at)
            curator.results[(later, at)] = {**result, "to": to}
            self.named[later], at = at, to

    def is_as_told(self) -> None:
        root = self.curator.root
        writes = [j for j in self.held if j in self.open]
        names = [f for j, f in sorted(self.folders.items()) if j in self.open]
        folder = names[-1] if names else "Old"
        listed = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        assert listed == {
            f"{folder}/{n}" for n in ("1.flac", "2.mp3", "Scans/back.png", "Scans/Inside/all.m3u")
        }, self.open
        held = (root / folder / "Scans" / "Inside" / "all.m3u").read_bytes()
        assert held == self.held[max(writes, default=0)], self.open
        assert [p.name for p in root.iterdir()] == [folder]


@pytest.mark.parametrize("steps", ["wr", "wrw", "rwr", "wrr"])
def test_what_is_in_a_folder_that_moved_is_undone_in_any_order(tmp_path: Path, steps: str) -> None:
    for n, order in enumerate(itertools.permutations(range(1, len(steps) + 1))):
        base = tmp_path / f"{n}"
        base.mkdir()
        told = Told(Curator(base), steps)
        told.is_as_told()
        for job in order:
            told.undo(job)
            told.is_as_told()
        assert snapshot(told.curator.root) == told.before, order
        told.curator.conn.close()


@pytest.mark.parametrize("steps", ["wr", "rwr"])
def test_a_stop_anywhere_as_a_file_in_a_moved_folder_is_undone(tmp_path: Path, steps: str) -> None:
    """Between any two calls to the service: once more, and it is as if there had been none."""
    for order in list(itertools.permutations(range(1, len(steps) + 1)))[::2]:
        stop_at, reached = 0, True
        while reached:
            stop_at, reached = stop_at + 1, False
            base = tmp_path / f"{''.join(map(str, order))}-{stop_at}"
            base.mkdir()
            told = Told(Curator(base), steps)
            for job in order:
                told.undo(job, stop_at)
                reached = reached or len(told.curator.calls) >= stop_at
                told.is_as_told()
            assert snapshot(told.curator.root) == told.before, (order, stop_at)
            told.curator.conn.close()


def test_what_isnt_there_to_be_undone_is_said(curator: Curator, tmp_path: Path) -> None:
    """Deleted since, or moved by hand: it can't be told, so it isn't taken for done in
    silence. What it had replaced is there again, where its folder is."""
    root = curator.root
    album(root)
    (root / "Old" / "cover.png").write_bytes(b"the user's own")
    before = snapshot(root)
    chosen = tmp_path / "chosen.png"
    chosen.write_bytes(png(600, 1))
    given: list[dict[str, Any]] = [
        {"file": n, "tags": [], "path": None} for n in ("1.flac", "2.mp3")
    ]
    more = {"cover_path": str(chosen), "by_hand": True}
    curator.apply("Old", given, cover_file="cover.png", **more)
    (root / "Old" / "cover.png").unlink()
    assert outcomes(curator.undo(1, "Old")) == {"undone"} and snapshot(root) == before
    (root / "Old" / "cover.png").unlink()
    for under in (False, True):
        first = curator.job + 1
        curator.apply("Old", given, **more)
        if under:
            curator.apply("Old", [titled("1.flac", "Song 1", "Other")])
        (root / "Old" / "cover.png").unlink()
        done = curator.undo(first, "Old")
        assert outcomes(done) == {"undone"}
        assert {r["note"] for r in done["results"]} == {
            "",
            "cover.png isn’t there any more: it was deleted or moved since.",
        }


@pytest.mark.parametrize("under", [False, True], ids=["alone", "under a later one"])
def test_a_list_whose_folder_went_is_no_success(tmp_path: Path, under: bool) -> None:
    """The user moved the folder it is in somewhere else."""
    told = Told(Curator(tmp_path), "wr" if under else "w")
    root, folder = told.curator.root, "New 2" if under else "Old"
    (root / folder / "Scans").rename(root / "elsewhere")
    done = told.curator.undo(1, "Old", home=folder)
    assert [(r["outcome"], r["note"].split(":")[0]) for r in done["results"]] == [
        ("left", "all.m3u is gone")
    ]
    assert (root / "elsewhere" / "Inside" / "all.m3u").read_bytes() == b"by job 1\n"


def test_a_folder_goes_back_into_the_one_that_is_there_again(tmp_path: Path) -> None:
    """The user made one of that name since: what the other holds goes in there, but for names
    that are taken, which are said."""
    told = Told(Curator(tmp_path), "r")
    root = told.curator.root
    inside = root / "Old" / "Scans" / "Inside"
    inside.mkdir(parents=True)
    (inside / "all.m3u").write_bytes(b"another")
    done = told.curator.undo(1, "Old")
    assert {r["note"] for r in done["results"] if r["outcome"] == "left"} == {
        "all.m3u couldn’t go back: another file has its old name."
    }
    assert (root / "Old" / "Scans" / "back.png").is_file()
    assert (inside / "all.m3u").read_bytes() == b"another"
    assert (root / "New 1" / "Scans" / "Inside" / "all.m3u").read_bytes() == told.held[0]


# ── Covers of both formats ──────────────────────────────────────────────────────────


class Covers:
    """An album renamed by some jobs, and given a cover.jpg or a cover.png by others, which
    takes away the one there. With only some of them standing, it is what these alone would
    have made of it."""

    def __init__(self, curator: Curator, had: str, steps: str) -> None:
        self.curator, self.steps, self.at = curator, steps, "Old"
        album(curator.root)
        self.had = {"jpg": None, "png": None} | ({had: b"the user's own"} if had else {})
        if had:
            (curator.root / "Old" / f"cover.{had}").write_bytes(b"the user's own")
            (curator.root / "Old" / f"cover.{had}").chmod(0o640)
        (curator.root / "Old").chmod(0o750)
        self.before = snapshot(curator.root)
        self.named: dict[int, str] = {}
        for step in steps:
            job = curator.job + 1
            self.named[job] = self.at
            if step == "r":
                done = curator.apply(self.at, renamed(self.at, f"New {job}", "1.flac", "2.mp3"))
                self.at = f"New {job}"
            else:
                given: list[dict[str, Any]] = [
                    {"file": n, "tags": [], "path": None} for n in ("1.flac", "2.mp3")
                ]
                path = curator.root.parent / f"{job}.{'jpg' if step == 'j' else 'png'}"
                path.write_bytes(self.given(job))
                more = {"cover_path": str(path), "by_hand": True}
                done = curator.apply(self.at, given, cover_file=None, **more)
            assert done["state"] == "applied", done
        self.open = set(self.named)

    def given(self, job: int) -> bytes:
        return picture(job) if self.steps[job - 1] == "j" else png(300, job)

    def undo(self, job: int, stop_at: int = 0) -> None:
        curator, folder = self.curator, self.named[job]
        self.open.discard(job)
        homes = [f"New {j}" for j in sorted(self.open) if j > job and self.steps[j - 1] == "r"]
        home = homes[-1] if homes else folder
        curator.calls.clear()
        curator.stop_at = stop_at
        try:
            done = curator.undo(job, folder, home=home)
        except Stop:
            curator.stop_at = 0
            done = None
            if curator.store.can(job, folder):
                done = curator.undo(job, folder, home=home)
        curator.stop_at = 0
        if done is not None:
            assert outcomes(done) == {"undone"} and "stays" not in done, (job, done)
            assert not any(r["note"] for r in done["results"]), (job, done)
        at = folder
        for later in sorted(j for j in self.open if j > job):
            theirs = self.named[later]
            result = curator.results.pop((later, theirs))
            to = at if result["to"] == theirs else result["to"]
            curator.store.rehoused(later, theirs, at)
            curator.results[(later, at)] = {**result, "to": to}
            self.named[later], at = at, to

    def is_as_told(self) -> None:
        there, folder = dict(self.had), "Old"
        for job in sorted(self.open):
            if self.steps[job - 1] == "r":
                folder = f"New {job}"
            else:
                there = {"jpg": None, "png": None}
                there["jpg" if self.steps[job - 1] == "j" else "png"] = self.given(job)
        root = self.curator.root
        assert [p.name for p in root.iterdir()] == [folder], self.open
        assert folder != "Old" or (root / folder).stat().st_mode & 0o777 == 0o750, self.open
        held = {p.suffix[1:]: p.read_bytes() for p in (root / folder).glob("cover.*")}
        assert held == {k: v for k, v in there.items() if v is not None}, self.open
        assert all(
            (p.stat().st_mode & 0o777) == 0o640
            for p in (root / folder).glob("cover.*")
            if p.read_bytes() == b"the user's own"
        )


BOTH_FORMATS: list[tuple[str, str]] = [
    *(("jpg", s) for s in ("rp", "pr", "pj", "prp", "rpr", "prr", "jrp")),
    *(("", s) for s in ("jp", "jpr")),
    *(("png", s) for s in ("jrj", "jjr")),
]


@pytest.mark.parametrize(("had", "steps"), BOTH_FORMATS)
def test_covers_of_both_formats_are_undone_in_any_order(
    tmp_path: Path, had: str, steps: str
) -> None:
    """The user's own was gone once a Rename under a cover of the other format was undone, or
    came back into the folder that the album had left."""
    for n, order in enumerate(itertools.permutations(range(1, len(steps) + 1))):
        (base := tmp_path / f"{n}").mkdir()
        told = Covers(Curator(base), had, steps)
        told.is_as_told()
        for job in order:
            told.undo(job)
            told.is_as_told()
            told.curator.store.prune()
        assert snapshot(told.curator.root) == told.before, order
        told.curator.conn.close()


def test_a_disc_s_cover_that_comes_back_leaves_the_other_s_as_it_is(
    curator: Curator, tmp_path: Path
) -> None:
    """Both discs were put into one folder since, where one of the two has a number."""
    root = curator.root
    for disc in ("CD1", "CD2"):
        song(root / "Old" / disc / f"{disc}.mp3")
        (root / "Old" / disc / "cover.jpg").write_bytes(disc.encode())
    before = snapshot(root)
    (tmp_path / "chosen.png").write_bytes(png(300, 1))
    given: list[dict[str, Any]] = [{"file": "CD1.mp3", "tags": [], "path": None}]
    more: dict[str, Any] = {"cover_path": str(tmp_path / "chosen.png"), "by_hand": True}
    curator.apply("Old/CD1", given, cover_file="cover.jpg", **more)
    changes: list[dict[str, Any]] = [
        {"file": f, "tags": [], "path": {"from": f"Old/{f}", "to": f"New/{f[4:]}"}}
        for f in ("CD1/CD1.mp3", "CD2/CD2.mp3")
    ]
    assert curator.apply("Old", changes, pieces=["CD1", "CD2"])["state"] == "applied"
    assert outcomes(curator.undo(1, "Old/CD1", home="New")) == {"undone"}
    there = {p.name: p.read_bytes() for p in (root / "New").glob("cover*")}
    assert there.keys() == {"cover.jpg", "cover (2).jpg"}
    assert set(there.values()) == {b"CD1", b"CD2"}
    assert outcomes(curator.undo(2, "Old")) == {"undone"}
    assert snapshot(root) == before


@pytest.mark.parametrize(("had", "steps"), [("jpg", "rp"), ("jpg", "prr")])
def test_a_stop_anywhere_as_a_cover_comes_back(tmp_path: Path, had: str, steps: str) -> None:
    for order in list(itertools.permutations(range(1, len(steps) + 1)))[1::3]:
        stop_at, reached = 0, True
        while reached:
            stop_at, reached = stop_at + 1, False
            (base := tmp_path / f"{''.join(map(str, order))}-{stop_at}").mkdir()
            told = Covers(Curator(base), had, steps)
            for job in order:
                told.undo(job, stop_at)
                reached = reached or len(told.curator.calls) >= stop_at
                told.is_as_told()
            assert snapshot(told.curator.root) == told.before, (order, stop_at)
            told.curator.conn.close()


# ── Read while it is written ────────────────────────────────────────────────────────


def test_changes_are_read_as_they_are_at_one_moment(curator: Curator) -> None:
    """Asked for while a Rename is on the album, a record got its new path between two of the
    questions: the answer never came, one processor busy until the curator started again."""
    album(curator.root)
    curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))
    reads = trail(curator)
    real, told = reads._write, list[int]()

    def write(job: int, folder: str) -> Any:
        if not told:
            told.append(job)
            # As the service does it, on a thread of its own.
            change = "UPDATE undo SET path_after = path_after || '.new' WHERE action = 'move'"
            one = threading.Thread(target=lambda: curator.conn.execute(change))
            one.start()
            one.join()
        return real(job, folder)

    reads._write = write  # type: ignore[method-assign]
    [found] = reads.written(1, ["New"])
    assert told and {r.last[-4:] for r in found.rows if r.carries} == {"flac", ".mp3"}
    assert not curator.conn.in_transaction


def test_a_record_that_is_of_nothing_there_ends_the_search(curator: Curator) -> None:
    """Whatever the records say, each is followed once."""
    album(curator.root)
    curator.apply("Old", renamed("Old", "New", "1.flac", "2.mp3"))
    curator.apply("New", renamed("New", "Old", "1.flac", "2.mp3"))
    reads = trail(curator)
    first = reads._at(str(curator.root / "Old" / "1.flac"))
    last = first.now
    assert last is not None
    # As if the file had come from where it went to, round and round.
    before = reads._at(last.first).prev[last.id]
    first.prev[before.id] = last
    assert [w.job for w in reads.written(1, ["Old"])] == [2, 1]
    real = reads._write

    def without(job: int, folder: str) -> Any:
        found = real(job, folder)
        found.rows = [replace(r, last=f"{r.last}.new") for r in found.rows]
        return found

    reads._write = without  # type: ignore[method-assign]
    assert reads.written(1, ["Old"]) is not None


def test_a_folder_two_renames_shared_doesnt_come_back_empty(curator: Curator) -> None:
    """The album had left a version of it in its old folder: what the second Rename left empty
    was the first one's, and came back with it, and the artist's folder above."""
    root = curator.root
    album(root)
    song(root / "Old" / "MP3" / "1.mp3")
    before = sorted(str(p) for p in root.rglob("*"))
    curator.apply("Old", renamed("Old", "Band/Tide", "1.flac", "2.mp3"))
    curator.apply("Band/Tide", renamed("Band/Tide", "Tide", "1.flac", "2.mp3"))
    assert (root / "Old").is_dir() and not (root / "Band").exists()
    assert outcomes(curator.undo(1, "Old", home="Tide")) == {"undone"}
    curator.store.rehoused(2, "Band/Tide", "Old")
    curator.results[(2, "Old")] = curator.results.pop((2, "Band/Tide"))
    assert outcomes(curator.undo(2, "Old")) == {"undone"}
    assert sorted(str(p) for p in root.rglob("*")) == before


# ── An album whose discs are put together in the folder it has ───────────────────────


def discs(root: Path) -> list[dict[str, Any]]:
    """Two discs with everything beside their tracks, and the changes that join them."""
    here, changes = root / "Band" / "Tide", []
    for d in (1, 2):
        for n in (1, 2):
            song(here / f"CD{d}" / f"{n}.mp3", f"Song {n}", disc=d, track=n)
            old, new = f"CD{d}/{n}.mp3", f"{d}-0{n} Song {n}.mp3"
            path = {"from": f"Band/Tide/{old}", "to": f"Band/Tide/{new}"}
            changes.append({"file": old, "tags": [], "path": path})
        (here / f"CD{d}" / "Scans").mkdir()
        (here / f"CD{d}" / "Scans" / "back.jpg").write_bytes(b"back %d" % d)
        (here / f"CD{d}" / "cover.jpg").write_bytes(b"cover %d" % d)
        (here / f"CD{d}" / "1.lrc").write_text(f"[00:01.00] {d}")
        (here / f"CD{d}" / "disc.cue").write_text('FILE "1.mp3" MP3\\nFILE "2.mp3" MP3\\n')
    (here / "booklet.pdf").write_bytes(b"booklet")
    return changes


def everything(root: Path) -> dict[str, str]:
    """What is there, hidden files and empty folders too."""
    empty = {p.relative_to(root).as_posix(): "" for p in root.rglob("*") if p.is_dir()}
    return snapshot(root) | {k: v for k, v in empty.items() if not any((root / k).iterdir())}


JOINED = {"pieces": ["CD1", "CD2"], "cover_file": "cover.jpg"}


@pytest.mark.parametrize("then", ["carried on", "put back"])
def test_a_stop_at_any_step_of_joining_the_discs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, then: str
) -> None:
    """Between any two calls to the service, and any two steps on the disk; from then on nothing
    works any more, as when the curator is killed."""
    steps, stop_at, dead = 0, 0, False

    def cut(real: Callable[..., Any]) -> Callable[..., Any]:
        def step(*given: Any, **more: Any) -> Any:
            nonlocal steps, dead
            steps += 1
            dead = dead or steps == stop_at
            if dead:
                raise Stop
            return real(*given, **more)

        return step

    for name in ("rename", "replace", "rmdir", "mkdir", "unlink"):
        monkeypatch.setattr(os, name, cut(getattr(os, name)))

    def ran(at: int) -> tuple[int, dict[str, str]]:
        nonlocal steps, stop_at, dead
        steps, stop_at, dead = 0, 0, False
        base = tmp_path / f"{then} {at}"
        base.mkdir()
        curator = Curator(base)
        changes = discs(curator.root)
        before = everything(curator.root)
        call = curator.call
        monkeypatch.setattr(curator, "call", cut(call))
        steps, stop_at = 0, at
        if at:
            with pytest.raises(Stop):
                curator.apply("Band/Tide", changes, **JOINED)
        else:
            curator.apply("Band/Tide", changes, **JOINED)
        taken, stop_at, dead = steps, 0, False
        if at and then == "carried on":
            records, images = curator.store.records(1, "Band/Tide")
            curator.job = 0
            done = curator.apply("Band/Tide", changes, begun=records, images=images, **JOINED)
            assert done["state"] == "applied", (at, done)
        there = everything(curator.root)
        if at == 0 or then == "carried on":
            assert not (curator.root / "Band" / "Tide" / "CD1").exists(), at
        assert outcomes(curator.undo(1, "Band/Tide")) <= {"undone"}, at
        assert everything(curator.root) == before, at
        curator.conn.close()
        return taken, there

    taken, joined = ran(0)
    assert {Path(k).name for k in joined if "/Scans" not in k and not k.endswith(".mp3")} == {
        *("cover.jpg", "cover (2).jpg", "disc.cue", "disc (2).cue", "booklet.pdf"),
        *("1-01 Song 1.lrc", "2-01 Song 1.lrc"),
    }
    assert taken > 40
    for at in range(1, taken + 1):
        _, there = ran(at)
        assert then == "put back" or there == joined, at


def test_an_album_twice_in_its_disc_folders(curator: Curator) -> None:
    """The discs' own files go with the first copy, and the disc folders go."""
    root = curator.root
    changes = discs(root)
    for change in [*changes]:
        file = change["file"].replace(".mp3", ".flac")
        song(root / "Band" / "Tide" / file, "Song", track=1)
        to = change["path"]["to"].replace("Band/Tide/", "Band/Tide (FLAC)/")
        path = {"from": f"Band/Tide/{file}", "to": to.replace(".mp3", ".flac")}
        changes.append({"file": file, "tags": [], "path": path})
    before = everything(root)
    parts = [
        {"release": "r", "files": [c["file"] for c in changes if c["file"].endswith(kind)]}
        for kind in (".mp3", ".flac")
    ]
    done = curator.apply("Band/Tide", changes, parts=parts, **JOINED)
    assert done["state"] == "applied", done
    there = {p.relative_to(root / "Band").as_posix() for p in (root / "Band").rglob("*")}
    assert "Tide/cover (2).jpg" in there and "Tide/Scans (2)/back.jpg" in there
    assert not {"Tide/CD1", "Tide/CD2"} & there
    assert outcomes(curator.undo(1, "Band/Tide")) == {"undone"}
    assert everything(root) == before


def test_a_folder_that_was_made_twice_goes_with_the_last_that_leaves_it(tmp_path: Path) -> None:
    """Left empty in between: whichever write is undone first, nobody's folder stays behind, and
    one that was there before is never taken away."""
    for n, order in enumerate(list(itertools.permutations(range(1, 5)))[::3]):
        (base := tmp_path / f"{n}").mkdir()
        curator = Curator(base)
        root = curator.root
        album(root, "Old/Tide", ("1.mp3",))
        album(root, "Else/Ebb", ("2.mp3",))
        before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
        steps = [("Old/Tide", "Band/Tide"), ("Band/Tide", "Tide"), ("Tide", "Band/Tide")]
        for folder, to in steps:
            name = "1.mp3"
            assert curator.apply(folder, renamed(folder, to, name))["to"] == to
        curator.apply("Else/Ebb", renamed("Else/Ebb", "Band/Ebb", "2.mp3"))
        at = {1: "Old/Tide", 2: "Band/Tide", 3: "Tide", 4: "Else/Ebb"}
        to_of = {1: "Band/Tide", 2: "Tide", 3: "Band/Tide"}
        open_ = {1, 2, 3, 4}
        for job in order:
            open_.discard(job)
            later = [j for j in sorted(open_) if j > job and job != 4 and j != 4]
            home = to_of[later[-1]] if later else at[job]
            assert outcomes(curator.undo(job, at[job], home=home)) == {"undone"}, order
            known = at[job]
            for j in later:
                curator.store.rehoused(j, at[j], known)
                curator.results[(j, known)] = curator.results.pop((j, at[j]))
                at[j], known = known, to_of[j]
        after = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
        assert after == before, order
        curator.conn.close()


def test_a_cover_back_under_two_renames_is_no_later_write_of_the_next_album(
    curator: Curator,
) -> None:
    """Another album is in the folder it had in between: the record that the second Rename got
    for the cover was newer than that album's, whose Undo went under a Rename not its own."""
    root = curator.root
    album(root, "Old/B")
    album(root, "Old/A")
    (root / "Old" / "B" / "cover.jpg").write_bytes(b"the user's own")
    before = snapshot(root)
    chosen = root.parent / "chosen.png"
    chosen.write_bytes(png(300, 1))
    both = ("1.flac", "2.mp3")
    given: list[dict[str, Any]] = [{"file": n, "tags": [], "path": None} for n in both]
    curator.apply("Old/B", given, cover_path=str(chosen), by_hand=True)
    curator.apply("Old/B", renamed("Old/B", "P/Ebb", *both))
    curator.apply("P/Ebb", renamed("P/Ebb", "P/Tide", *both))
    curator.apply("Old/A", renamed("Old/A", "P/Ebb", *both))
    assert outcomes(curator.undo(1, "Old/B", home="P/Tide")) == {"undone"}
    assert (root / "P" / "Tide" / "cover.jpg").read_bytes() == b"the user's own"
    assert trail(curator).after(4, "Old/A").writes == []
    assert [w.job for w in trail(curator).written(1, ["P/Ebb"])] == [4]
    assert [w.job for w in trail(curator).written(1, ["P/Tide"])] == [3, 2]
    for job, folder in ((4, "Old/A"), (3, "P/Ebb"), (2, "Old/B")):
        assert outcomes(curator.undo(job, folder)) == {"undone"}
    assert snapshot(root) == before


def test_a_track_that_was_elsewhere_isnt_taken_for_one_that_went_along(curator: Curator) -> None:
    """A Rename that failed left the album in two folders, and the rest got another name: with
    the first half back, the edit from before stays on its track, "gone", as it was looked for
    where the rest is."""
    root = curator.root
    album(root)
    (root / "Old" / "all.m3u").write_text("mine")
    before = snapshot(root)
    curator.apply("Old", [titled("1.flac", "Song 1", "A"), titled("2.mp3", "Song 2", "B")])
    curator.apply("Old", renamed("Old", "Half", "1.flac"))
    (root / "Half" / "all.m3u").rename(root / "Old" / "all.m3u")
    curator.conn.execute("DELETE FROM undo WHERE path_after LIKE '%m3u'")
    curator.apply("Old", renamed("Old", "New", "2.mp3"))
    assert outcomes(curator.undo(2, "Old")) == {"undone"}
    assert (root / "Old" / "1.flac").is_file() and (root / "New" / "2.mp3").is_file()
    assert outcomes(curator.undo(1, "Old", home="New", now="New")) == {"undone"}
    assert MediaFile(str(root / "Old" / "1.flac")).title == "Song 1"
    assert MediaFile(str(root / "New" / "2.mp3")).title == "Song 2"
    # Of the two halves the second sees another album in the first, and waits, as it says.
    assert "holds another album now" in curator.undo(3, "Old")["stays"]
    (root / "Old" / "1.flac").rename(root / "aside.flac")
    assert outcomes(curator.undo(3, "Old")) == {"undone"}
    (root / "aside.flac").rename(root / "Old" / "1.flac")
    assert snapshot(root) == before
