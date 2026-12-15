# SPDX-License-Identifier: GPL-3.0-or-later
"""For the curator's albums: what each profile predicts each player shows, per tag,
against what the player showed. Counts and any mismatches only."""
import json, sys
from pathlib import Path
from gexis_curator import plugins, profiles

every = {p.id: p.profile for p in plugins.discover(Path("/nonexistent"), plugins.BUILTIN)[0] if p.profile}
SETS = {"Lyrion": (["lyrion"], None), "Jellyfin": (["jellyfin"], None), "Plex": (["plex"], None),
        "Lyrion and Plex": (["lyrion", "plex"], None), "Lyrion and Plex, Plex favoured": (["lyrion", "plex"], "plex"),
        "Lyrion and Jellyfin": (["lyrion", "jellyfin"], None)}
FAMILY = {"MP3": "id3v24", "FLAC": "vorbis", "M4A": "mp4", "Ogg": "vorbis", "Opus": "vorbis", "WavPack": "ape", "WMA": "asf"}
results = {p: json.loads((Path("results") / f"{p}.json").read_text()) for p in ("lyrion", "jellyfin", "plex")}

def seen(names):
    if len(names) == 2 and set(names) == {"Kim Pair", "Lou Pair"}:
        return "apart"
    [one] = names
    if one in ("Kim Pair feat. Lou Pair", "Kim Pair & Lou Pair"):
        return "printed"
    if one == "Kim Pair":
        return "first"
    if "Kim Pair" in one and "Lou Pair" in one:
        return "joined"
    return "other:" + one

match = mismatch = 0
for name, (ids, favour) in SETS.items():
    groups = profiles.resolve([every[i] for i in ids], every)
    forms = profiles.decide(groups, favour, set(FAMILY.values()))
    for fmt, family in FAMILY.items():
        for player, data in results.items():
            album = data["albums"][f"Curator · {name} · {fmt}"]
            observed = {"artist": seen(album["tracks"][0]["artists"]), "albumartist": seen(album["album_artists"])}
            for tag in ("artist", "albumartist"):
                predicted = profiles.shows(every[player], family, forms[tag][family], tag)
                if predicted == observed[tag]:
                    match += 1
                else:
                    mismatch += 1
                    print(f"MISMATCH {name} · {fmt} · {player} · {tag}: predicted {predicted}, shown {observed[tag]}")
print(f"{match} as predicted, {mismatch} not")
