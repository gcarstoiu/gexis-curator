# SPDX-License-Identifier: GPL-3.0-or-later
"""Loose tracks: a folder of single tracks from many albums (decision 0097). Matched as one
album, it was offered whichever release came least far from it: 60 tracks of 60 albums were
a compilation of 48 none of them was on, whose tags Use would have written into 48 files."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from functools import lru_cache
from typing import Any, NamedTuple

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
        # One album with a few songs of others beside it is that album; unless there are several
        # with songs enough for one, as where an artist's folder has one of three albums twice.
        large = sum(1 for n in albums.values() if n >= SEVERAL)
        one = max(albums.values()) * 2 >= len(tags) and large < SEVERAL
        if len(albums) < SEVERAL or one:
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

# AcoustID can name several recordings for one sound; the first few are looked at.
HEARD = 5
PAGE = 100
PAGES = 20
# A search answer this good (of 100) can be the album or recording the tags name.
SCORE = 90
_TYPES = {"Album": 0, "EP": 1, "Single": 2}
# MusicBrainz's ID for Various Artists (its artist page, opened on 24 December 2026).
VARIOUS_ID = "89ad4ac3-39f7-470e-963a-56509c546377"


class Limits(NamedTuple):
    """What a library's profile says of loose tracks (decision 0128): from how many songs on an
    album among them is shown, how much of it has to be there for it to be ticked, and below
    what score (of 100) a song recognised by its sound is unsure."""

    files: int = 3
    share: float = 0.5
    sure: int = 80


# The fewest songs, and the smallest share, an album can be asked to have (library_profiles).
FEWEST, LEAST = 2, 0.25


def plain(name: Any) -> str:
    """A title to compare: letters and digits only, whatever the accents and the case."""
    return _plain(str(name or ""))


@lru_cache(maxsize=65536)
def _plain(name: str) -> str:
    """The same few thousand names are compared again with each change to a mixed folder."""
    flat = unicodedata.normalize("NFKD", name).casefold()
    return "".join(c for c in flat if c.isalnum())


def _album_names(tag: Any) -> set[str]:
    """What an album tag can stand for: itself, and without what stands in brackets at its
    end, such as "(Deluxe Edition)" or "[Disc 1]"."""
    text = str(tag or "")
    names = {plain(text), plain(re.sub(r"\s*[(\[][^()\[\]]*[)\]]\s*$", "", text))}
    return names - {""}


Group = dict[str, Any]


def _credit(of: Mapping[str, Any]) -> tuple[str, bool]:
    """An artist credit as printed, and whether it is Various Artists."""
    credit = of.get("artist-credit") or []
    said = "".join(str(c.get("name") or "") + str(c.get("joinphrase") or "") for c in credit)
    return said, any((c.get("artist") or {}).get("id") == VARIOUS_ID for c in credit)


def _carriers(release: Mapping[str, Any]) -> str:
    """What a release came out on: CD, or 2×CD + DVD."""
    each = Counter(str(m.get("format") or "") for m in release.get("media") or [])
    each.pop("", None)
    return " + ".join(f"{n}×{name}" if n > 1 else name for name, n in each.items())


def groups_of(releases: Sequence[Mapping[str, Any]]) -> dict[str, Group]:
    """The albums (release groups) a recording is on, from the releases MusicBrainz lists."""
    out: dict[str, Group] = {}
    for release in releases:
        group = release.get("release-group") or {}
        if not group.get("id"):
            continue
        artist, various = _credit(release)
        album = out.setdefault(
            str(group["id"]),
            {
                "group": str(group["id"]),
                "title": group.get("title") or "",
                "artist": artist,
                "type": group.get("primary-type"),
                "kinds": list(group.get("secondary-types") or []),
                # A compilation, live, a remix, a soundtrack and the like; or by various artists.
                "second": bool(group.get("secondary-types")) or various,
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
            "country": release.get("country") or "",
            "media": _carriers(release),
            "says": release.get("disambiguation") or "",
        }
    return out


def plainest(album: Group) -> tuple[Any, ...]:
    """The album a track is best known from: official, no compilation, an album before an EP
    before a single, then the earliest. Right for 50 of 50 tracks of the freely licensed
    sample, and for six well-known recordings on up to 267 albums (decision 0097)."""
    kind = _TYPES.get(str(album["type"]), len(_TYPES))
    return (not album["official"], album["second"], kind, album["date"], album["group"])


def assigned(
    files: Mapping[str, Mapping[str, Any]],
    held: Mapping[str, Mapping[str, Group]],
    least: int = Limits().files,
    known: Collection[str] = (),
) -> tuple[dict[str, dict[str, Any]], dict[str, Group]]:
    """Which album each file is taken to be from, and what is known of those albums and of the
    compilations much of the folder is on. files: each one's recordings and album tag; held:
    the albums each recording is on. Of a file: the album it was from when it was sorted out
    before; else the one its tag names, if it is on it (said: either of the two); else of its
    albums that are no compilation the one the most of the folder is on, from this many files on
    (least); else the one it is best known from. own: which it would be were it not from the
    compilation it is said to be from. known: albums kept however little of them is there, as
    others of the folder are on them."""
    albums: dict[str, Group] = {}
    options: dict[str, list[str]] = {}
    for name, file in files.items():
        mine: dict[str, None] = {}
        for recording in file["recordings"]:
            for key, album in held.get(recording, {}).items():
                its = albums.setdefault(key, {**album, "releases": {}})
                its["official"] |= album["official"]
                for release, about in album["releases"].items():
                    on = its["releases"].setdefault(release, {**about, "files": []})["files"]
                    if name not in on:
                        on.append(name)
                mine[key] = None
        options[name] = list(mine)
    share = Counter(key for mine in options.values() for key in mine)

    def best(keys: Sequence[str]) -> str:
        return min(keys, key=lambda k: plainest(albums[k]))

    out: dict[str, dict[str, Any]] = {}
    for name, file in files.items():
        if not (each := options[name]):
            continue
        said = _album_names(file.get("album"))
        before = [k for k in each if file.get("release") in albums[k]["releases"]]
        named = before or [k for k in each if said & _album_names(albums[k]["title"])]
        real = [k for k in each if albums[k]["official"] and not albums[k]["second"]]
        shared = [k for k in real if share[k] >= max(least, FEWEST)]
        own = None
        if own_named := [k for k in named if k in real]:
            own = best(own_named)
        elif shared:
            own = min(shared, key=lambda k: (-share[k], plainest(albums[k])))
        elif real:
            own = best(real)
        of = best(named) if named else own or best(each)
        out[name] = {
            "of": of,
            "said": bool(named),
            **({"own": own} if own not in (None, of) else {}),
        }
    of_it: dict[str, set[str]] = {}
    for name, at in out.items():
        for key in {at["of"], at.get("own") or at["of"]}:
            of_it.setdefault(key, set()).add(name)
    kept = of_it.keys() | {key for key in albums if key in known or _much(albums[key])}
    return out, {k: _as_kept(albums[k], of_it.get(k)) for k in albums if k in kept}


def _much(album: Group) -> bool:
    """Whether the folder holds enough of a compilation for it to be offered at all."""
    return bool(album["second"] and album["official"]) and any(
        len(r["files"]) >= FEWEST and len(r["files"]) >= r["tracks"] * LEAST
        for r in album["releases"].values()
        if r["official"]
    )


def year_of(date: str) -> int | None:
    """The year of a date as MusicBrainz writes it; None where it has none ("", "9999", "????")."""
    year = str(date)[:4]
    return int(year) if year.isdigit() and year != "9999" else None


def _as_kept(album: Group, mine: Collection[str] | None) -> dict[str, Any]:
    """An album as it is kept with what was found: its releases, the official ones and any other
    that alone has one of the folder's files, each with those that are on it; and which of them
    its songs are matched to unless the user names another (first): the one the most of those
    taken to be from it are on (mine), official, the earliest, the shortest."""
    every = album["releases"]
    official = {f for r in every.values() if r["official"] for f in r["files"]}
    rows = {k: r for k, r in every.items() if r["official"] or set(r["files"]) - official}

    def order(r: str) -> tuple[Any, ...]:
        row = rows[r]
        holds = len(set(row["files"]).intersection(row["files"] if mine is None else mine))
        return (-holds, not row["official"], row["date"], row["tracks"], r)

    return {
        **{k: album[k] for k in ("title", "artist", "kinds", "second")},
        "year": year_of(album["date"]),
        "first": min(rows, key=order),
        "releases": rows,
    }


def release_of(album: Mapping[str, Any], file: str) -> str:
    """The release of an album one song is tagged by as a single track: the one the album's
    songs are matched to, or where it isn't on that one, the earliest it is on."""
    rows = album["releases"]
    on = [r for r, row in rows.items() if file in row["files"]]
    if album["first"] in on or not on:
        return str(album["first"])
    return _earliest(rows, on)


def _earliest(rows: Mapping[str, Any], on: Sequence[str]) -> str:
    return str(
        min(on, key=lambda r: (not rows[r]["official"], rows[r]["date"], rows[r]["tracks"], r))
    )


def release_but(album: Mapping[str, Any], file: str, but: Collection[str]) -> str | None:
    """As release_of, but not by one of those that can't be read; None where the song is on no
    other."""
    rows = album["releases"]
    on = [r for r, row in rows.items() if file in row["files"] and r not in but]
    if not on:
        return None
    return str(album["first"]) if album["first"] in on else _earliest(rows, on)


# The worker's side ---------------------------------------------------------------------


class Unreadable(Exception):
    """A release that can't be read for a reason of its own (what it holds is not what beets
    reads): asked again it says the same, unlike a service that is busy."""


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
                inc="release-groups+media+artist-credits",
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
    return {plain(_credit(recording)[0])} | {plain(c.get("name")) for c in credit}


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
    scores: Mapping[str, float] | None = None,
    least: int = Limits().files,
    known: Collection[str] = (),
) -> dict[str, Any]:
    """Each file of the folder recognised on its own, the albums they are from, and what those
    albums' tags change in them.
    lookup: a release as beets reads it, with some files; propose:
    its changes (matching.py); before: the release each track of a collection was from when it
    was sorted out; scores: how well AcoustID knew each file's sound."""
    by_name = {name_of(item): item for item in items}
    tags = {n: {f: item.get(f) for f in ("title", "artist")} for n, item in by_name.items()}
    files: dict[str, dict[str, Any]] = {}
    for name, item in by_name.items():
        heard = [r for r in recordings.get(name) or []][:HEARD]
        how = "sound"
        if not heard:
            tagged = str(item.get("mb_trackid") or "")
            heard, how = ([tagged], "id") if tagged else (ask.by_tags(item), "tags")
        files[name] = {
            "recordings": heard,
            "how": how,
            "score": (scores or {}).get(name) if how == "sound" else None,
            "album": item.get("album"),
            "release": (before or {}).get(name),
        }
    held: dict[str, dict[str, Group]] = {}
    for name, file in files.items():
        for recording in file["recordings"]:
            if recording not in held:
                held[recording] = ask.albums(recording)
        if file["how"] != "tags" and not any(held[r] for r in file["recordings"]):
            # None of its recordings is on any album (MusicBrainz has no such ID, or merged it
            # away): as a song with no ID, it is known by its tags next.
            by_tags = ask.by_tags(by_name[name])
            for recording in by_tags:
                if recording not in held:
                    held[recording] = ask.albums(recording)
            if any(held[r] for r in by_tags):
                file.update(recordings=by_tags, how="tags", score=None)
    placed, albums = assigned(files, held, least, known)
    out: dict[str, Any] = {"files": {}, "albums": albums, "changes": {}}
    first: dict[str, list[str]] = {}
    for name, at in placed.items():
        first.setdefault(release_of(albums[at["of"]], name), []).append(name)
    todo, broken = list(first.items()), set[str]()
    while todo:
        release, names = todo.pop(0)
        mine = {n: by_name[n] for n in names}
        try:
            changes = out["changes"][release] = changed(mine, files, release, lookup, propose)
        except Unreadable:
            # A release that can't be read costs it alone: its songs go by the next release they
            # are on, or stay as recognised, without that release's tags.
            out["changes"].pop(release, None)
            broken.add(release)
            for name in names:
                other = release_but(albums[placed[name]["of"]], name, broken)
                if other is None:
                    out["files"][name] = {
                        **{k: files[name][k] for k in ("recordings", "how", "score")},
                        **placed[name],
                        "title": tags[name]["title"],
                        "artist": tags[name]["artist"],
                        "year": None,
                        "agrees": False,
                        "against": "",
                        "tagged": by_name[name].get("mb_albumid") or None,
                    }
                elif (here := next((t for t in todo if t[0] == other), None)) is not None:
                    here[1].append(name)
                else:
                    todo.append((other, [name]))
            continue
        for change in changes:
            name = change["file"]
            out["files"][name] = {
                **{k: files[name][k] for k in ("recordings", "how", "score")},
                **placed[name],
                **about(change),
                "agrees": agrees(tags[name], change),
                # What its own tags or name call it, where that is another song.
                "against": against(tags[name], change, name),
                "tagged": change["own"]["mb_albumid"],
            }
    out["unknown"] = sorted(n for n in by_name if n not in out["files"])
    return out


def changed(
    items: Mapping[str, Any],
    files: Mapping[str, Mapping[str, Any]],
    release: str,
    lookup: Callable[[Sequence[Any], str], Any],
    propose: Callable[[Any], dict[str, Any]],
    pairs: Mapping[str, Sequence[int]] | None = None,
) -> list[dict[str, Any]]:
    """What a release's tags change in some of the folder's files, but for those that fit no
    track of it: each with its own album-level tags as they are now, and its recordings. pairs:
    which track each file is, by the disc and the number on it; else by what was heard."""
    match = lookup(list(items.values()), release)
    if match is None:
        return []
    said = {n: (at[0], at[1]) for n, at in (pairs or {}).items()}
    fits = _paired(match, [n for n in items if n not in said], items, files)
    every = (*match.mapping.values(), *match.extra_tracks)
    by_spot = {(int(t.medium or 1), number_of(t)): t for t in every}
    fits |= {n: by_spot[said[n]] for n in items if said.get(n) in by_spot}
    if not fits:
        return []
    match.mapping = {items[n]: track for n, track in fits.items()}
    # Read before: working the changes out gives the files, in memory, the release's tags.
    own = {n: {f: items[n].get(f) or None for f in OWN} for n in fits}
    return [
        {**c, "own": own[c["file"]], "recordings": files[c["file"]]["recordings"]}
        for c in propose(match)["changes"]
    ]


def number_of(track: Any) -> int:
    """A track's number on its disc, as beets has it."""
    return int((track.index if track.medium_index is None else track.medium_index) or 0)


def about(change: Mapping[str, Any]) -> dict[str, Any]:
    """A song as the lists show it, by what it was recognised as."""
    names = change.get("names") or {}
    return {
        "title": names.get("title"),
        "artist": names.get("artist"),
        "year": names.get("original_year") or names.get("year"),
    }


def agrees(tags: Mapping[str, Any], change: Mapping[str, Any]) -> bool:
    """Whether a file's own tags name the song it was recognised as: its title and artist."""
    names = change.get("names") or {}
    said = (change.get("credit") or {}).get("artist") or {}
    artists = {
        plain(a) for a in (names.get("artist"), said.get("printed"), *(said.get("values") or []))
    }
    title, artist = plain(tags.get("title")), plain(tags.get("artist"))
    return bool(title and artist) and title == plain(names.get("title")) and artist in artists


def _script(text: str) -> str:
    """The alphabet a text is written in, by its first letter: LATIN, CYRILLIC, CJK ..."""
    for c in text:
        if c.isalpha():
            return unicodedata.name(c, "?").split(" ")[0]
    return ""


# A song recognised by its sound alone is taken as another song's, from a score of this up (of
# 100), only where nothing but the sound says so; below it, where its own title says another.
AGAINST = 95
# How like the recognised title the file's own may be before it names another song.
OTHER = 0.5


# What a recorder, a ripper or a download calls a file it knows no title of, beside a number.
_NO_NAME = frozenset(
    [
        "a",
        "an",
        "audio",
        "aud",
        "audiotrack",
        "cd",
        "clip",
        "disc",
        "download",
        "file",
        "m",
        "new",
        "no",
        "piste",
        "pista",
        "ptt",
        "rec",
        "record",
        "recording",
        "s",
        "song",
        "sound",
        "spur",
        "take",
        "titel",
        "title",
        "track",
        "unknown",
        "untitled",
        "v",
        "vid",
        "video",
        "videoplayback",
        "voice",
        "wa",
        "x",
    ]
)


def _words(text: str) -> str:
    """A text's words, to look for one text in another."""
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


def own_title(tags: Mapping[str, Any], name: str = "") -> str:
    """What a file says it is called: its title tag, else what its name says after the number
    and the artist; "" where it says nothing."""
    from .wider import blank

    if not blank(tags.get("title")) and plain(tags.get("title")):
        return str(tags["title"]).strip()
    stem = re.sub(
        r"^\s*(?:track\s*)?\d{1,3}\s*[-._)]*\s*", "", name.rpartition("/")[2].rpartition(".")[0]
    )
    last = re.split(r"\s+[-–—]\s+", stem.replace("_", " ") if " " not in stem else stem)[-1].strip()
    words = [w for w in re.findall(r"\w+", last.casefold()) if not any(c.isdigit() for c in w)]
    return "" if blank(last) or _NO_NAME.issuperset(words) else last


def against(tags: Mapping[str, Any], change: Mapping[str, Any], name: str = "") -> str:
    """The title a file's own tags, or else its name, give it where that clearly names another
    song than the one it was recognised as; "" where it doesn't. Another alphabet is no
    contradiction, nor a title that is nearly the same."""
    from .wider import alike

    mine = own_title(tags, name)
    heard = str((change.get("names") or {}).get("title") or "")
    if not mine or not plain(heard) or _script(mine) != _script(heard):
        return ""
    # Whatever stands about it, as the artist: a title that holds the recognised one is no other,
    # nor is a name that does.
    said = mine if mine == str(tags.get("title") or "").strip() else name
    if f" {_words(heard)} " in f" {_words(said)} ":
        return ""
    return mine if alike(mine, heard) < OTHER else ""


def _paired(
    match: Any,
    names: Sequence[str],
    items: Mapping[str, Any],
    files: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Which track of the release each file is: the one that is its recording, never the one
    beets thought nearest by its length. Each file has a track of its own while one is free,
    those that could be the fewest first; the same recording twice is the same track twice only
    where no other is free. Of the tracks a file's recordings are, the one it is called is first.
    A recording MusicBrainz has merged into another is known by its title."""
    every = [*match.mapping.values(), *match.extra_tracks]
    could: dict[str, list[Any]] = {}
    for name in names:
        heard = files[name]["recordings"]
        title = plain(items[name].get("title"))
        called = {id(t) for t in every if title and plain(t.title) == title}
        by_sound = [t for t in every if t.track_id in heard]
        by_sound.sort(key=lambda t: id(t) not in called)
        could[name] = by_sound or [t for t in every if id(t) in called]
    owner: dict[int, str] = {}

    def place(start: str) -> bool:
        """The file a track of its own, moving the file that has it to another where it can: a
        walk by hand, not a recursion, as a thousand files of one title make a chain as long."""
        tried: set[int] = set()
        stack: list[tuple[str, Iterator[Any]]] = [(start, iter(could[start]))]
        taken: list[Any] = []  # the track tried at each level but the last
        while stack:
            for track in stack[-1][1]:
                if id(track) in tried:
                    continue
                tried.add(id(track))
                taken.append(track)
                if id(track) not in owner:
                    for (who, _), mine in zip(stack, taken, strict=True):
                        owner[id(mine)] = who
                    return True
                stack.append((owner[id(track)], iter(could[owner[id(track)]])))
                break
            else:
                stack.pop()
                if taken:
                    taken.pop()
        return False

    out: dict[str, Any] = {}
    for name in sorted(names, key=lambda n: len(could[n])):
        if could[name] and not place(name):
            # None is free: it is the same song as a file that has the track.
            out[name] = could[name][0]
    by_id = {id(t): t for t in every}
    out |= {name: by_id[track] for track, name in owner.items()}
    return {name: out[name] for name in names if name in out}
