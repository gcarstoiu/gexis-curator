# SPDX-License-Identifier: GPL-3.0-or-later
"""A stable call may take and answer more, never less (tools/check_promise.py, decision 0140)."""

from __future__ import annotations

import sys
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from calls_for_tests import described

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from check_promise import broken

Doc = dict[str, Any]


def _job(doc: Doc) -> Doc:
    found: Doc = doc["components"]["schemas"]["Job"]
    return found


def _history(doc: Doc) -> Doc:
    found: Doc = doc["paths"]["/api/history"]["get"]
    return found


LESS: dict[str, Callable[[Doc], Any]] = {
    "is gone": lambda d: d["paths"].pop("/api/health"),
    "is no longer stable": lambda d: _history(d).update({"x-stability": "internal"}),
    "jobs[].units.done is gone": lambda d: _job(d)["properties"]["units"]["properties"].pop("done"),
    "jobs[].state can be missing now": lambda d: _job(d)["required"].remove("state"),
    "jobs[].id can now be string": lambda d: _job(d)["properties"]["id"].update(type="string"),
    "jobs[].state can now be lost": lambda d: _job(d)["properties"]["state"]["enum"].append("lost"),
    "no longer takes before": lambda d: _history(d)["parameters"].pop(),
    "needs limit now": lambda d: _history(d)["parameters"][1].update(required=True),
}


@pytest.mark.parametrize("says", LESS)
def test_less_than_was_promised_is_told(says: str) -> None:
    new = deepcopy(described())
    LESS[says](new)
    assert any(told.endswith(f": {says}") for told in broken(described(), new))


def test_more_than_was_promised_is_no_fault() -> None:
    new = deepcopy(described())
    _job(new)["properties"]["also"] = {"type": "string"}
    also = {"name": "also", "in": "query", "required": False, "schema": {"type": "string"}}
    _history(new)["parameters"].append(also)
    assert broken(described(), new) == []
