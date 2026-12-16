# SPDX-License-Identifier: GPL-3.0-or-later
# Finding 009: what Lyrion, Jellyfin and Plex show for an artist's folder.jpg, artist.jpg,
# fanart.jpg and artist.nfo. Run from the working folder after the players have scanned.
import json, sys, urllib.request, xml.etree.ElementTree as ET
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from colour import colour

class jf:
    BASE = "http://127.0.0.1:18096"
    AUTH = 'MediaBrowser Client="curator-check", Device="check", DeviceId="curator-check", Version="0.1"'

    @staticmethod
    def call(method, path, body=None, token=None):
        head = {"Content-Type": "application/json", "Authorization": jf.AUTH + (f', Token="{token}"' if token else "")}
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(jf.BASE + path, data=data, method=method, headers=head)
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else None

    @staticmethod
    def login():
        from pathlib import Path
        return jf.call("POST", "/Users/AuthenticateByName", {"Username": "check", "Pw": Path("jellyfin.secret").read_text().strip()})["AccessToken"]

    @staticmethod
    def fetch(path, token):
        return get(jf.BASE + path, {"Authorization": jf.AUTH + f', Token="{token}"'})[1]

def get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except Exception as error:
        return getattr(error, "code", 0), b""

out = {}
# Lyrion 9.1.1
body = json.dumps({"id": 1, "method": "slim.request", "params": ["", ["artists", 0, 50, "tags:4s"]]}).encode()
req = urllib.request.Request("http://127.0.0.1:9000/jsonrpc.js", data=body, headers={"Content-Type": "application/json"})
loop = json.load(urllib.request.urlopen(req, timeout=60))["result"].get("artists_loop", [])
for a in loop:
    pid = a.get("portraitid")
    status, img = get(f"http://127.0.0.1:9000/contributor/{pid}/cover_100x100_o") if pid else (0, b"")
    out.setdefault(a["artist"], {})["lyrion"] = {"picture": colour(img) if img else None}
# Jellyfin
token = jf.login()
me = jf.call("GET", "/Users/Me", token=token)["Id"]
items = jf.call("GET", f"/Items?userId={me}&Recursive=true&IncludeItemTypes=MusicArtist&Fields=Overview", token=token)["Items"]
for a in items:
    pic = jf.fetch(f"/Items/{a['Id']}/Images/Primary", token) if "Primary" in a.get("ImageTags", {}) else b""
    back = jf.fetch(f"/Items/{a['Id']}/Images/Backdrop", token) if a.get("BackdropImageTags") else b""
    out.setdefault(a["Name"], {})["jellyfin"] = {"picture": colour(pic) if pic else None, "background": colour(back) if back else None, "biography": (a.get("Overview") or "")[:60] or None}
# Plex
status, raw = get("http://127.0.0.1:32400/library/sections")
section = ET.fromstring(raw).find("Directory").get("key")
status, raw = get(f"http://127.0.0.1:32400/library/sections/{section}/all?type=8")
for a in ET.fromstring(raw).findall("Directory"):
    thumb, art = a.get("thumb"), a.get("art")
    pic = get("http://127.0.0.1:32400" + thumb)[1] if thumb else b""
    back = get("http://127.0.0.1:32400" + art)[1] if art else b""
    out.setdefault(a.get("title"), {})["plex"] = {"picture": colour(pic) if pic else None, "background": colour(back) if back else None, "biography": (a.get("summary") or "")[:60] or None}
print(json.dumps(out, indent=1))
