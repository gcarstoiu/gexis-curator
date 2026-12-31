# SPDX-License-Identifier: GPL-3.0-or-later
"""A WMA file whose WM/Picture isn't written as it should be: mediafile's own reader looks for two
zero bytes past the end of the data, without end, and a check stood at the file for ever. The
picture is then one that can't be read, and costs itself only."""

import contextlib
import multiprocessing
import shutil
import sqlite3
import struct
import time
from pathlib import Path
from typing import Any

import mutagen
import pytest
from mutagen.asf import ASFByteArrayAttribute  # type: ignore[attr-defined]

from gexis_curator import library, media, scan

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


def attribute(data: bytes) -> Any:
    return ASFByteArrayAttribute(data)  # type: ignore[no-untyped-call]


JPEG = b"\xff\xd8\xff\xe0" + bytes(range(1, 200)) * 30
WHOLE = struct.pack("<bi", 3, len(JPEG)) + "image/jpeg".encode("utf-16-le") + bytes(4) + JPEG


@pytest.mark.parametrize(
    "picture",
    [
        pytest.param(WHOLE, id="as it should be"),
        pytest.param(WHOLE[:14], id="cut off"),
        pytest.param(JPEG, id="the bare JPEG"),
        pytest.param(struct.pack("<bi", 3, len(JPEG)) + b"image/jpeg\0\0" + JPEG, id="latin mime"),
    ],
)
def test_a_check_ends(tmp_path: Path, picture: bytes) -> None:
    shutil.copyfile(SILENCE / "silence.wma", tmp_path / "1.wma")
    song: Any = mutagen.File(tmp_path / "1.wma")
    song["WM/Picture"] = [attribute(picture)]
    song.save()
    params = {"root": str(tmp_path), "known": {}, "stale": []}
    worker = multiprocessing.get_context("spawn").Process(
        target=scan.read_folder, args=("", params, None), daemon=True
    )
    worker.start()
    worker.join(8)
    going = worker.is_alive()
    worker.kill()
    worker.join()
    assert not going, "still at one file of half a second after 8 seconds"


def test_a_picture_that_is_whole_is_read() -> None:
    mime, image, kind, desc = media.unpack_asf_image(WHOLE)
    assert (mime, image, kind, desc) == ("image/jpeg", JPEG, 3, "")


@pytest.mark.parametrize("picture", [WHOLE[:14], JPEG, b"", b"\x03"])
def test_a_picture_that_is_not_whole_says_so(picture: bytes) -> None:
    with pytest.raises(media.PictureUnreadable):
        media.unpack_asf_image(picture)


def test_the_file_is_read_without_its_picture(tmp_path: Path) -> None:
    shutil.copyfile(SILENCE / "silence.wma", tmp_path / "1.wma")
    song: Any = mutagen.File(tmp_path / "1.wma")
    song["Title"] = "One"
    song["WM/Picture"] = [attribute(JPEG)]
    song.save()
    read = scan.read_file(tmp_path / "1.wma")
    assert "error" not in read
    assert read["tags"]["title"] == "One"
    assert read["extra"]["unread"] == ["a picture"]


def test_a_file_that_never_comes_to_an_end_costs_itself_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whatever it is that stops in a file: the folder goes on with the others."""
    for name in ("1.wma", "2.wma"):
        shutil.copyfile(SILENCE / "silence.wma", tmp_path / name)
    real = scan.read_file

    def stuck(path: Path, opened: Any = None) -> dict[str, Any]:
        while path.name == "1.wma":
            pass
        return real(path, opened)

    monkeypatch.setattr(scan, "read_file", stuck)
    monkeypatch.setattr(media, "BASE", 0.5)
    params = {"root": str(tmp_path), "known": {}, "stale": []}
    began = time.monotonic()
    done = scan.read_folder("", params, None)  # type: ignore[arg-type]
    assert time.monotonic() - began < 10
    by = {f["name"]: f for f in done["files"]}
    assert "error" in by["1.wma"] and "error" not in by["2.wma"]
    # Not known to be damaged: the next check reads it once more, as one the disk didn't give.
    assert by["1.wma"]["read_v"] < scan.TRIED and "slow" not in by["1.wma"]
    assert by["1.wma"].get("wrong") is None
    conn = sqlite3.connect(":memory:")
    again = "SELECT " + library._AGAIN.replace("?", str(scan.READ_VERSION))
    for error, read_v, expected in (("x", scan.TRIED, 0), ("x", by["1.wma"]["read_v"], 1)):
        row = conn.execute(f"{again} FROM (SELECT ? AS error, ? AS read_v)", (error, read_v))
        assert row.fetchone()[0] == expected


def test_a_reader_that_swallows_the_first_alarm_is_ended_by_the_next(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Overlong is an OSError: a handler on its way may take it, and the file would stand."""
    monkeypatch.setattr(media, "BASE", 0.3)
    monkeypatch.setattr(media, "AGAIN", 0.3)
    began = time.monotonic()
    with pytest.raises(media.Overlong), media.within(0):
        with contextlib.suppress(OSError):
            while True:
                pass
        while True:
            pass
    assert time.monotonic() - began < 5


def test_no_alarm_comes_after_the_reading() -> None:
    import signal

    with media.within(0):
        pass
    assert signal.getitimer(signal.ITIMER_REAL)[0] == 0
