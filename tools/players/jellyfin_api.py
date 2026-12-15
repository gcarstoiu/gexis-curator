# SPDX-License-Identifier: GPL-3.0-or-later
"""Jellyfin on 127.0.0.1:18096 for the player checks: first start, a music library with no
internet metadata, and what it shows for the mock albums. Usage: jellyfin_api.py setup|read."""
import json, secrets, sys, time, urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:18096"
SECRET = Path.cwd() / "jellyfin.secret"  # in the working folder, never the repository
AUTH = 'MediaBrowser Client="curator-check", Device="check", DeviceId="curator-check", Version="0.1"'


def call(method, path, body=None, token=None):
    head = {"Content-Type": "application/json", "Authorization": AUTH + (f', Token="{token}"' if token else "")}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=head)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def login():
    password = SECRET.read_text().strip()
    return call("POST", "/Users/AuthenticateByName", {"Username": "check", "Pw": password})["AccessToken"]


def setup():
    password = secrets.token_urlsafe(18)
    SECRET.write_text(password)
    SECRET.chmod(0o600)
    call("POST", "/Startup/Configuration", {"UICulture": "en-US", "MetadataCountryCode": "DE", "PreferredMetadataLanguage": "en"})
    call("GET", "/Startup/User")
    call("POST", "/Startup/User", {"Name": "check", "Password": password})
    call("POST", "/Startup/RemoteAccess", {"EnableRemoteAccess": False, "EnableAutomaticPortMapping": False})
    call("POST", "/Startup/Complete")
    token = login()
    none = [{"Type": t, "MetadataFetchers": [], "ImageFetchers": [], "MetadataFetcherOrder": [], "ImageFetcherOrder": []}
            for t in ("MusicArtist", "MusicAlbum", "Audio")]
    options = {"PathInfos": [{"Path": "/music"}], "EnableInternetProviders": False, "TypeOptions": none,
               "EnableRealtimeMonitor": False, "SaveLocalMetadata": False}
    call("POST", "/Library/VirtualFolders?name=Mock&collectionType=music&refreshLibrary=true", {"LibraryOptions": options}, token)
    print("set up")


def fetch(path, token):
    req = urllib.request.Request(BASE + path, headers={"Authorization": AUTH + f', Token="{token}"'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    except Exception:
        return b""


def read():
    from colour import colour
    token = login()
    me = call("GET", "/Users/Me", token=token)["Id"]
    q = f"/Items?userId={me}&Recursive=true&Limit=1000&Fields=Path,Tags,Genres"
    albums = {}
    for a in call("GET", q + "&IncludeItemTypes=MusicAlbum", token=token)["Items"]:
        image = fetch(f"/Items/{a['Id']}/Images/Primary", token) if "Primary" in a.get("ImageTags", {}) else b""
        albums[a["Name"]] = {"album_artists": [x["Name"] for x in a.get("AlbumArtists", [])], "album_shown": a.get("AlbumArtist"),
                             "comp": None, "type": None, "cover": colour(image), "tracks": []}
    for i in call("GET", q + "&IncludeItemTypes=Audio", token=token)["Items"]:
        if i.get("Album") in albums:  # a file it read no tags from has no album
            albums[i["Album"]]["tracks"].append({"title": i["Name"], "artists": i.get("Artists", [])})
    info = call("GET", "/System/Info/Public")
    artists = sorted(a["Name"] for a in call("GET", f"/Artists?userId={me}&Limit=500", token=token)["Items"])
    json.dump({"player": "Jellyfin " + info["Version"], "albums": albums, "artists": artists},
              open(Path.cwd() / "results" / "jellyfin.json", "w"), indent=1, ensure_ascii=False)
    print(len(albums), "albums,", sum(len(a["tracks"]) for a in albums.values()), "tracks")


def refresh():
    call("POST", "/Library/Refresh", token=login())
    print("refresh started")


{"setup": setup, "read": read, "refresh": refresh}[sys.argv[1]]()
