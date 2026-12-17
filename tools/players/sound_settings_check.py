# SPDX-License-Identifier: GPL-3.0-or-later
# Optional, non-default settings: Lyrion's splitList with "/" added, Jellyfin's custom tag
# delimiters switched on. Run from the run folder after read_tags.py has saved the defaults.
# Usage: settings_check.py lyrion-set|jellyfin-set|lyrion-read|jellyfin-read
import json, sys, urllib.request
from pathlib import Path

RAW = Path("results/raw-settings")
RAW.mkdir(parents=True, exist_ok=True)
AUTH = 'MediaBrowser Client="curator-check", Device="check", DeviceId="curator-check", Version="0.1"'


def lms(*params):
    body = json.dumps({"id": 1, "method": "slim.request", "params": ["", list(params)]}).encode()
    req = urllib.request.Request("http://127.0.0.1:9000/jsonrpc.js", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["result"]


def jf(method, path, body=None, token=None):
    head = {"Content-Type": "application/json", "Authorization": AUTH + (f', Token="{token}"' if token else "")}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request("http://127.0.0.1:18096" + path, data=data, method=method, headers=head)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def token():
    return jf("POST", "/Users/AuthenticateByName", {"Username": "check", "Pw": Path("jellyfin.secret").read_text().strip()})["AccessToken"]


cmd = sys.argv[1]
if cmd == "lyrion-set":
    lms("pref", "splitList", "; /")
    print("splitList now", lms("pref", "splitList", "?"))
    lms("wipecache")
elif cmd == "lyrion-read":
    out = {"splitList": lms("pref", "splitList", "?"),
           "titles": [{k: t.get(k) for k in ("title", "genre", "genres", "genre_ids")} for t in lms("titles", 0, 100, "tags:gGpP")["titles_loop"]],
           "genres": lms("genres", 0, 100)}
    (RAW / "lyrion.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    for t in out["titles"]:
        print(t)
elif cmd == "jellyfin-set":
    tk = token()
    folder = jf("GET", "/Library/VirtualFolders", token=tk)[0]
    options = folder["LibraryOptions"]
    options["UseCustomTagDelimiters"] = True
    jf("POST", "/Library/VirtualFolders/LibraryOptions", {"Id": folder["ItemId"], "LibraryOptions": options}, tk)
    me = jf("GET", "/Users/Me", token=tk)["Id"]
    for i in jf("GET", f"/Items?userId={me}&Recursive=true&IncludeItemTypes=Audio,MusicAlbum", token=tk)["Items"]:
        jf("POST", f"/Items/{i['Id']}/Refresh?metadataRefreshMode=FullRefresh&imageRefreshMode=Default&replaceAllMetadata=true&replaceAllImages=false", token=tk)
    print("delimiters on, refresh asked for every track and album")
elif cmd == "jellyfin-read":
    tk = token()
    me = jf("GET", "/Users/Me", token=tk)["Id"]
    folder = jf("GET", "/Library/VirtualFolders", token=tk)[0]["LibraryOptions"]
    tracks = jf("GET", f"/Items?userId={me}&Recursive=true&IncludeItemTypes=Audio&Fields=Genres,DateLastRefreshed", token=tk)["Items"]
    out = {"options": {k: folder[k] for k in ("UseCustomTagDelimiters", "CustomTagDelimiters", "DelimiterWhitelist")},
           "tracks": [{"title": t["Name"], "genres": t.get("Genres"), "refreshed": t.get("DateLastRefreshed")} for t in tracks],
           "musicgenres": [g["Name"] for g in jf("GET", f"/MusicGenres?userId={me}&Recursive=true", token=tk)["Items"]]}
    (RAW / "jellyfin.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps(out, indent=1, ensure_ascii=False))
