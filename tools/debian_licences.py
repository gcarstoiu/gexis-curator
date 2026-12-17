# SPDX-License-Identifier: GPL-3.0-or-later
"""List every Debian package in the image with its source package and licences.

Run in the image as built, as the image build does:
    python tools/debian_licences.py /app/licences/debian.json
It writes the list as JSON and exits 1 when a package is outside Debian's main area,
has no copyright file, or names the AGPL (ph-first-release, M16; the wiki's Third-party page).

The licences are read from each package's machine-readable copyright file (Debian's
copyright-format 1.0): the licence named for each group of files. A file in another
form is listed as "not machine-readable". These packages are separate programs and
libraries, shipped beside the curator, not combined with it (GPL-3.0, section 5's
"aggregate"), so they are not checked against GPL-3.0 one by one: Debian's main area
admits free software only, and their sources are published with each release
(decision 0036).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

STATUS = Path("/var/lib/dpkg/status")
DOCS = Path("/usr/share/doc")
NOT_MACHINE_READABLE = "not machine-readable"
_AGPL = re.compile(r"\bAGPL|Affero", re.IGNORECASE)


def stanzas(text: str) -> list[dict[str, str]]:
    """The paragraphs of a Debian control file, each as its fields; a continuation
    line (starting with a space or tab) joins the field above it."""
    out: list[dict[str, str]] = []
    for block in re.split(r"\n[ \t]*\n", text):
        fields: dict[str, str] = {}
        key = ""
        for line in block.splitlines():
            if not line.strip() and not key:
                continue
            if line[:1] in (" ", "\t") and key:
                fields[key] += "\n" + line.strip()
            elif ":" in line:
                key, _, value = line.partition(":")
                key = key.strip()
                fields[key] = value.strip()
        if fields:
            out.append(fields)
    return out


def installed(status: str) -> list[dict[str, str]]:
    """Every installed package: name, version, architecture, section, and its source
    package and source version (which differ from the binary's for a rebuild, +b1)."""
    rows = []
    for fields in stanzas(status):
        if not fields.get("Status", "").endswith(" installed"):
            continue
        name, version = fields["Package"], fields["Version"]
        source, source_version = name, version
        if "Source" in fields:
            found = re.fullmatch(r"(\S+)(?:\s+\((.+)\))?", fields["Source"])
            if found:
                source = found.group(1)
                source_version = found.group(2) or version
        rows.append(
            {
                "package": name,
                "version": version,
                "architecture": fields.get("Architecture", ""),
                "section": fields.get("Section", ""),
                "source": source,
                "source_version": source_version,
            }
        )
    return rows


def licences(copyright_text: str) -> list[str] | None:
    """The licences a machine-readable copyright file names for its files, as written
    there (Debian's short names), or None for a file in another form."""
    paragraphs = stanzas(copyright_text)
    if not paragraphs or "copyright-format" not in paragraphs[0].get("Format", ""):
        return None
    names = {
        p["License"].split("\n", 1)[0].strip()
        for p in paragraphs
        if "Files" in p and p.get("License", "").strip()
    }
    return sorted(names, key=str.lower)


def refusals(row: dict[str, object], text: str = "") -> list[str]:
    """Why a package can't ship as it is: outside main, no notices, or the AGPL. A
    copyright file in another form that mentions the AGPL at all is read by hand first."""
    why = []
    section = str(row["section"])
    if section.split("/", 1)[0] in ("contrib", "non-free", "non-free-firmware"):
        why.append(f"from Debian's {section.split('/', 1)[0]} area, not main")
    if not row["copyright"]:
        why.append("no copyright file, so its notices can't ship")
    names = row["licences"]
    if isinstance(names, list) and any(_AGPL.search(n) for n in names):
        why.append("names the AGPL")
    elif names == NOT_MACHINE_READABLE and _AGPL.search(text):
        why.append("its copyright file mentions the AGPL; read it first")
    return why


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python tools/debian_licences.py OUTPUT.json", file=sys.stderr)
        return 2
    rows: list[dict[str, object]] = []
    texts: dict[str, str] = {}
    for package in installed(STATUS.read_text(encoding="utf-8")):
        copyright_file = DOCS / package["package"] / "copyright"
        exists = copyright_file.is_file()
        text = copyright_file.read_text(encoding="utf-8", errors="replace") if exists else ""
        found = licences(text) if exists else None
        texts[package["package"]] = text
        rows.append(
            {
                **package,
                "copyright": f"{copyright_file}" if exists else "",
                "licences": found if found is not None else NOT_MACHINE_READABLE,
            }
        )
    rows.sort(key=lambda row: str(row["package"]))
    Path(argv[1]).write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    refused = [(row, refusals(row, texts[str(row["package"])])) for row in rows]
    refused = [(row, why) for row, why in refused if why]
    for row, why in refused:
        print(f"{row['package']} {row['version']}: {'; '.join(why)} - check it first")
    sources = {(row["source"], row["source_version"]) for row in rows}
    shipped = len(rows) - len(refused)
    print(
        f"{shipped} of {len(rows)} Debian packages can ship, from {len(sources)} source packages."
    )
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
