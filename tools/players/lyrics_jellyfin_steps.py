# SPDX-License-Identifier: GPL-3.0-or-later
# Lyrics player check, Jellyfin steps. Run from the run folder.
#   jellyfin_steps.py save-library      a second library on /music-save (read-write) with
#                                        SaveLyricsWithMedia on, otherwise as the first
#   jellyfin_steps.py scan               a normal library scan (/Library/Refresh)
#   jellyfin_steps.py replace <titles..> a ReplaceAllMetadata refresh of those tracks
#   jellyfin_steps.py wait               until every scheduled task is idle
import json, sys, time, urllib.request
from pathlib import Path

B = "http://127.0.0.1:18096"
A = 'MediaBrowser Client="curator-check", Device="check", DeviceId="curator-check", Version="0.1"'


def call(method, path, body=None, token=None):
    head = {"Content-Type": "application/json", "Authorization": A + (f', Token="{token}"' if token else "")}
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers=head)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


tk = call("POST", "/Users/AuthenticateByName", {"Username": "check", "Pw": Path("jellyfin.secret").read_text().strip()})["AccessToken"]
me = call("GET", "/Users/Me", token=tk)["Id"]


def wait():
    time.sleep(3)
    for i in range(200):
        busy = [t["Name"] for t in call("GET", "/ScheduledTasks", token=tk) if t.get("State") != "Idle"]
        if not busy:
            print(f"tasks idle after {i * 3 + 3} s")
            return
        time.sleep(3)
    print("still busy:", busy)


cmd = sys.argv[1]
if cmd == "save-library":
    none = [{"Type": t, "MetadataFetchers": [], "ImageFetchers": [], "MetadataFetcherOrder": [], "ImageFetcherOrder": []}
            for t in ("MusicArtist", "MusicAlbum", "Audio")]
    options = {"PathInfos": [{"Path": "/music-save"}], "EnableInternetProviders": False, "TypeOptions": none,
               "EnableRealtimeMonitor": False, "SaveLocalMetadata": False, "SaveLyricsWithMedia": True}
    call("POST", "/Library/VirtualFolders?name=Save&collectionType=music&refreshLibrary=true", {"LibraryOptions": options}, tk)
    wait()
    print(json.dumps([(f["Name"], f["Locations"], f["LibraryOptions"]["SaveLyricsWithMedia"]) for f in call("GET", "/Library/VirtualFolders", token=tk)]))
elif cmd == "scan":
    call("POST", "/Library/Refresh", token=tk)
    wait()
elif cmd == "replace":
    items = call("GET", f"/Items?userId={me}&Recursive=true&IncludeItemTypes=Audio&Fields=Path", token=tk)["Items"]
    for i in items:
        if i["Name"] in sys.argv[2:] and i["Path"].startswith("/music/"):
            call("POST", f"/Items/{i['Id']}/Refresh?metadataRefreshMode=FullRefresh&imageRefreshMode=Default&replaceAllMetadata=true&replaceAllImages=false", token=tk)
            print("refresh asked:", i["Name"])
    wait()
elif cmd == "wait":
    wait()
