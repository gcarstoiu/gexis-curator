# SPDX-License-Identifier: GPL-3.0-or-later
"""Which of a mixed folder's files are the missing tracks of an album by what they are called
alone: a file that wasn't recognised by its sound, or unsurely, or as another recording, but
that is named as the track it would be ("03 Title", "Artist - Title", "CD2/03 Title"). What a
file says of itself is its name, its subfolder and its own tags; each piece of evidence for a
track is a few points, and a file is a track from two points on."""

from __future__ import annotations

import re
import threading
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Any, NamedTuple

from .arranging import natural
from .loose import plain
from .wider import _DISC, _GUEST, _spaced, alike, blank

# From this many points a file is a track.
FITS = 2
# Of two lengths (seconds), the same song's are within the first; further apart than the second
# are another take or another song. Two names are the same from this much (wider.alike).
NEAR, FAR = 5.0, 30.0
SAME = 0.75
_VARIOUS = frozenset({"variousartists", "various", "va"})
_SPLIT = re.compile(r"\s+[-–—]\s+")
_BRACKET = re.compile(r"\s*[(\[]([^()\[\]]*)[)\]]\s*$")
_LEAD = re.compile(r"[(\[]([^()\[\]]*)[)\]]\s*(?:[-.]\s*)?(.*)")
_THE = re.compile(r"^the\s+", re.I)
_YEAR = re.compile(r"(?:19|20)\d\d")
# A number a name begins with: "Track 03", "1-03", "1.03", "103" (disc 1, track 3), "03", "03.",
# "CD1-03", and a vinyl's "A3".
_NUMBER = re.compile(
    r"(?:(?:cd|dis[ck]|d)[\s_]*(?P<cd>\d{1,2})[\s_]*[-.]?[\s_]*)?"
    r"(?:(?:audio ?)?(?:track|piste|pista|traccia|faixa|titel)[\s_]*)?"
    r"(?:(?P<disc>\d{1,2})[-.](?P<second>\d{2})|(?P<one>\d{1,3})|[a-d](?P<side>\d{1,2}))"
    r"(?:\s*[-.)]\s*|\s+|$)(?P<rest>.*)",
    re.I,
)
# What is no word about the song or who made it: where a file came from, how good it is.
_NOISE = frozenset(
    {
        "official",
        "music",
        "video",
        "audio",
        "lyric",
        "lyrics",
        "visualizer",
        "visualiser",
        "hd",
        "hq",
        "4k",
        "explicit",
        "clean",
        "mp3",
        "flac",
        "full",
        "song",
        "album",
        "copy",
        "cd",
        "disc",
        "disk",
        "side",
        "a",
        "b",
        "c",
        "d",
        "of",
    }
)
# What a note in brackets says of another take of the same song.
_TAKE = frozenset(
    {
        "remaster",
        "remastered",
        "remix",
        "mix",
        "edit",
        "version",
        "acoustic",
        "demo",
        "mono",
        "stereo",
        "instrumental",
        "live",
        "deluxe",
        "bonus",
        "single",
        "radio",
        "extended",
        "original",
        "reprise",
        "session",
        "unplugged",
        "cover",
        "take",
        "alternate",
        "alt",
        "mastered",
        "anniversary",
        "edition",
        "reissue",
    }
)


# What a qualifier in brackets or after " - " says of a take that is another than the plain one: a
# remix, an instrumental, a demo, a live one. "Remastered", a year, mono or stereo, "album version",
# "original version", explicit or clean, a bonus track and a guest say the same song again; any
# other "... version" is another.
_OTHER = re.compile(
    r"\b(?:(re)?mix(?:es|ed)?|rework(?:ed)?|dub|instrumental|karaoke|a\s*cap+ella|demo|live|"
    r"acoustic|unplugged|alternat(?:e|ive)|take\s*\d+|out-?take|rehearsal|session|reprise|"
    r"(?:extended|radio|club)\s+edit|\w+[\"”″']*\s+version)\b",
    re.I,
)
_SAME_SAYING = re.compile(
    r"\b(?:(?:re)?master(?:ed)?(?:\s+(?:version|edition))?|"
    r"(?:album|original|lp|cd|digital|deluxe|stereo|mono|explicit|clean|(?:19|20)\d\d)"
    r"\s+(?:version|mix|edit|edition|remaster(?:ed)?(?:\s+version)?)|"
    r"mono|stereo|explicit|clean|bonus(?:\s+track)?|(?:19|20)\d\d|"
    r"(?:feat|ft|featuring|with)\b.*)",
    re.I,
)
# An album that says it is live, or of remixes: what its files are called is no reason against.
_KIND_OF = (
    (re.compile(r"\blive\b", re.I), frozenset({"live"})),
    (
        re.compile(r"\bremix|\bre-?work|\bmixes\b|\bdub\b", re.I),
        frozenset({"remix", "mix", "rework", "dub"}),
    ),
)


def _qualifiers(text: str) -> list[str]:
    """What a name or a title says of the take besides the song: what stands in brackets, and
    what follows its first part after " - "."""
    found = re.findall(r"[(\[]([^()\[\]]*)[)\]]", text)
    return [*found, *_SPLIT.split(re.sub(r"[(\[][^()\[\]]*[)\]]", " ", text))[1:]]


def other_takes(qualifiers: Iterable[str]) -> frozenset[str]:
    """The other takes these qualifiers name (each a word, lower case), those that are the same
    song said again left out."""
    out: set[str] = set()
    for text in qualifiers:
        rest = _SAME_SAYING.sub(" ", text)
        for found in _OTHER.finditer(rest):
            word = re.sub(r"\s+(?:version|edit|mix)$", "", found[0].casefold()).strip()
            out.add(word.replace("remixed", "remix").replace("mixes", "mix"))
    return frozenset(out)


class Own(NamedTuple):
    """What a file's own tags say: "" or 0 where they say nothing."""

    title: str = ""
    artist: str = ""
    albumartist: str = ""
    album: str = ""
    track: int = 0
    disc: int = 0
    length: float = 0.0


class Album(NamedTuple):
    """What the files would be from."""

    title: str
    artist: str
    # Its kinds (Live, Remix, Compilation ...): a live album's files are called live.
    kinds: tuple[str, ...] = ()


class _Run(NamedTuple):
    """One thing a file may be called: the words, and the other parts of its name before them."""

    text: str
    others: tuple[str, ...]
    by_name: bool
    # Split at a dash that has no blanks beside it: only where that makes sense.
    dashed: bool = False


class _Info(NamedTuple):
    """What a file says of itself."""

    disc: int
    number: int
    # Whether its name has a number, and how many parts its name has besides that.
    numbered: bool
    parts: int
    runs: tuple[_Run, ...]
    folders: tuple[str, ...]
    own: Own


# A guest at the end of a title: "(feat. X)", or " feat. X"; not one that notes in brackets follow.
_ENDING = re.compile(r"\s*[(\[]?\s*\b(?:feat|ft|featuring)\b[^()\[\]]*[)\]]?\s*$", re.I)


def _guestless(text: str) -> str:
    return _ENDING.sub("", text)


def _bare(text: str) -> str:
    return _BRACKET.sub("", text)


def _forms(text: str) -> tuple[set[str], set[str]]:
    """What a title is, compared: as it is and without a guest; and, besides, without what
    stands in brackets at its end."""
    exact, bare = _peeled(text)
    return exact, {form for form, _ in bare}


def _peeled(text: str) -> tuple[set[str], list[tuple[str, tuple[str, ...]]]]:
    """What a title is as it stands, and without the notes in brackets at its end, one after
    another: each form with what was taken off it (the notes, in the order they stand)."""
    exact = {plain(text), plain(_guestless(text))} - {""}
    bare: list[tuple[str, tuple[str, ...]]] = []
    seen = set(exact)
    notes: list[str] = []
    while (found := _BRACKET.search(text)) is not None:
        notes.insert(0, found[1].strip())
        text = text[: found.start()]
        for each in (text, _guestless(text)):
            if (form := plain(each)) and form not in seen:
                seen.add(form)
                bare.append((form, tuple(notes)))
    return exact, bare


def _noise(text: str) -> bool:
    """Whether a part of a name says nothing of the song: a year, a number, where the file came
    from or how good it is."""
    words = re.findall(r"[^\W_]+", text.casefold())
    return all(w in _NOISE or w.isdigit() or re.fullmatch(r"\d+kbps|cd\d+", w) for w in words)


def _take(text: str) -> bool:
    """Whether a note says what take it is: remastered, live, a remix."""
    return any(w in _TAKE for w in re.findall(r"[^\W_]+", text.casefold()))


def _number(part: str) -> tuple[int, int, str] | None:
    """The disc, the track and the rest of a part that begins with a number."""
    found = _NUMBER.fullmatch(part)
    if found is None:
        return None
    rest = found["rest"].strip()
    if found["cd"] and (found["one"] or found["second"]):
        return int(found["cd"]), int(found["one"] or found["second"]), rest
    if found["second"]:
        return int(found["disc"]), int(found["second"]), rest
    if found["side"]:
        return 0, int(found["side"]), rest
    one = found["one"]
    if len(one) == 3 and int(one) % 100:
        return int(one) // 100, int(one) % 100, rest
    return 0, int(one), rest


def _read(file: str, own: Own) -> _Info:
    """What a file's name and tags say: its disc and number, and what it may be called."""
    leaf, folder = file.rpartition("/")[2], file.rpartition("/")[0]
    stem = leaf.rpartition(".")[0] or leaf
    text = _spaced(stem).strip()
    first = text
    disc = number = 0
    lead: list[str] = []
    # What stands in brackets before the title: its number, or a part of its own.
    while (found := _LEAD.fullmatch(text)) is not None:
        inner, text = found[1].strip(), found[2].strip()
        if (n := _number(inner)) is not None and not n[2] and not number:
            disc, number = n[0], n[1]
        elif inner and not _noise(inner):
            lead.append(inner)
    parts = [p for p in _SPLIT.split(text) if p.strip()]
    whole: tuple[str, tuple[str, ...]] | None = None
    at: int | None = None
    if number:
        pass
    elif parts and _number(parts[0]) is not None:
        at = 0
    else:
        # A part that is only a number, but the title's own; or a part that begins with one.
        alone = [i for i, p in enumerate(parts[:-1]) if i and (n := _number(p)) and not n[2]]
        if alone:
            at = alone[-1]
        else:
            at = next((i for i, p in enumerate(parts) if i and _number(p) is not None), None)
    if at is not None and (found_number := _number(parts[at])) is not None:
        disc, number, rest = found_number
        if rest:
            whole = (parts[at], tuple(parts[:at]))
            parts[at] = rest
        else:
            del parts[at]
    named = bool(number)
    count = len([p for p in parts if not blank(p)]) + len(lead)
    parts = [p for p in parts if not blank(p)]
    runs = _runs(parts, tuple(lead), False)
    # "name-artist-title": a dash with no blanks beside it, where the name has none with them.
    pieces = [p for p in parts[0].split("-") if p.strip()] if len(parts) == 1 else []
    if len(pieces) >= 2:
        runs += _runs(pieces, tuple(lead), True)
    if whole is not None:
        # "21 Guns" is no number and a title, but could be: both are tried.
        runs.append(_Run(whole[0], (*lead, *whole[1]), True))
    if lead and first != text:
        # "(I Can't Get No) Satisfaction": the bracket may be the title's own.
        runs.append(_Run(first, (), True))
    if own.title and not blank(own.title) and plain(own.title):
        runs.append(_Run(own.title, (), False))
    if not disc:
        last = folder.rpartition("/")[2]
        if (found_disc := _DISC.fullmatch(last)) is not None and (
            digits := re.search(r"\d+", found_disc[0])
        ):
            disc = int(digits[0])
    if not number:
        number = own.track
    if not disc:
        disc = own.disc
    folders = tuple(p for p in folder.split("/") if p)
    return _Info(disc, number, named, count, tuple(runs), folders, own)


# More parts than this are taken only from the end and from the beginning.
_MANY = 5


def _runs(parts: Sequence[str], lead: tuple[str, ...], dashed: bool) -> list[_Run]:
    """Each stretch of a name's parts that may be the title, with the other parts of the name:
    the artist, the album, and what else is said of the song."""
    out = []
    glue = "-" if dashed else " - "
    for i in range(len(parts)):
        for j in range(i + 1, len(parts) + 1):
            if (len(parts) > _MANY and i and j < len(parts)) or (
                dashed and not i and j == len(parts)
            ):
                continue
            around = [p for p in (*parts[:i], *parts[j:]) if not _noise(p)]
            out.append(_Run(glue.join(parts[i:j]), (*lead, *around), True, dashed))
    return out


def _near(text: str, names: Iterable[str]) -> bool:
    """Whether a text names one of these: as it is, or without a guest's name."""
    return any(_same(text, name) for name in names)


@lru_cache(maxsize=65536)
def _same(text: str, name: str) -> bool:
    """Whether a text is an artist's name: as it is, without a guest's name, and without a "The"."""
    wanted = (name, _THE.sub("", name))
    for each in (text, _GUEST.sub("", text), _THE.sub("", text)):
        if plain(each) and any(alike(each, w) >= SAME for w in wanted):
            return True
    return False


@lru_cache(maxsize=65536)
def _is_album(text: str, title: str) -> bool:
    """Whether a text is an album's title: nearly the same letters, as it is or without the
    notes in brackets at its end. Not where one holds the other: an artist's name may hold the
    title of an album."""
    return any(
        plain(each) and SequenceMatcher(None, plain(each), plain(title)).ratio() >= SAME
        for each in (text, _bare(text))
    )


def _named(text: str, titles: Iterable[str]) -> bool:
    """Whether a text is one of these albums' titles."""
    return any(_is_album(text, title) for title in titles)


class Names:
    """Which files are which tracks by their names, for one folder: built once from what each
    file's tags say (own, by the file's name in the folder)."""

    def __init__(self, own: Mapping[str, Own]) -> None:
        self._own = own
        self._ready = False
        # Threads that ask for the same folder's names wait for the one that builds them.
        self._building = threading.Lock()
        self._info: dict[str, _Info] = {}
        self._index: dict[str, list[tuple[str, int, tuple[str, ...]]]] = defaultdict(list)
        self._numbered: dict[int, list[str]] = defaultdict(list)
        self._places: set[str] = set()

    def _build(self) -> None:
        """Every file's name read, and indexed by what it may be called."""
        if self._ready:
            return
        with self._building:
            if not self._ready:
                self._index_all()
                self._ready = True

    def _index_all(self) -> None:
        self._info.clear()
        self._index.clear()
        self._numbered.clear()
        self._places.clear()
        for file, own in self._own.items():
            info = self._info[file] = _read(file, own)
            self._places.add("/".join(info.folders))
            for no, run in enumerate(info.runs):
                exact, bare = _peeled(run.text)
                for form in exact:
                    self._index[form].append((file, no, ()))
                for form, notes in bare:
                    self._index[form].append((file, no, notes))
            if not info.runs and info.number:
                self._numbered[info.number].append(file)

    def on(
        self,
        files: Collection[str],
        tracks: Mapping[int, Mapping[str, Any]],
        spots: Sequence[Sequence[int]],
        album: Album,
        beside: Collection[str],
    ) -> list[tuple[int, str, int]]:
        """(score, file, track) of every file that is one of these missing tracks by what it is
        called, best first. tracks: the missing ones, by their index in the version (title,
        artist and length may be None); spots: the disc and number of every track of the release;
        beside: the files that are on this album already."""
        self._build()
        want = files if isinstance(files, (set, frozenset)) else set(files)
        near = Counter("/".join(self._info[f].folders) for f in beside if f in self._info)
        beside_all = sum(near.values())
        together = beside_all and len(self._places) > 1
        best: dict[tuple[str, int], int] = {}

        def place(file: str) -> bool:
            """Whether it lies where at least half of the files of the album already do."""
            where = "/".join(self._info[file].folders)
            return bool(together) and near[where] * 2 >= beside_all

        for t, track in tracks.items():
            title = str(track.get("title") or "")
            exact, _ = _forms(title)
            known = [
                a for a in (track.get("artist"), album.artist) if a and plain(a) not in _VARIOUS
            ]
            length = track.get("length")
            for form in exact:
                for file, no, notes in self._index.get(form, ()):
                    if file not in want:
                        continue
                    info = self._info[file]
                    if self._another_take(
                        info, info.runs[no], notes, track.get("titles") or [title], album
                    ):
                        continue
                    points = self._points(
                        info, info.runs[no], notes, spots[t], known, album, length, place(file)
                    )
                    if points is not None and points >= FITS and points > best.get((file, t), -9):
                        best[(file, t)] = points
            # A file called by its number alone: by its length, and where it lies.
            for file in self._numbered.get(spots[t][1], ()):
                if file in want:
                    info = self._info[file]
                    points = self._by_number(info, spots[t], known, album, length, place(file))
                    if points is not None and points > best.get((file, t), -9):
                        best[(file, t)] = points
        return sorted(
            ((points, file, t) for (file, t), points in best.items()),
            key=lambda r: (-r[0], natural(r[1]), r[2]),
        )

    @staticmethod
    def _another_take(
        info: _Info, run: _Run, notes: tuple[str, ...], titles: Sequence[str], album: Album
    ) -> bool:
        """Whether a file's name or title says it is another take or mix of the song than the
        track, which the track's own title doesn't say: a remix is not the plain song by its
        name alone (titles: what the track is called on the releases of its version). A live
        album's files are called live, a remix album's remixes."""
        said = other_takes([*notes, *run.others, *_qualifiers(info.own.title)])
        if not said:
            return False
        # What any of the track's titles has (releases of an album call a song differently).
        said -= other_takes(q for title in titles for q in _qualifiers(str(title)))
        words = f"{album.title} {' '.join(album.kinds)}"
        for pattern, allowed in _KIND_OF:
            if pattern.search(words):
                said -= allowed
        return bool(said)

    def _points(
        self,
        info: _Info,
        run: _Run,
        notes: tuple[str, ...],
        spot: Sequence[int],
        known: Sequence[str],
        album: Album,
        length: Any,
        close: bool,
    ) -> int | None:
        """What a file's name and tags say for one track, in points; None where it is another
        song of the same title, or of another album. notes: what stands in brackets after the
        title in the name, which it was found without."""
        own = info.own
        said = [a for a in (own.artist, own.albumartist) if a and plain(a) not in _VARIOUS]
        if (
            own.artist
            and plain(own.artist) not in _VARIOUS
            and known
            and not _near(own.artist, known)
        ):
            return None
        titled = [album.title] if album.title else []
        # A compilation's files are named after "Various Artists"; those of an artist's album
        # are not.
        varied = plain(album.artist) in _VARIOUS
        said_so = varied and any(plain(w) in _VARIOUS for w in run.others)
        words = [w for w in run.others if not (varied and plain(w) in _VARIOUS)]
        # What is in brackets after the title: nothing, a take of it, or one more part.
        level = 0
        for note in notes:
            if _noise(note):
                continue
            if _near(note, known) or _named(note, titled):
                words.append(note)
            elif _take(note):
                level = 1
            elif not (varied and plain(note) in _VARIOUS):
                words.append(note)
        if run.dashed and not (
            info.numbered or said_so or any(_near(w, known) or _named(w, titled) for w in words)
        ):
            return None
        two = run.by_name and info.parts == 2 and not info.numbered and words
        if two and known and not _near(words[0], known) and not _named(words[0], titled):
            return None
        points = 0
        if info.number:
            right = info.number == spot[1] and (not info.disc or info.disc == spot[0])
            points += 2 if right else -1
        by_artist = bool(known) and any(_near(w, known) for w in (*words, *said))
        points += 2 * by_artist
        if album.title:
            tags = [own.album, _bare(own.album), *info.folders]
            if any(w and _named(w, titled) for w in (*words, *tags)):
                points += 2
        # What names no one of ours: another artist's or another album's name.
        strange = [w for w in words if known and not _near(w, known) and not _named(w, titled)]
        against = bool(strange) and not by_artist
        if strange:
            if len(strange) > 1 and not by_artist and not any(_named(w, titled) for w in words):
                return None
            points -= 2
        elif (
            own.album
            and not blank(own.album)
            and titled
            and not _named(own.album, titled)
            and not _named(_bare(own.album), titled)
            and not (known and any(_near(a, known) for a in said))
        ):
            # Its album tag names another album, and its artist doesn't say it is the same's.
            points -= 2
            against = True
        points += int(close)
        points += self._length(own.length, length)
        points -= level
        return None if against and points < FITS + 2 else points

    def among(
        self, file: str, tracks: Mapping[int, Mapping[str, Any]], spots: Sequence[Sequence[int]]
    ) -> int | None:
        """Which of several tracks of one title a file is, by the number its name or its tags give
        it (and its disc, where it says one), else by its length; None where that can't be told.
        tracks: the candidates, by their index in the version; spots: the disc and number of every
        track of the release."""
        self._build()
        info = self._info.get(file)
        if info is None or not tracks:
            return None
        left = list(tracks)
        if info.number:
            by_number = [
                t
                for t in left
                if spots[t][1] == info.number and (not info.disc or spots[t][0] == info.disc)
            ]
            if len(by_number) == 1:
                return by_number[0]
            # A number that several have (on other discs), or that none has: the length decides.
            left = by_number or left
        close = [t for t in left if self._length(info.own.length, tracks[t].get("length")) > 0]
        return close[0] if len(close) == 1 else None

    def says(self, file: str, title: str) -> bool:
        """Whether what a file is called, apart from its tags, is this title."""
        self._build()
        info = self._info.get(file)
        wanted = _forms(title)[0]
        if info is None:
            return False
        for run in info.runs:
            exact, bare = _peeled(run.text)
            if run.by_name and wanted & {*exact, *(form for form, _ in bare)}:
                return True
        return False

    def holds(self, file: str, title: str) -> bool:
        """Whether a file's name has this title in it, as it stands."""
        wanted = plain(title)
        return bool(wanted) and wanted in plain(file.rpartition("/")[2].rpartition(".")[0])

    def same_length(self, one: str, other: str) -> bool:
        """Whether two files called alike can be one song: as long, as far as that is known."""
        a, b = (self._own.get(f, Own()).length for f in (one, other))
        return not a or not b or abs(a - b) <= NEAR

    @staticmethod
    def _length(of_file: float, of_track: Any) -> int:
        if not of_file or not of_track:
            return 0
        off = abs(float(of_file) - float(of_track))
        return 2 if off <= NEAR else -2 if off > FAR else 0

    def _by_number(
        self,
        info: _Info,
        spot: Sequence[int],
        known: Sequence[str],
        album: Album,
        length: Any,
        close: bool,
    ) -> int | None:
        """A file with no title at all: its number, a fitting length, and where it lies or what
        its album tag says."""
        own = info.own
        if info.disc and info.disc != spot[0]:
            return None
        if (
            own.artist
            and plain(own.artist) not in _VARIOUS
            and known
            and not _near(own.artist, known)
        ):
            return None
        if not own.length or not length or abs(own.length - float(length)) > NEAR:
            return None
        named = bool(album.title) and any(
            w and _named(w, [album.title]) for w in (own.album, _bare(own.album))
        )
        if not (close or named):
            return None
        return 4 + int(close) + 2 * int(named)


def placed(
    ranked: Iterable[tuple[int, str, int]], better: Callable[[str], Any] = natural
) -> dict[str, int]:
    """Each file on one track, each track with one file, the best first; of two as good, the
    file that comes first (better), then the track."""
    out: dict[str, int] = {}
    taken: set[int] = set()
    for _, file, track in sorted(ranked, key=lambda r: (-r[0], better(r[1]), r[2])):
        if file not in out and track not in taken:
            out[file] = track
            taken.add(track)
    return out
