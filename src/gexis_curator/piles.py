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
- from: of those files, the group each came from, "" for single songs;
- more: the albums the user looked for."""

from __future__ import annotations

import copy
import zlib
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, fields
from typing import Any

from . import laid
from .arranging import homes_of, natural
from .choosing import alike, compilations, editions, enough, unsure
from .laid import Sound, Version, best
from .loose import Limits, release_of
from .named import FITS, Album, Names

# The kinds of groups: an album enough of which is there; one with less of it, or a compilation
# the songs' tags don't name; songs an album in Library lacks; an album's songs that go each to
# its own; the whole folder, kept together as the user asked.
ALBUM, ASK, HOME, OWN, KEPT = "album", "ask", "home", "own", "kept"
# How many other albums a group's files are said to be on.
OTHERS = 3
# Of the points a name gives a file for a track, from how many it leaves the group its sound put
# it in.
MOVE = 4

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
    # The files that are on their track by what they are called alone (named.py).
    named: frozenset[str] = frozenset()
    # Of songs that go each to its own album, which one that is.
    own: dict[str, str] = field(default_factory=dict)
    # What the folder's files are called, which finds the files that are tracks by that alone.
    by_name: Names | None = None
    # Of a group that may become a row: the second files of what went, each with the one it is,
    # noted (Piles.twice) only once it does.
    after: dict[str, str] = field(default_factory=dict)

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

    def lay(
        self, found: Mapping[str, Any], version: Version, put: laid.Put, sound: Sound
    ) -> laid.Lay:
        """The group's files on another version's tracks, those called as a track too."""
        release = self.release if laid.of_release([version], self.release) else version["id"]
        return laid.lay(
            found, self.names, version, put, sound, self.by_name, album_of(found, self.of), release
        )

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
        if first is not None and first in tagged:
            return first
    has = {
        id(v): sum(f is not None for f in laid.lay(found, names, v, {}, sound).on) for v in versions
    }

    def order(release: str) -> tuple[Any, ...]:
        version, r = every[release]
        digital = any(m in r["media"] for m in ("CD", "Digital Media"))
        many = len(version["tracks"])
        return (-tagged.count(release), -has[id(version)], many, not digital, r["date"], release)

    return str(min(every, key=order))


def _saved(pile: Pile) -> dict[str, Any]:
    """A group as it is now, to be put back."""
    return {
        f.name: copy.copy(getattr(pile, f.name))
        if f.name not in ("songs",)
        else [list(s) for s in pile.songs]
        for f in fields(pile)
    }


def _restore(pile: Pile, saved: Mapping[str, Any]) -> None:
    for name, value in saved.items():
        setattr(pile, name, value)


def own_of(found: Mapping[str, Any], name: str, key: str) -> str:
    """The album a song of a compilation (key) is from by itself: that one where it is on no
    album but such."""
    song, albums = found["files"][name], found["albums"]
    own = str(song.get("own") or song["of"])
    here = key in albums and any(name in r["files"] for r in albums[key]["releases"].values())
    return key if here and albums[own]["second"] else own


def album_of(found: Mapping[str, Any], key: str) -> Album:
    """What an album is called, for finding its files by their names."""
    one = laid.album(found, key) or {}
    return Album(str(one.get("title") or ""), str(one.get("artist") or ""))


def _taken_for(
    found: Mapping[str, Any],
    pile: Pile,
    claim: Mapping[str, Any],
    sound: Sound,
    called: Names | None = None,
) -> None:
    """A group's files as of the album and the release they are taken for (claim), or the best
    one: those on its tracks go. called: what the files are called, to find the tracks no
    recording or title gave a file."""
    names = pile.names
    versions = laid.known(found, pile.of)
    asked = claim.get("release") or ""
    if versions:
        if laid.of_release(versions, asked) is None:
            # Of versions made of what identifying read, the release it would suggest.
            first = None
            if pile.of in found["albums"] and laid.looked(found, pile.of) is None:
                heard = [n for n in names if n in found["files"]]
                first = next(iter(editions(found, pile.of, heard)), None)
            asked = (
                first
                if laid.of_release(versions, first or "")
                else _suits(found, pile, versions, sound)
            )
        version = laid.of_release(versions, asked)
        assert version is not None
        put = laid.puts_of(claim, version)
        album = album_of(found, pile.of)
        lay = laid.lay(found, names, version, put, sound, called, album, asked)
        pile.release, pile.version, pile.on = asked, version, lay.on
        pile.files, pile.twice, pile.rest = (
            [f for f in lay.on if f is not None],
            lay.twice,
            lay.rest,
        )
        pile.named, pile.by_name = lay.named, called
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
    left: Collection[str],
    says: Says,
    shelf: Shelf,
    sound: Sound,
    lacking: Sequence[Mapping[str, Any]] = (),
    done: Mapping[str, str | None] | None = None,
    after: Collection[str] = (),
    second: Mapping[str, str] | None = None,
    names: Names | None = None,
) -> Piles:
    """The groups of what is left of a folder (left). lacking: the albums in Library that miss
    tracks (homes_of); done: the files that went before or are on their way, each with the album
    it went to as part of; "" for one that went elsewhere, and None where that isn't known.
    after: those that fitted no track as their group went, single songs since; second: the second
    files of what went, each with the one it is; names: what each file is called, to find the
    files that are tracks of an album by that alone."""
    by_name, todo = names, list(left)
    files = found["files"]
    out = Piles(left=sorted(n for n in todo if n in (says.get("left") or ())))
    out.twice = {n: goes for n, goes in (second or {}).items() if n in todo and n not in out.left}
    todo = [n for n in sorted(todo) if n not in out.left and n not in out.twice]
    if says.get("together"):
        if todo:
            out.rows.append(Pile(KEPT, KEPT, todo))
        return out
    apart = {*(says.get("single") or ()), *after}
    claims: dict[str, Mapping[str, Any]] = {}
    mine_of: dict[str, list[str]] = {}
    for key, claim in (says.get("groups") or {}).items():
        its = [n for n in claim["files"] if n in todo and n not in apart]
        known_as = claim.get("album") or key
        if its and (known_as == OWN or laid.album(found, known_as) is not None):
            claims[key], mine_of[key] = claim, its
    claimed = {n for its in mine_of.values() for n in its}
    todo = [n for n in todo if n not in claimed]
    right, asis = set(says.get("right") or ()), set(says.get("asis") or ())
    out.asis = [n for n in todo if n in asis]
    # Of the files an album's sound has, those whose own title names another song than the sound
    # did: where a third or more of them do, and as much of the album is there as a group is made
    # of, the titles are in another language, and no one of them is a contradiction.
    sounded: dict[str, list[str]] = {}
    for n in todo:
        if n in files:
            sounded.setdefault(str(files[n]["of"]), []).append(n)
    in_words = {
        key
        for key, its in sounded.items()
        if sum(bool(files[n].get("against")) for n in its) * 3 >= len(its)
        and enough(found, limits, key, editions(found, key, its), its)
    }

    def doubtful(name: str) -> bool:
        """Whether a file's sound is not sure enough to put it in a group."""
        song = files[name]
        if song.get("against") and str(song["of"]) in in_words:
            song = {**song, "against": ""}
        return unsure(song, limits)

    known = [n for n in todo if n in files and n not in asis and (n in right or not doubtful(n))]
    out.look = [n for n in todo if n not in asis and n not in known]
    done = done or {}
    went = [n for n in sorted(done) if n in files]
    broken = set(says.get("loose") or ())
    single: list[str] = []

    def has(name: str, key: str = "") -> bool:
        """Whether the library has this song; on this album, if one is named."""
        of = [shelf[r] for r in files[name]["recordings"] if r in shelf]
        return any(key in groups for groups in of) if key else bool(of)

    def build(kind: str, key: str, mine: Sequence[str], note: bool = True) -> Pile | None:
        """An album's files, but for the second files of what went; None where none is left.
        Those second files are noted as staying at once, or (note) only where the group becomes
        a row (Pile.after)."""
        before = [n for n in went if key == (files[n]["of"] if done[n] is None else done[n])]
        pile = Pile(kind, key, [])
        for song in alike(found, key, [*before, *mine]):
            theirs = [n for n in song if n not in before]
            if len(theirs) < len(song):  # another file of it went
                (out.twice if note else pile.after).update(
                    {n: next(b for b in song if b in before) for n in theirs}
                )
                continue
            pile.songs.append(theirs)
            pile.rest += theirs
        return pile if pile.songs else None

    def row(kind: str, key: str, mine: Sequence[str]) -> None:
        if pile := build(kind, key, mine):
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
    # Albums with fewer songs than the profile asks: a group where names bring them to that.
    sparse: dict[str, list[str]] = {}
    for key, mine in groups.items():
        out.already += (there := [n for n in mine if has(n, key)])
        rest = [n for n in mine if n not in there]
        if missed.intersection(found["albums"][key]["releases"]):
            homes += rest  # the library has this album, and lacks some of it
        elif not rest:
            continue
        elif key in broken or len(alike(found, key, rest)) < limits.files:
            single += rest
            if key not in broken:
                sparse[key] = rest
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

    def taken(pile: Pile) -> None:
        _taken_for(found, pile, claims.get(pile.key) or {}, sound, by_name)

    for pile in out.rows:
        if pile.kind != OWN:
            taken(pile)

    def joined(
        piles: Sequence[Pile], pool: Collection[str], strays: Collection[str] = ()
    ) -> dict[int, list[str]]:
        """Which of these files are tracks the groups lack, by what they are called, each in one
        group (by its place among these), the best fit first; and the second files of such. One
        whose track the library has of that album is there already. strays: files in a group
        that were put there by their sound alone, which go to another only where their name
        says so: it holds the title of that track and has four points for it."""
        assert by_name is not None
        ranked: list[tuple[tuple[Any, ...], int, int, str]] = []
        for at, pile in enumerate(piles):
            mine = set(pile.names) if strays else ()
            if (version := pile.version) is None:
                continue
            put = {int(t) for t in laid.puts_of(claims.get(pile.key) or {}, version)}
            lacks = {
                t: x for t, x in enumerate(version["tracks"]) if pile.on[t] is None and t not in put
            }
            if lacks:
                spots, album = laid.spots(version, pile.release), album_of(found, pile.of)
                for score, file, t in by_name.on(pool, lacks, spots, album, pile.files):
                    if file in files and files[file]["said"] and files[file]["of"] != pile.of:
                        continue  # its own tags name another album it is on
                    if file in strays and (
                        file in mine
                        or score < MOVE
                        or not by_name.says(file, str(version["tracks"][t]["title"]))
                    ):
                        continue
                    ranked.append(((-score, laid.better(file, sound), at, t), at, t, file))
        joins: dict[int, list[str]] = {}
        slots: dict[tuple[int, int], str] = {}
        used: set[str] = set()
        ranked.sort(key=lambda r: r[0])
        for _, at, t, file in ranked:
            if file not in used and (at, t) not in slots:
                slots[(at, t)] = file
                used.add(file)
                joins.setdefault(at, []).append(file)
        for _, at, t, file in ranked:
            if (
                file not in used
                and file not in strays
                and by_name.same_length(file, slots[(at, t)])
            ):
                used.add(file)
                joins[at].append(file)
        for (at, t), file in slots.items():
            recordings = (piles[at].version or {})["tracks"][t]["recordings"]
            if any(piles[at].of in shelf.get(r, ()) for r in recordings):
                joins[at].remove(file)
                if file not in strays:
                    out.already.append(file)
                    gone.add(file)
        return joins

    def join(pile: Pile, its: Sequence[str]) -> None:
        """These files join a group; one that is on none of its tracks after all doesn't."""
        pile.rest += its
        pile.songs += [[n] for n in its]
        taken(pile)
        if stay := {n for n in its if n in pile.rest}:
            pile.rest = [n for n in pile.rest if n not in stay]
            pile.songs = [song for song in pile.songs if song[0] not in stay]
            taken(pile)
        gone.update(n for n in its if n not in stay)
        album = laid.album(found, pile.of) or {}
        enough_ = len(pile.files) >= max(limits.files, pile.tracks(found) * limits.share)
        if pile.kind == ASK and not album.get("second") and enough_:
            pile.kind = ALBUM

    def straying(rows: Sequence[Pile], shut: Collection[str]) -> set[str]:
        """The files of these groups that were put there by their sound alone, which their own
        tags don't back, that nobody said anything of, and whose names don't hold the title they
        were recognised as: they may be tracks of another group by what they are called."""
        assert by_name is not None
        by_hand = {
            f
            for claim in claims.values()
            for put in (claim.get("puts") or {}).values()
            for f in put.values()
            if f
        }
        out_: set[str] = set()
        for pile in rows:
            for n in pile.names:
                song = files.get(n)
                if (
                    song is not None
                    and song["how"] == "sound"
                    and not song.get("agrees")
                    and not song["said"]
                    and n not in shut
                    and n not in claimed
                    and n not in by_hand
                    and not by_name.holds(n, str(song.get("title") or ""))
                ):
                    out_.add(n)
        return out_

    def move(name: str, rows: Sequence[Pile], to: Pile) -> None:
        """A file goes from the group its sound put it in to another, whose track its name
        says it is; where that group doesn't lay it on that track after all, it stays."""
        src = next((r for r in rows if r is not to and name in r.names), None)
        if src is None:
            return
        kept = (_saved(src), _saved(to), list(out.rows), gone.copy())
        names = [n for n in src.names if n != name]
        src.files, src.twice, src.rest = [], {}, names
        src.songs = [s for s in ([n for n in song if n != name] for song in src.songs) if s]
        if names:
            taken(src)
        else:
            out.rows.remove(src)
        join(to, [name])
        if name not in to.names or name in to.rest:
            _restore(src, kept[0])
            _restore(to, kept[1])
            out.rows[:] = kept[2]
            gone.clear()
            gone.update(kept[3])

    def small_groups(skip: Collection[str] = ()) -> list[Pile]:
        """The groups of albums with fewer songs than the profile asks, of those whose tracks
        are known: most single songs' aren't."""
        lists = found.get("lists") or {}
        few = []
        for key, its in sparse.items():
            its = [n for n in its if n not in skip]
            listed = any(laid.usable(lists.get(r)) for r in found["albums"][key]["releases"])
            if its and listed and (pile := build(ASK, key, its, note=False)):
                taken(pile)
                few.append(pile)
        return few

    def between(shut: Collection[str]) -> None:
        """A song that is a track of several groups of the folder is on the one its name says: its
        number, the artist, the album and the folder it is in, and its tags. One that no name
        tells apart stays where it is, as does any the user said something of. The groups are
        those that are there and the small ones, where that brings one to as many songs as the
        profile asks."""
        assert by_name is not None
        small = small_groups()
        by_hand = {
            f
            for claim in claims.values()
            for put in (claim.get("puts") or {}).values()
            for f in put.values()
            if f
        }

        def groups() -> tuple[list[Pile], list[Pile]]:
            """Those that are there, and those that may become: each with its tracks known."""
            live = {id(r) for r in out.rows}
            real = [
                r
                for r in out.rows
                if r.kind in (ALBUM, ASK) and r.version is not None and r.key not in claims
            ]
            return real, [
                *real,
                *(p for p in small if id(p) not in live and p.version is not None),
            ]

        def points(pile: Pile, name: str, free: bool) -> dict[int, int]:
            """What the name of a file gives each track of a group it could be (free: of those
            that no file is on)."""
            assert pile.version is not None
            heard = set(files[name]["recordings"])
            these = {
                t: track
                for t, track in enumerate(pile.version["tracks"])
                if not heard.isdisjoint(track["recordings"]) and (pile.on[t] is None or not free)
            }
            spots = laid.spots(pile.version, pile.release)
            ranked = by_name.on([name], these, spots, album_of(found, pile.of), pile.files)
            return {t: score for score, _, t in ranked}

        real, every = groups()
        tracks_of: dict[str, set[int]] = {}
        for pile in every:
            assert pile.version is not None
            for track in pile.version["tracks"]:
                for recording in track["recordings"]:
                    tracks_of.setdefault(recording, set()).add(id(pile))
        shared = {r for r, its in tracks_of.items() if len(its) > 1}
        if not shared:
            return
        candidates = sorted(
            {
                n
                for pile in real
                for n in pile.files
                if n in files
                and not shared.isdisjoint(files[n]["recordings"])
                and n not in shut
                and n not in claimed
                and n not in by_hand
                and n not in pile.named
            },
            key=natural,
        )
        for name in candidates:
            real, every = groups()
            here = next((r for r in real if name in r.files), None)
            if here is None or name in here.named:
                continue
            now = max(points(here, name, False).values(), default=0)
            other = {
                at: best_
                for at, pile in enumerate(every)
                if pile is not here
                and (best_ := max(points(pile, name, True).values(), default=0)) > now
            }
            top = max(other.values(), default=0)
            winners = [at for at, score in other.items() if score == top]
            # Two as good: nothing tells them apart.
            if len(winners) != 1 or top < FITS:
                continue
            to = every[winners[0]]
            if to in real:
                move(name, real, to)
                continue
            # A small group becomes one where this brings it to as many songs as are asked.
            kept = (_saved(here), _saved(to), list(out.rows), gone.copy())
            move(name, [*real, to], to)
            if name in to.names and len(alike(found, to.key, to.names)) >= limits.files:
                gone.update(to.names)
                out.twice.update(to.after)
                out.rows.append(to)
            else:
                _restore(here, kept[0])
                _restore(to, kept[1])
                out.rows[:] = kept[2]
                gone.clear()
                gone.update(kept[3])

    def by_names() -> None:
        """The files of no group that are called as tracks the groups lack join them; and an
        album with fewer songs than the profile asks is a group, where names bring it to that."""
        shut = {*apart, *right, *asis, *(says.get("to") or ())}
        between(shut)
        pool = {
            n
            for n in [*out.look, *single]
            if n not in shut and not (n in files and files[n]["how"] == "found")
        }
        rows = [r for r in out.rows if r.kind in (ALBUM, ASK)]
        strays = straying(rows, shut)
        for at, its in (joined(rows, {*pool, *strays}, strays) if pool or strays else {}).items():
            if new := [n for n in its if n not in strays]:
                join(rows[at], new)
            for n in its:
                if n in strays:
                    move(n, rows, rows[at])
        few = small_groups(gone)
        for at, its in (joined(few, pool - gone) if few and pool - gone else {}).items():
            pile = few[at]
            mine = [n for n in pile.names if n not in gone]
            its = [n for n in its if n not in gone]
            if len(mine) < len(pile.names) or not its:
                continue  # its own songs are of another by now
            if len(alike(found, pile.key, mine)) + len(its) >= limits.files:
                join(pile, its)
                gone.update(mine)
                out.twice.update(pile.after)
                out.rows.append(pile)
        out.look = [n for n in out.look if n not in gone]
        single[:] = [n for n in single if n not in gone]

    gone: set[str] = set()
    if by_name is not None:
        by_names()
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


def marked(pile: Pile, pairs: bool = True) -> int:
    """A group as it is shown: what it is asked to be written as has to be the same. pairs:
    with the track each file is; a group is listed without, until these are known."""
    known = pile.pairs() if pairs else None
    where = sorted((known or {f: [] for f in pile.files}).items())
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
                "named": len(pile.named),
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


def _on(
    found: Mapping[str, Any],
    names: Sequence[str],
    key: str,
    sound: Sound,
    called: Names | None = None,
) -> int:
    """How many of these files are an album's: of the release that has the most of them, those
    called as its tracks too (called)."""
    if versions := laid.known(found, key):
        album = album_of(found, key)
        lays = [laid.lay(found, names, v, {}, sound, called, album, v["id"]) for v in versions]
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
        k: _on(found, names, k, sound, pile.by_name)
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
        {
            "album": k,
            **called(found, k),
            "has": has.get(k) or _on(found, names, k, sound, pile.by_name),
        }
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
