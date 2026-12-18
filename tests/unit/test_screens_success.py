# SPDX-License-Identifier: GPL-3.0-or-later
"""The screens take any 2xx answer as done (ui/src/lib/api.js isOk): the Review screen once
took a queued look-up, answered 202, for a refusal because it looked for 200 (rc.13
findings). A screen comparing a status with one success code fails this test."""

from __future__ import annotations

import re
from pathlib import Path

UI = Path(__file__).parents[2] / "ui" / "src"
ONE_CODE = re.compile(r"status\s*[!=]==?\s*20\d\b")


def test_no_screen_waits_for_one_success_code() -> None:
    found = [
        f"{path.relative_to(UI)}:{number}: {line.strip()}"
        for path in sorted([*UI.rglob("*.js"), *UI.rglob("*.svelte")])
        if path.name != "api.js"
        for number, line in enumerate(path.read_text().splitlines(), 1)
        if ONE_CODE.search(line)
    ]
    assert not found, "Use isOk() for success:\n" + "\n".join(found)
