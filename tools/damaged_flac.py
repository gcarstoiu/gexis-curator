# SPDX-License-Identifier: GPL-3.0-or-later
"""What the damage in FLAC files looks like, where the curator found some: run inside its container,

    docker exec -i gexis-curator python3 - < tools/damaged_flac.py

It only reads, and prints numbers: no names of files, folders, albums or artists."""

import collections
import json
import os
import random
import re
import sqlite3
import subprocess
import time
from pathlib import Path

from gexis_curator.mend import _flac_frame

FRAME = re.compile(rb"\xff[\xf8\xf9]")
AFTER = re.compile(rb"STATUS_([A-Z_]+) after processing (\d+) samples")
LONG = float(os.environ.get("LONG", "480"))
began = time.monotonic()
left = lambda share: time.monotonic() - began < LONG * share  # noqa: E731
conn = sqlite3.connect("file:/config/curator.db?mode=ro", uri=True)
rows = conn.execute(
    "SELECT l.id, l.folder, f.folder, f.name, f.length, f.wrong, f.error IS NOT NULL, f.size FROM files f"
    " JOIN libraries l ON l.id = f.library_id"
).fetchall()
flacs = [r for r in rows if r[3].lower().endswith(".flac") and not r[6]]
marked = [r for r in flacs if r[5] and json.loads(r[5]).get("kind") == "damaged"]
others = [r for r in flacs if not r[5]]
count = collections.Counter()
for r in rows:
    if r[5] and not r[6]:
        w = json.loads(r[5])
        gone = 100 * (w["of"] - w["have"]) / max(1, w["of"]) if "of" in w else None
        size = "" if gone is None else f" {'under 10' if gone < 10 else 'under 50' if gone < 50 else '50 or more'}% missing"
        count[f"{Path(r[3]).suffix.lower()} {w.get('kind')}{size}{' small' if w.get('small') else ''}"] += 1
print("files", len(rows), "· flac", len(flacs), "· marked:", dict(count.most_common()))
path_of = lambda r: Path(r[1]) / r[2] / r[3]  # noqa: E731


def number(head: bytes, block: int) -> tuple[int, int]:
    first = head[4]
    more = 0 if first < 0x80 else next((n for n in range(1, 7) if not first & (0x80 >> (n + 1))), 0)
    n = first if first < 0x80 else first & (0x3F >> more)
    for byte in head[5 : 5 + more]:
        n = n << 6 | byte & 0x3F
    code, at = head[2] >> 4, 5 + more
    size = (
        192 if code == 1 else 576 << (code - 2) if code < 6 else head[at] + 1 if code == 6
        else int.from_bytes(head[at : at + 2], "big") + 1 if code == 7 else 256 << (code - 8)
    )
    return (n if head[1] & 1 else n * block), size


def tested(path: Path) -> tuple[list[int], bool]:
    done = subprocess.run(
        ["flac", "--test", "--silent", "--decode-through-errors", str(path)],
        capture_output=True, timeout=120, check=False,
    )
    return [int(n) for _s, n in AFTER.findall(done.stderr)], b"MD5 signature mismatch" in done.stderr


def music(data: bytes) -> tuple[int, int, int]:
    begins = max(0, data[: 1 << 16].find(b"fLaC"))
    packed, pos, last = int.from_bytes(data[begins + 18 : begins + 26], "big"), begins + 4, False
    while not last and pos < len(data):
        last, pos = bool(data[pos] & 128), pos + 4 + int.from_bytes(data[pos + 1 : pos + 4], "big")
    return pos, packed >> 44, packed & ((1 << 36) - 1)


def look(data: bytes) -> dict:
    """The stretches of bytes that are no whole frame's, and how much music has no frame."""
    start, rate, total = music(data)
    heads = [m.start() for m in FRAME.finditer(data, start) if _flac_frame(data[m.start() : m.start() + 24])]
    sizes = collections.Counter(number(data[p : p + 24], 1)[1] for p in heads)
    block = sizes.most_common(1)[0][0]
    found = [(p, *number(data[p : p + 24], block)) for p in heads]
    begins = {n for _p, n, _s in found}
    ends = {n + s for _p, n, s in found}
    good = [(p, n, s) for p, n, s in found if n + s in begins or n in ends]
    there, breaks, before = 0, [], (start, 0)
    for p, n, s in good:
        if n < before[1]:
            continue
        if n > before[1]:
            breaks.append((before[0], p, n - before[1]))
        there, before = there + s, (p, n + s)
    return {"rate": rate, "total": total, "block": block, "lost": (total - there) / rate, "breaks": breaks}


print("\n== the marked ones")
random.seed(4)
shapes, twice, lost, spots, sums, zero, places = collections.Counter(), collections.Counter(), [], [], 0, 0, collections.Counter()
sample = random.sample(marked, min(60, len(marked)))
seen = 0
for r in sample:
    if not left(0.6):
        break
    path = path_of(r)
    try:
        data = path.read_bytes()
        fd = os.open(path, os.O_RDONLY)
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        with os.fdopen(fd, "rb") as f:
            again = f.read()
        twice["read twice, the same" if again == data else "READ TWICE, NOT THE SAME"] += 1
        errors, another = tested(path)
        got = look(data)
    except Exception as error:
        twice[type(error).__name__] += 1
        continue
    seen += 1
    sums += another
    spots.append(len(set(errors)))
    lost.append(got["lost"] + len(set(errors)) * got["block"] / max(1, got["rate"]))
    start = music(data)[0]
    for a, b, samples in got["breaks"][:20]:
        stretch = data[a:b]
        run = max((m for m in re.finditer(rb"\0{64,}", stretch)), key=lambda m: len(m.group()), default=None)
        if run is not None:
            zero += 1
            places[f"zeros of {len(run.group()) // 1024} KB, begin at a multiple of "
                   f"{next((k for k in (1 << 20, 1 << 18, 1 << 16, 1 << 14, 1 << 12, 512) if (a + run.start()) % k < 8 or (a + run.start()) % k > k - 8), 'none')}"] += 1
    shapes[len(got["breaks"])] += 1
    if seen <= 8:
        print(f"   {got['total'] / got['rate']:.0f} s · places told {len(set(errors))}, first at {min(errors, default=0) / got['rate']:.1f} s"
              f" · checksum {'another' if another else 'same or not told'} · lost about {lost[-1]:.2f} s"
              f" · breaks (byte, length, samples): {[(a, b - a, n) for a, b, n in got['breaks'][:4]]}")
q = lambda v: [round(sorted(v)[int(k * (len(v) - 1))], 2) for k in (0, 0.25, 0.5, 0.75, 1)] if v else []  # noqa: E731
print("   looked at", seen, "·", dict(twice), "· another checksum", sums)
print("   seconds lost, least to most:", q(lost), "· places in a file:", q(spots))
print("   under 2 s lost:", sum(x < 2 for x in lost), "· breaks in a file:", dict(shapes.most_common(8)))
print("   breaks with zeros:", zero, dict(places.most_common(8)))

print("\n== FLAC files that aren't marked, whole, by chance")
hurt, looked = [], 0
for r in random.sample(others, min(150, len(others))):
    if not left(1):
        break
    try:
        errors, another = tested(path_of(r))
    except Exception:
        continue
    looked += 1
    if another or any(errors):
        hurt.append(len(set(errors)))
print(f"   tested whole {looked}, damaged or with another checksum {len(hurt)}, places in each {sorted(hurt)[:40]}")
print(f"\ndone in {time.monotonic() - began:.0f} s")
