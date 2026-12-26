# SPDX-License-Identifier: GPL-3.0-or-later
"""One artist written in several ways (rc.30 findings): two spellings that look alike, such as
with a straight and a curly apostrophe, are two artists to a player, each with some of the
albums. What tells them apart, in words, and one written for another."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any


def _to(table: Mapping[str, str]) -> Callable[[str], str]:
    codes = {ord(k): v for k, v in table.items()}
    return lambda text: text.translate(codes)


def _bare(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


_APOSTROPHES = _to(dict.fromkeys("\u2019\u2018\u02bc\u2032\u00b4`\uff07", "'"))
_DASHES = _to(dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe63\uff0d", "-"))
_QUOTES = _to(dict.fromkeys("\u201c\u201d\u201e\u00ab\u00bb\uff02", '"'))
_DOTS = _to({"\u2026": "..."})
# What two spellings may differ in, and how a text reads without it.
_WAYS: tuple[tuple[str, Callable[[str], str]], ...] = (
    ("how accents are stored", lambda t: unicodedata.normalize("NFC", t)),
    ("the apostrophe", _APOSTROPHES),
    ("the dash", _DASHES),
    ("the quotation marks", _QUOTES),
    ("the dots", _DOTS),
    ("the spaces", lambda t: " ".join(t.split())),
    ("capital letters", str.casefold),
    ("accents", _bare),
    ("“&” and “and”", lambda t: re.sub(r"\s*(?:&|\+|\band\b)\s*", " & ", t, flags=re.IGNORECASE)),
    ("“The”", lambda t: re.sub(r"^the\s+|\s*,\s*the$", "", t, flags=re.IGNORECASE)),
)


def apart(one: str, other: str) -> str:
    """What two spellings of a name differ in: "the apostrophe and capital letters"; "" for
    two names that differ in more."""
    ways = []
    for way, plain in _WAYS:
        if one == other:
            break
        a, b = plain(one), plain(other)
        # Only what brings them closer: both may have the same accents, and differ elsewhere.
        if (a, b) != (one, other) and (a == b or _apartness(a, b) < _apartness(one, other)):
            ways.append(way)
        one, other = a, b
    if one != other:
        return ""
    return ways[0] if len(ways) == 1 else ", ".join(ways[:-1]) + " and " + ways[-1] if ways else ""


def _apartness(one: str, other: str) -> int:
    return sum(a != b for a, b in zip(one, other, strict=False)) + abs(len(one) - len(other))


def best(names: Mapping[str, Sequence[Any]], known: str = "") -> str:
    """The name to show an artist by: MusicBrainz's where an album writes it so, else the one
    most albums write."""
    if known in names:
        return known
    return min(names, key=lambda n: (-len(names[n]), n)) if names else known


# What joins the names of several artists in one text.
JOINED = r"\s*[,;&]\s*|\s+(?:/|\+|feat\.?|featuring|ft\.?|with|vs\.?|and)\s+"
# Where a whole name begins and ends in such a text: at its ends, at what joins it to
# another, or at brackets around a guest.
_GUEST = r"\s*[(\[]\s*(?:feat\.?|featuring|ft\.?|with)\s+"
_BEFORE = rf"^\s*|{JOINED}|\s*,\s*and\s+|{_GUEST}"
_AFTER = rf"\s*$|{JOINED}|{_GUEST}|\s*[)\]]"
# What a comma joins to a name that isn't another's: "Low Tides, The" is one name.
_OF_IT = rf"\s*,\s*(?:the|jr|sr|ii|iii)\b\.?(?:{_AFTER})"


def _within(names: Iterable[str]) -> re.Pattern[str]:
    """These names, each only as a whole name in a text."""
    pattern = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"({_BEFORE})({pattern})(?!{_OF_IT})(?={_AFTER})", re.IGNORECASE)


def respelt(value: Any, names: Iterable[str], to: str) -> Any:
    """A tag's value with an artist's other names written as one: the whole of it, each of a
    list, or a whole name where several artists are named in one text. A name that is right
    already stays, and so does one that is a part of another artist's."""
    others = {n for n in names if n and n != to}
    if isinstance(value, list):
        return [respelt(v, others, to) for v in value]
    if not isinstance(value, str) or not others or value == to:
        return value
    if value in others:
        return to
    # The right name is looked for too: where it stands, none in it is written anew.
    return _within({*others, to}).sub(lambda m: m[1] + (to if m[2] in others else m[2]), value)


def of_all(credited: Sequence[tuple[str, str]]) -> bool:
    """Whether the one name an album's files give is that of all its artists together: they
    name several MusicBrainz artists and not each one's name. It is no spelling of the first."""
    return len(credited) > 1 and not any(name for _, name in credited[1:])


def alone(ways: Mapping[str, Sequence[Any]], known: str = "") -> dict[str, Sequence[Any]]:
    """The ways an artist's albums write its name, without those that name others beside it, as
    an album of two artists does whose files name one MusicBrainz artist only. Such a name is
    on fewer albums than the one in it: "Ann Kite & The Season" on most of them is a band, of
    whom one album says "Ann Kite". known: as MusicBrainz writes it, which may be such a name,
    and so may another spelling of it."""

    def joint(name: str) -> bool:
        inside = [
            n
            for n, on in ways.items()
            if len(on) > len(ways[name]) and n in name and not apart(n, name)
        ]
        if not inside or _within(inside).search(name) is None:
            return False
        return name != known and not apart(name, known)

    return {n: on for n, on in ways.items() if not joint(n)}
