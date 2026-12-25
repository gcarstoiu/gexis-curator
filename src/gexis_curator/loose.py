# SPDX-License-Identifier: GPL-3.0-or-later
"""Loose tracks: a folder of single tracks from many albums (decision 0097). Matched as one
album, it was offered whichever release came least far from it: 60 tracks of 60 albums were
a compilation of 48 none of them was on, whose tags Use would have written into 48 files."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Any

# From this many albums, or artists where no album is named, a folder can be loose tracks.
SEVERAL = 3
# A release further from the folder than this doesn't explain it. The 60 tracks' best was at
# 0.68; a folder that is one album, badly tagged, is nearer.
FAR = 0.5


def _names(values: Sequence[Any]) -> Counter[str]:
    return Counter(" ".join(str(v).split()).casefold() for v in values if v and str(v).strip())


def recognised(
    tags: Sequence[Mapping[str, Any]], candidates: Sequence[Mapping[str, Any]]
) -> dict[str, Any] | None:
    """Whether a folder's files, by their album and artist tags, are loose tracks, and of
    how many albums (None where they don't say); None for a folder that may be one album.
    One release that explains the folder decides first: a box of many discs in one folder
    names an album for each."""
    if len(tags) < SEVERAL:
        return None
    best = candidates[0] if candidates else None
    if best is not None:
        on_it = len(best.get("files") or [])
        if best["distance"] <= FAR and on_it * 2 >= len(tags):
            return None
        # AcoustID heard at least half of the files on it: it is that release.
        if best["acoustid"]["agree"] * 2 >= len(tags):
            return None
    albums = _names([t.get("album") for t in tags])
    if albums.total() * 2 >= len(tags):
        if len(albums) < SEVERAL or max(albums.values()) * 2 >= len(tags):
            return None
        return {"albums": len(albums)}
    # Few of them name an album: by their artists, of whom an album has one, or is a
    # compilation, which a release would have explained.
    artists = _names([t.get("artist") for t in tags])
    if artists.total() * 2 < len(tags):
        return None
    if len(artists) < SEVERAL or max(artists.values()) * 2 >= len(tags):
        return None
    return {"albums": None}


# Each track recognised on its own -----------------------------------------------------

# Tracks that make up an album by themselves: this many, and at least half of it.
WHOLE = 3
# AcoustID can name several recordings for one sound; the first few are looked at.
HEARD = 5
PAGE = 100
PAGES = 20
# A search answer this good (of 100) can be the album or recording the tags name.
SCORE = 90
_TYPES = {"Album": 0, "EP": 1, "Single": 2}


def plain(name: Any) -> str:
    """A title to compare: letters and digits only, whatever the accents and the case."""
    flat = unicodedata.normalize("NFKD", str(name or "")).casefold()
    return "".join(c for c in flat if c.isalnum())


def _album_names(tag: Any) -> set[str]:
    """What an album tag can stand for: itself, and without what stands in brackets at its
    end, such as "(Deluxe Edition)" or "[Disc 1]"."""
    text = str(tag or "")
    names = {plain(text), plain(re.sub(r"\s*[(\[][^()\[\]]*[)\]]\s*$", "", text))}
    return names - {""}


Group = dict[str, Any]


def groups_of(releases: Sequence[Mapping[str, Any]]) -> dict[str, Group]:
    """The albums (release groups) a recording is on, from the releases MusicBrainz lists."""
    out: dict[str, Group] = {}
    for release in releases:
        group = release.get("release-group") or {}
        if not group.get("id"):
            continue
        album = out.setdefault(
            str(group["id"]),
            {
                "group": str(group["id"]),
                "title": group.get("title") or "",
                "type": group.get("primary-type"),
                # A compilation, live, a remix, a soundtrack and the like.
                "second": bool(group.get("secondary-types")),
                "date": group.get("first-release-date") or "9999",
                "official": False,
                "releases": {},
            },
        )
        official = release.get("status") == "Official"
        album["official"] |= official
        album["releases"][str(release["id"])] = {
            "official": official,
            "date": release.get("date") or "9999",
            "tracks": sum(int(m.get("track-count") or 0) for m in release.get("media") or []),
        }
    return out


def plainest(album: Group) -> tuple[Any, ...]:
    """The album a track is best known from: official, no compilation, an album before an EP
    before a single, then the earliest. Right for 50 of 50 tracks of the freely licensed
    sample, and for six well-known recordings on up to 267 albums (decision 0097)."""
    kind = _TYPES.get(str(album["type"]), len(_TYPES))
    return (not album["official"], album["second"], kind, album["date"], album["group"])


def _release(album: Group, holds: Mapping[str, int]) -> tuple[str, int]:
    """The release of an album its files are matched to, and how many tracks it has: the one
    most of them are on, official, the earliest, the shortest."""
    rows = album["releases"]
    best = min(
        rows,
        key=lambda r: (
            -holds.get(r, 0),
            not rows[r]["official"],
            rows[r]["date"],
            rows[r]["tracks"],
            r,
        ),
    )
    return best, int(rows[best]["tracks"])


def assigned(
    files: Mapping[str, Mapping[str, Any]], held: Mapping[str, Mapping[str, Group]]
) -> list[dict[str, Any]]:
    """Which album each file goes with. files: each one's recordings and album tag; held: the
    albums each recording is on. The album it was from when it was sorted out before; else the
    one its tag names, if it is on it; else one that enough of the folder is on; else the one
    the track is best known from."""
    options: dict[str, dict[str, Group]] = {}
    on: dict[str, Counter[str]] = {}  # of each album, how many files each release holds
    share: Counter[str] = Counter()
    albums: dict[str, Group] = {}
    for name, file in files.items():
        mine: dict[str, Group] = {}
        for recording in file["recordings"]:
            for key, album in held.get(recording, {}).items():
                known = albums.setdefault(key, {**album, "releases": {}})
                known["releases"].update(album["releases"])
                known["official"] |= album["official"]
                there = mine.setdefault(key, {**album, "releases": {}})
                there["releases"].update(album["releases"])
        options[name] = mine
        for key, album in mine.items():
            share[key] += 1
            on.setdefault(key, Counter()).update(list(album["releases"]))

    def enough(key: str, count: int) -> bool:
        return count >= WHOLE and count * 2 >= _release(albums[key], on[key])[1]

    chosen: dict[str, list[str]] = {}
    for name, file in files.items():
        mine = options[name]
        if not mine:
            continue
        said = _album_names(file.get("album"))
        named = [k for k in mine if said & _album_names(albums[k]["title"])]
        shared = [k for k in mine if enough(k, share[k])]
        before = [k for k in mine if file.get("release") in mine[k]["releases"]]
        if before:
            key = before[0]
        elif named:
            key = min(named, key=lambda k: plainest(albums[k]))
        elif shared:
            key = min(shared, key=lambda k: (-share[k], plainest(albums[k])))
        else:
            key = min(mine, key=lambda k: plainest(albums[k]))
        chosen.setdefault(key, []).append(name)
    out = []
    for key, names in chosen.items():
        holds: Counter[str] = Counter()
        for name in names:
            holds.update(list(options[name][key]["releases"]))
        release, tracks = _release(albums[key], holds)
        out.append(
            {
                "group": key,
                "release": release,
                "tracks": tracks,
                "files": names,
                "whole": len(names) >= WHOLE and len(names) * 2 >= tracks,
            }
        )
    return sorted(out, key=lambda g: (not g["whole"], -len(g["files"]), g["files"][0]))


# The worker's side ---------------------------------------------------------------------


class Asked:
    """Requests to MusicBrainz about single recordings, each waiting its turn like any other
    (matching.install_hook). A busy service is asked again: with hundreds of tracks, one
    refusal would lose what was found for all of them."""

    TRIES = 4

    def __init__(self, base: str, session: Any, failed: type[Exception]) -> None:
        self.base, self.session, self.failed = base, session, failed

    def get(self, path: str, **params: Any) -> dict[str, Any]:
        why = ""
        for _ in range(self.TRIES):
            try:
                answer = self.session.get(
                    self.base + path, params={"fmt": "json", **params}, timeout=60
                )
            except Exception as error:  # requests' errors, without importing requests here
                why = f"MusicBrainz couldn't be reached ({type(error).__name__})"
                continue
            if answer.status_code == 200:
                try:
                    return dict(answer.json())
                except ValueError:
                    why = "MusicBrainz gave an answer that isn't JSON"
                    continue
            if answer.status_code in (400, 404):
                return {}  # a recording merged away or removed, or a name it can't search for
            why = f"MusicBrainz answered HTTP {answer.status_code}"
        raise self.failed(why)

    def albums(self, recording: str, pages: int = PAGES) -> dict[str, Group]:
        """The albums a recording is on, with their releases."""
        releases: list[Mapping[str, Any]] = []
        for page in range(pages):
            found = self.get(
                "release",
                recording=recording,
                inc="release-groups+media",
                limit=PAGE,
                offset=page * PAGE,
            )
            some = found.get("releases") or []
            releases += some
            if not some or len(releases) >= int(found.get("release-count") or 0):
                break
        return groups_of(releases)

    def by_tags(self, tags: Mapping[str, Any]) -> list[str]:
        """The recordings a file's title, artist and album name: searched for, and where that
        gives none (a mirror needn't hold every search), on the album its tag names."""
        title, artist = str(tags.get("title") or ""), str(tags.get("artist") or "")
        if not plain(title) or not plain(artist):
            return []

        def said(text: str) -> str:
            return '"' + re.sub(r'(["\\])', r"\\\1", text) + '"'

        found = self.get(
            "recording", query=f"recording:{said(title)} AND artist:{said(artist)}", limit=25
        )
        out = [
            str(r["id"])
            for r in found.get("recordings") or []
            if int(r.get("score") or 0) >= SCORE
            and plain(r.get("title")) == plain(title)
            and plain(artist) in _credited(r)
        ]
        if out or not tags.get("album"):
            return out[:HEARD]
        found = self.get(
            "release",
            query=f"release:{said(str(tags['album']))} AND artist:{said(artist)}",
            limit=5,
        )
        for release in found.get("releases") or []:
            if int(release.get("score") or 0) < SCORE:
                continue
            full = self.get(f"release/{release['id']}", inc="recordings")
            for medium in full.get("media") or []:
                for track in medium.get("tracks") or []:
                    if plain(track.get("title")) == plain(title):
                        return [str(track["recording"]["id"])]
        return []


def _credited(recording: Mapping[str, Any]) -> set[str]:
    """An artist credit as printed, and each artist of it."""
    credit = recording.get("artist-credit") or []
    whole = "".join(str(c.get("name", "")) + str(c.get("joinphrase") or "") for c in credit)
    return {plain(whole)} | {plain(c.get("name")) for c in credit}


# A file's album-level tags that a collection takes in place of its album's, as they are
# now: what an arrangement (arranged) changes them from.
OWN = (
    "album",
    "albumartist",
    "albumartists",
    "albumartist_sort",
    "track",
    "tracktotal",
    "disc",
    "disctotal",
    "albumtype",
    "albumtypes",
    "comp",
    "mb_releasetrackid",
    "mb_albumid",
    "mb_releasegroupid",
    "mb_albumartistid",
    "mb_albumartistids",
)


def sorted_out(
    items: Sequence[Any],
    recordings: Mapping[str, list[str] | None],
    ask: Asked,
    lookup: Callable[[Sequence[Any], str], Any],
    propose: Callable[[Any], dict[str, Any]],
    name_of: Callable[[Any], str],
    before: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Each file of the folder recognised on its own, and what its album's tags change in it.
    lookup: a release as beets reads it, with some files; propose: its changes (matching.py);
    before: the release each track of a collection was from when it was sorted out."""
    own = {name_of(item): {f: item.get(f) or None for f in OWN} for item in items}
    by_name = {name_of(item): item for item in items}
    files: dict[str, dict[str, Any]] = {}
    for name, item in by_name.items():
        heard = [r for r in recordings.get(name) or []][:HEARD]
        how = "sound"
        if not heard:
            tagged = str(item.get("mb_trackid") or "")
            heard, how = ([tagged], "id") if tagged else (ask.by_tags(item), "tags")
        files[name] = {
            "recordings": heard,
            "album": item.get("album"),
            "how": how,
            "release": (before or {}).get(name),
        }
    held: dict[str, dict[str, Group]] = {}
    for file in files.values():
        for recording in file["recordings"]:
            if recording not in held:
                held[recording] = ask.albums(recording)
    out: dict[str, Any] = {"groups": [], "changes": [], "unknown": []}
    for group in assigned(files, held):
        match = lookup([by_name[n] for n in group["files"]], group["release"])
        fits = _paired(match, group["files"], by_name, files) if match is not None else {}
        out["unknown"] += [n for n in group["files"] if n not in fits]
        if not fits:
            continue
        match.mapping = {by_name[n]: track for n, track in fits.items()}
        info = match.info
        tracks = len(info.tracks)
        out["changes"] += [
            {**c, "own": own[c["file"]], "recordings": files[c["file"]]["recordings"]}
            for c in propose(match)["changes"]
        ]
        out["groups"].append(
            {
                "release": str(info.album_id),
                "release_group": info.get("releasegroup_id"),
                "title": info.get("album") or "",
                "artist": info.get("artist") or "",
                "year": info.get("original_year") or info.get("year") or None,
                "tracks": tracks,
                "files": list(fits),
                "whole": len(fits) >= WHOLE and len(fits) * 2 >= tracks,
                "how": sorted({files[n]["how"] for n in fits}),
            }
        )
    placed = {n for g in out["groups"] for n in g["files"]} | set(out["unknown"])
    out["unknown"] = sorted([*out["unknown"], *(n for n in by_name if n not in placed)])
    return out


def _paired(
    match: Any,
    names: Sequence[str],
    items: Mapping[str, Any],
    files: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Which track of the release each file is: the one that is its recording, never the one
    beets thought nearest by its length. The same recording twice is the same track twice. A
    recording MusicBrainz has merged into another is known by its title."""
    every = [*match.mapping.values(), *match.extra_tracks]
    out: dict[str, Any] = {}
    for name in names:
        heard = files[name]["recordings"]
        title = plain(items[name].get("title"))
        out[name] = next(
            (t for t in every if t.track_id in heard),
            next((t for t in every if title and plain(t.title) == title), None),
        )
    return {name: track for name, track in out.items() if track is not None}


def summary(found: Mapping[str, Any]) -> dict[str, Any]:
    """What Identify's row says of a folder sorted out."""
    known = sum(len(g["files"]) for g in found["groups"])
    return {
        "albums": len(found["groups"]),
        "known": known,
        "files": known + len(found["unknown"]),
        "whole": sum(bool(g["whole"]) for g in found["groups"]),
    }
