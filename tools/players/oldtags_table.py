# SPDX-License-Identifier: GPL-3.0-or-later
# Player check for old tags (Finding 014): where each album's own value turns up in what each
# player returned (oldtags_read.py), leaving out what the blank album of the same format has
# at the same place. Run from the run folder; writes results/table.json and prints a summary.
import json
import re
from pathlib import Path

PLAYERS = tuple(p for p in ("lyrion", "jellyfin", "plex") if (Path("results") / f"{p}.json").exists())
manifest = json.loads(Path("manifest.json").read_text())
data = {p: json.loads((Path("results") / f"{p}.json").read_text()) for p in PLAYERS}
# Places that name or number the item rather than say anything about its tags.
VOLATILE = re.compile(r"(^|\.)(id|guid|key|ratingKey|parentRatingKey|grandparentRatingKey|Etag|"
                      r"ServerId|ParentId|AlbumId|ChannelId|DisplayPreferencesId|PlaylistItemId|"
                      r"addedAt|updatedAt|DateCreated|DateLastSaved|DateLastMediaAdded|"
                      r"lastUpdated|modificationTime|addedTime|url|coverid|artwork_track_id|"
                      r"file|Path|path|thumb|art|ImageTags|BackdropImageTags|ImageBlurHashes|"
                      r"PrimaryImageItemId|ParentPrimaryImageItemId|ParentBackdropItemId|ItemId)(\.|$)", re.I)


def walk(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v, prefix + "[]")
    else:
        yield prefix, obj


def own(player, a):
    """The track's and the album's objects, as (place, value) pairs."""
    d = data[player]
    out = []
    for place, value in walk(d["tracks"].get(a["title"], {})):
        out.append(("track." + place, value))
    for place, value in walk(d["albums"].get(a["album"], {})):
        out.append(("album." + place, value))
    return out


def found(a, value):
    find = str(a.get("find", ""))
    kind = a.get("kind")
    if value is None or isinstance(value, bool) and kind != "flag":
        return False
    text = str(value)
    if kind in ("year", "date"):
        return text == find or text.startswith(find + "-") or re.search(rf"(^|\D){find}(\D|$)", text) is not None
    if kind == "type":
        return re.search(r"(^|\W)ep(\W|$)", text, re.I) is not None
    if kind == "number":
        return text in ("47", "53", "47/53")
    if kind in ("flag", "rating"):
        return False  # only the comparison with the blank album tells these
    return find.lower() in text.lower()


def read_hit(find, value):
    """The value of a tag the curator reads, beside an old one."""
    if value is None or isinstance(value, bool):
        return False
    text = str(value)
    if find.isdigit() and len(find) == 4:
        return re.search(rf"(^|\D){find}(\D|$)", text) is not None
    if find == "album":
        return text.lower() == "album"
    if find == "-2.5":
        return text in ("-2.5", "-2.50", "-2.50 dB")
    return find.lower() in text.lower()


blanks = {a["format"]: a for a in manifest if a["role"] == "blank"}
table = []
for a in manifest:
    if a["role"] not in ("alone", "both", "control", "tagged"):
        continue
    row = {"n": a["n"], "format": a["format"], "role": a["role"], "key": a.get("key"), "value": a.get("value"),
           "read_key": a.get("read_key"), "read_value": a.get("read_value"), "players": {}}
    for p in PLAYERS:
        mine = own(p, a)
        if not mine:
            row["players"][p] = {"missing": True}
            continue
        blank = {}
        for place, value in own(p, blanks[a["format"]]):
            blank.setdefault(place, []).append(value)
        hits, differs = [], []
        for place, value in mine:
            if VOLATILE.search(place.split(".", 1)[1]):
                continue
            if value in blank.get(place, []):
                continue
            if a["role"] == "alone" and found(a, value):
                hits.append([place, value])
            elif a["role"] == "control":
                for what, v in a["values"].items():
                    v = v[:4] if what in ("date", "original") else v
                    if what == "type":
                        hit = re.search(r"(^|\W)ep(\W|$)", str(value), re.I) is not None
                    else:
                        hit = v.lower() in str(value).lower()
                    if hit:
                        hits.append([f"{what}: {place}", value])
            elif a["role"] in ("both", "tagged"):
                if found(a, value):
                    hits.append([place, value])
                if any(read_hit(str(rf), value) for rf in a.get("read_finds") or [a["read_find"]]):
                    hits.append(["READ " + place, value])
            differs.append([place, value])
        if a["role"] == "alone":
            for name, listed in data[p]["extra"].items():
                if name.endswith(("_by_album", "_by_title", "_by_sortname", "_by_titlesort")):
                    # Sorted by its sort tag ("Aaaa …"): before the first blank album, whose
                    # plain name comes first of all the test albums'.
                    albums = name.startswith("albums")
                    there = a["album"] if albums else a["title"]
                    first = "Old Tag 001" if albums else "Track 001"
                    if there in listed and first in listed and listed.index(there) < listed.index(first):
                        hits.append([f"extra.{name} sorted first", there])
                    continue
                for place, value in walk(listed):
                    # A library-wide list names an album only by a value of its own: not a
                    # release type, which the controls share, nor a decade.
                    shared = a["kind"] == "type" or "decade" in place
                    if found(a, value) and not shared:
                        hits.append([f"extra.{name}.{place}", value])
        row["players"][p] = {"hits": hits, "differs": differs}
    table.append(row)

def short(place):
    if place.startswith("extra"):
        return place
    head = ""
    if ": " in place:
        head, place = place.split(": ", 1)
        head += "→"
    if place.startswith("READ "):
        head, place = "READ→", place[5:]
    return f"{head}{place.split('.')[0]}:{place.split('.')[-1]}"


Path("results/table.json").write_text(json.dumps(table, indent=1, ensure_ascii=False))
for row in table:
    parts = []
    for p in PLAYERS:
        cell = row["players"][p]
        if cell.get("missing"):
            parts.append(f"{p}: NOT LISTED")
            continue
        names = sorted({short(h[0]) for h in cell["hits"]})
        parts.append(f"{p}: {', '.join(names) or '-'}")
    label = row["key"] if row["role"] != "control" else "control"
    if row["role"] == "both":
        label = f"{row['key']} + {row['read_key']}"
    print(f"{row['n']:3} {row['format']:8} {label:38} | " + " | ".join(parts))
