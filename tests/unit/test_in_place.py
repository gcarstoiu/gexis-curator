# SPDX-License-Identifier: GPL-3.0-or-later
"""Tags written into the file itself (decision 0106): in every format, what is written and
read back, the audio, Undo byte for byte, and a stop at any point of the write."""

import hashlib
import os
import random
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
from mediafile import MediaFile
from test_writing import AUDIO, COVER, FILES, png, tagged

from gexis_curator import applying, in_place, writing

# Formats whose tags stand at the end of the file, or in pages, and any other: all of them
# take a small change in the file itself.
SMALL = [{"field": "title", "from": "Before", "to": "Aft"}]


def edit(tags: list[dict[str, Any]], cover: bytes | None = None, v23: bool = False) -> Any:
    return applying._edit(tags, cover, v23)


def change(path: Path, tags: list[dict[str, Any]], v23: bool = False) -> in_place.Change:
    found = in_place.worked_out(path, edit(tags, v23=v23))
    assert found is not None, path.name
    return found


def back(path: Path, made: in_place.Change) -> str:
    return in_place.put_back(path, made.detail()["in_place"], made.head, made.tail)


@pytest.mark.parametrize("v23", [False, True], ids=["id3v24", "id3v23"])
@pytest.mark.parametrize("name", FILES)
def test_a_small_change_goes_into_the_file_itself(tmp_path: Path, name: str, v23: bool) -> None:
    path = tagged(tmp_path, name)
    original, audio, there = path.read_bytes(), writing.examine(path).digest, path.stat()
    made = change(path, SMALL, v23)
    assert path.read_bytes() == original  # worked out without touching it
    in_place.written(path, made)
    media = MediaFile(str(path))
    assert (media.title, len(media.images)) == ("Aft", 1)
    assert writing.examine(path).digest == audio
    now = path.stat()
    assert (now.st_ino, now.st_mode, now.st_uid) == (there.st_ino, there.st_mode, there.st_uid)
    assert in_place.state_of(path, made.detail()["in_place"]) == "after"
    assert back(path, made) == "undone"
    assert path.read_bytes() == original
    assert back(path, made) == "undone"  # once more changes nothing
    assert path.read_bytes() == original


@pytest.mark.parametrize("name", FILES)
def test_what_is_written_is_what_a_copy_would_have(tmp_path: Path, name: str) -> None:
    """Twenty changes one after another, each in the file and in a copy: the same tags, and
    the same audio, whether it fitted or not."""
    rnd = random.Random(name)
    one, other = tagged(tmp_path, name), tmp_path / f"copy{Path(name).suffix}"
    shutil.copyfile(one, other)
    audio, fitted = writing.examine(one).digest, 0
    for _ in range(20):
        field = rnd.choice(["title", "artist", "album", "genre", "lyrics", "composer", "label"])
        value = None if rnd.random() < 0.3 else "ä " * rnd.randint(1, 60)
        tags = [{"field": field, "from": None, "to": value}]
        found = in_place.worked_out(one, edit(tags))
        if found is not None:
            in_place.written(one, found)
            fitted += 1
        else:
            writing.write_copy(one, one, edit(tags), writing.examine(one))
        writing.write_copy(other, other, edit(tags), writing.examine(other))
        a, b = MediaFile(str(one)), MediaFile(str(other))
        for each in ("title", "artist", "album", "genre", "lyrics", "composer", "label"):
            assert getattr(a, each) == getattr(b, each), (each, tags)
        assert [i.data for i in a.images] == [i.data for i in b.images] == [COVER]
        assert writing.examine(one).digest == audio
    assert fitted, "never written into the file"


@pytest.mark.parametrize("name", FILES)
def test_a_stop_anywhere_in_the_write_is_put_right(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """The power goes while the new ends are written: some of the bytes are on the disk, and
    the file may be no music file at all. Its record puts it back whole."""
    path = tagged(tmp_path, name)
    original = path.read_bytes()
    made = change(path, SMALL)
    total = sum(1 for a, b in zip(made.head, made.new_head, strict=True) if a != b) + len(made.tail)
    real = os.pwrite

    class Off(Exception):
        pass

    for stop in sorted({0, 1, 7, total // 3, total // 2, max(total - 1, 0)}):
        left = [stop]

        def torn(fd: int, data: Any, at: int, left: list[int] = left) -> int:
            done = real(fd, bytes(data)[: left[0]], at) if left[0] else 0
            left[0] -= done
            if done < len(data):
                raise Off
            return done

        monkeypatch.setattr(os, "pwrite", torn)
        with pytest.raises((Off, writing.NotKept)):
            in_place.written(path, made)
            raise Off  # nothing was left out: the stop comes right after
        monkeypatch.setattr(os, "pwrite", real)
        assert back(path, made) == "undone"
        assert path.read_bytes() == original, stop


def test_what_doesn_t_fit_or_isn_t_the_curator_s_alone_is_copied(tmp_path: Path) -> None:
    flac = tagged(tmp_path, "silence.flac")
    # A cover larger than the room its tags have.
    assert in_place.worked_out(flac, edit([], cover=png(400, 7))) is None
    # Another name for it on the disk, as a download program keeps: that one keeps its tags.
    os.link(flac, tmp_path / "seeding.flac")
    assert in_place.worked_out(flac, edit(SMALL)) is None
    (tmp_path / "seeding.flac").unlink()
    assert in_place.worked_out(flac, edit(SMALL)) is not None
    flac.chmod(0o444)
    assert in_place.worked_out(flac, edit(SMALL)) is None
    # Nor through a link, whose file may be anywhere.
    link = tmp_path / "link.flac"
    link.symlink_to(flac)
    assert in_place.worked_out(link, edit(SMALL)) is None


def test_a_file_changed_meanwhile_is_left(tmp_path: Path) -> None:
    path = tagged(tmp_path, "silence.mp3")
    made = change(path, SMALL)
    other = change(path, [{"field": "artist", "from": None, "to": "Someone"}])
    in_place.written(path, other)
    before = path.read_bytes()
    with pytest.raises(in_place.NotTheSame):
        in_place.written(path, made)
    assert path.read_bytes() == before


def album(tmp_path: Path) -> tuple[Path, dict[str, Any]]:
    folder = tmp_path / "A"
    folder.mkdir()
    changes = []
    for n in range(3):
        shutil.copyfile(tagged(tmp_path, "silence.flac"), folder / f"{n}.flac")
        changes.append({"file": f"{n}.flac", "tags": SMALL, "path": None})
    return folder, {
        "job": 1,
        "library": 1,
        "root": str(tmp_path),
        "target": str(tmp_path),
        "mode": "inplace",
        "changes": changes,
        "cover": None,
        "release": None,
        "cover_file": "cover.jpg",
        "id3v23": False,
        "user_agent": "test",
    }


class Records:
    """The service's side: every record as the database would keep it."""

    def __init__(self) -> None:
        self.all: list[dict[str, Any]] = []
        self.images: dict[str, bytes] = {}
        self.stop_after = 99

    def call(self, name: str, given: Any) -> Any:
        if name.endswith("_all"):
            return [self.call(name.removesuffix("_all"), one) for one in given]
        if name == "undo.keep":
            self.images.update(given["images"])
            self.all.append({**given, "id": len(self.all), "state": "kept"})
            return len(self.all) - 1
        if name == "undo.written":
            if given["id"] >= self.stop_after:
                raise KeyboardInterrupt  # the service is gone before it is told
            row = self.all[given["id"]]
            row.update(state="written", path_after=given["path_after"])
            row["detail"] = row["detail"] | given["detail"]
        if name == "undo.starting":
            self.all[given]["state"] = "kept"
        return None


def test_an_album_is_written_into_its_files_and_put_back(tmp_path: Path) -> None:
    folder, params = album(tmp_path)
    before = {p.name: (p.read_bytes(), p.stat().st_ino) for p in folder.iterdir()}
    records = Records()
    done = applying.apply_album("A", params, records)  # type: ignore[arg-type]
    assert done["state"] == "applied", done
    for path in folder.glob("*.flac"):
        assert MediaFile(str(path)).title == "Aft"
        assert path.stat().st_ino == before[path.name][1]
    tags = [r for r in records.all if r["action"] == "tags"]
    assert all(r["detail"]["in_place"]["size"] for r in tags) and len(tags) == 3
    # One got another name since: that name keeps the tags written, the album's own don't.
    os.link(folder / "1.flac", tmp_path / "other.flac")
    given = {"records": list(reversed(records.all)), "images": records.images}
    results = applying.undo_album("A", given, records)["results"]  # type: ignore[arg-type]
    assert {r["outcome"] for r in results} == {"undone"}, results
    for name, (data, _) in before.items():
        assert (folder / name).read_bytes() == data
    assert MediaFile(str(tmp_path / "other.flac")).title == "Aft"


def test_a_stop_while_an_album_is_written_is_put_back_first(tmp_path: Path) -> None:
    folder, params = album(tmp_path)
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    records = Records()
    records.stop_after = 1
    with pytest.raises(KeyboardInterrupt):
        applying.apply_album("A", params, records)  # type: ignore[arg-type]
    # The second file's head is torn: it is no FLAC file any more.
    second = folder / "1.flac"
    with second.open("r+b") as f:
        f.write(b"\0" * 40)
    records.stop_after = 99
    begun = [r for r in reversed(records.all) if r["state"] in ("kept", "written")]
    applying._taken_back(begun, records.images, records)  # type: ignore[arg-type]
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    assert after == before


def test_every_silence_is_covered() -> None:
    assert {p.name for p in AUDIO.glob("silence*")} == set(FILES)


def test_a_track_that_cant_be_written_puts_the_others_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Written side by side (decision 0110): one that fails takes the album back with it."""
    folder, params = album(tmp_path)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    real = in_place.written

    def written(path: Path, change: in_place.Change) -> None:
        if path.name == "1.flac":
            raise in_place.NotTheSame("1.flac changed while it was being written.")
        real(path, change)

    monkeypatch.setattr(in_place, "written", written)
    records = Records()
    done = applying.apply_album("A", params, records)  # type: ignore[arg-type]
    assert done["state"] == "failed" and "What was written was put back." in done["reason"]
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    assert {r["outcome"] for r in done["results"]} == {"undone"}
    # All three were kept before the first was written.
    assert [r["action"] for r in records.all] == ["tags"] * 3


def test_a_file_is_opened_few_times_for_its_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a disk that turns each opening is a wait: 14 a file before decision 0110."""
    folder, params = album(tmp_path)
    opened: list[str] = []

    def seen(event: str, args: tuple[Any, ...]) -> None:
        if watching and event == "open" and str(folder) in str(args[0]):
            opened.append(Path(str(args[0])).name)

    watching = True
    sys.addaudithook(seen)
    done = applying.apply_album("A", params, Records())  # type: ignore[arg-type]
    watching = False
    assert done["state"] == "applied"
    assert max(opened.count(f"{n}.flac") for n in range(3)) <= 7, opened


def test_an_albums_files_put_back_side_by_side(tmp_path: Path) -> None:
    """Those only written into; one that got another name since goes on its own."""
    folder, params = album(tmp_path)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    records = Records()
    applying.apply_album("A", params, records)  # type: ignore[arg-type]
    given = list(reversed(records.all))
    assert len(applying._only_tags(given)) == 3
    moved = {
        "id": 9,
        "action": "move",
        "path_before": str(folder / "2.flac"),
        "path_after": str(folder / "two.flac"),
        "detail": {},
        "state": "written",
    }
    (folder / "2.flac").rename(folder / "two.flac")
    assert len(applying._only_tags([moved, *given])) == 2
    results = applying.undo_records([moved, *given], records.images)
    assert {r["outcome"] for r in results} == {"undone"} and len(results) == 4
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
