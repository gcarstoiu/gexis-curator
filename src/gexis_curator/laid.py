# SPDX-License-Identifier: GPL-3.0-or-later
"""A release's tracks with a folder's files on them (decision 0130): the versions an album came
out in, told apart by their tracks, and which file is which track of one. MusicBrainz has some
25 releases of a well-known album, and those have about three different lists of tracks: the
user is asked for the list, and may then say which release of it."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any, NamedTuple

from .arranging import natural
from .loose import plain
from .named import Album, Names, placed

# How good each file sounds (twice.Track.good), the more the better.
Sound = Mapping[str, tuple[int, ...]]
Version = Mapping[str, Any]
# Where the user put a file: by the track, counted from 0; None where there is none for it.
Put = Mapping[str, str | None]


def better(name: str, sound: Sound) -> tuple[Any, ...]:
    """What puts one file of a song before another: it plays, and sounds best."""
    return ([-x for x in sound.get(name, ())], len(name), natural(name))


def best(song: Iterable[str], sound: Sound, heard: Collection[str] = ()) -> str:
    """Of the files of one song, the one that goes: of two that sound as good, one that was
    recognised as the track (heard)."""

    def rank(name: str) -> tuple[Any, ...]:
        good, *called = better(name, sound)
        return (good, name not in heard, *called)

    return min(song, key=rank)


# The versions of an album ------------------------------------------------------------------

# What is said of a release beside its tracks.
_ABOUT = ("official", "date", "country", "media", "says")


def _alike(track: Mapping[str, Any], other: Mapping[str, Any]) -> bool:
    """The same song: one recording, or one title but for its spelling. Titles nearly alike are
    others: a club mix and a dub mix, the first part and the second."""
    return (
        other["recording"] in track["recordings"]
        or plain(track["title"]) == plain(other["title"]) != ""
    )


def versions(releases: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """An album's releases by their tracks: those with the same, one after another, are one
    version, whatever they came out on. Each track with every recording it is on one of them; of
    each release, where its tracks are on its discs, and what they are called there (spots and
    titles, by at and by: most have them alike). releases: each with its tracks, as beets reads
    them."""
    out: list[dict[str, Any]] = []
    for release in sorted(releases, key=lambda r: (r["date"], r["release"])):
        tracks = release["tracks"]
        mine = next(
            (
                v
                for v in out
                if len(v["tracks"]) == len(tracks)
                and all(_alike(t, o) for t, o in zip(v["tracks"], tracks, strict=True))
            ),
            None,
        )
        if mine is None:
            named = [
                {
                    **{k: t[k] for k in ("title", "artist")},
                    "length": t.get("length"),
                    "recordings": [],
                }
                for t in tracks
            ]
            mine = {"id": release["release"], "tracks": named, "spots": [], "titles": []}
            mine["releases"] = []
            out.append(mine)
        for track, other in zip(mine["tracks"], tracks, strict=True):
            if other["recording"] not in track["recordings"]:
                track["recordings"].append(other["recording"])
        spots = [[t["disc"], t["track"]] for t in tracks]
        if spots not in mine["spots"]:
            mine["spots"].append(spots)
        titles = [t["title"] for t in tracks]
        if titles not in mine["titles"]:
            mine["titles"].append(titles)
        about = {k: v for k, v in release.items() if k != "tracks"}
        at, by = mine["spots"].index(spots), mine["titles"].index(titles)
        mine["releases"].append({**about, "at": at, "by": by})
    return out


def of_release(all_: Sequence[Version], release: str) -> Version | None:
    """The version a release is of."""
    return next((v for v in all_ if any(r["release"] == release for r in v["releases"])), None)


def only_on(all_: Sequence[Version], version: Version) -> str:
    """The first track that no other version with as many tracks has: what tells two apart that
    differ in a bonus track alone. "" where none has as many."""
    others = [v for v in all_ if v is not version and len(v["tracks"]) == len(version["tracks"])]
    theirs = {plain(t["title"]) for v in others for t in v["tracks"]}
    new = (str(t["title"]) for t in version["tracks"] if plain(t["title"]) not in theirs)
    return next(new, "") if others else ""


def spots(version: Version, release: str) -> list[list[int]]:
    """Where a release has each of its version's tracks: the disc, and the number on it."""
    at = next((r["at"] for r in version["releases"] if r["release"] == release), 0)
    return list(version["spots"][at])


def titles(version: Version, release: str) -> list[str]:
    """What a release calls its version's tracks."""
    by = next((r["by"] for r in version["releases"] if r["release"] == release), 0)
    return list(version["titles"][by])


# What a list of tracks kept by identifying must say to make versions of it, and what a version
# kept by a look-up must say. Earlier releases kept less (rc.36: no recording; rc.37: versions
# without lengths): what lacks any of it is taken as not known, never read as far as it breaks.
_LISTED = ("disc", "track", "title", "artist", "recording")
_VERSION = ("id", "tracks", "spots", "titles", "releases")
_TRACK = ("title", "artist", "recordings")


def usable(rows: object) -> bool:
    """Whether a list of tracks kept for a release says all that versions are made of."""
    return (
        isinstance(rows, list)
        and bool(rows)
        and all(isinstance(r, Mapping) and all(k in r for k in _LISTED) for r in rows)
    )


def looked(found: Mapping[str, Any], key: str) -> Mapping[str, Any] | None:
    """What a look-up kept of an album's versions (found["versions"]), where it says all that is
    read of it; else None, as if it had not been looked up."""
    one = (found.get("versions") or {}).get(key)
    if not isinstance(one, Mapping):
        return None
    all_ = one.get("versions")
    if not isinstance(all_, list) or not all_:
        return None
    for v in all_:
        if not (isinstance(v, Mapping) and all(k in v for k in _VERSION)):
            return None
        if not isinstance(v["tracks"], list) or not all(
            isinstance(t, Mapping) and all(k in t for k in _TRACK) for t in v["tracks"]
        ):
            return None
        if not all(isinstance(r, Mapping) and "release" in r for r in v["releases"]):
            return None
    return one


def known(found: Mapping[str, Any], key: str) -> Sequence[Version] | None:
    """The versions of an album as far as they are known: all of them, once they were looked up
    (songs.versions); else of the releases whose tracks identifying read (found["lists"]); None
    where neither is."""
    if (kept := looked(found, key)) is not None:
        return list(kept["versions"])
    lists, its = found.get("lists") or {}, (found["albums"].get(key) or {}).get("releases") or {}
    rows = [
        {"release": r, **{k: its[r][k] for k in _ABOUT}, "tracks": lists[r]}
        for r in its
        if usable(lists.get(r))
    ]
    return versions(rows) if rows else None


def missing_of(
    found: Mapping[str, Any], key: str, release: str, had: Collection[tuple[int, int]]
) -> list[dict[str, Any]] | None:
    """The tracks of a release that no file is on (had: the disc and the number of those that
    are), as identifying keeps them, in the order of their numbers; None where the release's
    tracks aren't known."""
    rows = (found.get("lists") or {}).get(release)
    if not (
        isinstance(rows, list)
        and rows
        and all(
            isinstance(r, Mapping) and all(k in r for k in ("disc", "track", "title")) for r in rows
        )
    ):
        version = of_release(known(found, key) or [], release)
        if version is None:
            return None
        rows = [
            {
                "disc": disc,
                "track": number,
                "title": title,
                "length": track.get("length"),
                "recording": (track.get("recordings") or [None])[0],
            }
            for track, (disc, number), title in zip(
                version["tracks"], spots(version, release), titles(version, release), strict=True
            )
        ]
    return [
        {
            "track": r["track"],
            "disc": r["disc"],
            "title": r["title"],
            "length": round(float(r["length"]), 1) if r.get("length") else None,
            "recording": r.get("recording"),
        }
        for r in sorted(rows, key=lambda r: (r["disc"], r["track"]))
        if (r["disc"], r["track"]) not in had
    ]


def puts_of(claim: Mapping[str, Any], version: Version) -> Mapping[str, str | None]:
    """The files the user put on a version's tracks, kept by the id of a release of it: that
    changes once all versions are known, as the version's id is its earliest release's."""
    puts = claim.get("puts") or {}
    for release in (version["id"], *(r["release"] for r in version["releases"])):
        if puts.get(release):
            return dict(puts[release])
    return {}


def album(found: Mapping[str, Any], key: str) -> Mapping[str, Any] | None:
    """What an album is: one found for the folder's songs, or that the user looked for."""
    if key in found["albums"]:
        return dict(found["albums"][key])
    kept = looked(found, key)
    return dict(kept["album"]) if kept and isinstance(kept.get("album"), Mapping) else None


# Which file is which track -----------------------------------------------------------------


class Lay(NamedTuple):
    """on: the file on each track; twice: the second files of these, each with the one it is;
    rest: those on none of the tracks; named: of the files on a track, those that are by what
    they are called alone."""

    on: list[str | None]
    twice: dict[str, str]
    rest: list[str]
    named: frozenset[str] = frozenset()


def is_it(found: Mapping[str, Any], file: str, track: Mapping[str, Any]) -> bool:
    """Whether a file is a track of a release: by a recording of it, else by its title."""
    song = found["files"].get(file)
    if song is None:
        return False
    if not set(song["recordings"]).isdisjoint(track["recordings"]):
        return True
    title = plain(song.get("title"))
    return bool(title) and title == plain(track["title"])


def _said(found: Mapping[str, Any], version: Version) -> dict[str, int]:
    """The files whose track of this version a look-up said: AcoustID can give one recording
    for the studio's take and for the live one, and the release says which is which. Not those
    looked up because of what they are called (called)."""
    out: dict[str, int] = {}
    for release in version["releases"]:
        at = {(disc, n): i for i, (disc, n) in enumerate(version["spots"][release["at"]])}
        called = set((found.get("called") or {}).get(release["release"]) or ())
        for change in found["changes"].get(release["release"]) or ():
            if change["file"] in called:
                continue
            names = change.get("names") or {}
            spot = at.get((int(names.get("disc") or 1), int(names.get("track") or 0)))
            if spot is not None:
                out.setdefault(change["file"], spot)
    return out


def lay(
    found: Mapping[str, Any],
    files: Collection[str],
    version: Version,
    put: Put,
    sound: Sound,
    names: Names | None = None,
    album: Album | None = None,
    release: str = "",
) -> Lay:
    """These files on a version's tracks: where the user put them, else each on the track it is
    said to be, by a look-up, by its recording, or by its title; and of those still over, each on
    a track no one is on and the user said nothing of, where it is called as it (names, with
    the album and the release's tracks)."""
    tracks = version["tracks"]
    given = {int(t): f for t, f in put.items() if int(t) < len(tracks)}
    on: list[str | None] = [None] * len(tracks)
    for t, file in given.items():
        on[t] = file if file in files and file not in on else None
    held = {f for f in on if f is not None}
    said = _said(found, version)
    order = sorted(files, key=natural)

    def recordings(file: str) -> Sequence[str]:
        return (found["files"].get(file) or {}).get("recordings") or ()

    def by_look_up(file: str, t: int) -> bool:
        return said.get(file) == t

    def one_of(file: str, matching: list[int]) -> list[int]:
        """Of several tracks a file could be (called alike, or one recording), the one its number
        says, else its length; none where that can't be told: never simply the next free one."""
        if len(matching) > 1 and names is not None and album is not None:
            at = names.among(file, {t: tracks[t] for t in matching}, spots(version, release))
            return [] if at is None else [at]
        return matching

    # A file whose own title names another song than its sound did is the track that title names,
    # where the album has it.
    titles_: dict[str, list[int]] = {}
    for i, x in enumerate(tracks):
        titles_.setdefault(plain(x["title"]), []).append(i)
    own: dict[str, list[int]] = {}
    for f in files:
        title = plain(((found["files"].get(f) or {}).get("against")) or "")
        if title and title in titles_ and f not in said:
            own[f] = one_of(f, titles_[title])
    # Where each file is, by each way: the tracks it could be, as the ways look at them.
    could_be: dict[str, dict[str, list[int]]] = {"recording": {}, "title": {}}

    def by_own_title(file: str, t: int) -> bool:
        return t in own.get(file, ())

    def by_recording(file: str, t: int) -> bool:
        if file in own or file in said:
            return False
        if file not in could_be["recording"]:
            heard = set(recordings(file))
            matching = [i for i, x in enumerate(tracks) if not heard.isdisjoint(x["recordings"])]
            could_be["recording"][file] = one_of(file, matching)
        return t in could_be["recording"][file]

    def by_title(file: str, t: int) -> bool:
        if file in said or file in own:
            return False
        if file not in could_be["title"]:
            matching = [i for i, x in enumerate(tracks) if is_it(found, file, x)]
            could_be["title"][file] = one_of(file, matching)
        return t in could_be["title"][file]

    ways = (by_look_up, by_own_title, by_recording, by_title)
    for way in ways:
        for t in range(len(tracks)):
            if on[t] is None and t not in given:
                could = [f for f in order if f not in held and way(f, t)]
                if could:
                    its = set(tracks[t]["recordings"])
                    known = [f for f in could if not its.isdisjoint(recordings(f))]
                    on[t] = goes = best(could, sound, known)
                    held.add(goes)
    called: set[str] = set()
    # Second files of these, called alike and as long.
    again: dict[str, str] = {}
    if names is not None and album is not None:
        open_ = {
            t: {**tracks[t], "titles": [spelt[t] for spelt in version["titles"]]}
            for t in range(len(tracks))
            if on[t] is None and t not in given
        }
        over = [f for f in order if f not in held]
        if open_ and over:
            ranked = names.on(over, open_, spots(version, release), album, held)
            for file, t in placed(ranked, lambda f: better(f, sound)).items():
                on[t] = file
                held.add(file)
                called.add(file)
            for _, file, t in ranked:
                there = str(on[t])
                if file not in held and there in called and names.same_length(file, there):
                    again.setdefault(file, there)
    twice: dict[str, str] = {}
    rest = []
    for file in order:
        if file in held:
            continue
        heard = set(recordings(file))
        one = again.get(file) or next(
            (
                goes
                for t, goes in enumerate(on)
                if goes is not None
                and (
                    (t not in given and any(way(file, t) for way in ways))
                    or (file not in said and not heard.isdisjoint(recordings(goes)))
                )
            ),
            None,
        )
        if one is None:
            rest.append(file)
        else:
            twice[file] = one
    return Lay(on, twice, rest, frozenset(called))
