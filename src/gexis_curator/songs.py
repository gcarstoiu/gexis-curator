# SPDX-License-Identifier: GPL-3.0-or-later
"""What Sort out looks up while it is open (decision 0128): a song by the names the user types,
what a file is from once the user says which song it is, the versions of an album (0130), and
the tags of the releases chosen.
Asked outside any job (finding.look_up); nothing is written."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from . import laid, loose, matching, wider
from .loose import PAGE, VARIOUS_ID, Asked, plainest
from .slots import SlotClient

# How many songs a search shows, and how many pages of an artist's recordings are read where
# MusicBrainz finds none by name, as a mirror without that search does: 2,000 of them.
SHOWN = 6
PAGES = 20
# A recording's length within this many seconds of the file's is as long.
NEAR = 5
# How many pages of an album's releases are read, 500 tracks each.
EDITION_PAGES = 6


def _ready(params: Mapping[str, Any], slots: SlotClient) -> Asked:
    matching.setup(slots, params["user_agent"], params.get("sources", ()), params["musicbrainz"])
    return matching._musicbrainz(params)


def _files(params: Mapping[str, Any], subject: str, names: Sequence[str]) -> dict[str, Any]:
    """Some of the folder's files as beets reads them, by their names."""
    from beets.library import Item, ReadError

    here = Path(params["root"]) / subject
    out = {}
    for name in names:
        try:
            item = Item.from_path(str(here / name))
        except (ReadError, OSError) as error:
            raise matching.Failed(f"{name} can’t be read now") from error
        if "/" in name:
            item["curator_name"] = name
        out[name] = item
    return out


# A song by its names ------------------------------------------------------------------------


def _named(ask: Asked, title: str, artist: str) -> list[Mapping[str, Any]]:
    """The recordings by these names, those spelled just so first."""
    out: dict[str, Mapping[str, Any]] = {}
    for close in (False, True):
        parts = [f"recording:({' AND '.join(wider.words(title, close))})"]
        if wider.words(artist):
            parts.append(f"artist:({' AND '.join(wider.words(artist, close))})")
        found = ask.get("recording", query=" AND ".join(parts), limit=25)
        out |= {str(r["id"]): r for r in found.get("recordings") or [] if str(r["id"]) not in out}
        if out:
            break
    return list(out.values())


def _by_artist(ask: Asked, artist: str) -> list[Mapping[str, Any]]:
    """An artist's recordings, read page by page."""
    found = ask.get("artist", query=f"artist:({' AND '.join(wider.words(artist))})", limit=1)
    who = next((str(a["id"]) for a in found.get("artists") or []), None)
    out: list[Mapping[str, Any]] = []
    for page in range(PAGES if who and who != VARIOUS_ID else 0):
        some = ask.get(
            "recording", artist=who, inc="artist-credits", limit=PAGE, offset=page * PAGE
        )
        out += some.get("recordings") or []
        if len(out) >= int(some.get("recording-count") or 0) or not some.get("recordings"):
            break
    return out


def search(_subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """The songs by the names typed, each with the album it is best known from. Of those with the
    same names, one as long as the file comes first, then one that isn't said to be live or
    another version, then the earliest. One on no album isn't shown: there would be nothing to
    write but its title."""
    ask = _ready(params, slots)
    title, artist = params["title"], params["artist"]
    found = _named(ask, title, artist)
    if not found and wider.words(artist):
        found = _by_artist(ask, artist)

    def near(recording: Mapping[str, Any]) -> float:
        named = wider.alike(recording.get("title"), title)
        by = wider.alike(wider.credited(recording), artist) if wider.words(artist) else 1.0
        return min(named, by)

    def order(recording: Mapping[str, Any]) -> tuple[Any, ...]:
        length, long = int(recording.get("length") or 0) / 1000, params.get("length")
        apart = 1 if not length or not long else 0 if abs(length - long) <= NEAR else 2
        other = bool(recording.get("video")), bool(recording.get("disambiguation"))
        date = recording.get("first-release-date") or "9999"
        return (-round(near(recording), 2), apart, *other, date)

    ranked = sorted((r for r in found if near(r) >= wider.ALIKE), key=order)
    songs = []
    for recording in ranked[: 2 * SHOWN]:
        albums = ask.albums(str(recording["id"]), pages=1)
        if not albums:
            continue
        best = min(albums.values(), key=plainest)
        year = best["date"][:4]
        songs.append(
            {
                "recording": str(recording["id"]),
                "title": recording.get("title") or "",
                "artist": wider.credited(recording),
                "says": recording.get("disambiguation") or "",
                "length": round(int(recording.get("length") or 0) / 1000) or None,
                "album": best["title"],
                "year": int(year) if year.isdigit() and year != "9999" else None,
                "albums": len(albums),
            }
        )
        if len(songs) == SHOWN:
            break
    return {"songs": songs}


# What it is from, and the tags of editions --------------------------------------------------


def known_as(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A file as the song the user says it is, as identifying keeps one it recognised
    (loose.sorted_out)."""
    ask = _ready(params, slots)
    items = _files(params, subject, [params["file"]])
    known = matching.Heard({params["file"]: [params["recording"]]})
    return loose.sorted_out(
        list(items.values()),
        known,
        ask,
        matching._release_with,
        lambda match: matching._proposal(match, {}, params, subject),
        matching._name,
        least=params["limits"][0],
        known=params["known"],
    )


def _listed(
    ask: Asked, name: str, status: str | None
) -> tuple[Mapping[str, Any] | None, list[dict[str, Any]]]:
    """An album (group) and the releases of it that have tracks, as laid.versions takes them."""
    listed, _ = wider.editions(ask, name, EDITION_PAGES, status=status, labels=False)
    group = loose.groups_of(listed).get(name)
    if group is None:
        return None, []
    rows = []
    for release in filter(wider.readable, listed):
        about = group["releases"][str(release["id"])]
        tracks = [
            {
                "disc": int(t.medium or 1),
                "track": loose.number_of(t),
                "title": t.title or "",
                "artist": t.artist or "",
                "recording": str(t.track_id),
                "length": round(float(t.length), 1) if t.length else None,
            }
            # beets reads the labels of a release, which weren't asked for: it has none.
            for t in matching.as_listed({"label-info": [], **release}).tracks
        ]
        rows.append(
            {
                "release": str(release["id"]),
                **{k: about[k] for k in ("official", "date", "country", "media", "says")},
                "tracks": tracks,
            }
        )
    return group, [r for r in rows if r["tracks"]]


def versions(_subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """The versions an album (group) came out in, from its official releases and those some of
    the folder's files are on (known). Only the official ones are asked for, unless one of the
    folder's songs is on another (unofficial) or none came: a list that is a fraction of the
    whole comes much sooner. No labels, which aren't shown here."""
    ask = _ready(params, slots)
    official = None if params.get("unofficial") else "official"
    group, rows = _listed(ask, params["group"], official)
    if official and not rows:
        group, rows = _listed(ask, params["group"], None)
    if group is None:
        raise matching.Failed("MusicBrainz has no release of that album.")
    known = set(params["known"])
    kept = [r for r in rows if r["official"] or r["release"] in known]
    if not (kept := kept or rows):
        raise matching.Failed("None of that album’s releases lists its tracks.")
    return {
        "album": {
            **{k: group[k] for k in ("title", "artist", "kinds", "second")},
            "year": loose.year_of(group["date"]),
        },
        "versions": laid.versions(kept),
    }


def listed(match: Any) -> list[dict[str, Any]]:
    """Every track of the release a look-up read, by disc and number: as the versions of an album
    keep them (laid.versions) and what was found for a folder keeps them (found["lists"])."""
    tracks = [
        {
            "disc": int(t.medium or 1),
            "track": loose.number_of(t),
            "title": t.title or "",
            "artist": t.artist or "",
            "recording": str(t.track_id),
            "length": round(float(t.length), 1) if t.length else None,
        }
        for t in (*match.mapping.values(), *match.extra_tracks)
    ]
    return sorted(tracks, key=lambda t: (t["disc"], t["track"]))


def tags(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """What the releases chosen (wanted: the files of each) change in their files; pairs: the
    tracks the files are, by the release, where that was said. And the tracks of each release
    that wasn't said (lists), as they were read for this anyway."""
    _ready(params, slots)
    pairs = params.get("pairs") or {}
    lists: dict[str, list[dict[str, Any]]] = {}

    def look_up(items: Sequence[Any], release: str) -> Any:
        match = matching._release_with(items, release)
        if match is not None and release not in pairs:
            lists[release] = listed(match)
        return match

    # What was heard of each file counts before its title does (matching._strangers).
    heard = {n: list(s.get("recordings") or []) for n, s in params["songs"].items()}

    def propose(release: str) -> Callable[[Any], dict[str, Any]]:
        """The changes a release makes, with the pairs of it: the files the user put on a track
        stay on it."""
        return lambda match: matching._proposal(
            match, heard, {**params, "pairs": pairs.get(release)}, subject
        )

    changes = {
        release: loose.changed(
            _files(params, subject, names),
            params["songs"],
            release,
            look_up,
            propose(release),
            pairs.get(release),
        )
        for release, names in params["wanted"].items()
    }
    return {"changes": changes, "lists": lists}
