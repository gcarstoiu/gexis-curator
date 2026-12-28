# SPDX-License-Identifier: GPL-3.0-or-later
"""What Sort out offers of a folder of loose tracks (decision 0128), worked out from what was
found for each of them (loose.sorted_out) and the profile's limits: the albums among them and
their editions, the compilations their songs could be from instead, which songs are unsure, and
what is chosen until the user says otherwise."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping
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


def once(found: Mapping[str, Any], names: Collection[str]) -> list[str]:
    """These songs, one file of each: a second file of the same doesn't make an album fuller."""
    seen: dict[tuple[str, ...], str] = {}
    for n in names:
        seen.setdefault(tuple(found["files"][n]["recordings"]) or (n,), n)
    return list(seen.values())


def share_of(album: Mapping[str, Any], names: Collection[str]) -> float:
    """How much of an album these songs are, by the edition of which they are the most."""
    each = [
        len(set(names).intersection(r["files"])) / r["tracks"]
        for r in album["releases"].values()
        if r["tracks"]
    ]
    return max(each, default=0.0)


def editions(found: Mapping[str, Any], key: str, names: Collection[str]) -> list[str]:
    """The releases of an album these songs can be from, the best first: those their tags name,
    then those the most of them are on, then the ones they are the most of; of those alike, what
    music files are made from first, a CD or a download, and the earliest. One that lacks more
    than half of what another has isn't offered."""
    rows = found["albums"][key]["releases"]
    on = {r: len(set(names).intersection(row["files"])) for r, row in rows.items()}
    most = max(on.values(), default=0)
    tagged = Counter(found["files"][n].get("tagged") for n in names if n in found["files"])

    def order(r: str) -> tuple[Any, ...]:
        row = rows[r]
        digital = any(m in row["media"] for m in ("CD", "Digital Media"))
        return (-tagged[r], -on[r], row["tracks"], not digital, row["date"], row["country"], r)

    return sorted((r for r in rows if on[r] and on[r] * 2 >= most), key=order)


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
        enough = said[key] or share_of(found["albums"][key], sure) >= limits.share
        if len(sure) < limits.files or not enough:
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
    songs go this way; those unsure or not recognised stay."""
    files = found["files"]
    at = {n: files[n]["of"] for n in names if n in files and not unsure(files[n], limits)}
    for each in compilations(found, limits, names):
        for n in at.keys() & set(each["files"]):
            at[n] = (files[n].get("own") or at[n]) if each["own"] else each["album"]
    groups: dict[str, list[str]] = {}
    for n, key in at.items():
        groups.setdefault(key, []).append(n)
    out = Choices([], {}, [], {})
    for key, mine in groups.items():
        album = found["albums"][key]
        rest = mine
        each_once = once(found, mine)
        if len(each_once) >= limits.files and share_of(album, each_once) >= limits.share:
            offered = editions(found, key, mine)
            if len(offered) > 1:
                out.waits[key] = mine
                continue
            its = album["releases"][offered[0]]["files"]
            out.albums.append((offered[0], [n for n in mine if n in its]))
            rest = [n for n in mine if n not in its]
        out.singles.update({n: (way, key) for n in rest})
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
