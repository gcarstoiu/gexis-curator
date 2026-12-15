# SPDX-License-Identifier: GPL-3.0-or-later
"""Puts the players' results side by side: one row per form and format."""
import json, sys
from pathlib import Path

players = [json.loads((Path("results") / f"{p}.json").read_text()) for p in sys.argv[1:]]
print("Players:", ", ".join(p["player"] for p in players))
forms = sorted({name.split(" · ")[0] for p in players for name in p["albums"]})
formats = ["MP3 v2.4", "MP3 v2.3", "FLAC", "M4A", "Ogg"]
fields = sys.argv[0] and ["tracks", "album_artists", "cover", "comp", "type"]
for form in forms:
    print(f"\n## {form}")
    for fmt in formats:
        album = f"{form} · {fmt}"
        cells = []
        for p in players:
            a = p["albums"].get(album)
            if a is None:
                cells.append(f"{p['player'].split()[0]}: MISSING")
                continue
            tracks = sorted(a["tracks"], key=lambda t: t["title"])
            shown = " / ".join(" + ".join(t["artists"]) for t in tracks)
            extra = []
            if form == "Covers":
                extra.append(f"cover {a['cover']}")
            if form in ("Compilation", "Live EP"):
                extra.append(f"type {a['type']}")
            cells.append(f"{p['player'].split()[0]}: [{shown}] album artists [{' + '.join(a['album_artists'])}]" + (" " + ", ".join(extra) if extra else ""))
        print(f"- {fmt}: " + " || ".join(cells))
