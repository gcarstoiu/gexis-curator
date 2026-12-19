# SPDX-License-Identifier: GPL-3.0-or-later
# Player check for the MusicBrainz credits (Finding 015): everything each player's API returns
# for the test tracks and albums, saved raw as results/<player>.json, keyed by track and album
# title, with the players' sorted lists, people, roles, works and filters. Run from the run folder.
# Usage: credits_read.py lyrion|jellyfin|plex
import json
import sys
import urllib.request
from pathlib import Path

OUT = Path("results")
OUT.mkdir(exist_ok=True)


def save(player, data):
    (OUT / f"{player}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))
    print(player, len(data["tracks"]), "tracks,", len(data["albums"]), "albums")


def lyrion():
    def call(*params):
        body = json.dumps({"id": 1, "method": "slim.request", "params": ["", list(params)]}).encode()
        req = urllib.request.Request("http://127.0.0.1:9000/jsonrpc.js", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)["result"]

    letters = "".join(chr(c) + chr(c).upper() for c in range(ord("a"), ord("z") + 1)) + "0123456789"
    titles = call("titles", 0, 1000, "tags:" + letters).get("titles_loop", [])
    tracks = {}
    for t in titles:
        info = call("songinfo", 0, 300, f"track_id:{t['id']}", "tags:" + letters).get("songinfo_loop", [])
        merged = {}
        for part in info:
            merged.update(part)
        tracks[t["title"]] = {"titles": t, "songinfo": merged}
    albums = {a["album"]: a for a in call("albums", 0, 1000, "tags:" + letters).get("albums_loop", [])}
    extra = {
        "server": call("serverstatus", 0, 0),
        "albums_by_album": [a["album"] for a in call("albums", 0, 1000, "sort:album", "tags:l").get("albums_loop", [])],
        "titles_by_title": [t["title"] for t in call("titles", 0, 1000, "sort:title").get("titles_loop", [])],
        "years": call("years", 0, 1000).get("years_loop", []),
        "artists": call("artists", 0, 1000, "tags:s").get("artists_loop", []),
        "roles": {r: call("artists", 0, 1000, f"role_id:{r}", "tags:s").get("artists_loop", [])
                  for r in ("ALBUMARTIST", "ARTIST", "COMPOSER", "CONDUCTOR", "BAND", "TRACKARTIST")},
        "works": call("works", 0, 1000, "tags:" + letters),
        "genres": call("genres", 0, 1000).get("genres_loop", []),
        "prefs": {p: call("pref", p, "?").get("_p2") for p in (
            "useTIT1AsWork", "useTPE2AsAlbumArtist", "worksScan", "myClassicalGenres", "userDefinedRoles",
            "conductorInArtists", "composerInArtists", "bandInArtists")},
    }
    save("lyrion", {"tracks": tracks, "albums": albums, "extra": extra})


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

    token = call("POST", "/Users/AuthenticateByName",
                 {"Username": "check", "Pw": Path("jellyfin.secret").read_text().strip()})["AccessToken"]
    me = call("GET", "/Users/Me", token=token)["Id"]
    fields = call("GET", "/api-docs/openapi.json", token=token)["components"]["schemas"]["ItemFields"]["enum"]
    q = f"/Items?userId={me}&Recursive=true&Limit=1000&Fields={','.join(fields)}"
    listed = call("GET", q + "&IncludeItemTypes=Audio", token=token)["Items"]
    tracks = {i["Name"]: {"list": i, "item": call("GET", f"/Items/{i['Id']}?userId={me}", token=token)}
              for i in listed}
    albums = {a["Name"]: a for a in call("GET", q + "&IncludeItemTypes=MusicAlbum", token=token)["Items"]}
    extra = {
        "info": call("GET", "/System/Info/Public"),
        "albums_by_sortname": [a["Name"] for a in call(
            "GET", f"/Items?userId={me}&Recursive=true&IncludeItemTypes=MusicAlbum&SortBy=SortName", token=token)["Items"]],
        "tracks_by_sortname": [a["Name"] for a in call(
            "GET", f"/Items?userId={me}&Recursive=true&IncludeItemTypes=Audio&SortBy=SortName", token=token)["Items"]],
        "persons": call("GET", f"/Persons?userId={me}", token=token),
        "persons_by_sortname": [p["Name"] for p in call(
            "GET", f"/Persons?userId={me}&SortBy=SortName", token=token)["Items"]],
        "people": {i["Name"]: call("GET", f"/Items?userId={me}&Recursive=true&Person={urllib.request.quote(i['Name'])}"
                                   "&IncludeItemTypes=Audio,MusicAlbum", token=token)["Items"]
                   for i in call("GET", f"/Persons?userId={me}", token=token)["Items"]},
        "studios": call("GET", f"/Studios?userId={me}", token=token),
        "artists": call("GET", f"/Artists?userId={me}&Limit=1000", token=token),
        "years": call("GET", f"/Years?userId={me}&Recursive=true", token=token),
        "library": call("GET", "/Library/VirtualFolders", token=token),
    }
    save("jellyfin", {"tracks": tracks, "albums": albums, "extra": extra})


def plex():
    base = "http://127.0.0.1:32400"

    def get(path):
        req = urllib.request.Request(base + path, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)["MediaContainer"]

    key = get("/library/sections")["Directory"][0]["key"]
    out = {}
    for kind, n in (("artists", 8), ("albums", 9), ("tracks", 10)):
        listed = get(f"/library/sections/{key}/all?type={n}").get("Metadata", [])
        out[kind] = {m["title"]: get(f"/library/metadata/{m['ratingKey']}")["Metadata"][0] for m in listed}
    extra = {
        "identity": get("/identity"),
        "albums_by_titlesort": [m["title"] for m in get(f"/library/sections/{key}/all?type=9&sort=titleSort").get("Metadata", [])],
        "tracks_by_titlesort": [m["title"] for m in get(f"/library/sections/{key}/all?type=10&sort=titleSort").get("Metadata", [])],
        "artists": sorted(out["artists"]),
        "filters": {},
    }
    # Every filter the section offers for artists, albums and tracks, with its entries.
    for n in (8, 9, 10):
        offered = get(f"/library/sections/{key}/filters?type={n}").get("Directory", [])
        extra["filters"][f"offered-type{n}"] = offered
        for f in offered:
            path = f["key"] if "type=" in f["key"] else f["key"] + ("&" if "?" in f["key"] else "?") + f"type={n}"
            try:
                extra["filters"][f"{f['filter']}-type{n}"] = get(path)
            except Exception as error:  # a filter that answers with an error
                extra["filters"][f"{f['filter']}-type{n}"] = {"error": str(error)}
    save("plex", {"tracks": out["tracks"], "albums": out["albums"], "extra": extra})


{"lyrion": lyrion, "jellyfin": jellyfin, "plex": plex}[sys.argv[1]]()
