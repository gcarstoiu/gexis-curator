# SPDX-License-Identifier: GPL-3.0-or-later
"""Download the test sample listed in tests/sample/albums.json.

Each album goes in <dest>/<MusicBrainz release ID>/. Every file is checked
against the SHA-1 the Internet Archive publishes; files already present with
the right checksum are skipped, so a run can stop and resume. The audio never
goes into Git.
"""

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath

USER_AGENT = "gexis-curator-sample/0.1.0 ( https://github.com/gcarstoiu/gexis-curator )"
DOWNLOAD = "https://archive.org/download/"


def sha1_of(path):
    digest = hashlib.sha1()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def target(dest, release, name):
    parts = PurePosixPath(name).parts
    if not parts or any(part in ("", ".", "..") for part in parts) or PurePosixPath(name).is_absolute():
        raise ValueError(f"unsafe file name: {name!r}")
    return dest.joinpath(release, *parts)


def fetch(url, path, user_agent, interval):
    partial = path.with_name(path.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    for attempt in range(5):
        time.sleep(interval)
        try:
            with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as out:
                for block in iter(lambda: response.read(1 << 20), b""):
                    out.write(block)
            partial.replace(path)
            return
        except urllib.error.HTTPError as error:
            if error.code in (429, 500, 502, 503, 504) and attempt < 4:
                retry_after = error.headers.get("Retry-After", "")
                time.sleep(int(retry_after) if retry_after.isdigit() else 10 * 2 ** attempt)
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt < 4:
                time.sleep(10 * 2 ** attempt)
                continue
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--albums", type=Path, default=Path(__file__).parents[2] / "tests/sample/albums.json")
    parser.add_argument("--dest", type=Path, required=True, help="folder for the audio, outside the repository")
    parser.add_argument("--interval", type=float, default=1.0, help="seconds between requests")
    parser.add_argument("--agent", default="", help="appended to the User-Agent, e.g. the AI model running it")
    args = parser.parse_args()
    user_agent = f"{USER_AGENT} {args.agent}".strip()

    albums = json.loads(args.albums.read_text())
    failed = 0
    for number, album in enumerate(albums, 1):
        for file in album["files"]:
            path = target(args.dest, album["release"], file["name"])
            if path.exists() and sha1_of(path) == file["sha1"]:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            url = DOWNLOAD + urllib.parse.quote(f"{file['item']}/{file['name']}")
            try:
                fetch(url, path, user_agent, args.interval)
            except Exception as error:  # reported and counted; the run carries on
                print(f"failed: {url}: {error}", flush=True)
                failed += 1
                continue
            if sha1_of(path) != file["sha1"]:
                print(f"checksum differs: {url}", flush=True)
                path.unlink()
                failed += 1
        print(f"{number} of {len(albums)} albums", flush=True)
    print(f"done: {failed} files failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
