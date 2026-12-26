# SPDX-License-Identifier: GPL-3.0-or-later
"""What becomes of a folder of loose tracks (decision 0097), worked out from what matching
found for each of them (loose.sorted_out), with nothing asked again. The albums nearly whole
among them become albums of their own; the single tracks stay together as one collection, or
go each to its own album, or to a folder of loose tracks for each artist."""

from __future__ import annotations

import os
import re
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from . import profiles
from .loose import OWN, WHOLE
from .matching import FIELDS, FILLED, path_for

TOGETHER, ALBUMS, ARTIST = "together", "albums", "artist"
# A track that goes to an album in Library which misses it.
HOME = "home"
WAYS = (TOGETHER, ALBUMS, ARTIST)
# The album artist of a collection, and MusicBrainz's ID for it (its artist page, opened on
# 24 December 2026).
VARIOUS = "Various Artists"
VARIOUS_ID = "89ad4ac3-39f7-470e-963a-56509c546377"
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


def _together(changes: Sequence[Mapping[str, Any]], name: str) -> list[dict[str, Any]]:
    """The single tracks as one collection by Various Artists. A track of it already keeps its
    number; the others are numbered on, in the order of their files' names."""
    ordered = sorted(changes, key=lambda c: _natural(c["file"]))
    kept: dict[str, int] = {}
    for change in ordered:
        own = change["own"]
        number = int(own.get("track") or 0)
        if own.get("album") == name and own.get("comp") and number not in (0, *kept.values()):
            kept[change["file"]] = number
    last = max(kept.values(), default=0)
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
    found: Mapping[str, Any], lacking: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """The albums in Library that miss tracks the folder holds, by their recording: each with
    those tracks, a file for each. lacking: such albums, with what each one misses."""
    by_recording: dict[str, list[tuple[int, Mapping[str, Any]]]] = {}
    for n, album in enumerate(lacking):
        for track in album["missing"]:
            by_recording.setdefault(str(track["recording"]), []).append((n, track))
    taken: set[tuple[int, str]] = set()
    out: dict[int, dict[str, Any]] = {}
    for change in sorted(found["changes"], key=lambda c: _natural(c["file"])):
        for recording in change.get("recordings") or []:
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
                {"file": change["file"], "track": track["track"], "disc": track.get("disc") or 1}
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


def still_whole(group: Mapping[str, Any], count: int) -> bool:
    return bool(group["whole"] and count >= WHOLE and count * 2 >= group["tracks"])


def arranged(
    found: Mapping[str, Any],
    way: str,
    name: str,
    folder: str,
    template: str,
    forms: Mapping[str, Mapping[str, str]],
    v23: bool,
    whole: Collection[str] | None = None,
    homes: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """What is written for a folder sorted out (loose.sorted_out) one of the three ways: the
    changes of its files, and which of them go where. whole: the releases that become albums
    of their own, of those nearly whole; every one of them by default. homes: the albums in
    Library that get the tracks they miss (homes_of), before anything else. The second of two
    files that would get one name stays as it is, and is said to (copies)."""
    by_file = {c["file"]: c for c in found["changes"]}
    # Which album each single track is from, which its tags no longer say: Library shows it.
    of = {f: [g["title"], g["year"], g["release"]] for g in found["groups"] for f in g["files"]}
    parts: list[dict[str, Any]] = []
    single: list[dict[str, Any]] = []
    gone: set[str] = set()
    for home in homes:
        gone |= {t["file"] for t in home["tracks"]}
        made = [_home(by_file[t["file"]], home, t, folder, template) for t in home["tracks"]]
        parts.append({"kind": HOME, "release": home["release"], "changes": made})
    for group in found["groups"]:
        mine = [by_file[f] for f in group["files"] if f not in gone]
        if not mine:
            continue
        # What is left of it once some went to an album in Library may be too little.
        apart = still_whole(group, len(mine)) and (whole is None or group["release"] in whole)
        if apart or way == ALBUMS:
            made = [_placed(dict(c), folder, template) for c in mine]
            kind = "album" if apart else "single"
            parts.append({"kind": kind, "release": group["release"], "changes": made})
        else:
            single += mine
    if single and way == TOGETHER:
        parts.append({"kind": TOGETHER, "release": None, "changes": _together(single, name)})
    elif single:
        for change in sorted(single, key=lambda c: _natural(c["file"])):
            made_one = _placed(_by_artist(change), folder, BY_ARTIST)
            where = _parent(made_one, folder)
            there = next((p for p in parts if p["kind"] == ARTIST and p["to"] == where), None)
            if there is None:
                there = {"kind": ARTIST, "release": None, "changes": [], "to": where}
                parts.append(there)
            there["changes"].append(made_one)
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
            "way": way,
            "name": name if way == TOGETHER else None,
            "parts": [p for p in parts if p["files"]],
            "of": {f: of[f] for p in parts if p["kind"] == TOGETHER for f in p["files"]},
            "copies": copies,
            "unknown": list(found["unknown"]),
        },
    }


def settled(
    found: Mapping[str, Any],
    before: Mapping[str, Any],
    folder: str,
    template: str,
    forms: Mapping[str, Mapping[str, str]],
    v23: bool,
) -> bool:
    """Whether a collection looked at again (loose.sorted_out) is as it was written (before,
    the changes chosen for it): no tag to change, and no album now nearly whole in it."""
    said = before.get("loose") or {}
    if said.get("way") == ARTIST:
        return not any(g["whole"] for g in found["groups"])
    if said.get("way") != TOGETHER or not found["groups"]:
        return False
    plan = arranged(found, TOGETHER, str(said.get("name")), folder, template, forms, v23)
    return all(p["kind"] == TOGETHER for p in plan["loose"]["parts"]) and not any(
        c["tags"] or c["path"] for c in plan["changes"]
    )


def _parent(change: Mapping[str, Any], folder: str) -> str:
    path = change["path"]
    return str(path["to"]).rsplit("/", 1)[0] if path else folder
