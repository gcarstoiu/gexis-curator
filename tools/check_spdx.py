# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that every source file starts with the project's SPDX licence line.

Run from the repository: python tools/check_spdx.py. Lists the files without
the line and exits 1 if there are any (Phase 3, criterion 7).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

LINE = "SPDX-License-Identifier: GPL-3.0-or-later"
SUFFIXES = {".c", ".py", ".js", ".mjs", ".ts", ".svelte", ".astro", ".css", ".html", ".sh"}
NAMES = {"Dockerfile"}
# The approved design is kept as exported, for reference (design/README.md).
SKIPPED = ("design/",)
# A shebang or a doctype may come first.
HEAD_LINES = 3


def source_files(root: Path) -> list[Path]:
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],  # noqa: S607
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return [
        root / name
        for name in listed
        if not name.startswith(SKIPPED)
        and (Path(name).suffix in SUFFIXES or Path(name).name in NAMES)
        and (root / name).is_file()
    ]


def missing(paths: list[Path]) -> list[Path]:
    without = []
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as handle:
            head = [handle.readline() for _ in range(HEAD_LINES)]
        if not any(LINE in line for line in head):
            without.append(path)
    return without


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    paths = source_files(root)
    without = missing(paths)
    for path in without:
        print(f"{path.relative_to(root)}: no '{LINE}' line at the top")
    print(f"{len(paths) - len(without)} of {len(paths)} source files carry the licence line.")
    return 1 if without else 0


if __name__ == "__main__":
    sys.exit(main())
