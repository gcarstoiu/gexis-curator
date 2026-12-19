# SPDX-License-Identifier: GPL-3.0-or-later
# Player check for the MusicBrainz credits (Finding 015): where each album's own values turn up
# in what each player returned (credits_read.py), leaving out what the blank album of the same
# format has at the same place. Run from the run folder; writes results/table.json and prints
# one line per check and player.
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
# Places that differ from the blank album only by the album's or track's own name or number.
NAMING = re.compile(r"(^|\.)(title|Name|SortName|album|Album|parentTitle|titleSort|tracknum|IndexNumber|"
                    r"index|OriginalTitle|ForcedSortName|duration|size|bitrate|filesize|Size|Bitrate|"
                    r"RunTimeTicks|CumulativeRunTimeTicks)$")
REFERENCE = {"lyrion": "Crd004 Person", "jellyfin": "Crd004 Person"}  # a composer with no sort name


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
    """The album's tracks' and the album's objects, as (place, value) pairs."""
    d = data[player]
    out = []
    for t in a["titles"]:
        for place, value in walk(d["tracks"].get(t, {})):
            out.append(("track." + place, value))
    for place, value in walk(d["albums"].get(a["album"], {})):
        out.append(("album." + place, value))
    return out


def found(c, value):
    if value is None or isinstance(value, bool):
        return False
    text, find, kind = str(value), str(c["find"]), c["kind"]
    if kind == "fulldate":
        return re.search(rf"(^|\D){find}(\D|$)", text) is not None
    if kind == "enum":
        return re.search(rf"(^|\W){re.escape(find)}(\W|$)", text, re.I) is not None
    if kind == "number":
        return text in ("47", "53", "47/53")
    if kind == "movement":
        return any(m.lower() in text.lower() for m in ("Allegro", "Largo", "Presto"))
    if kind in ("person", "text"):
        return str(c["value"]).lower() in text.lower()  # the whole name: a token alone also matches others
    return find.lower() in text.lower()


def full(c, value):
    """For a full date: whether the month and day show too."""
    y, m, d = c["value"].split("-")
    text = str(value)
    return f"{y}-{m}-{d}" in text or f"{y}{m}{d}" in text


blanks = {a["format"]: a for a in manifest if a["group"] == "blank"}
table = []
for a in manifest:
    if a["group"] == "blank":
        continue
    for c in a["checks"]:
        row = {"n": a["n"], "format": a["format"], "group": a["group"], "label": a["label"], **c, "players": {}}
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
                if not NAMING.search(place):
                    differs.append([place, value])
                if found(c, value):
                    hits.append([place, value] + (["FULL"] if c["kind"] == "fulldate" and full(c, value) else []))
            unique = "Crd" in str(c["find"]) or "Srt" in str(c["find"]) or c["kind"] == "code"
            for name, listed in data[p]["extra"].items():
                if name.endswith(("_by_album", "_by_title", "_by_sortname", "_by_titlesort")):
                    continue
                if not unique:
                    continue
                for place, value in walk(listed):
                    if found(c, value):
                        hits.append([f"extra.{name}.{place}", value])
            if c["kind"] == "sort" and p in REFERENCE:
                # Sorted by its sort name: the composer comes before one that has none.
                names = ([x.get("artist") for x in data[p]["extra"]["roles"]["COMPOSER"]] if p == "lyrion"
                         else data[p]["extra"]["persons_by_sortname"])
                composer = next(x["value"] for x in a["checks"] if x["tag"] == "composer")
                if composer in names and REFERENCE[p] in names:
                    before = names.index(composer) < names.index(REFERENCE[p])
                    hits.append([f"order: composer {'before' if before else 'after'} {REFERENCE[p]}", composer])
            row["players"][p] = {"hits": hits, "differs": differs}
        table.append(row)


def short(h):
    place = h[0]
    if place.startswith(("extra", "order")):
        return place.split("[]")[0] if place.startswith("extra") else place
    parts = place.split(".")
    return f"{parts[0]}:{parts[-1]}" + ("(full)" if "FULL" in h[2:] else "")


Path("results/table.json").write_text(json.dumps(table, indent=1, ensure_ascii=False))
for row in table:
    cells = []
    for p in PLAYERS:
        cell = row["players"][p]
        if cell.get("missing"):
            cells.append(f"{p}: NOT LISTED")
            continue
        cells.append(f"{p}: {', '.join(sorted({short(h) for h in cell['hits']})) or '-'}")
    print(f"{row['n']:3} {row['format']:8} {row['label'][:34]:34} {row['tag'][:16]:16} {row['written'][:20]:20} | "
          + " | ".join(cells))
