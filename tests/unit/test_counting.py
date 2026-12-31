# SPDX-License-Identifier: GPL-3.0-or-later
"""What an album counts as is decided once (counting.py), as the screens decide it
(ui/src/lib/folders.svelte.js: stateOf, CHIP_OF, identifyCounts): the same for every kind of
row, which node runs here over the screens' own source."""

from __future__ import annotations

import itertools
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from gexis_curator import counting

UI = Path(__file__).parents[2] / "ui" / "src" / "lib" / "folders.svelte.js"
NODE = shutil.which("node")
STATES = (
    "new", "sure", "picked", "review", "edited", "empty", "skipped", "failed", "left",
    "working", "applying", "editing", "applied",
)  # fmt: skip
LOOSE: tuple[dict[str, Any] | None, ...] = (
    None,
    {"piles": [{}], "loose": None, "on": 0},
    {"piles": [], "loose": {"files": 2}, "on": 0},
    {"piles": [], "loose": None, "on": 2},
    {"piles": [], "loose": None, "on": 0},
    {"loose": None},
    {"again": True, "broken": "0.1.0/135"},
)
DAMAGE = (None, {"how": "waits"}, {"how": "release"}, {"how": "copy"})


def screens_code() -> str:
    """The screens' own functions, cut from their source."""
    text = UI.read_text()
    start = text.index("export const CHIP_OF")
    end = text.index("\n}\n", text.index("export function identifyCounts")) + 3
    return re.sub(r"^export ", "", text[start:end], flags=re.M)


def rows() -> list[dict[str, Any]]:
    """Every combination of what a row says that the decision reads."""
    out: list[dict[str, Any]] = []
    for place, state, stuck, stays, keeps, hand, clash in itertools.product(
        ("identify", "library"), STATES, (None, {"why": "x"}), (False, True), (False, True),
        (False, True), (False, True),
    ):  # fmt: skip
        for goes, waits, release, loose, damage in itertools.product(
            (None, "copy"), (False, True), (None, {"title": "x"}), LOOSE, DAMAGE
        ):
            out.append(
                {
                    "folder": str(len(out)), "place": place, "state": state, "stuck": stuck,
                    "stays": stays, "keeps": keeps, "hand": hand, "goes": goes,
                    "copy_waits": waits, "release": release, "loose": loose, "damage": damage,
                    "pair": {"how": "wait"} if clash else None, "unread": [],
                    "copy_gone": len(out) % 3 == 0,
                }
            )  # fmt: skip
    return out


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_every_kind_of_row_counts_as_the_screens_say(tmp_path: Path) -> None:
    every = rows()
    code = (
        screens_code()
        + """
import { readFileSync } from 'node:fs';
const rows = JSON.parse(readFileSync(process.argv[1], 'utf8'));
const stands = rows.map((r) => stateOf(r));
const each = rows.map((r) => identifyCounts([r]));
console.log(JSON.stringify({ stands, counts: identifyCounts(rows), each }));
"""
    )
    (tmp_path / "rows.json").write_text(json.dumps(every))
    done = subprocess.run(
        [NODE or "node", "--input-type=module", "-e", code, str(tmp_path / "rows.json")],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    screens = json.loads(done.stdout)
    assert [counting.stand(r) for r in every] == screens["stands"]
    ours = counting.tally(every)
    for key, value in screens["counts"].items():
        if key != "unread":
            assert ours[key] == value, key
    assert {k for k, v in ours.items() if v} <= {*screens["counts"], "aside"}
    # One at a time too, so that a difference can't hide in the sum.
    for r, one in zip(every, screens["each"], strict=True):
        mine = counting.tally([r])
        assert all(mine[k] == v for k, v in one.items() if k != "unread")
    assert Counter(counting.chip(r) for r in every).keys() >= {
        "ready",
        "gone",
        "stuck",
        "kept",
        "way",
    }


def test_a_copy_that_left_the_library_is_counted_by_itself_and_not_as_having_an_id() -> None:
    row: dict[str, Any] = {
        "folder": "a", "place": "library", "state": "sure", "stuck": None, "stays": False,
        "keeps": False, "hand": False, "goes": "copy", "copy_waits": False, "release": None,
        "loose": None, "damage": None, "pair": None, "unread": [], "copy_gone": True,
    }  # fmt: skip
    assert counting.stand(row) == "ready" and counting.chip(row) == "gone"
    count = counting.tally([row, {**row, "folder": "b", "copy_gone": False}])
    assert (count["gone"], count["ready"], count["all"], count["todo"]) == (1, 1, 2, 0)
