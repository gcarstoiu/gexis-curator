# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the names in a folder's tags don't find its release (decision 0103): what else says
which one it is. Its folder's and files' names where the tags hold none; the releases most of
what AcoustID heard is on; names spelled slightly differently; and every edition of the album
found, where beets looks at five releases of its search."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from difflib import SequenceMatcher
from typing import Any

from .loose import HEARD, PAGE, Asked, Group, groups_of, plain, plainest

# beets' own mark for a match that may well be right (config_default.yaml: medium_rec_thresh).
# Further from the folder than this, a release found by its names may be another album.
NEAR = 0.25
# Of how many files it is asked which releases they are on, spread over the folder: the album
# most of them share, where asking for every file would cost a request each.
SOUNDED = 4
# Of how many files a folder's sound is asked whether it is mixed (mixed), one page each.
SAMPLE = 8
# Of a folder no release was found for (mixed): how many times SAMPLE files at most are asked for,
# and from what share (of 100) of those asked one album is the folder's, or none is.
ENOUGH, SHARE, SPLIT = 6, 65, 40
# Fewest files that say anything of a folder: of its sample, or among those a release leaves over.
SEVERAL = 3
# How many pages of a recording's releases, and of an album's editions (500 tracks a page).
SOUND_PAGES = 3
EDITION_PAGES = 2
# How much of two names is the same where one is the other misspelled.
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
        if named := [p for p in pieces[:2] if p]:
            return named  # else a name of dashes and a year: read as any
    text = " ".join(_BESIDE.sub(" ", _spaced(name)).split())
    pieces = [
        p for p in (p.strip(" .-") for p in _DASH.split(f" {text} ".replace(" - ", "  -  "))) if p
    ]
    named = [p for p in pieces if not re.fullmatch(_YEAR, p)]
    if len(named) == 1 and named[0] == pieces[0] and len(pieces) > 1:
        # Artist - 1999, or Artist - 1982 - 1999: the last is the album.
        named = [named[0], pieces[-1]]
    if named:
        first = re.sub(rf"^{_YEAR}\s*[-–.]\s*(?=\S)", "", named[0])
        return [first, *named[1:]]
    return pieces or [_spaced(name).strip()]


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


def _counted(stems: Mapping[str, str]) -> dict[str, tuple[int, str]] | None:
    """Files called alike but for a number, such as rip_01b and rip_02b: that number, and no
    title, which would be compared with the release's; None for files named otherwise."""
    if len(stems) < 2 or len({re.sub(r"\d+", "0", stem) for stem in stems.values()}) > 1:
        return None
    numbers = {name: [int(n) for n in re.findall(r"\d+", stem)] for name, stem in stems.items()}
    differ = [i for i, each in enumerate(zip(*numbers.values(), strict=True)) if len(set(each)) > 1]
    if not differ:
        return None
    # The last that differs: the first is the disc's. A camera's 2034 is no track's.
    return {
        n: (each[differ[-1]] if each[differ[-1]] < 100 else 0, "") for n, each in numbers.items()
    }


def of_files(names: Sequence[str]) -> dict[str, tuple[int, str]]:
    """The track number and title each file's name says, 0 and "" where it says none."""
    stems = {n: _spaced(n.rsplit("/", 1)[-1].rpartition(".")[0]).strip() for n in names}
    if (counted := _counted(stems)) is not None:
        return counted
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


def spread(names: Sequence[str], count: int) -> list[str]:
    """This many of the names, from the first to the last."""
    if len(names) <= count:
        return list(names)
    return [names[i * (len(names) - 1) // (count - 1)] for i in range(count)]


class Known:
    """MusicBrainz's answers about a folder's recordings, kept: each recording's albums are
    asked for once, and again only for more pages than were asked before."""

    def __init__(self, ask: Asked) -> None:
        self.ask = ask
        self.kept: dict[str, tuple[int, dict[str, Group]]] = {}

    def albums(self, recording: str, pages: int = 20) -> dict[str, Group]:
        pages_before, found = self.kept.get(recording) or (0, {})
        if pages > pages_before:
            found = self.ask.albums(recording, pages)
            self.kept[recording] = (pages, found)
        return found

    def get(self, path: str, **params: Any) -> dict[str, Any]:
        return self.ask.get(path, **params)


Ask = Asked | Known


def _groups(
    ask: Ask, heard: Mapping[str, Sequence[str] | None], names: Sequence[str]
) -> dict[str, set[str]]:
    """The albums of each of these files: those of the first of its recordings that is on any."""
    out: dict[str, set[str]] = {}
    for name in names:
        for recording in (heard[name] or [])[:HEARD]:
            if found := ask.albums(recording, 1):
                out[name] = set(found)
                break
    return out


def mixed(
    ask: Ask,
    heard: Mapping[str, Sequence[str] | None],
    files: int,
    on_best: Collection[str] | None,
    best_group: str | None = None,
) -> bool:
    """Whether a folder is mixed by what AcoustID heard of its files, where its tags don't
    say. Of at least half of its files known, a spread of SAMPLE are asked for their albums:
    mixed where no album has half of them; or where the nearest release (its recordings
    on_best, its album best_group) explains it in part: at least 3 files and a fifth of all
    are recordings that aren't on it, and no one album holds the files on it and those. Which
    is no album with bonus tracks, nor a box, whose group holds all."""
    known = sorted(name for name, recordings in heard.items() if recordings)
    if len(known) * 2 < files:
        return False
    on = on_best or ()

    def held(names: Sequence[str]) -> dict[str, set[str]]:
        out = _groups(ask, heard, names)
        for name, groups in out.items():
            # Where a recording is on too many releases for one page, its album may be missing.
            if best_group and set(heard[name] or []) & set(on):
                groups.add(best_group)
        return out

    sample = held(spread(known, SAMPLE))
    if len(sample) < SEVERAL:
        return False
    count = Counter(group for groups in sample.values() for group in groups)
    if max(count.values(), default=0) * 2 < len(sample):
        return True
    if on_best is None:
        return _by_most(held, known, sample)
    left = [name for name in known if not set(heard[name] or []) & set(on)]
    if len(left) < SEVERAL or len(left) * 5 < files:
        return False
    more = held(spread(left, SOUNDED))
    every = [*sample.values(), *more.values()]
    return not set.intersection(*every)


def _by_most(
    held: Callable[[Sequence[str]], dict[str, set[str]]],
    known: Sequence[str],
    sample: Mapping[str, set[str]],
) -> bool:
    """Whether a folder no release was found for is mixed, where the first SAMPLE files of it
    fall on one album by half: unless one album holds at least half of all the files AcoustID
    knows, which is the album to offer. More are asked for, each file once, until it is clear
    which; by then the share of those asked says it, or nothing is left to ask."""
    tried = set(spread(known, SAMPLE))
    answers = dict(sample)
    while True:
        top = max(Counter(g for groups in answers.values() for g in groups).values(), default=0)
        if top * 2 >= len(known):
            return False
        left = [name for name in known if name not in tried]
        if (top + len(left)) * 2 < len(known):
            return True
        if len(tried) >= ENOUGH * SAMPLE:
            return top * 2 < len(tried)
        if len(tried) >= 2 * SAMPLE:
            if top * 100 >= SHARE * len(tried):
                return False
            if top * 100 <= SPLIT * len(tried):
                return True
        more = spread(left, SAMPLE)
        tried.update(more)
        answers.update(held(more))


def by_sound(ask: Ask, heard: Mapping[str, Sequence[str] | None]) -> list[Group]:
    """The albums most of the files AcoustID recognised are on, the likeliest first."""
    known = sorted(name for name, recordings in heard.items() if recordings)
    asked = spread(known, SOUNDED)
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


def words(name: str, close: bool = False) -> list[str]:
    """A name's words for MusicBrainz's search; close: also spelled slightly differently."""
    # O'Neill is one word of MusicBrainz's. In small letters, as AND, OR and NOT in capitals
    # are the search's own commands: MARRAM AND ORIOLE was a question it refused.
    found = [w.lower() for w in re.findall(r"\w+(?:['’]\w+)*", name)]
    if not close:
        return found
    # Within one letter for a short word, two for a longer one. And as it is, as a name that
    # isn't written in words, such as a Japanese one, is only found so.
    return [w if len(w) < 2 else f"({w} OR {w}~{1 if len(w) < 6 else 2})" for w in found]


def named(artist: str, album: str, close: bool = False) -> str:
    """What MusicBrainz is asked for the releases of these names: every word of the artist's,
    and the more of the album's the better."""
    parts = [
        f"artist:({' AND '.join(words(artist, close))})" if words(artist) else "",
        f"release:({' '.join(words(album, close))})" if words(album) else "",
    ]
    return " AND ".join(p for p in parts if p)


def alike(one: Any, other: Any) -> float:
    """How much of two names is the same, from 0 to 1. Enough where only two letters of a
    short one are swapped, or one name holds the other, as a duo's does each of its two."""
    a, b = plain(one), plain(other)
    ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
    short, long = sorted((a, b), key=len)
    enough = bool(a) and (sorted(a) == sorted(b) or (len(short) > 3 and short in long))
    return max(ratio, ALIKE) if enough else ratio


def credited(release: Mapping[str, Any]) -> str:
    return "".join(
        str(c.get("name") or "") + str(c.get("joinphrase") or "")
        for c in release.get("artist-credit") or []
    )


def by_names(ask: Ask, artist: str, album: str, files: int) -> list[Group]:
    """The albums whose names are nearly these: a letter missing, doubled or swapped. Those
    with as many tracks as there are files come first of the ones as near."""
    album = re.sub(r"\s*[(\[][^()\[\]]*[)\]]\s*$", "", album) or album
    if not words(artist) or not words(album):
        return []

    def close(query: str) -> list[Group]:
        releases = ask.get("release", query=query, limit=PAGE).get("releases") or []
        near: dict[str, float] = {}
        for release in releases:
            key = str((release.get("release-group") or {}).get("id"))
            fits = min(alike(release.get("title"), album), alike(credited(release), artist))
            near[key] = max(near.get(key, 0.0), fits)
        albums = groups_of(releases)

        def order(key: str) -> tuple[Any, ...]:
            other = all(r["tracks"] != files for r in albums[key]["releases"].values())
            return (-round(near[key], 1), other, plainest(albums[key]))

        ranked = sorted((k for k in albums if near.get(k, 0.0) >= ALIKE), key=order)
        return [albums[key] for key in ranked[:ALBUMS]]

    # A short name has too many near it for the search to try them all: then by the album.
    return close(named(artist, album, close=True)) or close(
        f"{named('', album, close=True)} AND tracks:{files}"
    )


def editions(
    ask: Ask,
    group: str,
    pages: int = EDITION_PAGES,
    status: str | None = None,
    labels: bool = True,
) -> tuple[list[Any], int]:
    """An album's releases with their tracks, as MusicBrainz lists them, and how many it has.
    status: only those of that status; labels: with their labels, which a list of versions
    doesn't show."""
    out: list[Any] = []
    total = 0
    inc = f"recordings+media+artist-credits{'+labels' if labels else ''}+release-groups"
    for _ in range(pages):
        found = ask.get(
            "release",
            **{"release-group": group},
            **({"status": status} if status else {}),
            inc=inc,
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
