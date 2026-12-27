# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether damage in FLAC files goes with the disk they are on or with their age, and whether each
damaged spot is one byte: run inside the curator's container,

    docker exec -i gexis-curator python3 - < tools/damaged_where.py

It only reads the library; what it tries is a copy in the container's own /tmp, which it removes.
It prints numbers: no names of files, folders, albums or artists."""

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



cells, days, told = collections.defaultdict(list), collections.Counter(), collections.Counter()
for home, folder, name in rows:
    path = Path(home) / folder / name
    try:
        stat = path.stat()
        disk = os.getxattr(path, "system.LOCATION").decode(errors="replace")[:20]
    except OSError:
        disk = "not told"
    if spent() > LONG * 0.4:
        print("(no time to ask of every file)")
        break
    cells[disk, time.strftime("%Y", time.localtime(stat.st_mtime))].append(path)
    days[time.strftime("%Y-%m-%d", time.localtime(stat.st_ctime))] += 1
print(f"asked where {sum(map(len, cells.values()))} FLAC files are, in {spent():.0f} s")
print("   the days the server last changed them:", dict(days.most_common(6)))
random.seed(5)
order = [(cell, path) for cell, paths in cells.items() for path in random.sample(paths, min(16, len(paths)))]
random.shuffle(order)
came, hurt = collections.defaultdict(lambda: [0, 0]), []
for cell, path in order:
    if spent() > LONG * 0.8:
        break
    try:
        errors, another = tested(path)
    except Exception:
        continue
    bad = another or any(errors)
    came[cell][0] += bad
    came[cell][1] += 1
    if bad:
        hurt.append(path)
disks = sorted({d for d, _y in cells})
years = sorted({y for _d, y in cells})
print(f"tested whole {sum(v[1] for v in came.values())}, in {spent():.0f} s: damaged of tested (of all there)")
print("   " + "disk".ljust(10) + "".join(y.rjust(18) for y in years))
for d in disks:
    print("   " + d.ljust(10) + "".join(
        (f"{came[d, y][0]} of {came[d, y][1]} ({len(cells[d, y])})" if cells.get((d, y)) else "-").rjust(18) for y in years))

BYTE = {}  # what each byte turned into another leaves, by how far it is from the end
def left_by(change: int, after: int) -> int:
    return crc(bytes([change]) + bytes(after))
exact = tries = files = 0
kinds = collections.Counter()
with tempfile.TemporaryDirectory() as folder:
    tmp, whole = Path(folder) / "one.flac", Path(folder) / "whole.flac"
    for path in hurt:
        if spent() > LONG or files >= 12:
            break
        try:
            data = bytearray(path.read_bytes())
            head, all_of = frames(bytes(data))
            errors, _another = tested(path)
            near = {n for e in set(errors) for n in range(len(all_of)) if abs(all_of[n][2] - e) <= 3 * 4608}
            bad = [n for n in sorted(near) if crc(bytes(data[all_of[n][0] : all_of[n][1]]))]
            if len(bad) != 1:
                continue
            files += 1
            a, b, _s = all_of[bad[0]]
            frame = bytes(data[a:b])
            left = crc(frame)
            # what a byte leaves behind goes on as the checksum does: worked back from the end
            fits, wanted = [], {left_by(change, 0): change for change in range(1, 256)}
            now = left
            back = {}
            for x in range(65536):
                back[(x << 8 & 0xFF00) ^ TABLE[x >> 8]] = x
            for after in range(len(frame)):
                if now in wanted:
                    fits.append((len(frame) - 1 - after, wanted[now]))
                now = back[now]
            good = []
            for at, change in fits:
                tried = bytearray(frame)
                tried[at] ^= change
                if alone(head, bytes(tried), tmp):
                    good.append((at, change, bytes(tried)))
            for at, change, tried in good:
                if spent() > LONG * 1.2:
                    break
                tries += 1
                data[a:b] = tried
                whole.write_bytes(data)
                after_all, another = tested(whole)
                if not another and not any(after_all):
                    exact += 1
                    kinds[f"byte {(a + at) % 8} of eight, {bin(change).count('1')} bits"] += 1
                    break
            data[a:b] = frame
        except Exception as error:
            print("   ", type(error).__name__)
print(f"\nfiles with one damaged spot looked at: {files} · exactly as recorded with one byte put back: {exact} (of {tries} tries) {dict(kinds)}")
print(f"\ndone in {spent():.0f} s")
