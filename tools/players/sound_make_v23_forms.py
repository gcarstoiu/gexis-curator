# SPDX-License-Identifier: GPL-3.0-or-later
# Follow-up: ID3v2.3 MP3s carrying two genres and two moods three ways. Run with
# PYTHONPATH=main-src/src from this folder: make_v23_forms.py <30-s silence.mp3> <music dir>
#   slash:     TCON "Rock/Indie Rock", TXXX:MOOD "Happy/Party" (what the curator writes now)
#   semicolon: TCON "Rock; Indie Rock", TXXX:MOOD "Happy; Party"
#   null:      TCON and TXXX:MOOD with two values, saved with v23_sep=None
# Base tags, BPM and key with mediafile (id3v23=True); genres and moods with mutagen.
import json, shutil, sys
from pathlib import Path

import mutagen.id3 as id3
from mediafile import MediaFile
from gexis_curator import several

src, music = Path(sys.argv[1]), Path(sys.argv[2])
ARTIST = "Sam Tempo"
FORMS = {
    "slash": (["Rock/Indie Rock"], ["Happy/Party"], "/"),
    "semicolon": (["Rock; Indie Rock"], ["Happy; Party"], "/"),
    "null": (["Rock", "Indie Rock"], ["Happy", "Party"], None),
}


def frame_bytes(path, frame_id, desc=None):
    """The raw bytes of a v2.3 frame's body, found by walking the tag's frames."""
    data = path.read_bytes()
    assert data[:3] == b"ID3"
    size = sum(b << (7 * (3 - i)) for i, b in enumerate(data[6:10]))
    pos, end = 10, 10 + size
    while pos + 10 <= end and data[pos:pos + 4] != b"\x00\x00\x00\x00":
        fid = data[pos:pos + 4].decode("latin-1")
        fsize = int.from_bytes(data[pos + 4:pos + 8], "big")  # v2.3: plain 32-bit size
        body = data[pos + 10:pos + 10 + fsize]
        if fid == frame_id and (desc is None or desc.encode("utf-16-le") in body or desc.encode() in body):
            return {"version": f"2.{data[3]}.{data[4]}", "encoding": body[0], "hex": body.hex(" "),
                    "decoded": body[1:].decode("utf-16" if body[0] == 1 else "latin-1")}
        pos += 10 + fsize
    return None


out = {}
for form, (genres, moods, sep) in FORMS.items():
    album = f"V23 {form}"
    folder = music / ARTIST / f"2026 - {album}"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"01 {album}.mp3"
    shutil.copyfile(src, dest)
    media = MediaFile(str(dest), id3v23=True)
    media.title, media.artist, media.albumartist, media.album = album, ARTIST, ARTIST, album
    media.track, media.tracktotal, media.year, media.bpm, media.initial_key = 1, 1, 2026, 122, "Am"
    media.save()
    tags = id3.ID3(str(dest))
    tags.setall("TCON", [id3.TCON(encoding=3, text=genres)])
    tags.delall("TXXX:MOOD")
    tags.setall("TXXX:MOOD", [id3.TXXX(encoding=1, desc="MOOD", text=moods)])
    tags.save(str(dest), v2_version=3, v23_sep=sep)
    back = id3.ID3(str(dest))
    out[album] = {
        "file": str(dest.relative_to(music)),
        "mutagen_version": list(back.version),
        "mutagen_TCON": list(back["TCON"].text),
        "mutagen_TXXX:MOOD": list(back["TXXX:MOOD"].text),
        "several.read": several.read(dest),
        "mediafile": {"bpm": MediaFile(str(dest)).bpm, "initial_key": MediaFile(str(dest)).initial_key,
                      "genres": MediaFile(str(dest)).genres},
        "TCON_bytes": frame_bytes(dest, "TCON"),
        "TXXX_MOOD_bytes": frame_bytes(dest, "TXXX", "MOOD"),
    }
json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
