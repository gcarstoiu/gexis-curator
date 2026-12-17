# SPDX-License-Identifier: GPL-3.0-or-later
"""Pick the proposed test sample from the checked candidates.

Eligible: the Internet Archive item holds the album (archive_check.py status
"ok"), the item states a licence of the same family as MusicBrainz or states
none (decision 0016), no other candidate release links the same item, and the release is neither spoken
word nor left out by hand. Every eligible multi-disc release and compilation
is taken; the rest is drawn in a fixed random order, format by format, with at
most --per-artist albums per credited artist (Various Artists excepted), up to
--count albums and --max-gb in total. Albums under decision 0017 are then
removed without replacement.

Decision 0052 then replaced album 33, whose files' own tags state a non-commercial,
no-derivatives licence, by the first eligible album, in the same order and under the same
rules, of a second run on the licence addresses the first left out
(collect_candidates.py --ported, then check_archive.py, into --ported-out). It also passed
decision 0017's check and the check of its files' own tags.
"""

import argparse
import collections
import json
import random
import sys
from pathlib import Path

SEED = 20261214
ORIGINAL_FORMATS = ("Flac", "24bit Flac", "Ogg Vorbis", "Apple Lossless Audio")  # plus any MP3 format
# The roadmap covers music; spoken word would skew the accuracy figures.
SPOKEN = {"Audiobook", "Audio drama", "Spokenword", "Interview"}
# Left out by hand. Sexual or obscene titles or artist names, unfit for a public repository:
EXCLUDED = {
    "1606873e-bf8d-4c96-97de-3155c40a0da0", "190e03ee-58b1-404f-a67b-d4d2faf85624",
    "199b2cae-762e-4c1f-a0fa-84ad17621da0", "2d00cf12-c6ed-47b4-93c8-d522113d9249",
    "5c0678da-2615-436b-a5e0-18618e982cb5", "5ff4ba9d-a97f-4cb7-ad42-33d7f01a870c",
    "6547aed3-5339-465d-924e-6add5cfd310a", "86bdfab5-f8bd-428e-a6a1-1f33d7ebe3b0",
    "89dbab46-ead6-412c-a1f4-1c0cdd3471b1", "8b6376db-0830-486b-b0cb-31bf318e3762",
    "e7a6f733-d7d8-40d1-bc71-e7874c258878", "febfa305-6678-47dd-ba88-20a0c1a83f26",
    # Remixes of video-game music: the licence cannot cover the games' compositions.
    "cb8c3727-0631-496b-a7ce-c784a02a2b4b", "383a433a-2a57-45ec-a58d-c57511f42d5b",
    "3e5474b5-34ab-4902-a876-23a2cc167877", "d76514e9-730c-4326-8345-dd04be846acc",
}
# Who states the licence. Albums with the first come first (decision 0016).
STATED_BY = (
    "Internet Archive and MusicBrainz",
    "MusicBrainz, and a License.txt in the archive item",
    "MusicBrainz only",
)
# Decision 0017: artist or label from Russia, China, Iran or North Korea (MusicBrainz areas,
# archive descriptions and George's calls on borderline cases). Removed after the draw and
# not replaced, so the rest of the sample stays as it was.
REMOVED_AFTER_DRAW = {
    "b511876d-03c9-429e-ba81-b53e681a0889", "f5931c2f-5629-31fa-bd45-b3542fa42d55",
    "6a795b89-fec7-48f7-9e60-29b6166e8e07", "222d46a7-1ce7-3db1-a22b-d759b6926c28",
    "dc28a5e5-d8f9-47fc-a458-68569e03b27d", "59ae745a-ca26-4ef4-8a37-67d238c079a6",
    "b8156ff8-003b-4cff-afdb-cb9cb1d4e3fd", "15108af1-f217-4f95-a6d4-425ddacf821f",
    "bb42e93a-b560-411b-a4dd-7a7f6f30669f", "ea123485-4649-4d21-aac8-5b6413b9d194",
    "f7c6bd82-89c9-4208-9af8-50d3eff83346", "0bb230d6-c05f-42e8-bf8f-daacefdc53e6",
    "1e145c76-9115-4be7-a15f-c8182b85d960",
}
# Decision 0052: removed after the draw, and replaced from the --ported-out run.
REPLACED = {"a1aa577f-54e2-48c1-9f8a-a2f29f1d37e3"}  # the files' tags state CC BY-NC-ND 3.0
FROM_WAVE = ("VBR MP3", "Flac")  # derivatives used when the upload is WAVE or AIFF; MP3 keeps the sample small


def family(fmt):
    if "MP3" in fmt:
        return "MP3"
    return {
        "Flac": "FLAC", "24bit Flac": "FLAC 24-bit", "Ogg Vorbis": "Ogg Vorbis", "Apple Lossless Audio": "ALAC",
    }.get(fmt, fmt)


def same_family(url, other):
    def kind(u):
        return u.split("creativecommons.org/", 1)[-1].strip("/").split("/")[:2]
    return kind(url) == kind(other)


def choose_files(matches):
    """Prefer the uploader's own files; fall back to the archive's MP3 or FLAC made from WAVE."""
    originals = [m for m in matches if m["source"] == "original"]
    for m in originals:
        if "MP3" in m["format"] or m["format"] in ORIGINAL_FORMATS:
            return m
    if originals:
        for fmt in FROM_WAVE:
            for m in matches:
                if m["source"] == "derivative" and m["format"] == fmt:
                    return m
    return None


def eligible(out, max_album_gb, other=None):
    """The albums of one run that pass every rule; an item another release links, in either
    run, is left out."""
    candidates = {}
    for line in (out / "candidates.jsonl").read_text().splitlines():
        entry = json.loads(line)
        candidates[entry["id"]] = entry
    checks = [json.loads(line) for line in (out / "archive_check.jsonl").read_text().splitlines()]
    every = checks + ([json.loads(line) for line in (other / "archive_check.jsonl").read_text().splitlines()] if other else [])
    item_users = collections.Counter(i for c in every for i in c.get("archive_items", []))

    pool = []
    for check in checks:
        archive_licence = next((url for url in check.get("ia_licence") or [] if url), None)
        if check.get("status") != "ok" or not (check.get("licence_agrees") or archive_licence is None):
            continue
        licence_file = check.get("licence_file") or []
        if not all(same_family(url, check["mb_licence"]) for url in licence_file):
            continue  # the item's License.txt states another licence
        stated_by = STATED_BY[0] if archive_licence else STATED_BY[1] if licence_file else STATED_BY[2]
        if any(item_users[i] > 1 for i in check["archive_items"]):
            continue
        chosen = choose_files(check["matches"])
        if not chosen or chosen["size"] > max_album_gb * 1e9:
            continue
        release = candidates[check["id"]]
        if release["id"] in EXCLUDED or SPOKEN & set(release.get("secondary_types", [])):
            continue
        pool.append({
            "release": release["id"],
            "artist": release["artist"],
            "title": release["title"],
            "date": release.get("date"),
            "country": release.get("country"),
            "type": release.get("type"),
            "secondary_types": release.get("secondary_types", []),
            "discs": len(release["media"]),
            "tracks": len(release["tracks"]),
            "licence": archive_licence or check["mb_licence"],
            "licence_stated_by": stated_by,
            "musicbrainz_licence": check["mb_licence"],
            "source": [f"https://archive.org/details/{i}" for i in check["archive_items"]],
            "format": family(chosen["format"]),
            "archive_format": chosen["format"],
            "from_upload": chosen["source"] == "original",
            "size": chosen["size"],
            "files": [{k: f[k] for k in ("item", "name", "size", "sha1")} for f in chosen["files"]],
        })

    return pool


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="folder holding candidates.jsonl and archive_check.jsonl")
    parser.add_argument("--albums", type=Path, required=True, help="albums.json to write")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--max-gb", type=float, default=30.0)
    parser.add_argument("--max-album-gb", type=float, default=1.0)
    parser.add_argument("--per-artist", type=int, default=2, help="so a few prolific artists do not dominate")
    parser.add_argument("--ported-out", type=Path, help="the second run's folder, for decision 0052's replacement")
    args = parser.parse_args()

    pool = eligible(args.out, args.max_album_gb)
    # Albums whose licence the item's metadata states come first (decision 0016). Each tier
    # is shuffled on its own, so adding the second tier left the first tier's picks as they were.
    tiers = [[a for a in pool if a["licence_stated_by"] == STATED_BY[0]],
             [a for a in pool if a["licence_stated_by"] != STATED_BY[0]]]
    for tier in tiers:
        tier.sort(key=lambda a: a["release"])
        random.Random(SEED).shuffle(tier)
    pool = tiers[0] + tiers[1]
    picked, total, per_artist = [], 0, collections.Counter()

    def take(album):
        nonlocal total
        if album in picked or len(picked) >= args.count or total + album["size"] > args.max_gb * 1e9:
            return
        if album["artist"] != "Various Artists" and per_artist[album["artist"]] >= args.per_artist:
            return
        picked.append(album)
        total += album["size"]
        per_artist[album["artist"]] += 1

    for album in pool:
        if album["discs"] > 1 or "Compilation" in album["secondary_types"]:
            take(album)
    # Tier by tier, round-robin across formats so the scarcer ones are not crowded out by MP3.
    for tier in tiers:
        by_format = collections.defaultdict(list)
        for album in tier:
            by_format[album["format"]].append(album)
        queues = [collections.deque(by_format[f]) for f in sorted(by_format)]
        while len(picked) < args.count and any(queues):
            for queue in queues:
                if queue:
                    take(queue.popleft())

    picked = [album for album in picked if album["release"] not in REMOVED_AFTER_DRAW | REPLACED]
    if args.ported_out:
        artists = collections.Counter(a["artist"] for a in picked)
        second = eligible(args.ported_out, args.max_album_gb, args.out)
        tiers = [[a for a in second if a["licence_stated_by"] == STATED_BY[0]],
                 [a for a in second if a["licence_stated_by"] != STATED_BY[0]]]
        for tier in tiers:
            tier.sort(key=lambda a: a["release"])
            random.Random(SEED).shuffle(tier)
        fits = [a for a in tiers[0] + tiers[1]
                if a["artist"] == "Various Artists" or artists[a["artist"]] < args.per_artist]
        picked += fits[: len(REPLACED)]
    total = sum(album["size"] for album in picked)
    picked.sort(key=lambda a: (a["artist"].casefold(), a["title"].casefold()))
    args.albums.parent.mkdir(parents=True, exist_ok=True)
    args.albums.write_text(json.dumps(picked, indent=1, ensure_ascii=False) + "\n")
    print(f"eligible {len(pool)}; picked {len(picked)}, {total / 1e9:.1f} GB", flush=True)
    print("formats", dict(collections.Counter(a["format"] for a in picked)), flush=True)


if __name__ == "__main__":
    sys.exit(main())
