# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder of loose tracks as Identify's rows (decision 0129): each album among its songs is a
row like any other album's, and only what is on no album enough of which is there counts as
loose. Worked out from what was found for each song (loose.sorted_out), the profile's limits,
what the user said of it, and what the library has already.

Sort out had one sheet for all of a folder, and everything in the folder counted as loose, also
what had been copied. On George's server 3,621 of 4,163 such files were of 220 albums, most of
them whole (29 December 2026)."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .arranging import homes_of, natural
from .choosing import alike, compilations, editions, enough, on_it, unsure
from .loose import Limits, release_of

# The kinds of rows: an album enough of which is there; one the user is asked about, a
# compilation or one with less of it; songs an album in Library lacks; the whole folder, kept
# together as the user asked.
ALBUM, ASK, HOME, KEPT = "album", "ask", "home", "kept"
# How many of its files' names a row says.
NAMES = 8

# What the user said of a folder: loose, the albums that are none; right, the unsure songs that
# are what they sound like; asis, those taken along as they are; left, those left where they are;
# together, whether the folder stays one collection.
Says = Mapping[str, Any]
# Of each recording the library has, the release groups its files name.
Shelf = Mapping[str, Collection[str]]
# How good each file sounds (twice.Track.good), the more the better.
Sound = Mapping[str, tuple[int, ...]]


@dataclass
class Pile:
    """One row: the files that go, one for each song, and the second files of these (twice)."""

    kind: str
    key: str
    files: list[str]
    twice: dict[str, str] = field(default_factory=dict)
    release: str = ""
    # Every file of its songs, by the song: other releases of the album may have more of them.
    songs: list[list[str]] = field(default_factory=list)
    home: Mapping[str, Any] | None = None

    @property
    def names(self) -> list[str]:
        return sorted([*self.files, *self.twice], key=natural)


@dataclass
class Piles:
    rows: list[Pile] = field(default_factory=list)
    # The single songs, each with the album it is taken to be from; those taken along as they
    # are; and those the user is to look at.
    ready: dict[str, str] = field(default_factory=dict)
    asis: list[str] = field(default_factory=list)
    look: list[str] = field(default_factory=list)
    # Of these, the ones recognised that are on no track of their release after all: they can't
    # go as it.
    stray: list[str] = field(default_factory=list)
    # What stays: second files of single songs or of what went, each with the one it is; what
    # the library has already; and what the user left.
    twice: dict[str, str] = field(default_factory=dict)
    already: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)

    @property
    def singles(self) -> list[str]:
        """What the row of loose tracks is about."""
        return sorted([*self.ready, *self.asis, *self.look], key=natural)

    @property
    def to_do(self) -> int:
        """How many rows Identify has for it."""
        return len(self.rows) + bool(self.singles)

    def row(self, key: str) -> Pile | None:
        return next((r for r in self.rows if r.key == key), None)


def _best(song: Iterable[str], sound: Sound) -> str:
    """Of the files of one song, the one that goes: it plays, and sounds best."""
    return min(song, key=lambda n: ([-x for x in sound.get(n, ())], len(n), natural(n)))


def piled(
    found: Mapping[str, Any],
    limits: Limits,
    names: Collection[str],
    says: Says,
    shelf: Shelf,
    sound: Sound,
    lacking: Sequence[Mapping[str, Any]] = (),
    done: Mapping[str, str | None] | None = None,
) -> Piles:
    """The rows of what is left of a folder (names). lacking: the albums in Library that miss
    tracks (homes_of); done: the files that went before or are on their way, each with the album
    it went to as part of; "" for one that went elsewhere, and None where that isn't known."""
    files = found["files"]
    out = Piles(left=sorted(n for n in names if n in (says.get("left") or ())))
    names = [n for n in sorted(names) if n not in out.left]
    if says.get("together"):
        if names:
            out.rows.append(Pile(KEPT, KEPT, names))
        return out
    right, asis = set(says.get("right") or ()), set(says.get("asis") or ())
    out.asis = [n for n in names if n in asis]
    known = [
        n
        for n in names
        if n in files and n not in asis and (n in right or not unsure(files[n], limits))
    ]
    out.look = [n for n in names if n not in asis and n not in known]
    done = done or {}
    went = [n for n in sorted(done) if n in files]
    broken = set(says.get("loose") or ())
    single: list[str] = []

    def has(name: str, key: str = "") -> bool:
        """Whether the library has this song; on this album, if one is named."""
        of = [shelf[r] for r in files[name]["recordings"] if r in shelf]
        return any(key in groups for groups in of) if key else bool(of)

    def row(kind: str, key: str, mine: Sequence[str]) -> None:
        """An album's row; what of its songs is on another edition alone is single."""
        first = editions(found, key, mine)[0]
        on = set(found["albums"][key]["releases"][first]["files"])
        before = [n for n in went if key == (files[n]["of"] if done[n] is None else done[n])]
        pile = Pile(kind, key, [], release=first)
        for song in alike(found, key, [*before, *mine]):
            theirs = [n for n in song if n not in before]
            if len(theirs) < len(song):  # another file of it went
                out.twice.update({n: next(b for b in song if b in before) for n in theirs})
                continue
            if on.isdisjoint(theirs):
                single.extend(theirs)
                continue
            goes = _best(on.intersection(theirs), sound)
            pile.files.append(goes)
            pile.twice.update({n: goes for n in theirs if n != goes})
            pile.songs.append(theirs)
        if pile.files:
            out.rows.append(pile)

    at = {n: str(files[n]["of"]) for n in known}
    for each in compilations(found, limits, known):
        key, its = str(each["album"]), [n for n in each["files"] if n in at]
        if key in broken or each["own"]:
            at.update({n: str(files[n].get("own") or at[n]) for n in its})
            continue
        out.already += (there := [n for n in its if has(n, key)])
        for n in its:
            del at[n]
        if its := [n for n in its if n not in there]:
            said = any(files[n]["said"] and files[n]["of"] == key for n in its)
            sure = said and enough(found, limits, key, editions(found, key, its), its)
            row(ALBUM if sure else ASK, key, its)

    groups: dict[str, list[str]] = {}
    for n, key in at.items():
        groups.setdefault(key, []).append(n)
    missed = {str(album["release"]) for album in lacking}
    homes: list[str] = []
    for key, mine in groups.items():
        out.already += (there := [n for n in mine if has(n, key)])
        rest = [n for n in mine if n not in there]
        if missed.intersection(found["albums"][key]["releases"]):
            homes += rest  # the library has this album, and lacks some of it
        elif not rest:
            continue
        elif key in broken or len(alike(found, key, rest)) < limits.files:
            single += rest
        else:
            here = enough(found, limits, key, editions(found, key, rest), rest)
            row(ALBUM if here else ASK, key, rest)
    # One file of each song for a track that is missing, the best.
    candidates = alike(found, "", [*homes, *(n for n in single if not has(n))])
    best = {_best(song, sound): song for song in candidates}
    placed: set[str] = set()
    for home in homes_of(found, list(best), lacking):
        mine = [str(t["file"]) for t in home["tracks"]]
        twice = {n: goes for goes in mine for n in best[goes] if n != goes}
        placed.update(mine, twice)
        out.rows.append(Pile(HOME, f"home:{home['folder']}", mine, twice, home=home))
    none = found.get("none") or {}
    single = [n for n in [*homes, *single] if n not in placed]
    out.already += [n for n in single if has(n)]
    single = [n for n in single if not has(n)]
    # One file of a song, whichever of its albums each is taken to be from.
    for song in alike(found, "", [*went, *single]):
        theirs = [n for n in song if n not in went]
        goes = next((n for n in song if n in went), None) or _best(theirs, sound)
        out.twice.update({n: goes for n in theirs if n != goes})
        if goes not in theirs:
            continue
        key = at.get(goes) or str(files[goes]["of"])
        if goes in (none.get(release_of(found["albums"][key], goes)) or ()):
            out.look.append(goes)
            out.stray.append(goes)
        else:
            out.ready[goes] = key

    def order(pile: Pile) -> tuple[Any, ...]:
        """What is sure first; then as a shelf has it: by artist, year and title."""
        its = _title(found, pile)
        called = (str(its.get("artist") or "").casefold(), its.get("year") or 9999)
        return (pile.kind == ASK, *called, str(its.get("title") or ""), pile.key)

    out.rows.sort(key=order)
    return out


def _title(found: Mapping[str, Any], pile: Pile) -> dict[str, Any]:
    """What a row calls it."""
    if pile.kind == KEPT:
        return {}
    if pile.home is not None:
        return {k: pile.home.get(k) for k in ("title", "artist", "year")}
    album = found["albums"][pile.key]
    # A compilation, soundtrack or the like, as MusicBrainz calls it; or by various artists.
    kind = (album["kinds"] or ["Compilation"])[0] if album["second"] else None
    return {**{k: album[k] for k in ("title", "artist", "year")}, "type": kind}


def summed(found: Mapping[str, Any], piles: Piles, says: Says) -> dict[str, Any]:
    """What Identify's rows of a folder say, kept with its proposal: the lists are read often,
    and what was found is much. broken: the albums the user said are none, to be taken back."""
    broken = [k for k in says.get("loose") or () if k in found["albums"]]
    rows = []
    for pile in piles.rows:
        names = pile.names
        has = of = len(pile.files)
        if pile.release:
            row = found["albums"][pile.key]["releases"][pile.release]
            has, of = on_it(pile.songs, row), row["tracks"]
        rows.append(
            {
                "key": pile.key,
                "kind": pile.kind,
                **_title(found, pile),
                "has": has,
                "of": of,
                "files": len(names),
                "twice": len(pile.twice),
                "names": names[:NAMES],
            }
        )
    singles = piles.singles
    return {
        "piles": rows,
        "loose": {
            "files": len(singles),
            "ready": len(piles.ready) + len(piles.asis),
            "look": len(piles.look),
            "names": singles[:NAMES],
        }
        if singles
        else None,
        "broken": [{"key": k, "title": found["albums"][k]["title"]} for k in broken],
        "twice": len(piles.twice),
        "already": len(piles.already),
        "left": len(piles.left),
    }


def rows_of(loose: Mapping[str, Any] | None) -> int:
    """How many rows a folder of loose tracks has to do, by what is kept of it (summed); one
    looked at by an earlier version has its own."""
    if not loose or "piles" not in loose:
        return 1
    return len(loose["piles"]) + bool(loose["loose"])


def cards(found: Mapping[str, Any], pile: Pile) -> list[dict[str, Any]]:
    """The releases a row's album could be, the one it is taken for first."""
    names = [n for song in pile.songs for n in song]
    rows = found["albums"][pile.key]["releases"]
    return [
        {
            "release": r,
            "has": on_it(pile.songs, rows[r]),
            "of": rows[r]["tracks"],
            **{k: rows[r][k] for k in ("date", "country", "media", "says")},
        }
        for r in editions(found, pile.key, names)
    ]


def on_release(pile: Pile, found: Mapping[str, Any], release: str, sound: Sound) -> Pile:
    """The same row as of another release of its album."""
    on = set(found["albums"][pile.key]["releases"][release]["files"])
    out = Pile(pile.kind, pile.key, [], release=release, songs=pile.songs)
    for song in pile.songs:
        if there := on.intersection(song):
            goes = _best(there, sound)
            out.files.append(goes)
            out.twice.update({n: goes for n in song if n != goes})
    return out


def tracks(found: Mapping[str, Any], pile: Pile) -> list[dict[str, Any]] | None:
    """Each track of a row's release with the file that is it, and the second files of that; and
    the files that fit none of them, though the release has their recording. None while the
    release's tracks, or where these files are on it, aren't known."""
    listed = (found.get("lists") or {}).get(pile.release)
    spots = {}
    for change in found["changes"].get(pile.release) or ():
        names = change.get("names") or {}
        spots[change["file"]] = (int(names.get("disc") or 1), int(names.get("track") or 0))
    none = set((found.get("none") or {}).get(pile.release) or ())
    if not listed or any(n not in spots and n not in none for n in pile.files):
        return None
    of = {spots[n]: n for n in pile.files if n in spots}
    stray = [n for n in pile.files if n not in of.values()]
    return [
        {
            **{k: t[k] for k in ("disc", "track", "title", "artist")},
            "file": (file := of.get((t["disc"], t["track"]))),
            "twice": sorted((n for n, goes in pile.twice.items() if goes == file), key=natural),
        }
        for t in listed
    ] + [
        {"disc": 1, "track": None, "title": "", "artist": "", "file": n, "twice": []}
        for n in sorted(stray, key=natural)
    ]
