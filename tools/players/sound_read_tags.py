# SPDX-License-Identifier: GPL-3.0-or-later
# Player check for ph-sound-analysis criterion 4: every answer the three players' APIs give for
# the test tracks, saved raw in results/raw/. Run from the run folder after each has scanned.
# Usage: read_tags.py lyrion|jellyfin|plex
import json, sys, urllib.parse, urllib.request
from pathlib import Path

RAW = Path("results/raw")
RAW.mkdir(parents=True, exist_ok=True)


def save(name, data):
    (RAW / f"{name}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))
    return data


def lyrion():
    def call(*params):
        body = json.dumps({"id": 1, "method": "slim.request", "params": ["", list(params)]}).encode()
        req = urllib.request.Request("http://127.0.0.1:9000/jsonrpc.js", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["result"]

    letters = "".join(chr(c) + chr(c).upper() for c in range(ord("a"), ord("z") + 1)) + "0123456789"
    save("lyrion-serverstatus", call("serverstatus", 0, 0))
    titles = save("lyrion-titles", call("titles", 0, 100, "tags:" + letters))
    infos = {}
    for t in titles.get("titles_loop", []):
        infos[t["title"]] = call("songinfo", 0, 200, f"track_id:{t['id']}", "tags:" + letters)
    save("lyrion-songinfo", infos)
    save("lyrion-genres", call("genres", 0, 100))
    save("lyrion-albums", call("albums", 0, 100, "tags:" + letters))
    print(len(titles.get("titles_loop", [])), "tracks")


def jellyfin():
    base = "http://127.0.0.1:18096"
    auth = 'MediaBrowser Client="curator-check", Device="check", DeviceId="curator-check", Version="0.1"'

    def call(method, path, body=None, token=None):
        head = {"Content-Type": "application/json", "Authorization": auth + (f', Token="{token}"' if token else "")}
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, method=method, headers=head)
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else None

    token = call("POST", "/Users/AuthenticateByName", {"Username": "check", "Pw": Path("jellyfin.secret").read_text().strip()})["AccessToken"]
    me = call("GET", "/Users/Me", token=token)["Id"]
    save("jellyfin-info", call("GET", "/System/Info/Public"))
    spec = call("GET", "/api-docs/openapi.json", token=token)
    schemas = spec["components"]["schemas"]
    fields = schemas["ItemFields"]["enum"]
    save("jellyfin-schema", {"ItemFields": fields, "BaseItemDto": sorted(schemas["BaseItemDto"]["properties"]),
                             "LibraryOptions": sorted(schemas["LibraryOptions"]["properties"])})
    q = f"/Items?userId={me}&Recursive=true&Limit=1000&Fields={','.join(fields)}"
    tracks = save("jellyfin-tracks", call("GET", q + "&IncludeItemTypes=Audio", token=token))
    save("jellyfin-albums", call("GET", q + "&IncludeItemTypes=MusicAlbum", token=token))
    full = {i["Name"]: call("GET", f"/Items/{i['Id']}?userId={me}", token=token) for i in tracks["Items"]}
    save("jellyfin-track-items", full)
    save("jellyfin-genres", call("GET", f"/Genres?userId={me}&Recursive=true", token=token))
    save("jellyfin-musicgenres", call("GET", f"/MusicGenres?userId={me}&Recursive=true", token=token))
    save("jellyfin-virtualfolders", call("GET", "/Library/VirtualFolders", token=token))
    print(len(tracks["Items"]), "tracks")


def plex():
    base = "http://127.0.0.1:32400"

    def get(path):
        req = urllib.request.Request(base + path, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)["MediaContainer"]

    save("plex-identity", get("/identity"))
    sections = save("plex-sections", get("/library/sections"))
    key = sections["Directory"][0]["key"]
    out = {}
    for kind, n in (("artists", 8), ("albums", 9), ("tracks", 10)):
        listed = save(f"plex-{kind}", get(f"/library/sections/{key}/all?type={n}"))
        out[kind] = {m["title"]: get(f"/library/metadata/{m['ratingKey']}") for m in listed.get("Metadata", [])}
    save("plex-metadata", out)
    for f in ("genre", "mood", "style"):
        for n in (8, 9, 10):
            try:
                save(f"plex-filter-{f}-type{n}", get(f"/library/sections/{key}/{f}?type={n}"))
            except Exception as error:
                save(f"plex-filter-{f}-type{n}", {"error": str(error)})
    print(len(out["tracks"]), "tracks")


{"lyrion": lyrion, "jellyfin": jellyfin, "plex": plex}[sys.argv[1]]()
