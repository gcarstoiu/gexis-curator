# SPDX-License-Identifier: GPL-3.0-or-later
# Player check for old tags (Finding 014): one made-up album per tag the curator offers to clear,
# each tag alone with a value of its own; control albums with the tags mediafile reads; albums
# with an old tag and the tag mediafile reads for the same thing; blank albums.
# Usage, with this repository's src on PYTHONPATH: oldtags_make_files.py <tones> <music>
# Writes manifest.json beside the music folder: each album's tag, value, token, and what the file
# carries and what the curator lists as old tags, read back before any player sees it.
import json
import shutil
import sys
from pathlib import Path

from mediafile import MediaFile
from mutagen import id3
from mutagen.flac import FLAC

from gexis_curator.tags import old_tags

TONES, MUSIC = Path(sys.argv[1]), Path(sys.argv[2])
ARTIST = "Tag Checker"

# Tags the curator lists as old, from George's list and the taggers' documented mappings.
# kind: how the value is made, so each album's value can be found in what the players return.
VORBIS = [
    ("YEAR", "year"), ("ORIGINALYEAR", "year"), ("ORGANIZATION", "text"), ("CATALOG", "text"),
    ("ENCODED BY", "text"), ("RELEASE TYPE", "type"), ("RETAIL DATE", "date"),
    ("ALBUMSORT", "sort"), ("TITLESORT", "sort"), ("CONDUCTOR", "person"), ("PRODUCER", "person"),
    ("ENGINEER", "person"), ("MIXER", "person"), ("DJMIXER", "person"), ("WRITER", "person"),
    ("DIRECTOR", "person"), ("PERFORMER", "person"), ("KEY", "key"), ("WORK", "text"),
    ("MOVEMENTNAME", "text"), ("MOVEMENT", "number"), ("MOVEMENTTOTAL", "number"),
    ("SHOWMOVEMENT", "flag"), ("LICENSE", "text"), ("WEBSITE", "url"), ("ENCODERSETTINGS", "text"),
    ("ORIGINALFILENAME", "text"), ("MUSICBRAINZ_DISCID", "text"), ("MUSICBRAINZ_COMPOSERID", "id"),
    ("MUSICBRAINZ_ORIGINALALBUMID", "id"), ("MUSICBRAINZ_ORIGINALARTISTID", "id"),
    ("REPLAYGAIN_REFERENCE_LOUDNESS", "gain"), ("REPLAYGAIN_TRACK_RANGE", "gain"),
    ("REPLAYGAIN_ALBUM_RANGE", "gain"), ("MUSICIP_PUID", "id"),
    ("ORIGYEAR", "year"), ("RELEASETIME", "date"), ("TAGGINGTIME", "date"), ("ENCODINGTIME", "date"),
    ("CONTENTGROUP", "text"), ("INVOLVEDPEOPLE", "person"), ("MIXARTIST", "person"),
    ("MUSICIANCREDITS", "person"), ("SETSUBTITLE", "text"), ("UNSYNCEDLYRICS", "text"),
    ("ORIGALBUM", "text"), ("ORIGARTIST", "person"), ("ORIGLYRICIST", "person"),
    ("MEDIATYPE", "text"), ("WWW", "url"), ("WWWARTIST", "url"),
]
TXXX = [
    ("YEAR", "year"), ("ORIGINALYEAR", "year"), ("ORGANIZATION", "text"), ("CATALOG", "text"),
    ("ENCODED BY", "text"), ("RELEASE TYPE", "type"), ("RETAIL DATE", "date"),
    ("RELEASETYPE", "type"), ("ENCODEDBY", "text"), ("ORIGINALDATE", "date"), ("DATE", "date"),
    ("COMPOSERSORT", "sort"), ("DIRECTOR", "person"), ("LICENSE", "text"), ("Writer", "person"),
    ("WORK", "text"), ("SHOWMOVEMENT", "flag"), ("MusicBrainz Disc Id", "text"),
    ("MusicBrainz Composer Id", "id"), ("MusicBrainz Original Album Id", "id"),
    ("MusicBrainz Original Artist Id", "id"), ("REPLAYGAIN_REFERENCE_LOUDNESS", "gain"),
    ("REPLAYGAIN_TRACK_RANGE", "gain"), ("REPLAYGAIN_ALBUM_RANGE", "gain"), ("MusicIP PUID", "id"),
]
# Standard ID3 frames the taggers write that mediafile doesn't read, in ID3v2.4 only.
FRAMES = [
    ("TSOA", "sort"), ("TSOT", "sort"), ("TPE3", "person"), ("TMCL", "person"), ("TSSE", "text"),
    ("TOAL", "text"), ("TOPE", "person"), ("TOFN", "text"), ("TOLY", "person"), ("TDRL", "date"),
    ("TDEN", "date"), ("TDTG", "date"), ("GRP1", "text"), ("MVNM", "text"), ("MVIN", "number"),
    ("WOAR", "url"), ("WCOP", "url"), ("POPM", "rating"), ("COMM:iTunNORM", "gain"),
]
# An old tag beside the tag mediafile reads for the same thing: which one each player shows.
BOTH_VORBIS = [
    ("YEAR", "DATE", "year"), ("ORIGINALYEAR", "ORIGINALDATE", "year"),
    ("RETAIL DATE", "DATE", "date"), ("ORGANIZATION", "LABEL", "text"),
    ("CATALOG", "CATALOGNUMBER", "text"), ("RELEASE TYPE", "RELEASETYPE", "type"),
    ("ENCODED BY", "ENCODEDBY", "text"),
]
BOTH_ID3 = [
    ("TXXX:YEAR", "TDRC", "year"), ("TXXX:ORIGINALYEAR", "TDOR", "year"),
    ("TXXX:RETAIL DATE", "TDRC", "date"), ("TXXX:ORGANIZATION", "TPUB", "text"),
    ("TXXX:CATALOG", "TXXX:CATALOGNUMBER", "text"),
    ("TXXX:RELEASE TYPE", "TXXX:MusicBrainz Album Type", "type"), ("TXXX:ENCODED BY", "TENC", "text"),
]

# Round 2 (argument "tagged"): format, old tag, kind, and a field the curator writes beside it.
TAGGED = len(sys.argv) > 3 and sys.argv[3] == "tagged"
# Only these old tags, comma-separated (round 3: RELEASETIME, which only Plex showed).
ONLY = set(sys.argv[4].split(",")) if len(sys.argv) > 4 else None
TAGGED_LIST = [
    ("FLAC", "ORIGINALYEAR", "year", None), ("FLAC", "ORGANIZATION", "text", None),
    ("FLAC", "CATALOG", "text", None), ("FLAC", "ENCODED BY", "text", None),
    ("FLAC", "RELEASE TYPE", "type", None), ("FLAC", "RETAIL DATE", "date", None),
    ("FLAC", "UNSYNCEDLYRICS", "text", "lyrics"), ("FLAC", "SETSUBTITLE", "text", "disctitle"),
    ("FLAC", "RELEASETIME", "date", None),
    ("MP3 v2.4", "TXXX:YEAR", "year", None), ("MP3 v2.4", "TXXX:ORIGINALYEAR", "year", None),
    ("MP3 v2.4", "TXXX:ORGANIZATION", "text", None), ("MP3 v2.4", "TXXX:CATALOG", "text", None),
    ("MP3 v2.4", "TXXX:ENCODED BY", "text", None), ("MP3 v2.4", "TXXX:RELEASE TYPE", "type", None),
    ("MP3 v2.4", "TXXX:RETAIL DATE", "date", None), ("MP3 v2.4", "TXXX:RELEASETYPE", "type", None),
    ("MP3 v2.4", "TXXX:ORIGINALDATE", "date", None), ("MP3 v2.4", "TXXX:DATE", "date", None),
    ("MP3 v2.4", "TDRL", "date", None), ("MP3 v2.4", "TDEN", "date", None),
    ("MP3 v2.4", "GRP1", "text", "grouping"), ("MP3 v2.4", "COMM:iTunNORM", "gain", None),
]

albums: list[dict] = []
year = [1950]


def value(kind: str, token: str) -> tuple[str, str]:
    """The tag's value and what to look for in the players' answers."""
    if kind in ("year", "date"):
        year[0] += 1
        y = str(year[0])
        return (y if kind == "year" else f"{y}-03-04"), y
    if kind == "type":
        return "ep", "ep"
    if kind == "key":
        return "G#m", "G#m"
    if kind == "number":
        return "47", "47"
    if kind == "flag":
        return "1", "1"
    if kind == "sort":
        return f"Aaaa {token}", token
    if kind == "person":
        return f"{token} Person", token
    if kind == "url":
        return f"https://example.invalid/{token.lower()}", token
    if kind == "id":
        n = int(token[3:])
        return f"0ff1ce00-0000-4000-8000-000000000{n:03d}", f"000000000{n:03d}"
    if kind == "gain":
        n = int(token[3:])
        return f"{n}.{n:03d} dB", f"{n}.{n:03d}"
    return f"{token} Text", token


def copy(fmt: str, n: int) -> Path:
    folder = MUSIC / f"Old Tag {n:03d} · {fmt}"
    folder.mkdir(parents=True, exist_ok=True)
    ext = "flac" if fmt == "FLAC" else "mp3"
    path = folder / f"01 Track {n:03d}.{ext}"
    shutil.copyfile(TONES / f"tone.{ext}", path)
    return path


def flac(path: Path, n: int, extra: dict[str, str]) -> None:
    f = FLAC(path)
    f.delete()
    f = FLAC(path)
    f.add_tags() if f.tags is None else None
    base = {"TITLE": f"Track {n:03d}", "ARTIST": ARTIST, "ALBUMARTIST": ARTIST,
            "ALBUM": f"Old Tag {n:03d}", "TRACKNUMBER": "1"}
    for k, v in {**base, **extra}.items():
        f[k] = [v]
    f.save()


def frame(key: str, v: str) -> id3.Frame:
    if key.startswith("TXXX:"):
        return id3.TXXX(encoding=3, desc=key[5:], text=[v])
    if key in ("WOAR", "WCOP"):
        return getattr(id3, key)(url=v)
    if key == "POPM":
        return id3.POPM(email="check@example.invalid", rating=196, count=0)
    if key == "TMCL":
        return id3.TMCL(encoding=3, people=[["Violin", v]])
    if key == "COMM:iTunNORM":
        # iTunes' Sound Check: ten hex numbers; these say about 6 dB quieter.
        sound_check = " 00000FA0 00000FA0 00002A2B 00002A2B 00000000 00000000 00007FFF 00007FFF 00000000 00000000"
        return id3.COMM(encoding=3, lang="eng", desc="iTunNORM", text=[sound_check])
    return getattr(id3, key)(encoding=3, text=[v])


def mp3(path: Path, n: int, version: int, extra: dict[str, str]) -> None:
    id3.ID3(path).delete() if _has_id3(path) else None
    tags = id3.ID3()
    tags.add(id3.TIT2(encoding=3, text=[f"Track {n:03d}"]))
    tags.add(id3.TPE1(encoding=3, text=[ARTIST]))
    tags.add(id3.TPE2(encoding=3, text=[ARTIST]))
    tags.add(id3.TALB(encoding=3, text=[f"Old Tag {n:03d}"]))
    tags.add(id3.TRCK(encoding=3, text=["1"]))
    for k, v in extra.items():
        tags.add(frame(k, v))
    tags.save(path, v2_version=version)


def _has_id3(path: Path) -> bool:
    try:
        id3.ID3(path)
    except id3.ID3NoHeaderError:
        return False
    return True


def readback(path: Path) -> dict:
    if path.suffix == ".flac":
        raw = {k.upper(): v for k, v in FLAC(path).tags}
        version = None
    else:
        tags = id3.ID3(path, translate=False)
        raw = {k: str(getattr(fr, "text", None) or getattr(fr, "url", None) or getattr(fr, "people", None)
                      or getattr(fr, "rating", "")) for k, fr in tags.items()}
        version = f"2.{tags.version[1]}"
    return {"raw": raw, "id3": version, "old": old_tags(MediaFile(path))}


def add(fmt: str, n: int, path: Path, entry: dict) -> None:
    albums.append({"n": n, "album": f"Old Tag {n:03d}", "title": f"Track {n:03d}", "format": fmt,
                   "folder": path.parent.name, **entry, **readback(path)})


n = 0
FORMATS = (("FLAC", None), ("MP3 v2.4", 4), ("MP3 v2.3", 3))
for fmt, version in FORMATS:  # blanks: the base tags only
    n += 1
    path = copy(fmt, n)
    flac(path, n, {}) if version is None else mp3(path, n, version, {})
    add(fmt, n, path, {"role": "blank"})
for fmt, version in FORMATS:  # controls: the tags mediafile reads, written with mediafile
    n += 1
    path = copy(fmt, n)
    flac(path, n, {}) if version is None else mp3(path, n, version, {})
    year[0] += 2
    m = MediaFile(path, id3v23=version == 3)
    m.year, m.month, m.day = year[0] - 1, 3, 4
    m.original_year = year[0]
    m.label, m.catalognum = f"Ctl{n:03d} Label", f"Ctl{n:03d} Cat"
    m.albumtype, m.encoder = "ep", f"Ctl{n:03d} Encoder"
    m.save()
    add(fmt, n, path, {"role": "control", "values": {"date": f"{year[0] - 1}-03-04", "original": str(year[0]),
                                                      "label": f"Ctl{n:03d} Label", "catalog": f"Ctl{n:03d} Cat",
                                                      "type": "ep", "encoder": f"Ctl{n:03d} Encoder"}})
if TAGGED:
    # Round 2: albums as the curator writes them (every tag a match gives, with mediafile),
    # each with one old tag a player showed in round 1 or on George's list.
    for fmt, key, kind, beside in [t for t in TAGGED_LIST if ONLY is None or t[1] in ONLY]:
        n += 1
        path = copy(fmt, n)
        flac(path, n, {}) if fmt == "FLAC" else mp3(path, n, 4, {})
        year[0] += 2
        rd = f"Rdv{n:03d}"
        m = MediaFile(path)
        m.year, m.month, m.day = year[0] - 1, 3, 4
        m.original_year = year[0]
        m.label, m.catalognum, m.albumtype, m.encoder = f"{rd} Label", f"{rd} Cat", "album", f"{rd} Encoder"
        if beside:
            setattr(m, beside, f"{rd} {beside}")
        m.save()
        reads = [str(year[0] - 1), str(year[0]), rd, "album"]
        v, find = value(kind, f"Otv{n:03d}")
        if fmt == "FLAC":
            f = FLAC(path)
            f[key] = [v]
            f.save()
        else:
            tags = id3.ID3(path)
            tags.add(frame(key, v))
            if key == "COMM:iTunNORM":  # ReplayGain from another tool beside it
                tags.add(id3.TXXX(encoding=3, desc="REPLAYGAIN_TRACK_GAIN", text=["-2.50 dB"]))
                tags.add(id3.TXXX(encoding=3, desc="REPLAYGAIN_TRACK_PEAK", text=["0.500000"]))
                reads.append("-2.5")
            tags.save(path, v2_version=4)
        add(fmt, n, path, {"role": "tagged", "key": key, "kind": kind, "value": v, "find": find,
                           "beside": beside, "read_finds": reads})
    (MUSIC.parent / "manifest.json").write_text(json.dumps(albums, indent=1, ensure_ascii=False))
    print(n, "albums;", sum(1 for a in albums if a["role"] == "tagged" and a["key"] not in "".join(a["old"])),
          "tagged albums whose old tag the curator doesn't list")
    sys.exit()
for key, kind in VORBIS:
    n += 1
    token = f"Otv{n:03d}"
    v, find = value(kind, token)
    path = copy("FLAC", n)
    flac(path, n, {key: v})
    add("FLAC", n, path, {"role": "alone", "key": key, "kind": kind, "value": v, "find": find})
for version in (4, 3):
    for desc, kind in TXXX:
        n += 1
        token = f"Otv{n:03d}"
        v, find = value(kind, token)
        fmt = f"MP3 v2.{version}"
        path = copy(fmt, n)
        mp3(path, n, version, {f"TXXX:{desc}": v})
        add(fmt, n, path, {"role": "alone", "key": f"TXXX:{desc}", "kind": kind, "value": v, "find": find})
for key, kind in FRAMES:
    n += 1
    token = f"Otv{n:03d}"
    v, find = value(kind, token)
    if key == "MVIN":
        v = "47/53"
    path = copy("MP3 v2.4", n)
    mp3(path, n, 4, {key: v})
    add("MP3 v2.4", n, path, {"role": "alone", "key": key, "kind": kind, "value": v, "find": find})
for fmt, pairs in (("FLAC", BOTH_VORBIS), ("MP3 v2.4", BOTH_ID3)):
    for old, read, kind in pairs:
        n += 1
        if kind == "type":
            vo, fo, vr, fr = "ep", "ep", "single", "single"
        else:
            vo, fo = value(kind, f"Otv{n:03d}")
            vr, fr = value(kind, f"Rdv{n:03d}")
        path = copy(fmt, n)
        flac(path, n, {old: vo, read: vr}) if fmt == "FLAC" else mp3(path, n, 4, {old: vo, read: vr})
        add(fmt, n, path, {"role": "both", "key": old, "kind": kind, "value": vo, "find": fo,
                           "read_key": read, "read_value": vr, "read_find": fr})

(MUSIC.parent / "manifest.json").write_text(json.dumps(albums, indent=1, ensure_ascii=False))
print(n, "albums;", sum(1 for a in albums if a["role"] == "alone" and not a["old"]), "candidates the curator doesn't list")
