# SPDX-License-Identifier: GPL-3.0-or-later
"""What lyrics a track holds, without the lyrics look-up's web side, so the scan can tell
too (Phase 17; the Library's filters, decision 0053)."""

from __future__ import annotations

import re
from pathlib import Path

LINE = re.compile(r"^\[(\d+):(\d{1,2}(?:\.\d{1,3})?)\]")


def is_synced(text: str | None) -> bool:
    """LRC: every line that isn't blank starts with a time, as Material reads it."""
    lines = [line for line in (text or "").splitlines() if line.strip()]
    return bool(lines) and all(LINE.match(line.strip()) for line in lines)


def held(path: Path, text: str | None, sylt: bool) -> str:
    """'synced', 'plain' or '': from the files beside the track, an ID3 SYLT frame, and
    its lyrics tag."""
    side = path.with_suffix(".lrc")
    if side.is_file() and is_synced(side.read_text(encoding="utf-8", errors="replace")):
        return "synced"
    if sylt or is_synced(text):
        return "synced"
    if (text or "").strip() or path.with_suffix(".txt").is_file() or side.is_file():
        return "plain"
    return ""
