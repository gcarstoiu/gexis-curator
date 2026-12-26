# SPDX-License-Identifier: GPL-3.0-or-later
"""Two jobs that give two copies of an album one new folder at the same moment: each found it
free, and both ended up in it (the review of release candidate 31)."""

import contextlib
import shutil
import threading
import time
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from mediafile import MediaFile

from gexis_curator import applying, writing

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


class Slots:
    """The service's side: turns, and records that are only counted."""

    def __init__(self) -> None:
        self.turns: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self.count = 0
        self.closed: list[int] = []

    @contextlib.contextmanager
    def alone(self, what: str) -> Iterator[None]:
        with self.turns[what]:
            yield

    def call(self, name: str, given: Any) -> Any:
        self.count += 1
        if name == "undo.marked":
            self.closed += [r["id"] for r in given]
        if name == "undo.keep_all":
            return [self.count] * len(given)
        return self.count


def album(folder: Path, kind: str) -> None:
    folder.mkdir(parents=True)
    for n in (1, 2):
        path = folder / f"{n}.{kind}"
        shutil.copyfile(SILENCE / f"silence.{kind}", path)
        media = MediaFile(str(path))
        media.title, media.album, media.artist, media.track = f"Song {n}", "Tide", "Band", n
        media.mb_albumid = "rel-1"
        media.save()


def rename(root: Path, folder: str, kind: str, slots: Slots) -> dict[str, Any]:
    changes = [
        {
            "file": f"{n}.{kind}",
            "tags": [],
            "path": {"from": f"{folder}/{n}.{kind}", "to": f"Band/Tide/0{n}.{kind}"},
        }
        for n in (1, 2)
    ]
    params = {"job": 1, "library": 1, "root": str(root), "target": str(root), "mode": "inplace"}
    more = {"cover": None, "release": None, "id3v23": False, "cover_file": None}
    given = {**params, **more, "changes": changes, "user_agent": "test"}
    return applying.apply_album(folder, given, slots)  # type: ignore[arg-type]


def test_what_came_since_the_names_were_worked_out(tmp_path: Path) -> None:
    album(tmp_path / "one", "flac")
    album(tmp_path / "two", "mp3")
    slots = Slots()
    assert rename(tmp_path, "one", "flac", slots)["to"] == "Band/Tide"
    assert rename(tmp_path, "two", "mp3", slots)["to"] == "Band/Tide (MP3)"
    assert not (tmp_path / "two").exists()


@pytest.mark.parametrize("wait", [0.0, 0.2])
def test_two_at_the_same_moment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wait: float
) -> None:
    kinds = ("flac", "mp3", "ogg", "wav")
    for kind in kinds:
        album(tmp_path / kind, kind)
    move = writing.move

    def slowly(source: Path, target: Path, across: Any = None) -> list[Path]:
        time.sleep(wait)
        return move(source, target, across)

    monkeypatch.setattr(writing, "move", slowly)
    slots, start = Slots(), threading.Barrier(len(kinds))
    came: dict[str, dict[str, Any]] = {}

    def run(kind: str) -> None:
        start.wait()
        came[kind] = rename(tmp_path, kind, kind, slots)

    threads = [threading.Thread(target=run, args=(kind,)) for kind in kinds]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert {done["state"] for done in came.values()} == {"applied"}
    folders = {done["to"] for done in came.values()}
    assert len(folders) == len(kinds) and "Band/Tide" in folders
    for folder in folders:
        assert len({p.suffix for p in (tmp_path / folder).iterdir()}) == 1


def test_a_picture_that_comes_as_the_empty_folder_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The artist's picture was written into the old folder between the look and its removal:
    the whole album was put back ("Directory not empty")."""
    album(tmp_path / "band" / "tide", "mp3")
    rmdir = Path.rmdir

    def as_it_comes(folder: Path) -> None:
        if folder == tmp_path / "band":
            (folder / "artist.jpg").write_bytes(b"the artist")
        rmdir(folder)

    monkeypatch.setattr(Path, "rmdir", as_it_comes)
    slots = Slots()
    done = rename(tmp_path, "band/tide", "mp3", slots)
    assert done["state"] == "applied"
    assert [p.name for p in sorted((tmp_path / "Band" / "Tide").iterdir())] == ["01.mp3", "02.mp3"]
    # What wasn't removed isn't Undo's to make again.
    assert [p.name for p in (tmp_path / "band").iterdir()] == ["artist.jpg"]
    assert len(slots.closed) == 1


def test_the_last_two_albums_of_an_artist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both find the old folder empty but for the artist's picture: one takes it along."""
    names = [f"Album {n}" for n in range(6)]
    for name in names:
        album(tmp_path / "band" / name, "mp3")
    (tmp_path / "band" / "artist.jpg").write_bytes(b"the artist")
    move = writing.move

    def slowly(source: Path, target: Path, across: Any = None) -> list[Path]:
        time.sleep(0.02)
        return move(source, target, across)

    monkeypatch.setattr(writing, "move", slowly)
    slots, start = Slots(), threading.Barrier(len(names))
    came: dict[str, dict[str, Any]] = {}

    def run(name: str) -> None:
        changes = [
            {
                "file": f"{n}.mp3",
                "tags": [],
                "path": {"from": f"band/{name}/{n}.mp3", "to": f"Band/{name}/{n}.mp3"},
            }
            for n in (1, 2)
        ]
        given = {"job": 1, "library": 1, "root": str(tmp_path), "target": str(tmp_path)}
        given |= {"mode": "inplace", "cover": None, "release": None, "id3v23": False}
        given |= {"cover_file": None, "user_agent": "test", "changes": changes}
        given |= {"template": "%albumartist%/%album%/%track%", "theirs": [("band", True)]}
        start.wait()
        came[name] = applying.apply_album(f"band/{name}", given, slots)  # type: ignore[arg-type]

    threads = [threading.Thread(target=run, args=(name,)) for name in names]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert {done["state"] for done in came.values()} == {"applied"}, came
    assert (tmp_path / "Band" / "artist.jpg").read_bytes() == b"the artist"
    assert not (tmp_path / "band").exists()


def test_albums_that_make_a_new_artists_folder_together(tmp_path: Path) -> None:
    """All but the first were put back, as if a file of theirs was there already."""
    for n in range(40):
        start, failed = threading.Barrier(6), list[Exception]()

        def move(i: int, n: int = n, start: Any = start, failed: Any = failed) -> None:
            source = tmp_path / f"{n}-{i}.mp3"
            source.write_bytes(b"music")
            start.wait()
            try:
                writing.move(source, tmp_path / f"Band {n}" / f"Album {i}" / "1.mp3")
            except Exception as error:
                failed.append(error)

        threads = [threading.Thread(target=move, args=(i,)) for i in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert failed == [] and len(list((tmp_path / f"Band {n}").iterdir())) == 6
    (tmp_path / "file").write_text("x")
    with pytest.raises(FileExistsError):
        writing.make_folder(tmp_path / "file")


@pytest.mark.parametrize("there", [".01.curator-new.flac", ""])
@pytest.mark.parametrize("young", [True, False])
def test_an_album_on_its_way_into_the_artists_old_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, there: str, young: bool
) -> None:
    """Another job copies one there and has only its hidden files yet, or only the folder: that
    is in use, and isn't carried off with the last of the artist's albums. One left behind long
    ago is nobody's."""
    album(tmp_path / "The band" / "Tide", "mp3")
    (tmp_path / "The band" / "artist.jpg").write_bytes(b"the artist")
    coming = tmp_path / "The band" / "Ebb"
    coming.mkdir()
    if there:
        (coming / there).write_bytes(b"half")
    if not young:
        monkeypatch.setattr(applying, "LEFT", -60.0)
    names = {"albumartist": "Band", "album": "Tide"}
    changes = [
        {
            "file": f"{n}.mp3",
            "tags": [],
            "names": names,
            "path": {"from": f"The band/Tide/{n}.mp3", "to": f"Band/Tide/{n}.mp3"},
        }
        for n in (1, 2)
    ]
    given = {"job": 1, "library": 1, "root": str(tmp_path), "target": str(tmp_path)}
    given |= {"mode": "inplace", "cover": None, "release": None, "id3v23": False}
    given |= {"cover_file": None, "user_agent": "test", "changes": changes}
    given |= {"template": "%albumartist%/%album%/%track%", "theirs": [("The band", True)]}
    done = applying.apply_album("The band/Tide", given, Slots())  # type: ignore[arg-type]
    assert done["state"] == "applied", done
    assert coming.exists() is young
    assert (tmp_path / "Band" / "artist.jpg").exists() is not young
    assert done["rest"] == {"The band": [1 if young else 0, ""]}
