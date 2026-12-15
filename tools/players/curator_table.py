# SPDX-License-Identifier: GPL-3.0-or-later
"""The curator's albums side by side: for each set of players and format, what each player
shows as the track artists and the album artists."""
import json, sys
from pathlib import Path

players = {p: json.loads((Path("results") / f"{p}.json").read_text()) for p in ("lyrion", "jellyfin", "plex")}
sets = ["Lyrion", "Jellyfin", "Plex", "Lyrion and Plex", "Lyrion and Plex, Plex favoured", "Lyrion and Jellyfin"]
formats = ["MP3", "FLAC", "M4A", "Ogg", "Opus", "WavPack", "WMA"]
for s in sets:
    print(f"\n## Written for {s}")
    for fmt in formats:
        cells = []
        for p, d in players.items():
            a = d["albums"].get(f"Curator · {s} · {fmt}")
            if a is None:
                cells.append(f"{p}: MISSING"); continue
            t = a["tracks"][0]
            cells.append(f"{p}: [{' + '.join(t['artists'])}] AA[{' + '.join(a['album_artists'])}]")
        print(f"- {fmt:8} " + " || ".join(cells))
