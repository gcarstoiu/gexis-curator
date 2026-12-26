# SPDX-License-Identifier: GPL-3.0-or-later
"""A disk that doesn't tell capitals apart, as many USB disks and shares don't: Rename corrects
them, a cover saved there stays, and what is known of the artist's other albums goes along.
Such a disk is mounted in a namespace of its own, where this system lets a user have one, and
the tests run again there; elsewhere they are left out, but for those that need none."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from mediafile import MediaFile
from test_unread import SILENCE, ClientMaker, posted, said, service

from gexis_curator import applying, capitals, writing
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.library import SERVICE_KEY
from gexis_curator.proposals import MATCH_KEY

DISK = "CURATOR_TEST_FOLDS"
MOUNTED = """mount -t tmpfs -o size=60m,casefold tmpfs "$0" && mkdir "$0/x" && chattr +F "$0/x"
[ $? = 0 ] || exit 77
exec "$@"
"""


def test_on_such_a_disk(tmp_path: Path) -> None:
    if DISK in os.environ or shutil.which("unshare") is None or shutil.which("chattr") is None:
        pytest.skip("runs the others")
    at = tmp_path / "disk"
    at.mkdir()
    tests = ["pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp_path / 'inside'}"]
    ran = subprocess.run(
        ["unshare", "-rm", "sh", "-c", MOUNTED, str(at), sys.executable, "-m", *tests, __file__],
        env={**os.environ, DISK: str(at / "x"), "PYTEST_ADDOPTS": ""},
        capture_output=True,
        text=True,
    )
    if ran.returncode in (1, 77) and "passed" not in ran.stdout and "failed" not in ran.stdout:
        pytest.skip(f"no such disk can be had here: {ran.stderr[-200:]}")
    assert ran.returncode == 0, ran.stdout[-5000:]


@pytest.fixture
def folding() -> Iterator[Path]:
    if DISK not in os.environ:
        pytest.skip("needs a disk that doesn't tell capitals apart")
    disk = Path(os.environ[DISK])
    (disk / "share").mkdir()
    yield disk / "share"
    for left in disk.iterdir():
        shutil.rmtree(left)


def album(folder: Path, title: str = "Tide", artist: str = "The Band") -> None:
    folder.mkdir(parents=True)
    for n in (1, 2):
        path = folder / f"{n:02d} song {n}.mp3"
        shutil.copyfile(SILENCE / "silence.mp3", path)
        media = MediaFile(str(path))
        media.title, media.album, media.artist = f"Song {n}", title, artist
        media.albumartist, media.year, media.track = artist, 2001, n
        media.save()


def names(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class Slots:
    """The service's side, which keeps the records."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def call(self, name: str, payload: Any) -> Any:
        if name == "undo.keep":
            self.records.append({**payload, "state": "kept", "id": len(self.records)})
            return len(self.records) - 1
        if name == "undo.written":
            record = self.records[payload["id"]]
            detail = record["detail"] | payload["detail"]
            record.update(state="written", path_after=payload["path_after"], detail=detail)
        if name == "undo.marked":
            for one in payload:
                self.records[one["id"]]["state"] = one["outcome"]
        return None

    def open(self) -> list[dict[str, Any]]:
        return [r for r in reversed(self.records) if r["state"] in ("kept", "written")]

    def undone(self) -> list[Any]:
        images = {k: v for r in self.records for k, v in (r.get("images") or {}).items()}
        out = applying.undo_records(self.open(), images)
        return [r for r in out if r["outcome"] != "undone"]


def renamed(root: Path, to: str, **more: Any) -> dict[str, Any]:
    changes = [
        {
            "file": f"0{n} song {n}.mp3",
            "tags": [],
            "path": {"from": "", "to": f"{to}/0{n} Song {n}.mp3"},
        }
        for n in (1, 2)
    ]
    return {
        "job": 1,
        "library": 1,
        "root": str(root),
        "target": str(root),
        "mode": "inplace",
        "changes": changes,
        "release": None,
        "cover_file": None,
        **more,
    }


def test_a_list_is_corrected_once_and_by_the_name_it_has(folding: Path) -> None:
    """Found under both ways to write its folder, it was corrected by its old one, or twice: what
    was written to it later wasn't known for the same file's, and Undo left it as it was."""
    old = folding / "the band" / "2001 - tide"
    album(old)
    (old / "all.m3u").write_text("01 song 1.mp3\n02 song 2.mp3\n")
    slots = Slots()
    given = renamed(folding, "The Band/2001 - Tide")
    done = applying.apply_album("the band/2001 - tide", given, slots)  # type: ignore[arg-type]
    assert done["state"] == "applied" and done["lists"] == 1, done
    [record] = [r for r in slots.records if r["action"] == "file"]
    new = folding / "The Band" / "2001 - Tide" / "all.m3u"
    assert record["path_before"] == record["path_after"] == str(new)
    assert new.read_text() == "01 Song 1.mp3\n02 Song 2.mp3\n"
    assert not slots.undone()
    assert (old / "all.m3u").read_text() == "01 song 1.mp3\n02 song 2.mp3\n"


def test_capitals_are_corrected_and_come_back(folding: Path) -> None:
    album(folding / "the band" / "2001 - tide")
    (folding / "the band" / "artist.jpg").write_bytes(b"picture")
    (folding / "the band" / "2001 - tide" / "Scans").mkdir()
    (folding / "the band" / "2001 - tide" / "Scans" / "back.jpg").write_bytes(b"back")
    before, slots = names(folding), Slots()
    given = renamed(folding, "The Band/2001 - Tide")
    out = applying.apply_album("the band/2001 - tide", given, slots)  # type: ignore[arg-type]
    assert out["state"] == "applied", out
    assert out["to"] == "The Band/2001 - Tide"
    assert sorted(names(folding)) == [
        "The Band/2001 - Tide/01 Song 1.mp3",
        "The Band/2001 - Tide/02 Song 2.mp3",
        "The Band/2001 - Tide/Scans/back.jpg",
        "The Band/artist.jpg",
    ]
    assert slots.undone() == [] and names(folding) == before


def test_a_stop_at_any_name_in_between_is_put_right(folding: Path) -> None:
    album(folding / "the band" / "2001 - tide")
    before = names(folding)

    class Off(BaseException):
        pass

    real, stop, n = os.rename, 0, 1
    while stop < n:
        stop, n = stop + 1, 0

        def rename(one: Any, other: Any, stop: int = stop) -> None:
            nonlocal n
            n += 1
            if n >= stop:
                raise Off  # nothing is done after it, not even what puts a failure right
            real(one, other)

        slots = Slots()
        given = renamed(folding, "The Band/2001 - Tide")
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(os, "rename", rename)
            try:
                applying.apply_album("the band/2001 - tide", given, slots)  # type: ignore[arg-type]
            except Off:
                n = stop + 1  # there may be more
            else:
                break
        again = {**given, "begun": slots.open(), "images": {}}
        out = applying.apply_album("the band/2001 - tide", again, slots)  # type: ignore[arg-type]
        assert out["state"] == "applied", (stop, out)
        assert sorted(names(folding)) == [
            f"The Band/2001 - Tide/0{k} Song {k}.mp3" for k in (1, 2)
        ], stop
        assert slots.undone() == [] and names(folding) == before, stop
    assert stop == 9  # two files, the album's folder and the artist's, two renames each


def test_another_file_of_that_name_is_still_in_the_way(folding: Path) -> None:
    one, other = folding / "one.mp3", folding / "Two.mp3"
    one.write_bytes(b"1")
    other.write_bytes(b"2")
    assert not writing.itself(one, folding / "two.mp3")
    with pytest.raises(FileExistsError):
        writing.move(one, folding / "two.mp3")
    assert writing.itself(other, folding / "two.mp3")
    writing.move(other, folding / "two.mp3")
    assert names(folding) == {"one.mp3": b"1", "two.mp3": b"2"}


def test_a_cover_saved_over_one_in_other_capitals_stays(folding: Path) -> None:
    album(folding / "Tide")
    (folding / "Tide" / "Cover.jpg").write_bytes(b"old")
    before, slots = names(folding), applying.Album("Tide", {"job": 1, "library": 1}, Slots())  # type: ignore[arg-type]
    applying._cover_file(slots, folding / "Tide" / "cover.jpg", b"new")
    assert (folding / "Tide" / "cover.jpg").read_bytes() == b"new"
    assert slots.slots.undone() == []  # type: ignore[attr-defined]
    assert names(folding) == before


async def test_the_artists_other_albums_stay_as_they_are_known(
    aiohttp_client: ClientMaker, folding: Path
) -> None:
    old = folding / "old"
    album(old / "the band" / "2001 - tide")
    album(old / "the band" / "2002 - Ebb", "Ebb")
    before = names(old)
    client = await service(aiohttp_client, folding.parent, "inplace")
    app = client.app
    proposals, libraries = app[MATCH_KEY].proposals, app[SERVICE_KEY].libraries
    other = "the band/2002 - Ebb"
    asked: dict[str, Any] = {"folders": [other], "album": {"genre": "Rock"}}
    assert (await posted(client, "/api/libraries/1/edit", asked))[0] == 202
    found = proposals.find(1, other)
    assert found is not None
    assert (await posted(client, f"/api/proposals/{found['id']}/apply", {}))[0] == 202
    said_before = await said(client, f"/api/libraries/1/album/changes?folder={other}")
    assert len(said_before["changes"]) == 1, said_before
    asked = {"folders": ["the band/2001 - tide"], "album": {}, "rename": True}
    status, out = await posted(client, "/api/libraries/1/edit", asked)
    assert status == 202
    there = ["The Band/2001 - Tide", "The Band/2002 - Ebb"]
    assert libraries.folders(1) == there
    assert {p["folder"] for p in proposals.briefs(1)} == set(there)
    changes = await said(client, f"/api/libraries/1/album/changes?folder={there[1]}")
    assert [c["job"] for c in changes["changes"]] == [c["job"] for c in said_before["changes"]]
    job = changes["changes"][0]["job"]
    body = {"folder": there[1]}
    assert (await posted(client, f"/api/jobs/{job}/undo", body))[0] == 202
    assert (await posted(client, f"/api/jobs/{out['job']['id']}/undo", {}))[0] == 202
    assert names(old) == before
    assert libraries.folders(1) == ["the band/2001 - tide", "the band/2002 - Ebb"]


def test_only_what_the_disk_takes_for_one_is_carried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    known = ["the band/A", "the band/A/CD1", "Other", "Gone"]
    found = ["The Band/A", "The Band/A/CD1", "Other", "New"]
    assert capitals.changed(known, found, tmp_path) == {}
    # Two folders, one of which the music has left, are two.
    for folder in (*known, *found):
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
    assert capitals.changed(known, found, tmp_path) == {}
    monkeypatch.setattr(capitals, "_is_one", lambda one, _other: "Gone" not in str(one))
    assert capitals.changed(known, found, tmp_path) == {
        "the band": "The Band",
        "the band/A": "The Band/A",
        "the band/A/CD1": "The Band/A/CD1",
    }
    assert capitals.changed(known, known, tmp_path) == {}


async def test_what_was_written_before_and_since_can_all_be_undone(
    aiohttp_client: ClientMaker, folding: Path
) -> None:
    """The artist's folder in other capitals: the records of before are of the same files, so
    that each change can be undone, also from under a later one."""
    old = folding / "old"
    album(old / "the band" / "2001 - tide")
    album(old / "the band" / "2002 - Ebb", "Ebb")
    (old / "the band" / "2001 - tide" / "cover.jpg").write_bytes(b"cover")
    before = names(old)
    client = await service(aiohttp_client, folding.parent, "inplace")
    libraries = client.app[SERVICE_KEY].libraries

    async def edited(folder: str, **more: Any) -> int:
        asked = {"folders": [folder], "album": {}, **more}
        status, out = await posted(client, "/api/libraries/1/edit", asked)
        assert status == 202, out
        return int((await jobs_of(folder))[0])

    async def jobs_of(folder: str) -> list[int]:
        """The changes of an album by the name it has now."""
        at = next(f for f in libraries.folders(1) if f.casefold() == folder.casefold())
        found = await said(client, f"/api/libraries/1/album/changes?folder={at}")
        return [c["job"] for c in found["changes"]]

    async def undone(job: int) -> None:
        status, out = await posted(client, f"/api/jobs/{job}/undo", {})
        assert status == 202, (job, out)
        [unit] = client.app[SCHEDULER_KEY].jobs.results(int(out["job"]["id"]))
        assert unit["result"]["state"] == "undone", (job, unit)

    tide, ebb = "the band/2001 - tide", "the band/2002 - Ebb"
    first = [await edited(f, album={"genre": "Rock"}, write=True) for f in (tide, ebb)]
    renamed_by = await edited(tide, rename=True)
    assert libraries.folders(1) == ["The Band/2001 - Tide", "The Band/2002 - Ebb"]
    tide, ebb = libraries.folders(1)
    assert (old / tide / "cover.jpg").read_bytes() == b"cover"
    then = [await edited(f, album={"genre": "Jazz"}, write=True) for f in (tide, ebb)]
    assert await jobs_of(tide) == [then[0], renamed_by, first[0]]
    assert await jobs_of(ebb) == [then[1], first[1]]
    for job in (first[1], renamed_by, first[0], then[1], then[0]):
        await undone(job)
    assert names(old) == before
    assert libraries.folders(1) == ["the band/2001 - tide", "the band/2002 - Ebb"]
    assert await jobs_of(tide) == await jobs_of(ebb) == []


async def test_accents_stored_the_other_way_are_put_right_once(
    aiohttp_client: ClientMaker, folding: Path
) -> None:
    """Such a disk takes both ways of storing an accent for one name, and keeps the one it had:
    the album was to be renamed again after each Rename (the review of release candidate 31)."""
    apart, whole = "Zoe\N{COMBINING ACUTE ACCENT}", "Zo\N{LATIN SMALL LETTER E WITH ACUTE}"
    for title in ("Tide", "Ebb"):
        album(folding / "old" / apart / f"2001 - {title}", title, apart)
    (folding / "old" / apart / "artist.jpg").write_bytes(b"picture")
    before = names(folding / "old")
    client = await service(aiohttp_client, folding.parent, "inplace")
    ask = "/api/libraries/1"

    async def to_rename() -> dict[str, bool]:
        listed = (await said(client, f"{ask}/albums"))["albums"]
        return {row["folder"]: row["rename"] for row in listed}

    first = await to_rename()
    assert all(first.values()) and len(first) == 2
    status, out = await posted(
        client, f"{ask}/edit", {"folders": list(first), "album": {}, "rename": True}
    )
    assert status == 202
    assert os.listdir(folding / "old") == [whole]
    assert set((await to_rename()).values()) == {False}
    await posted(client, f"{ask}/scan", {})
    now = await to_rename()
    assert set(now.values()) == {False} and all(f.startswith(f"{whole}/") for f in now)
    status, _ = await posted(client, f"/api/jobs/{out['job']['id']}/undo", {})
    assert status == 202 and names(folding / "old") == before
