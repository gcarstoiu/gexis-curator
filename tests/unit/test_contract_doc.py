# SPDX-License-Identifier: GPL-3.0-or-later
"""The wiki's Plugin contract page and the code say the same (Phase 10, criterion 1;
decision 0050): each table the contract gives is compared with what the service checks or
sends. The page is read from a clone of the wiki: CURATOR_WIKI, else the clone beside the
repository, ~/projects/gexis-curator-wiki."""

from __future__ import annotations

import os
import re
from pathlib import Path

from gexis_curator import messages, packages, plugins

WIKI = Path(os.environ.get("CURATOR_WIKI") or Path(__file__).parents[3] / "gexis-curator-wiki")
DOC = (WIKI / "Plugin-contract.md").read_text(encoding="utf-8")
MB = 1024 * 1024


def table(heading: str) -> list[list[str]]:
    """The rows of the first table under a heading, each as its cells."""
    lines = DOC.split(f"\n{heading}\n", 1)[1].splitlines()
    rows = []
    started = False
    for line in lines:
        if line.startswith("|"):
            started = True
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not set(cells[0]) <= {"-", " "}:
                rows.append(cells)
        elif started:
            break
    return rows[1:]  # without the header row


def names(heading: str) -> set[str]:
    """The first column's names, written as `code`."""
    return {re.fullmatch(r"`([^`]+)`", row[0]).group(1) for row in table(heading)}  # type: ignore[union-attr]


def test_the_version_is_the_one_served() -> None:
    found = re.search(r"\*\*Version:\*\* `(\d+)`", DOC)
    assert found and {int(found.group(1))} == plugins.CONTRACTS


def test_manifest_fields() -> None:
    assert names("### Manifest fields") == plugins.FIELDS


def test_the_forms_named_are_the_forms_read() -> None:
    form = next(row for row in table("### Manifest fields") if row[0] == "`form`")
    assert set(re.findall(r"`([a-z]+)`", form[1])) == plugins.FORMS


def test_setting_fields_types_and_scopes() -> None:
    assert names("### Setting fields") == plugins.SETTING_FIELDS
    assert names("### Setting types") == plugins.TYPES
    assert names("### Setting scopes") == plugins.SCOPES


def test_kinds() -> None:
    assert names("### Plugin kinds") == plugins.KINDS
    assert names("### Built-in kinds") == plugins.BUILTIN_KINDS


def test_a_notifier_s_message_and_events() -> None:
    assert names("#### Message fields") == set(messages.TEST)
    said = messages.message({"kind": "match", "library": "1"}, {"name": "Music"}, [])
    assert said is not None and set(said) == set(messages.TEST)
    assert names("#### Events") == {*messages.EVENTS.values(), "test"}


def test_package_limits() -> None:
    limits = {row[0]: row[1] for row in table("### Package limits")}
    assert limits == {
        "Packed": f"{packages.MAX_BYTES // MB} MB",
        "Unpacked": f"{packages.MAX_UNPACKED // MB} MB",
        "Files": str(packages.MAX_FILES),
    }
