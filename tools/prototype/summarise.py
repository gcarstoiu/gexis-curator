# SPDX-License-Identifier: GPL-3.0-or-later
"""Summarise a match_sample.py run: requests, accuracy by threshold, time.

A pick is right when it is the expected release or an equivalent one
(tests/sample/answers.json). At each threshold, the albums beets would
apply without asking are those whose recommendation is "strong"; the rest
would go to review. The same is shown for the candidates scored again
without the data_source penalty.

Whether beets paired each file with the right track is read from AcoustID:
a file counts as paired right when the track beets gave it is a recording
AcoustID links to the file. On this sample AcoustID agrees with the answer
key for every file (Finding 003). The last table tries, offline, a check
beets doesn't make: apply only when AcoustID agrees on every file that has
an AcoustID recording.
"""

import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

RIGHT = ("expected", "equivalent")


def spread(values, digits=1):
    values = sorted(values)
    if not values:
        return {}
    return {
        "median": round(statistics.median(values), digits),
        "mean": round(statistics.mean(values), digits),
        "min": round(values[0], digits),
        "max": round(values[-1], digits),
        "total": round(sum(values), digits),
    }


def by_threshold(results, pick, gate=lambda result: True):
    """pick(result) -> (judgement of the top candidate, recommendation at each threshold)."""
    table = {}
    for threshold in pick(results[0])[1]:
        applied = Counter()
        for result in results:
            top, recommendations = pick(result)
            if recommendations[threshold] == "strong" and gate(result):
                applied["right" if top in RIGHT else top] += 1
        table[threshold] = {"applied": sum(applied.values()), **applied}
    return table


def acoustid_agrees(result):
    candidates = result["without_data_source"]["candidates"]
    if not candidates:
        return False
    found = candidates[0]["acoustid"]
    return found["agree"] == found["tracks_with_acoustid"]


def summarise(results, requests, mb_interval):
    albums = len(results)
    per_album = defaultdict(Counter)
    statuses = Counter()
    for request in requests:
        per_album[request["album"]][(request["host"], request["step"], request["status"] == 200)] += 1
        statuses[(request["host"], request["status"], request.get("zone"))] += 1

    ran = {step: [r for r in results if step != "tag_item" or "tag_item" in r] for step in ("fingerprint", "tag_album", "tag_item")}

    def count(release, host, accepted_only=False, step=None):
        return sum(
            n
            for (h, s, ok), n in per_album[release].items()
            if h == host and (step is None or s == step) and (ok or not accepted_only)
        )

    hosts = sorted({request["host"] for request in requests})
    steps = sorted({request["step"] for request in requests if request["step"]})
    request_table = {}
    for host in hosts:
        request_table[host] = {
            "sent": spread([count(r["release"], host) for r in results]),
            "accepted": spread([count(r["release"], host, True) for r in results]),
            "accepted by step": {
                step: spread([count(r["release"], host, True, step) for r in ran.get(step, results)]) for step in steps
            },
        }

    tops = Counter(r["top"] for r in results)
    plain_tops = Counter(r["without_data_source"]["top"] for r in results)
    ranks = Counter(r["expected_rank"] for r in results)
    summary = {
        "albums": albums,
        "files unchanged": sum(r["files_unchanged"] for r in results),
        "files": sum(r["files"] for r in results),
        "files with AcoustID recordings": sum(r["files_with_acoustid_recordings"] for r in results),
        "requests per album": request_table,
        "responses": {f"{h} {s} {z or ''}".strip(): n for (h, s, z), n in sorted(statuses.items(), key=str)},
        "MusicBrainz busy rounds": sum(r["musicbrainz_busy_rounds"] for r in results),
        "MusicBrainz requests given up": sum(len(r.get("musicbrainz_gave_up", [])) for r in results),
        "top candidate": dict(tops),
        "top candidate without data_source": dict(plain_tops),
        "rank of the first right candidate": {str(k): v for k, v in sorted(ranks.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))},
        "recommendation as shipped": dict(Counter(r["recommendation"] for r in results)),
        "applied at each threshold": by_threshold(results, lambda r: (r["top"], r["recommendation_at"])),
        "applied at each threshold without data_source": by_threshold(
            results, lambda r: (r["without_data_source"]["top"], r["without_data_source"]["recommendation_at"])
        ),
        "applied at each threshold without data_source, only when AcoustID agrees on every file": by_threshold(
            results,
            lambda r: (r["without_data_source"]["top"], r["without_data_source"]["recommendation_at"]),
            acoustid_agrees,
        ),
        "top distance": spread([r["candidates"][0]["distance"] for r in results if r["candidates"]], 4),
        "top distance without data_source": spread(
            [r["without_data_source"]["candidates"][0]["distance"] for r in results if r["without_data_source"]["candidates"]],
            4,
        ),
        "seconds per album": {
            key: spread([r["seconds"][key] for r in results if key in r["seconds"]])
            for key in ("fingerprint and AcoustID", "tag_album", "tag_item", "total")
        },
        "MusicBrainz busy rounds per album": spread([r["musicbrainz_busy_rounds"] for r in results]),
        "seconds per album for the answered MusicBrainz requests of tag_album at the spacing used": spread(
            [count(r["release"], "musicbrainz.org", True, "tag_album") * mb_interval for r in results]
        ),
    }
    items = [r["tag_item"] for r in results if "tag_item" in r]
    if items:
        summary["tag_item"] = {
            "tracks": len(items),
            "top right": sum(i["top_correct"] for i in items),
            "top right without data_source": sum(i["without_data_source"]["top_correct"] for i in items),
            "recommendation as shipped": dict(Counter(i["recommendation"] for i in items)),
            "applied at each threshold": by_threshold(
                [{"top": "expected" if i["top_correct"] else "wrong", "recommendation_at": i["recommendation_at"]} for i in items],
                lambda r: (r["top"], r["recommendation_at"]),
            ),
            "applied at each threshold without data_source": by_threshold(
                [
                    {
                        "top": "expected" if i["without_data_source"]["top_correct"] else "wrong",
                        "recommendation_at": i["without_data_source"]["recommendation_at"],
                    }
                    for i in items
                ],
                lambda r: (r["top"], r["recommendation_at"]),
            ),
        }
    right = [r["candidates"][0]["acoustid"] for r in results if r["top"] in RIGHT]
    summary["files on a right top candidate"] = {
        "albums": len(right),
        "files with an AcoustID recording": sum(a["tracks_with_acoustid"] for a in right),
        "paired with the right track": sum(a["agree"] for a in right),
        "albums with every file paired right": sum(a["agree"] == a["tracks_with_acoustid"] for a in right),
    }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", type=Path, help="the folder match_sample.py wrote")
    parser.add_argument("--mb-interval", type=float, default=2.0, help="the spacing the run used")
    args = parser.parse_args()
    results = [json.loads(line) for line in (args.run / "results.jsonl").read_text().splitlines()]
    requests = [json.loads(line) for line in (args.run / "requests.jsonl").read_text().splitlines()]
    summary = summarise(results, requests, args.mb_interval)
    json.dump(summary, sys.stdout, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
