# SPDX-License-Identifier: GPL-3.0-or-later
"""Collect candidate albums for the Phase 0 test sample.

Lists MusicBrainz releases linked to a free-culture licence, then checks them
in a fixed random order. A release qualifies when it has a free download on
the Internet Archive and every recording has at least one AcoustID
fingerprint. Only qualifying releases with at least --min-tracks tracks count
towards --target. One JSON line is written per release checked, so a run can
stop and resume.
"""

import argparse
import json
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

USER_AGENT = "gexis-curator/0.1.0 ( https://github.com/gcarstoiu/gexis-curator )"
MUSICBRAINZ = "https://musicbrainz.org/ws/2"
ACOUSTID_LIST = "https://api.acoustid.org/v2/track/list_by_mbid"
SEED = 20261213

# Free-culture licences only (decision 0011); MusicBrainz may hold either scheme.
LICENCES = [
    "https://creativecommons.org/publicdomain/zero/1.0/",
    "https://creativecommons.org/publicdomain/mark/1.0/",
] + [
    f"https://creativecommons.org/licenses/{kind}/{version}/"
    for kind in ("by", "by-sa")
    for version in ("2.0", "2.5", "3.0", "4.0")
]
LICENCES += [url.replace("https://", "http://", 1) for url in LICENCES]
# What the first run left out (decision 0052): CC BY and BY-SA 1.0, and every country port of
# 2.0, 2.5 and 3.0. MusicBrainz stores these addresses with https only.
PORTS = (
    "ar at au az be bg br ca ch cl cn co cr cz de dk ec ee eg es fi fr ge gr gt hk hr hu ie il in it jp "
    "kr lu mk mt mx my nl no nz pe ph pl pr pt ro rs ru scotland se sg si sk th tw ug uk us ve vn za"
).split()
PORTED = [f"https://creativecommons.org/licenses/{kind}/1.0/" for kind in ("by", "by-sa")] + [
    f"https://creativecommons.org/licenses/{kind}/{version}/{port}/"
    for kind in ("by", "by-sa")
    for version in ("2.0", "2.5", "3.0")
    for port in PORTS
]


class Limiter:
    def __init__(self, interval):
        self.interval = interval
        self.last = 0.0

    def wait(self):
        delay = self.last + self.interval - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.last = time.monotonic()


MB_LIMIT = Limiter(2.0)  # half of MusicBrainz's 1 request/s per IP, shared with other tools
ACOUSTID_LIMIT = Limiter(0.4)
REFUSED = {"count": 0}


def get_json(url, params, limiter, headers=None, attempts=5):
    query = urllib.parse.urlencode(params, doseq=True)
    request = urllib.request.Request(
        f"{url}?{query}", headers={"User-Agent": USER_AGENT, **(headers or {})}
    )
    for attempt in range(attempts):
        limiter.wait()
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if error.code in (429, 503):
                REFUSED["count"] += 1
            if error.code in (429, 500, 502, 503, 504) and attempt + 1 < attempts:
                time.sleep(5 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt + 1 < attempts:
                time.sleep(5 * (attempt + 1))
                continue
            raise
    return None


def licensed_releases(out_dir):
    path = out_dir / "releases.json"
    if path.exists():
        return json.loads(path.read_text())
    releases = {}
    for licence in LICENCES:
        data = get_json(
            f"{MUSICBRAINZ}/url",
            {"resource": licence, "inc": "release-rels", "fmt": "json"},
            MB_LIMIT,
        )
        count = 0
        for relation in (data or {}).get("relations", []):
            if relation.get("type") == "license" and relation.get("release"):
                releases.setdefault(relation["release"]["id"], licence)
                count += 1
        print(f"{licence}: {count} releases", flush=True)
    path.write_text(json.dumps(releases, indent=1, sort_keys=True))
    return releases


def describe(release, licence):
    credit = "".join(
        part.get("name", "") + part.get("joinphrase", "")
        for part in release.get("artist-credit", [])
    )
    group = release.get("release-group", {})
    media, tracks = [], []
    for medium in release.get("media", []):
        media.append({"format": medium.get("format"), "tracks": medium.get("track-count")})
        for track in medium.get("tracks", []):
            tracks.append({
                "disc": medium.get("position"),
                "position": track.get("position"),
                "title": track.get("title"),
                "recording": track.get("recording", {}).get("id"),
                "length_ms": track.get("length"),
            })
    links = [
        {"type": rel.get("type"), "url": rel.get("url", {}).get("resource")}
        for rel in release.get("relations", [])
        if rel.get("target-type") == "url"
    ]
    archive_items = sorted({
        link["url"].rstrip("/").split("/details/")[1].split("/")[0]
        for link in links
        if link["type"] == "download for free"
        and link["url"]
        and urllib.parse.urlparse(link["url"]).hostname in ("archive.org", "www.archive.org")
        and "/details/" in link["url"]
    })
    return {
        "id": release["id"],
        "title": release.get("title"),
        "artist": credit,
        "date": release.get("date"),
        "country": release.get("country"),
        "status": release.get("status"),
        "type": group.get("primary-type"),
        "secondary_types": group.get("secondary-types", []),
        "licence": licence,
        "media": media,
        "tracks": tracks,
        "links": links,
        "archive_items": archive_items,
    }


def fingerprint_counts(recordings, key):
    counts = {}
    for start in range(0, len(recordings), 40):
        chunk = recordings[start:start + 40]
        data = get_json(
            ACOUSTID_LIST,
            {"mbid": chunk, "batch": "1", "format": "json"},
            ACOUSTID_LIMIT,
            headers={"Acoustid-App-Key": key},
        )
        for entry in (data or {}).get("mbids", []):
            counts[entry["mbid"]] = len(entry.get("tracks", []))
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--env", type=Path, required=True, help="file with ACOUSTID_APP_KEY=")
    parser.add_argument("--target", type=int, default=300, help="stop after this many qualify")
    parser.add_argument("--max-releases", type=int, default=4000)
    parser.add_argument("--min-tracks", type=int, default=4)
    parser.add_argument("--mb-interval", type=float, default=2.0, help="seconds between MusicBrainz requests")
    parser.add_argument("--ported", action="store_true", help="look up only the addresses the first run left out")
    args = parser.parse_args()
    MB_LIMIT.interval = max(args.mb_interval, 1.0)
    if args.ported:
        LICENCES[:] = PORTED

    def counts_towards_target(entry):
        return entry["qualifies"] and len(entry.get("tracks", [])) >= args.min_tracks

    key = next(
        line.split("=", 1)[1].strip()
        for line in args.env.read_text().splitlines()
        if line.startswith("ACOUSTID_APP_KEY=")
    )
    args.out.mkdir(parents=True, exist_ok=True)
    releases = licensed_releases(args.out)
    order = sorted(releases)
    random.Random(SEED).shuffle(order)

    results = args.out / "candidates.jsonl"
    checked, qualified = set(), 0
    if results.exists():
        for line in results.read_text().splitlines():
            entry = json.loads(line)
            checked.add(entry["id"])
            qualified += counts_towards_target(entry)
    print(f"{len(releases)} licensed releases; {len(checked)} checked, {qualified} qualify", flush=True)

    with results.open("a") as out:
        for release_id in order[: args.max_releases]:
            if qualified >= args.target:
                break
            if release_id in checked:
                continue
            try:
                release = get_json(
                    f"{MUSICBRAINZ}/release/{release_id}",
                    {"inc": "recordings+url-rels+artist-credits+release-groups", "fmt": "json"},
                    MB_LIMIT,
                )
                if release is None:
                    entry = {"id": release_id, "qualifies": False, "reason": "release not found"}
                else:
                    entry = describe(release, releases[release_id])
                    if not entry["archive_items"]:
                        entry.update(qualifies=False, reason="no Internet Archive download")
                    else:
                        recordings = [t["recording"] for t in entry["tracks"] if t["recording"]]
                        counts = fingerprint_counts(recordings, key)
                        entry["acoustid_tracks"] = counts
                        missing = sum(1 for r in recordings if counts.get(r, 0) == 0)
                        entry["qualifies"] = bool(recordings) and missing == 0
                        entry["reason"] = "ok" if entry["qualifies"] else f"{missing} recordings without fingerprints"
            except Exception as error:  # recorded and skipped; the run carries on
                entry = {"id": release_id, "qualifies": False, "reason": f"error: {error}"}
            out.write(json.dumps(entry) + "\n")
            out.flush()
            checked.add(release_id)
            qualified += counts_towards_target(entry)
            if len(checked) % 25 == 0:
                print(f"checked {len(checked)}, qualify {qualified}, refused {REFUSED['count']}", flush=True)
    print(f"done: checked {len(checked)}, qualify {qualified}, refused {REFUSED['count']}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
