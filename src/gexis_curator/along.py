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
from .listing import AUDIO, IMAGES, left_out
from .loose import plain

# Films, as of a concert: among other albums, one of them.
FILMS = frozenset(
    {".avi", ".flv", ".m2ts", ".m4v", ".mkv", ".mov", ".mpeg", ".mpg", ".mts", ".vob", ".webm",
     ".wmv"}
)  # fmt: skip
# Whatever has music in it: a folder with any is an album's.
ANY = MUSIC | FILMS
# The artist's own files, by the names players and other programs give them.
_ARTISTS = re.compile(
    r"(artist|fanart|biography|bio)\.(gif|jpe?g|md|nfo|pdf|png|rtf|txt|webp)", re.IGNORECASE
)


def is_the_artists(name: str) -> bool:
    return _ARTISTS.fullmatch(name) is not None


def is_a_cover(name: str) -> bool:
    path = Path(name)
    return path.stem.lower() == "cover" and path.suffix.lower() in IMAGES


def holds(folder: Path, kinds: Collection[str]) -> bool:
    """Whether a folder has a file of these kinds, however deep in it."""
    return any(
        os.path.splitext(name)[1].lower() in kinds and not left_out(name)
        for _, _, names in os.walk(folder)
        for name in names
    )


def _words(text: Any) -> list[str]:
    flat = unicodedata.normalize("NFKD", str(text or "")).casefold()
    flat = "".join(c for c in flat if not unicodedata.combining(c))
    return re.findall(r"\w+", flat)


def _is_in(some: list[str], words: list[str]) -> bool:
    return any(words[n : n + len(some)] == some for n in range(len(words) - len(some) + 1))


def is_its_own(folder: str, albums: Iterable[Mapping[str, Any]]) -> bool:
    """Whether a folder, by its name, is that of an album in it: it has the title. One named as
    the artist is the artist's, whatever the album is called. albums: what their names are made
    from (matching.NAMING)."""
    words = _words(folder)
    for album in albums:
        title = _words(album.get("album"))
        artists = {plain(album.get("albumartist")), plain(album.get("artist"))} - {""}
        if not title or plain(folder) in artists or not _is_in(title, words):
            continue
        # A title that is the artist's name says nothing, unless a year or so stands beside it.
        if plain(album.get("album")) not in artists or any(w.isdigit() for w in words):
            return True
    return False


def is_named_for(folder: str, albums: Iterable[Mapping[str, Any]]) -> bool:
    """Whether a folder has the name of these albums' artist."""
    return plain(folder) in {plain(album.get("albumartist")) for album in albums} - {""}


def is_among_others(
    here: Path, pieces: Collection[str], albums: Iterable[Mapping[str, Any]]
) -> bool:
    """Whether an album's tracks lie in a folder that holds other albums, of kinds the curator
    doesn't read too, and that isn't the album's own. pieces: its disc folders."""
    inside = [
        path
        for path in sorted(here.iterdir())
        if path.is_dir()
        and not path.is_symlink()
        and path.name not in pieces
        and not left_out(path.name)
    ]
    return any(holds(p, ANY) for p in inside) and not is_its_own(here.name, albums)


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
