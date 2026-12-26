# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder with one album twice, as FLAC and as MP3 or with a second file of each track: its
files as copies of the album, each of one format as far as may be, the better one first, as
Duplicates ranks them (duplicates.Copy). It was taken for two albums, each a mix of the two,
and Rename left both in one folder (review of release candidate 31)."""

from __future__ import annotations

from collections.abc import Hashable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    """One file, as far as which copy it belongs to goes by it."""

    name: str
    spot: Hashable  # which track of the album it is
    format: str = ""
    rate: int = 0
    depth: int = 0
    kbps: int = 0
    silent: bool = False  # known not to play

    @property
    def good(self) -> tuple[int, ...]:
        return not self.silent, self.depth, self.rate, self.kbps


def copies(tracks: Sequence[Track]) -> list[list[str]]:
    """The names of each copy's files, the best copy first."""
    every = {t.spot for t in tracks}
    made: list[list[Track]] = []
    for kind in dict.fromkeys(t.format for t in tracks):
        spots: dict[Hashable, list[Track]] = {}
        for track in (t for t in tracks if t.format == kind):
            spots.setdefault(track.spot, []).append(track)
        for files in spots.values():
            # "01.flac" before "01 (1).flac", where neither sounds better.
            files.sort(key=lambda t: (tuple(-int(g) for g in t.good), len(t.name), t.name))
        for n in range(max(map(len, spots.values()))):
            made.append([files[n] for files in spots.values() if n < len(files)])
    out: list[list[Track]] = []
    for some in sorted(made, key=len, reverse=True):
        # The tracks one format lacks are in another, as where some were bought anew.
        mine = {t.spot for t in some}
        lack = (c for c in out if len(c) < len(every) and not mine & {t.spot for t in c})
        rest = next(lack, None)
        if rest is None:
            out.append(list(some))
        else:
            rest += some
    order = {t.name: n for n, t in enumerate(tracks)}
    out.sort(key=_rank, reverse=True)
    return [sorted((t.name for t in copy), key=order.__getitem__) for copy in out]


def _rank(files: Sequence[Track]) -> tuple[object, ...]:
    from .checks import LOSSLESS
    from .duplicates import Copy

    whole = {(1, n): ("", 0.0) for n, t in enumerate(files) if not t.silent}
    copy = Copy("", "", "", tracks=whole)
    copy.lossless = all(t.format in LOSSLESS for t in files)
    copy.depth, copy.rate = min(t.depth for t in files), min(t.rate for t in files)
    copy.kbps = round(sum(t.kbps for t in files) / len(files))
    return copy.rank()
