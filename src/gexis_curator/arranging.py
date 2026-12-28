# SPDX-License-Identifier: GPL-3.0-or-later
"""What becomes of a folder of loose tracks (decision 0097), worked out from what matching
found for each of them (loose.sorted_out) and what the user chose (choosing.Choices), with
nothing asked again. Albums among them become albums of their own; the single tracks stay
together as one collection, or go each to its own album, or to a folder of loose tracks for
each artist, one way for all or another for some (decision 0128)."""

from __future__ import annotations

import os
import re
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from . import profiles
from .choosing import Choices, by_default
from .loose import OWN, VARIOUS_ID, Limits, release_of
from .matching import FIELDS, FILLED, path_for

TOGETHER, ALBUMS, ARTIST = "together", "albums", "artist"
# A track that goes to an album in Library which misses it; one that goes as it is.
HOME, ALONG = "home", "along"
WAYS = (TOGETHER, ALBUMS, ARTIST)
# The album artist of a collection.
VARIOUS = "Various Artists"
# The album of each artist's single tracks.
LOOSE = "Loose tracks"
BY_ARTIST = f"%albumartist%/{LOOSE}/%title%"
# What says which release a file is of: not written for a track that leaves its release.
_RELEASE_ONLY = frozenset(
    {
        "label",
        "country",
        "catalognum",
        "barcode",
        "asin",
        "media",
        "albumstatus",
        "albumdisambig",
        "disctitle",
        "script",
        "language",
    }
)
_NO_RELEASE: dict[str, Any] = {
    "tracktotal": None,
    "disc": None,
    "disctotal": None,
    "mb_releasetrackid": None,
    "mb_albumid": None,
    "mb_releasegroupid": None,
}
_NAMES = ("album", "albumartist", "albumartists", "track", "tracktotal", "disc", "disctotal")


def _natural(name: str) -> list[tuple[int, int, str]]:
    """File names in the order people number them: 2 before 10."""
    return [
        (0, int(part), "") if part.isdecimal() else (1, 0, part)
        for part in re.split(r"(\d+)", name.casefold())
        if part
    ]


def _with(change: Mapping[str, Any], values: Mapping[str, Any]) -> dict[str, Any]:
    """A file's change with other album-level tags than its release's."""
    own = change["own"]
    tags = [
        t for t in change["tags"] if t["field"] not in values and t["field"] not in _RELEASE_ONLY
    ]
    tags += [
        {"field": f, "from": own.get(f) or None, "to": to or None}
        for f, to in values.items()
        if (own.get(f) or None) != (to or None)
    ]
    names = {k: v for k, v in (change.get("names") or {}).items() if k not in _NAMES}
    names.update({k: values[k] for k in _NAMES if values.get(k)})
    return {**change, "tags": tags, "names": names}


def _credited(change: dict[str, Any], printed: str, values: Sequence[str]) -> dict[str, Any]:
    credit = change.get("credit")
    if credit:
        change["credit"] = {
            **credit,
            "albumartist": {"printed": printed, "values": list(values)},
        }
    return change


def _together(
    changes: Sequence[Mapping[str, Any]], name: str, last: int = 0
) -> list[dict[str, Any]]:
    """The single tracks as one collection by Various Artists. A track of it already keeps its
    number; the others are numbered on, in the order of their files' names. last: the highest
    number of those that went to it before."""
    ordered = sorted(changes, key=lambda c: _natural(c["file"]))
    kept: dict[str, int] = {}
    for change in ordered:
        own = change["own"]
        number = int(own.get("track") or 0)
        if own.get("album") == name and own.get("comp") and number not in (0, *kept.values()):
            kept[change["file"]] = number
    last = max([last, *kept.values()])
    out = []
    for change in ordered:
        if change["file"] not in kept:
            last += 1
            kept[change["file"]] = last
        values = {
            **_NO_RELEASE,
            "album": name,
            "albumartist": VARIOUS,
            "albumartists": [VARIOUS],
            "albumartist_sort": VARIOUS,
            "mb_albumartistid": VARIOUS_ID,
            "mb_albumartistids": [VARIOUS_ID],
            "albumtype": "compilation",
            "albumtypes": ["compilation"],
            "comp": True,
            "track": kept[change["file"]],
        }
        out.append(_credited({**_with(change, values), "path": None}, VARIOUS, [VARIOUS]))
    return out


def _artist_of(change: Mapping[str, Any]) -> tuple[str, list[str], str | None]:
    """Whose loose tracks a track goes with: its album's artist, or its own where the album is
    by various artists. The names, and the MusicBrainz ID where the file's change has it."""
    names = change.get("names") or {}
    credit = change.get("credit") or {}
    whose = "albumartist"
    if str(names.get("albumartist") or VARIOUS) == VARIOUS:
        whose = "artist"
    said = credit.get(whose) or {}
    printed = str(said.get("printed") or names.get(whose) or names.get("artist") or "")
    values = [str(v) for v in said.get("values") or [] if v] or [printed]
    found = {t["field"]: t["to"] for t in change["tags"]}
    known = found.get("mb_artistid" if whose == "artist" else "mb_albumartistid")
    if known is None and whose == "albumartist":
        known = change["own"].get("mb_albumartistid")
    return printed, values, str(known) if known else None


def _by_artist(change: Mapping[str, Any]) -> dict[str, Any]:
    printed, values, known = _artist_of(change)
    tags = {
        **_NO_RELEASE,
        "album": LOOSE,
        "albumartist": printed,
        "albumartists": values,
        "albumartist_sort": None,
        "mb_albumartistid": known,
        "mb_albumartistids": [known] if known else None,
        "albumtype": None,
        "albumtypes": None,
        "comp": None,
        "track": None,
    }
    return _credited(_with(change, tags), printed, values)


# The dates of the album a track was found on, which are its new album's instead.
_DATED = frozenset({"year", "month", "day", "original_year", "original_month", "original_day"})


def homes_of(
    found: Mapping[str, Any], names: Collection[str], lacking: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """The albums in Library that miss tracks the folder holds, by their recording: each with
    those tracks, a file for each. names: the files that are for them to have; lacking: such
    albums, with what each one misses."""
    by_recording: dict[str, list[tuple[int, Mapping[str, Any]]]] = {}
    for n, album in enumerate(lacking):
        for track in album["missing"]:
            by_recording.setdefault(str(track["recording"]), []).append((n, track))
    taken: set[tuple[int, str]] = set()
    out: dict[int, dict[str, Any]] = {}
    for file in sorted(names, key=_natural):
        for recording in (found["files"].get(file) or {}).get("recordings") or []:
            # One file for a track, and one track for a file.
            spot = next(
                ((n, t) for n, t in by_recording.get(recording, []) if (n, recording) not in taken),
                None,
            )
            if spot is None:
                continue
            n, track = spot
            taken.add((n, recording))
            album = lacking[n]
            home = out.setdefault(
                n, {**{k: v for k, v in album.items() if k != "missing"}, "tracks": []}
            )
            home["tracks"].append(
                {"file": file, "track": track["track"], "disc": track.get("disc") or 1}
            )
            break
    return sorted(out.values(), key=lambda h: (-len(h["tracks"]), h["folder"].casefold()))


def _home(
    change: Mapping[str, Any],
    home: Mapping[str, Any],
    track: Mapping[str, Any],
    folder: str,
    template: str,
) -> dict[str, Any]:
    """A track for an album in Library: its own title, artist and credits. What it shares with
    the album's other tracks is read from them as it is written (applying._as_album)."""
    tags = [
        t
        for t in change["tags"]
        if t["field"] not in OWN and t["field"] not in _RELEASE_ONLY | _DATED
    ]
    names = {k: v for k, v in (change.get("names") or {}).items() if k not in _NAMES}
    names.update(track=track["track"], disc=track["disc"], disctotal=home.get("discs") or 1)
    names.update(album=home["title"], albumartist=home["artist"], year=home["year"])
    file = str(change["file"])
    name = path_for(template, names, os.path.splitext(file)[1].lower()).rsplit("/", 1)[-1]
    credit = {k: v for k, v in (change.get("credit") or {}).items() if k != "albumartist"}
    return {
        **change,
        "tags": tags,
        "names": names,
        **({"credit": credit} if credit else {}),
        "path": {
            "from": f"{folder}/{file}" if folder else file,
            "to": f"{home['to']}/{name}" if home["to"] else name,
        },
        "home": {"release": home["release"], "track": track["track"], "disc": track["disc"]},
    }


def _placed(change: dict[str, Any], folder: str, template: str) -> dict[str, Any]:
    file = str(change["file"])
    old = f"{folder}/{file}" if folder else file
    new = path_for(template, change.get("names") or {}, os.path.splitext(file)[1].lower())
    return {**change, "path": {"from": old, "to": new} if new != old else None}


def _found_as(found: Mapping[str, Any], file: str) -> Mapping[str, Any] | None:
    """What was found to change in a song, by the album it is taken to be from: by the release it
    is tagged by as a single track, else by any other of that album, as one named by hand may
    have only that until it is written."""
    album = found["albums"][found["files"][file]["of"]]
    first = release_of(album, file)
    for release in (first, *(r for r in album["releases"] if r != first)):
        for change in found["changes"].get(release) or ():
            if change["file"] == file:
                return dict(change)
    return None


def goes(found: Mapping[str, Any], file: str, way: str, folder: str, template: str) -> str | None:
    """Where a song would go as a single track this way, by the album it is taken to be from;
    None where it is there already."""
    change = _found_as(found, file)
    if change is None:
        return None
    made = _placed(dict(change), folder, template) if way == ALBUMS else None
    path = (made or _placed(_by_artist(change), folder, BY_ARTIST))["path"]
    return str(path["to"]) if path else None


def _along(file: str) -> dict[str, Any]:
    return {"file": file, "tags": [], "path": None, "names": {}, "own": {}}


def arranged(
    found: Mapping[str, Any],
    choices: Choices,
    name: str,
    folder: str,
    template: str,
    forms: Mapping[str, Mapping[str, str]],
    v23: bool,
    homes: Sequence[Mapping[str, Any]] = (),
    last: int = 0,
) -> dict[str, Any]:
    """What is written for a folder sorted out (loose.sorted_out) as chosen: the changes of its
    files, and which of them go where. homes: the albums in Library that get the tracks they miss
    (homes_of), before anything else; last: the highest number in the collection there is
    already. A song that fits no track of the edition chosen stays, and the second of two files
    that would get one name does, and is said to (copies)."""
    by_release = {r: {c["file"]: c for c in each} for r, each in found["changes"].items()}

    def single(file: str, key: str) -> str:
        return release_of(found["albums"][key], file)

    def of(file: str, release: str) -> Mapping[str, Any] | None:
        return by_release.get(release, {}).get(file)

    parts: list[dict[str, Any]] = []
    gone: set[str] = set()
    for home in homes:
        made = [
            _home(change, home, t, folder, template)
            for t in home["tracks"]
            if (change := _found_as(found, t["file"])) is not None
        ]
        gone |= {c["file"] for c in made}
        parts.append({"kind": HOME, "release": home["release"], "changes": made})

    def album(kind: str, release: str, files: Sequence[str]) -> None:
        mine = [c for f in files if f not in gone and (c := of(f, release)) is not None]
        if mine:
            changes = [_placed(dict(c), folder, template) for c in mine]
            parts.append({"kind": kind, "release": release, "changes": changes})

    for release, files in choices.albums:
        album("album", release, files)
    ways: dict[str, dict[str, list[str]]] = {way: {} for way in WAYS}
    for file, (way, key) in choices.singles.items():
        ways[way].setdefault(single(file, key), []).append(file)
    for release, files in ways[ALBUMS].items():
        album("single", release, files)

    def singles(way: str) -> list[Mapping[str, Any]]:
        return [
            c
            for release, files in ways[way].items()
            for f in files
            if f not in gone and (c := of(f, release)) is not None
        ]

    # Which album each single track is from, which its tags no longer say: Library shows it.
    origin = {}
    along = [_along(f) for f in choices.along if f not in gone]
    if together := singles(TOGETHER):
        for change in together:
            key = choices.singles[change["file"]][1]
            its = found["albums"][key]
            origin[change["file"]] = [its["title"], its["year"], single(change["file"], key)]
        # Those taken along as they are lie in the collection's folder.
        made = [*_together(together, name, last), *along]
        parts.append({"kind": TOGETHER, "release": None, "changes": made})
    elif along:
        parts.append({"kind": ALONG, "release": None, "changes": along, "to": folder})
    for change in sorted(singles(ARTIST), key=lambda c: _natural(c["file"])):
        made_one = _placed(_by_artist(change), folder, BY_ARTIST)
        where = _parent(made_one, folder)
        its_part = next((p for p in parts if p["kind"] == ARTIST and p["to"] == where), None)
        if its_part is None:
            its_part = {"kind": ARTIST, "release": None, "changes": [], "to": where}
            parts.append(its_part)
        its_part["changes"].append(made_one)
    order = FIELDS + FILLED
    changes: list[dict[str, Any]] = []
    copies: list[str] = []
    taken: set[str] = set()
    for part in parts:
        kept = []
        for change in part.pop("changes"):
            to = (change["path"] or {}).get("to")
            if to is not None and to.casefold() in taken:
                copies.append(change["file"])
                continue
            taken.add((to or "").casefold())
            shaped = profiles.reshaped(change, forms, v23, order)
            kept.append({k: v for k, v in shaped.items() if k not in ("own", "recordings")})
        part["files"] = [c["file"] for c in kept]
        changes += kept
    return {
        "release": None,
        "cover": None,
        "changes": changes,
        "loose": {
            "name": name if together else None,
            "parts": [p for p in parts if p["files"]],
            "of": {f: origin[f] for p in parts for f in p["files"] if f in origin},
            "copies": copies,
        },
    }


def settled(
    found: Mapping[str, Any],
    before: Mapping[str, Any],
    limits: Limits,
    folder: str,
    template: str,
    forms: Mapping[str, Mapping[str, str]],
    v23: bool,
) -> bool:
    """Whether a collection looked at again (loose.sorted_out) is as it was written (before,
    the changes chosen for it): no tag to change, and no album enough of which is in it now.
    A song put into it by the user is sure, however well its sound was known."""
    said = before.get("loose") or {}
    parts = {p["kind"] for p in said.get("parts") or []}
    mine = set(said.get("of") or {})
    files = {n: {**f, "score": None} if n in mine else f for n, f in found["files"].items()}
    found = {**found, "files": files}
    plan = by_default(found, limits, list(files), TOGETHER)
    if plan.albums or plan.waits:
        return False
    if said.get("way") == ARTIST:
        return True
    if TOGETHER not in parts or not files:
        return False
    chosen = arranged(found, plan, str(said.get("name")), folder, template, forms, v23)
    return not any(c["tags"] or c["path"] for c in chosen["changes"])


def _parent(change: Mapping[str, Any], folder: str) -> str:
    path = change["path"]
    return str(path["to"]).rsplit("/", 1)[0] if path else folder
