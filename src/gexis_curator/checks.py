# SPDX-License-Identifier: GPL-3.0-or-later
"""The health report's checks (Phase 4; roadmap M10; the wiki's Plugin contract page, kind
report_check). They run in a library's worker, over the index as data, and only
read. Each is one section of the report, and a plugin's check is one more.

An album is a folder; one in disc folders is one album, its files named CD1/… (0076). A check
gets every album as {"folder", "cover", "files"}, each file as the index keeps it, and returns
findings: {"album": folder, "message": text}.
"""

from __future__ import annotations

import importlib
import logging
import re
import sys
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import PurePath
from typing import Any

from .plays import clock
from .slots import SlotClient
from .spelling import alone, apart, best, of_all

Album = Mapping[str, Any]
log = logging.getLogger(__name__)
Finding = dict[str, Any]
CORE = (
    ("title", "a title"),
    ("artist", "an artist"),
    ("album", "an album"),
    ("track", "a track number"),
)
_DISC_FOLDER = re.compile(r"^(cd|disc|disk)\s*\d+$", re.IGNORECASE)


def _readable(album: Album) -> list[Mapping[str, Any]]:
    return [f for f in album["files"] if not f.get("error")]


def _tags(album: Album, field: str) -> list[Any]:
    return [f["tags"].get(field) for f in _readable(album)]


def _common(values: Sequence[Any]) -> Any:
    present = [v for v in values if v not in (None, "")]
    return Counter(present).most_common(1)[0][0] if present else None


def _files(n: int) -> str:
    return f"{n} file" if n == 1 else f"{n} files"


def _albums(n: int) -> str:
    return f"{n} album" if n == 1 else f"{n} albums"


def _untagged(album: Album) -> bool:
    files = _readable(album)
    return bool(files) and all(not any(f["tags"].get(k) for k, _ in CORE) for f in files)


def untagged(albums: Sequence[Album]) -> list[Finding]:
    found = []
    for album in albums:
        if _untagged(album):
            files = _readable(album)
            formats = sorted({str(f.get("format") or "").upper() for f in files})
            found.append(
                {
                    "album": album["folder"],
                    "message": f"{_files(len(files))} · {', '.join(formats)}",
                }
            )
    return found


def missing(albums: Sequence[Album]) -> list[Finding]:
    found = []
    for album in albums:
        files = _readable(album)
        if not files or _untagged(album):
            continue
        parts = []
        for key, name in CORE:
            without = sum(1 for f in files if not f["tags"].get(key))
            if without == len(files):
                parts.append(f"no file has {name}")
            elif without:
                parts.append(f"{without} of {len(files)} without {name}")
        if parts:
            found.append({"album": album["folder"], "message": "; ".join(parts)})
    return found


def inconsistent(albums: Sequence[Album]) -> list[Finding]:
    """Files of one album that disagree on what the album is."""
    found = []
    fields = (
        ("album", "album names"),
        ("albumartist", "album artists"),
        ("year", "years"),
        ("mb_albumid", "MusicBrainz releases"),
    )
    for album in albums:
        parts = []
        for field, name in fields:
            values = sorted({str(v) for v in _tags(album, field) if v not in (None, "")})
            if len(values) > 1:
                shown = ", ".join(f"“{v}”" for v in values[:3]) + (
                    " and more" if len(values) > 3 else ""
                )
                parts.append(f"{len(values)} {name}: {shown}")
        if parts:
            found.append({"album": album["folder"], "message": "; ".join(parts)})
    return found


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except TypeError, ValueError:
        return 0


# Above these, a track's or a disc's number is none: a date, or what a program writes for none.
# Listing every number up to one took all the memory there was.
TRACKS, DISCS = 999, 99


def _capped(value: Any, most: int) -> int:
    number = _int(value)
    return number if 0 < number <= most else 0


def track_of(tags: Mapping[str, Any]) -> int:
    """A file's track number, 0 where it has none."""
    return _capped(tags.get("track"), TRACKS)


def disc_of(tags: Mapping[str, Any]) -> int:
    """A file's disc number, 0 where it has none."""
    return _capped(tags.get("disc"), DISCS)


# How many files of an album with a number that can't be one are named.
_ODD = 5


def _odd(album: Album) -> list[Finding]:
    """The files whose track or disc number can't be one, the first few by name."""
    said = [
        (f["name"], f"{f['name']}: its {what} number is {number}.")
        for f in _readable(album)
        for what, most in (("track", TRACKS), ("disc", DISCS))
        if (number := _int(f["tags"].get(what))) and not _capped(number, most)
    ]
    if len(said) > _ODD + 1:
        said[_ODD:] = [("", f"{len(said) - _ODD:,} more files have such a number.")]
    return [
        {"album": album["folder"], **({"file": name} if name else {}), "message": message}
        for name, message in said
    ]


def _listed(numbers: Sequence[int]) -> str:
    """The first five numbers of a report line."""
    return ", ".join(str(n) for n in numbers[:5]) + (" and more" if len(numbers) > 5 else "")


def _missing(word: str, numbers: Sequence[int]) -> str:
    return f"{word if len(numbers) == 1 else word + 's'} {_listed(numbers)} missing"


def tracks(albums: Sequence[Album]) -> list[Finding]:
    """Track numbers missing from the sequence, shared, or fewer files than the total says,
    and discs the files' own total names that none of them is on.

    Each disc's tracks are reported from 1, also on an album numbered straight through its
    discs, as beets does by default and some programs do, where disc 2 carries on from disc 1
    (rc.9 findings)."""
    found: list[Finding] = []
    for album in albums:
        files = _readable(album)
        found += _odd(album)
        numbered = [f for f in files if track_of(f["tags"])]
        if not numbered:
            continue
        # A file without a disc number, of an album in disc folders, is on its folder's.
        within = {f["name"].split("/")[0] for f in files if "/" in f["name"]}
        in_order = sorted(within, key=lambda name: (len(name), name))
        by_folder = {name: n for n, name in enumerate(in_order, 1)}
        discs: dict[int, list[Mapping[str, Any]]] = {}
        for f in numbered:
            its_folder = by_folder.get(f["name"].split("/")[0], 1)
            discs.setdefault(disc_of(f["tags"]) or its_folder, []).append(f)
        order = sorted(discs)
        numbers = {d: [track_of(f["tags"]) for f in discs[d]] for d in order}
        here = len({(d, n) for d in order for n in numbers[d]})
        said = _capped(_common([f["tags"].get("tracktotal") for f in numbered]), TRACKS)
        # Only files that carry disc numbers can say a disc is missing: without them every
        # file counts as disc 1.
        tagged = any(disc_of(f["tags"]) for f in numbered)
        disctotal = _common([f["tags"].get("disctotal") for f in numbered]) if tagged else 0
        disctotal = _capped(disctotal, DISCS)
        absent = [d for d in range(1, disctotal + 1) if d not in discs]
        several = len(order) > 1 or bool(absent)
        parts = []
        if absent:
            # The files' track total may be the album's or each disc's: past the highest
            # number of a disc here, nothing is listed, only the count.
            why = f": the files say {said} tracks, {here} are here" if said > here else ""
            parts.append(_missing("disc", absent) + why)
        top = max(n for d in order for n in numbers[d])
        straight = len(order) > 1 and all(
            min(numbers[b]) > max(numbers[a]) for a, b in pairwise(order)
        )
        # (disc, its numbers from 1, the number its tracks should reach, why)
        groups: list[tuple[int, list[int], int, str]] = []
        if straight and any(min(numbers[b]) > max(numbers[a]) + 1 for a, b in pairwise(order)):
            # A gap where two discs meet: where the first ends is unknown, so the files' own
            # numbers are reported, through the album.
            end = said if said > top and not absent else top
            why = f": the files say {said} tracks, {here} are here" if end > top else ""
            groups.append((0, [n for d in order for n in numbers[d]], end, why))
        elif straight:
            # Each disc carries on from the one before; the files' total, when higher than
            # the last number, is the album's.
            for d in order:
                offset = 0 if d == order[0] else min(numbers[d]) - 1
                mine = [n - offset for n in numbers[d]]
                end = max(mine)
                if d == order[-1] and said > top and not absent:
                    end = said - offset
                why = f": the files say {said} tracks, {here} are here" if end > max(mine) else ""
                groups.append((d, mine, end, why))
        else:
            for d in order:
                own = _capped(_common([f["tags"].get("tracktotal") for f in discs[d]]), TRACKS)
                end = own if own > max(numbers[d]) and not absent else max(numbers[d])
                why = (
                    f": the files say {own} tracks, {len(set(numbers[d]))} are here"
                    if end > max(numbers[d])
                    else ""
                )
                groups.append((d, numbers[d], end, why))
        for disc, mine, end, why in groups:
            where = f" on disc {disc}" if disc and several else ""
            counts = Counter(mine)
            for n in sorted(n for n, c in counts.items() if c > 1):
                parts.append(f"{counts[n]} files share track {n}{where}")
            gaps = [n for n in range(1, end + 1) if n not in counts]
            if gaps:
                parts.append(_missing("track", gaps) + where + why)
        unnumbered = sum(1 for f in files if not _int(f["tags"].get("track")))
        if unnumbered:
            parts.append(f"{unnumbered} of {len(files)} without a track number")
        if parts:
            found.append({"album": album["folder"], "message": "; ".join(parts)})
    return found


def _album_key(album: Album) -> tuple[str, str] | None:
    title = _common(_tags(album, "album"))
    artist = _common(_tags(album, "albumartist")) or _common(_tags(album, "artist"))
    if not title:
        return None
    return (str(artist or "").casefold().strip(), str(title).casefold().strip())


def _home(folder: str) -> str:
    """Disc folders (CD 1, Disc 2) belong to the album folder above them."""
    path = PurePath(folder)
    return str(path.parent) if _DISC_FOLDER.match(path.name) else folder


# Two files are one track when their lengths are within this many seconds of each other.
_SAME_LENGTH = 10.0


def _copies(one: Sequence[Mapping[str, Any]], other: Sequence[Mapping[str, Any]]) -> bool:
    """Whether two folders hold the same music, a track of one in the other too: the same
    disc, number and recording, or title where a file names no recording."""

    def spots(files: Sequence[Mapping[str, Any]]) -> dict[tuple[int, int], Mapping[str, Any]]:
        return {
            (disc_of(f["tags"]) or 1, track_of(f["tags"])): f for f in files if track_of(f["tags"])
        }

    there = spots(other)
    for spot, mine in spots(one).items():
        theirs = there.get(spot)
        if theirs is None:
            continue
        a, b = mine["tags"], theirs["tags"]
        ours, its = float(mine.get("length") or 0), float(theirs.get("length") or 0)
        if ours and its and abs(ours - its) > _SAME_LENGTH:
            continue
        if a.get("mb_trackid") and b.get("mb_trackid"):
            same = a["mb_trackid"] == b["mb_trackid"]
        else:
            title = str(a.get("title") or "").casefold().strip()
            same = bool(title) and title == str(b.get("title") or "").casefold().strip()
        if same:
            return True
    return False


def split(albums: Sequence[Album]) -> list[Finding]:
    """One album in more than one folder, by its MusicBrainz release or its artist and title:
    folders that hold different tracks of it. Folders holding the same tracks are copies,
    Duplicates' to list (decision 0087); put together, each track would be there twice."""
    groups: dict[Any, set[str]] = {}
    files: dict[tuple[Any, str], list[Mapping[str, Any]]] = {}
    for album in albums:
        release = _common(_tags(album, "mb_albumid"))
        key = ("release", release) if release else _album_key(album)
        if key is not None:
            groups.setdefault(key, set()).add(_home(album["folder"]))
            files.setdefault((key, _home(album["folder"])), []).extend(_readable(album))
    found = []
    for album in albums:
        release = _common(_tags(album, "mb_albumid"))
        key = ("release", release) if release else _album_key(album)
        home = _home(album["folder"])
        homes = {
            h
            for h in (groups.get(key, set()) if key is not None else set())
            if h == home or not _copies(files[(key, home)], files[(key, h)])
        }
        if len(homes) > 1:
            others = sorted(homes - {home})
            found.append(
                {
                    "album": album["folder"],
                    "message": "also in " + ", ".join(others),
                    # Every folder it is in, for Put together (Phase 12).
                    "folders": sorted(homes),
                }
            )
    return found


def unmatched(albums: Sequence[Album]) -> list[Finding]:
    found = []
    for album in albums:
        files = _readable(album)
        carrying = sum(1 for f in files if f["tags"].get("mb_albumid"))
        if files and carrying < len(files):
            found.append(
                {
                    "album": album["folder"],
                    "message": "none of its files"
                    if not carrying
                    else f"{carrying} of {len(files)} files",
                }
            )
    return found


def names(albums: Sequence[Album]) -> list[Finding]:
    """One MusicBrainz artist under several names, which players show as several artists."""
    ways: dict[str, dict[str, list[str]]] = {}
    known: Mapping[str, str] = {}
    for album in albums:
        known = album.get("known") or known
        credited = credits(album)
        if of_all(credited):
            continue
        for mbid, name in credited:
            if mbid and name:
                ways.setdefault(mbid, {}).setdefault(name, []).append(album["folder"])
    found = []
    for mbid, every in ways.items():
        spelt = alone(every, known.get(mbid, ""))
        if len(spelt) < 2:
            continue
        # As the artist's page has it (decision 0111).
        first = best(spelt, known.get(mbid, ""))
        others = sorted((n for n in spelt if n != first), key=lambda n: (-len(spelt[n]), n))
        said = [
            f"“{n}” on {len(spelt[n])}" + (f", apart by {why}" if (why := apart(first, n)) else "")
            for n in others
        ]
        found.append(
            {
                "album": spelt[others[0]][0],
                "title": first,
                "artist": mbid,
                "message": f"on {_albums(len(spelt[first]))} · " + " · ".join(said),
            }
        )
    return sorted(found, key=lambda f: str(f["title"]).casefold())


def artwork(albums: Sequence[Album]) -> list[Finding]:
    """A cover counts when it is embedded in every file and saved in the folder."""
    found = []
    for album in albums:
        files = _readable(album)
        if not files:
            continue
        embedded = sum(1 for f in files if f.get("images"))
        folder = album.get("cover")
        if embedded == len(files) and folder:
            continue
        if not embedded and not folder:
            message = "no cover in any file or in the folder"
        elif not embedded:
            message = f"in the folder ({folder}) but in no file"
        elif embedded < len(files):
            message = f"in {embedded} of {len(files)} files" + (
                "" if folder else ", none in the folder"
            )
        else:
            message = "in every file, none in the folder"
        found.append({"album": album["folder"], "message": message})
    return found


def faulty(f: Mapping[str, Any]) -> str:
    """What keeps a file from playing (decision 0113), or "" where nothing is known to."""
    wrong = f.get("wrong") or {}
    if f.get("error"):
        return str(wrong.get("why") or f["error"])
    return str(wrong.get("why") or "")


def told(f: Mapping[str, Any]) -> str:
    """What is said of a file that doesn't play: nothing of one that plays all the same, that
    the user said to leave, or that is to be looked at again."""
    wrong = f.get("wrong") or {}
    if not f.get("looked", True) and not f.get("error"):
        return ""
    return "" if wrong.get("plays") or wrong.get("left") else faulty(f)


def hurt(f: Mapping[str, Any]) -> str:
    """What is said of the damage in a file that plays all the same."""
    wrong = f.get("wrong") or {}
    if not wrong.get("small") or wrong.get("left") or not f.get("looked", True):
        return ""
    return str(wrong["why"])


def unplayable(albums: Sequence[Album]) -> list[Finding]:
    """Files that don't play, by how far they were looked at: their beginning and end as they
    are loaded, all of them by the health check."""
    found = []
    for album in albums:
        for f in album["files"]:
            if why := told(f):
                message = f"{f['name']}: {why}"
                found.append({"album": album["folder"], "file": f["name"], "message": message})
    return found


def flaws(albums: Sequence[Album]) -> list[Finding]:
    """Files that play though they are damaged (decision 0124): a moment skipped, a little of the
    end missing, or a checksum that is another."""
    return [
        {"album": album["folder"], "file": f["name"], "message": f"{f['name']}: {why}"}
        for album in albums
        for f in _readable(album)
        if (why := hurt(f))
    ]


def in_part(albums: Sequence[Album]) -> list[Finding]:
    """Files read without a part of them that couldn't be (scan.read_file), and which."""
    return [
        {
            "album": album["folder"],
            "file": f["name"],
            "message": f"{f['name']}: {' and '.join(parts)} can’t be read",
        }
        for album in albums
        for f in _readable(album)
        if (parts := (f.get("extra") or {}).get("unread"))
    ]


# How much shorter than on its release a track is told of: another edition's fades and gaps, and
# a length MusicBrainz has from a video, are less.
SHORTER = 20.0
SHARE = 0.9


def shorter(albums: Sequence[Album]) -> list[Finding]:
    """Tracks much shorter than on the release they were identified as: a file can be cut
    without a trace, as an MP3 that doesn't say how long it is. lengths: seconds, by recording."""
    found = []
    for album in albums:
        lengths = album.get("lengths") or {}
        for f in _readable(album):
            meant = float(lengths.get(str(f["tags"].get("mb_trackid") or "")) or 0)
            length = float(f.get("length") or 0)
            if not meant or not length or faulty(f):
                continue
            if meant - length >= SHORTER and length < SHARE * meant:
                message = f"{f['name']}: {clock(length)}, {clock(meant)} on its release"
                found.append({"album": album["folder"], "file": f["name"], "message": message})
    return found


def formats(albums: Sequence[Album]) -> list[Finding]:
    """Albums whose files are of more than one format: one put together from two copies, or
    converted in part. A folder of several albums' tracks isn't one."""
    found = []
    for album in albums:
        files = _readable(album)
        counts = Counter(str(f.get("format") or "").upper() for f in files if f.get("format"))
        if len(counts) < 2 or len({f["tags"].get("album") for f in files}) > 1:
            continue
        message = " · ".join(f"{_files(n)} {fmt}" for fmt, n in counts.most_common())
        found.append({"album": album["folder"], "message": message})
    return found


@dataclass(frozen=True)
class Check:
    section: str
    title: str
    about: str
    run: Callable[[Sequence[Album]], list[Finding]]


BUILT_IN = (
    Check("untagged", "Albums with no tags", "", untagged),
    Check(
        "missing",
        "Albums with tags missing",
        "Title, artist, album and track number, on every file.",
        missing,
    ),
    Check(
        "inconsistent",
        "Albums that disagree with themselves",
        "Files of one album that name a different album, album artist, year or release.",
        inconsistent,
    ),
    Check("tracks", "Albums with track numbers missing or shared", "", tracks),
    Check(
        "split",
        "Albums split across folders",
        "One album in more than one folder, by its release or its artist and title.",
        split,
    ),
    Check(
        "unmatched",
        "Albums without MusicBrainz IDs",
        "Albums whose files don't all name a MusicBrainz release.",
        unmatched,
    ),
    Check(
        "names",
        "Artists written in several ways",
        "One MusicBrainz artist under several names, which players show as several artists.",
        names,
    ),
    Check(
        "artwork",
        "Albums whose front cover isn’t in every file and in the folder",
        "A cover is whole when it is embedded in every file and saved in the folder. Home counts "
        "an album that has a cover in its files or its folder.",
        artwork,
    ),
    Check(
        "unreadable",
        "Files that don’t play",
        "Files that can’t be opened, stop early or are damaged inside. The Health check in "
        "Library plays every file whole; loading, their beginning and end.",
        unplayable,
    ),
    Check(
        "flaws",
        "Files that play, but are damaged",
        "Players skip a moment in them, a little of the end is missing, or a FLAC file no longer "
        "holds what was recorded. That can’t be repaired; a new copy from the original source "
        "would be whole. Loading looks only at each file’s first seconds and its end: the Health "
        "check in Library finds all of them.",
        flaws,
    ),
    Check(
        "parts",
        "Files read without a part of them",
        "A picture or a tag in the file is damaged, or the lyrics beside it can’t be opened. "
        "The file plays, and its album shows without that part.",
        in_part,
    ),
    Check(
        "shorter",
        "Tracks shorter than on their release",
        "By 20 seconds or more: cut without a trace, or another version of the track.",
        shorter,
    ),
    Check(
        "formats",
        "Albums in more than one format",
        "One album whose files are of several formats, as when two copies became one.",
        formats,
    ),
)


def summary(albums: Sequence[Album], sections: Mapping[str, list[Finding]]) -> dict[str, int]:
    """The figures the report's tiles show."""

    def flagged(section: str) -> int:
        return len({f["album"] for f in sections.get(section, [])})

    total = len(albums)
    return {
        "albums": total,
        "files": sum(len(a["files"]) for a in albums),
        "complete": total - flagged("untagged") - flagged("missing"),
        "matched": total - flagged("unmatched"),
        "untagged": flagged("untagged"),
        "no_cover": flagged("artwork"),
        "split": flagged("split"),
    }


def once(names: Sequence[str], ids: Sequence[str]) -> tuple[list[str], list[str]]:
    """An album's credited artists, by name and by MusicBrainz artist, each once and in order:
    some programs leave the same one in a file twice."""
    if len(names) == len(ids):
        pairs: dict[str, str] = {}
        for mbid, name in zip(ids, names, strict=True):
            pairs.setdefault(mbid, name)
        return list(pairs.values()), list(pairs)
    spelt: dict[str, str] = {}
    for name in names:
        spelt.setdefault(name.casefold(), name)
    return list(spelt.values()), list(dict.fromkeys(ids))


def credits(album: Mapping[str, Any]) -> list[tuple[str, str]]:
    """The album artists an album credits, each as (MusicBrainz artist, name), in order:
    every one its files list when they list several and agree (decision 0080), else the one
    MusicBrainz artist every readable file names."""
    tags = [f["tags"] for f in album["files"] if not f.get("error")]
    names = [str(t.get("albumartist") or "") for t in tags if t.get("albumartist")]
    common = max(set(names), key=names.count) if names else ""
    several = {tuple(t.get("mbartists") or ()) for t in tags}
    if len(several) == 1 and len(ids := list(next(iter(several)))) > 1:
        listed = {tuple(t.get("albumartists") or ()) for t in tags}
        each = list(next(iter(listed))) if len(listed) == 1 else []
        if len(each) != len(ids):
            each = [common] + [""] * (len(ids) - 1)
        each, ids = once(each, ids)
        return list(zip(ids, each, strict=True))
    single = {str(t.get("mb_albumartistid") or "") for t in tags}
    mbid = single.pop() if len(single) == 1 else ""
    return [(mbid, common)] if mbid else []


def release_of(album: Mapping[str, Any]) -> str:
    """The MusicBrainz release an album's files name, when they all name one."""
    found = {str(f["tags"].get("mb_albumid") or "") for f in album["files"] if not f.get("error")}
    return found.pop() if len(found) == 1 else ""


def describe(album: Album) -> dict[str, Any]:
    """How the screens name an album: its most common title and artist, else its folder;
    and what the Library page shows and sorts by (Phase 12)."""
    files = _readable(album)
    formats = sorted({str(f.get("format") or "").upper() for f in files if f.get("format")})
    year = _common(_tags(album, "year"))
    title = _common(_tags(album, "album"))
    return {
        "title": title or PurePath(album["folder"]).name or album["folder"] or "(top folder)",
        # Whether that is what its files say, or the folder's name in place of it.
        "titled": bool(title),
        "artist": _common(_tags(album, "albumartist")) or _common(_tags(album, "artist")) or "",
        "files": len(album["files"]),
        "formats": formats,
        "year": int(year) if year else None,
        "genre": _common(_tags(album, "genre")) or "",
        "seconds": round(sum(float(f.get("length") or 0) for f in files)),
        "matched": bool(files) and all(f["tags"].get("mb_albumid") for f in files),
        "embedded": sum(1 for f in files if f.get("images")),
        "art": next((a for f in files if (a := (f.get("extra") or {}).get("art"))), ""),
        "unreadable": len(album["files"]) - len(files),
        # Those that can be read and don't play, and whether each was played whole (0113).
        "wrong": sum(1 for f in files if told(f)),
        "played": bool(files) and all(f.get("played") for f in files),
        **_for_filters(files, formats),
        # Whom its files credit and the release they name, for the artists (decision 0080):
        # read from every file of the library each time, the screens waited (rc.23 findings).
        "credits": credits(album),
        "release": release_of(album),
    }


# Formats that keep every bit of the recording (mediafile's names, upper case).
LOSSLESS = frozenset({"FLAC", "ALAC", "WAV", "AIFF", "APE", "WV", "DSF"})


# What an album's summary keeps for the service alone: left out of what the screens and the
# report get.
INSIDE = ("unlyriced", "voiceless", "credits", "release", "titled", "naming")


def shown(named: Mapping[str, Any]) -> dict[str, Any]:
    """An album's summary without what only the service reads."""
    return {k: v for k, v in named.items() if k not in INSIDE}


def _for_filters(files: list[Mapping[str, Any]], formats: list[str]) -> dict[str, Any]:
    """What the Library's filters and artist pages read (decision 0053). The counts from
    each file's extra facts hold only once every file has been read with them ("read")."""
    extras = [f.get("extra") for f in files]
    known = [e for e in extras if e]
    lossless = bool(formats) and all(f in LOSSLESS for f in formats)
    lossy = bool(formats) and not any(f in LOSSLESS for f in formats)
    hires = lossless and any(
        int(e.get("bitdepth") or 0) > 16 or int(e.get("samplerate") or 0) > 48000 for e in known
    )
    artists = sorted({str(f["tags"]["artist"]) for f in files if f["tags"].get("artist")})
    # The album artists most of its files credit, when they credit several (decision 0062).
    credits = Counter(
        tuple(f["tags"]["albumartists"]) for f in files if f["tags"].get("albumartists")
    )
    # And their MusicBrainz artists, in the same order (decision 0080).
    ids = Counter(tuple(f["tags"]["mbartists"]) for f in files if f["tags"].get("mbartists"))
    names, mbids = once(
        credits.most_common(1)[0][0] if credits else (), ids.most_common(1)[0][0] if ids else ()
    )
    return {
        "albumartist": _common(_tags({"files": files}, "albumartist")) or "",
        "albumartists": names,
        "mbartists": mbids,
        "artists": artists[:30],
        "mbartist": _common(_tags({"files": files}, "mb_albumartistid")) or "",
        "releasegroup": _common(_tags({"files": files}, "mb_releasegroupid")) or "",
        "quality": (
            "hi-res"
            if hires
            else "lossless"
            if lossless
            else "lossy"
            if lossy
            else "mixed"
            if formats
            else ""
        ),
        "read": bool(files) and len(known) == len(files),
        "lyrics": {
            state: sum(1 for e in known if e.get("lyrics") == state)
            for state in ("synced", "plain")
        },
        # The read files without lyrics, and those the sound analysis heard no voice in, by
        # name: the Library's lyrics filters (rc.10 findings).
        "unlyriced": [
            str(f["name"])
            for f, e in zip(files, extras, strict=True)
            if e and e.get("lyrics") not in ("synced", "plain")
        ],
        "voiceless": [
            str(f["name"])
            for f, e in zip(files, extras, strict=True)
            if e
            and isinstance(e.get("mood"), list)
            and any(str(m).strip().lower() == "instrumental" for m in e["mood"])
        ],
        "bpm": sum(1 for e in known if e.get("bpm")),
        "key": sum(1 for e in known if e.get("key")),
        "mood": sum(1 for e in known if e.get("mood")),
        # Files with tags other programs left (decision 0056), known once every file was
        # read since they were looked for.
        "old": sum(1 for e in known if e.get("old")),
        "old_read": bool(files) and len(known) == len(files) and all("old" in e for e in known),
        # What Home's facts open in the Library (decision 0056): the values its files have.
        "rates": sorted({int(e.get("samplerate") or 0) for e in known} - {0}),
        "depths": sorted({int(e.get("bitdepth") or 0) for e in known} - {0}),
        "bands": sorted(
            {
                band(int(e["bitrate"]))
                for f, e in zip(files, extras, strict=True)
                if e and e.get("bitrate") and str(f.get("format") or "").upper() not in LOSSLESS
            }
        ),
        "bpms": sorted(
            {int(e["bpm"]) for e in known if isinstance(e.get("bpm"), int) and e["bpm"]}
        )[:60],
        "keys": sorted(
            {str(e["key"]) for e in known if isinstance(e.get("key"), str) and e["key"]}
        ),
        "moods": sorted(
            {
                str(m).strip().capitalize()
                for e in known
                if isinstance(e.get("mood"), list)
                for m in e["mood"]
            }
        ),
    }


def band(bitrate: int) -> str:
    """A lossy file's bit rate, in the four bands Home counts (decision 0056)."""
    kbps = bitrate // 1000
    if kbps >= 315:
        return "320 kbps"
    if kbps >= 250:
        return "256 kbps"
    if kbps >= 192:
        return "192 to 249 kbps"
    return "Under 192 kbps"


def _plugin_check(plugin: Mapping[str, Any]) -> Any:
    """A report_check plugin: its folder joins the import path, and its entry class is
    made with its settings (the wiki's Plugin contract page, as built in Phase 4)."""
    if plugin["path"] not in sys.path:
        sys.path.insert(0, plugin["path"])
    module, _, name = plugin["entry"].partition(":")
    return getattr(importlib.import_module(module), name)(dict(plugin["settings"]))


def _run(check: Check, albums: Sequence[Album]) -> list[Finding]:
    """A check over the albums; where it fails, over each on its own, and an album it fails on
    is listed as one that couldn't be checked, not left out."""
    try:
        return check.run(albums)
    except Exception:
        log.exception("The check %s failed", check.section)
    out: list[Finding] = []
    for album in albums:
        try:
            out += check.run([album])
        except Exception:
            out.append({"album": str(album["folder"]), "message": "The curator couldn’t check it."})
    return out


def report(_subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """The report unit: every built-in check, then every switched-on report_check plugin.
    A check that fails is listed with its error; the others still run."""
    albums: list[dict[str, Any]] = params["albums"]
    for album in albums:
        album["known"] = params.get("known") or {}
    sections: list[dict[str, Any]] = []
    found: dict[str, list[Finding]] = {}
    for check in BUILT_IN:
        findings = _run(check, albums)
        found[check.section] = findings
        sections.append(
            {
                "section": check.section,
                "title": check.title,
                "about": check.about,
                "source": "built in",
                "findings": findings,
                "error": None,
            }
        )
    for plugin in params.get("plugins", []):
        entry: dict[str, Any] = {
            "section": f"plugin:{plugin['id']}",
            "title": plugin["name"],
            "about": "",
            "source": plugin["name"],
            "findings": [],
            "error": None,
        }
        try:
            check = _plugin_check(plugin)
            entry["title"] = str(getattr(check, "title", plugin["name"]))
            entry["about"] = str(getattr(check, "about", ""))
            entry["findings"] = [
                {"album": str(f["album"]), "message": str(f["message"])}
                for f in check.report(albums)
            ]
        except Exception as error:  # a plugin's failure is shown, never taken for no findings
            entry["error"] = f"{type(error).__name__}: {error}"
        sections.append(entry)
    named = {f["album"] for s in sections for f in s["findings"]}
    return {
        "summary": summary(albums, found),
        "sections": sections,
        "albums": {a["folder"]: shown(describe(a)) for a in albums if a["folder"] in named},
    }
