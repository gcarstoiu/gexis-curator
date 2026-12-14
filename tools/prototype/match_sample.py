# SPDX-License-Identifier: GPL-3.0-or-later
"""Run beets' matching over the test sample (Phase 0, criteria 4 and 5).

For each album: read the files' tags, fingerprint each file and look it up in
AcoustID as beets' chroma plugin does, then call beets' tag_album. With
--items, tag_item also runs on each album's first track. Nothing is imported
and no file is written: every file's SHA-1 and modification time are checked
before and after.

The same candidates are also scored again without the data_source penalty,
which beets adds to every candidate once a second metadata source plugin such
as chroma is loaded (beets issue 7042). That needs no further requests. For
the top candidates, the result records how many tracks AcoustID agrees with:
beets 2.15.0 no longer lets that evidence change the distance (issue 7230).

Every HTTP request that reaches the network is logged with the album and step
it belongs to, and the time it was sent. Requests to MusicBrainz are spaced
--mb-interval seconds apart, since another tool shares the connection. beets
runs each metadata source's candidate search in its own thread, so each
request reserves its slot under a lock. When beets gives up on a MusicBrainz request because the
server is busy, the request is sent again after --busy-pause seconds, so a
busy server doesn't silently drop candidates; those rounds are counted. A
request still refused after --busy-rounds rounds is recorded with the album,
since beets then drops what it would have returned.

Runs in an environment with beets 2.15.0 and pyacoustid installed. Set
BEETSDIR to a folder for beets' configuration, so nothing is written to the
home folder. The AcoustID application key is read from --env.
"""

import argparse
import hashlib
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

import acoustid
import requests.adapters
import requests.exceptions
import urllib3.connectionpool

from beets import config, metadata_plugins, plugins
from beets.autotag import Source
from beets.autotag.distance import distance, track_distance
from beets.autotag.match import AlbumMatch, TrackMatch, _recommendation, _sort_candidates, tag_album, tag_item
from beets.library import Item
from beetsplug import chroma

USER_AGENT = "gexis-curator-prototype/0.1.0 ( https://github.com/gcarstoiu/gexis-curator )"
THRESHOLDS = (0.02, 0.04, 0.06, 0.08, 0.10, 0.15, 0.20, 0.25)
CONTEXT = {"album": None, "step": None}
REQUESTS = []
LAST_MB = [0.0]
SLOT = threading.Lock()
BUSY_ROUNDS = [0]
GAVE_UP = []


def hooked(original, mb_interval):
    """Log each request urllib3 sends, and space out MusicBrainz's."""

    def _make_request(self, conn, method, url, *args, headers=None, **kwargs):
        waited = 0.0
        if self.host == "musicbrainz.org":
            with SLOT:
                slot = max(time.monotonic(), LAST_MB[0] + mb_interval)
                LAST_MB[0] = slot
            waited = max(0.0, slot - time.monotonic())
            time.sleep(waited)
        sent = time.time()
        headers = dict(headers or {})
        headers["User-Agent"] = USER_AGENT
        start = time.monotonic()
        status = zone = None
        try:
            response = original(self, conn, method, url, *args, headers=headers, **kwargs)
            status = response.status
            zone = response.headers.get("X-RateLimit-Zone")
            return response
        finally:
            path = url.split("?")[0] if self.host == "api.acoustid.org" else url
            REQUESTS.append(
                {
                    **CONTEXT,
                    "host": self.host,
                    "method": method,
                    "sent": round(sent, 3),
                    "url": path,
                    "status": status,
                    "seconds": round(time.monotonic() - start, 3),
                    "throttled": round(waited, 3),
                    "zone": zone,
                }
            )

    return _make_request


def persistent(original, pause, rounds):
    """Send a MusicBrainz request again when beets' own retries run out."""

    def send(self, request, **kwargs):
        for attempt in range(rounds):
            try:
                return original(self, request, **kwargs)
            except requests.exceptions.RetryError:
                if "musicbrainz.org" not in request.url:
                    raise
                if attempt + 1 == rounds:
                    GAVE_UP.append(request.path_url)
                    raise
                BUSY_ROUNDS[0] += 1
                time.sleep(pause)

    return send


def file_state(paths):
    state = {}
    for path in paths:
        digest = hashlib.sha1(path.read_bytes()).hexdigest()
        state[str(path)] = (digest, path.stat().st_mtime_ns)
    return state


def penalties(distance):
    """Each penalty's weighted share, so other weights can be tried afterwards."""
    return {
        "distance": round(float(distance), 4),
        "max": round(distance.max_distance, 4),
        "weighted": {key: round(sum(values) * distance._weights[key], 4) for key, values in distance._penalties.items()},
    }


def acoustid_agreement(match):
    """How many of the candidate's tracks AcoustID matched to the same recording."""
    known = [(item, track) for item, track in match.mapping.items() if item.path in chroma._matches]
    return {
        "tracks_with_acoustid": len(known),
        "agree": sum(track.track_id in chroma._matches[item.path][0] for item, track in known),
    }


def describe(match):
    info = match.info
    return {
        "release": info.album_id,
        "release_group": info.releasegroup_id,
        "title": info.album,
        "artist": info.artist,
        **penalties(match.distance),
        "acoustid": acoustid_agreement(match),
    }


def without_data_source(rescore):
    """Run rescore() as if every data_source mismatch penalty were 0."""
    original = metadata_plugins.get_penalty
    metadata_plugins.get_penalty = lambda data_source: 0.0
    try:
        return rescore()
    finally:
        metadata_plugins.get_penalty = original


def recommendations(candidates):
    found = {}
    for threshold in THRESHOLDS:
        config["match"]["strong_rec_thresh"] = threshold
        found[str(threshold)] = _recommendation(candidates).name
    config["match"]["strong_rec_thresh"] = 0.04
    return found


def judge(info, answer):
    if info.album_id == answer["release"]:
        return "expected"
    if info.album_id in answer["equivalent"]:
        return "equivalent"
    if info.releasegroup_id == answer["release_group"]:
        return "other edition"
    return "wrong"


def run_album(album, answer, audio, ignore_ids, items_too):
    paths = [audio / album["release"] / entry["name"] for entry in album["files"]]
    before = file_state(paths)
    CONTEXT["album"] = album["release"]
    started = time.monotonic()

    items = [Item.from_path(str(path)) for path in paths]
    tagged_ids = sorted({item.mb_albumid for item in items if item.mb_albumid})
    if ignore_ids:
        for item in items:  # in memory only; the files keep their tags
            item.mb_albumid = ""
            item.mb_trackid = ""

    CONTEXT["step"] = "fingerprint"
    fingerprint_started = time.monotonic()
    for item in items:
        chroma.acoustid_match(logging.getLogger("beets"), item.path)
    fingerprint_seconds = time.monotonic() - fingerprint_started
    with_recordings = sum(item.path in chroma._matches for item in items)

    CONTEXT["step"] = "tag_album"
    album_started = time.monotonic()
    source = Source.from_items(items)
    proposal = tag_album(source)
    album_seconds = time.monotonic() - album_started
    candidates = list(proposal.candidates)
    rescored = without_data_source(
        lambda: _sort_candidates(
            AlbumMatch(
                distance(source.data, m.info, list(m.mapping.items()), len(m.extra_items)),
                m.info,
                m.mapping,
                m.extra_items,
                m.extra_tracks,
            )
            for m in candidates
        )
    )

    result = {
        "release": album["release"],
        "tagged_mb_albumid": tagged_ids,
        "ids_ignored": ignore_ids,
        "files": len(items),
        "files_with_acoustid_recordings": with_recordings,
        "candidates": [describe(match) for match in candidates[:5]],
        "candidate_count": len(candidates),
        "recommendation": proposal.recommendation.name,
        "recommendation_at": recommendations(candidates),
        "top": judge(candidates[0].info, answer) if candidates else "none",
        "expected_rank": next(
            (rank for rank, match in enumerate(candidates, 1) if judge(match.info, answer) in ("expected", "equivalent")),
            None,
        ),
        "without_data_source": {
            "candidates": [describe(match) for match in rescored[:5]],
            "recommendation_at": recommendations(rescored),
            "top": judge(rescored[0].info, answer) if rescored else "none",
        },
        "seconds": {"fingerprint and AcoustID": round(fingerprint_seconds, 1), "tag_album": round(album_seconds, 1)},
    }

    if items_too:
        CONTEXT["step"] = "tag_item"
        item = items[0]
        item_started = time.monotonic()
        track_proposal = tag_item(Source.from_item(item))
        result["seconds"]["tag_item"] = round(time.monotonic() - item_started, 1)
        first = answer["files"][album["files"][0]["name"]]
        tracks = list(track_proposal.candidates)
        retracked = without_data_source(
            lambda: _sort_candidates(TrackMatch(track_distance(item, m.info, incl_artist=True), m.info, item) for m in tracks)
        )
        acoustid_recordings = chroma._matches.get(item.path, ([], []))[0]
        result["tag_item"] = {
            "candidates": [
                {
                    "recording": m.info.track_id,
                    "title": m.info.title,
                    **penalties(m.distance),
                    "acoustid_agrees": m.info.track_id in acoustid_recordings,
                }
                for m in tracks[:5]
            ],
            "recommendation": track_proposal.recommendation.name,
            "recommendation_at": recommendations(tracks),
            "top_correct": bool(tracks) and tracks[0].info.track_id == first,
            "expected_rank": next((rank for rank, m in enumerate(tracks, 1) if m.info.track_id == first), None),
            "without_data_source": {
                "recommendation_at": recommendations(retracked),
                "top_correct": bool(retracked) and retracked[0].info.track_id == first,
                "distance": round(float(retracked[0].distance), 4) if retracked else None,
            },
        }

    CONTEXT["step"] = None
    after = file_state(paths)
    result["files_unchanged"] = before == after
    result["seconds"]["total"] = round(time.monotonic() - started, 1)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    root = Path(__file__).parents[2]
    parser.add_argument("--albums", type=Path, default=root / "tests/sample/albums.json")
    parser.add_argument("--answers", type=Path, default=root / "tests/sample/answers.json")
    parser.add_argument("--audio", type=Path, required=True, help="the folder download.py filled")
    parser.add_argument("--out", type=Path, required=True, help="folder for results and the request log")
    parser.add_argument("--env", type=Path, default=root / ".env", help="file holding ACOUSTID_APP_KEY")
    parser.add_argument("--mb-interval", type=float, default=2.0, help="seconds between MusicBrainz requests")
    parser.add_argument("--busy-pause", type=float, default=30.0, help="seconds to wait before sending again")
    parser.add_argument("--busy-rounds", type=int, default=20, help="times to send a refused request again")
    parser.add_argument("--ignore-ids", action="store_true", help="drop MusicBrainz IDs read from the tags, in memory")
    parser.add_argument("--items", action="store_true", help="also run tag_item on each album's first track")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()

    if not os.environ.get("BEETSDIR"):
        sys.exit("Set BEETSDIR to a folder for beets' configuration.")
    keys = dict(line.split("=", 1) for line in args.env.read_text().split() if "=" in line)
    chroma.API_KEY = keys["ACOUSTID_APP_KEY"]
    acoustid.set_base_url("https://api.acoustid.org/v2/")

    config["plugins"] = ["musicbrainz", "chroma"]
    plugins.load_plugins()
    pool = urllib3.connectionpool.HTTPConnectionPool
    pool._make_request = hooked(pool._make_request, args.mb_interval)
    adapter = requests.adapters.HTTPAdapter
    adapter.send = persistent(adapter.send, args.busy_pause, args.busy_rounds)

    albums = json.loads(args.albums.read_text())[: args.limit]
    answers = {answer["release"]: answer for answer in json.loads(args.answers.read_text())}
    args.out.mkdir(parents=True, exist_ok=True)
    results_path = args.out / "results.jsonl"
    done = set()
    if results_path.exists():
        done = {json.loads(line)["release"] for line in results_path.read_text().splitlines()}

    with results_path.open("a") as results, (args.out / "requests.jsonl").open("a") as log:
        for number, album in enumerate(albums, 1):
            if album["release"] in done:
                continue
            result = run_album(album, answers[album["release"]], args.audio, args.ignore_ids, args.items)
            result["requests"] = {}
            for request in REQUESTS:
                key = f"{request['host']} {request['step']}"
                result["requests"][key] = result["requests"].get(key, 0) + 1
                log.write(json.dumps(request) + "\n")
            REQUESTS.clear()
            result["musicbrainz_busy_rounds"] = BUSY_ROUNDS[0]
            result["musicbrainz_gave_up"] = list(GAVE_UP)
            BUSY_ROUNDS[0] = 0
            GAVE_UP.clear()
            results.write(json.dumps(result, ensure_ascii=False) + "\n")
            results.flush()
            log.flush()
            gave_up = f", gave up on {len(result['musicbrainz_gave_up'])} MusicBrainz requests" if result["musicbrainz_gave_up"] else ""
            print(f"{number} of {len(albums)}: {result['top']}, {result['recommendation']}{gave_up}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
