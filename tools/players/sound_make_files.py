# SPDX-License-Identifier: GPL-3.0-or-later
# Player check for ph-sound-analysis criterion 4: albums of silence tagged by the curator's
# own code (main, exported to main-src). Run with PYTHONPATH=main-src/src from this folder:
#   make_files.py <fixtures dir> <long-src dir> <music dir>
# Base tags (album, artist, title, track, genre "Rock") with mediafile; then what the sound
# analysis would add, from analysis.wanted(), written by applying._edit() as apply does.
import json, shutil, sys
from pathlib import Path

import mutagen
from mediafile import MediaFile
from gexis_curator import analysis, applying, several

fixtures, longsrc, music = (Path(a) for a in sys.argv[1:4])
ARTIST = "Sam Tempo"
FORMATS = [  # (label, source name, extension, v23)
    ("FLAC", "silence.flac", "flac", False),
    ("MP3 v24", "silence.mp3", "mp3", False),
    ("MP3 v23", "silence.mp3", "mp3", True),
    ("M4A", "silence.m4a", "m4a", False),
    ("Ogg", "silence.ogg", "ogg", False),
]
# What an analysis would find: tempo and key sure in every profile, two moods, one style.
FOUND = {
    "bpm": 122.4,
    "bpm_confidence": 3.9,
    "keys": {p: ["A", "minor", 0.9] for p in analysis.PROFILES},
    "moods": {"mood_happy": 0.9, "mood_party": 0.85},
}
STYLES = ["Indie Rock"]

out = {}
for length, src in (("Short", fixtures), ("Long", longsrc)):
    for label, name, ext, v23 in FORMATS:
        album = f"{length} {label}"
        folder = music / ARTIST / f"2026 - {album}"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"01 {album}.{ext}"
        shutil.copyfile(src / name, dest)
        media = MediaFile(str(dest), id3v23=v23)
        media.title, media.artist, media.albumartist, media.album = album, ARTIST, ARTIST, album
        media.track, media.tracktotal, media.year, media.genre = 1, 1, 2026, "Rock"
        media.save()
        want = analysis.wanted(dest, FOUND, STYLES, "sure", v23)
        applying._edit([{"field": k, "to": v} for k, v in want.items()], None, v23)(dest)
        back = MediaFile(str(dest))
        raw = mutagen.File(str(dest))
        tags = raw.tags
        if hasattr(tags, "version"):
            dump = {"id3_version": list(tags.version), "frames": {k: [str(x) for x in getattr(f, "text", [f])] for k, f in tags.items()}}
        else:
            dump = {k: [bytes(x).decode() if isinstance(x, (bytes, bytearray)) or type(x).__name__ == "MP4FreeForm" else str(x) for x in v] if isinstance(v, list) else str(v) for k, v in tags.items()}
        out[album] = {
            "file": str(dest.relative_to(music)),
            "wanted": want,
            "several.read": several.read(dest),
            "mediafile": {"bpm": back.bpm, "initial_key": back.initial_key, "genre": back.genre, "genres": back.genres,
                          "title": back.title, "artist": back.artist, "album": back.album, "track": back.track},
            "length_s": round(raw.info.length, 2),
            "raw_tags": dump,
        }
json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
