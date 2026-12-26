# SPDX-License-Identifier: GPL-3.0-or-later
"""Whose the files beside an album's tracks are, and so what goes with it to its new folder
(decisions 0092 and 0104, and the review of release candidate 31). In a folder of the album's
own that is everything. Where the tracks lie among other albums, as in the artist's folder,
nothing tells whose a picture or a scan is: only what names the tracks, and a cover, goes."""

from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import Any

from .deleting import MUSIC, UNREAD
from .listing import AUDIO, IMAGES, left_out, legible
from .loose import plain

# Films, as of a concert: among other albums, one of them.
FILMS = frozenset(
    {".avi", ".flv", ".m2ts", ".m4v", ".mkv", ".mov", ".mpeg", ".mpg", ".mts", ".vob", ".webm",
     ".wmv"}
)  # fmt: skip
# Whatever has music in it: a folder with any is an album's.
ANY = MUSIC | FILMS
# The artist's own files, by the names players and other programs give them.
_CALLED = "artist|fanart|biography|bio"
_ARTISTS = re.compile(rf"({_CALLED})\.(gif|jpe?g|md|nfo|pdf|png|rtf|txt|webp)", re.IGNORECASE)
_FOLDERS = re.compile(rf"{_CALLED}|extrafanart|extrathumbs", re.IGNORECASE)


def is_the_artists(name: str) -> bool:
    return _ARTISTS.fullmatch(name) is not None


def is_an_artists_folder(name: str) -> bool:
    """Whether a folder beside the albums is called as one of an artist's pictures or texts."""
    return _FOLDERS.fullmatch(name) is not None


def is_a_cover(name: str) -> bool:
    path = Path(name)
    return path.stem.lower() == "cover" and path.suffix.lower() in IMAGES


def holds(folder: Path, kinds: Collection[str]) -> bool:
    """Whether a folder has a file of these kinds, however deep in it; also one whose name
    can't be read, which no list of albums has."""
    return any(
        os.path.splitext(name)[1].lower() in kinds and not (left_out(name) and legible(name))
        for _, _, names in os.walk(folder)
        for name in names
    )


def _words(text: Any) -> list[str]:
    flat = unicodedata.normalize("NFKD", str(text or "")).casefold()
    flat = "".join(c for c in flat if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", flat)  # the names made have _ for a sign


def _is_in(some: list[str], words: list[str]) -> bool:
    return any(words[n : n + len(some)] == some for n in range(len(words) - len(some) + 1))


def has_the_name(folder: str, artist: Any) -> bool:
    """Whether a folder has an artist's name, as people write it: the words in any order, with or
    without "the", whatever the accents, the capitals and the signs (Beatles, The)."""
    if plain(folder) and plain(folder) == plain(artist):
        return True
    one, other = (sorted(w for w in _words(text) if w != "the") for text in (folder, artist))
    return bool(one) and one == other


def _titles(album: Any) -> list[list[str]]:
    """The words of a title: all, and those without what stands in brackets, as folders often
    leave out "(Deluxe Edition)"."""
    short = re.sub(r"\([^()]*\)|\[[^\[\]]*\]|\{[^{}]*\}", " ", str(album or ""))
    return [words for words in (_words(album), _words(short)) if words]


def is_its_own(folder: str, albums: Iterable[Mapping[str, Any]]) -> bool:
    """Whether a folder, by its name, is that of an album in it: it has the title. One named as
    the artist is the artist's, whatever the album is called. albums: what their names are made
    from (matching.NAMING)."""
    words = _words(folder)
    for album in albums:
        artists = {plain(album.get("albumartist")), plain(album.get("artist"))} - {""}
        titles = _titles(album.get("album"))
        named = any(has_the_name(folder, album.get(of)) for of in ("albumartist", "artist"))
        if named or not any(_is_in(title, words) for title in titles):
            continue
        # A title that is the artist's name says nothing, unless a year or so stands beside it.
        if plain(album.get("album")) not in artists or any(w.isdigit() for w in words):
            return True
    return False


def is_named_for(folder: str, albums: Iterable[Mapping[str, Any]]) -> bool:
    """Whether a folder has the name of these albums' artist."""
    return any(has_the_name(folder, album.get("albumartist")) for album in albums)


def is_among_others(
    here: Path, pieces: Collection[str], albums: Iterable[Mapping[str, Any]], loose: bool
) -> bool:
    """Whether an album's tracks lie in a folder that holds other albums, of kinds the curator
    doesn't read too, and that isn't the album's own. pieces: its disc folders; loose: whether
    they lie loose in the artist's folder: there a film is another work of the artist's, and
    beside an album in a folder of its own it is the bonus DVD."""
    inside = [
        path
        for path in sorted(here.iterdir())
        if path.is_dir()
        and not path.is_symlink()
        and path.name not in pieces
        and not left_out(path.name)
    ]
    kinds = ANY if loose else MUSIC
    return any(holds(p, kinds) for p in inside) and not is_its_own(here.name, albums)


def stays(folder: Path) -> bool:
    """Whether a folder beside the tracks stays where it is, as it has other music in it."""
    return holds(folder, AUDIO | UNREAD)


def artists_folder(template: str, to: str) -> str:
    """The artist's folder in an album's new place: the one the library's names make of the
    album artist alone; '' where they make none, as in "Artist - Album"."""
    *folders, _ = template.split("/")
    parts = to.split("/") if to else []
    if len(folders) != len(parts):
        return ""
    for n, piece in enumerate(folders[:-1]):
        if re.findall(r"%(\w+)%", piece) == ["albumartist"]:
            return "/".join(parts[: n + 1])
    return ""
