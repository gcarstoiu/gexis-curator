# SPDX-License-Identifier: GPL-3.0-or-later
"""What a folder of loose tracks holds (decisions 0128 and 0129), worked out from what was found
for each of them (loose.sorted_out) and the profile's limits: the albums among them and their
editions, the compilations their songs could be from instead, which files are one song, and which
songs are unsure. What Identify shows of it is in piles.py."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from typing import Any, NamedTuple

from .loose import AGAINST, Limits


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
    score = round(float(song["score"]) * 100)
    # One whose own title names another song is not sure up to a high score, whatever is asked.
    if song.get("against") and score < AGAINST:
        return True
    return score < limits.sure


def alike(found: Mapping[str, Any], key: str, names: Sequence[str]) -> list[list[str]]:
    """These files by the songs they are, as of one album: two on one track of a release of it are
    one song, and so are two known by a recording they share, unless that release has them apart.
    Files were told by the whole list of their recordings, which AcoustID needn't give alike for
    two files of a song: an album of 18 tracks was said to have 22 (George, 29 December 2026)."""
    releases = found["albums"][key]["releases"] if key in found["albums"] else ()
    spots: dict[str, dict[str, tuple[int, int]]] = {}
    mine = set(names)
    for release in releases:
        for change in found["changes"].get(release) or ():
            its = change.get("names") or {}
            if change["file"] in mine and its.get("track") is not None:
                at = (int(its.get("disc") or 1), int(its["track"]))
                spots.setdefault(change["file"], {})[release] = at
    head = {n: n for n in names}

    def of(name: str) -> str:
        while head[name] != name:
            name = head[name]
        return name

    by_spot: dict[tuple[str, tuple[int, int]], str] = {}
    by_recording: dict[str, list[str]] = {}
    for name in names:
        for spot in spots.get(name, {}).items():
            head[of(name)] = of(by_spot.setdefault(spot, name))
        for recording in (found["files"].get(name) or {}).get("recordings") or ():
            others = by_recording.setdefault(recording, [])
            for other in others:
                both = spots.get(name, {}).keys() & spots.get(other, {}).keys()
                if not both:  # else the release has said already
                    head[of(name)] = of(other)
            others.append(name)
    songs: dict[str, list[str]] = {}
    for name in names:
        songs.setdefault(of(name), []).append(name)
    return list(songs.values())


def on_it(songs: Sequence[Collection[str]], row: Mapping[str, Any]) -> int:
    """How many of these songs a release has, and never more than it has tracks."""
    files = set(row["files"])
    many = sum(1 for song in songs if not files.isdisjoint(song))
    return min(many, int(row["tracks"])) if row["tracks"] else many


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
    songs = alike(found, key, sorted(names))
    on = {r: on_it(songs, row) for r, row in rows.items()}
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
    songs = alike(found, key, sorted(names))
    rows = found["albums"][key]["releases"]
    return len(songs) >= limits.files and any(
        on_it(songs, rows[r]) >= rows[r]["tracks"] * limits.share for r in offered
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
        sure = sorted(f for f in its if not unsure(files[f], limits))
        there = said[key] or enough(found, limits, key, editions(found, key, its), sure)
        if len(alike(found, key, sure)) < limits.files or not there:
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
