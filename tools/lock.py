#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The exact Python packages of the image and of the tests, with their checksums:

    python tools/lock.py            the versions of the lock files there, checksums anew
    python tools/lock.py --newest   the newest versions pyproject.toml allows

Writes requirements.lock (what the image installs) and requirements-dev.lock (what the tests
install: the same versions, without the sound analysis and with the test tools). pip works
out what is needed, in the image's Python and on its platform; PyPI says the checksums of
every file of each version, so that another platform can install from the lists too.
Asks PyPI, so it runs by hand, never in a build."""

import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {"requirements.lock": ".[analysis]", "requirements-dev.lock": ".[dev]"}


def named(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def pins(path: Path) -> dict[str, str]:
    """The versions a lock file names."""
    found = re.findall(r"^([A-Za-z0-9._-]+)==([^\s\\]+)", path.read_text(), re.M)
    return {named(name): version for name, version in found}


def needed(what: str, held: dict[str, str]) -> dict[str, str]:
    """What pip would install for it, held to the versions given."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as constraints:
        constraints.write("".join(f"{name}=={version}\n" for name, version in held.items()))
        constraints.flush()
        command = [sys.executable, "-m", "pip", "install", "--quiet", "--dry-run", "--report", "-"]
        command += ["--ignore-installed", "--constraint", constraints.name, what]
        done = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)  # noqa: S603
    found = {}
    for package in json.loads(done.stdout)["install"]:
        name = named(package["metadata"]["name"])
        if name != "gexis-curator":
            found[name] = package["metadata"]["version"]
    return found


def checksums(name: str, version: str) -> list[str]:
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    with urllib.request.urlopen(url, timeout=30) as answer:
        files = json.load(answer)["urls"]
    return sorted({file["digests"]["sha256"] for file in files if not file["yanked"]})


def main() -> None:
    held: dict[str, str] = {}
    if "--newest" not in sys.argv:
        for name in FILES:
            if (ROOT / name).exists():
                held = {**pins(ROOT / name), **held}
    for path, what in FILES.items():
        found = needed(what, held)
        held = {**found, **held}  # the tests get the image's versions
        lines = [f"# Made by tools/lock.py for {what}: exact versions and their checksums."]
        for name, version in sorted(found.items()):
            sums = checksums(name, version)
            if not sums:
                sys.exit(f"PyPI has no file for {name} {version}")
            lines.append(f"{name}=={version} \\")
            lines.append(" \\\n".join(f"    --hash=sha256:{digest}" for digest in sums))
        (ROOT / path).write_text("\n".join(lines) + "\n")
        print(f"{path}: {len(found)} packages")


if __name__ == "__main__":
    main()
