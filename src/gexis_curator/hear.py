# SPDX-License-Identifier: GPL-3.0-or-later
"""How damaged a file is, and whether anyone would hear it (decision 0125). curator-hear
(native/hear.c) decodes it whole with FFmpeg's decoders, past what can't be decoded as players do,
and says where nothing came of it: when, for how long, and how loud the music is around it.

What it can tell depends on the sort of file. Every frame of FLAC and WavPack, and every page of
an Ogg file, has a checksum: no damage goes unnoticed. Apple Lossless and AAC mostly stumble over
theirs. An MP3 or WMA file with a few wrong bytes in a frame makes a sound of them; WAV, AIFF and
DSF files hold bare sound, in which any byte is as good as another."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

PROGRAM = "curator-hear"

# How damaged music sounds. The limits are a judgement, not a measurement of listeners: a gap
# is noticed the sooner the longer it is, and none in silence.
HARDLY, PROBABLY, CLEARLY, SILENT = 1, 2, 3, 4
# Seconds lost in all, the longest gap, and how many gaps, from which it is probably heard; and
# from which clearly.
LOST, LONGEST, PLACES = 1.0, 0.25, 10
MUCH, LONG = 2.0, 1.0
# Music quieter than this (dB below full scale) around a gap hides it, unless it is a long one.
QUIET = -50.0
# Louder than any music by this much, it is noise the damage makes. Whole MP3s of the test music
# reached 2.1 times full scale.
NOISE = 4.0
# How many places are kept of one file, for its line on the page.
KEPT = 60


@dataclass(frozen=True)
class Gap:
    at: float
    took: float
    loud: float


@dataclass(frozen=True)
class Heard:
    """What came of a file decoded whole. gaps: the first of them; more: how many others."""

    opened: bool
    length: float
    end: float
    gaps: tuple[Gap, ...]
    more: int
    lost: float
    longest: float
    errors: int
    peak: float

    @property
    def places(self) -> int:
        return len(self.gaps) + self.more

    def but(self, gaps: Sequence[Gap], end: float | None = None) -> Heard:
        """The same, with other gaps."""
        return replace(
            self,
            gaps=tuple(gaps),
            more=0,
            lost=sum(g.took for g in gaps),
            longest=max((g.took for g in gaps), default=0.0),
            end=self.end if end is None else end,
        )

    def grade(self) -> int:
        """How likely what is lost is heard; 0 where nothing is."""
        if not self.opened:
            return SILENT
        noise = self.peak >= NOISE and self.errors > 0
        if not self.gaps:
            return CLEARLY if noise else 0
        if noise or self.lost >= MUCH or self.longest >= LONG:
            return CLEARLY
        heard = [g for g in self.gaps if g.loud > QUIET or g.took >= LONGEST]
        long = max((g.took for g in heard), default=0.0)
        if sum(g.took for g in heard) >= LOST or long >= LONGEST:
            return PROBABLY
        return PROBABLY if len(heard) + self.more >= PLACES else HARDLY

    def line(self) -> list[list[float]]:
        """Where it is damaged, for its line on the page: neighbours as one where there are too
        many to tell apart."""
        near, out = 0.0, [[g.at, g.took] for g in self.gaps]
        while len(out) > KEPT:
            near = near * 2 or max(self.end, 1) / 400
            joined = out[:1]
            for at, took in out[1:]:
                before = joined[-1]
                if at - (before[0] + before[1]) < near:
                    before[1] = at + took - before[0]
                else:
                    joined.append([at, took])
            out = joined
        return [[round(at, 2), round(took, 3)] for at, took in out]


def hear(path: Path, wait: float) -> Heard | None:
    """A file decoded from beginning to end; None where the program isn't there, or didn't end in
    time: then nothing is known, and nothing is said."""
    try:
        done = subprocess.run(  # noqa: S603
            [PROGRAM, str(path)], capture_output=True, timeout=wait, check=False
        )
        said: Mapping[str, Any] = json.loads(done.stdout)
    except OSError, subprocess.SubprocessError, ValueError:
        return None
    return Heard(
        opened=bool(said["opened"]),
        length=float(said["length"]),
        end=float(said["end"]),
        gaps=tuple(Gap(*map(float, g)) for g in said["gaps"]),
        more=int(said["more"]),
        lost=float(said["lost"]),
        longest=float(said["longest"]),
        errors=int(said["errors"]),
        peak=float(said["peak"]),
    )


def patience(path: Path) -> float:
    """How long a file may take, in seconds: far longer than it does, however large it is."""
    return 120 + path.stat().st_size / (2 << 20)
