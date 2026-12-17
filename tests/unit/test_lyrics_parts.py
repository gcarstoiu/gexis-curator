# SPDX-License-Identifier: GPL-3.0-or-later
"""Lyrics' parts (Phase 17; decisions 0049; Finding 013): what counts as synced, what is
kept of LRCLIB's answer, and how apply writes lyrics files beside the tracks."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import mutagen.id3
from mediafile import MediaFile

from gexis_curator import lyrics
from gexis_curator.applying import Album, _one, undo_records

AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
SYNCED = "[00:00.10] first line\n[00:00.50] second line"


def test_synced_and_lines_only() -> None:
    assert lyrics.is_synced(SYNCED)
    assert not lyrics.is_synced("first line\n[00:01.00] second")
    assert not lyrics.is_synced("")
    enhanced = "[ar: Someone]\n[00:01.00] <00:01.00> word <00:01.50> two\n\n[00:02.00] next"
    assert lyrics.lines_only(enhanced) == "[00:01.00] word two\n[00:02.00] next"
    assert lyrics.last_time("[00:01.00] a\n[01:02.50] b") == 62.5


class Answer:
    def __init__(self, status: int, body: dict[str, Any] | None = None) -> None:
        self.status_code, self.body = status, body

    def json(self) -> dict[str, Any]:
        return self.body or {}


class Session:
    def __init__(self, *answers: Answer) -> None:
        self.answers = list(answers)
        self.asked: list[dict[str, Any]] = []

    def get(self, url: str, params: dict[str, Any], timeout: int) -> Answer:
        self.asked.append(params)
        return self.answers.pop(0)


def _track(tmp_path: Path, name: str = "silence.flac", **tags: Any) -> Path:
    path = tmp_path / name
    shutil.copyfile(AUDIO / name, path)
    media = MediaFile(str(path))
    media.title, media.artist, media.album = "Song", "Band", "Record"
    for field, value in tags.items():
        setattr(media, field, value)
    media.save()
    return path


def test_find_asks_with_the_album_then_without(tmp_path: Path) -> None:
    path = _track(tmp_path)
    session = Session(Answer(404), Answer(200, {"id": 7, "syncedLyrics": SYNCED}))
    found = lyrics.find(session, path)
    assert found == {"state": "synced", "id": 7, "text": SYNCED}
    assert session.asked[0]["album_name"] == "Record" and "album_name" not in session.asked[1]
    assert session.asked[0]["duration"] == 1


def test_synced_lyrics_longer_than_the_track_fall_back_to_plain(tmp_path: Path) -> None:
    path = _track(tmp_path)
    late = "[00:00.10] a\n[03:00.00] b"
    answer = {"id": 3, "syncedLyrics": late, "plainLyrics": "a\nb"}
    assert lyrics.find(Session(Answer(200, answer)), path)["state"] == "plain"
    assert lyrics.find(Session(Answer(200, {"id": 4, "instrumental": True})), path)["state"] == (
        "instrumental"
    )


def test_what_a_track_has(tmp_path: Path) -> None:
    plain = _track(tmp_path, lyrics="just words")
    assert lyrics._has(plain) == "plain"
    synced = _track(tmp_path, "silence.mp3", lyrics=SYNCED)
    assert lyrics._has(synced) == "synced"
    plain.with_suffix(".lrc").write_text(SYNCED + "\n")
    assert lyrics._has(plain) == "synced"


class Slots:
    """The slot client's undo calls, answered without a service."""

    def __init__(self) -> None:
        self.n = 0

    def call(self, name: str, payload: Any) -> Any:
        self.n += 1
        return self.n


def _album(tmp_path: Path) -> Album:
    return Album("x", {"job": 1, "library": 1}, Slots())  # type: ignore[arg-type]


def test_apply_writes_a_lyrics_file_and_undo_removes_it(tmp_path: Path) -> None:
    path = _track(tmp_path)
    album = _album(tmp_path)
    plan = {
        "source": path,
        "dest": path,
        "tags": [{"field": "lyrics", "from": None, "to": SYNCED}],
        "sidecars": [{"ext": ".lrc", "text": SYNCED + "\n"}],
    }
    _one(album, plan, None, False, False)
    side = path.with_suffix(".lrc")
    assert side.read_text() == SYNCED + "\n" and MediaFile(str(path)).lyrics == SYNCED
    # Never over a file already there.
    side.write_text("someone else's\n")
    _one(album, {**plan, "tags": []}, None, False, False)
    assert side.read_text() == "someone else's\n"
    side.unlink()
    _one(album, {**plan, "tags": []}, None, False, False)
    undo_records(list(reversed(album.done)), album.images)
    assert not side.exists()


def test_a_renamed_track_takes_its_lyrics_files(tmp_path: Path) -> None:
    path = _track(tmp_path)
    path.with_suffix(".lrc").write_text(SYNCED)
    path.with_suffix(".txt").write_text("words")
    album = _album(tmp_path)
    dest = tmp_path / "01 Song.flac"
    _one(album, {"source": path, "dest": dest, "tags": [], "sidecars": []}, None, False, False)
    assert dest.with_suffix(".lrc").read_text() == SYNCED
    assert dest.with_suffix(".txt").read_text() == "words"
    assert not path.with_suffix(".lrc").exists() and path.with_suffix(".lrc") in album.sidecars


def test_one_lyrics_frame_in_an_mp3(tmp_path: Path) -> None:
    path = _track(tmp_path, "silence.mp3")
    tags = mutagen.id3.ID3(str(path))  # type: ignore[no-untyped-call]
    tags.add(mutagen.id3.USLT(encoding=3, lang="eng", desc="", text="old one"))  # type: ignore[no-untyped-call]
    tags.add(mutagen.id3.USLT(encoding=3, lang="deu", desc="x", text="old two"))  # type: ignore[no-untyped-call]
    tags.save()
    album = _album(tmp_path)
    plan = {"source": path, "dest": path, "tags": [{"field": "lyrics", "from": None, "to": SYNCED}]}
    _one(album, plan, None, False, False)
    frames = mutagen.id3.ID3(str(path)).getall("USLT")  # type: ignore[no-untyped-call]
    assert [f.text for f in frames] == [SYNCED]
