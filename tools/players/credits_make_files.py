# SPDX-License-Identifier: GPL-3.0-or-later
# Player check for the MusicBrainz credits (Finding 015): made-up albums in FLAC, MP3 ID3v2.4
# and ID3v2.3, each with one or a few of the tags decision 0067 writes, with a value of its own.
# mediafile fields are written with mediafile, as the curator writes them; the rest in the forms
# Picard writes (tag mapping appendix and its source), plus forms Lyrion's code reads.
# Usage, with this repository's src on PYTHONPATH: credits_make_files.py <tones> <music>
# Writes manifest.json beside the music folder: each album's checks and what the file carries.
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
FORMATS = (("FLAC", None), ("MP3 v2.4", 4), ("MP3 v2.3", 3))
albums: list[dict] = []
year = [1950]


def next_year() -> int:
    year[0] += 1
    return year[0]


def copy(fmt: str, n: int, tracks: int = 1) -> list[Path]:
    folder = MUSIC / f"Credit Check {n:03d} · {fmt}"
    folder.mkdir(parents=True, exist_ok=True)
    ext = "flac" if fmt == "FLAC" else "mp3"
    paths = []
    for i in range(1, tracks + 1):
        path = folder / f"{i:02d} Track {n:03d}.{i}.{ext}"
        shutil.copyfile(TONES / f"tone.{ext}", path)
        paths.append(path)
    return paths


def title(n: int, i: int, tracks: int) -> str:
    return f"Track {n:03d}" if tracks == 1 else f"Track {n:03d}.{i}"


def base(path: Path, version: int | None, n: int, i: int, tracks: int) -> None:
    """Title, artist, album artist, album and track number, nothing else."""
    if version is None:
        f = FLAC(path)
        f.delete()
        f = FLAC(path)
        f.add_tags() if f.tags is None else None
        for k, v in {"TITLE": title(n, i, tracks), "ARTIST": ARTIST, "ALBUMARTIST": ARTIST,
                     "ALBUM": f"Credit Check {n:03d}", "TRACKNUMBER": str(i)}.items():
            f[k] = [v]
        f.save()
        return
    try:
        id3.ID3(path).delete()
    except id3.ID3NoHeaderError:
        pass
    tags = id3.ID3()
    tags.add(id3.TIT2(encoding=3, text=[title(n, i, tracks)]))
    tags.add(id3.TPE1(encoding=3, text=[ARTIST]))
    tags.add(id3.TPE2(encoding=3, text=[ARTIST]))
    tags.add(id3.TALB(encoding=3, text=[f"Credit Check {n:03d}"]))
    tags.add(id3.TRCK(encoding=3, text=[str(i)]))
    tags.save(path, v2_version=version)


def with_mediafile(path: Path, version: int | None, fields: dict) -> None:
    m = MediaFile(str(path), id3v23=version == 3)
    for k, v in fields.items():
        setattr(m, k, v)
    m.save()


def frame(key: str, value):
    """An ID3 frame as Picard writes it. People frames take [[role, name], …]."""
    if key.startswith("TXXX:"):
        return id3.TXXX(encoding=3, desc=key[5:], text=[value])
    if key in ("TMCL", "TIPL"):
        return getattr(id3, key)(encoding=3, people=value)
    return getattr(id3, key)(encoding=3, text=[value])


def raw(path: Path, version: int | None, items: list[tuple[str, object]]) -> None:
    """Vorbis comments, or ID3 frames saved as ID3v2.4 or ID3v2.3."""
    if version is None:
        f = FLAC(path)
        for k, v in items:
            f[k] = (f.get(k) or []) + [v]
        f.save()
        return
    tags = id3.ID3(path)
    later = []
    for k, v in items:
        if k in ("TMCL", "TIPL") and k in tags:
            tags[k].people.extend(v)
        elif version == 3 and k == "TSST":
            later.append(frame(k, v))  # Picard keeps TSST in ID3v2.3; mutagen's update drops it
        else:
            tags.add(frame(k, v))
    if version == 3:
        tags.update_to_v23()  # TMCL and TIPL become one IPLS, as Picard saves them
        for f in later:
            tags.add(f)
        tags.save(path, v2_version=3)
    else:
        tags.save(path, v2_version=4)


def readback(path: Path) -> dict:
    """What the file carries, read back before any player sees it."""
    if path.suffix == ".flac":
        out: dict = {}
        for k, v in FLAC(path).tags:
            out.setdefault(k.upper(), []).append(v)
        version = None
    else:
        tags = id3.ID3(path, translate=False)
        out = {}
        for k, fr in tags.items():
            if hasattr(fr, "people"):
                out[k] = [list(p) for p in fr.people]
            elif hasattr(fr, "text"):
                out[k] = [str(t) for t in fr.text]
            else:
                out[k] = str(getattr(fr, "url", ""))
        version = f"2.{tags.version[1]}"
    m = MediaFile(str(path))
    fields = ("composer", "composer_sort", "lyricist", "arranger", "disctitle", "isrc", "catalognum",
              "barcode", "asin", "albumstatus", "media", "script", "language", "albumdisambig", "date",
              "original_date", "genre", "grouping", "mb_workid")
    read = {f: str(getattr(m, f)) for f in fields if getattr(m, f) not in (None, "", [])}
    return {"raw": out, "id3": version, "mediafile": read, "old": old_tags(m)}


def album(fmt: str, version: int | None, group: str, label: str, checks: list[dict],
          mediafile_fields: dict | None = None, raw_items: list | None = None, tracks: int = 1,
          per_track=None) -> None:
    n = len(albums) + 1
    paths = copy(fmt, n, tracks)
    for i, path in enumerate(paths, 1):
        base(path, version, n, i, tracks)
        mf = dict(mediafile_fields or {})
        items = list(raw_items or [])
        if per_track:
            more_mf, more_raw = per_track(i)
            mf.update(more_mf)
            items += more_raw
        if mf:
            with_mediafile(path, version, mf)
        if items:
            raw(path, version, items)
    albums.append({"n": n, "album": f"Credit Check {n:03d}", "format": fmt, "group": group, "label": label,
                   "titles": [title(n, i, tracks) for i in range(1, tracks + 1)],
                   "folder": paths[0].parent.name, "checks": checks,
                   "files": [readback(p) for p in paths]})


def tok() -> str:
    return f"Crd{len(albums) + 1:03d}"


def check(tag: str, written: str, kind: str, value, find: str) -> dict:
    return {"tag": tag, "written": written, "kind": kind, "value": value, "find": find}


# Blank albums: the base tags only.
for fmt, v in FORMATS:
    album(fmt, v, "blank", "blank", [])

# 1. Fields mediafile has, written with mediafile; the key it used is read back per file.
for fmt, v in FORMATS:
    for field, kind in (("composer", "person"), ("lyricist", "person"), ("arranger", "person"),
                        ("disctitle", "text"), ("catalognum", "text"), ("albumdisambig", "text")):
        t = tok()
        value = f"{t} Person" if kind == "person" else f"{t} Text"
        album(fmt, v, "mediafile", field, [check(field, "mediafile", kind, value, t)], {field: value})
    t = tok()
    album(fmt, v, "mediafile", "composer_sort",
          [check("composer", "mediafile", "person", f"{t} Person", t),
           check("composer_sort", "mediafile", "sort", f"Aaaa Srt{t[3:]}", f"Srt{t[3:]}")],
          {"composer": f"{t} Person", "composer_sort": f"Aaaa Srt{t[3:]}"})
    n = len(albums) + 1
    for field, value in (("isrc", f"ZZCRD26{n:05d}"), ("barcode", f"99900000{n + 1:05d}"),
                         ("asin", f"B0CRD{n + 2:05d}")):
        album(fmt, v, "mediafile", field, [check(field, "mediafile", "code", value, value)], {field: value})
    for field, value in (("albumstatus", "Promotion"), ("media", "Cassette"), ("script", "Cyrl"),
                         ("language", "fra")):
        album(fmt, v, "mediafile", field, [check(field, "mediafile", "enum", value, value)], {field: value})
    y = next_year()
    album(fmt, v, "mediafile", "date (full)", [check("date", "mediafile", "fulldate", f"{y}-05-17", str(y))],
          {"year": y, "month": 5, "day": 17})
    y = next_year()
    album(fmt, v, "mediafile", "original date (full)",
          [check("original_date", "mediafile", "fulldate", f"{y}-09-23", str(y))],
          {"original_year": y, "original_month": 9, "original_day": 23})
    y1, y2 = next_year(), next_year()
    album(fmt, v, "mediafile", "date and original date (full)",
          [check("date", "mediafile", "fulldate", f"{y2}-05-17", str(y2)),
           check("original_date", "mediafile", "fulldate", f"{y1}-09-23", str(y1))],
          {"year": y2, "month": 5, "day": 17, "original_year": y1, "original_month": 9, "original_day": 23})

# 2. What mediafile has no field for, as Picard writes it.
for fmt, v in FORMATS:
    vorbis = v is None
    people = "TMCL" if v == 4 else "TMCL→IPLS"
    roles = "TIPL" if v == 4 else "TIPL→IPLS"
    t = tok()
    album(fmt, v, "picard", "conductor", [check("conductor", "CONDUCTOR" if vorbis else "TPE3", "person", f"{t} Person", t)],
          raw_items=[("CONDUCTOR", f"{t} Person")] if vorbis else [("TPE3", f"{t} Person")])
    for what, role in (("performer (instrument)", "violin"), ("performer (vocal)", "soprano vocals"),
                       ("orchestra", "orchestra")):
        t = tok()
        name = f"{t} Orchestra" if role == "orchestra" else f"{t} Person"
        written = f"PERFORMER=… ({role})" if vorbis else f"{people} {role}"
        items = [("PERFORMER", f"{name} ({role})")] if vorbis else [("TMCL", [[role, name]])]
        album(fmt, v, "picard", what, [check(what, written, "person", name, t)], raw_items=items)
    for what, key, role in (("producer", "PRODUCER", "producer"), ("engineer", "ENGINEER", "engineer"),
                            ("mixer", "MIXER", "mix")):
        t = tok()
        written = key if vorbis else f"{roles} {role}"
        items = [(key, f"{t} Person")] if vorbis else [("TIPL", [[role, f"{t} Person"]])]
        album(fmt, v, "picard", what, [check(what, written, "person", f"{t} Person", t)], raw_items=items)
    for key in (["WORK"] if vorbis else ["TXXX:WORK", "TIT1"]):
        t = tok()
        album(fmt, v, "picard", f"work ({key})", [check("work", key, "text", f"{t} Work", t)],
              raw_items=[(key, f"{t} Work")])
    t = tok()
    if vorbis:
        items = [("MOVEMENTNAME", f"{t} Movement"), ("MOVEMENT", "47"), ("MOVEMENTTOTAL", "53")]
        checks = [check("movement name", "MOVEMENTNAME", "text", f"{t} Movement", t),
                  check("movement number", "MOVEMENT", "number", "47", "47"),
                  check("movement total", "MOVEMENTTOTAL", "number", "53", "53")]
    else:
        items = [("MVNM", f"{t} Movement"), ("MVIN", "47/53")]
        checks = [check("movement name", "MVNM", "text", f"{t} Movement", t),
                  check("movement number", "MVIN", "number", "47/53", "47")]
    album(fmt, v, "picard", "movement", checks, raw_items=items)
    if v == 3:
        t = tok()
        album(fmt, v, "picard", "disc subtitle (TSST in ID3v2.3)",
              [check("disctitle", "TSST", "text", f"{t} Text", t)], raw_items=[("TSST", f"{t} Text")])

# 3. Other forms: Lyrion's BAND role for the orchestra, TXXX:DISCSUBTITLE where mediafile writes
# none (ID3v2.3), and the work with a composer, with and without the genre Classical (Lyrion
# keeps a work only for its "classical" genres, by default), and the work beside TIT1.
for fmt, v in FORMATS:
    t = tok()
    key = "BAND" if v is None else "TXXX:BAND"
    album(fmt, v, "other", f"orchestra as {key}", [check("orchestra", key, "person", f"{t} Orchestra", t)],
          raw_items=[(key, f"{t} Orchestra")])
    if v == 3:
        t = tok()
        album(fmt, v, "other", "disc subtitle (TXXX:DISCSUBTITLE)",
              [check("disctitle", "TXXX:DISCSUBTITLE", "text", f"{t} Text", t)],
              raw_items=[("TXXX:DISCSUBTITLE", f"{t} Text")])
    for key in (["WORK"] if v is None else ["TXXX:WORK", "TIT1"]):
        for genre in ("Classical", None):
            t = tok()
            mf = {"composer": f"{t} Composer"} | ({"genre": genre} if genre else {})
            album(fmt, v, "other", f"work ({key}) + composer" + (" + Classical" if genre else ""),
                  [check("work", key, "text", f"{t} Work", t),
                   check("composer", "mediafile", "person", f"{t} Composer", f"{t} Composer")],
                  mf, raw_items=[(key, f"{t} Work")])
    if v is not None:
        t = tok()
        album(fmt, v, "other", "work (TXXX:WORK) + TIT1 + composer + Classical",
              [check("work", "TXXX:WORK", "text", f"{t} Work", f"{t} Work"),
               check("TIT1 beside it", "TIT1", "text", f"{t} Grouping", f"{t} Grouping")],
              {"composer": f"{t} Composer", "genre": "Classical"},
              raw_items=[("TXXX:WORK", f"{t} Work"), ("TIT1", f"{t} Grouping")])

# 4. A classical-style album, three movements, as the curator would write a match: mediafile's
# fields with mediafile, the credits in Picard's forms; with the genre Classical and without.
MOVEMENTS = ("Allegro", "Largo", "Presto")
for fmt, v in FORMATS:
    for genre in ("Classical", None):
        t = tok()
        y = next_year()
        mf = {"composer": f"{t} Composer", "composer_sort": f"Composer, {t}", "year": y + 10, "month": 2,
              "day": 11, "original_year": y, "original_month": 6, "original_day": 7, "media": "CD",
              "albumstatus": "Official", "mb_workid": f"0ff1ce00-0000-4000-8000-000000000{len(albums) + 1:03d}"}
        if genre:
            mf["genre"] = genre
        work = f"Concerto {t} in G major"
        if v is None:
            items = [("CONDUCTOR", f"{t} Conductor"), ("PERFORMER", f"{t} Soloist (violin)"),
                     ("PERFORMER", f"{t} Orchestra (orchestra)"), ("WORK", work)]
        else:
            items = [("TPE3", f"{t} Conductor"),
                     ("TMCL", [["violin", f"{t} Soloist"], ["orchestra", f"{t} Orchestra"]]),
                     ("TXXX:WORK", work)]

        def per_track(i, t=t, v=v):
            name = MOVEMENTS[i - 1]
            if v is None:
                return {}, [("MOVEMENTNAME", name), ("MOVEMENT", str(i)), ("MOVEMENTTOTAL", "3")]
            return {}, [("MVNM", name), ("MVIN", f"{i}/3")]

        album(fmt, v, "classical", "classical" + (" + Classical" if genre else ""),
              [check("composer", "mediafile", "person", f"{t} Composer", f"{t} Composer"),
               check("composer_sort", "mediafile", "sort", f"Composer, {t}", f"Composer, {t}"),
               check("conductor", "CONDUCTOR" if v is None else "TPE3", "person", f"{t} Conductor", f"{t} Conductor"),
               check("soloist", "PERFORMER (violin)" if v is None else "TMCL violin", "person", f"{t} Soloist", f"{t} Soloist"),
               check("orchestra", "PERFORMER (orchestra)" if v is None else "TMCL orchestra", "person",
                     f"{t} Orchestra", f"{t} Orchestra"),
               check("work", "WORK" if v is None else "TXXX:WORK", "text", work, work),
               check("movement name", "MOVEMENTNAME" if v is None else "MVNM", "movement", "Largo", "Largo"),
               check("date", "mediafile", "fulldate", f"{y + 10}-02-11", str(y + 10)),
               check("original_date", "mediafile", "fulldate", f"{y}-06-07", str(y))],
              mf, items, tracks=3, per_track=per_track)

(MUSIC.parent / "manifest.json").write_text(json.dumps(albums, indent=1, ensure_ascii=False))
print(len(albums), "albums,", sum(len(a["titles"]) for a in albums), "tracks")
