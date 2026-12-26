# SPDX-License-Identifier: GPL-3.0-or-later
"""Lyrics' parts (Phase 17; decisions 0049; Finding 013): what counts as synced, what is
kept of LRCLIB's answer, and how apply writes lyrics files beside the tracks."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import mutagen.id3
import pytest
from mediafile import MediaFile

from gexis_curator import lrc, lyrics
from gexis_curator.applying import Album, _one, undo_records

AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
SYNCED = "[00:00.10] first line\n[00:00.50] second line"


def test_synced_and_lines_only() -> None:
    assert lrc.is_synced(SYNCED)
    assert not lrc.is_synced("first line\n[00:01.00] second")
    assert not lrc.is_synced("")
    # Header lines above, an invisible first mark, or times written another way.
    assert lrc.is_synced("[ar:Someone]\n[ti: Song: Two]\r\n[#:]\n[offset:+0]\n\n" + SYNCED)
    assert lrc.is_synced("\ufeff" + SYNCED) and lrc.is_synced("[00:00:10] one\n[00:00,60] two")
    assert not lrc.is_synced("[ar: Someone]\n[Chorus: all]") and not lrc.is_synced("[Chorus]\nla")
    # Several timed lines, whatever else is beside them; one among plain lines is no synced text.
    for more in ("Song - Someone\n", "Title: Song\nArtist: Someone\n\n", "# checked\n"):
        assert lrc.is_synced(more + SYNCED)
    assert lrc.is_synced("[00:01.00] one\nuno\n[00:02.00] two\ndue\n[Chorus]\n[00:03.00] three")
    assert lrc.is_synced("[\u4f5c\u8bcd: someone]\n[00:01.00] one\n\0")
    assert not lrc.is_synced("[Verse 1: Someone]\nfirst line\n[Chorus]\n[00:01.00] second")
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


def test_synced_lyrics_in_a_txt_file_are_synced(tmp_path: Path) -> None:
    track = _track(tmp_path, lyrics="just words")
    track.with_suffix(".lrc").write_text("words in the wrong file\n")
    track.with_suffix(".txt").write_text(f"Song - Someone\n{SYNCED}\n")
    assert lyrics._has(track) == "synced"
    found = lrc.elsewhere(track, "just words", [])
    assert found == {"text": f"Song - Someone\n{SYNCED}", "from": "silence.txt"}


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_a_lyrics_file_with_header_lines(tmp_path: Path, encoding: str) -> None:
    track = _track(tmp_path)
    track.with_suffix(".lrc").write_text(f"[by: me]\n{SYNCED}\n", encoding=encoding)
    assert lyrics._has(track) == "synced"
    found = lrc.elsewhere(track, None, [])
    assert found == {"text": f"[by: me]\n{SYNCED}", "from": "silence.lrc"}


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
    _one(album, plan, None, False)
    side = path.with_suffix(".lrc")
    assert side.read_text() == SYNCED + "\n" and MediaFile(str(path)).lyrics == SYNCED
    # Never over a file already there.
    side.write_text("someone else's\n")
    _one(album, {**plan, "tags": []}, None, False)
    assert side.read_text() == "someone else's\n"
    side.unlink()
    _one(album, {**plan, "tags": []}, None, False)
    undo_records(list(reversed(album.done)), album.images)
    assert not side.exists()


def test_a_renamed_track_takes_its_lyrics_files(tmp_path: Path) -> None:
    path = _track(tmp_path)
    path.with_suffix(".lrc").write_text(SYNCED)
    path.with_suffix(".txt").write_text("words")
    album = _album(tmp_path)
    dest = tmp_path / "01 Song.flac"
    _one(album, {"source": path, "dest": dest, "tags": [], "sidecars": []}, None, False)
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
    _one(album, plan, None, False)
    frames = mutagen.id3.ID3(str(path)).getall("USLT")  # type: ignore[no-untyped-call]
    assert [f.text for f in frames] == [SYNCED]


def test_lyrics_that_are_not_in_the_tag_are_shown_from_where_they_are(tmp_path: Path) -> None:
    """The page marked a track as having lyrics, and showed none (rc.28 findings)."""
    path = _track(tmp_path, "silence.mp3")
    assert lrc.elsewhere(path, None, []) is None
    path.with_suffix(".txt").write_text("words\n")
    assert lrc.elsewhere(path, None, []) == {"text": "words", "from": path.stem + ".txt"}
    assert lrc.elsewhere(path, "in the tag", []) is None
    # Synced ones come first, over plain ones in the tag.
    frame = mutagen.id3.SYLT(  # type: ignore[no-untyped-call]
        encoding=3, lang="eng", format=2, type=1, text=[("One", 1000), ("Two", 62500)]
    )
    said = {"text": "[00:01.00] One\n[01:02.50] Two", "from": "SYLT"}
    assert lrc.elsewhere(path, "in the tag", [frame]) == said
    assert lrc.is_synced(said["text"])
    path.with_suffix(".lrc").write_text(SYNCED)
    found = lrc.elsewhere(path, "in the tag", [frame])
    assert found == {"text": SYNCED.strip(), "from": path.stem + ".lrc"}
    # Whatever the page marks, it has something to show for.
    for text, frames in ((None, []), ("a line", []), (None, [frame])):
        kind = lrc.held(path, text, bool(frames))
        assert bool(kind) == bool(lrc.elsewhere(path, text, frames) or text)


def test_a_frame_of_syllables_reads_as_lines(tmp_path: Path) -> None:
    pieces = [("\nThe ", 1000), ("wa", 1200), ("ter", 1400), ("\nkeeps", 2000)]
    frame = mutagen.id3.SYLT(  # type: ignore[no-untyped-call]
        encoding=3, lang="eng", format=2, type=1, text=pieces
    )
    found = lrc.elsewhere(tmp_path / "x.mp3", None, [frame])
    assert found is not None and found["text"] == "[00:01.00] The water\n[00:02.00] keeps"
