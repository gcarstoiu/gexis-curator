# SPDX-License-Identifier: GPL-3.0-or-later
"""Two jobs that give two copies of an album one new folder at the same moment: each found it
free, and both ended up in it (the review of release candidate 31)."""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from mediafile import MediaFile
from test_undoing import Curator, outcomes, renamed, snapshot

from gexis_curator import applying, writing
from gexis_curator.slots import SlotClient

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


class Slots:
    """The service's side: turns as the workers take them, and records that are only counted."""

    def __init__(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.alone = SlotClient(f"{self.folder.name}/slots", b"").alone
        self.count = 0
        self.closed: list[int] = []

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
    """Both find the old folder empty but for the artist's picture: one takes it along, and not
    the folder another has emptied and not taken away yet."""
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
                "path": {"from": f"band/{name}/{n}.mp3", "to": f"Band/New {name}/{n}.mp3"},
                "names": {"albumartist": "Band", "album": f"New {name}"},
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
    there = {p.name for p in (tmp_path / "Band").iterdir()}
    assert there == {"artist.jpg", *(f"New {name}" for name in names)}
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


@pytest.mark.parametrize("young", [True, False])
def test_an_album_on_its_way_into_the_artists_old_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, young: bool
) -> None:
    """What has hidden files of the curator's that aren't old is in use, and isn't carried off
    with the last of the artist's albums; ones left behind long ago are nobody's, and so is an
    empty folder, whenever it was made."""
    album(tmp_path / "The band" / "Tide", "mp3")
    (tmp_path / "The band" / "artist.jpg").write_bytes(b"the artist")
    coming = tmp_path / "The band" / "Ebb"
    coming.mkdir()
    (tmp_path / "The band" / "Empty").mkdir()
    if young:
        (coming / ".01.curator-new.flac").write_bytes(b"half")
    done = leaves(tmp_path, "The band/Tide", "Band/Tide", Slots())
    assert done["state"] == "applied", done
    assert coming.exists() is young
    assert (tmp_path / "Band" / "artist.jpg").exists() is not young
    assert done["rest"] == {"The band": [1 if young else 0, ""]}


def leaves(root: Path, folder: str, to: str, slots: Any, copies: str = "") -> dict[str, Any]:
    """An album renamed out of the artist's folder that it is in; or copied into another."""
    artist, title = to.split("/")
    changes = [
        {
            "file": f"{n}.mp3",
            "tags": [],
            "names": {"albumartist": artist, "album": title},
            "path": {"from": f"{folder}/{n}.mp3", "to": f"{to}/{n}.mp3"},
        }
        for n in (1, 2)
    ]
    given = {"job": 1, "library": 1, "root": str(root), "target": str(root)}
    given |= {"mode": "inplace", "cover": None, "release": None, "id3v23": False}
    given |= {"cover_file": None, "user_agent": "test", "changes": changes}
    given |= {"template": "%albumartist%/%album%/%track%"}
    given |= {"theirs": [(folder.split("/")[0], True)]}
    if copies:
        given |= {"mode": "copy", "target": str(root / copies), "of_the_artist": True}
    return applying.apply_album(folder, given, slots)


def test_albums_of_one_artist_are_copied_side_by_side(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """None waits for another's copy to end, nor for the artist's folder."""
    for name in ("Tide", "Ebb"):
        album(tmp_path / "The band" / name, "mp3")
    (tmp_path / "The band" / "artist.jpg").write_bytes(b"the artist")
    ended, begun, folder = threading.Event(), threading.Event(), applying.Album.folder

    def slowly(self: applying.Album, path: Path) -> None:
        folder(self, path)
        if self.base["folder"] == "The band/Tide":
            begun.set()
            assert ended.wait(20), "the other waits for this one"

    monkeypatch.setattr(applying.Album, "folder", slowly)
    slots = Slots()

    def second() -> dict[str, Any]:
        assert begun.wait(20)
        done = leaves(tmp_path, "The band/Ebb", "Band/2001 - Ebb", slots, "new")
        ended.set()
        return done

    came = side_by_side(
        lambda: leaves(tmp_path, "The band/Tide", "Band/2001 - Tide", slots, "new"), second
    )
    assert [done["state"] for done in came] == ["applied", "applied"], came


def side_by_side(*runs: Any) -> list[Any]:
    """Each in a thread of its own, all begun at once; what they gave, or a failure where any
    still waits after half a minute."""
    came: list[Any] = [None] * len(runs)
    start = threading.Barrier(len(runs))

    def run(n: int) -> None:
        start.wait()
        came[n] = runs[n]()

    threads = [threading.Thread(target=run, args=(n,), daemon=True) for n in range(len(runs))]
    for thread in threads:
        thread.start()
    until = time.monotonic() + 30
    for thread in threads:
        thread.join(max(until - time.monotonic(), 0))
    assert not any(thread.is_alive() for thread in threads), "one waits for the other"
    return came


def test_the_papers_of_an_album_on_its_way_stay_with_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its tracks have left, its booklets haven't all, as the other album of the artist ends and
    finds no music there: it took what it saw along, under the old folder's name."""
    for name in ("Tide", "Ebb"):
        album(tmp_path / "The band" / name, "mp3")
        for n in range(4):
            (tmp_path / "The band" / name / f"booklet {n}.pdf").write_text(f"{name} {n}")
    (tmp_path / "The band" / "artist.jpg").write_bytes(b"the artist")
    on_its_way, ended, move = threading.Event(), threading.Event(), writing.move

    def slowly(source: Path, target: Path, across: Any = None) -> list[Path]:
        if source.name == "booklet 1.pdf" and not on_its_way.is_set():
            on_its_way.set()
            ended.wait(1.5)  # it waits for this one instead
        return move(source, target, across)

    monkeypatch.setattr(writing, "move", slowly)
    slots = Slots()

    def second() -> dict[str, Any]:
        assert on_its_way.wait(20)
        done = leaves(tmp_path, "The band/Ebb", "Band/2001 - Ebb", slots)
        ended.set()
        return done

    came = side_by_side(
        lambda: leaves(tmp_path, "The band/Tide", "Band/2001 - Tide", slots), second
    )
    assert [done["state"] for done in came] == ["applied", "applied"], came
    for name in ("Tide", "Ebb"):
        there = {p.name for p in (tmp_path / "Band" / f"2001 - {name}").iterdir()}
        assert there == {"1.mp3", "2.mp3", *(f"booklet {n}.pdf" for n in range(4))}
    assert (tmp_path / "Band" / "artist.jpg").read_bytes() == b"the artist"
    assert not (tmp_path / "The band").exists()


@pytest.mark.parametrize("ring", [2, 3])
def test_none_waits_for_ever_where_each_leaves_for_the_others_folder(
    tmp_path: Path, ring: int
) -> None:
    """Each is the last album of its artist's folder, whose picture goes along, and goes into the
    next one's. Whoever waited to have a folder alone while it held another would wait for one
    that does the same."""
    slots = Slots()
    for n in range(40):
        root = tmp_path / f"{n}"
        names = [f"Band {i}" for i in range(ring)]
        for name in names:
            album(root / name / f"of {name}", "mp3")
            (root / name / "Scans").mkdir()
            (root / name / "Scans" / f"{name}.jpg").write_text(name)

        def one(i: int, root: Path = root, names: list[str] = names) -> dict[str, Any]:
            here, there = names[i], names[(i + 1) % ring]
            return leaves(root, f"{here}/of {here}", f"{there}/of {here}", slots)

        came = side_by_side(*(lambda i=i: one(i) for i in range(ring)))
        assert {done["state"] for done in came} == {"applied"}, came
        assert len([*root.rglob("*.mp3")]) == 2 * ring and len([*root.rglob("*.jpg")]) == ring


def test_an_undo_on_its_way_keeps_its_papers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The papers are back in the artist's old folder, the tracks not yet, as the only album
    there is renamed."""
    curator = Curator(tmp_path)
    slots = Slots()
    monkeypatch.setattr(curator, "alone", slots.alone, raising=False)
    root = curator.root
    for name in ("Tide", "Ebb"):
        album(root / "The band" / name, "mp3")
        (root / "The band" / name / "booklet.pdf").write_text(name)
    (root / "The band" / "artist.jpg").write_bytes(b"the artist")
    before = snapshot(root)
    more: dict[str, Any] = {"template": "%albumartist%/%album%/%track%"}
    more["theirs"] = [("The band", True)]

    def changes(name: str) -> list[dict[str, Any]]:
        return [
            {**change, "names": {"albumartist": "Band", "album": name}}
            for change in renamed(f"The band/{name}", f"Band/2001 - {name}", "1.mp3", "2.mp3")
        ]

    assert curator.apply("The band/Ebb", changes("Ebb"), **more)["state"] == "applied"
    on_its_way, ended, move = threading.Event(), threading.Event(), writing.move

    def slowly(source: Path, target: Path, across: Any = None) -> list[Path]:
        if target.parent.name == "Ebb" and target.suffix == ".mp3" and not on_its_way.is_set():
            on_its_way.set()
            ended.wait(1.5)
        return move(source, target, across)

    monkeypatch.setattr(writing, "move", slowly)

    def second() -> dict[str, Any]:
        assert on_its_way.wait(20)
        done = curator.apply("The band/Tide", changes("Tide"), **more)
        ended.set()
        return done

    undone, applied = side_by_side(lambda: curator.undo(1, "The band/Ebb"), second)
    assert outcomes(undone) == {"undone"} and applied["state"] == "applied", (undone, applied)
    assert (root / "The band/Ebb/booklet.pdf").read_text() == "Ebb"
    assert {p.name for p in (root / "The band/Ebb").iterdir()} == {"1.mp3", "2.mp3", "booklet.pdf"}
    assert outcomes(curator.undo(2, "The band/Tide")) == {"undone"}
    assert snapshot(root) == before


def test_a_folder_of_tracks_for_hundreds_of_artists_holds_all_their_folders() -> None:
    """More than a worker may have open files, on many systems."""
    code = (
        "import tempfile, resource\n"
        "from gexis_curator import worker\n"
        "from gexis_curator.applying import Around\n"
        "from gexis_curator.slots import SlotClient\n"
        "resource.setrlimit(resource.RLIMIT_NOFILE, (256, resource.getrlimit(7)[1]))\n"
        "worker._more_files()\n"
        "slots = SlotClient(tempfile.mkdtemp() + '/slots', b'')\n"
        "around = Around(slots, [f'Artist {n}/Album' for n in range(9000)])\n"
        "around.take(); print(len(around.turns)); around.let_go()\n"
    )
    env = {**os.environ, "PYTHONPATH": str(Path(applying.__file__).parents[1])}
    ran = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert ran.stdout.strip() == "1024", ran.stderr
