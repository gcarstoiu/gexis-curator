# SPDX-License-Identifier: GPL-3.0-or-later
"""Kinds of job used by the job-queue tests. They run in real worker processes,
which import this module by its name, so it stays on the tests' import path."""

import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from gexis_curator.slots import SlotClient


def _note(params: Mapping[str, Any], line: str) -> None:
    with Path(params["log"]).open("a", encoding="utf-8") as log:
        log.write(line + "\n")


def record(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, str]:
    """Notes the album, takes a while, and returns it."""
    _note(params, subject)
    time.sleep(params.get("sleep", 0))
    return {"album": subject}


def ask(subject: str, params: Mapping[str, Any], slots: SlotClient) -> int:
    """Asks for a turn for the host a few times, noting when each was given."""
    for _ in range(params["asks"]):
        slots.slot(params["host"])
        _note(params, f"{time.monotonic()} {subject}")
        slots.answered(params["host"], 200)
    return int(params["asks"])


def fussy(subject: str, _params: Mapping[str, Any], _slots: SlotClient) -> str:
    if subject == "bad":
        raise ValueError("no such album")
    return subject
