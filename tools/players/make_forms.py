# SPDX-License-Identifier: GPL-3.0-or-later
"""Mock albums that tag the same things in different forms, to see what each player shows.
Made-up names only. Each form is written as one album per format, two 30-second tones each.
Round 1: MP3 (ID3v2.4), FLAC, M4A, Ogg Vorbis, MP3 (ID3v2.3). Round 2: Opus, WavPack, WMA,
AIFF, WAV, ALAC. Round 3, the two several-artist forms only: Monkey's Audio, Musepack and DSF,
from the curator's 1-second fixtures (copied in as tone.ape, tone.mpc, tone.dsf).
Usage: make_forms.py <folder of tone.* files> <output folder> [1|2|3]."""

import shutil
import subprocess
import sys
from pathlib import Path

import mutagen
import mutagen.id3 as id3
from mediafile import Image, ImageType, MediaFile

SILENCE, OUT = Path(sys.argv[1]), Path(sys.argv[2])
ROUND = sys.argv[3] if len(sys.argv) > 3 else "1"
# (source tone, extension, label, ID3 version where the format carries ID3)
FORMATS = {
    "1": (
        ("tone.mp3", "mp3", "MP3 v2.4", 4),
        ("tone.flac", "flac", "FLAC", None),
        ("tone.m4a", "m4a", "M4A", None),
        ("tone.ogg", "ogg", "Ogg", None),
        ("tone.mp3", "mp3", "MP3 v2.3", 3),
    ),
    "2": (
        ("tone.opus", "opus", "Opus", None),
        ("tone.wv", "wv", "WavPack", None),
        ("tone.wma", "wma", "WMA", None),
        ("tone.aiff", "aiff", "AIFF", 4),
        ("tone.wav", "wav", "WAV", 4),
        ("tone-alac.m4a", "m4a", "ALAC", None),
    ),
    # 1-second fixtures: ffmpeg can't encode these three
    "3": (
        ("tone.ape", "ape", "Monkeys Audio", None),
        ("tone.mpc", "mpc", "Musepack", None),
        ("tone.dsf", "dsf", "DSF", 4),
    ),
}[ROUND]
TRACKS = 2


def jpeg(colour: str) -> bytes:
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c={colour}:s=600x600",
         "-frames:v", "1", "-f", "image2", "-c:v", "mjpeg", "-"],
        check=True, capture_output=True,
    )
    return done.stdout


RED, BLUE = jpeg("red"), jpeg("blue")

# album folder -> how its tags are written
ALBUMS = {
    "Values": {"artist": ["Ann Values", "Bob Values"], "albumartist": "Ann Values"},
    "Printed": {
        "artist": "Ann Printed feat. Bob Printed",
        "artists": ["Ann Printed", "Bob Printed"],
        "albumartist": "Ann Printed",
    },
    "Printed only": {"artist": "Ann Plain feat. Bob Plain", "albumartist": "Ann Plain"},
    "Semicolon": {"artist": "Ann Semi; Bob Semi", "albumartist": "Ann Semi"},
    "Duo values": {
        "artist": ["Cat Duo", "Dan Duo"],
        "albumartist": ["Cat Duo", "Dan Duo"],
    },
    "Duo printed": {
        "artist": "Eve Pair & Fay Pair",
        "artists": ["Eve Pair", "Fay Pair"],
        "albumartist": "Eve Pair & Fay Pair",
        "albumartists": ["Eve Pair", "Fay Pair"],
    },
    "Compilation": {
        "artist": None,  # per track: Gus Comp, Hal Comp in turn
        "albumartist": "Various Artists",
        "comp": True,
        "albumtypes": ["album", "compilation"],
    },
    "Covers": {"artist": "Ivy Cover", "albumartist": "Ivy Cover", "embedded": RED, "folder": BLUE},
    "Live EP": {"artist": "Jay Type", "albumartist": "Jay Type", "albumtypes": ["ep", "live"]},
}


def several(path: Path, kind: str, field: str, values: list[str], v2: int | None) -> None:
    """Writes values as several values of the format's usual tag for the field."""
    if kind == "mp3":
        tags = id3.ID3(str(path))
        frame = {"artist": id3.TPE1, "albumartist": id3.TPE2}[field]
        tags.setall(frame.__name__, [frame(encoding=3, text=values)])
        tags.save(str(path), v2_version=v2 or 4)
        return
    media = mutagen.File(str(path))
    if kind in ("aiff", "wav", "dsf"):
        frame = {"artist": id3.TPE1, "albumartist": id3.TPE2}[field]
        media.tags.setall(frame.__name__, [frame(encoding=3, text=values)])
        media.save(v2_version=v2 or 4)
        return
    key = {
        ("m4a", "artist"): "\xa9ART",
        ("m4a", "albumartist"): "aART",
        ("wv", "artist"): "Artist",
        ("wv", "albumartist"): "Album Artist",
        ("ape", "artist"): "Artist",
        ("ape", "albumartist"): "Album Artist",
        ("mpc", "artist"): "Artist",
        ("mpc", "albumartist"): "Album Artist",
        ("wma", "artist"): "Author",
        ("wma", "albumartist"): "WM/AlbumArtist",
    }.get((kind, field), {"artist": "artist", "albumartist": "albumartist"}[field])
    media[key] = values
    media.save()


ONLY = ("Values", "Duo values") if ROUND == "3" else tuple(ALBUMS)
for name, form in ALBUMS.items():
    if name not in ONLY:
        continue
    for source, kind, label, v2 in FORMATS:
        album = f"{name} · {label}"
        where = OUT / album
        where.mkdir(parents=True)
        for number in range(1, TRACKS + 1):
            path = where / f"{number:02d} Track {number}.{kind}"
            shutil.copyfile(SILENCE / source, path)
            media = MediaFile(str(path), id3v23=(v2 == 3))
            media.title = f"{album} · {number}"
            media.album = album
            media.track, media.tracktotal = number, TRACKS
            media.year = 2020
            artist = form["artist"]
            if artist is None:
                artist = ("Gus Comp", "Hal Comp")[number % 2]
            if isinstance(artist, str):
                media.artist = artist
            if isinstance(form["albumartist"], str):
                media.albumartist = form["albumartist"]
            if "artists" in form:
                media.artists = form["artists"]
            if "albumartists" in form:
                media.albumartists = form["albumartists"]
            if form.get("comp"):
                media.comp = True
            if "albumtypes" in form:
                media.albumtypes = form["albumtypes"]
            if "embedded" in form:
                media.images = [Image(form["embedded"], type=ImageType.front)]
            media.save()
            if isinstance(artist, list):
                several(path, kind, "artist", artist, v2)
            if isinstance(form["albumartist"], list):
                several(path, kind, "albumartist", form["albumartist"], v2)
        if "folder" in form:
            (where / "cover.jpg").write_bytes(form["folder"])

print(sum(1 for _ in OUT.rglob("*.*")), "files in", len(ALBUMS), "albums")
