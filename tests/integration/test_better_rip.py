# SPDX-License-Identifier: GPL-3.0-or-later
"""Other recordings the user put in the place of a copy, under the same names: the Undo of the
copy took them for copies that went bad and deleted them, and they were nowhere else. A copy that
did go bad goes, and so does one whose audio a write of the curator's changed."""

from __future__ import annotations

import json
import random
import struct
from pathlib import Path
from typing import Any

import pytest
from copies_for_tests import picture
from loose_for_tests import begun, idle, single
from mediafile import MediaFile
from test_one_undo import ALBUMS, WHOLE, files
from test_undo import ClientMaker, snapshot
from test_undo_along import Curator, along

from gexis_curator import plays, undoing, writing
from gexis_curator.apply import APPLY_KEY, _together


@pytest.fixture
def curator(aiohttp_client: ClientMaker, tmp_path: Path) -> Curator:
    return Curator(aiohttp_client, tmp_path)


def noise(seed: int, seconds: float = 1) -> bytes:
    """A recording like no other."""
    data = random.Random(seed).randbytes(round(16000 * seconds) // 2 * 2)
    head = b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000, 2, 16)
    body = head + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def song(path: Path, title: str, track: int, seed: int, **tags: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(noise(seed))
    media = MediaFile(str(path))
    media.title, media.album, media.track, media.year = title, "Tide", track, 2001
    media.artist = media.albumartist = "Band"
    media.mb_albumid = "rel-Tide"
    for field, value in tags.items():
        setattr(media, field, value)
    media.save()


def sound(path: Path) -> str:
    return writing.examine(path).digest


def broken(path: Path, how: str) -> None:
    data = path.read_bytes()
    if how == "short":
        path.write_bytes(data[: len(data) * 2 // 3])
    elif how == "nothing":
        path.write_bytes(b"")
    else:
        path.write_bytes(bytes(len(data)))


async def copied(curator: Curator) -> int:
    old = curator.music / "old" / "tide"
    for n in (1, 2, 3):
        song(old / f"{n}.wav", f"Song {n}", n, n)
        (old / f"{n}.lrc").write_text(f"[00:01.00]La {n}")
    (old / "cover.jpg").write_bytes(picture(300, "red"))
    (old / "Scans").mkdir()
    (old / "Scans" / "back.jpg").write_bytes(picture(300, "blue"))
    await curator.up()
    await curator.add("copy", "old", "new")
    return await curator.write(1, "tide", album={"genre": "Folk"})


OTHER = "is other music than its original in {}, so it stays."


@pytest.mark.parametrize("later", [False, True], ids=["nothing later", "edited later"])
@pytest.mark.parametrize("better", [(2,), (1, 2, 3)], ids=["one", "all"])
async def test_a_better_recording_in_the_place_of_a_copy_stays(
    curator: Curator, better: tuple[int, ...], later: bool
) -> None:
    job = await copied(curator)
    old, new = curator.music / "old" / "tide", curator.music / "new" / "tide"
    before = snapshot(old)
    for n in better:
        song(new / f"{n}.wav", f"Song {n}", n, 90 + n, comments="my own")
    mine = {n: (sound(new / f"{n}.wav"), (new / f"{n}.wav").read_bytes()) for n in better}
    await curator.ask("2/scan", {})
    await curator.idle()
    if later:
        await curator.write(2, "tide", album={"comments": "typed"})
        said = await curator.question(job, "tide")
        pressed = await curator.press(job, said["seen"], "tide")
        await curator.idle()
        came = curator.came(pressed["job"]["id"])["tide"]
    else:
        came = (await curator.undo(job, "tide"))["tide"]
    left = f"2.wav {OTHER.format(old)}"
    if len(better) > 1:
        left = (
            f"1.wav, 2.wav and 3.wav are other music than their originals in {old}, so they stay."
        )
    assert (came["state"], came["left"]) == ("partly undone", [left])
    assert {n: (sound(new / f"{n}.wav"), (new / f"{n}.wav").read_bytes()) for n in better} == mine
    # The cover stays with them, and the lyrics of those that do.
    stays = {"cover.jpg", *(f"{n}.{kind}" for n in better for kind in ("wav", "lrc"))}
    assert set(snapshot(new)) == stays
    assert snapshot(old) == before
    found = curator.client.app[APPLY_KEY].libraries.album(2, "tide") or {}
    assert [f["name"] for f in found["files"]] == [f"{n}.wav" for n in better]


@pytest.mark.parametrize("later", [False, True], ids=["nothing later", "edited later"])
@pytest.mark.parametrize("how", ["short", "nothing", "zeros"])
async def test_a_copy_that_went_bad_goes(curator: Curator, how: str, later: bool) -> None:
    job = await copied(curator)
    old, new = curator.music / "old" / "tide", curator.music / "new" / "tide"
    before = snapshot(old)
    if later:
        await curator.write(2, "tide", album={"comments": "typed"})
    broken(new / "2.wav", how)
    came = await pressed(curator, job)
    assert came["state"] in ("undone", "partly undone"), came
    assert not any("other music" in said for said in came["left"])
    assert not (new / "2.wav").exists() and not new.exists()
    assert snapshot(old) == before


async def pressed(curator: Curator, job: int) -> dict[str, Any]:
    said = await curator.question(job, "tide")
    began = await curator.press(job, said["seen"], "tide")
    await curator.idle()
    return dict(curator.came(began["job"]["id"])["tide"])


async def test_a_copy_whose_audio_the_curator_changed_goes(curator: Curator) -> None:
    """As an earlier version's write of its tags could: its record has what the file was after."""
    job = await copied(curator)
    new = curator.music / "new" / "tide"
    edit = await curator.write(2, "tide", album={"comments": "typed"})
    conn, path = curator.jobs.conn, new / "2.wav"
    song(path, "Song 2", 2, 77, comments="typed")
    [(number, kept)] = conn.execute(
        "SELECT id, detail FROM undo WHERE job_id = ? AND path_before = ?", (edit, str(path))
    ).fetchall()
    original = sound(curator.music / "old" / "tide" / "2.wav")
    whole = {"digest": original, "sha_before": "0" * 64, "sha_after": undoing.sha_of(path)}
    detail = {k: v for k, v in json.loads(kept).items() if k != "in_place"} | whole
    conn.execute("UPDATE undo SET detail = ? WHERE id = ?", (json.dumps(detail), number))
    came = await pressed(curator, job)
    assert not any("other music" in said for said in came["left"])
    assert not new.exists()


@pytest.mark.parametrize("later", [False, True], ids=["nothing later", "edited later"])
@pytest.mark.parametrize("bad", [False, True], ids=["better", "damaged"])
async def test_one_album_of_a_mixed_folder(
    aiohttp_client: ClientMaker, tmp_path: Path, later: bool, bad: bool
) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    job = await away.went(albums=WHOLE, singles=single("albums", 3, 4))
    there = files(away)
    first, second, _ = sorted(name for name in there if name.startswith(ALBUMS["A"]))
    path = away.new / first
    if bad:
        path.write_bytes(b"")
    else:
        where, data = writing.layout(path), bytearray(path.read_bytes())
        # In its frames' own data, so that it plays.
        at = where.start + (where.end - where.start) // 2
        data[at : at + 8] = bytes(b ^ 0x55 for b in data[at : at + 8])
        path.write_bytes(bytes(data))
    mine = path.read_bytes()
    if later:
        other = {Path(second).name: {"lyrics": "mine"}}
        given = {"folders": [ALBUMS["A"]], "album": {}, "tracks": other, "write": True}
        answer = await away.client.post(f"/api/libraries/{away.home}/edit", json=given)
        assert answer.status == 202, await answer.json()
        await idle(away.client)
    _, result = await along(away, job, ALBUMS["A"])
    left = {name: data for name, data in there.items() if not name.startswith(ALBUMS["A"])}
    if not bad:
        left[first] = mine
        assert result["left"] == [f"{path.name} {OTHER.format(away.old / 'Many')}"]
    assert files(away) == left


def test_what_is_shown_to_be_damaged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original, copy = tmp_path / "1.wav", tmp_path / "2.wav"
    song(original, "Song 1", 1, 1)

    def bad() -> bool:
        return undoing.went_bad(copy, original, undoing.Read())

    data = noise(1)
    # What is left of it is its original's, and it stops early.
    copy.write_bytes(data[: len(data) // 2])
    assert bad()
    # The user's own stops early, too: it may be the only one there is.
    copy.write_bytes(noise(2)[: len(data) // 2])
    assert not bad()
    # It plays from beginning to end, made from its original or not.
    copy.write_bytes(noise(2))
    assert not bad()
    at = len(data) // 2
    copy.write_bytes(data[:at] + bytes(range(100)) + data[at + 100 :])
    assert not bad()
    # As one of a format whose checksum tells.
    wrong = {"kind": "checksum", "plays": True}
    monkeypatch.setattr(plays, "whole", lambda *_: wrong)
    assert bad()
    monkeypatch.setattr(plays, "whole", lambda *_: dict(plays.NOT_OPENED))
    copy.write_bytes(b"not music")
    assert bad()


def test_an_error_of_the_disk_deletes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original, copy = tmp_path / "1.wav", tmp_path / "2.wav"
    song(original, "Song 1", 1, 1)
    song(copy, "Song 1", 1, 2)

    def fails(*_: Any) -> Any:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(plays, "whole", fails)
    with pytest.raises(OSError, match="Input/output"):
        undoing.went_bad(copy, original, undoing.Read())


def test_many_are_said_once() -> None:
    notes = [f"{n}.wav {OTHER.format('/old/tide')}" for n in range(1, 6)]
    assert _together(["another", *notes]) == [
        "another",
        "5 files are other music than their originals in /old/tide, so they stay.",
    ]
    assert _together(notes[:1]) == notes[:1]
