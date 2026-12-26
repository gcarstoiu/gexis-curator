# SPDX-License-Identifier: GPL-3.0-or-later
"""What lyrics a track holds, without the lyrics look-up's web side, so the scan can tell
too (Phase 17; the Library's filters, decision 0053)."""

from __future__ import annotations

import codecs
import re
from pathlib import Path
from typing import Any

LINE = re.compile(r"^\[(\d+):(\d{1,2}(?:\.\d{1,3})?)\]")
# Times as programs write them, [00:10.50], [00:10:50] or [00:10,50], and the lines many put
# above them: [ar: Someone], [offset: 0].
_TIMED = re.compile(r"\[\d+:\d{1,2}(?:[.:,]\d{1,3}){0,2}\]")
_HEADER = re.compile(r"\[\s*(?:#|[^\W\d][\w #-]*)\s*:.*\]$")


def is_synced(text: str | None) -> bool:
    """LRC: several lines that start with a time, whatever stands beside them, such as a title
    above, a translation under each or the name of a part between them: Find lyrics put
    LRCLIB's in place of such a text of the user's own. With one, only header and blank lines
    may be beside it: words with a time in them are no synced lyrics."""
    lines = [line.strip("\ufeff\u200b\0 \t") for line in (text or "").splitlines()]
    timed = sum(1 for line in lines if _TIMED.match(line))
    return timed > 1 or (
        timed == 1 and all(_TIMED.match(x) or _HEADER.match(x) for x in lines if x)
    )


def held(path: Path, text: str | None, sylt: bool) -> str:
    """'synced', 'plain' or '': from the files beside the track, an ID3 SYLT frame, and
    its lyrics tag."""
    beside = [side for ext in (".lrc", ".txt") if (side := path.with_suffix(ext)).is_file()]
    if sylt or is_synced(text) or any(is_synced(_read(side)) for side in beside):
        return "synced"
    if (text or "").strip() or beside:
        return "plain"
    return ""


def _read(path: Path) -> str:
    """A lyrics file's words, without the invisible mark some programs begin it with."""
    data = path.read_bytes()
    wide = data[:2] in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
    return data.decode("utf-16" if wide else "utf-8-sig", errors="replace")


# The most of a lyrics file a page is sent.
LONGEST = 20000


def elsewhere(path: Path, text: str | None, frames: list[Any]) -> dict[str, str] | None:
    """The lyrics held() goes by where they aren't in the track's lyrics tag: their words, and
    where they are, a file beside the track or its synced lyrics frame (SYLT). The page said a
    track had lyrics and showed none (George's findings of 25 December 2026)."""
    side, plain = path.with_suffix(".lrc"), path.with_suffix(".txt")
    for file in (side, plain):
        if file.is_file() and is_synced(words := _read(file)):
            return {"text": words.strip()[:LONGEST], "from": file.name}
    if frames and not is_synced(text) and (words := _of_frame(frames[0])):
        return {"text": words[:LONGEST], "from": "SYLT"}
    if (text or "").strip():
        return None
    for file in (side, plain):
        if file.is_file() and (words := _read(file).strip()):
            return {"text": words[:LONGEST], "from": file.name}
    return None


def _of_frame(frame: Any) -> str:
    """An ID3 SYLT frame's words as LRC lines. Its pieces are lines, or syllables where some
    of them begin with a line break."""
    pieces = [(str(words), int(at)) for words, at in frame.text]
    whole = not any(words.startswith("\n") for words, _ in pieces)
    lines: list[str] = []
    for words, at in pieces:
        if whole or words.startswith("\n") or not lines:
            # Times other than milliseconds, in MPEG frames, are left out.
            time = f"[{at // 60000:02d}:{at % 60000 / 1000:05.2f}] " if frame.format == 2 else ""
            lines.append(time + words.lstrip())
        else:
            lines[-1] += words
    return "\n".join(line.rstrip() for line in lines)
