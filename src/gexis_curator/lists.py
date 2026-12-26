# SPDX-License-Identifier: GPL-3.0-or-later
"""The cue sheets and playlists in an album's folder, which name its files one by one: the names
in them follow a Rename (review of release candidate 31). Only the names change, in the
character set the list has, which is any of the old ones: every other byte stays."""

from __future__ import annotations

import html
import os
import re
import unicodedata
from collections.abc import Iterator, Mapping
from pathlib import PurePosixPath
from urllib.parse import quote, unquote

ENDINGS = frozenset({".cue", ".m3u", ".m3u8", ".pls", ".wpl", ".xspf"})
# A list larger than this is of a whole library, not of an album.
LARGEST = 1 << 20

# What a name in each sort of list stands in: its group, as text or as part of an address.
_CUE = re.compile(
    r'^[ \t]*FILE[ \t]+(?:"([^"\r\n]*)"|([^"\r\n]+?)(?=[ \t]+\w+[ \t]*\r?$))', re.M | re.I
)
_M3U = re.compile(r"^[ \t]*([^#\s][^\r\n]*?)[ \t]*\r?$", re.M)
_PLS = re.compile(r"^[ \t]*File\d+[ \t]*=[ \t]*([^\r\n]*?)[ \t]*\r?$", re.M | re.I)
_XSPF = re.compile(r"<location>\s*([^<]*?)\s*</location>", re.I)
_WPL = re.compile(r'<media\b[^>]*?\bsrc\s*=\s*"([^"]*)"', re.I)
_IN = {".cue": _CUE, ".m3u": _M3U, ".m3u8": _M3U, ".pls": _PLS, ".wpl": _WPL, ".xspf": _XSPF}
_XML = (".wpl", ".xspf")
# Of a list that is neither UTF-8 nor says what it is: the sets of the systems that wrote them.
_SETS = (
    *("cp1252", "cp1250", "cp1251", "cp1253", "cp1254", "cp932", "gbk", "big5", "cp949"),
    *("cp1255", "cp1256", "cp1257", "cp437", "latin-1"),
)
_MARKED = (
    (b"\xef\xbb\xbf", "utf-8"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
)


def _same(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


class Moved:
    """Where an album's files went, each by its whole path, as the lists name them."""

    def __init__(self, files: Mapping[str, str]) -> None:
        self.files = dict(files)
        self._alike = {_same(old): old for old in files}
        # By name without its ending: a rip's cue sheet names the .wav file that became FLAC.
        stems: dict[str, list[str]] = {}
        for old in files:
            stems.setdefault(_same(os.path.splitext(old)[0]), []).append(old)
        self._stems = {stem: olds[0] for stem, olds in stems.items() if len(olds) == 1}
        self.words = {
            word
            for new in files.values()
            for word in re.findall(r"\w+", PurePosixPath(new).name)
            if not word.isascii()
        }

    def _find(self, path: str) -> tuple[str, str] | None:
        """The file a whole path is of, and its new path, with the ending that was named."""
        old = path if path in self.files else self._alike.get(_same(path))
        if old is not None:
            return old, self.files[old]
        stem, ending = os.path.splitext(path)
        old = self._stems.get(_same(stem)) if ending else None
        return (old, os.path.splitext(self.files[old])[0] + ending) if old else None

    def named(self, name: str, was: str, now: str) -> str | None:
        """What a list, in one folder before (was) and in another since (now), is to call a
        file; None for one that isn't among these."""
        by = "\\" if "\\" in name and "/" not in name else "/"
        parts = re.split(r"[\\/]", name) if by == "\\" else name.split("/")
        if name.startswith(("/", "\\")) or re.match(r"[A-Za-z]:", name):
            return self._from_the_top(parts, by)
        found = self._find(os.path.normpath("/".join([was, *parts])))
        if found is None:
            return None
        new = os.path.relpath(found[1], now)
        begins = f".{by}" if parts[0] == "." else ""
        return begins + new.replace("/", by)

    def _from_the_top(self, parts: list[str], by: str) -> str | None:
        """A name with all its folders, as the program that wrote it saw them: another begins
        elsewhere, but ends as the path here does, with the album's folder at least."""
        best: tuple[int, str, str] | None = None
        for old, new in self.files.items():
            mine = old.split("/")
            n = 0
            while n < min(len(mine), len(parts)) and _same(mine[-1 - n]) == _same(parts[-1 - n]):
                n += 1
            if n > 1 and (best is None or n > best[0]):
                best = n, old, new
        if best is None:
            return None
        n, old, new = best
        above = old.split("/")[:-n]
        to = new.split("/")
        if to[: len(above)] != above:
            return None  # it went to where that program's names don't lead
        return by.join([*parts[:-n], *to[len(above) :]])


def _read(name: str, ending: str) -> tuple[str, bool, bool]:
    """A name as a list has it: the path it means, whether it is an address (file://), and
    whether its letters are written as an address has them (%20)."""
    text = html.unescape(name) if ending in _XML else name
    local = re.match(r"file:(//localhost)?(//)?(?=/|[A-Za-z]:)", text, re.I)
    if local is not None:
        return unquote(text[local.end() :]), True, True
    coded = re.search(r"%[0-9A-Fa-f]{2}", text) is not None
    return (unquote(text) if coded else text), False, coded


def _new_name(name: str, ending: str, moved: Moved, was: str, now: str) -> str | None:
    if re.match(r"[A-Za-z][A-Za-z0-9+.-]+:", name) and not name.lower().startswith("file:"):
        return None  # an address elsewhere; a drive's letter is one letter
    path, address, coded = _read(name, ending)
    plain = html.unescape(name) if ending in _XML else name
    new = None if address else moved.named(plain, was, now)  # a "%20" may be the file's own
    if new is not None:
        coded = ending == ".xspf"
    else:
        new = moved.named(path, was, now)
    if new is None:
        return None
    if coded or address:
        new = quote(new, safe="/\\:!$&'()*+,;=@~")
    if address:
        begins = re.match(r"file:(//localhost)?(//)?", plain, re.I)
        new = (begins[0] if begins else "") + new
    return html.escape(new, quote=True).replace("&#x27;", "'") if ending in _XML else new


def _places(text: str, ending: str) -> Iterator[tuple[int, int]]:
    for found in _IN[ending].finditer(text):
        group = next((n for n, value in enumerate(found.groups(), 1) if value is not None), 0)
        if group:
            yield found.span(group)


def _as_text(data: bytes, ending: str, moved: Moved, was: str) -> tuple[str, str, bytes] | None:
    """A list's text, its character set, and the mark it begins with."""
    for mark, kind in _MARKED:
        if data.startswith(mark):
            try:
                return data[len(mark) :].decode(kind), kind, mark
            except UnicodeDecodeError:
                return None
    try:
        return data.decode("utf-8"), "utf-8", b""
    except UnicodeDecodeError:
        pass
    best: tuple[tuple[int, int], str, str] | None = None
    for kind in _SETS:
        try:
            text = data.decode(kind)
            if text.encode(kind) != data:
                continue
        except UnicodeError:
            continue
        # The set in which it names these files, else has the words their new names have.
        names = (_new_name(text[a:b], ending, moved, was, was) for a, b in _places(text, ending))
        said = sum(n is not None for n in names), sum(word in text for word in moved.words)
        if best is None or said > best[0]:
            best = said, text, kind
    return (best[1], best[2], b"") if best else None


def renamed(data: bytes, ending: str, moved: Moved, was: str, now: str) -> bytes | None:
    """A list with the new names of the files it names; None where there is nothing to change.
    A name its character set has no letters for stays as it is."""
    found = _as_text(data, ending, moved, was)
    if found is None:
        return None
    text, kind, mark = found
    out, end = [], 0
    for start, stop in _places(text, ending):
        name = text[start:stop]
        new = _new_name(name, ending, moved, was, now)
        if new is None or new == name:
            continue
        try:
            new.encode(kind)
        except UnicodeEncodeError:
            continue
        out += [text[end:start], new]
        end = stop
    if not out:
        return None
    return mark + "".join([*out, text[end:]]).encode(kind)
