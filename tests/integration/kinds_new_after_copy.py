# SPDX-License-Identifier: GPL-3.0-or-later
"""Stands in for matching.match_album where music came into a copied folder: with it the
folder's files don't fit any release well enough (a review), else as kinds_for_tests does."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from kinds_for_tests import _candidate, fake_match

from gexis_curator.slots import SlotClient


def new_match(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    if (Path(params["root"]) / subject / "05 New.mp3").exists():
        near = {**_candidate("right", 0.3), "missing_tracks": 1, "extra_files": ["05 New.mp3"]}
        return {"state": "review", "candidates": [near], "acoustid": False, "files": 3,
                "recordings": 0}  # fmt: skip
    return fake_match(subject, params, slots)
