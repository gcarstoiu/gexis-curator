# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that each candidate's Internet Archive item holds the album's audio.

Reads candidates.jsonl from collect_candidates.py. For each qualifying release
with at least --min-tracks tracks, fetches the item metadata
(https://archive.org/metadata/<identifier>) and looks for one audio format
whose files match the release: same number of files as tracks, and track
lengths within --tolerance seconds once both lists are sorted. Records the
files' names, sizes and SHA-1 checksums, and both licence statements; when
the item's metadata states no licence, the addresses in its License.txt.
Metadata is cached per item, so a run can stop and resume.
"""

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# The Internet Archive asks AI agents to name the model in the User-Agent
# (https://archive.org/developers/bots.html).
USER_AGENT = "gexis-curator/0.1.0 ( https://github.com/gcarstoiu/gexis-curator ) (claude-opus-5-5)"
METADATA = "https://archive.org/metadata/"
DOWNLOAD = "https://archive.org/download/"
AUDIO_SUFFIXES = (".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".wav", ".aif", ".aiff")
FREE_KINDS = ("licenses/by/", "licenses/by-sa/", "publicdomain/zero/", "publicdomain/mark/")


def fetch(url, interval, limit=None):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(5):
        time.sleep(interval)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read(limit)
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


def fetch_item(identifier, cache, interval):
    path = cache / f"{identifier}.json"
    if not path.exists():
        data = json.loads(fetch(METADATA + urllib.parse.quote(identifier) + "?extended_err=1", interval))
        path.write_text(json.dumps(data))
    return json.loads(path.read_text())


def licence_file_urls(items, cache, interval):
    """Licence addresses in an item's License.txt; the archive's Jamendo items state it there, not in the metadata."""
    urls = set()
    for identifier, data in items:
        for f in data.get("files", []):
            if f.get("name", "").lower() != "license.txt":
                continue
            path = cache / f"{identifier}.License.txt"
            if not path.exists():
                path.write_bytes(fetch(DOWNLOAD + urllib.parse.quote(f"{identifier}/{f['name']}"), interval, 65536))
            urls |= set(re.findall(r"https?://creativecommons\.org/[^\s|]+", path.read_text(errors="replace")))
    return sorted(urls)


def seconds(value):
    if not value:
        return None
    try:
        if ":" in value:
            total = 0.0
            for part in value.split(":"):
                total = total * 60 + float(part)
            return total
        return float(value)
    except ValueError:
        return None


def licence_kind(url):
    """'by-sa/3.0' style key, or None; ignores scheme, www and jurisdiction ports."""
    if not url or "creativecommons.org/" not in url:
        return None
    path = url.split("creativecommons.org/", 1)[1].strip("/")
    for kind in FREE_KINDS:
        if path.startswith(kind):
            return path
    return "not free: " + path


def audio_groups(items):
    """Audio files grouped by (format, source), across every item of the release."""
    groups = {}
    for identifier, data in items:
        for f in data.get("files", []):
            if not f.get("name", "").lower().endswith(AUDIO_SUFFIXES) or f.get("private") == "true":
                continue
            groups.setdefault((f.get("format"), f.get("source")), []).append({
                "item": identifier,
                "name": f["name"],
                "size": int(f.get("size") or 0),
                "sha1": f.get("sha1"),
                "length": seconds(f.get("length")),
            })
    return groups


def compare(files, tracks):
    """Worst length gap in seconds, or None when the files cannot be the release."""
    if len(files) != len(tracks):
        return None
    expected = sorted(t["length_ms"] / 1000 for t in tracks if t["length_ms"])
    found = sorted(f["length"] for f in files if f["length"] is not None)
    if len(found) < len(files) or not expected:
        return None
    if len(expected) == len(found):
        return max(abs(a - b) for a, b in zip(expected, found))
    # Some tracks have no MusicBrainz length: pair each known length with the nearest file left.
    worst, remaining = 0.0, list(found)
    for value in expected:
        nearest = min(remaining, key=lambda x: abs(x - value))
        worst = max(worst, abs(nearest - value))
        remaining.remove(nearest)
    return worst


def check(entry, cache, tolerance, interval):
    items, problems = [], []
    for identifier in entry["archive_items"]:
        data = fetch_item(identifier, cache, interval)
        if not data or "files" not in data:
            problems.append(f"{identifier}: {data.get('error', 'not found') if isinstance(data, dict) else 'not found'}")
            continue
        if data.get("is_dark"):
            problems.append(f"{identifier}: dark")
            continue
        items.append((identifier, data))
    result = {
        "id": entry["id"],
        "archive_items": entry["archive_items"],
        "mb_licence": entry["licence"],
        "ia_licence": [d.get("metadata", {}).get("licenseurl") for _, d in items],
        "problems": problems,
    }
    if not items:
        result["status"] = "item unavailable"
        return result
    if not any(result["ia_licence"]):
        result["licence_file"] = licence_file_urls(items, cache, interval)
    mb_kind = licence_kind(entry["licence"])
    ia_kinds = {licence_kind(u) for u in result["ia_licence"] if u}
    if any(k and k.startswith("not free") for k in ia_kinds):
        result["status"] = "Internet Archive states a non-free licence"
        return result
    # Same licence family (version and jurisdiction port may differ); False when unstated or not Creative Commons.
    result["licence_agrees"] = bool(ia_kinds) and None not in ia_kinds and all(
        k.split("/")[:2] == mb_kind.split("/")[:2] for k in ia_kinds
    )
    groups = audio_groups(items)
    result["formats"] = sorted({f"{fmt} ({src})" for fmt, src in groups})
    matches = []
    for (fmt, src), files in groups.items():
        gap = compare(files, entry["tracks"])
        if gap is not None and gap <= tolerance:
            matches.append({
                "format": fmt,
                "source": src,
                "max_gap_s": round(gap, 2),
                "size": sum(f["size"] for f in files),
                "files": sorted(files, key=lambda f: (f["item"], f["name"])),
            })
    result["matches"] = sorted(matches, key=lambda m: (m["source"] != "original", m["size"]))
    if matches:
        result["status"] = "ok"
    elif any(len(files) == len(entry["tracks"]) for files in groups.values()):
        result["status"] = "lengths differ"
    elif groups:
        result["status"] = "file count differs"
    elif any(f.get("format") == "ZIP" for _, d in items for f in d.get("files", [])):
        result["status"] = "ZIP only"  # lengths unknown without downloading
    else:
        result["status"] = "no audio files"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="folder holding candidates.jsonl")
    parser.add_argument("--min-tracks", type=int, default=4)
    parser.add_argument("--tolerance", type=float, default=3.0, help="seconds")
    parser.add_argument("--interval", type=float, default=1.0, help="seconds between requests")
    parser.add_argument("--limit", type=int, help="check only the first N candidates (trial run)")
    args = parser.parse_args()

    cache = args.out / "ia"
    cache.mkdir(exist_ok=True)
    candidates = [
        entry for entry in map(json.loads, (args.out / "candidates.jsonl").read_text().splitlines())
        if entry["qualifies"] and len(entry["tracks"]) >= args.min_tracks
    ][: args.limit]
    results = args.out / "archive_check.jsonl"
    done = set()
    if results.exists():
        done = {json.loads(line)["id"] for line in results.read_text().splitlines()}
    with results.open("a") as out:
        for number, entry in enumerate(candidates, 1):
            if entry["id"] in done:
                continue
            try:
                result = check(entry, cache, args.tolerance, args.interval)
            except Exception as error:  # recorded and skipped; the run carries on
                result = {"id": entry["id"], "status": f"error: {error}"}
            out.write(json.dumps(result) + "\n")
            out.flush()
            if number % 25 == 0:
                print(f"checked {number} of {len(candidates)}", flush=True)
    print(f"done: {len(candidates)} candidates", flush=True)


if __name__ == "__main__":
    sys.exit(main())
