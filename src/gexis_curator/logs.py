# SPDX-License-Identifier: GPL-3.0-or-later
"""The curator's log (decision 0061): clean by construction, at four levels.

One pipeline takes every record of the service and of its workers. Each becomes an
entry (time, level, area, message, and the job, library, album or artist it is about, by
number) that goes to the container's output, to a file a day in the data folder, and to
a buffer the screens read. No fuller copy is kept anywhere. Before an entry is made, a
filter blanks what must never reach it: keys and passwords, the names an entry is about
(albums and artists are written by number), library folders and any other path, web
addresses past their host, IP and email addresses, and quoted text in errors. A failure's
traceback keeps only the curator's own files and lines, and the error's type.

Error, Warning and Info are always kept; Debug only while debugging is on, which ends by
itself after 24 hours. Files are kept 14 days, at most 50 MB in all.
"""

from __future__ import annotations

import contextlib
import json
import logging
import multiprocessing
import os
import re
import secrets
import sys
import threading
import traceback
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TextIO

LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}
NAMES = {
    logging.DEBUG: "debug",
    logging.INFO: "info",
    logging.WARNING: "warning",
    logging.ERROR: "error",
}
KEEP_DAYS = 14
KEEP_BYTES = 50 * 1024 * 1024
# Each day's file is split into parts of at most this size, so the oldest go first.
PART_BYTES = 5 * 1024 * 1024
BUFFER = 5000
DEBUG_HOURS = 24
DEBUG_KEY = "diagnostics.debug_until"
# A request slower than this is a Warning.
SLOW = 2.0
# A day has as many parts as it takes: from the hundredth on, they were seen as no log of its own
# and never cleared (rc.31 review).
FILE = re.compile(r"^curator-(\d{4}-\d{2}-\d{2})-(\d{2,})\.jsonl$")

# Each module's area, as the screens filter by it; other packages by their top name.
_AREAS = {
    "jobs": "Jobs",
    "worker": "Jobs",
    "library": "Library",
    "scan": "Library",
    "checks": "Library",
    "folders": "Library",
    "albums": "Library",
    "unread": "Library",
    "proposals": "Matching",
    "matching": "Matching",
    "mirror": "Matching",
    "apply": "Writing",
    "applying": "Writing",
    "undo": "Writing",
    "writing": "Writing",
    "editing": "Editing",
    "tags": "Editing",
    "artists": "Artists",
    "fanart": "Artists",
    "theaudiodb": "Artists",
    "sound": "Sound",
    "analysis": "Sound",
    "lyrics": "Lyrics",
    "lrc": "Lyrics",
    "watch": "Watched folder",
    "catalogue": "Catalogue",
    "plugins": "Plugins",
    "notify": "Plugins",
    "strip": "Plugins",
    "players": "Plugins",
    "profiles": "Plugins",
    "access": "Access",
    "breach": "Access",
    "keys": "Services",
    "acoustid": "Services",
    "limits": "Services",
    "slots": "Services",
    "outside": "Services",
    "web": "Web",
    "settings": "Settings",
    "diagnostics": "Service",
    "page": "Page",
}
_PACKAGES = {
    "aiohttp": "Web",
    "beets": "Matching",
    "beetsplug": "Matching",
    "musicbrainzngs": "Matching",
    "urllib3": "Services",
    "requests": "Services",
    "essentia": "Sound",
}


def area(logger: str) -> str:
    parts = logger.split(".")
    if parts[0] == "gexis_curator":
        return _AREAS.get(parts[1], "Service") if len(parts) > 1 else "Service"
    return _PACKAGES.get(parts[0], "Service")


def parts_of(text: str) -> list[str]:
    """A folder and what it is made of, each of which names something: its parts, and
    each part's halves around " - " (2020 - Album)."""
    parts = [p for p in str(text).split("/") if p]
    return [str(text), *parts, *(q for p in parts for q in p.split(" - "))]


def new_ref() -> str:
    """A short reference for an error, as its toast and its entry show it."""
    return "E-" + secrets.token_hex(2).upper()


# ── Cleaning ───────────────────────────────────────────────────────────────────

_PLACEHOLDER = re.compile(r"^<[a-z]+(?: \d+)?(?: [a-z]+)?>(?:/…)?$")
# A placeholder within text, kept whole when names are blanked around it.
_TOKEN = re.compile(r"<[a-z]+(?: \d+)?(?: [a-z]+)?>")
_TOKEN_SPLIT = re.compile(r"(<[a-z]+(?: \d+)?(?: [a-z]+)?>)")
# A quote that opens after a non-letter and closes before one: not an apostrophe, nor
# one after a blanked name (<name>'s).
_QUOTED = re.compile(r"(?<![A-Za-z0-9>])(['\"])(.+?)\1(?![A-Za-z0-9])")
_URL = re.compile(r"\b([a-zA-Z][a-zA-Z0-9+.-]*)://([^/\s'\"<>?#]+)[^\s'\"<>]*")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:])")
# A path: a slash at a word's start, but not the curator's own routes (/api/…, /{tail},
# and what follows a placeholder: {id}/album); its first word, the rest by _path_end.
_PATH = re.compile(r"(?<![\w.:/<>~}-])/(?!api/|\{)[^\s'\"<>,;)\]]+")
_HOME = re.compile(r"(?<![\w/])~/[^\s'\"<>,;)\]]*")
# The end of a file's name: an ending music folders hold, with nothing of a name after it.
_FILE_END = re.compile(
    r"\.(?:mp3|flac|og[ga]|opus|m4[ab]|mp4|aac|wav|aiff?|wma|ape|wv|mpc|ds[fd]|lrc|txt|cue|log"
    r"|m3u8?|pls|pdf|nfo|jpe?g|png|gif|webp|bmp|tiff?|json|xml|db|zip)(?=[:'\"),;\]]|\s*$)",
    re.IGNORECASE,
)
# Where a file named in a sentence ends: the ending of music, or of what stands beside a track
# under its name. "<file>" is one already blanked, of which an earlier version left a part.
_SONG_END = re.compile(
    r"(?:<file>|\.(?:mp3|flac|og[ga]|opus|m4[ab]|aac|wav|aiff?|wma|ape|wv|mpc|ds[fd]"
    r"|lrc|txt|cue|m3u8?))(?!\w)",
    re.IGNORECASE,
)
# The curator's own words before a file's name: whom an entry is about and what came of it, an
# error's type. A name can hold any sign, a colon or a bracket too, so only these end where it
# may begin: what else stands before it on the line is blanked with it.
_SONG_LEAD = re.compile(
    r"(?:Job \d+ \([^()\n]*\), [a-z ]+(?: \d+)?: (?:[a-z][a-z ]*: )?|Not written: "
    r"|(?:not written|left as they are|deleted in part|failed): )?"
    r"(?:[A-Z]\w*(?:Error|Exception): )?(?:\[Errno -?\d+\] [^:\n]*: )?"
)
_FINISHED = re.compile(r"Job \d+ finished: ")
_FAILED = re.compile(r"(?<=[(\s])\d+ failed: ")
# A path or an address of its own, which the later steps blank: a file's name holds no slash.
_ELSEWHERE = re.compile(r"(?:^|(?<=[\s'\"“(=]))/(?!api/|\{)\S|://|~/")
# What follows a blanked name in a path given from the library's folder: "<name>/2003 - <name>".
_WITHIN = re.compile(r"(?<=<name>)/[^\n/]*?(?=, so |, else |, and |[.:;)\]”]|\s*$)", re.MULTILINE)
# What the log held before a path ended where it does now: the rest of a name with an
# apostrophe in it (rc.27 findings).
_CUT = re.compile(r"(?<=/…)['\"](?=\w)")
_FRAME = re.compile(r'\s*File "([^"]+)", line (\d+), in (\S+)')


def _ipv6(found: re.Match[str]) -> str:
    text = found.group(0)
    # Times (12:30:05) have colons too: an address has "::" or at least six groups.
    return "<ip>" if "::" in text or text.count(":") >= 5 else text


def _path_end(text: str, at: int) -> int:
    """Where the path that starts at `at` ends. Names hold spaces and apostrophes, so not at
    the first of either: at the quote that closes it, else after its file's ending, else with
    the line."""
    line = text.find("\n", at)
    line = len(text) if line < 0 else line
    quote = text[at - 1] if at and text[at - 1] in "'\"" else None
    if quote:
        ends = [m.start() for m in re.compile(quote + r"(?!\w)").finditer(text, at, line)]
    else:
        ends = [m.end() for m in _FILE_END.finditer(text, at, line)]
    return ends[-1] if ends else line


def _paths(text: str, start: re.Pattern[str], label: str, whole: bool = True) -> str:
    """Each path that starts as said, by its label. whole: all of it is known to be one; else
    its first word is, and the rest only where more of a path follows on the line."""
    out, at = [], 0
    while found := start.search(text, at):
        end = found.end()
        if whole or "/" in _URL.sub("", text[end:].split("\n", 1)[0]):
            end = max(end, _path_end(text, found.start()))
        out += [text[at : found.start()], label]
        at = end
    return "".join([*out, text[at:]])


def _song(text: str) -> str:
    """What names a file, whole, by "<file>": to its last ending, from where the curator's own
    words end."""
    ends = [e for e in _SONG_END.finditer(text) if e.start()]
    if elsewhere := _ELSEWHERE.search(text):
        ends = [e for e in ends if e.end() <= elsewhere.start()]
    if not ends:
        return text
    lead = _SONG_LEAD.match(text)
    at = lead.end() if lead else 0
    at = at if at <= ends[-1].start() else 0
    at += text[at] in "“'\""
    return f"{text[:at]}<file>{text[ends[-1].end() :]}"


def _songs(text: str) -> str:
    """Each line less the files it names. How a job finished names one for each reason."""
    if not _SONG_END.search(text):
        return text
    out = []
    for line in text.split("\n"):
        starts = [0]
        if _FINISHED.match(line):
            starts += [found.end() for found in _FAILED.finditer(line)]
        parts = [line[a:b] for a, b in zip(starts, [*starts[1:], len(line)], strict=True)]
        out.append("".join(_song(part) for part in parts))
    return "\n".join(out)


def may_hold_a_name(line: str) -> bool:
    """Whether a kept line is one to be mended: quick, as there are many."""
    return "/…'" in line or '/…\\"' in line or _SONG_END.search(line) is not None


def mended(text: str) -> str:
    """An entry written before, less what was left of a name in it."""
    while found := _CUT.search(text):
        text = text[: found.start()] + text[_path_end(text, found.end()) :]
    return _songs(text)


@dataclass
class Cleaner:
    """Blanks what must never reach the log. roots: folders to name by what they are
    (a library's, the data folder), longest first."""

    roots: list[tuple[str, str]] = field(default_factory=list)
    # The hosts of the user's own that were asked, such as a message server's.
    own: Callable[[], Iterable[str]] = tuple

    def set_roots(self, roots: Iterable[tuple[str, str]]) -> None:
        kept = [(str(p).rstrip("/"), label) for p, label in roots if str(p).strip("/")]
        self.roots = sorted(kept, key=lambda r: len(r[0]), reverse=True)

    def text(self, text: str, names: Iterable[str] = ()) -> str:
        # Imported here: a worker process uses this module only to send its records.
        from .keys import scrub as scrub_keys

        text = scrub_keys(text)
        for path, label in self.roots:
            here = r"(?<!\w)" + re.escape(path)
            text = _paths(text, re.compile(here + "/"), label + "/…")
            # The folder itself, not another whose name starts as its own does.
            text = label.join(re.split(here + r"(?![\w/-]| [^\n]*/)", text))
        text = _songs(text)
        # The names an entry is about: its album's folder, artist and titles; never inside
        # what is already blanked, nor inside a word: a short title was taken out of the
        # curator's own words, and a name of two letters stood as it was (rc.30 findings).
        wanted = sorted(
            {n.strip() for n in names if n and len(n.strip()) >= 2}, key=len, reverse=True
        )
        if wanted:
            pattern = re.compile(
                r"(?<!\w)(?:" + "|".join(re.escape(n) for n in wanted) + r")(?!\w)", re.IGNORECASE
            )
            text = "".join(
                part if _TOKEN.fullmatch(part) else pattern.sub("<name>", part)
                for part in _TOKEN_SPLIT.split(text)
            )
            text = _WITHIN.sub("/…", text)
        text = _URL.sub(lambda m: f"{m.group(1)}://{m.group(2).rsplit('@', 1)[-1]}", text)
        for host in self.own():
            text = re.sub(rf"(?<![\w.-]){re.escape(host)}(?::\d+)?(?![\w-])", "<your server>", text)
        text = _EMAIL.sub("<email>", text)
        text = _IPV4.sub("<ip>", text)
        text = _IPV6.sub(_ipv6, text)
        text = _QUOTED.sub(
            lambda m: (
                m.group(0) if _PLACEHOLDER.match(m.group(2)) else f"{m.group(1)}<text>{m.group(1)}"
            ),
            text,
        )
        text = _paths(text, _HOME, "<path>", whole=False)
        return _paths(text, _PATH, "<path>", whole=False)


def reduce_traceback(text: str) -> str:
    """A traceback with only the curator's own frames (file:line function) and each
    error's line; the source lines and every other package's frames left out."""
    out: list[str] = []
    for line in text.splitlines():
        frame = _FRAME.match(line)
        if frame:
            path, number, function = frame.groups()
            at = path.replace("\\", "/").rfind("gexis_curator/")
            if at >= 0:
                out.append(f"  {path[at:]}:{number} {function}")
            continue
        stripped = line.strip()
        if not stripped or line.startswith(" ") or set(stripped) <= set("^~ "):
            continue
        out.append(
            "Traceback:" if stripped.startswith("Traceback (most recent call last)") else stripped
        )
    return "\n".join(out)


# ── Entries ────────────────────────────────────────────────────────────────────

_FIELDS = ("job", "library", "album", "artist")


def entry_of(record: logging.LogRecord, cleaner: Cleaner, seq: int) -> dict[str, Any]:
    """A record as a clean entry."""
    names = [str(n) for n in getattr(record, "names", ()) or ()]
    try:
        message = record.getMessage()
    except Exception:  # a record whose arguments don't fit its message
        message = str(record.msg)
    detail = ""
    # A worker's record arrives with its traceback in its message (QueueHandler).
    if "Traceback (most recent call last)" in message:
        message, _, rest = message.partition("Traceback (most recent call last)")
        detail = "Traceback (most recent call last)" + rest
        message = message.rstrip()
    if record.exc_info and record.exc_info[0] is not None:
        detail = "".join(traceback.format_exception(*record.exc_info))
    elif record.exc_text:
        detail = record.exc_text
    elif isinstance(own := getattr(record, "detail", None), str):
        # What an entry brings of its own, such as the page's frames.
        detail = own
    entry: dict[str, Any] = {
        "seq": seq,
        "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
        "level": NAMES.get(record.levelno, "error" if record.levelno > logging.ERROR else "debug"),
        "area": area(record.name),
        "message": cleaner.text(message, names),
    }
    for key in _FIELDS:
        value = getattr(record, key, None)
        if isinstance(value, int) and not isinstance(value, bool):
            entry[key] = value
    ref = getattr(record, "ref", None)
    if ref is None and record.levelno >= logging.ERROR:
        ref = new_ref()
    if isinstance(ref, str):
        entry["ref"] = ref
    if detail:
        entry["detail"] = cleaner.text(reduce_traceback(detail), names)
    return entry


def line_of(entry: dict[str, Any]) -> str:
    """An entry as the container's output shows it."""
    at = datetime.fromisoformat(entry["time"]).astimezone()
    fields = [f"{key} {entry[key]}" for key in _FIELDS if key in entry]
    if "ref" in entry:
        fields.append(entry["ref"])
    text = f"{at:%Y-%m-%d %H:%M:%S} {entry['level'].upper()} {entry['area']}: {entry['message']}"
    if fields:
        text += f" [{', '.join(fields)}]"
    if "detail" in entry:
        text += "\n" + "\n".join("    " + line for line in entry["detail"].splitlines())
    return text


# ── The pipeline ───────────────────────────────────────────────────────────────


class Pipeline(logging.Handler):
    """The one handler every record goes through: clean entries to the container's
    output, the day's file and the buffer."""

    marker = "_curator_pipeline"

    def __init__(
        self,
        folder: Path,
        cleaner: Cleaner | None = None,
        stream: Callable[[], TextIO] = lambda: sys.stdout,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        super().__init__(logging.DEBUG)
        self.folder = folder
        self.cleaner = cleaner or Cleaner()
        self.stream = stream
        self.clock = clock
        self.buffer: deque[dict[str, Any]] = deque(maxlen=BUFFER)
        self.file: TextIO | None = None
        self.path: Path | None = None
        self.unwritten = False
        self.seq = 0
        self._queue: Any = None
        self._listener: threading.Thread | None = None
        with contextlib.suppress(OSError):
            folder.mkdir(parents=True, exist_ok=True)
        # The last entry before this start: its number goes on, its time says when the
        # service last wrote, should it have stopped unexpectedly.
        self.seq, self.before = self._last()
        self.prune()

    # Files ──────────────────────────────────────────────────────────────────

    def files(self) -> list[Path]:
        """The log's files, oldest first: by their day, then their number."""
        try:
            found = [(m, p) for p in self.folder.iterdir() if (m := FILE.match(p.name))]
        except OSError:
            return []
        return [p for _, p in sorted(found, key=lambda f: (f[0].group(1), int(f[0].group(2))))]

    def _last(self) -> tuple[int, str | None]:
        for path in reversed(self.files()):
            # The last whole line: a full disk or a power cut may have broken off the one after.
            for last in reversed(_last_lines(path)):
                with contextlib.suppress(ValueError, KeyError, TypeError):
                    entry = json.loads(last)
                    return int(entry["seq"]), str(entry.get("time") or "") or None
        return 0, None

    def prune(self) -> None:
        """Keep 14 days, at most 50 MB in all, whichever ends first."""
        oldest = (self.clock() - timedelta(days=KEEP_DAYS)).date().isoformat()
        kept = []
        for path in self.files():
            match = FILE.match(path.name)
            if match and match.group(1) < oldest and path != self.path:
                with contextlib.suppress(OSError):
                    path.unlink()
                continue
            kept.append(path)
        sizes = {p: _size(p) for p in kept}
        total = sum(sizes.values())
        for path in kept:
            if total <= KEEP_BYTES or path == self.path:
                break
            with contextlib.suppress(OSError):
                path.unlink()
                total -= sizes[path]

    def _open(self) -> TextIO:
        """The file to write to: today's latest part, or the next once it is full."""
        day = self.clock().date().isoformat()
        if self.file is not None and self.path is not None:
            if self.path.name.startswith(f"curator-{day}-") and _size(self.path) < PART_BYTES:
                return self.file
            self.file.close()
            self.file = None
        parts = [p for p in self.files() if p.name.startswith(f"curator-{day}-")]
        part = int(FILE.match(parts[-1].name).group(2)) if parts else 1  # type: ignore[union-attr]
        if parts and _size(parts[-1]) >= PART_BYTES:
            part += 1
        self.path = self.folder / f"curator-{day}-{part:02d}.jsonl"
        self.file = self.path.open("a", encoding="utf-8")
        if _broken_off(self.path):
            self.file.write("\n")
        self.prune()
        return self.file

    # Records ────────────────────────────────────────────────────────────────

    def emit(self, record: logging.LogRecord) -> None:
        # aiohttp's own request log carries what was asked for: the curator writes its own.
        if record.name == "aiohttp.access":
            return
        try:
            self.seq += 1
            entry = entry_of(record, self.cleaner, self.seq)
            self.buffer.append(entry)
            self._write(json.dumps(entry, ensure_ascii=False) + "\n")
            stream = self.stream()
            stream.write(line_of(entry) + "\n")
            stream.flush()
        except Exception:
            self.handleError(record)

    def _write(self, line: str) -> None:
        """Into the day's file. Where it can't be, as on a full disk, that is said once, and
        the entry still goes to the container's output."""
        try:
            file = self._open()
            file.write(line)
            file.flush()
        except OSError as error:
            if not self.unwritten:
                sys.stderr.write(f"The log's file can't be written: {error.strerror}.\n")
            self.unwritten = True
        else:
            self.unwritten = False

    def handleError(self, record: logging.LogRecord) -> None:
        # Never print the record raw, as logging's own handleError would.
        with contextlib.suppress(Exception):
            sys.stderr.write("A log entry couldn't be written.\n")

    def close(self) -> None:
        with self.lock or contextlib.nullcontext():
            if self.file is not None:
                with contextlib.suppress(OSError):  # what a full disk didn't take
                    self.file.close()
                self.file = None
        self.stop_workers()
        super().close()

    # Workers ────────────────────────────────────────────────────────────────

    def worker_queue(self) -> Any:
        """Where worker processes put their records; a thread hands each to its logger
        here, so it goes through the same pipeline."""
        if self._queue is None:
            self._queue = multiprocessing.get_context("spawn").Queue()
            self._listener = threading.Thread(target=self._listen, name="worker-logs", daemon=True)
            self._listener.start()
        return self._queue

    def _listen(self) -> None:
        queue = self._queue
        while True:
            try:
                record = queue.get()
            except EOFError, OSError, ValueError:
                return
            if record is None:
                return
            try:
                logger = logging.getLogger(record.name)
                if logger.isEnabledFor(record.levelno):
                    logger.handle(record)
            except Exception:
                # One record that can't be handled doesn't end the worker logs for good.
                logging.getLogger(__name__).debug(
                    "A worker's log record couldn't be handled", exc_info=True
                )

    def stop_workers(self) -> None:
        if self._queue is not None:
            with contextlib.suppress(Exception):
                self._queue.put(None)
            if self._listener is not None:
                self._listener.join(timeout=2)
            with contextlib.suppress(Exception):
                self._queue.close()
            self._queue = None
            self._listener = None

    # Reading ────────────────────────────────────────────────────────────────

    def entries(
        self, level: str = "debug", text: str = "", before: int | None = None, limit: int = 200
    ) -> tuple[list[dict[str, Any]], bool]:
        """Entries at or above a level, whose message, area or reference holds the text,
        before a number; newest first, and whether there are more."""
        least = LEVELS.get(level, logging.DEBUG)
        needle = text.strip().casefold()

        def holds(entry: dict[str, Any]) -> bool:
            return any(
                needle in str(entry.get(key, "")).casefold() for key in ("message", "area", "ref")
            )

        def wanted(entry: dict[str, Any]) -> bool:
            return (
                LEVELS.get(entry.get("level", ""), logging.DEBUG) >= least
                and (before is None or int(entry.get("seq", 0)) < before)
                and (not needle or holds(entry))
            )

        out: list[dict[str, Any]] = []
        with self.lock or contextlib.nullcontext():
            held = list(self.buffer)
        for entry in reversed(held):
            if wanted(entry):
                out.append(entry)
                if len(out) > limit:
                    return out[:limit], True
        # Older entries, from earlier starts or past the buffer, from the files.
        below = held[0]["seq"] if held else None
        for path in reversed(self.files()):
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
            except OSError:
                continue
            for line in reversed(lines):
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if below is not None and int(entry.get("seq", 0)) >= below:
                    continue
                if wanted(entry):
                    out.append(entry)
                    if len(out) > limit:
                        return out[:limit], True
        return out, False

    def size(self) -> tuple[int, str | None]:
        """The files' bytes in all, and the time of the oldest entry."""
        files = self.files()
        oldest = None
        for path in files:
            first = _first_line(path)
            if first:
                with contextlib.suppress(ValueError, KeyError, TypeError):
                    oldest = str(json.loads(first)["time"])
                    break
        return sum(_size(p) for p in files), oldest

    # Attaching ──────────────────────────────────────────────────────────────

    def attach(self) -> None:
        """Every record of the service goes through this pipeline from now on."""
        root = logging.getLogger()
        for handler in list(root.handlers):
            if getattr(handler, "_curator_early", False):
                root.removeHandler(handler)
        if self not in root.handlers:
            root.addHandler(self)
        if root.level == logging.NOTSET or root.level > logging.INFO:
            root.setLevel(logging.INFO)
        logging.captureWarnings(True)

    def detach(self) -> None:
        logging.getLogger().removeHandler(self)
        self.close()


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _first_line(path: Path) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as file:
            return file.readline().strip()
    except OSError:
        return ""


def _last_lines(path: Path) -> list[str]:
    try:
        with path.open("rb") as file:
            file.seek(0, os.SEEK_END)
            end = file.tell()
            step = min(end, 65536)
            file.seek(end - step)
            return file.read(step).decode("utf-8", "replace").strip().split("\n")
    except OSError:
        return []


def _broken_off(path: Path) -> bool:
    """Whether the file ends within a line."""
    with path.open("rb") as file:
        if not file.seek(0, os.SEEK_END):
            return False
        file.seek(-1, os.SEEK_END)
        return file.read(1) != b"\n"


class _Early(logging.StreamHandler):  # type: ignore[type-arg]
    """Until the service's pipeline is attached: the same clean line, to the output only."""

    _curator_early = True

    def __init__(self) -> None:
        super().__init__(sys.stdout)
        self.cleaner = Cleaner()
        self.count = 0

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.count += 1
            self.stream.write(line_of(entry_of(record, self.cleaner, self.count)) + "\n")
            self.flush()
        except Exception:
            self.handleError(record)


def early() -> None:
    """Clean lines for what is logged before the data folder is known."""
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(_Early())
    logging.captureWarnings(True)


def debugging_level(on: bool) -> None:
    """Debug entries of the curator's own while debugging is on; Info otherwise."""
    logging.getLogger("gexis_curator").setLevel(logging.DEBUG if on else logging.NOTSET)


def debugging_on() -> bool:
    return logging.getLogger("gexis_curator").level == logging.DEBUG


def in_worker(queue: Any, debug: bool) -> None:
    """A worker process sends its records to the service's pipeline, never to its output."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    if queue is None:
        root.addHandler(logging.NullHandler())
        return
    from logging.handlers import QueueHandler

    root.addHandler(QueueHandler(queue))
    root.setLevel(logging.WARNING)
    logging.getLogger("gexis_curator").setLevel(logging.DEBUG if debug else logging.INFO)
    # Each request sent again, in urllib3's own terms: the limiter says it of the service.
    quiet = logging.NOTSET if debug else logging.ERROR
    logging.getLogger("urllib3.connectionpool").setLevel(quiet)
    logging.captureWarnings(True)
