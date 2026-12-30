# SPDX-License-Identifier: GPL-3.0-or-later
"""Release tags looked up again (decision 0131): what the release an album's files name says now
that isn't in them. Always that same release, each file on the track it is on already; no file
or folder gets another name. It is one of Library's actions (jobs.FINDS), so what is found is
written at once and undone as theirs is. What identifying writes is written, in the same form;
what was typed by hand stays unless the refresh was told otherwise."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from . import credits, fresh, matching
from .editing import restore
from .jobs import Hooks
from .loose import number_of, plain
from .one_go import OneGo
from .proposals import IN_PREVIEW, MatchService
from .slots import SlotClient
from .spelling import respelt

SOURCE = "MusicBrainz"
# What each tag is called where a refresh shows what it was and is.
CALLED = {
    "title": "Title",
    "artist": "Artist",
    "artists": "Artists",
    "artist_sort": "Artist, for sorting",
    "album": "Album",
    "albumartist": "Album artist",
    "albumartists": "Album artists",
    "albumartist_sort": "Album artist, for sorting",
    "track": "Number",
    "tracktotal": "Tracks on the disc",
    "disc": "Disc",
    "disctotal": "Discs",
    "albumtype": "Release type",
    "albumtypes": "Release types",
    "comp": "Compilation",
    "label": "Label",
    "country": "Country",
    "disctitle": "Disc title",
    "composers": "Composer",
    "composer_sort": "Composer, for sorting",
    "lyricists": "Lyricist",
    "arrangers": "Arranger",
    "remixers": "Remixer",
    "isrc": "ISRC",
    "catalognum": "Catalogue number",
    "barcode": "Barcode",
    "asin": "ASIN",
    "albumstatus": "Status",
    "media": "Format",
    "script": "Script",
    "language": "Language",
    "albumdisambig": "Disambiguation",
    "conductors": "Conductor",
    "performers": "Performers",
    "producers": "Producer",
    "engineers": "Engineer",
    "mixers": "Mixer",
    "work": "Work",
    "movementname": "Movement",
    "movement": "Movement number",
}
_DATES = {"date": "Release date", "original": "First released"}
IDS = "MusicBrainz IDs"
# A field that says again what another does, not shown beside it.
_AGAIN = {
    "artists": "artist",
    "artist_sort": "artist",
    "albumartists": "albumartist",
    "albumartist_sort": "albumartist",
    "albumtypes": "albumtype",
    "composer_sort": "composers",
}
# What a release gives as a list, by the field that Edit has for it in the same tag.
_LISTS = {
    "artists": "artist",
    "albumartists": "albumartist",
    "albumtypes": "albumtype",
    "composers": "composer",
    "lyricists": "lyricist",
    "arrangers": "arranger",
}
# The fields an artist's name is in.
_NAMED = frozenset({"artist", "artists", "albumartist", "albumartists"})


# The worker's side --------------------------------------------------------------------------


def _paired(match: Any, items: Sequence[Any]) -> dict[Any, Any]:
    """Which track of the release each file is, by the IDs it names: the track's, else the
    recording's. Where MusicBrainz has given those others since, by the disc and the number it
    has, if the title there is its own and no other file names that track: where one was taken
    off the release, the numbers after it are other songs'. Any other file is on none."""
    every = [*match.mapping.values(), *match.extra_tracks]
    spots = {(int(t.medium or 1), number_of(t)): t for t in every}
    out: dict[Any, Any] = {}
    guessed: dict[Any, Any] = {}
    for item in items:
        at = spots.get((int(item.get("disc") or 1), int(item.get("track") or 0)))
        recording, track = item.get("mb_trackid"), item.get("mb_releasetrackid")
        by_track = [t for t in every if track and matching._ids(t)[1] == track]
        by_recording = [t for t in every if recording and t.track_id == recording]
        # The same recording can be on a release twice: the one where the file is.
        named = by_track or ([at] if at in by_recording else by_recording)
        if len(named) == 1:
            out[item] = named[0]
        elif not named and at is not None:
            guessed[item] = at
    taken = {id(t) for t in out.values()}
    for item, at in guessed.items():
        title = plain(item.get("title"))
        if title and title == plain(at.title) and id(at) not in taken:
            out[item] = at
    return out


def _typed(hand: Sequence[str]) -> set[str]:
    """The fields edited by hand, with those that say the same: what a release gives as a list,
    and the other parts of a date."""
    out = set(hand)
    out |= {f for f, of in _LISTS.items() if of in out}
    for parts in matching._DATES.values():
        if out.intersection(parts):
            out.update(parts)
    return out


def _stay(
    change: dict[str, Any], typed: set[str], spelt: Sequence[Mapping[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """A file's change without what the user typed, and that by itself: the fields edited by
    hand, and an artist's name in the one spelling the user chose for it."""

    def chosen(tag: Mapping[str, Any]) -> bool:
        return tag["field"] in typed or (
            tag["field"] in _NAMED
            and any(respelt(tag["to"], one["from"], one["to"]) == tag["from"] for one in spelt)
        )

    kept = [t for t in change["tags"] if chosen(t)]
    if not kept:
        return change, None
    fields = {t["field"] for t in kept}
    names = {**(change.get("names") or {}), **{t["field"]: t["from"] for t in kept}}
    names = {k: v for k, v in names.items() if k in matching.NAMING and v not in (None, "", 0)}
    dates = change.get("dates") or {}
    theirs = {k: v for k, v in dates.items() if fields.intersection(matching._DATES[k])}
    left = {k: v for k, v in change.items() if k not in ("credit", "dates")} | {
        "tags": [t for t in change["tags"] if t not in kept],
        "names": names,
    }
    if rest := {k: v for k, v in dates.items() if k not in theirs}:
        left["dates"] = rest
    if "credit" in change and not fields & _NAMED:
        left["credit"] = change["credit"]
    return left, {**change, "tags": kept, "dates": theirs}


def _shown(field: str, value: Any) -> Any:
    if field == "performers":
        return [credits._as_text(pair) for pair in value or []]
    return ("Yes" if value else "No") if field == "comp" else value


def rows(changes: Sequence[Mapping[str, Any]], spots: Mapping[str, str]) -> list[dict[str, str]]:
    """What changes, as a refresh shows it: once what all the files have the same, else by the
    track (spots: what each file's is called)."""
    each: dict[tuple[str, str, str], list[str]] = {}
    ids: dict[str, str] | None = None
    for change in changes:
        tags = {t["field"]: t for t in change["tags"]}
        said = [
            fresh.row(_DATES[key], *pair)
            for key, pair in (change.get("dates") or {}).items()
            if pair[0] != pair[1]
        ]
        for field, tag in tags.items():
            if field in CALLED and _AGAIN.get(field) not in tags:
                was, to = _shown(field, tag["from"]), _shown(field, tag["to"])
                said.append(fresh.row(CALLED[field], was, to))
        named = [t for f, t in tags.items() if f.startswith("mb_")]
        if named and ids is None:
            first = next((t for t in named if t["field"] == "mb_albumid"), named[0])
            ids = fresh.row(IDS, first["from"], first["to"])
        for one in said:
            files = each.setdefault((one["field"], one["was"], one["to"]), [])
            files.append(str(change["file"]))
    out = []
    for (called, was, to), files in each.items():
        if len(files) == len(spots):
            out.append(fresh.row(called, was, to))
            continue
        for file in files:
            at = spots[file] if called == CALLED["title"] else f"{spots[file]}, {called.lower()}"
            out.append(fresh.row(at, was, to))
    return out or ([ids] if ids else [])


def _spots(pairs: Mapping[Any, Any]) -> dict[str, str]:
    discs = {int(t.medium or 1) for t in pairs.values()}
    return {
        matching._name(i): (f"Disc {int(t.medium or 1)}, track " if len(discs) > 1 else "Track ")
        + str(number_of(t))
        for i, t in pairs.items()
    }


def _nothing(why: str, kept: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    same = None if kept else {"tags": 1}
    return {
        "state": "refused",
        "reason": why,
        "code": "none",
        "fresh": fresh.came(kept=kept, same=same),
    }


def look_up(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A unit: what the releases an album's files name say now that isn't in them."""
    matching.setup(slots, params["user_agent"], params["sources"], params["musicbrainz"])
    items = matching._items(Path(params["root"]), subject, params["skip"], params["pieces"])
    each: dict[str, list[Any]] = {}
    for item in items:
        release = str(item.get("mb_albumid") or "").strip().lower()
        if matching._MBID.fullmatch(release):
            each.setdefault(release, []).append(item)
    if not each:
        return _nothing("Its files name no MusicBrainz release, which tags are looked up by.")
    again = fresh.asked(params)
    mine = again is not None and again.mine
    typed = _typed(params["hand"])
    changes: list[dict[str, Any]] = []
    new: list[dict[str, str]] = []
    stays: list[dict[str, str]] = []
    now: dict[str, str] = {}
    for release, its in each.items():
        try:
            match = matching._release_with(its, release)
        except matching.Failed:
            why = f"{SOURCE} didn’t answer. Try again later."
            return {"state": "refused", "reason": why, "code": "service"}
        if match is None:
            continue
        now[release] = str(match.info.album_id)
        pairs = _paired(match, its)
        if not pairs:
            continue
        match.mapping = pairs
        found = matching._proposal(match, {}, {**params, "names": False}, subject)["changes"]
        each_ones = [(c, None) if mine else _stay(c, typed, params["spelt"]) for c in found]
        left = [change for change, _ in each_ones]
        spots = _spots(pairs)
        changes += left
        new += rows(left, spots)
        stays += rows([kept for _, kept in each_ones if kept], spots)
    kept_ones = [fresh.entry("tags", stays, source=SOURCE)] if stays else []
    if not any(c["tags"] for c in changes):
        if not now:
            why = f"{SOURCE} no longer has the release its files name, so its tags stay."
        elif not changes:
            why = "None of its files is on a track of its release any more, so its tags stay."
        elif kept_ones:
            why = f"Only what you typed yourself is not as {SOURCE} has it, and that stays."
        else:
            why = f"Its tags are as {SOURCE} has them."
        return _nothing(why, kept_ones)
    written = {t["field"] for c in changes for t in c["tags"]}
    return {
        "state": "edited",
        "changes": changes,
        # The release each names now: one MusicBrainz has merged into another is that one.
        "now": now,
        "freed": [f for f in params["hand"] if written & _typed([f])] if mine else [],
        "fresh": fresh.came([fresh.entry("tags", new, source=SOURCE)], kept_ones),
    }


# The service's side -------------------------------------------------------------------------

WAITS = "Changes to it wait to be written. Try them again or drop them first, on the album’s page."


def _spelt(service: MatchService, library: int) -> list[dict[str, Any]]:
    """The names the user chose one spelling of in a library, as Library's artists were given
    one name."""
    rows = service.jobs.conn.execute(
        "SELECT json_extract(params, '$.respell') FROM jobs WHERE kind = 'apply'"
        " AND json_extract(params, '$.find') = 'names' AND json_extract(params, '$.library') = ?",
        (library,),
    ).fetchall()
    return [json.loads(row[0]) for row in rows if row[0]]


def _as_now(candidates: Sequence[Any], was: str | None, now: str | None) -> list[Any]:
    """The releases found for an album, with the one it is on under the ID it has now too."""
    if was == now or any(c["release"] == now for c in candidates):
        return list(candidates)
    return [*({**c, "release": now} for c in candidates if c["release"] == was), *candidates]


def tag_hooks(service: MatchService, one: OneGo, store: fresh.Store | None = None) -> Hooks:
    def known(job: dict[str, Any], folder: str) -> dict[str, Any] | None:
        """An album something else waits for isn't looked up: that would be lost under it."""
        found = service.proposals.find(int(job["params"]["library"]), folder)
        if found is None or found["state"] not in IN_PREVIEW:
            return None
        return {"state": "refused", "reason": WAITS, "code": "busy"}

    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        library = service.libraries.found(job["params"]["library"])
        if library is None:
            return dict(job["params"])
        one.taken(job, folder)
        found = service.proposals.find(library["id"], folder) or {}
        return {
            **job["params"],
            **service.params(library, folder),
            "root": library["folder"],
            "hand": (found.get("detail") or {}).get("hand") or [],
            "spelt": _spelt(service, library["id"]),
        }

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        library = job["params"]["library"]
        detail = fresh.taken_out(store, job, folder, detail)
        found = service.proposals.find(library, folder)
        if found is None:
            return detail
        if outcome != "done" or detail.get("state") != "edited":
            why = str(detail) if outcome != "done" else str(detail.get("reason"))
            code = str(detail.get("code") or "") if isinstance(detail, dict) else "other"
            if found["state"] == "editing":
                restore(service.proposals, found, None if code == "none" else why)
            return {
                "state": "nothing" if code == "none" else "not edited",
                "reason": why,
                "code": code,
            }
        before = found["detail"].get("pre_edit") or {}
        was = (before.get("chosen") or {}).get("release")
        now = detail["now"]
        release = now.get(was) or was or (next(iter(now.values())) if len(now) == 1 else None)
        chosen = {
            # The album stays on its release, which keeps it in Library (decision 0079).
            "release": release,
            "changes": detail["changes"],
            "cover": None,
            "by_hand": [],
            "tags": True,
            **({"freed": detail["freed"]} if detail["freed"] else {}),
        }
        extra = {
            **found["detail"],
            "edit_error": None,
            "seen": service.libraries.signature(library, folder),
        }
        candidates = _as_now(found["candidates"], was, release)
        service.proposals.keep(library, folder, "edited", candidates, chosen, extra, job["id"])
        return {"state": "edited", "files": sum(1 for c in detail["changes"] if c["tags"])}

    return Hooks(prepare=prepare, record=record, then=one.then, known=known)
