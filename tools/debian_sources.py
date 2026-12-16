# SPDX-License-Identifier: GPL-3.0-or-later
"""Fetch the exact Debian source packages behind the image's Debian packages, for the
release (decision 0036): GPL-3.0's section 6(d) and GPL-2.0's section 3 ask for the
corresponding source beside the object code, and for it to stay available.

Usage: python tools/debian_sources.py debian.json OUTPUT_FOLDER
debian.json is the image's /app/licences/debian.json (tools/debian_licences.py). Each
source package's files at its exact version are listed by snapshot.debian.org, fetched
from deb.debian.org while the archive still has them and from snapshot.debian.org
otherwise, checked against snapshot's SHA-1, and saved as OUTPUT_FOLDER/<source>_<version>/.
SOURCES.txt in the folder lists them. Requests to snapshot.debian.org go one a second.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import quote

SNAPSHOT = "https://snapshot.debian.org"
ARCHIVE = "https://deb.debian.org"
USER_AGENT = "gexis-curator-release (+https://github.com/gcarstoiu/gexis-curator)"
GAP = 1.0  # seconds between requests to snapshot.debian.org


def sources(rows: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Each source package once, at the version the image's binaries were built from."""
    return sorted({(str(r["source"]), str(r["source_version"])) for r in rows})


def _get(url: str) -> bytes:
    if not url.startswith("https://"):
        raise ValueError(f"not an https address: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310
        return bytes(response.read())


class Snapshot:
    """snapshot.debian.org's machine-readable interface, asked no faster than GAP."""

    def __init__(self) -> None:
        self.last = 0.0

    def get(self, path: str) -> bytes:
        wait = self.last + GAP - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            return _get(SNAPSHOT + path)
        finally:
            self.last = time.monotonic()

    def files(self, name: str, version: str) -> list[dict[str, str]]:
        """The source package's files: name, SHA-1, archive and pool path."""
        path = f"/mr/package/{quote(name)}/{quote(version)}/srcfiles?fileinfo=1"
        data = json.loads(self.get(path))
        out = []
        for entry in data["result"]:
            info = data["fileinfo"][entry["hash"]][0]
            out.append(
                {
                    "name": info["name"],
                    "sha1": entry["hash"],
                    "archive": info["archive_name"],
                    "path": info["path"],
                }
            )
        return out


def _sha1(body: bytes) -> str:
    # snapshot.debian.org names each file by its SHA-1. The files' integrity rests on the
    # .dsc's SHA-256 list (checked()), not on this.
    return hashlib.sha1(body, usedforsecurity=False).hexdigest()


def fetch(snapshot: Snapshot, file: dict[str, str], into: Path) -> str:
    """Save one file, checked against its SHA-1; returns where it came from."""
    target = into / file["name"]
    if target.exists() and _sha1(target.read_bytes()) == file["sha1"]:
        return "already here"
    places = [
        (f"{ARCHIVE}/{file['archive']}{file['path']}/{quote(file['name'])}", False),
        (f"/file/{file['sha1']}", True),
    ]
    for url, from_snapshot in places:
        try:
            body = snapshot.get(url) if from_snapshot else _get(url)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                continue
            raise
        if _sha1(body) != file["sha1"]:
            raise ValueError(f"{file['name']} from {url} doesn't match its SHA-1")
        target.write_bytes(body)
        return "snapshot.debian.org" if from_snapshot else "deb.debian.org"
    raise FileNotFoundError(f"{file['name']} is in neither the archive nor snapshot")


def checked(into: Path) -> None:
    """Every file the source package's .dsc lists is here, with the SHA-256 it gives."""
    dsc = next(into.glob("*.dsc"), None)
    if dsc is None:
        raise FileNotFoundError(f"no .dsc in {into.name}")
    text = dsc.read_text(encoding="utf-8", errors="replace")
    block = re.search(r"^Checksums-Sha256:[ \t]*\n((?:[ \t]+\S+ \d+ \S+\n?)+)", text, re.M)
    if block is None:
        raise ValueError(f"{dsc.name} lists no SHA-256 checksums")
    for line in block.group(1).splitlines():
        digest, _size, name = line.split()
        body = (into / name).read_bytes()
        if hashlib.sha256(body).hexdigest() != digest:
            raise ValueError(f"{name} doesn't match the SHA-256 in {dsc.name}")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: python tools/debian_sources.py debian.json OUTPUT_FOLDER", file=sys.stderr)
        return 2
    rows = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    out = Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    snapshot = Snapshot()
    listed = []
    for name, version in sources(rows):
        into = out / f"{name}_{version}"
        into.mkdir(exist_ok=True)
        files = snapshot.files(name, version)
        if not files:
            raise FileNotFoundError(f"snapshot.debian.org lists no files for {name} {version}")
        for file in files:
            fetch(snapshot, file, into)
        checked(into)
        listed.append(f"{name} {version}: " + ", ".join(f["name"] for f in files))
        print(f"{name} {version}: {len(files)} files")
    (out / "SOURCES.txt").write_text(
        "The Debian source packages behind the Debian packages in this image, each at the\n"
        "exact version its binaries were built from. Unpack one with: dpkg-source -x <name>.dsc\n\n"
        + "\n".join(listed)
        + "\n",
        encoding="utf-8",
    )
    print(f"{len(listed)} source packages saved in {out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
