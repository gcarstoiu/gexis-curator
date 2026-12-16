# SPDX-License-Identifier: GPL-3.0-or-later
"""Fetch the exact Debian source packages behind the image's Debian packages, for the
release (decision 0036): GPL-3.0's section 6(d) and GPL-2.0's section 3 ask for the
corresponding source beside the object code, and for it to stay available.

Usage: python tools/debian_sources.py debian.json OUTPUT_FOLDER
debian.json is the image's /app/licences/debian.json (tools/debian_licences.py). For
each source package at its exact version, snapshot.debian.org lists its files; the .dsc
and the files it lists are fetched from deb.debian.org while the archive still has them,
from snapshot.debian.org otherwise, and checked against the .dsc's sizes and SHA-256.
They are saved as OUTPUT_FOLDER/<source>_<version>/, listed in OUTPUT_FOLDER/SOURCES.txt.
Requests to snapshot.debian.org go one a second.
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
# Archives deb.debian.org serves, tried before snapshot.debian.org.
MIRRORED = ("debian", "debian-security")
USER_AGENT = "gexis-curator-release (+https://github.com/gcarstoiu/gexis-curator)"
GAP = 1.0  # seconds between requests to snapshot.debian.org


def sources(rows: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Each source package once, at the version the image's binaries were built from."""
    return sorted({(str(r["source"]), str(r["source_version"])) for r in rows})


def dsc_name(name: str, version: str) -> str:
    """The .dsc's file name: the version without its epoch."""
    return f"{name}_{version.split(':', 1)[-1]}.dsc"


def listed(dsc: str) -> list[tuple[str, int, str]]:
    """The files a .dsc lists, each with its size and SHA-256."""
    block = re.search(r"^Checksums-Sha256:[ \t]*\n((?:[ \t]+\S+ \d+ \S+\n?)+)", dsc, re.M)
    if block is None:
        raise ValueError("the .dsc lists no SHA-256 checksums")
    out = []
    for line in block.group(1).splitlines():
        digest, size, name = line.split()
        out.append((name, int(size), digest))
    return out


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

    def files(self, name: str, version: str) -> dict[str, dict[str, str]]:
        """The source package's files, by every name each has in Debian's archives, with
        its SHA-1, archive and pool path. One file can have several names: an upstream
        tarball kept for a newer version is the same file under a new name."""
        path = f"/mr/package/{quote(name)}/{quote(version)}/srcfiles?fileinfo=1"
        return places(json.loads(self.get(path)))


def places(data: dict[str, Any]) -> dict[str, dict[str, str]]:
    """snapshot.debian.org's srcfiles answer, by file name; a name the archive still
    serves wins over one only snapshot has."""
    out: dict[str, dict[str, str]] = {}
    for entry in data["result"]:
        for info in data["fileinfo"][entry["hash"]]:
            place = {"sha1": entry["hash"], "archive": info["archive_name"], "path": info["path"]}
            known = out.get(info["name"])
            if known is None or (known["archive"] not in MIRRORED and place["archive"] in MIRRORED):
                out[info["name"]] = place
    return out


def _sha1(body: bytes) -> str:
    # snapshot.debian.org names each file by its SHA-1. The files' integrity rests on the
    # .dsc's SHA-256 list, checked in main(), not on this.
    return hashlib.sha1(body, usedforsecurity=False).hexdigest()


def fetch(snapshot: Snapshot, name: str, place: dict[str, str], into: Path) -> bytes:
    """Save one file, checked against its SHA-1: from deb.debian.org while the archive
    still has it, else from snapshot.debian.org."""
    target = into / name
    if target.exists():
        body = target.read_bytes()
        if _sha1(body) == place["sha1"]:
            return body
    urls = []
    if place["archive"] in MIRRORED:
        urls.append(f"{ARCHIVE}/{place['archive']}{place['path']}/{quote(name)}")
    urls.append(f"/file/{place['sha1']}")
    for url in urls:
        try:
            body = _get(url) if url.startswith("https://") else snapshot.get(url)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                continue
            raise
        if _sha1(body) != place["sha1"]:
            raise ValueError(f"{name} from {url} doesn't match its SHA-1")
        target.write_bytes(body)
        return body
    raise FileNotFoundError(f"{name} is in neither the archive nor snapshot.debian.org")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: python tools/debian_sources.py debian.json OUTPUT_FOLDER", file=sys.stderr)
        return 2
    rows = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    out = Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    snapshot = Snapshot()
    lines = []
    for name, version in sources(rows):
        into = out / f"{name}_{version.split(':', 1)[-1]}"
        into.mkdir(exist_ok=True)
        known = snapshot.files(name, version)
        dsc = dsc_name(name, version)
        if dsc not in known:
            raise FileNotFoundError(f"snapshot.debian.org has no {dsc}")
        parts = listed(fetch(snapshot, dsc, known[dsc], into).decode("utf-8", "replace"))
        for part, size, digest in parts:
            if part not in known:
                raise FileNotFoundError(f"snapshot.debian.org has no {part}, listed in {dsc}")
            body = fetch(snapshot, part, known[part], into)
            if len(body) != size or hashlib.sha256(body).hexdigest() != digest:
                raise ValueError(f"{part} doesn't match the size and SHA-256 in {dsc}")
        lines.append(f"{name} {version}: {dsc}, " + ", ".join(p[0] for p in parts))
        print(f"{name} {version}: {len(parts) + 1} files")
    (out / "SOURCES.txt").write_text(
        "The Debian source packages behind the Debian packages in this image, each at the\n"
        "exact version its binaries were built from. Unpack one with: dpkg-source -x <name>.dsc\n\n"
        + "\n".join(lines)
        + "\n",
        encoding="utf-8",
    )
    print(f"{len(lines)} source packages saved in {out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
