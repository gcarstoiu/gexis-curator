# SPDX-License-Identifier: GPL-3.0-or-later
# Lyrics player check (draft Finding 013): every answer the players' APIs give about lyrics
# for the test tracks, raw, into results/raw/<label>-*.json. Run from the run folder.
# Usage: read_lyrics.py lyrion <label> | mai <label> | jellyfin <label> | plex <label> <section>
import json, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

RAW = Path("results/raw")
RAW.mkdir(parents=True, exist_ok=True)
JF = "http://127.0.0.1:18096"
JFAUTH = 'MediaBrowser Client="curator-check", Device="check", DeviceId="curator-check", Version="0.1"'


def save(name, data):
    (RAW / f"{name}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))
    return data


def lms(*params, timeout=90):
    body = json.dumps({"id": 1, "method": "slim.request", "params": ["", list(params)]}).encode()
    req = urllib.request.Request("http://127.0.0.1:9000/jsonrpc.js", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)["result"]


def tracks_lyrion():
    return lms("titles", 0, 500, "tags:uwdo")["titles_loop"]


def lyrion(label):
    titles = save(f"{label}-titles", lms("titles", 0, 500, "tags:uwdo"))
    info = {}
    for t in titles["titles_loop"]:
        loop = lms("songinfo", 0, 100, f"track_id:{t['id']}", "tags:uw")["songinfo_loop"]
        info[t["title"]] = {k: v for d in loop for k, v in d.items()}
    save(f"{label}-songinfo", info)
    print(len(titles["titles_loop"]), "tracks")


def mai(label):
    out = {}
    for t in tracks_lyrion():
        row = {"track_id": t["id"]}
        for ts in (1, 0):
            started = time.time()
            try:
                row[f"timestamps{ts}"] = lms("musicartistinfo", "lyrics", f"track_id:{t['id']}", f"timestamps:{ts}")
            except Exception as error:
                row[f"timestamps{ts}"] = {"exception": repr(error)}
            row[f"seconds{ts}"] = round(time.time() - started, 2)
        out[t["title"]] = row
    save(f"{label}-musicartistinfo", out)
    print(len(out), "tracks")


def jf(method, path, body=None, token=None, raw=False):
    head = {"Content-Type": "application/json", "Authorization": JFAUTH + (f', Token="{token}"' if token else "")}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(JF + path, data=data, method=method, headers=head)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            got = r.read()
            return r.status, (got.decode("utf-8", "replace") if raw else (json.loads(got) if got else None))
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")[:300]


def jf_token():
    return jf("POST", "/Users/AuthenticateByName", {"Username": "check", "Pw": Path("jellyfin.secret").read_text().strip()})[1]["AccessToken"]


def jellyfin(label):
    tk = jf_token()
    me = jf("GET", "/Users/Me", token=tk)[1]["Id"]
    items = jf("GET", f"/Items?userId={me}&Recursive=true&IncludeItemTypes=Audio&Limit=1000&Fields=Path,MediaStreams,MediaSources,DateLastRefreshed", token=tk)[1]["Items"]
    out = {}
    for i in items:
        status, lyrics = jf("GET", f"/Audio/{i['Id']}/Lyrics", token=tk)
        streams = [s for s in i.get("MediaStreams", []) if s.get("Type") == "Lyric"]
        out[i["Name"] + " @ " + i.get("Path", "")] = {
            "id": i["Id"], "path": i.get("Path"), "HasLyrics": i.get("HasLyrics"),
            "lyric_streams": streams, "lyrics_status": status, "lyrics": lyrics,
        }
    save(f"{label}-jellyfin", out)
    save(f"{label}-jellyfin-virtualfolders", jf("GET", "/Library/VirtualFolders", token=tk)[1])
    print(len(out), "tracks")


def plex_get(path, raw=False):
    req = urllib.request.Request("http://127.0.0.1:32400" + path, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            got = r.read()
            return r.status, (got.decode("utf-8", "replace") if raw else json.loads(got)["MediaContainer"]), dict(r.headers)
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")[:300], {}


def plex(label, section):
    listed = plex_get(f"/library/sections/{section}/all?type=10")[1].get("Metadata", [])
    out = {}
    for t in listed:
        plain = plex_get(f"/library/metadata/{t['ratingKey']}")[1]
        extra = plex_get(f"/library/metadata/{t['ratingKey']}?includeExternalMedia=1&includeLyrics=1&checkFiles=1")[1]
        md = plain["Metadata"][0]
        streams = [s for m in md.get("Media", []) for p in m.get("Part", []) for s in p.get("Stream", []) if s.get("streamType") == 4]
        streams_extra = [s for m in extra["Metadata"][0].get("Media", []) for p in m.get("Part", []) for s in p.get("Stream", []) if s.get("streamType") == 4]
        fetched = {}
        for s in streams + streams_extra:
            if s.get("key") and s["key"] not in fetched:
                status, body, headers = plex_get(s["key"], raw=True)
                fetched[s["key"]] = {"status": status, "content_type": headers.get("Content-Type"), "body": body}
        out[t["title"]] = {"ratingKey": t["ratingKey"], "file": md.get("Media", [{}])[0].get("Part", [{}])[0].get("file"),
                           "lyric_streams": streams, "lyric_streams_with_params": streams_extra,
                           "all_stream_types": sorted({s.get("streamType") for m in md.get("Media", []) for p in m.get("Part", []) for s in p.get("Stream", [])}),
                           "fetched": fetched, "metadata": md}
    save(f"{label}-plex", out)
    print(len(out), "tracks")


cmd = sys.argv[1]
{"lyrion": lambda: lyrion(sys.argv[2]), "mai": lambda: mai(sys.argv[2]), "jellyfin": lambda: jellyfin(sys.argv[2]),
 "plex": lambda: plex(sys.argv[2], sys.argv[3])}[cmd]()
