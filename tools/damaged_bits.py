# SPDX-License-Identifier: GPL-3.0-or-later
"""Which FLAC files are damaged, by disk and by age, and whether each damaged spot is one turned
bit: run inside the curator's container,

    docker exec -i gexis-curator python3 - < tools/damaged_bits.py

It only reads the library. What it tries to repair is a copy in the container's own /tmp, which
it removes. It prints numbers: no names of files, folders, albums or artists."""

import collections
import itertools
import os
import random
import re
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path

from gexis_curator.mend import _flac_frame

FRAME = re.compile(rb"\xff[\xf8\xf9]")
AFTER = re.compile(rb"STATUS_([A-Z_]+) after processing (\d+) samples")
LONG = float(os.environ.get("LONG", "600"))
MANY = int(os.environ.get("MANY", "240"))
began = time.monotonic()
spent = lambda: time.monotonic() - began  # noqa: E731
conn = sqlite3.connect("file:/config/curator.db?mode=ro", uri=True)
rows = conn.execute(
    "SELECT l.folder, f.folder, f.name FROM files f JOIN libraries l ON l.id = f.library_id"
    " WHERE f.error IS NULL AND f.name LIKE '%.flac'"
).fetchall()

TABLE = []
for n in range(256):
    c = n << 8
    for _ in range(8):
        c = (c << 1 ^ 0x8005 if c & 0x8000 else c << 1) & 0xFFFF
    TABLE.append(c)
PERIOD = 32767  # after so many bits a turned one gives the same checksum again
WHERE = collections.defaultdict(list)
c = 0x8005  # x^16, what the last bit turned leaves
for bit in range(PERIOD):
    WHERE[c].append(bit)
    c = (c << 1 ^ 0x8005 if c & 0x8000 else c << 1) & 0xFFFF


def crc(data: bytes) -> int:
    c = 0
    for b in data:
        c = (c << 8 & 0xFF00) ^ TABLE[c >> 8 ^ b]
    return c


def tested(path: Path) -> tuple[list[int], bool]:
    done = subprocess.run(
        ["flac", "--test", "--silent", "--decode-through-errors", str(path)],
        capture_output=True, timeout=120, check=False,
    )
    return [int(n) for _s, n in AFTER.findall(done.stderr)], b"MD5 signature mismatch" in done.stderr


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


def frames(data: bytes) -> tuple[bytes, list[tuple[int, int, int]]]:
    """The file's first block, and where each frame begins and ends, by those that follow one
    another; with where its sound begins."""
    begins = max(0, data[: 1 << 16].find(b"fLaC"))
    pos, last = begins + 4, False
    while not last and pos < len(data):
        last, pos = bool(data[pos] & 128), pos + 4 + int.from_bytes(data[pos + 1 : pos + 4], "big")
    heads = [m.start() for m in FRAME.finditer(data, pos) if _flac_frame(data[m.start() : m.start() + 24])]
    block = collections.Counter(number(data[p : p + 24], 1)[1] for p in heads).most_common(1)[0][0]
    found = {p: number(data[p : p + 24], block) for p in heads}
    out, now, at = [], None, None
    for p in heads:
        n, s = found[p]
        if at is None or n == now:
            if at is not None:
                out.append((at, p, now - before))
            at, now, before = p, n + s, s
        elif n > now and any(found[q][0] == n + s for q in heads[heads.index(p) + 1 : heads.index(p) + 4]):
            at, now, before = p, n + s, s  # one or more without a head of their own before it
    if at is not None:
        out.append((at, len(data), now - before))
    # a file's own beginning, without how much it holds and its checksum, for one frame alone
    info = bytearray(data[begins + 8 : begins + 42])
    info[13] &= 0xF0
    info[14:34] = bytes(20)
    return b"fLaC" + bytes([0x80, 0, 0, 34]) + bytes(info), out


def alone(head: bytes, frame: bytes, tmp: Path) -> bool:
    """Whether one frame by itself can be decoded."""
    tmp.write_bytes(head + frame)
    done = subprocess.run(["flac", "--test", "--silent", str(tmp)], capture_output=True, check=False)
    return done.returncode == 0


hurt = []
by = {k: collections.defaultdict(lambda: [0, 0]) for k in ("disk", "written", "changed")}
random.seed(11)
for home, folder, name in random.sample(rows, min(MANY, len(rows))):
    if spent() > LONG * 0.5:
        break
    path = Path(home) / folder / name
    try:
        errors, another = tested(path)
        stat = path.stat()
    except Exception:
        continue
    try:
        disk = os.getxattr(path, "system.LOCATION").decode(errors="replace")[:20]
    except OSError:
        disk = "not told"
    bad = another or any(errors)
    for k, v in (("disk", disk), ("written", time.strftime("%Y", time.localtime(stat.st_mtime))),
                 ("changed", time.strftime("%Y-%m", time.localtime(stat.st_ctime)))):
        by[k][v][0] += bad
        by[k][v][1] += 1
    if bad:
        hurt.append(path)
total = sum(v[1] for v in by["disk"].values())
print(f"tested whole {total} of {len(rows)} FLAC files, damaged {len(hurt)}, in {spent():.0f} s")
for k, told in (("disk", "by disk"), ("written", "by the year in the file's date"), ("changed", "by the month the server last changed it")):
    print(f"   {told}, damaged of tested:", {v: f"{a} of {b}" for v, (a, b) in sorted(by[k].items())})

exact = one = more = nohead = files = 0
TRIES = 100  # ways of turning a file's bits back that are tried, each a whole test
bits, ups, offs, words = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
with tempfile.TemporaryDirectory() as folder:
    tmp, whole = Path(folder) / "one.flac", Path(folder) / "whole.flac"
    for path in hurt:
        if spent() > LONG:
            break
        try:
            data = bytearray(path.read_bytes())
            head, all_of = frames(bytes(data))
            errors, _another = tested(path)
            files += 1
            fixed, places, ways = True, 0, []
            near = {n for e in set(errors) for n in range(len(all_of)) if abs(all_of[n][2] - e) <= 3 * 4608}
            for n in sorted(near):
                a, b, _s = all_of[n]
                frame = bytes(data[a:b])
                left = crc(frame)
                if not left:
                    continue
                places += 1
                good = []
                for first in WHERE.get(left, []):
                    for bit in range(first, len(frame) * 8, PERIOD):
                        at = len(frame) - 1 - bit // 8
                        tried = bytearray(frame)
                        tried[at] ^= 1 << bit % 8
                        if alone(head, bytes(tried), tmp):
                            good.append((at, bit % 8, bytes(tried)))
                if not good:
                    more, fixed = more + 1, False
                    continue
                one += 1
                ways.append([(a, b, *g) for g in good])
            if not places:
                nohead += 1
                continue
            if not fixed:
                continue
            for way in itertools.islice(itertools.product(*ways), TRIES):
                if spent() > LONG * 1.2:
                    break
                tried_all = bytearray(data)
                for a, b, _at, _bit, tried in way:
                    tried_all[a:b] = tried
                whole.write_bytes(tried_all)
                after, another = tested(whole)
                if another or any(after):
                    continue
                exact += 1
                for a, _b, at, bit, _tried in way:
                    ups["1 where 0 was" if data[a + at] >> bit & 1 else "0 where 1 was"] += 1
                    bits[bit] += 1
                    offs[(a + at) % 4096] += 1
                    words[(a + at) % 8] += 1
                break
        except Exception as error:
            print("   ", type(error).__name__)
print(f"\ndamaged files looked at: {files}")
print(f"   spots that one turned bit explains: {one} · spots that are more than that: {more} · files whose damage is elsewhere: {nohead}")
print(f"   files that are exactly as recorded with those bits turned back, by their own checksum: {exact}")
print("   of those files, turned to:", dict(ups), "· which bit of the byte:", dict(sorted(bits.items())), "· which byte of eight:", dict(sorted(words.items())))
print("   place in a page of 4096 bytes, the most frequent:", offs.most_common(8), "of", sum(offs.values()))
print(f"\ndone in {spent():.0f} s")
