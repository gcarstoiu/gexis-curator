# SPDX-License-Identifier: GPL-3.0-or-later
"""Why files are said not to play, from the files themselves: run inside a curator's container,

    docker exec -i gexis-curator python3 - < tools/marked_files.py

It only reads, and prints numbers: no names of files, folders, albums or artists."""

import collections
import json
import re
import sqlite3
import subprocess
import time
from pathlib import Path

import mutagen

from gexis_curator import plays
from gexis_curator.mend import _frame

EACH, LONG = 40, 420  # files looked at of each sort of mark; seconds in all
began = time.monotonic()
conn = sqlite3.connect("file:/config/curator.db?mode=ro", uri=True)
rows = conn.execute(
    "SELECT l.folder, f.folder, f.name, f.length, f.wrong, f.played, f.read_v FROM files f"
    " JOIN libraries l ON l.id = f.library_id WHERE f.error IS NULL AND f.wrong IS NOT NULL"
).fetchall()
print("schema", conn.execute("PRAGMA user_version").fetchone()[0], "· marked", len(rows))
waiting = sum(1 for r in rows if r[6] < 6)
print("still to be looked at again after the update:", waiting)
groups = collections.defaultdict(list)
for home, folder, name, length, wrong, played, read in rows:
    w = json.loads(wrong)
    key = f"{Path(name).suffix.lower()} {w.get('kind')}"
    key += " small" if w.get("small") else ""
    key += " (as before)" if read < 6 else ""
    groups[key].append((Path(home) / folder / name, length or 0, w))


def said_by(program: list[str]) -> str:
    """What a decoder says, less the names."""
    try:
        done = subprocess.run(program, capture_output=True, timeout=90, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        return type(error).__name__
    text = done.stderr.decode(errors="replace")
    found = re.findall(
        r"ERROR: [A-Z][a-z][^/\n]{0,70}|STATUS_[A-Z_]+ after processing \d+|MD5 [a-z ]+", text
    )
    kept = collections.Counter(found)
    return f"exit {done.returncode} " + "; ".join(f"{n}× {t}" for t, n in kept.most_common(4))


def mp3(path: Path) -> str:
    size = path.stat().st_size
    with path.open("rb") as f:
        start = plays._mp3_begins(f, size)
        end = plays._tags_at_the_end(f, size)
        if start is None:
            return "no first frame"
        said = plays._said_of_itself(f, start)
        f.seek(start)
        data = f.read(end - start)
    frames, at = plays._counted(data)
    found = _frame(data[:4])
    assert found is not None
    version, layer, rate = found[1]
    second = {3: 44100, 2: 22050, 0: 11025}[version] / (1152 if version == 3 or layer == 2 else 576)
    _played, breaks, _rest = plays._frames(data, 0, len(data))
    zeros = len(data) - len(data.rstrip(b"\0"))
    head = data[:200]
    kind = (
        "Xing"
        if b"Xing" in head
        else "Info"
        if b"Info" in head
        else "VBRI"
        if b"VBRI" in head
        else "-"
    )
    maker = re.search(rb"(LAME|Lavc|Lavf|GOGO|iTunes)[0-9. a-z]{0,7}", data[:4000])
    return (
        f"count {kind} says {said.frames if said else 0} frames {said.size if said else 0} bytes · there {frames} frames,"
        f" {at} bytes · after them {len(data) - at} bytes, begin {data[at : at + 4].hex() or '-'} · zeros {zeros}"
        f" · breaks {len(breaks)} ({sum(b for _, b in breaks):.1f} s) · about {frames / second:.0f} s"
        f" · tag {start} · mpeg {version} {rate} · {maker.group().decode() if maker else '-'}"
    )


def flac(path: Path) -> str:
    size = path.stat().st_size
    with path.open("rb") as f:
        head = f.read(1 << 16)
        begins = max(0, head.find(b"fLaC"))
        packed = int.from_bytes(head[begins + 18 : begins + 26], "big")
        rate, total = packed >> 44, packed & ((1 << 36) - 1)
        blocks = head[begins + 8 : begins + 12].hex()
        md5 = any(head[begins + 26 : begins + 42])
        pos, last = begins + 4, False
        while not last and pos < size:
            f.seek(pos)
            h = f.read(4)
            last, pos = bool(h[0] & 128), pos + 4 + int.from_bytes(h[1:4], "big")
        f.seek(pos)
        first = f.read(16).hex()
        end = plays._flac_end(f, size)
    maker = re.search(
        rb"(reference libFLAC [0-9.]+|Lavf[0-9.]*|Flake[^\0]{0,12}|CUETools[^\0]{0,12})", head
    )
    return (
        f"{total / rate if rate else 0:.0f} s at {rate} · blocks {blocks} · music at {pos}, begins {first} · md5 {md5}"
        f" · id3 {head[:3] == b'ID3'} · end {end} · {maker.group().decode(errors='replace') if maker else '-'}"
        f" | flac: {said_by(['flac', '--test', '--silent', '--decode-through-errors', str(path)])}"
        f" | fpcalc 5 s: {said_by(['fpcalc', '-length', '5', str(path)])}"
    )


for key, files in sorted(groups.items(), key=lambda g: -len(g[1])):
    print(f"\n== {key}: {len(files)}")
    missing = collections.Counter()
    for _path, _length, w in files:
        if "of" in w:
            missing[f"{100 * (w['of'] - w['have']) // max(1, w['of']) // 10 * 10}%+"] += 1
    if missing:
        print("   missing:", dict(sorted(missing.items())))
    step = max(1, len(files) // EACH)
    now = collections.Counter()
    for n, (path, length, w) in enumerate(files[::step][:EACH]):
        if time.monotonic() - began > LONG:
            print("   (no time for more)")
            break
        try:
            media = mutagen.File(str(path))
            opened = plays.ends(path, length) or plays.begin({path: None})[path]
            now[
                "marked again"
                if opened and not opened.get("small")
                else "small"
                if opened
                else "plays"
            ] += 1
            if n < 7:
                look = (
                    mp3
                    if path.suffix.lower() == ".mp3"
                    else flac
                    if path.suffix.lower() == ".flac"
                    else None
                )
                said = (
                    f"says {w.get('have')} of {w.get('of')}" if "of" in w else f"at {w.get('at')}"
                )
                seconds = media.info.length if media is not None else 0
                print(
                    f"   {said} · length {seconds:.0f} · {look(path) if look else said_by(['fpcalc', '-length', '0', str(path)])}"
                )
        except Exception as error:
            now[type(error).__name__] += 1
    print("   looked at now:", dict(now))
print(f"\ndone in {time.monotonic() - began:.0f} s")
