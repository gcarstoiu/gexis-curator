# SPDX-License-Identifier: GPL-3.0-or-later
"""What the worker keeps of the releases it looks at for a folder of loose tracks, as it asks
MusicBrainz anyway: their tracks, so that a group's files can be told from them by their names
(named.py), and what a release changes in the files that are called as its tracks, so that copying
a group needs nothing more. Never more than one more request for an album, and one for the files
called as its tracks."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, MutableMapping, Sequence
from typing import Any

from . import laid
from .choosing import editions, unsure
from .loose import Limits, changed, number_of
from .named import Names, Own
from .piles import album_of

Lookup = Callable[[Sequence[Any], str], Any]
Propose = Callable[[Any], dict[str, Any]]


def tracks_of(match: Any) -> list[dict[str, Any]]:
    """The tracks of a release as beets read it with some files, by disc and number: as
    found["lists"] has them."""
    every = (*match.mapping.values(), *match.extra_tracks)
    rows = [
        {
            "disc": int(t.medium or 1),
            "track": number_of(t),
            "title": t.title,
            "artist": t.artist,
            "recording": t.track_id,
            "length": t.length,
        }
        for t in every
    ]
    return sorted(rows, key=lambda r: (r["disc"], r["track"]))


def remembering(lookup: Lookup, seen: MutableMapping[str, list[dict[str, Any]]]) -> Lookup:
    """A look-up that leaves the tracks of every release it reads in seen."""

    def look(some: Sequence[Any], release: str) -> Any:
        match = lookup(some, release)
        if match is not None:
            seen[release] = tracks_of(match)
        return match

    return look


def _own(item: Any) -> Own:
    """What a file's own tags say."""

    def number(value: Any) -> int:
        try:
            return max(int(str(value or 0).split("/")[0]), 0)
        except ValueError:
            return 0

    return Own(
        str(item.get("title") or ""),
        str(item.get("artist") or ""),
        str(item.get("albumartist") or ""),
        str(item.get("album") or ""),
        number(item.get("track")),
        number(item.get("disc")),
        float(item.get("length") or 0),
    )


def _kept(found: dict[str, Any], release: str, made: Sequence[dict[str, Any]]) -> None:
    """What a release changes in some files, put with what it changes in others."""
    files = {c["file"] for c in made}
    old = [c for c in found["changes"].get(release) or [] if c["file"] not in files]
    found["changes"][release] = [*old, *made]


def _album(
    found: Mapping[str, Any],
    items: Mapping[str, Any],
    seen: Mapping[str, list[dict[str, Any]]],
    names: Names,
    key: str,
    group: Sequence[str],
    release: str,
    pool: Sequence[str],
    limits: Limits,
    lookup: Lookup,
    propose: Propose,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]] | None:
    """The tracks of the release an album is suggested as; what it changes in the album's files,
    and in the others that are called as its tracks; and which those are. None where it has no
    tracks, or where the album has one file only and names don't bring it to what the profile
    asks."""

    def of(name: str) -> Mapping[str, Any]:
        return found["files"].get(name) or {"recordings": []}

    def taken(some: Iterable[str]) -> dict[str, Any]:
        """These files, each a copy: a release's tags are given to them in memory, and the next
        look-up of the same file would take these for its own."""
        return {n: items[n].copy() for n in some}

    made: list[dict[str, Any]] = []
    have = {c["file"] for c in found["changes"].get(release) or []}
    if len(group) >= 2 and (release not in seen or not have.issuperset(group)):
        made += changed(taken(group), {n: of(n) for n in group}, release, lookup, propose)
    tracks = seen.get(release)
    if not tracks:
        return None
    now = {**found, "lists": dict(seen)}
    version = laid.of_release(laid.known(now, key) or [], release)
    if version is None:
        return None
    lay = laid.lay(now, [*group, *pool], version, {}, {}, names, album_of(found, key), release)
    if len(group) < 2 and len(group) + len(lay.named) < limits.files:
        return None
    # Those on a track the look-up didn't give them: by their names, or by the title they were
    # recognised as.
    spots = laid.spots(version, release)
    known = {
        c["file"]: [int(n.get("disc") or 1), int(n.get("track") or 0)]
        for c in [*(found["changes"].get(release) or []), *made]
        for n in [c.get("names") or {}]
    }
    mine = {*group, *lay.named}
    pairs = {
        f: spots[t]
        for t, f in enumerate(lay.on)
        if f is not None and f in mine and known.get(f) != spots[t]
    }
    if pairs:
        again = changed(taken(pairs), {n: of(n) for n in pairs}, release, lookup, propose, pairs)
        made = [*(c for c in made if c["file"] not in pairs), *again]
    return tracks, made, sorted(lay.named)


def completed(
    found: dict[str, Any],
    items: Mapping[str, Any],
    seen: Mapping[str, list[dict[str, Any]]],
    lookup: Lookup,
    propose: Propose,
    limits: Limits,
) -> dict[str, Any]:
    """found, with the tracks of the releases to be suggested (found["lists"]) and what these
    change in the files that are called as their tracks (found["called"], by the release). A
    release that can't be looked up is left out: that must not fail the folder. items: the files
    as they are, with their own tags."""
    files = found["files"]
    found["lists"] = lists = {}
    by_album: dict[str, list[str]] = {}
    for name, song in files.items():
        by_album.setdefault(str(song["of"]), []).append(name)
    size = Counter({k: len(v) for k, v in by_album.items()})
    names = Names({n: _own(item) for n, item in items.items()})
    for key, group in sorted(by_album.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        group = sorted(group)
        suggest = editions(found, key, group)
        if not suggest or (len(group) < 2 and suggest[0] not in seen):
            continue
        release = suggest[0]
        pool = [
            n
            for n in items
            if n not in group
            and not (
                n in files
                and (
                    (files[n]["said"] and files[n]["of"] != key)
                    or files[n]["how"] == "found"
                    or not (unsure(files[n], limits) or size[files[n]["of"]] < limits.files)
                )
            )
        ]
        kept = None
        try:
            kept = _album(
                found, items, seen, names, key, group, release, pool, limits, lookup, propose
            )
        except Exception:  # a busy service, or a release it doesn't give: its list is left out
            kept = None
        if kept is not None:
            lists[release] = kept[0]
            _kept(found, release, kept[1])
            if kept[2]:
                found.setdefault("called", {})[release] = kept[2]
    return found
