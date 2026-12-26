# SPDX-License-Identifier: GPL-3.0-or-later
"""The cue sheets and playlists in an album's folder, which name its files one by one: the names
in them follow a Rename (review of release candidate 31). Only the names change, in the
character set the list has, which is any of the old ones: every other byte stays."""

from __future__ import annotations

import html
import os
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping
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


def _odd_words(paths: Iterable[str]) -> set[str]:
    """The words of files' names that no two character sets write alike."""
    names = (unicodedata.normalize("NFC", PurePosixPath(path).name) for path in paths)
    return {word for name in names for word in re.findall(r"\w+", name) if not word.isascii()}


class Moved:
    """Where an album's files went, each by its whole path, as the lists name them. root: the
    folder of the library they are in."""

    def __init__(self, files: Mapping[str, str], root: str = "") -> None:
        self.files = dict(files)
        self.root = root.rstrip("/")
        self._alike = {_same(old): old for old in files}
        self._of_name: dict[str, list[str]] = {}
        for old in files:
            self._of_name.setdefault(_same(old.rpartition("/")[2]), []).append(old)
        # By name without its ending: a rip's cue sheet names the .wav file that became FLAC.
        stems: dict[str, list[str]] = {}
        for old in files:
            stems.setdefault(_same(os.path.splitext(old)[0]), []).append(old)
        self._stems = {stem: olds[0] for stem, olds in stems.items() if len(olds) == 1}
        # The words by which a list's character set is told: of the names it has now, and, in
        # its titles, of those the files get.
        self.old_words, self.words = _odd_words(files), _odd_words(files.values())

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
        elsewhere, but from the library's folder on it is the path here, or it leads to another
        album's file, of a folder and a name that are the same."""
        for old in self._of_name.get(_same(parts[-1]), ()):
            inside = self._inside(old)
            n = len(inside)
            if len(parts) < n or [_same(p) for p in parts[-n:]] != [_same(p) for p in inside]:
                continue
            new = self._inside(self.files[old])
            # Where it went out of the library that program's folders don't lead.
            return by.join([*parts[:-n], *new]) if new else None
        return None

    def _inside(self, path: str) -> list[str]:
        """A path from the library's folder on; nothing where it isn't in it."""
        within = path.startswith(f"{self.root}/")
        return path[len(self.root) + 1 :].split("/") if within else []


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


def _as_text(data: bytes, moved: Moved) -> tuple[str, str, bytes] | None:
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
        # The set in which it has the words of these files' names, else of their new ones: not
        # name by name, as a list of a whole library took minutes.
        said = sum(w in text for w in moved.old_words), sum(w in text for w in moved.words)
        if best is None or said > best[0]:
            best = said, text, kind
    return (best[1], best[2], b"") if best else None


def renamed(data: bytes, ending: str, moved: Moved, was: str, now: str) -> bytes | None:
    """A list with the new names of the files it names; None where there is nothing to change.
    A name its character set has no letters for stays as it is."""
    found = _as_text(data, moved)
    if found is None:
        return None
    text, kind, mark = found
    out, end = [], 0
    for start, stop in _places(text, ending):
        name = text[start:stop]
        new = _new_name(name, ending, moved, was, now)
        if new is None or new == name:
            continue
        if new.startswith("#") and ending in (".m3u", ".m3u8"):
            # At the beginning of a line it would be a comment.
            new = f".{'\\' if '\\' in new and '/' not in new else '/'}{new}"
        try:
            new.encode(kind)
        except UnicodeEncodeError:
            continue
        out += [text[end:start], new]
        end = stop
    if not out:
        return None
    return mark + "".join([*out, text[end:]]).encode(kind)
