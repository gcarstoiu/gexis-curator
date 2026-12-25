# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the names in a folder's tags don't find its release (decision 0103): what else says
which one it is. Its folder's and files' names where the tags hold none; the releases most of
what AcoustID heard is on; names spelled slightly differently; and every edition of the album
found, where beets looks at five releases of its search."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from difflib import SequenceMatcher
from typing import Any

from .loose import HEARD, PAGE, Asked, Group, groups_of, plain, plainest

# beets' own mark for a match that may well be right (config_default.yaml: medium_rec_thresh).
# Further from the folder than this, a release found by its names may be another album.
NEAR = 0.25
# Of how many files it is asked which releases they are on, spread over the folder: the album
# most of them share, where asking for every file would cost a request each.
SOUNDED = 4
# How many pages of a recording's releases, and of an album's editions (500 tracks a page).
SOUND_PAGES = 3
EDITION_PAGES = 2
# How much of two names is the same where one is the other misspelled: two letters swapped in a
# name of four leave this much.
ALIKE = 0.75
# How many albums each way gives, whose editions are then compared with the files.
ALBUMS = 2
# A release of more tracks than this has them in another request: a box of many discs.
LONGEST = 500

# Names -----------------------------------------------------------------------------------

_NOTHING = {"", "unknown", "unknownartist", "unknownalbum", "unknowntitle", "noartist", "notitle"}
_NUMBERED = re.compile(r"(?:audio ?)?(?:track|titel|title|piste|pista|traccia|faixa) ?\d+", re.I)
_GUEST = re.compile(r"\s*[(\[]?\s*\b(?:feat|ft|featuring)\b.*$", re.I)


def blank(name: Any) -> bool:
    """Whether a tag says nothing: empty, or what a ripper writes where it knows none."""
    text = " ".join(str(name or "").split())
    return plain(text) in _NOTHING or _NUMBERED.fullmatch(text) is not None


def one_artist(tags: Sequence[Mapping[str, Any]]) -> bool:
    """Whether an album is its artist's, though its tracks name guests: beets looks among
    Various Artists alone once two of them name different artists, and found another album of
    the same title. By the album artist, else by the artist most of the tracks are led by."""
    said = {plain(t.get("albumartist")) for t in tags}
    if len(said) == 1 and (only := said.pop()):
        return only not in ("variousartists", "various", "va", "unknown")
    if any(t.get("comp") for t in tags):
        return False
    leads = Counter(plain(_GUEST.sub("", str(t.get("artist") or ""))) for t in tags)
    lead, count = leads.most_common(1)[0] if leads else ("", 0)
    return bool(lead) and lead not in ("variousartists", "various", "va") and count * 2 > len(tags)


_YEAR = r"(?:19|20)\d\d(?:[-.]\d\d){0,2}"
_FORMAT = (
    r"flac|alac|mp3|aac|m4a|ogg|opus|wav|ape|dsd|sacd|lossless|web|vbr|cbr|v0|v2|\d{2,3} ?kbps"
    r"|320|256|192|\d\d ?-?bit|\d\d(?:[.,]\d)? ?khz"
)
# What stands beside an album's name in a folder's: anything in square or curly brackets, and
# a year or a format in round ones.
_BESIDE = re.compile(
    rf"[\[{{][^\[\]{{}}]*[\]}}]|\(\s*{_YEAR}\s*\)|\([^()]*\b(?:{_FORMAT})\b[^()]*\)", re.I
)
_DISC = re.compile(r"(?:cd|dis[ck]|vinyl|lp|cassette)[\W_]*\d+.*", re.I)
_DASH = re.compile(r"\s+[-–—]\s+")


def _spaced(name: str) -> str:
    return name.replace("_", " ") if " " not in name else name


def _parts(name: str) -> list[str]:
    """What a folder's name holds, apart from years and formats."""
    if re.search(rf"-{_YEAR}(?:-\w+)?$", name) and " " not in name:
        # Artist_Name-Album_Name-WEB-2008-GROUP
        pieces = [_spaced(p) for p in name.split("-")]
        return [p for p in pieces[:2] if p]
    text = " ".join(_BESIDE.sub(" ", _spaced(name)).split())
    pieces = [p.strip(" .-") for p in _DASH.split(f" {text} ".replace(" - ", "  -  "))]
    named = [p for p in pieces if p and not re.fullmatch(_YEAR, p)]
    if named:
        first = re.sub(rf"^{_YEAR}\s*[-–.]\s*(?=\S)", "", named[0])
        return [first, *named[1:]]
    return [p for p in pieces if p] or [_spaced(name).strip()]


def of_folder(folder: str) -> tuple[str, str, int]:
    """The artist, the album and the year a folder's name says: Artist/2008 - Album,
    Artist/Album (2008), Artist - Album [FLAC] and the like. Any can be missing."""
    names = [n for n in folder.split("/") if n]
    while len(names) > 1 and _DISC.fullmatch(names[-1]):
        names.pop()
    if not names:
        return "", "", 0
    here = _parts(names[-1])
    above = _parts(names[-2])[0] if len(names) > 1 else ""
    album = " - ".join(here[1:]) if len(here) > 1 else here[0]
    # Of a name that is only a year, that is the album: 1999.
    years = re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", names[-1].replace(album, " "))
    # The first of several parts is the artist, also where the folder above names a genre.
    return here[0] if len(here) > 1 else above, album, int(years[-1]) if years else 0


_NUMBER_FIRST = re.compile(
    r"(?:(?:audio ?)?(?:track|titel|title|piste|pista|traccia|faixa) ?)?"
    r"(?:\d[-.] ?)?(\d{1,3})(?:(?:\s*[-.)]\s*|\s+)(.*))?",
    re.I,
)
_NUMBER_LATER = re.compile(r".*?\s-\s(?:\d[-.] ?)?(\d{1,3})\s*[-.]?\s+(?:-\s+)?(.+)")


def of_files(names: Sequence[str]) -> dict[str, tuple[int, str]]:
    """The track number and title each file's name says, 0 and "" where it says none."""
    stems = {n: _spaced(n.rsplit("/", 1)[-1].rpartition(".")[0]).strip() for n in names}
    out: dict[str, tuple[int, str]] = {}
    for pattern in (_NUMBER_FIRST, _NUMBER_LATER):
        found = {n: pattern.fullmatch(stem) for n, stem in stems.items()}
        # A number is a track's only where most of the files start with one.
        if sum(m is not None for m in found.values()) * 2 > len(stems):
            out = {
                n: (int(m[1]), (m[2] or "").strip()) if m else (0, stems[n])
                for n, m in found.items()
            }
            break
    else:
        out = {n: (0, stem) for n, stem in stems.items()}
    if all(track > 100 for track, _ in out.values()):
        # 101 is the first of disc 1.
        out = {n: (track % 100, title) for n, (track, title) in out.items()}
    # "Artist - Title" on each: the same first part is no part of a title.
    first = {title.split(" - ", 1)[0] for _, title in out.values()}
    if len(out) > 1 and len(first) == 1 and all(" - " in title for _, title in out.values()):
        out = {n: (track, title.split(" - ", 1)[1]) for n, (track, title) in out.items()}
    return {n: (track, "" if blank(title) else title) for n, (track, title) in out.items()}


# Albums ----------------------------------------------------------------------------------


def _spread(names: Sequence[str], count: int) -> list[str]:
    """This many of the names, from the first to the last."""
    if len(names) <= count:
        return list(names)
    return [names[i * (len(names) - 1) // (count - 1)] for i in range(count)]


def by_sound(ask: Asked, heard: Mapping[str, Sequence[str] | None]) -> list[Group]:
    """The albums most of the files AcoustID recognised are on, the likeliest first."""
    known = sorted(name for name, recordings in heard.items() if recordings)
    asked = _spread(known, SOUNDED)
    on: Counter[str] = Counter()
    albums: dict[str, Group] = {}
    for name in asked:
        for recording in (heard[name] or [])[:HEARD]:
            found = ask.albums(recording, SOUND_PAGES)
            if found:
                albums.update({key: album for key, album in found.items() if key not in albums})
                on.update(list(found))
                break
    enough = [key for key, count in on.items() if count * 2 > len(asked)]
    return [
        albums[key] for key in sorted(enough, key=lambda k: (-on[k], plainest(albums[k])))[:ALBUMS]
    ]


def words(name: str, close: bool = False) -> str:
    """A name's words for MusicBrainz's search; close: also spelled slightly differently."""
    found = re.findall(r"\w+", name)
    if not close:
        return " ".join(found)
    # Within one letter for a short word, two for a longer one.
    return " ".join(w if len(w) < 3 else f"{w}~{1 if len(w) < 6 else 2}" for w in found)


def alike(one: Any, other: Any) -> float:
    return SequenceMatcher(None, plain(one), plain(other), autojunk=False).ratio()


def credited(release: Mapping[str, Any]) -> str:
    return "".join(
        str(c.get("name") or "") + str(c.get("joinphrase") or "")
        for c in release.get("artist-credit") or []
    )


def by_names(ask: Asked, artist: str, album: str) -> list[Group]:
    """The albums whose names are nearly these: a letter missing, doubled or swapped."""
    album = re.sub(r"\s*[(\[][^()\[\]]*[)\]]\s*$", "", album) or album
    if not words(artist) or not words(album):
        return []
    who = " AND ".join(words(artist, close=True).split())
    found = ask.get(
        "release", query=f"artist:({who}) AND release:({words(album, close=True)})", limit=PAGE
    )
    near: dict[str, float] = {}
    for release in found.get("releases") or []:
        key = str((release.get("release-group") or {}).get("id"))
        fits = min(alike(release.get("title"), album), alike(credited(release), artist))
        near[key] = max(near.get(key, 0.0), fits)
    albums = groups_of(found.get("releases") or [])
    close = [key for key in albums if near.get(key, 0.0) >= ALIKE]
    return [
        albums[key]
        for key in sorted(close, key=lambda k: (-round(near[k], 2), plainest(albums[k])))[:ALBUMS]
    ]


def editions(ask: Asked, group: str, pages: int = EDITION_PAGES) -> tuple[list[Any], int]:
    """An album's releases with their tracks, as MusicBrainz lists them, and how many it has."""
    out: list[Any] = []
    total = 0
    for _ in range(pages):
        found = ask.get(
            "release",
            **{"release-group": group},
            inc="recordings+media+artist-credits+labels+release-groups",
            limit=PAGE,
            offset=len(out),
        )
        some = found.get("releases") or []
        out += some
        total = int(found.get("release-count") or 0)
        if not some or len(out) >= total:
            break
    return out, max(total, len(out))


def readable(release: Mapping[str, Any]) -> bool:
    """Whether a listed release holds all beets needs of it: its tracks, and not too many."""
    tracks = sum(len(m.get("tracks") or []) for m in release.get("media") or [])
    return 0 < tracks <= LONGEST and bool(release.get("artist-credit"))


def completed(release: dict[str, Any]) -> dict[str, Any]:
    """A listed release with what beets reads of one it looked up, and a list leaves out."""
    for medium in release.get("media") or []:
        each = [*(medium.get("tracks") or []), *(medium.get("data-tracks") or [])]
        for track in [*each, *([medium["pregap"]] if medium.get("pregap") else [])]:
            track["recording"].setdefault("aliases", [])
    return release
