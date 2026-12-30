# SPDX-License-Identifier: GPL-3.0-or-later
"""A mixed folder as groups of files (decisions 0129 and 0130): the files of each album among
them, and the single songs, on no album enough of which is there. Worked out from what was
found for each song (loose.sorted_out), the profile's limits, what the user said, and what the
library has already.

What an album's files are from is suggested, and the user's to change until they are copied:
the album, the version of it, and which file is which track. A group the user changed keeps its
files, whatever else is copied or found meanwhile (says["groups"], by its key):

- files: its own;
- home: of tracks an album in Library lacks, which album that is;
- kind: what it was as it was changed first, by which it keeps its place in the list;
- album: what they are from instead, or OWN: each from its own album;
- release: the one of it, where another than the best was chosen;
- puts: of each version, the files put on its tracks by hand (laid.Put);
- more: the albums the user looked for."""

from __future__ import annotations

import zlib
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import laid
from .arranging import homes_of, natural
from .choosing import alike, compilations, editions, enough, unsure
from .laid import Sound, Version, best
from .loose import Limits, release_of

# The kinds of groups: an album enough of which is there; one with less of it, or a compilation
# the songs' tags don't name; songs an album in Library lacks; an album's songs that go each to
# its own; the whole folder, kept together as the user asked.
ALBUM, ASK, HOME, OWN, KEPT = "album", "ask", "home", "own", "kept"
# How many other albums a group's files are said to be on.
OTHERS = 3

# What the user said of a folder: groups, what was changed of one (above); single, the files
# that are single songs; right, the unsure songs that are what they sound like; asis, those
# taken along as they are; left, those left where they are; to, where a single song goes; way,
# where all others do; together, whether the folder stays one collection. And loose, of version
# 0.1.0-rc.36, the albums that are none.
Says = Mapping[str, Any]
# Of each recording the library has, the release groups its files name.
Shelf = Mapping[str, Collection[str]]


@dataclass
class Pile:
    """One group: the files that go, one for each song, the second files of these (twice), and
    those on no track of the release (rest)."""

    kind: str
    key: str
    files: list[str]
    twice: dict[str, str] = field(default_factory=dict)
    release: str = ""
    # Every file of its songs, by the song: other releases of the album may have more of them.
    songs: list[list[str]] = field(default_factory=list)
    home: Mapping[str, Any] | None = None
    rest: list[str] = field(default_factory=list)
    # The album they are taken to be from, if it isn't the one the group is known by.
    album: str = ""
    # The release's version, and the file on each of its tracks, once these are known.
    version: Version | None = None
    on: list[str | None] = field(default_factory=list)
    # Of songs that go each to its own album, which one that is.
    own: dict[str, str] = field(default_factory=dict)

    @property
    def names(self) -> list[str]:
        return sorted([*self.files, *self.twice, *self.rest], key=natural)

    @property
    def of(self) -> str:
        return self.album or self.key

    def tracks(self, found: Mapping[str, Any]) -> int:
        """How many tracks its release has."""
        if self.version is not None:
            return len(self.version["tracks"])
        if self.release:
            return int(found["albums"][self.of]["releases"][self.release]["tracks"])
        return len(self.files)

    def has(self, found: Mapping[str, Any]) -> int:
        """How many of these are there."""
        return min(len(self.files), self.tracks(found) or len(self.files))

    def whole(self, found: Mapping[str, Any]) -> bool:
        """Whether every track is there, and every file is one: nothing to ask about it."""
        if self.kind not in (ALBUM, ASK) or self.rest:
            return False
        return bool(self.files) and len(self.files) == self.tracks(found)

    def pairs(self) -> dict[str, list[int]] | None:
        """Which track each file is, by the disc and the number on it, once that is known."""
        if self.version is None:
            return None
        spots = laid.spots(self.version, self.release)
        return {f: spots[t] for t, f in enumerate(self.on) if f is not None}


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
        """How many Identify has to do of it: one, while any of it is left."""
        return int(bool(self.rows or self.singles))

    def row(self, key: str) -> Pile | None:
        return next((r for r in self.rows if r.key == key), None)


def _suits(found: Mapping[str, Any], pile: Pile, versions: Sequence[Version], sound: Sound) -> str:
    """The release a group is taken to be until the user names one: the one its files' tags
    name; else of the version the most of them are on, that they are the most of; and of its
    releases what music files are made from first, a CD or a download, and the earliest."""
    names = [n for n in pile.names if n in found["files"]]
    tagged = [found["files"][n].get("tagged") for n in names]
    every = {r["release"]: (v, r) for v in versions for r in v["releases"]}
    if pile.key in found["albums"] and not pile.album:
        first = next((r for r in editions(found, pile.key, names) if r in every), None)
        if first in tagged:
            return str(first)
    has = {
        id(v): sum(f is not None for f in laid.lay(found, names, v, {}, sound).on) for v in versions
    }

    def order(release: str) -> tuple[Any, ...]:
        version, r = every[release]
        digital = any(m in r["media"] for m in ("CD", "Digital Media"))
        many = len(version["tracks"])
        return (-tagged.count(release), -has[id(version)], many, not digital, r["date"], release)

    return str(min(every, key=order))


def own_of(found: Mapping[str, Any], name: str, key: str) -> str:
    """The album a song of a compilation (key) is from by itself: that one where it is on no
    album but such."""
    song, albums = found["files"][name], found["albums"]
    own = str(song.get("own") or song["of"])
    here = key in albums and any(name in r["files"] for r in albums[key]["releases"].values())
    return key if here and albums[own]["second"] else own


def _taken_for(
    found: Mapping[str, Any], pile: Pile, claim: Mapping[str, Any], sound: Sound
) -> None:
    """A group's files as of the album and the release they are taken for (claim), or the best
    one: those on its tracks go."""
    names = pile.names
    versions = ((found.get("versions") or {}).get(pile.of) or {}).get("versions")
    asked = claim.get("release") or ""
    if versions:
        if laid.of_release(versions, asked) is None:
            asked = _suits(found, pile, versions, sound)
        version = laid.of_release(versions, asked)
        assert version is not None
        put = (claim.get("puts") or {}).get(version["id"]) or {}
        on, twice, rest = laid.lay(found, names, version, put, sound)
        pile.release, pile.version, pile.on = asked, version, on
        pile.files, pile.twice, pile.rest = [f for f in on if f is not None], twice, rest
        return
    # Not looked at yet: by the releases found for each of its songs.
    rows = found["albums"][pile.of]["releases"]
    suits = editions(found, pile.of, [n for n in names if n in found["files"]])
    pile.release = asked if asked in rows else (suits or [found["albums"][pile.of]["first"]])[0]
    here = set(rows[pile.release]["files"])
    pile.files, pile.twice, pile.rest = [], {}, []
    for song in pile.songs:
        if not (there := here.intersection(song)):
            pile.rest += song
            continue
        goes = best(there, sound)
        pile.files.append(goes)
        pile.twice.update({n: goes for n in song if n != goes})


def piled(
    found: Mapping[str, Any],
    limits: Limits,
    names: Collection[str],
    says: Says,
    shelf: Shelf,
    sound: Sound,
    lacking: Sequence[Mapping[str, Any]] = (),
    done: Mapping[str, str | None] | None = None,
    after: Collection[str] = (),
    second: Mapping[str, str] | None = None,
) -> Piles:
    """The groups of what is left of a folder (names). lacking: the albums in Library that miss
    tracks (homes_of); done: the files that went before or are on their way, each with the album
    it went to as part of; "" for one that went elsewhere, and None where that isn't known.
    after: those that fitted no track as their group went, single songs since; second: the second
    files of what went, each with the one it is."""
    files = found["files"]
    out = Piles(left=sorted(n for n in names if n in (says.get("left") or ())))
    out.twice = {n: goes for n, goes in (second or {}).items() if n in names and n not in out.left}
    names = [n for n in sorted(names) if n not in out.left and n not in out.twice]
    if says.get("together"):
        if names:
            out.rows.append(Pile(KEPT, KEPT, names))
        return out
    apart = {*(says.get("single") or ()), *after}
    claims: dict[str, Mapping[str, Any]] = {}
    mine_of: dict[str, list[str]] = {}
    for key, claim in (says.get("groups") or {}).items():
        its = [n for n in claim["files"] if n in names and n not in apart]
        known_as = claim.get("album") or key
        if its and (known_as == OWN or laid.album(found, known_as) is not None):
            claims[key], mine_of[key] = claim, its
    claimed = {n for its in mine_of.values() for n in its}
    names = [n for n in names if n not in claimed]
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
        """An album's files, but for the second files of what went."""
        before = [n for n in went if key == (files[n]["of"] if done[n] is None else done[n])]
        pile = Pile(kind, key, [])
        for song in alike(found, key, [*before, *mine]):
            theirs = [n for n in song if n not in before]
            if len(theirs) < len(song):  # another file of it went
                out.twice.update({n: next(b for b in song if b in before) for n in theirs})
                continue
            pile.songs.append(theirs)
            pile.rest += theirs
        if pile.songs:
            out.rows.append(pile)

    def own(name: str) -> str:
        """The album a song is from where it isn't a compilation's."""
        return str(files[name].get("own") or files[name]["of"])

    at = {n: str(files[n]["of"]) for n in known if n not in apart}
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
    for pile in [r for r in out.rows if r.key in claims]:
        # Of an album the user has at hand, songs that came since are its too.
        out.rows.remove(pile)
        mine_of[pile.key] += pile.names
    for key, its in mine_of.items():
        if claims[key].get("album") != OWN:
            album = str(claims[key].get("album") or "")
            its_songs = alike(found, album or key, sorted(its, key=natural))
            pile = Pile(ALBUM, key, [], songs=its_songs, rest=its, album=album)
            out.rows.append(pile)
            continue
        out.already += [n for n in its if n in files and has(n)]
        new = [n for n in its if n not in out.already]
        clear = [n for n in new if n in files and (n in right or not unsure(files[n], limits))]
        out.look += [n for n in new if n not in clear]
        pile = Pile(OWN, key, [], songs=alike(found, "", clear), home=claims[key].get("home"))
        for some in pile.songs:
            pile.files.append(goes := best(some, sound))
            pile.twice.update({n: goes for n in some if n != goes})
            pile.own[goes] = own_of(found, goes, key)
        if pile.files:
            out.rows.append(pile)
    for pile in out.rows:
        if pile.kind != OWN:
            _taken_for(found, pile, claims.get(pile.key) or {}, sound)
    single += [n for n in known if n in apart]
    # One file of each song for a track that is missing, the best.
    could = [n for n in single if not has(n) and n not in apart]
    candidates = alike(found, "", [*homes, *could])
    better = {best(song, sound): song for song in candidates}
    placed: set[str] = set()
    for home in homes_of(found, list(better), lacking):
        mine = [str(t["file"]) for t in home["tracks"]]
        twice = {n: goes for goes in mine for n in better[goes] if n != goes}
        placed.update(mine, twice)
        key = f"home:{home['folder']}"
        # Others of that album's are another group, where the user has some at hand already.
        key += ":more" if key in claims else ""
        out.rows.append(Pile(HOME, key, mine, twice, home=home))
    none = found.get("none") or {}
    single = [n for n in [*homes, *single] if n not in placed]
    out.already += [n for n in single if has(n)]
    single = [n for n in single if not has(n)]
    # One file of a song, whichever of its albums each is taken to be from.
    for song in alike(found, "", [*went, *single]):
        theirs = [n for n in song if n not in went]
        goes = next((n for n in song if n in went), None) or best(theirs, sound)
        out.twice.update({n: goes for n in theirs if n != goes})
        if goes not in theirs:
            continue
        key = at.get(goes) or own(goes)
        if goes in (none.get(release_of(found["albums"][key], goes)) or ()):
            out.look.append(goes)
            out.stray.append(goes)
        else:
            out.ready[goes] = key

    def order(pile: Pile) -> tuple[Any, ...]:
        """The whole ones first, those with only a little last; then as a shelf has them: by
        artist, year and title. One the user changed stays where it was."""
        mine = pile.key in claims and pile.key in found["albums"]
        its = called(found, pile.key) if mine else titled(found, pile)
        by = (str(its.get("artist") or "").casefold(), its.get("year") or 9999)
        little = (claims[pile.key].get("kind") if mine else pile.kind) == ASK
        return (not pile.whole(found), little, *by, str(its.get("title") or ""), pile.key)

    out.rows.sort(key=order)
    return out


def marked(pile: Pile) -> int:
    """A group as it is shown: what it is asked to be written as has to be the same."""
    where = sorted((pile.pairs() or {f: [] for f in pile.files}).items())
    home = [(t["file"], t["disc"], t["track"]) for t in (pile.home or {}).get("tracks") or []]
    return zlib.crc32(repr([pile.kind, pile.release, where, home]).encode())


def titled(found: Mapping[str, Any], pile: Pile) -> dict[str, Any]:
    """What a group is called: its album."""
    if pile.kind == KEPT:
        return {}
    if pile.home is not None:
        return {k: pile.home.get(k) for k in ("title", "artist", "year")}
    return called(found, pile.of) if laid.album(found, pile.of) else {}


def called(found: Mapping[str, Any], key: str) -> dict[str, Any]:
    """An album by its key: its names, and what sort it is where it isn't an artist's own."""
    album = laid.album(found, key) or {}
    # A compilation, soundtrack or the like, as MusicBrainz calls it; or by various artists.
    kind = (album.get("kinds") or ["Compilation"])[0] if album.get("second") else None
    return {**{k: album.get(k) for k in ("title", "artist", "year")}, "type": kind}


def summed(found: Mapping[str, Any], piles: Piles) -> dict[str, Any]:
    """What Identify says of a folder, kept with its proposal: the lists are read often, and
    what was found is much."""
    singles = piles.singles
    return {
        "piles": [
            {
                "key": pile.key,
                "kind": pile.kind,
                **titled(found, pile),
                "has": pile.has(found),
                "of": pile.tracks(found),
                "files": len(pile.names),
                "twice": len(pile.twice),
                "whole": pile.whole(found),
                "mark": marked(pile),
            }
            for pile in piles.rows
        ],
        "loose": {
            "files": len(singles),
            "ready": len(piles.ready) + len(piles.asis),
            "look": len(piles.look),
        }
        if singles
        else None,
        "twice": len(piles.twice),
        "already": len(piles.already),
        "left": len(piles.left),
    }


def rows_of(loose: Mapping[str, Any] | None) -> int:
    """How many Identify has to do of a mixed folder, by what is kept of it (summed): one while
    any of it is left; one looked at by an earlier version has its own."""
    if not loose or "piles" not in loose:
        return 1
    return int(bool(loose["piles"] or loose["loose"]))


def said_since(detail: Mapping[str, Any], done: Mapping[str, Any]) -> dict[str, Any]:
    """What is kept of what was said of a folder as it is identified again (says, after): of the
    jobs that are told no longer (done), as music that was moved is gone from it, the files that
    stayed are single songs for good."""
    says, after = dict(detail.get("says") or {}), dict(detail.get("after") or {})
    before = {str(job) for job in (detail.get("done") or {}).values()}
    single = set(says.get("single") or ())
    for job in before - {str(j) for j in done.values()}:
        stayed = after.pop(job, None) or {}
        single |= {*(stayed.get("rest") or ()), *(stayed.get("twice") or ())}
    says |= {"single": sorted(single)} if single else {}
    return {k: v for k, v in (("says", says), ("after", after)) if v}


# A group opened ---------------------------------------------------------------------------


def _on(found: Mapping[str, Any], names: Sequence[str], key: str, sound: Sound) -> int:
    """How many of these files are an album's: of the release that has the most of them."""
    if looked := (found.get("versions") or {}).get(key):
        lays = [laid.lay(found, names, v, {}, sound) for v in looked["versions"]]
        return max(len(names) - len(each.rest) for each in lays)
    songs = alike(found, key, names)
    rows = found["albums"][key]["releases"].values()
    return max(sum(len(s) for s in songs if not set(r["files"]).isdisjoint(s)) for r in rows)


def could_be(
    found: Mapping[str, Any], pile: Pile, more: Sequence[str], sound: Sound
) -> list[dict[str, Any]]:
    """The albums a group's files could be from: the one it is known by, others that half of
    them are on too, and those the user looked for (more); each with how many of them it has."""
    names = pile.names
    first = [pile.key] if pile.key in found["albums"] else []
    sought = [k for k in more if k not in first and laid.album(found, k)]
    has = {
        k: _on(found, names, k, sound)
        for k in found["albums"]
        if k not in (*first, *sought)
        and any(
            not set(names).isdisjoint(r["files"]) for r in found["albums"][k]["releases"].values()
        )
    }
    others = sorted(
        (k for k, n in has.items() if n > 1 and n * 2 >= len(names)),
        key=lambda k: (-has[k], found["albums"][k]["year"] or 9999, k),
    )
    return [
        {"album": k, **called(found, k), "has": has.get(k) or _on(found, names, k, sound)}
        for k in dict.fromkeys([*first, *others[:OTHERS], *sought])
    ]


def their_own(found: Mapping[str, Any], pile: Pile) -> dict[str, int] | None:
    """How many songs would go to how many albums, were each of a group's from its own; None
    where none of them has another."""
    if pile.kind == HOME:
        return None
    files = [n for n in pile.names if n in found["files"]]
    own = {n: own_of(found, n, pile.key) for n in files}
    if not own or set(own.values()) == {pile.key}:
        return None
    return {"songs": len(alike(found, "", files)), "albums": len(set(own.values()))}


def under(piles: Piles) -> dict[str, str]:
    """Each file still to do, by the group it is in: "" for the single songs."""
    return {**dict.fromkeys(piles.singles, ""), **{n: r.key for r in piles.rows for n in r.names}}
