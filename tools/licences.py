# SPDX-License-Identifier: GPL-3.0-or-later
"""List the licence of every installed Python package, and check each against GPL-3.0.

Run in the environment to be shipped, as the image build does:
    python tools/licences.py licences-python.json
It writes the list as JSON and exits 1 if a licence is unknown or not on the
list of licences compatible with GPL-3.0-or-later (Phase 3, criterion 7).
"""

from __future__ import annotations

import json
import re
import sys
from importlib import metadata
from pathlib import Path

# Compatible with GPL-3.0-or-later (gnu.org's licence list, checked in Phase 1,
# the wiki's Third-party page). A package under anything else stops the build until checked.
COMPATIBLE = {
    "0BSD",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "CC0-1.0",
    "GPL-2.0-or-later",
    "GPL-3.0-only",
    "GPL-3.0-or-later",
    "ISC",
    "LGPL-2.1-or-later",
    "LGPL-3.0-or-later",
    "MIT",
    # Pillow's: the CMU form of the Historical Permission Notice and Disclaimer, which
    # gnu.org's list has as compatible (read on 23 December 2026). The libraries built into
    # its wheel were checked by hand, the wiki's Third-party page.
    "MIT-CMU",
    "MPL-2.0",
    "PSF-2.0",
    "Unlicense",
    "Zlib",
}

# AGPL parts bundled with their source offered beside each release (decision 0046), by
# name: an AGPL package not listed here still stops the build.
AGPL_BUNDLED = {"essentia-tensorflow"}
AGPL = {"AGPL-3.0-only", "AGPL-3.0-or-later"}

# Older packages state their licence only as a classifier.
CLASSIFIERS = {
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: BSD License": "BSD-3-Clause",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: GNU General Public License v2 or later (GPLv2+)": (
        "GPL-2.0-or-later"
    ),
    "License :: OSI Approved :: GNU General Public License v3 or later (GPLv3+)": (
        "GPL-3.0-or-later"
    ),
    "License :: OSI Approved :: GNU Lesser General Public License v2 or later (LGPLv2+)": (
        "LGPL-2.1-or-later"
    ),
}

# Short licence fields seen in practice, as SPDX identifiers.
FIELDS = {"Apache 2.0": "Apache-2.0", "Apache License 2.0": "Apache-2.0", "MIT License": "MIT"}

THIS_PROJECT = "gexis-curator"


def licence_of(dist: metadata.Distribution) -> str:
    """The package's licence as an SPDX expression, or '' when it states none we can read."""
    meta = dist.metadata
    expression = meta.get("License-Expression")
    if expression:
        return str(expression).strip()
    field = (meta.get("License") or "").strip()
    if field in COMPATIBLE:
        return field
    if field in FIELDS:
        return FIELDS[field]
    found = [CLASSIFIERS[c] for c in meta.get_all("Classifier") or [] if c in CLASSIFIERS]
    return " OR ".join(sorted(set(found)))


def compatible(expression: str, name: str = "") -> bool:
    """True when every AND-part has at least one compatible choice. No nesting is expected.
    The AGPL counts only for the packages named in AGPL_BUNDLED."""
    if not expression:
        return False
    allowed = COMPATIBLE | (AGPL if name.lower() in AGPL_BUNDLED else set())
    for part in re.split(r"\s+AND\s+", expression.strip("() ")):
        choices = [c.strip("() ") for c in re.split(r"\s+OR\s+", part)]
        if not any(c in allowed for c in choices):
            return False
    return True


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python tools/licences.py OUTPUT.json", file=sys.stderr)
        return 2
    rows = []
    for dist in metadata.distributions():
        name = str(dist.metadata["Name"])
        if name.lower() == THIS_PROJECT:
            continue
        rows.append({"name": name, "version": dist.version, "licence": licence_of(dist)})
    rows.sort(key=lambda row: row["name"].lower())
    Path(argv[1]).write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    refused = [row for row in rows if not compatible(row["licence"], row["name"])]
    for row in refused:
        stated = row["licence"] or "no licence found"
        print(f"{row['name']} {row['version']}: {stated} - check it against GPL-3.0 first")
    print(f"{len(rows) - len(refused)} of {len(rows)} packages have a compatible licence.")
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
