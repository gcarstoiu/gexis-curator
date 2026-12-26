# SPDX-License-Identifier: GPL-3.0-or-later
"""Every window of the screens says so with use:onTop (ui/src/lib/onTop.js), which gives Escape
to the one on top alone, keeps Tab inside it and gives the focus back. Each used to listen for
Escape by itself, and one press closed Find a cover and the Edit beneath it."""

from __future__ import annotations

import re
from pathlib import Path

UI = Path(__file__).parents[2] / "ui" / "src"
WINDOW = re.compile(r'aria-modal="true"|class="cq-drawer"|role="menu"')


def lines() -> list[tuple[str, str]]:
    return [
        (f"{path.relative_to(UI)}:{number}", line)
        for path in sorted([*UI.rglob("*.js"), *UI.rglob("*.svelte")])
        for number, line in enumerate(path.read_text().splitlines(), 1)
    ]


def test_every_window_is_on_top_while_it_is_open() -> None:
    windows = [(at, line) for at, line in lines() if WINDOW.search(line)]
    assert len(windows) > 40
    without = [at for at, line in windows if "use:onTop={" not in line]
    assert not without, "Give it use:onTop, with what Escape does:\n" + "\n".join(without)


def test_no_screen_listens_for_escape_by_itself() -> None:
    found = [at for at, line in lines() if "'Escape'" in line and "lib/onTop.js" not in at]
    assert not found, "Escape is for use:onTop alone:\n" + "\n".join(found)
