# SPDX-License-Identifier: GPL-3.0-or-later
"""Where Rename puts an album's files, by the library's names: worked out here for the worker
that renames, from what the files hold now, and for the count of the albums it would change,
from what the index has of them. The count went by a guess of the screens' own, from the
folder's name alone: with a wrong file name it said "All done", and with names made of a field
the guess didn't know, albums were to be renamed for ever (review of release candidate 31).

The index's answer is kept with each album's summary (Libraries.told), until its files, the
library's names or the files left out of it change: thousands are listed every few seconds."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import beside, twice
from .applying import numbered
from .matching import NAMING, SECOND_ALBUM, path_for
from .scan import NAMED_BY

if TYPE_CHECKING:
    from .library import Libraries

# Raised when the same files get other names than they did: every album is looked at again.
VERSION = 2

SPLIT = "The naming template puts the album’s files in several folders."
SWAPPED = "The album’s files would swap names."
UNREAD = "None of its files can be read."

# How the fields a name is made from are called in a refusal.
_SAID = {
    "albumartist": "album artist",
    "original_year": "first release year",
    "albumtype": "release type",
    "tracktotal": "number of tracks",
    "disc": "disc number",
    "disctotal": "number of discs",
    "track": "track number",
}


@dataclass
class File:
    """One of an album's files, as its names are made from it."""

    name: str  # from the album's folder: CD1/01 Star.flac in an album of disc folders
    tags: Mapping[str, Any]  # what it holds: NAMING, albumartists, mb_albumid
    ending: str  # the ending its name should have (mend.ending)
    folder: str = ""  # the folder it lies in: another album's, for a track that comes from one
    kind: str = ""  # its format, as a folder beside another's is marked with it
    # How it sounds, and whether it plays, for a folder with one album twice (twice.Track).
    sound: Mapping[str, Any] = field(default_factory=dict)
    # What its name is made from, with what the album's other files say; and its place.
    made: dict[str, Any] = field(default_factory=dict)
    to: str = ""

    @property
    def old(self) -> str:
        return f"{self.folder}/{self.name}" if self.folder else self.name


def none(value: Any) -> Any:
    """beets and mediafile read a missing number as 0 and a missing text as "": both none."""
    return None if value in (None, "", 0, []) else value


def _several(value: Any) -> list[str]:
    values = value if isinstance(value, (list, tuple)) else [value]
    return [str(v) for v in values if v not in (None, "", 0)]


def _disc(value: Any) -> int:
    return int(value) if str(value or "").isdigit() else 0


def make(files: Sequence[File]) -> None:
    """What each file's names are made from."""
    # Without an album artist, the names take the album's most common track artist, so a
    # loose album isn't filed under Unknown, and all of it stays in one folder.
    artists = Counter(a[0] for f in files if (a := _several(f.tags.get("artist"))))
    # Ties go to the name first in character order, as the editor works it out.
    fallback = min(artists.items(), key=lambda kv: (-kv[1], kv[0]))[0] if artists else None
    # Discs without a count of them: as on an album that says it has several, or one disc's
    # tracks are named 01 beside another's 2-01 (rc.29 findings).
    discs = max((_disc(f.tags.get("disc")) for f in files), default=0)
    for f in files:
        f.made = {k: f.tags[k] for k in NAMING if none(f.tags.get(k)) is not None}
        # An album credited to several artists is filed under the first (decision 0062).
        credited = f.tags.get("albumartists")
        if isinstance(credited, list) and len([c for c in credited if c]) > 1:
            f.made["albumartists"] = [c for c in credited if c]
        if "albumartist" not in f.made and fallback:
            f.made["albumartist"] = fallback
        if discs > 1 and "disctotal" not in f.made:
            f.made["disctotal"] = discs


def _lacking(files: Sequence[File], template: str) -> str:
    """Why an album can't be renamed: a folder or file name one of its files has nothing for,
    which would be called Unknown."""
    for f in files:
        lacks: list[str] = []
        for piece in template.split("/"):
            used = re.findall(r"%(\w+)%", piece)
            if used and all(none(f.made.get(u)) is None for u in used):
                lacks += [_SAID.get(u, u) for u in used if _SAID.get(u, u) not in lacks]
        if lacks:
            either = lacks[0] if len(lacks) == 1 else ", ".join(lacks[:-1]) + " or " + lacks[-1]
            return (
                f"{f.name} has no {either}, which its names are made from. "
                "Edit the album first, or identify it again."
            )
    return ""


def _apart(files: Sequence[File]) -> None:
    """Files that would get one name get (2), (3) after it; a file that has its name already
    keeps it, so that nothing changes when names are worked out again: whatever folder it is in,
    as an album beside another isn't in the one its names ask for."""
    taken: dict[str, set[str]] = {}
    for f in sorted(files, key=_number_of):
        folder, _, name = f.to.rpartition("/")
        there = taken.setdefault(folder, set())
        new = numbered(name, there)
        there.add(new)
        f.to = f"{folder}/{new}" if folder else new


def _number_of(f: File) -> int:
    """The number a file has behind the name it is to get, from the last time; 1 for the name
    itself. One that has another name comes after those."""
    old, new = (os.path.splitext(path.rpartition("/")[2])[0] for path in (f.old, f.to))
    if old == new:
        return 1
    number = re.fullmatch(r" \((\d+)\)", old[len(new) :]) if old.startswith(new) else None
    return int(number[1]) if number else 1 << 30


def _swapped(files: Sequence[File]) -> bool:
    """Whether each of some files is to get the name another of them has: none can go first."""
    left = {f.old: f.to for f in files if f.to != f.old}
    while left:
        free = [old for old, to in left.items() if to not in left]
        if not free:
            return True
        for old in free:
            del left[old]
    return False


def _copies(files: Sequence[File], parts: Sequence[Sequence[str]]) -> Sequence[Sequence[str]]:
    """The parts of a folder; where they are one album twice, its copies, the better first."""
    mine = {n for part in parts for n in part}
    here = [f for f in files if f.name in mine]
    releases = {str(f.tags.get("mb_albumid") or "") for f in here}
    if len(parts) < 2 or len(releases) != 1 or "" in releases:
        return parts

    def track(f: File) -> twice.Track:
        number = none(f.tags.get("track"))
        spot = (_disc(f.tags.get("disc")) or 1, number or f.tags.get("title"))
        return twice.Track(f.name, spot, **f.sound)

    return twice.copies([track(f) for f in here])


# The folder an album gets whose names ask for one: another, where that has other music in it.
# Told the files, the folder, and those the other albums of this folder get, with their files.
Beside = Callable[[Sequence[File], str, Mapping[str, Sequence[File]]], str]


def folder_of(files: Sequence[File], template: str) -> str:
    """The folder these files' names ask for, whatever else is there."""
    make(files)
    return path_for(template, files[0].made, "").rpartition("/")[0] if files else ""


def by_release(files: Sequence[File]) -> list[list[str]]:
    """The albums a folder's files are of, by the releases they name, the largest first; none
    where that is one. Two editions of one album are one, and a file or so of another is no
    album of its own (matching.SECOND_ALBUM): it goes with the largest."""
    group = {
        str(f.tags["mb_albumid"]): str(f.tags["mb_releasegroupid"])
        for f in files
        if none(f.tags.get("mb_albumid")) and none(f.tags.get("mb_releasegroupid"))
    }
    each: dict[str, list[str]] = {}
    for f in files:
        release = str(f.tags.get("mb_albumid") or "")
        each.setdefault(group.get(release) or release, []).append(f.name)
    first, *others = sorted(each.values(), key=len, reverse=True) or [[]]
    albums = [first, *(a for a in others if len(a) >= SECOND_ALBUM)]
    first += [name for a in others if len(a) < SECOND_ALBUM for name in a]
    return albums if len(albums) > 1 else []


def _together(files: Sequence[File]) -> None:
    """One album in one folder: the one the names of most of its files ask for."""
    tops = Counter(f.to.rpartition("/")[0] for f in files)
    if len(tops) > 1:
        [(top, _)] = tops.most_common(1)
        for f in files:
            name = f.to.rpartition("/")[2]
            f.to = f"{top}/{name}" if top else name


def place(
    files: Sequence[File],
    template: str,
    parts: Sequence[Sequence[str]] = (),
    beside_it: Beside | None = None,
    strict: bool = True,
    together: bool = False,
) -> tuple[str, Sequence[Sequence[str]]]:
    """Each file's place by the library's names (File.to); why the album stays as it is, if it
    does; and the files of each album, or copy, that gets a folder of its own. parts: those of
    each album in a folder of several, as Use left them. strict: as Rename was asked for; else
    names are made as well as can be. together: an album whose tags ask for several folders, as
    where its tracks name other years, gets the one most of them ask for."""
    make(files)
    parts = _copies(files, parts)
    if strict and (why := _lacking(files, template)):
        return why, parts
    for f in files:
        f.to = path_for(template, f.made, f.ending)
    given: dict[str, Sequence[File]] = {}
    for part in parts or [[f.name for f in files]]:
        names = set(part)
        mine = [f for f in files if f.name in names]
        if together:
            _together(mine)
        _apart(mine)
        tops = {f.to.rpartition("/")[0] for f in mine}
        if strict and len(tops) > 1:
            return SPLIT, parts
        if beside_it is None or len(tops) != 1:
            continue
        [top] = tops
        new = beside_it(mine, top, given)
        given[new] = mine
        for f in mine if new != top else ():
            f.to = new + f.to[len(top) :]
    return SWAPPED if strict and _swapped(files) else "", parts


def albums_of(files: Sequence[Mapping[str, Any]]) -> list[list[Mapping[str, Any]]]:
    """The albums a folder's files are of, as the index has them, the largest first, by the
    release groups they name: two editions of one album are one here, as its tracks may name
    several. A file or so of another makes no second album (matching.SECOND_ALBUM)."""
    named = [f for f in files if (f.get("tags") or {}).get("mb_albumid")]
    group = {
        f["tags"]["mb_albumid"]: f["tags"]["mb_releasegroupid"]
        for f in named
        if f["tags"].get("mb_releasegroupid")
    }
    each: dict[str, list[Mapping[str, Any]]] = {}
    for f in named:
        release = f["tags"]["mb_albumid"]
        each.setdefault(str(group.get(release) or release), []).append(f)
    albums = sorted(each.values(), key=len, reverse=True)
    return [a for n, a in enumerate(albums) if not n or len(a) >= SECOND_ALBUM]


def parted(
    files: Sequence[Mapping[str, Any]], template: str, rest: Mapping[str, Any]
) -> list[list[Mapping[str, Any]]]:
    """The albums in a folder that get folders of their own, each with its files: as Use found
    them (rest: editing.left_by_use), else those whose names ask for different ones. Files of an
    album that name another release group are the album's still, or it had no cover file and
    counted as lacking one for ever."""
    found = rest.get("parts") or ()
    if len({p.get("release") for p in found}) > 1:
        of = {str(f["name"]): f for f in files}
        there = ([of[n] for n in p["files"] if n in of] for p in found)
        return [its for its in there if its]
    out: dict[str, list[Mapping[str, Any]]] = {}
    for album in albums_of(files):
        its = [File(str(f["name"]), _naming_tags(f), "") for f in album]
        make(its)
        tops = Counter(path_for(template, f.made, "").rpartition("/")[0] for f in its)
        out.setdefault(tops.most_common(1)[0][0], []).extend(album)
    return list(out.values())


def _naming_tags(file: Mapping[str, Any]) -> dict[str, Any]:
    """What the index has of a file that names are made of."""
    return {**(file.get("tags") or {}), **((file.get("extra") or {}).get("naming") or {})}


# ── What the index says ────────────────────────────────────────────────────────────────

# Where more than one in so many albums are to be worked out, all are read at once; else, as
# while a library loads and is asked for every few seconds, one by one.
ONE_IN = 4


@dataclass(frozen=True)
class Left:
    """What of an album isn't renamed with it, or differently: the files left as they are, and
    what Use left for Rename (editing.left_by_use)."""

    out: Collection[str] = ()
    rest: Mapping[str, Any] = field(default_factory=dict)

    @property
    def files(self) -> set[str]:
        return {*self.out, *(self.rest.get("left") or ())}


def left_out(
    ignored: Mapping[str, Collection[str]], folder: str, pieces: Sequence[str] = ()
) -> set[str]:
    """An album's files left as they are (Libraries.ignored), as its own names call them: those
    of a disc folder with it before them."""
    if not pieces:
        return set(ignored.get(folder, ()))
    return {f"{p.rsplit('/', 1)[-1]}/{n}" for p in pieces for n in ignored.get(p, ())}


def mark_of(template: str, left: Left, files: Sequence[Mapping[str, Any]] | None = None) -> str:
    """What an answer was worked out from, beside the album's files; with them for an album of
    disc folders, whose answer is kept with its first disc."""
    said: list[Any] = [VERSION, template, sorted(left.out), left.rest or None]
    if files is not None:
        said.append([[f["name"], f["tags"], (f.get("extra") or {}).get("naming")] for f in files])
    text = json.dumps(said, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _ending(name: str, kind: Any) -> str:
    """mend.ending, by the format the file was read as."""
    own = os.path.splitext(name)[1].lower()
    right = {"mp3": ".mp3", "flac": ".flac"}.get(str(kind or "").lower())
    return right if right and own in (".mp3", ".flac") else own


def answer(
    folder: str, files: Sequence[Mapping[str, Any]], template: str, left: Left
) -> dict[str, Any]:
    """What Rename would make of an album, by what the index has of its files: the folder its
    names ask for (to), whether any file gets another name (off), or why it can't be renamed
    (why), and the folder they ask for all the same (asks); unsure, where the names are made
    from what isn't kept of its files yet, which the next check reads. bare: whether it is
    several albums, one of them without a picture."""
    away = left.files
    whole = [f for f in files if not f.get("error")]
    held = [(f, _naming_tags(f)) for f in whole if f["name"] not in away]
    mine = [
        File(str(f["name"]), tags, _ending(str(f["name"]), f.get("format")), folder)
        for f, tags in held
    ]
    each = parted(whole, template, left.rest)
    out: dict[str, Any] = {}
    if len(each) > 1 and not all(any(f["images"] for f in of) for of in each):
        out["bare"] = True
    if not mine:
        return out | {"to": folder}
    asked = [f for f in NAMED_BY if f"%{f}%" in template]
    if asked and any("naming" not in (f.get("extra") or {}) for f, _ in held):
        return out | {"to": folder, "unsure": True}
    parts = [p["files"] for p in left.rest.get("parts") or ()]
    why, _ = place(mine, template, parts if len(parts) > 1 else ())
    if why:
        return out | {"to": folder, "why": why, "asks": folder_of(mine, template)}
    off = any(f.to.rpartition("/")[2] != f.name for f in mine)
    return out | {"to": mine[0].to.rpartition("/")[0], **({"off": True} if off else {})}


class _Index:
    """Where other albums' music is, by the index, as beside.py asks it."""

    def __init__(
        self,
        libraries: Libraries,
        library: int,
        folders: Collection[str],
        kept: Mapping[str, Mapping[str, Any]],
    ) -> None:
        self.libraries, self.library, self.kept = libraries, library, kept
        self.folders = set(folders)
        # The albums that ask for each folder, but for those that have one beside it.
        self.asking: dict[str, set[str]] = defaultdict(set)
        for folder in kept:
            if not beside.is_beside(folder, to := self.asks([folder])):
                self.asking[to].add(folder)
        self.inside: dict[str, list[str]] = defaultdict(list)
        for folder in folders:
            self.inside[folder.rpartition("/")[0]].append(folder)
        self._said: dict[str, list[beside.About]] = {}

    def there(self, own: Collection[str], top: str, inside: bool) -> list[str]:
        there = [top] if top in self.folders else []
        there += [f for f in self.inside.get(top, ()) if inside and f != top]
        return [f for f in there if f not in own]

    def asks(self, folders: Sequence[str]) -> str:
        its = self.kept.get(folders[0]) or {}
        return str(its.get("asks") or its.get("to") or "")

    def tell(self, folders: Sequence[str]) -> list[beside.About]:
        for folder in folders:
            if folder not in self._said:
                album = self.libraries.album(self.library, folder) or {}
                self._said[folder] = [
                    beside.said_by(f["tags"], f.get("format"), folder.rpartition("/")[2])
                    for f in album.get("files") or ()
                    if not f.get("error")
                ]
        return [said for folder in folders for said in self._said[folder]]


def standing(
    libraries: Libraries,
    library: int,
    template: str,
    named: Mapping[str, Mapping[str, Any]],
    left: Mapping[str, Left],
    discs: Mapping[str, tuple[Sequence[str], Mapping[str, Any]]],
) -> dict[str, dict[str, Any]]:
    """For each album, whether Rename would change its folder or any file's name (rename), and
    the folder it would get (to) or why it can't be renamed (why); which edition it is, where
    another album has its folder's name (edition). named: each folder's summary, with the
    answer kept with it; left: what isn't renamed with an album; discs: the albums of disc
    folders, each with these and its files."""
    kept: dict[str, Mapping[str, Any]] = {}
    marks: dict[str, str] = {}
    pieces = {piece for its, _ in discs.values() for piece in its}
    nothing = Left()
    ask = []
    for folder, summary in named.items():
        if folder in pieces:
            continue
        marks[folder] = mark_of(template, left.get(folder, nothing))
        was = summary.get("naming") or {}
        if was.get("mark") == marks[folder]:
            kept[folder] = was
        else:
            ask.append(folder)
    fresh: dict[str, tuple[str, dict[str, Any]]] = {}
    for unit, (its, album) in discs.items():
        mark = mark_of(template, left.get(unit, nothing), album["files"])
        was = (named.get(its[0]) or {}).get("naming") or {}
        if was.get("mark") != mark:
            [now] = libraries.fingerprints(library, [its[0]]).values() or [""]
            was = {"mark": mark, **answer(unit, album["files"], template, left.get(unit, nothing))}
            fresh[its[0]] = (now, dict(was))
        kept[unit] = was
    if ask:
        whole = len(ask) * ONE_IN > len(named)
        now_of = libraries.fingerprints(library, () if whole else ask)
        if whole:
            albums = {a["folder"]: a for a in libraries.albums(library)}
        else:
            albums = {f: a for f in ask if (a := libraries.album(library, f))}
        for folder in ask:
            if folder in albums:
                files = albums[folder]["files"]
                said = answer(folder, files, template, left.get(folder, nothing))
                kept[folder] = {"mark": marks[folder], **said}
                fresh[folder] = (now_of.get(folder, ""), dict(kept[folder]))
    libraries.told(library, fresh)
    index = _Index(libraries, library, named, kept)
    out = {}
    for folder, was in kept.items():
        own = {folder, *(discs[folder][0] if folder in discs else ())}
        out[folder] = _now(index, folder, own, was, left.get(folder, nothing).rest)
    return out


def _now(
    index: _Index, folder: str, own: set[str], was: Mapping[str, Any], rest: Mapping[str, Any]
) -> dict[str, Any]:
    """An album's answer with what lies around it now, which other albums change. settled:
    Rename came to it, and had nothing more to do."""
    out: dict[str, Any] = {k: True for k in ("bare", "unsure") if was.get(k)}
    if was.get("used"):
        out["settled"] = True
    if why := was.get("why"):
        return out | {"rename": False, "why": why}
    to = str(was["to"])
    here = to
    if to != folder:
        here, _ = beside.folder_for(
            to,
            folder,
            lambda: index.tell(sorted(own & index.folders)),
            lambda top, inside: index.there(own, top, inside),
            index.tell,
            index.asks,
            wanted=bool(index.asking.get(to, set()) - own),
        )
        if here == folder and beside.is_beside(folder, to):
            out["edition"] = folder[len(to) + 2 : -1]
        elif not here:
            out["beside"] = True
    comes = bool(rest.get("strays")) or len(rest.get("parts") or ()) > 1
    more = not was.get("used") and comes
    out["rename"] = bool(here != folder or was.get("off") or was.get("unsure") or more)
    if to != folder and "edition" not in out:
        out["to"] = to
    return out


def in_turn(libraries: Libraries, library: int, folders: Sequence[str]) -> list[str]:
    """Albums to rename, in their order but for those whose new folder another of them has now,
    or a folder in it, and leaves: they come after it, or each would get one beside it that
    nothing asks for any more; and so does a second version of an album kept inside the album's
    folder, or beside the name both ask for."""
    named, discs = libraries.named(library), libraries.discs(library)
    # The answer for an album of disc folders is kept with its first disc.
    kept = {f: named.get(discs[f][0] if discs.get(f) else f) or {} for f in folders}
    to_of = {f: str((kept[f].get("naming") or {}).get("to") or f) for f in folders}
    inside: dict[str, list[str]] = defaultdict(list)
    for folder in folders:
        inside[folder.rpartition("/")[0]].append(folder)
    asking: dict[str, list[str]] = defaultdict(list)
    for folder, to in to_of.items():
        if not beside.is_beside(folder, to):
            asking[to].append(folder)
    after: dict[str, int] = {}

    def place_of(folder: str, seen: tuple[str, ...] = ()) -> int:
        if folder in after or folder in seen:
            return after.get(folder, 0)
        to, above = to_of[folder], folder.rpartition("/")[0]
        first = [to] if to != folder and to_of.get(to, to) != to else []
        # Those in folders inside it hold the name too (beside.folder_for), until they leave.
        there = inside[to] if to != folder else []
        first += [f for f in there if f != folder and to_of[f] not in (f, to)]
        first += [above] if above and to_of.get(above) == to else []
        first += asking[to] if beside.is_beside(folder, to) else []
        after[folder] = max((place_of(f, (*seen, folder)) + 1 for f in first), default=0)
        return after[folder]

    return sorted(folders, key=place_of)


def wanted(libraries: Libraries, library: int, folder: str, own: Collection[str]) -> list[str]:
    """The names an album's folder stands beside, "2001 - Tide" for "2001 - Tide (MP3)", that
    another album's ask for, by the answers kept: it leaves them to that. own: its disc
    folders."""
    if not folder.endswith(")"):
        return []
    names = [folder[: found.start()] for found in re.finditer(r" \(", folder)]
    asking = libraries.asking(library, [n for n in names if beside.is_beside(folder, n)])
    return [
        name
        for name, at in asking.items()
        # The answer for an album of disc folders is kept with its first disc.
        if any(
            f not in own and not any(beside.is_beside(a, name) for a in (f, f.rpartition("/")[0]))
            for f in at
        )
    ]


def as_found(
    libraries: Libraries, library: int, folder: str, template: str, left: Left, why: str = ""
) -> None:
    """What Rename came to for an album it left as it is, by the files themselves: it has its
    names already, or can't get them (why). Kept in place of the index's answer, which goes by
    less: else the album would be to rename for ever."""
    pieces = libraries.discs(library).get(folder) or []
    at = pieces[0] if pieces else folder
    album = libraries.album(library, folder)
    if album is None:
        return
    mark = mark_of(template, left, album["files"] if pieces else None)
    now = libraries.fingerprints(library, [at]).get(at, "")
    said = answer(folder, album["files"], template, left)
    to = said["to"] if beside.is_beside(folder, said["to"]) else folder
    bare = {"bare": True} if said.get("bare") else {}
    found = {"mark": mark, "to": to, "used": True, **bare}
    if why:
        found |= {"why": why, "asks": said.get("asks") or said["to"]}
    libraries.told(library, {at: (now, found)})
