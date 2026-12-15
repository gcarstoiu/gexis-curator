# SPDX-License-Identifier: GPL-3.0-or-later
"""What Plex shows for the mock albums, through its API on 127.0.0.1:32400 (no token: the
check server is not signed in and allows the Docker network), as results/plex.json."""
import json, urllib.request
from colour import colour

BASE = "http://127.0.0.1:32400"

def get(path):
    req = urllib.request.Request(BASE + path, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["MediaContainer"]

def fetch(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=60) as r:
            return r.read()
    except Exception:
        return b""

albums = {}
for a in get("/library/sections/1/all?type=9").get("Metadata", []):
    full = get(f"/library/metadata/{a['ratingKey']}").get("Metadata", [{}])[0]
    kinds = [f.get("tag") for f in full.get("Format", [])] + [f.get("tag") for f in full.get("Subformat", [])]
    albums[a["title"]] = {"album_artists": [a.get("parentTitle", "")], "album_shown": a.get("parentTitle"),
                          "comp": None, "type": " ".join(kinds) or None,
                          "cover": colour(fetch(a["thumb"])) if a.get("thumb") else "none", "tracks": []}
for t in get("/library/sections/1/all?type=10").get("Metadata", []):
    albums[t["parentTitle"]]["tracks"].append(
        {"title": t["title"], "artists": [t.get("originalTitle") or t.get("grandparentTitle", "")]})
version = get("/identity").get("version")
artists = sorted(a["title"] for a in get("/library/sections/1/all?type=8").get("Metadata", []))
json.dump({"player": "Plex " + version, "albums": albums, "artists": artists},
          open("results/plex.json", "w"), indent=1, ensure_ascii=False)
print(len(albums), "albums,", sum(len(a["tracks"]) for a in albums.values()), "tracks")
