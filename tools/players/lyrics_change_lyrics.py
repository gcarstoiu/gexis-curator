# SPDX-License-Identifier: GPL-3.0-or-later
# Lyrics player check: change lyrics after the players' first scan, with new marker words.
# Run with the dev venv: change_lyrics.py <music dir>  -> prints what changed, as JSON
import json, os, sys
from pathlib import Path

from mediafile import MediaFile

music = Path(sys.argv[1]) / "Lou Lyric"
out = {}


def plain(mark, title):
    return f"{mark} {title} line one\n{mark} line two\n{mark} line three"


def lrc(mark, title):
    return (f"[00:01.00]{mark} {title} line one\n[00:05.50]{mark} line two\n"
            f"[00:10.25]{mark} line three\n[00:20.00]{mark} line four")


def embedded(rel, field, value):
    path = music / rel
    before = path.stat().st_mtime
    m = MediaFile(str(path))
    setattr(m, field, value)
    m.save()
    back = MediaFile(str(path))
    got = getattr(back, field)
    out[path.stem[3:]] = {"file": rel, "field": field, "written": got == value, "mtime_changed": path.stat().st_mtime != before}


def sidecar(rel, text):
    path = music / rel
    before = path.stat().st_mtime
    path.write_text(text + "\n", encoding="utf-8")
    out[path.stem[3:] + path.suffix] = {"file": rel, "written": path.read_text(encoding="utf-8") == text + "\n", "mtime_changed": path.stat().st_mtime != before}


embedded("2026 - Lyrics MP3v24/01 MP3v24 a.mp3", "lyrics", plain("AMBERNEW", "MP3v24 a"))
embedded("2026 - Lyrics FLAC/02 FLAC b.flac", "lyrics", lrc("BRASSNEW", "FLAC b"))
embedded("2026 - Lyrics M4A/01 M4A a.m4a", "lyrics", plain("AMBERNEW", "M4A a"))
embedded("2026 - Lyrics MP3v24/03 MP3v24 c.mp3", "synced_lyrics",
         [("CEDARNEW MP3v24 c line one", 1000), ("CEDARNEW line two", 5500), ("CEDARNEW line three", 10250), ("CEDARNEW line four", 20000)])
sidecar("2026 - Lyrics MP3v24/05 MP3v24 f.lrc", lrc("FALCONNEW", "MP3v24 f"))
sidecar("2026 - Lyrics FLAC/05 FLAC g.txt", plain("GARNETNEW", "FLAC g"))
json.dump(out, sys.stdout, indent=1)
