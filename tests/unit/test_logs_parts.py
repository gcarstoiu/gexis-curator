# SPDX-License-Identifier: GPL-3.0-or-later
"""The log's cleaning, entries, reading and keeping (decision 0061)."""

import errno
import io
import logging
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from gexis_curator import logs
from gexis_curator.keys import hide
from gexis_curator.limits import own


def cleaned(text: str, names: tuple[str, ...] = ()) -> str:
    cleaner = logs.Cleaner()
    cleaner.set_roots([("/mnt/user/Music", "<library 1>"), ("/config", "<data>")])
    return cleaner.text(text, names)


def test_folders_paths_and_addresses_are_blanked() -> None:
    assert cleaned("[Errno 13] Permission denied: '/mnt/user/Music/A B/01.flac'") == (
        "[Errno 13] Permission denied: '<library 1>/…'"
    )
    assert cleaned("read /config") == "read <data>"
    # An unquoted path may hold spaces: it is blanked to the line's end.
    assert cleaned("at /mnt/user/Music/A B/01.flac now\nnext") == "at <library 1>/…\nnext"
    assert cleaned("no file /srv/other/x.mp3 here") == "no file <path> here"
    # Nor does an apostrophe end one, or a quote within a quoted one (rc.27 findings).
    file = "/mnt/user/Music/It's A/I've B.mp3"
    assert cleaned(f"reading {file}: {file}: can't sync") == "reading <library 1>/…: can't sync"
    assert cleaned(f'gone: "{file}"') == 'gone: "<library 1>/…"'
    assert cleaned("gone: '/mnt/user/Music/The Boys' Own/x.mp3'") == "gone: '<library 1>/…'"
    assert cleaned("listing /mnt/user/Music/Can't Stop") == "listing <library 1>/…"
    # Another folder whose name starts as the library's does, and one no longer known.
    assert cleaned("/mnt/user/Music 2/A Band/x.mp3: gone") == "<path>: gone"
    assert cleaned("/mnt/user/Old Songs/It's/x y.mp3: gone") == "<path>: gone"
    assert cleaned("url: /release/1?inc=a (Caused by X)") == "url: <path> (Caused by X)"
    assert cleaned("in ~/music/x") == "in <path>"
    assert cleaned("sent to https://user:pw@gotify.lan:8080/message?token=abc") == (
        "sent to https://gotify.lan:8080"
    )
    assert cleaned("from 192.168.1.20 and fe80::1c2:3d and 2001:db8:0:0:0:0:2:1") == (
        "from <ip> and <ip> and <ip>"
    )
    assert cleaned("mail me@example.com") == "mail <email>"


def test_quoted_text_and_keys_are_blanked_but_the_curators_words_stay() -> None:
    hide("sekrit-key-1234")
    assert (
        cleaned("KeyError: 'Some Album' with \"Another\"") == "KeyError: '<text>' with \"<text>\""
    )
    assert cleaned("key sekrit-key-1234 refused") == "key [key] refused"
    kept = "GET /api/libraries/{id}/album · 200 · 3 ms; MusicBrainz couldn't be reached at 12:30:05"
    assert cleaned(kept) == kept
    assert cleaned("version 0.1.0 of 1.2.3") == "version 0.1.0 of 1.2.3"


def test_names_are_blanked_wherever_they_stand_but_never_inside_a_placeholder() -> None:
    text = "Some Artist's album SOME ALBUM, at '/mnt/user/Music/x', in the library"
    assert cleaned(text, ("Some Artist", "Some Album", "library", "x")) == (
        "<name>'s album <name>, at '<library 1>/…', in the <name>"
    )
    assert logs.parts_of("Artist/2020 - Album") == [
        "Artist/2020 - Album",
        "Artist",
        "2020 - Album",
        "Artist",
        "2020",
        "Album",
    ]


def test_what_reasons_name_is_blanked() -> None:
    """What the log of release candidate 30 kept of names: a file named in a reason, the parts
    of a path the album's own names left, a name of two letters, and one that is also part of
    a word. Every name here is made up."""
    assert cleaned("not written: 01 Paper kites.mp3 is already in <library 1>/…") == (
        "not written: <file> is already in <library 1>/…"
    )
    there = "The same release is already in the library, in {}, so the album stays where it is."
    said = there.format("Kite Season/2009 - A kite on the line")
    assert cleaned(said, ("Kite Season",)) == there.format("<name>/…")
    assert cleaned(there.format("QZ/Tide & Others"), ("QZ", "Tide")) == there.format("<name>/…")
    assert cleaned("the tides rose; Tide is gone", ("Tide",)) == "the tides rose; <name> is gone"
    kept = "3 files changed where they are (7 s reading), cover.jpg among them"
    assert cleaned(kept) == kept


NAMES = (
    "03 Snark Broken (Wumpus Mix).flac",
    "01 - Snark: Hunt.mp3",
    "Snark Hunt (Live) (2003 Remaster).flac",
    "Snark [Live].flac",
    "Snark “Hunt”.flac",
    "Snark 'Hunt' (Live) .m4a",
    "Grobnitz/Frumious/Snark.flac",
    "02 TypeError: Snark (Wumpus).ogg",
    "Snark: Hunt (Live).lrc",
)


@pytest.mark.parametrize("name", NAMES)
def test_a_files_whole_name_is_blanked_whatever_is_in_it(name: str) -> None:
    head = "Job 5 (edit), album 41: "
    for said, left in (
        (
            head + "left as they are: {} can’t be read (UnreadableFileError), so the album can’t.",
            head + "left as they are: <file> can’t be read (UnreadableFileError), so the album"
            " can’t.",
        ),
        (head + "failed: ValueError: {}: broken", head + "failed: ValueError: <file>: broken"),
        ("{} is already in the folder", "<file> is already in the folder"),
        ("“{}” changed since", "“<file>” changed since"),
        (
            "[Errno 2] No such file or directory: '{}'",
            "[Errno 2] No such file or directory: '<file>'",
        ),
        (
            "Job 5 finished: edit 3 albums, 1 worked out, 3 failed (2 failed: {}: it can’t be"
            " read as music, 1 failed: the disk gave an error)",
            "Job 5 finished: edit 3 albums, 1 worked out, 3 failed (2 failed: <file>: it can’t be"
            " read as music, 1 failed: the disk gave an error)",
        ),
    ):
        assert cleaned(said.format(name)) == left
        # With the names the entry is about, and once more: as an entry of before is cleaned.
        assert cleaned(said.format(name), ("Snark", "Snark Hunt", "Wumpus Mix", name)) == left
        assert logs.mended(left) == left


def test_what_an_entry_of_before_kept_of_a_files_name_is_taken_out() -> None:
    head = "Job 5 (edit), album 41: left as they are: "
    for kept in ("03 Snark Broken (<file>", "01 - Snark: <file>", "<name> [Live] (<file>"):
        assert logs.mended(f"{head}{kept} can’t be read") == f"{head}<file> can’t be read"
    assert logs.mended("“Snark “Hunt”.flac” changed since") == "“<file>” changed since"
    said = "3 files changed where they are (7 s reading), cover.jpg among them"
    assert logs.mended(said) == said


def test_the_users_own_servers_arent_named() -> None:
    cleaner = logs.Cleaner(own=lambda: ["gotify.example.net", "10.0.0.7"])
    assert cleaner.text("gotify.example.net didn’t answer a request") == (
        "<your server> didn’t answer a request"
    )
    assert cleaner.text("sent to https://gotify.example.net:8080/message") == (
        "sent to https://<your server>"
    )
    assert cleaner.text("my.gotify.example.net.org") == "my.gotify.example.net.org"
    assert [h for h in ("lrclib.net", "assets.fanart.tv", "ia800.archive.org") if own(h)] == []
    assert own("gotify.example.net") and own("notfanart.tv")


def test_a_traceback_keeps_only_the_curators_own_frames() -> None:
    text = (
        "Traceback (most recent call last):\n"
        '  File "/usr/lib/python3.14/site-packages/gexis_curator/jobs.py", line 12, in run\n'
        "    await self.go()\n"
        "    ^^^^^^^^^^^^^^^\n"
        '  File "/usr/lib/python3.14/site-packages/beets/library.py", line 99, in read\n'
        "    open(path)\n"
        "FileNotFoundError: [Errno 2] No such file or directory: '/mnt/user/Music/A/01.flac'\n"
    )
    assert logs.reduce_traceback(text) == (
        "Traceback:\n"
        "  gexis_curator/jobs.py:12 run\n"
        "FileNotFoundError: [Errno 2] No such file or directory: '/mnt/user/Music/A/01.flac'"
    )


def test_an_entry_carries_its_numbers_and_an_error_its_reference() -> None:
    record = logging.LogRecord(
        "gexis_curator.jobs", logging.ERROR, __file__, 1, "Job %d failed in %s", (3, "/x/y"), None
    )
    record.job, record.album, record.names = 3, 12, ["y"]
    entry = logs.entry_of(record, logs.Cleaner(), 7)
    assert entry["seq"] == 7 and entry["level"] == "error" and entry["area"] == "Jobs"
    assert entry["message"] == "Job 3 failed in <path>"
    assert (entry["job"], entry["album"]) == (3, 12) and "library" not in entry
    assert entry["ref"].startswith("E-") and len(entry["ref"]) == 6
    try:
        raise ValueError("bad '/mnt/a'")
    except ValueError:
        failed = logging.LogRecord(
            "aiohttp.web", logging.WARNING, __file__, 1, "x", (), sys.exc_info()
        )
    detail = logs.entry_of(failed, logs.Cleaner(), 8)
    assert detail["area"] == "Web" and "ref" not in detail
    assert detail["detail"].endswith("ValueError: bad '<text>'")
    assert logs.area("beets.autotag") == "Matching" and logs.area("gexis_curator") == "Service"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def logger() -> Iterator[logging.Logger]:
    found = logging.getLogger("gexis_curator.tests_logs")
    found.propagate = False
    found.setLevel(logging.DEBUG)
    yield found
    for handler in list(found.handlers):
        found.removeHandler(handler)
        handler.close()


def test_entries_are_written_numbered_and_read_newest_first(
    tmp_path: Path, logger: logging.Logger
) -> None:
    out = io.StringIO()
    pipeline = logs.Pipeline(tmp_path, stream=lambda: out, clock=Clock())
    logger.addHandler(pipeline)
    logger.debug("one")
    logger.info("two")
    logger.warning("three")
    logger.error("four")
    assert [line.split(": ", 1)[1].split(" [")[0] for line in out.getvalue().splitlines()] == [
        "one",
        "two",
        "three",
        "four",
    ]
    files = pipeline.files()
    assert [p.name for p in files] == ["curator-2026-12-18-01.jsonl"]
    every, more = pipeline.entries()
    assert [e["message"] for e in every] == ["four", "three", "two", "one"] and not more
    assert [e["message"] for e in pipeline.entries(level="warning")[0]] == ["four", "three"]
    page, more = pipeline.entries(limit=2)
    assert [e["seq"] for e in page] == [4, 3] and more
    assert [e["seq"] for e in pipeline.entries(before=3)[0]] == [2, 1]
    ref = every[0]["ref"]
    assert [e["message"] for e in pipeline.entries(text=ref.lower())[0]] == ["four"]
    assert len(pipeline.entries(text="SERVICE")[0]) == 4  # the area
    logger.removeHandler(pipeline)
    pipeline.close()

    # A new start goes on from the last number, and reads the old entries from the files.
    again = logs.Pipeline(tmp_path, stream=lambda: out, clock=Clock())
    assert again.seq == 4 and again.before is not None
    logger.addHandler(again)
    logger.info("five")
    assert [e["seq"] for e in again.entries()[0]] == [5, 4, 3, 2, 1]
    assert again.size()[1] == every[-1]["time"]


def test_a_line_cut_by_a_full_disk_hides_nothing_else(
    tmp_path: Path, logger: logging.Logger
) -> None:
    """A line cut inside a sign such as ’ made the log's older entries and the zip fail."""
    first = logs.Pipeline(tmp_path, stream=io.StringIO, clock=Clock())
    logger.addHandler(first)
    for n in range(3):
        logger.info("Job %d finished: it couldn’t be written", n)
    logger.removeHandler(first)
    first.close()
    [file] = first.files()
    whole = file.read_bytes()
    file.write_bytes(whole[: whole.rindex("’".encode()) + 1])

    again = logs.Pipeline(tmp_path, stream=io.StringIO, clock=Clock())
    # Its numbers go on from the last whole entry, and the next has a line of its own.
    assert again.seq == 2 and again.before is not None
    logger.addHandler(again)
    logger.info("four")
    assert [e["message"][:5] for e in again.entries()[0]] == ["four", "Job 1", "Job 0"]
    assert again.size()[1] is not None
    # Cut in its first line: the oldest entry's time isn't known, and nothing fails.
    file.write_bytes(whole[: whole.index("’".encode()) + 1])
    assert again.size() == (file.stat().st_size, None)


def test_the_output_gets_each_entry_even_when_the_file_cant_be_written(
    tmp_path: Path, logger: logging.Logger, capsys: pytest.CaptureFixture[str]
) -> None:
    class Full(io.StringIO):
        def write(self, _text: str) -> int:
            raise OSError(errno.ENOSPC, "No space left on device")

    out = io.StringIO()
    pipeline = logs.Pipeline(tmp_path, stream=lambda: out, clock=Clock())
    logger.addHandler(pipeline)
    logger.info("one")
    kept, pipeline.file = pipeline.file, Full()
    logger.info("two")
    logger.info("three")
    pipeline.file = kept
    logger.info("four")
    assert [line.rsplit(" ", 1)[1] for line in out.getvalue().splitlines()] == [
        "one",
        "two",
        "three",
        "four",
    ]
    # Said once, not at each entry, and never the entry itself.
    assert capsys.readouterr().err == "The log's file can't be written: No space left on device.\n"
    assert [e["message"] for e in pipeline.entries()[0]] == ["four", "three", "two", "one"]


def test_a_day_of_a_hundred_parts_and_more_is_kept_within_bounds(
    tmp_path: Path, logger: logging.Logger, monkeypatch: pytest.MonkeyPatch
) -> None:
    """From the hundredth part on, the curator no longer saw the file as its own: it grew
    without end, and was never cleared."""
    clock = Clock()
    before = (clock.now - timedelta(days=1)).date().isoformat()
    (tmp_path / f"curator-{before}-100.jsonl").write_text('{"seq": 7}\n' * 2000)
    monkeypatch.setattr(logs, "PART_BYTES", 400)
    monkeypatch.setattr(logs, "KEEP_BYTES", 4000)
    pipeline = logs.Pipeline(tmp_path, stream=io.StringIO, clock=clock)
    assert pipeline.files() == []  # one left over from before is cleared too
    logger.addHandler(pipeline)
    for i in range(400):
        logger.info("entry %d with some words to fill the parts", i)
    parts = [int(p.stem.rsplit("-", 1)[1]) for p in pipeline.files()]
    assert parts == sorted(parts) and parts[-1] > 110
    assert sum(p.stat().st_size for p in tmp_path.iterdir()) <= 4000 + 400
    assert pipeline.entries(limit=1)[0][0]["message"].startswith("entry 399 ")
    pipeline.close()
    # And a start goes on with the last number.
    again = logs.Pipeline(tmp_path, stream=io.StringIO, clock=clock)
    assert again.seq == pipeline.seq


def test_14_days_at_most_50_mb_in_parts(
    tmp_path: Path, logger: logging.Logger, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock()
    old = (clock.now - timedelta(days=15)).date().isoformat()
    kept = (clock.now - timedelta(days=13)).date().isoformat()
    (tmp_path / f"curator-{old}-01.jsonl").write_text('{"seq": 1}\n')
    (tmp_path / f"curator-{kept}-01.jsonl").write_text('{"seq": 2}\n')
    (tmp_path / "notes.txt").write_text("not the log's")
    monkeypatch.setattr(logs, "PART_BYTES", 1000)
    monkeypatch.setattr(logs, "KEEP_BYTES", 5000)
    pipeline = logs.Pipeline(tmp_path, stream=io.StringIO, clock=clock)
    names = [p.name for p in pipeline.files()]
    assert names == [f"curator-{kept}-01.jsonl"] and (tmp_path / "notes.txt").exists()
    logger.addHandler(pipeline)
    for i in range(200):
        logger.info("entry %d with some words to fill the parts", i)
    files = pipeline.files()
    assert len(files) > 1 and all(p.name.startswith("curator-2026-12-18-") for p in files)
    assert sum(p.stat().st_size for p in files) <= 5000 + 1000
    assert (
        pipeline.entries(limit=1)[0][0]["message"] == "entry 199 with some words to fill the parts"
    )


def test_a_key_of_one_letter_is_hidden_where_it_stands_alone() -> None:
    hide("Q")
    assert cleaned("key Q refused") == "key [key] refused"
    assert cleaned("Queen's Quarry") == "Queen's Quarry"
