# SPDX-License-Identifier: GPL-3.0-or-later
"""What Sort out offers of a folder of loose tracks (decision 0128), worked out from what was
found for each of them (loose.sorted_out) and the profile's limits: the albums among them and
their editions, the compilations their songs could be from instead, which songs are unsure, and
what is chosen until the user says otherwise."""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from typing import Any, NamedTuple

from .loose import Limits


class Choices(NamedTuple):
    """What becomes of a folder's songs: albums: a release each, with the songs that go to it;
    singles: of each other song the way it goes, and which album it is taken to be from; along:
    those taken along with the tags they have. Any other stays; waits: by their album, those that
    do until its edition is named."""

    albums: list[tuple[str, list[str]]]
    singles: dict[str, tuple[str, str]]
    along: list[str]
    waits: dict[str, list[str]]


def there(found: Mapping[str, Any], gone: Collection[str] = ()) -> list[str]:
    """The folder's files that are still to be sorted out."""
    return [n for n in sorted([*found["files"], *found["unknown"]]) if n not in gone]


def unsure(song: Mapping[str, Any], limits: Limits) -> bool:
    """Whether a song was recognised by its sound alone, and not well enough: one whose own
    tags name the same song is sure."""
    if song["how"] != "sound" or song["score"] is None or song["agrees"]:
        return False
    return round(float(song["score"]) * 100) < limits.sure


def same_as(found: Mapping[str, Any], names: Collection[str], gone: Collection[str]) -> list[str]:
    """Of these files, those that are the same song of the same album as one that went before, in
    the same format: they would get its name, and stay."""

    def song(n: str) -> tuple[Any, ...] | None:
        known = found["files"].get(n)
        if known is None:
            return None
        return (*known["recordings"], known["of"], os.path.splitext(n)[1].lower())

    went = {song(n) for n in gone} - {None}
    return [n for n in names if song(n) in went]


def once(found: Mapping[str, Any], names: Collection[str]) -> list[str]:
    """These songs, one file of each: a second file of the same doesn't make an album fuller."""
    seen: dict[tuple[str, ...], str] = {}
    for n in names:
        seen.setdefault(tuple(found["files"][n]["recordings"]) or (n,), n)
    return list(seen.values())


def members(
    found: Mapping[str, Any],
    key: str,
    offered: Collection[Mapping[str, Any]],
    names: Collection[str],
) -> set[str]:
    """The songs that can be from an album: a compilation's that is offered, else those taken to
    be from it, or that would be were they not from a compilation."""
    for each in offered:
        if each["album"] == key:
            return set(each["files"])
    files = found["files"]
    return {n for n in names if n in files and key in (files[n]["of"], files[n].get("own"))}


def editions(found: Mapping[str, Any], key: str, names: Collection[str]) -> list[str]:
    """The releases of an album these songs can be from, the best first: those their tags name,
    then those the most of them are on, then the ones they are the most of; of those alike, what
    music files are made from first, a CD or a download, and the earliest. One that lacks more
    than half of what another has isn't offered."""
    rows = found["albums"][key]["releases"]
    mine = once(found, sorted(names))
    on = {r: len(set(mine).intersection(row["files"])) for r, row in rows.items()}
    most = max(on.values(), default=0)
    tagged = Counter(found["files"][n].get("tagged") for n in names)

    def order(r: str) -> tuple[Any, ...]:
        row = rows[r]
        digital = any(m in row["media"] for m in ("CD", "Digital Media"))
        return (-tagged[r], -on[r], row["tracks"], not digital, row["date"], row["country"], r)

    return sorted((r for r in rows if on[r] and on[r] * 2 >= most), key=order)


def enough(
    found: Mapping[str, Any],
    limits: Limits,
    key: str,
    offered: Sequence[str],
    names: Collection[str],
) -> bool:
    """Whether an album is ticked to begin with: as many of its songs are there as the profile
    says, and as much of one of the editions offered."""
    mine = set(once(found, sorted(names)))
    rows = found["albums"][key]["releases"]
    return len(mine) >= limits.files and any(
        len(mine.intersection(rows[r]["files"])) >= rows[r]["tracks"] * limits.share
        for r in offered
    )


def compilations(
    found: Mapping[str, Any], limits: Limits, names: Collection[str]
) -> list[dict[str, Any]]:
    """The compilations, soundtracks and the like that are among the albums a folder's songs are
    from, or could be instead of their own: each with its songs, no song under two, and whether
    they are taken for their own albums' until the user says otherwise (own). One is offered
    from as many songs on as any album, where the share an album is ticked from is there or the
    songs' tags name it. The tags of one song naming its own album are enough to leave all to
    theirs, unless others name the compilation."""
    files = found["files"]
    mine = {n for n in names if n in files}
    on: dict[str, set[str]] = {}
    for key, album in found["albums"].items():
        if album["second"]:
            its = {f for r in album["releases"].values() for f in r["files"]} & mine
            if any(files[f]["of"] != key or files[f].get("own") for f in its):
                on[key] = its
    said = Counter(files[f]["of"] for f in mine if files[f]["said"])
    out: list[dict[str, Any]] = []
    while on:
        key = min(
            on, key=lambda k: (not said[k], -len(on[k]), found["albums"][k]["year"] or 9999, k)
        )
        its = on.pop(key)
        sure = once(found, sorted(f for f in its if not unsure(files[f], limits)))
        there = said[key] or enough(found, limits, key, editions(found, key, its), sure)
        if len(sure) < limits.files or not there:
            continue
        others = any(files[f]["said"] and files[f]["of"] != key for f in its)
        out.append({"album": key, "files": sorted(its), "own": others and not said[key]})
        on = {k: left for k, there in on.items() if (left := there - its)}
    return out


def by_default(
    found: Mapping[str, Any], limits: Limits, names: Collection[str], way: str
) -> Choices:
    """What is chosen until the user says otherwise: the albums enough of which is there become
    albums of their own, but one of several editions waits until the user names it; the other
    songs go this way; those unsure or not recognised stay. As sortOut.js has it in the
    browser: the two are to agree."""
    files = found["files"]
    live = [n for n in names if n in files and not unsure(files[n], limits)]
    at = {n: files[n]["of"] for n in live}
    offered = compilations(found, limits, names)
    out = Choices([], {}, [], {})
    apart: set[str] = set()

    def album(key: str, mine: Collection[str]) -> None:
        """An album of its own, if enough of it is there."""
        its = editions(found, key, members(found, key, offered, names))
        if not enough(found, limits, key, its, mine):
            return
        if len(its) > 1:
            out.waits[key] = sorted(mine)
            apart.update(mine)
        elif on := sorted(
            set(mine).intersection(found["albums"][key]["releases"][its[0]]["files"])
        ):
            out.albums.append((its[0], on))
            apart.update(on)

    for each in offered:
        its = [n for n in live if n in each["files"]]
        if each["own"]:
            at.update({n: files[n].get("own") or at[n] for n in its})
        elif its:
            album(each["album"], its)
    groups: dict[str, list[str]] = {}
    for n, key in at.items():
        if n not in apart:
            groups.setdefault(key, []).append(n)
    for key, mine in groups.items():
        if all(each["album"] != key for each in offered):
            album(key, mine)
    out.singles.update({n: (way, at[n]) for n in live if n not in apart})
    return out


def summary(
    found: Mapping[str, Any], limits: Limits, names: Collection[str] | None = None
) -> dict[str, Any]:
    """What Identify's row says of a folder looked at song by song, or of what is left of it."""
    names = there(found) if names is None else names
    known = [n for n in names if n in found["files"]]
    chosen = by_default(found, limits, names, "together")
    return {
        "albums": len({found["files"][n]["of"] for n in known}),
        "known": len(known),
        "files": len(names),
        "whole": len(chosen.albums) + len(chosen.waits),
        "unsure": sum(unsure(found["files"][n], limits) for n in known),
    }
