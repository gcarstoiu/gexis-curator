# SPDX-License-Identifier: GPL-3.0-or-later
# Usage: changed_summary.py <jellyfin raw json>: the six changed tracks in /music, old or new marker
import json, re, sys
d = json.load(open(sys.argv[1]))
for t in ("MP3v24 a", "FLAC b", "M4A a", "MP3v24 c", "MP3v24 f", "FLAC g"):
    v = [v for k, v in d.items() if k.split(" @ ")[0] == t and v["path"].startswith("/music/")][0]
    ly = v["lyrics"] if isinstance(v["lyrics"], dict) else {}
    text = " ".join(l.get("Text", "") for l in ly.get("Lyrics", []))
    marks = sorted(set(re.findall(r"\b[A-Z]{4,}\b", text)) - {"FLAC"})
    print(f"{t:10} marks={marks} timed={any(l.get('Start') is not None for l in ly.get('Lyrics', []))} stream={[s.get('Path','').split('/')[-1] for s in v['lyric_streams']]}")
