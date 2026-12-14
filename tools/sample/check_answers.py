# SPDX-License-Identifier: GPL-3.0-or-later
"""Check each sample album's expected MusicBrainz release (Phase 0, criterion 3).

The expected answer for an album is the release it was sampled from. The
musicbrainz step looks for other releases a matcher could pick instead:

- releases that hold the album's first recording, since any release holding
  all of the album's recordings must hold that one;
- the other releases in its release group;
- releases found by searching for its title and artist.

A release whose tracks are the same recordings in the same order is
equivalent: the files can't tell them apart. A release with as many tracks
and lengths within the tolerance, but other recordings, is a lookalike, to be
decided by hand. Any other release is different.

The files step compares each downloaded file's own tags and length with the
expected release, track by track. It reads tags with mediafile, as beets
does, so it runs in an environment with beets installed.

The fingerprints step looks up each file's AcoustID fingerprint and checks
that AcoustID links it to the recording the files step paired it with. It
runs where pyacoustid and Chromaprint's fpcalc are installed, with the
project's AcoustID application key.

The build step joins the results and the notes from reviewing them by hand
(REVIEWED) into tests/sample/answers.json.

MusicBrainz responses are cached, so a run can stop and resume.
"""

import argparse
import difflib
import hashlib
import json
import re
import sys
import time
import unicodedata
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from collect_candidates import ACOUSTID_LIMIT, MB_LIMIT, MUSICBRAINZ, REFUSED, get_json  # noqa: E402

VARIOUS_ARTISTS = "89ad4ac3-39f7-470e-963a-56509c546377"

# What reviewing the results by hand decided, by release. "equivalent" adds
# lookalikes judged to be the same album; "order" gives the files in the
# release's track order where their tags and names put them wrongly.
REVIEWED = {
    "6277b039-ccdb-45bf-852c-9243f92ca910": {
        "equivalent": ["66d673c1-c149-48ce-aad1-5586b9c5550c"],
        "note": "66d673c1 has the same tracks, except that track 9 points to a second MusicBrainz recording of the same song.",
    },
    "93be781e-e181-4b2b-b2b5-90add56b2550": {
        "note": "The files have no tags. Track 1's Ogg file is 3.9 s shorter than MusicBrainz's length; the item's FLAC and MP3 copies of it are not.",
    },
    "19e2190e-ec27-4b62-b7ea-969079498f81": {
        "note": "The title tags shorten MusicBrainz's titles, for example 'Spring Mvt 1 Allegro'.",
    },
    "63ec507f-78c7-4173-890a-79771bdf90e5": {
        "note": "Track 9's title tag writes the numbers as digits.",
    },
    "c96cf646-b33f-4fea-8727-3ef00c7e870a": {
        "note": "Every title tag reads 'tmp' and there are no other tags; the file names carry the titles.",
    },
    "8095104c-24a1-4d5d-8b7f-f0d3def72393": {
        "note": "Track 3's title tag shortens MusicBrainz's title.",
    },
    "a1aa577f-54e2-48c1-9f8a-a2f29f1d37e3": {
        "note": "The title tags of tracks 4 to 10 name other tracks of the album. AcoustID and the lengths put the audio in MusicBrainz's order, which is the order of the track tags.",
    },
    "45375198-a850-4765-800a-9992f3b8829a": {
        "order": ["01.mp3", "02.mp3", "04.mp3", "03.mp3", "05.mp3"],
        "note": "AcoustID and the lengths put 03.mp3 at track 4 and 04.mp3 at track 3, against their tags and names. MusicBrainz spells track 2 'Dusrt'.",
    },
    "5f83f49f-469d-4055-a280-6c6095d5e2ec": {
        "note": "Two title tags differ in wording: one adds the track artist, one writes 'RMX' for 'remix'.",
    },
    "c036b2ad-c0d1-3dc3-a6d2-2b127102f3ef": {
        "note": "Track 4's title tag swaps two letters of MusicBrainz's title.",
    },
    "30302a74-0966-4c3f-812a-3b092c770253": {
        "note": "Every track tag is 1 and the file names have no numbers; paired by title.",
    },
    "a44042ae-ee38-485f-a9c1-a15a78f61b42": {
        "note": "Three files have no track tag and two share track 2; paired by title.",
    },
}


def musicbrainz(path, params, cache):
    params = {**params, "fmt": "json"}
    key = hashlib.sha1(f"{path}?{urllib.parse.urlencode(sorted(params.items()))}".encode()).hexdigest()
    cached = cache / f"{key}.json"
    if cached.exists():
        return json.loads(cached.read_text())
    data = get_json(f"{MUSICBRAINZ}/{path}", params, MB_LIMIT)
    cached.write_text(json.dumps(data))
    return data


def browse(params, cache):
    releases, offset = [], 0
    while True:
        page = musicbrainz("release", {**params, "limit": 100, "offset": offset}, cache)
        releases += page.get("releases", [])
        offset += 100
        if offset >= page.get("release-count", 0):
            return releases


def lookup(release_id, cache):
    return musicbrainz(f"release/{release_id}", {"inc": "recordings+release-groups+artist-credits"}, cache)


def tracks(release):
    return [
        {
            "recording": track["recording"]["id"],
            "title": track["title"],
            "length": track.get("length") or track["recording"].get("length"),
        }
        for medium in release.get("media", [])
        for track in medium.get("tracks", [])
    ]


def track_count(release):
    return sum(medium.get("track-count", 0) for medium in release.get("media", []))


def credit(release):
    return "".join(part["name"] + part.get("joinphrase", "") for part in release.get("artist-credit", []))


def normal(text):
    text = unicodedata.normalize("NFKD", text or "").casefold()
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[\W_]+", " ", text).strip()


def lucene(text):
    return re.sub(r'([+\-!(){}\[\]^"~*?:\\/&|])', r"\\\1", text)


def classify(ours, theirs, tolerance):
    a, b = tracks(ours), tracks(theirs)
    if [track["recording"] for track in a] == [track["recording"] for track in b]:
        return "equivalent"
    if len(a) == len(b) and all(
        x["length"] is None or y["length"] is None or abs(x["length"] - y["length"]) <= tolerance * 1000
        for x, y in zip(a, b)
    ):
        return "lookalike"
    return "different"


def alternatives(album, cache, tolerance):
    ours = lookup(album["release"], cache)
    group = ours["release-group"]["id"]
    title = normal(ours["title"])
    found = {}

    def add(releases, how):
        for release in releases:
            if release["id"] != ours["id"]:
                found.setdefault(release["id"], {"release": release, "found_by": []})["found_by"].append(how)

    add(browse({"recording": tracks(ours)[0]["recording"], "inc": "media"}, cache), "first recording")
    add(browse({"release-group": group, "inc": "media"}, cache), "release group")
    query = f'release:"{lucene(ours["title"])}"'
    artists = [part["artist"]["id"] for part in ours.get("artist-credit", [])]
    if artists and artists[0] != VARIOUS_ARTISTS:
        query += f" AND arid:{artists[0]}"
    hits = musicbrainz("release", {"query": query, "limit": 100}, cache).get("releases", [])
    add([hit for hit in hits if title and (title in normal(hit["title"]) or normal(hit["title"]) in title)], "search")

    result = {
        "release": ours["id"],
        "title": ours["title"],
        "artist": credit(ours),
        "release_group": group,
        "equivalent": [],
        "lookalike": [],
        "different": {"first recording": 0, "release group": 0, "search": 0},
    }
    for release_id, entry in sorted(found.items()):
        kind = "different"
        if track_count(entry["release"]) == len(tracks(ours)):
            theirs = lookup(release_id, cache)
            kind = classify(ours, theirs, tolerance)
        if kind == "different":
            for how in entry["found_by"]:
                result["different"][how] += 1
            continue
        result[kind].append(
            {
                "release": release_id,
                "title": theirs["title"],
                "artist": credit(theirs),
                "release_group": theirs["release-group"]["id"],
                "date": theirs.get("date", ""),
                "country": theirs.get("country") or "",
                "found_by": entry["found_by"],
            }
        )
    return result


def title_matches(tag, expected):
    a, b = normal(tag), normal(expected)
    if not a or not b:
        return False
    return a == b or a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def named(file):
    return file["title"] or re.sub(r"^[\d\s._-]+", "", Path(file["name"]).stem)


def pair(files, expected, order=None):
    """Put the files in the expected tracks' order: as reviewed by hand if
    given, else by their track tags when every file has a different one, else
    by title when each file's title equals exactly one track's, else by file
    name."""
    if order:
        return "by hand", sorted(files, key=lambda f: order.index(f["name"]))
    numbers = [(f["disc"], f["track"]) for f in files]
    if all(f["track"] for f in files) and len(set(numbers)) == len(numbers):
        return "track tags", sorted(files, key=lambda f: (f["disc"], f["track"]))
    titles = [normal(track["title"]) for track in expected]
    places = [titles.index(normal(named(f))) if titles.count(normal(named(f))) == 1 else None for f in files]
    if len(files) == len(expected) and None not in places and len(set(places)) == len(places):
        return "titles", [f for _, f in sorted(zip(places, files), key=lambda pair: pair[0])]
    return "file names", sorted(files, key=lambda f: [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", f["name"])])


def check_files(album, audio, cache, tolerance):
    from mediafile import MediaFile  # beets' tag library

    expected = tracks(lookup(album["release"], cache))
    files = []
    for entry in album["files"]:
        path = audio / album["release"] / entry["name"]
        tags = MediaFile(str(path))
        files.append(
            {
                "name": entry["name"],
                "disc": tags.disc or 1,
                "track": tags.track,
                "title": tags.title or "",
                "artist": tags.artist or "",
                "album": tags.album or "",
                "mb_albumid": tags.mb_albumid or "",
                "mb_trackid": tags.mb_trackid or "",
                "length": tags.length,
            }
        )
    order, files = pair(files, expected, REVIEWED.get(album["release"], {}).get("order"))

    gaps, mismatched = [], []
    for position, (file, track) in enumerate(zip(files, expected), 1):
        if track["length"]:
            gaps.append(abs(file["length"] - track["length"] / 1000))
        if not title_matches(named(file), track["title"]):
            mismatched.append({"position": position, "file": file["name"], "tag": file["title"], "expected": track["title"]})
    ids = {f["mb_albumid"] for f in files if f["mb_albumid"]}
    return {
        "release": album["release"],
        "files": len(files),
        "tracks": len(expected),
        "order": order,
        "max_gap": round(max(gaps), 1) if gaps else None,
        "over_tolerance": sum(gap > tolerance for gap in gaps),
        "titles_matched": len(files) - len(mismatched),
        "title_mismatches": mismatched,
        "tagged": {key: sum(bool(f[key]) for f in files) for key in ("title", "artist", "album", "track")},
        "album_tags": sorted({f["album"] for f in files}),
        "mb_albumid": sorted(ids),
        "mb_trackid": sum(bool(f["mb_trackid"]) for f in files),
        "recordings": {file["name"]: track["recording"] for file, track in zip(files, expected)},
    }


def check_fingerprints(album, audio, cache, paired, key):
    import acoustid  # pyacoustid, as beets' chroma plugin uses

    folder = cache / "acoustid"
    folder.mkdir(exist_ok=True)
    expected = [track["recording"] for track in tracks(lookup(album["release"], cache))]
    result = {"release": album["release"], "files": len(album["files"]), "agree": 0, "none": [], "disagree": []}
    for entry in album["files"]:
        name = entry["name"]
        label = f"{album['release']}/{name}"
        cached = folder / f"{hashlib.sha1(label.encode()).hexdigest()}.json"
        if cached.exists():
            found = json.loads(cached.read_text())
        else:
            duration, fingerprint = acoustid.fingerprint_file(str(audio / album["release"] / name))
            for attempt in range(5):
                ACOUSTID_LIMIT.wait()
                try:
                    answer = acoustid.lookup(key, fingerprint, duration, meta="recordings")
                    break
                except acoustid.WebServiceError:
                    if attempt == 4:
                        raise
                    time.sleep(5 * (attempt + 1))
            if answer.get("status") != "ok":
                raise RuntimeError(f"AcoustID: {answer.get('error')}")
            found = sorted({rec["id"] for hit in answer.get("results", []) for rec in hit.get("recordings") or []})
            cached.write_text(json.dumps(found))
        if paired[name] in found:
            result["agree"] += 1
        elif not found:
            result["none"].append(name)
        else:
            result["disagree"].append(
                {
                    "file": name,
                    "paired": expected.index(paired[name]) + 1,
                    "acoustid": [expected.index(rec) + 1 for rec in found if rec in expected],
                    "elsewhere": [rec for rec in found if rec not in expected],
                }
            )
    return result


def build(found, checked):
    answers = []
    for release, files in zip(found, checked):
        assert release["release"] == files["release"]
        reviewed = REVIEWED.get(release["release"], {})
        answers.append(
            {
                "release": release["release"],
                "release_group": release["release_group"],
                "artist": release["artist"],
                "title": release["title"],
                "equivalent": [other["release"] for other in release["equivalent"]] + reviewed.get("equivalent", []),
                "files": files["recordings"],
                "checked": {
                    "order from": files["order"],
                    "largest length gap (s)": files["max_gap"],
                    "titles matching": f"{files['titles_matched']} of {files['files']}",
                },
                "note": reviewed.get("note", ""),
            }
        )
    return answers


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("musicbrainz", "files", "fingerprints", "build"))
    parser.add_argument("--albums", type=Path, default=Path(__file__).parents[2] / "tests/sample/albums.json")
    parser.add_argument("--cache", type=Path, help="folder for cached MusicBrainz responses")
    parser.add_argument("--audio", type=Path, help="the folder download.py filled (files step)")
    parser.add_argument("--found", type=Path, help="the musicbrainz step's results (build step)")
    parser.add_argument("--checked", type=Path, help="the files step's results (fingerprints and build steps)")
    parser.add_argument("--env", type=Path, default=Path(__file__).parents[2] / ".env", help="file holding ACOUSTID_APP_KEY")
    parser.add_argument("--out", type=Path, required=True, help="JSON file for the results")
    parser.add_argument("--tolerance", type=float, default=3.0, help="seconds")
    parser.add_argument("--limit", type=int, help="check only the first N albums")
    args = parser.parse_args()

    if args.step == "build":
        answers = build(json.loads(args.found.read_text()), json.loads(args.checked.read_text()))
        args.out.write_text(json.dumps(answers, indent=1, ensure_ascii=False) + "\n")
        return 0
    args.cache.mkdir(parents=True, exist_ok=True)
    albums = json.loads(args.albums.read_text())[: args.limit]
    if args.step == "fingerprints":
        paired = {entry["release"]: entry["recordings"] for entry in json.loads(args.checked.read_text())}
        keys = dict(line.split("=", 1) for line in args.env.read_text().split() if "=" in line)
    results = []
    for number, album in enumerate(albums, 1):
        if args.step == "musicbrainz":
            results.append(alternatives(album, args.cache, args.tolerance))
        elif args.step == "files":
            results.append(check_files(album, args.audio, args.cache, args.tolerance))
        else:
            results.append(check_fingerprints(album, args.audio, args.cache, paired[album["release"]], keys["ACOUSTID_APP_KEY"]))
        print(f"{number} of {len(albums)}", flush=True)
    args.out.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n")
    print(f"done; MusicBrainz refused {REFUSED['count']} requests", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
