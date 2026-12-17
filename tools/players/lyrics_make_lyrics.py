# SPDX-License-Identifier: GPL-3.0-or-later
# Lyrics player check (draft Finding 013): albums of 30-second tones with made-up lyrics in
# forms (a) to (n) of the lyrics research, section 4. Run from this folder with the dev venv:
#   make_lyrics.py <tones dir> <music dir>  -> prints the manifest and read-back as JSON
# Tags through mediafile 0.18.0 (lyrics; synced_lyrics for SYLT); mutagen only where mediafile
# can't: UNSYNCEDLYRICS (e) and two USLT frames (k). Sidecars as UTF-8, LF, no BOM.
import json, shutil, sys
from pathlib import Path

import mutagen
import mutagen.id3 as id3
from mediafile import MediaFile

tones, music = Path(sys.argv[1]), Path(sys.argv[2])
ARTIST = "Lou Lyric"
FORMATS = [  # label, tone, extension, ID3v2.3
    ("MP3v24", "tone.mp3", "mp3", False), ("MP3v23", "tone.mp3", "mp3", True),
    ("FLAC", "tone.flac", "flac", False), ("Ogg", "tone.ogg", "ogg", False),
    ("Opus", "tone.opus", "opus", False), ("M4A", "tone.m4a", "m4a", False),
    ("WavPack", "tone.wv", "wv", False), ("WMA", "tone.wma", "wma", False),
    ("AIFF", "tone.aiff", "aiff", False),
]
ID3 = {"MP3v24", "MP3v23", "AIFF"}
VORBIS = {"FLAC", "Ogg", "Opus"}
FORMS = {  # form -> the formats it is written in
    "a": [f[0] for f in FORMATS], "b": [f[0] for f in FORMATS],
    "c": ["MP3v24", "MP3v23", "AIFF"], "d": ["MP3v24", "MP3v23", "AIFF"],
    "e": ["FLAC", "Ogg", "Opus"],
    "f": ["MP3v24", "FLAC"], "g": ["MP3v24", "FLAC"], "h": ["MP3v24", "FLAC"],
    "i": ["MP3v24", "FLAC"], "j": ["MP3v24", "FLAC"],
    "k": ["MP3v24", "MP3v23"],
    "l": ["MP3v24", "FLAC", "M4A"], "lside": ["MP3v24"],
    "m": ["MP3v24", "FLAC", "M4A"],
    "n": ["MP3v24", "MP3v23", "FLAC", "M4A"],
}


def plain(mark, title):
    return f"{mark} {title} line one\n{mark} line two\n{mark} line three"


def lrc(mark, title):
    return (f"[00:01.00]{mark} {title} line one\n[00:05.50]{mark} line two\n"
            f"[00:10.25]{mark} line three\n[00:20.00]{mark} line four")


def sylt(mark, title):
    return [(f"{mark} {title} line one", 1000), (f"{mark} line two", 5500),
            (f"{mark} line three", 10250), (f"{mark} line four", 20000)]


def enhanced(mark, title, album):
    return (f"[ar:{ARTIST}]\n[ti:{title}]\n[al:{album}]\n[by:curator check]\n[length:00:30]\n[offset:+0]\n"
            f"[00:01.00]<00:01.00>{mark} <00:01.50>{title} <00:02.00>line <00:02.50>one\n"
            f"[00:05.50]<00:05.50>{mark} <00:06.00>line <00:06.50>two\n"
            f"[00:10.25]<00:10.25>{mark} <00:10.75>line <00:11.25>three")


def long_text(mark, title):
    lines, size, i = [f"{mark} {title} start"], 0, 0
    while sum(len(x) + 1 for x in lines) < 24_980:
        i += 1
        lines.append(f"{mark} line {i:05d} made-up words for a long text check")
    lines.append(f"{mark}END")
    return "\n".join(lines)


def cjk(mark, title):
    return (f"{mark} {title}\n中文歌词测试 第一行\n日本語の歌詞テスト 二行目\n"
            f"한국어 가사 테스트 세 번째 줄\nשורה רביעית בעברית\nسطر خامس بالعربية")


def lyric_tags(path):
    """Every lyrics tag in the file as mutagen reads it, in file order."""
    f = mutagen.File(str(path))
    out = {"kind": type(f).__name__}
    tags = f.tags
    if tags is None:
        return out
    if hasattr(tags, "version") and hasattr(tags, "getall"):
        out["id3_version"] = list(tags.version)
        out["frames"] = []
        for key in tags.keys():  # load order = file order
            fr = tags[key]
            if fr.FrameID == "USLT":
                out["frames"].append({"id": "USLT", "lang": fr.lang, "desc": fr.desc, "encoding": int(fr.encoding), "chars": len(fr.text), "text_start": fr.text[:60]})
            elif fr.FrameID == "SYLT":
                out["frames"].append({"id": "SYLT", "lang": fr.lang, "desc": fr.desc, "encoding": int(fr.encoding), "format": int(fr.format), "type": int(fr.type), "text": [list(x) for x in fr.text]})
        return out
    for key in list(tags.keys()):
        if "lyr" in str(key).lower():
            vals = tags[key] if isinstance(tags[key], list) else [tags[key]]
            out[str(key)] = [{"chars": len(str(v)), "text_start": str(v)[:60]} for v in vals]
    return out


manifest = {}
for label, tone, ext, v23 in FORMATS:
    album = f"Lyrics {label}"
    folder = music / ARTIST / f"2026 - {album}"
    folder.mkdir(parents=True, exist_ok=True)
    forms = [f for f, fmts in FORMS.items() if label in fmts]
    for n, form in enumerate(forms, 1):
        title = f"{label} {form}"
        dest = folder / f"{n:02d} {title}.{ext}"
        shutil.copyfile(tones / tone, dest)
        m = MediaFile(str(dest), id3v23=v23)
        m.title, m.artist, m.albumartist, m.album = title, ARTIST, ARTIST, album
        m.track, m.tracktotal, m.year = n, len(forms), 2026
        side = {}
        expect = {}
        if form == "a":
            m.lyrics = expect["embedded"] = plain("AMBER", title)
        elif form == "b":
            m.lyrics = expect["embedded"] = lrc("BRASS", title)
        elif form == "c":
            m.synced_lyrics = expect["sylt"] = sylt("CEDAR", title)
        elif form == "d":
            m.lyrics = expect["embedded"] = lrc("DELTAUSLT", title)
            m.synced_lyrics = expect["sylt"] = sylt("DELTASYLT", title)
        elif form == "f":
            side[dest.with_suffix(".lrc")] = lrc("FALCON", title)
        elif form == "g":
            side[dest.with_suffix(".txt")] = plain("GARNET", title)
        elif form == "h":
            side[dest.with_suffix(".lrc")] = plain("HAZEL", title)
        elif form == "i":
            side[dest.with_name(dest.name + ".lrc")] = lrc("IVORY", title)
        elif form == "j":
            m.lyrics = expect["embedded"] = plain("JADEEMB", title)
            side[dest.with_suffix(".lrc")] = lrc("JADESIDE", title)
        elif form == "l":
            m.lyrics = expect["embedded"] = enhanced("LUMEN", title, album)
        elif form == "lside":
            side[dest.with_suffix(".lrc")] = enhanced("LUMENSIDE", title, album)
        elif form == "m":
            m.lyrics = expect["embedded"] = long_text("MAPLE", title)
        elif form == "n":
            m.lyrics = expect["embedded"] = cjk("NOVA", title)
        m.save()
        if form == "e":
            f = mutagen.File(str(dest))
            f.tags["UNSYNCEDLYRICS"] = [plain("EMBER", title)]
            f.save()
            expect["unsynced"] = plain("EMBER", title)
        if form == "k":
            t = id3.ID3(str(dest))
            t.add(id3.USLT(encoding=3, lang="eng", desc="", text=plain("KELPONE", title)))
            t.add(id3.USLT(encoding=3, lang="eng", desc="second", text=plain("KELPTWO", title)))
            t.save(str(dest), v2_version=3 if v23 else 4)
            expect["uslt_first"], expect["uslt_second"] = plain("KELPONE", title), plain("KELPTWO", title)
        for p, text in side.items():
            p.write_text(text + "\n", encoding="utf-8")
        back = MediaFile(str(dest))
        manifest[title] = {
            "format": label, "form": form, "file": str(dest.relative_to(music)),
            "sidecars": {str(p.relative_to(music)): text for p, text in side.items()},
            "expected": expect,
            "mediafile": {"lyrics_chars": len(back.lyrics or ""), "lyrics_start": (back.lyrics or "")[:60],
                          "synced_lyrics": back.synced_lyrics},
            "tags": lyric_tags(dest),
            "length_s": round(mutagen.File(str(dest)).info.length, 2),
        }
json.dump(manifest, sys.stdout, indent=1, ensure_ascii=False)
