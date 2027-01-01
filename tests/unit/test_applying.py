# SPDX-License-Identifier: GPL-3.0-or-later
"""An apply unit in-process, with a stand-in for the service's side of the slot socket:
an album is applied whole or put back, covers follow the rules (Phase 6, criteria 2-4)."""

from __future__ import annotations

import errno
import hashlib
import shutil
from pathlib import Path
from typing import Any

import pytest
from mediafile import Image, ImageType, MediaFile
from test_writing import png

from gexis_curator import applying, in_place, writing

AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
NAMES = ("a.mp3", "b.flac", "c.ogg")


class Slots:
    """Keeps undo records as the service would, and checks each comes before its change."""

    def __init__(self) -> None:
        self.records: dict[int, dict[str, Any]] = {}

    def call(self, name: str, payload: Any) -> Any:
        if name.endswith("_all"):
            return [self.call(name.removesuffix("_all"), one) for one in payload]
        if name == "undo.keep":
            number = len(self.records) + 1
            self.records[number] = payload | {"state": "kept"}
            return number
        if name == "undo.written":
            record = self.records[payload["id"]]
            record["state"] = "written"
            record["path_after"] = payload["path_after"] or record["path_after"]
            record["detail"] = record["detail"] | payload["detail"]
            return None
        if name == "undo.marked":
            for one in payload:
                self.records[one["id"]]["state"] = one["outcome"]
            return None
        if name == "undo.starting":
            self.records[payload]["state"] = "kept"
            return None
        if name == "undo.across":
            self.records[payload]["detail"] |= {"across": True}
            return None
        if name == "undo.making":
            return None
        raise AssertionError(name)

    def slot(self, host: str) -> None:
        raise AssertionError(f"no request expected, but one went to {host}")


def album(root: Path, cover: bytes | None = None) -> None:
    folder = root / "Old"
    folder.mkdir(parents=True)
    for name in NAMES:
        shutil.copyfile(AUDIO / name.replace(name[0], "silence", 1), folder / name)
        media = MediaFile(str(folder / name))
        media.title = name[0]
        if cover:
            media.images = [Image(cover, type=ImageType.front)]
        media.save()


def params(root: Path, **more: Any) -> dict[str, Any]:
    changes = [
        {
            "file": name,
            "tags": [{"field": "title", "from": name[0], "to": name[0] * 3}],
            "path": {"from": f"Old/{name}", "to": f"New/{name[0] * 3}{Path(name).suffix}"},
        }
        for name in NAMES
    ]
    return {
        "job": 1,
        "library": 1,
        "root": str(root),
        "target": str(root),
        "mode": "inplace",
        "changes": changes,
        "cover": None,
        "release": "rel",
        "id3v23": False,
        "cover_file": None,
        "user_agent": "test",
    } | more


def snapshot(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.mark.parametrize("copied", [True, False], ids=["copies", "in the files"])
def test_an_album_that_fails_half_way_is_put_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, copied: bool
) -> None:
    album(tmp_path)
    before = snapshot(tmp_path)
    if copied:
        monkeypatch.setattr(in_place, "worked_out", lambda *_: None)
    real: Any = writing.write_copy if copied else in_place.written
    calls = []

    def failing(*args: Any) -> Any:
        calls.append(args)
        if len(calls) == 3:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(*args)

    monkeypatch.setattr(*((writing, "write_copy") if copied else (in_place, "written")), failing)
    slots = Slots()
    result = applying.apply_album("Old", params(tmp_path), slots)  # type: ignore[arg-type]
    assert result["state"] == "failed"
    assert result["reason"] == (
        "c.ogg: there is no room left on the disk. What was written was put back."
    )
    assert {r["outcome"] for r in result["results"]} == {"undone"}
    assert snapshot(tmp_path) == before
    assert not (tmp_path / "New").exists()


def test_every_record_is_kept_before_its_change(tmp_path: Path) -> None:
    album(tmp_path)
    slots = Slots()
    result = applying.apply_album("Old", params(tmp_path), slots)  # type: ignore[arg-type]
    assert result["state"] == "applied"
    assert result["to"] == "New"
    actions = [r["action"] for r in slots.records.values()]
    assert actions.count("tags") == 3
    assert {r["state"] for r in slots.records.values()} == {"written"}
    assert not (tmp_path / "Old").exists()


def test_names_that_follow_each_other_are_taken_in_order(tmp_path: Path) -> None:
    album(tmp_path)
    p = params(tmp_path)
    # b.flac takes a.mp3's name, which is free only once a.mp3 has become z.mp3.
    p["changes"] = [
        {"file": "a.mp3", "tags": [], "path": {"from": "Old/a.mp3", "to": "Old/z.mp3"}},
        {"file": "b.flac", "tags": [], "path": {"from": "Old/b.flac", "to": "Old/a.mp3"}},
        {"file": "c.ogg", "tags": [], "path": None},
    ]
    result = applying.apply_album("Old", p, Slots())  # type: ignore[arg-type]
    assert result["state"] == "applied", result
    assert sorted(x.name for x in (tmp_path / "Old").iterdir()) == ["a.mp3", "c.ogg", "z.mp3"]
    assert (tmp_path / "Old" / "a.mp3").read_bytes()[:4] == b"fLaC"  # b.flac's content


def test_files_that_would_swap_names_are_refused(tmp_path: Path) -> None:
    album(tmp_path)
    before = snapshot(tmp_path)
    p = params(tmp_path)
    p["changes"] = [
        {"file": "a.mp3", "tags": [], "path": {"from": "Old/a.mp3", "to": "Old/b.flac"}},
        {"file": "b.flac", "tags": [], "path": {"from": "Old/b.flac", "to": "Old/a.mp3"}},
    ]
    result = applying.apply_album("Old", p, Slots())  # type: ignore[arg-type]
    assert result == {
        "state": "refused",
        "reason": "The album’s files would swap names. Nothing was written.",
        "code": "names",
    }
    assert snapshot(tmp_path) == before


def test_a_cover_from_the_archive_is_embedded_and_saved_then_undone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    album(tmp_path)
    before = snapshot(tmp_path)
    cover = png(600, 3)
    monkeypatch.setattr(applying, "fetch_cover", lambda *_args: (cover, ""))
    slots = Slots()
    result = applying.apply_album(
        "Old",
        params(tmp_path, cover={"url": "x"}),
        slots,  # type: ignore[arg-type]
    )
    assert result["state"] == "applied" and result["cover"] == "cover.png"
    assert (tmp_path / "New" / "cover.png").read_bytes() == cover
    for path in (tmp_path / "New").glob("*.*"):
        if path.suffix != ".png":
            assert MediaFile(str(path)).images[0].data == cover
    records = sorted(slots.records.items(), reverse=True)
    images: dict[str, bytes] = {}
    for _, record in records:
        images.update(record.get("images") or {})
    done = [
        {**r, "id": n, "detail": r["detail"], "head": r["head"], "tail": r["tail"]}
        for n, r in records
    ]
    outcomes = applying.undo_records(done, images)
    assert {o["outcome"] for o in outcomes} == {"undone"}
    assert snapshot(tmp_path) == before


def test_a_cover_every_file_carries_is_saved_to_the_folder(tmp_path: Path) -> None:
    cover = png(500, 4)
    album(tmp_path, cover=cover)
    result = applying.apply_album("Old", params(tmp_path), Slots())  # type: ignore[arg-type]
    assert result["cover"] == "cover.png"
    assert (tmp_path / "New" / "cover.png").read_bytes() == cover
    album(tmp_path / "again", cover=cover)
    kept = applying.apply_album(
        "Old",
        params(tmp_path / "again", cover_file="folder.jpg"),
        Slots(),  # type: ignore[arg-type]
    )
    assert kept["cover"] is None


@pytest.mark.parametrize(
    ("side", "other", "why"),
    [
        (1200, 1200, ""),
        (499, 499, "is 499 × 499 pixels, smaller than 500"),
        (1000, 900, "is 1000 × 900 pixels, not square"),
        (1000, 960, ""),
    ],
)
def test_the_cover_rules(side: int, other: int, why: str) -> None:
    header = (
        b"\x89PNG\r\n\x1a\n"
        + b"\0\0\0\x0dIHDR"
        + side.to_bytes(4, "big")
        + other.to_bytes(4, "big")
    )
    assert applying.cover_rules(header + bytes(20)) == why


def test_a_jpeg_s_size_is_read_from_its_frame_header() -> None:
    jpeg = (
        b"\xff\xd8"
        + b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        + b"\xff\xc0\x00\x11\x08\x04\xb0\x04\xb0\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    )
    assert applying.dimensions(jpeg) == (1200, 1200)
    assert applying.cover_rules(b"GIF89a") == "isn’t a JPEG or PNG image"


def test_the_library_s_own_folder_is_never_removed(tmp_path: Path) -> None:
    album(tmp_path)
    root = tmp_path / "Old"  # the album's files sit in the library's own folder
    p = params(root)
    for change in p["changes"]:
        change["path"]["to"] = "New/" + change["path"]["to"].split("/")[-1]
    result = applying.apply_album("", p, Slots())  # type: ignore[arg-type]
    assert result["state"] == "applied", result
    assert root.is_dir()
    assert sorted(x.name for x in root.iterdir()) == ["New"]


def strays(root: Path) -> None:
    """An audio file that fits no track of the album, its lyrics, a matched track's lyrics
    and a booklet."""
    folder = root / "Old"
    shutil.copyfile(AUDIO / "silence.mp3", folder / "d.mp3")
    (folder / "d.lrc").write_text("[00:00.00] d")
    (folder / "a.lrc").write_text("[00:00.00] a")
    (folder / "booklet.pdf").write_bytes(b"%PDF")


def test_audio_files_on_no_track_stay_where_they_are(tmp_path: Path) -> None:
    album(tmp_path)
    strays(tmp_path)
    before = snapshot(tmp_path)
    slots = Slots()
    result = applying.apply_album("Old", params(tmp_path), slots)  # type: ignore[arg-type]
    assert result["state"] == "applied", result
    assert sorted(x.name for x in (tmp_path / "Old").iterdir()) == ["d.lrc", "d.mp3"]
    assert sorted(x.name for x in (tmp_path / "New").iterdir()) == [
        "aaa.lrc",
        "aaa.mp3",
        "bbb.flac",
        "booklet.pdf",
        "ccc.ogg",
    ]
    records = sorted(slots.records.items(), reverse=True)
    done = [{**r, "id": n} for n, r in records]
    assert {o["outcome"] for o in applying.undo_records(done, {})} == {"undone"}
    assert snapshot(tmp_path) == before
    assert not (tmp_path / "New").exists()


def test_a_copy_leaves_out_audio_files_on_no_track(tmp_path: Path) -> None:
    album(tmp_path)
    strays(tmp_path)
    before = snapshot(tmp_path)
    copies = tmp_path / "Copies"
    p = params(tmp_path, mode="copy", target=str(copies))
    result = applying.apply_album("Old", p, Slots())  # type: ignore[arg-type]
    assert result["state"] == "applied", result
    assert sorted(x.name for x in (copies / "New").iterdir()) == [
        "aaa.lrc",
        "aaa.mp3",
        "bbb.flac",
        "booklet.pdf",
        "ccc.ogg",
    ]
    assert {k: v for k, v in snapshot(tmp_path).items() if not k.startswith("Copies/")} == before


def test_an_album_of_disc_folders_goes_into_one_folder_and_comes_back(tmp_path: Path) -> None:
    """Decision 0076: the files of CD1 and CD2 go into the album's new folder, numbered
    by disc, with each disc folder's other files; the emptied folders go, and Put back
    brings it all back."""
    for disc, names in (("CD1", ("a.mp3", "b.flac")), ("CD2", ("c.ogg",))):
        folder = tmp_path / "Old" / disc
        folder.mkdir(parents=True)
        for name in names:
            shutil.copyfile(AUDIO / name.replace(name[0], "silence", 1), folder / name)
    (tmp_path / "Old" / "CD1" / "booklet.pdf").write_bytes(b"%PDF")
    (tmp_path / "Old" / "back.jpg").write_bytes(b"\xff\xd8 back")
    before = snapshot(tmp_path)
    p = params(tmp_path, pieces=["CD1", "CD2"])
    p["changes"] = [
        {"file": "CD1/a.mp3", "tags": [], "path": {"from": "Old/CD1/a.mp3", "to": "New/1-01.mp3"}},
        {
            "file": "CD1/b.flac",
            "tags": [],
            "path": {"from": "Old/CD1/b.flac", "to": "New/1-02.flac"},
        },
        {"file": "CD2/c.ogg", "tags": [], "path": {"from": "Old/CD2/c.ogg", "to": "New/2-01.ogg"}},
    ]
    slots = Slots()
    result = applying.apply_album("Old", p, slots)  # type: ignore[arg-type]
    assert result["state"] == "applied", result
    assert (result["to"], result["pieces"]) == ("New", ["CD1", "CD2"])
    assert sorted(x.name for x in (tmp_path / "New").iterdir()) == [
        "1-01.mp3",
        "1-02.flac",
        "2-01.ogg",
        "back.jpg",
        "booklet.pdf",
    ]
    assert not (tmp_path / "Old").exists()
    records = sorted(slots.records.items(), reverse=True)
    done = [{**r, "id": n} for n, r in records]
    assert {o["outcome"] for o in applying.undo_records(done, {})} == {"undone"}
    assert snapshot(tmp_path) == before


def test_a_track_from_another_albums_folder_goes_with_its_album(tmp_path: Path) -> None:
    """Decision 0078: a change naming another folder takes the file from there; that
    folder and its own files stay."""
    album(tmp_path)
    other = tmp_path / "Quiet"
    other.mkdir()
    shutil.copyfile(AUDIO / "silence.mp3", other / "n2.mp3")
    shutil.copyfile(AUDIO / "silence.flac", other / "own.flac")
    p = params(tmp_path)
    p["changes"].append(
        {
            "file": "n2.mp3",
            "folder": "Quiet",
            "tags": [],
            "path": {"from": "Quiet/n2.mp3", "to": "New/n2.mp3"},
        }
    )
    result = applying.apply_album("Old", p, Slots())  # type: ignore[arg-type]
    assert result["state"] == "applied", result
    assert (tmp_path / "New" / "n2.mp3").is_file()
    assert sorted(x.name for x in other.iterdir()) == ["own.flac"]


def test_a_folder_of_two_albums_is_written_into_two_folders_and_put_back(
    tmp_path: Path,
) -> None:
    """Decision 0077: each album into its own folder, the folder's other files with the
    first, an audio file on neither's tracks left where it is; Put back undoes it all."""
    album(tmp_path)
    shutil.copyfile(AUDIO / "silence.mp3", tmp_path / "Old" / "memo.mp3")
    (tmp_path / "Old" / "booklet.pdf").write_bytes(b"%PDF")
    before = snapshot(tmp_path)
    p = params(tmp_path)
    p["changes"][2]["path"]["to"] = "Road/ccc.ogg"
    p["parts"] = [
        {"release": "wire", "cover": None, "files": ["a.mp3", "b.flac"]},
        {"release": "road", "cover": None, "files": ["c.ogg"]},
    ]
    slots = Slots()
    result = applying.apply_album("Old", p, slots)  # type: ignore[arg-type]
    assert result["state"] == "applied", result
    assert result["to"] == "New"
    assert [(a["to"], [f["name"] for f in a["files"]]) for a in result["also_to"]] == [
        ("Road", ["ccc.ogg"])
    ]
    assert sorted(x.name for x in (tmp_path / "New").iterdir()) == [
        "aaa.mp3",
        "bbb.flac",
        "booklet.pdf",
    ]
    assert sorted(x.name for x in (tmp_path / "Old").iterdir()) == ["memo.mp3"]
    records = sorted(slots.records.items(), reverse=True)
    done = [{**r, "id": n} for n, r in records]
    assert {o["outcome"] for o in applying.undo_records(done, {})} == {"undone"}
    assert snapshot(tmp_path) == before


def test_one_album_of_two_goes_beside_another_edition_and_not_the_artist(tmp_path: Path) -> None:
    """Decision 0108: a folder holding two albums, one of which the library has in another
    edition. The other's folder is free, though both are in the artist's."""
    old, new = tmp_path / "old", tmp_path / "new"
    album(old)
    (new / "Band" / "New").mkdir(parents=True)
    there = new / "Band" / "New" / "1.mp3"
    shutil.copyfile(AUDIO / "silence.mp3", there)
    media = MediaFile(str(there))
    media.mb_albumid = "another"
    media.save()
    p = params(old, target=str(new), mode="copy", place="copy")
    for change, home in zip(p["changes"], ("New", "New", "Road"), strict=True):
        change["path"]["to"] = f"Band/{home}/{change['path']['to'].rpartition('/')[2]}"
        change["tags"].append({"field": "mb_albumid", "from": None, "to": home.lower()})
    p["parts"] = [
        {"release": "new", "cover": None, "files": ["a.mp3", "b.flac"]},
        {"release": "road", "cover": None, "files": ["c.ogg"]},
    ]
    result = applying.apply_album("Old", p, Slots())  # type: ignore[arg-type]
    assert result["state"] == "applied", result
    assert (result["to"], [a["to"] for a in result["also_to"]]) == ("Band/New (2)", ["Band/Road"])
    assert sorted(f.name for f in (new / "Band").iterdir()) == ["New", "New (2)", "Road"]
    assert [f.name for f in (new / "Band" / "New").iterdir()] == ["1.mp3"]


def test_use_writes_the_tags_only_each_file_where_it_is(tmp_path: Path) -> None:
    """Decision 0079: Use writes the release's tags; names, folders and covers are Library's.
    A track in another album's folder (0078) is written there, and each folder written in is
    read again for the index."""
    album(tmp_path)
    other = tmp_path / "Other"
    other.mkdir()
    shutil.copyfile(AUDIO / "silence.mp3", other / "d.mp3")
    MediaFile(str(other / "d.mp3")).save()
    changes = [{**c, "path": None} for c in params(tmp_path)["changes"]]
    changes.append(
        {
            "file": "d.mp3",
            "folder": "Other",
            "tags": [{"field": "title", "from": None, "to": "ddd"}],
            "path": None,
        }
    )
    slots = Slots()
    result = applying.apply_album("Old", params(tmp_path, changes=changes, tags_only=True), slots)  # type: ignore[arg-type]
    assert result["state"] == "applied", result
    assert (result["to"], result["tags_only"], result["renamed"]) == ("Old", True, 0)
    assert sorted(p.name for p in (tmp_path / "Old").iterdir()) == sorted(NAMES)
    assert MediaFile(str(tmp_path / "Old" / "a.mp3")).title == "aaa"
    assert MediaFile(str(other / "d.mp3")).title == "ddd"
    assert [(r["folder"], sorted(f["name"] for f in r["files"])) for r in result["read"]] == [
        ("Old", sorted(NAMES)),
        ("Other", ["d.mp3"]),
    ]
    # Put back: the tags as they were, and the same folders read again.
    records = [{**r, "id": n} for n, r in sorted(slots.records.items(), reverse=True)]
    back = applying.undo_album(
        "Old",
        {
            "records": records,
            "images": {},
            "root": str(tmp_path),
            "read": ["Old", "Other"],
        },
        slots,  # type: ignore[arg-type]
    )
    assert all(r["outcome"] == "undone" for r in back["results"]), back
    assert MediaFile(str(tmp_path / "Old" / "a.mp3")).title == "a"
    assert MediaFile(str(other / "d.mp3")).title is None
    assert [r["folder"] for r in back["read"]] == ["Old", "Other"]


def test_use_of_an_album_of_disc_folders_reads_each_disc_folder(tmp_path: Path) -> None:
    """Decision 0076's disc folders keep their files until Rename (0079): Use writes each
    where it is, and reads each disc folder again."""
    for disc in ("CD1", "CD2"):
        (tmp_path / "Album" / disc).mkdir(parents=True)
        shutil.copyfile(AUDIO / "silence.mp3", tmp_path / "Album" / disc / "01.mp3")
    changes = [
        {"file": f"{disc}/01.mp3", "tags": [{"field": "disc", "from": None, "to": n}], "path": None}
        for n, disc in enumerate(("CD1", "CD2"), 1)
    ]
    slots: Any = Slots()
    result = applying.apply_album("Album", params(tmp_path, changes=changes, tags_only=True), slots)
    assert result["state"] == "applied", result
    assert MediaFile(str(tmp_path / "Album" / "CD2" / "01.mp3")).disc == 2
    assert [r["folder"] for r in result["read"]] == ["Album/CD1", "Album/CD2"]
