# SPDX-License-Identifier: GPL-3.0-or-later
"""What Lyrion shows for the mock albums, through its JSON-RPC API on 127.0.0.1:9000, as
results/lyrion.json."""
import json, urllib.request
from colour import colour

def call(*params):
    body = json.dumps({"id": 1, "method": "slim.request", "params": ["", list(params)]}).encode()
    with urllib.request.urlopen("http://127.0.0.1:9000/jsonrpc.js", body, timeout=30) as r:
        return json.load(r)["result"]

def fetch(path):
    try:
        with urllib.request.urlopen("http://127.0.0.1:9000" + path, timeout=30) as r:
            return r.read()
    except Exception:
        return b""

albums = {}
for a in call("albums", 0, 1000, "tags:alSCWjJK")["albums_loop"]:
    art = a.get("artwork_track_id")
    albums[a["album"]] = {"album_artists": [], "album_shown": a.get("artist"), "comp": a.get("compilation"),
                          "type": a.get("release_type"), "cover": colour(fetch(f"/music/{art}/cover.jpg")) if art else "none",
                          "tracks": []}
for s in call("titles", 0, 2000, "tags:alAsS")["titles_loop"]:
    album = albums[s["album"]]
    album["tracks"].append({"title": s["title"], "artists": s.get("trackartist", s.get("artist", "")).split(", ")})
    album["album_artists"] = s.get("albumartist", "").split(", ") if s.get("albumartist") else album["album_artists"]
json.dump({"player": "Lyrion " + call("serverstatus", 0, 0)["version"], "albums": albums,
           "artists": sorted(x["artist"] for x in call("artists", 0, 1000)["artists_loop"])},
          open("results/lyrion.json", "w"), indent=1, ensure_ascii=False)
print(len(albums), "albums,", sum(len(a["tracks"]) for a in albums.values()), "tracks")
