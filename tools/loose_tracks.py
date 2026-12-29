# SPDX-License-Identifier: GPL-3.0-or-later
"""What is counted as loose tracks, and what it is: run inside a curator's container,

    docker exec -i gexis-curator python3 - < tools/loose_tracks.py

It only reads, and prints numbers: no names of files, folders, albums or artists."""

import collections
import json
import os
import sqlite3

from gexis_curator import choosing
from gexis_curator.loose import Limits, plain

LIMITS = Limits()
conn = sqlite3.connect(
    f"file:{os.environ.get('CURATOR_CONFIG', '/config')}/curator.db?mode=ro", uri=True
)
print("schema", conn.execute("PRAGMA user_version").fetchone()[0])


def apart(folder):
    """Of a folder's files, by their own tags: how many are in albums at least half there; how
    many albums; and whether all are numbered 1 to n, as one compilation's are."""
    groups, numbers = collections.defaultdict(list), []
    for tags in folder:
        track = tags.get("track") or 0
        numbers.append(((tags.get("disc") or 1), track))
        if tags.get("album"):
            groups[plain(tags["album"])].append(tags)
    albums = files = 0
    for its in groups.values():
        on = {((t.get("disc") or 1), t.get("track")) for t in its if t.get("track")}
        most = max([t.get("tracktotal") or 0 for t in its] + [n for _, n in on] + [0])
        if len(its) >= 3 and most and len(on) * 2 >= most:
            albums, files = albums + 1, files + len(its)
    one = sorted(n for _, n in set(numbers) if n)
    row = len(one) == len(folder) and one == list(range(1, len(one) + 1))
    return albums, files, row


tags, damaged = collections.defaultdict(dict), 0
for library, folder, name, text in conn.execute(
    "SELECT library_id, folder, name, tags FROM files WHERE error IS NULL"
):
    tags[library, folder][name] = json.loads(text or "{}")
for library, source in conn.execute("SELECT id, source_for FROM libraries ORDER BY id"):
    mine = {f: t for (lib, f), t in tags.items() if lib == library}
    states = collections.Counter(
        r[0] for r in conn.execute("SELECT state FROM proposals WHERE library_id = ?", (library,))
    )
    print(f"\nlibrary {library}{' (music comes from it)' if source else ''}:", end=" ")
    print(f"{len(mine)} folders, {sum(map(len, mine.values()))} files; {dict(states)}")
    if not source:
        continue
    held = {
        t.get("mb_trackid")
        for (lib, _), each in tags.items()
        if lib == source
        for t in each.values()
    } - {None, ""}
    n, sizes, over = collections.Counter(), collections.Counter(), collections.Counter()
    rows = conn.execute(
        "SELECT p.folder, p.detail, s.sorted FROM proposals p"
        " LEFT JOIN proposal_parts s ON s.id = p.id WHERE p.library_id = ? AND p.state = 'review'"
        " AND NOT EXISTS (SELECT 1 FROM folder_hints h WHERE h.library_id = p.library_id"
        " AND h.folder = p.folder AND h.hint = 'whole')",
        (library,),
    ).fetchall()
    for folder, detail, text in rows:
        detail = json.loads(detail or "{}")
        if not detail.get("loose"):
            n["folders to pick a release for, not loose"] += 1
            continue
        files = mine.get(folder, {})
        gone = set(detail.get("done") or {})
        n["folders of loose tracks"] += 1
        n["files in them, which Identify counts"] += len(files)
        n["of these, copied already"] += len(gone & set(files))
        size = next(s for s in (5, 10, 20, 50, 100, 300, 10**9) if len(files) <= s)
        sizes[size] += 1
        albums, whole, row = apart(list(files.values()))
        n["by their tags: albums at least half there"] += albums
        n["by their tags: files of those albums"] += whole
        if whole * 10 >= len(files) * 9:
            n["by their tags: folders that are nothing but such albums"] += 1
        if row:
            n["folders numbered 1 to n without a gap"] += 1
            n["files in those"] += len(files)
        found = json.loads(text) if text else None
        if not found:
            n["folders not looked at song by song"] += 1
            continue
        names = choosing.there(found, gone)
        known = [f for f in names if f in found["files"]]
        n["left: files"] += len(names)
        n["left: not recognised"] += len(names) - len(known)
        n["left: unsure"] += sum(choosing.unsure(found["files"][f], LIMITS) for f in known)
        seen = set()
        for f in known:
            its = set(found["files"][f]["recordings"])
            n["left: a second file of the same song"] += bool(its & seen)
            n["left: in the library already"] += bool(its & held)
            seen |= its
        chosen = choosing.by_default(found, LIMITS, names, "albums")
        n["left: albums at least half there, by what was found"] += len(chosen.albums) + len(
            chosen.waits
        )
        n["left: files of those"] += sum(len(f) for _, f in chosen.albums) + sum(
            map(len, chosen.waits.values())
        )
        n["left: of those albums, waiting for an edition"] += len(chosen.waits)
        n["left: single tracks"] += len(chosen.singles)
        offered = choosing.compilations(found, LIMITS, names)
        n["left: compilations offered"] += len(offered)
        for key, album in found["albums"].items():
            its = choosing.members(found, key, offered, names)
            its = choosing.once(found, sorted(f for f in its if f in found["files"]))
            for r in album["releases"].values():
                on = len(set(its) & set(r["files"]))
                over["editions shown with more songs than tracks"] += bool(
                    r["tracks"] and on > r["tracks"]
                )
    for what, many in n.items():
        print(f"  {many:7,}  {what}")
    print("  folders by their number of files, up to:", dict(sorted(sizes.items())))
    print("  ", dict(over))
