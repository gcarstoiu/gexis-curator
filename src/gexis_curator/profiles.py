# SPDX-License-Identifier: GPL-3.0-or-later
"""Player profiles (M15, decision 0022): what each player shows for a track with several
artists, by tag family, and the form a library writes for the players it ticks.

Forms the curator can write when a credit has several artists:
- values: several values in the artist tag (ID3v2.3 joins them with '/', as mutagen does)
- semicolon: one value, the names joined with '; '
- printed: one value, the credit as the release prints it ('A feat. B')

What a player shows, best first: apart (each artist on its own), printed (the credit as
printed, one name), joined (the names run together as one name), first (only the first).
Finding 006 has the checks behind each profile."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import several

FORMS = ("values", "semicolon", "printed")
SHOWS = ("apart", "printed", "joined", "first")
SEMICOLON = "; "

# mediafile's format names (the index's 'format') -> tag family; ID3 is split by version.
FAMILY_OF_FORMAT = {
    "mp3": "id3",
    "aiff": "id3",
    "wav": "id3",
    "dsf": "id3",
    "flac": "vorbis",
    "ogg": "vorbis",
    "opus": "vorbis",
    "aac": "mp4",
    "alac": "mp4",
    "ape": "ape",
    "wv": "ape",
    "mpc": "ape",
    "asf": "asf",
}
# How the screens name a family's formats.
FORMAT_NAMES = {
    "id3v24": "MP3",
    "id3v23": "MP3",
    "vorbis": "FLAC and Ogg",
    "mp4": "M4A",
    "ape": "WavPack",
    "asf": "WMA",
}


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    # family -> what it shows for several values in one tag: apart, joined or first
    values: Mapping[str, str]
    # the same for the album artist, where it differs (Plex reads one album artist)
    album_values: Mapping[str, str] = field(default_factory=dict)
    # the separators it splits one value on
    splits: frozenset[str] = frozenset()
    # a player that reads its library through another shows what that one shows
    reads_through: str | None = None
    checked: str = ""
    names: tuple[str, ...] = field(default=())


class Invalid(Exception):
    """A profile in a plugin.json that doesn't say what the curator needs."""


def from_manifest(plugin_id: str, name: str, block: Any) -> Profile:
    if not isinstance(block, dict):
        raise Invalid("Its plugin.json has no profile.")
    through = block.get("reads_through")
    if through is not None:
        if not isinstance(through, str) or not through:
            raise Invalid("Its profile's reads_through must name a player profile.")
        return Profile(
            plugin_id, name, {}, reads_through=through, checked=str(block.get("checked", ""))
        )
    values = _family_map(block.get("several_values"), "several_values")
    album = block.get("several_album_artists")
    album_values = _family_map(album, "several_album_artists") if album is not None else {}
    splits = block.get("splits", [])
    if not isinstance(splits, list) or not all(isinstance(s, str) and s for s in splits):
        raise Invalid("Its profile's splits must be a list of separators.")
    return Profile(
        plugin_id,
        name,
        values,
        album_values,
        frozenset(splits),
        checked=str(block.get("checked", "")),
    )


def _family_map(given: Any, key: str) -> dict[str, str]:
    if not isinstance(given, dict) or not given:
        raise Invalid(f"Its profile needs {key}: what it shows for each tag family.")
    for family, shows in given.items():
        if family not in several.FAMILIES or shows not in ("apart", "joined", "first"):
            raise Invalid(
                f"Its profile says {family!r}: {shows!r}; families are"
                f" {', '.join(several.FAMILIES)}, and each shows apart, joined or first."
            )
    return dict(given)


def resolve(chosen: list[Profile], every: Mapping[str, Profile]) -> list[Profile]:
    """The ticked players' profiles, each that reads through another standing for it, and
    the names that share a profile kept together (Gexis Player with Lyrion)."""
    out: dict[str, Profile] = {}
    for profile in chosen:
        target = every.get(profile.reads_through, profile) if profile.reads_through else profile
        held = out.get(target.id)
        names = (held.names if held else ()) + (profile.name,)
        out[target.id] = Profile(
            target.id,
            target.name,
            target.values,
            target.album_values,
            target.splits,
            None,
            target.checked,
            names,
        )
    return list(out.values())


def shows(profile: Profile, family: str, form: str, tag: str = "artist") -> str:
    """What the player shows for one field written in this form."""
    if form == "printed":
        return "printed"
    if form == "semicolon":
        return "apart" if ";" in profile.splits else "joined"
    # ID3v2.3 holds one value: mutagen joins several with '/'. A family a profile doesn't
    # name is taken as one name, the cautious reading.
    if tag == "albumartist" and family in profile.album_values:
        return profile.album_values[family]
    return profile.values.get(family, "joined")


def _rank(outcome: str) -> int:
    return SHOWS.index(outcome)


def best(profile: Profile, family: str, others: list[Profile], tag: str = "artist") -> str:
    """The form that shows the tag's artists apart in this player, the others' worst
    outcome the least bad; printed if no form does."""
    apart = [f for f in ("values", "semicolon") if shows(profile, family, f, tag) == "apart"]
    if not apart:
        return "printed"
    return min(
        apart,
        key=lambda f: (
            max((_rank(shows(o, family, f, tag)) for o in others), default=0),
            sum(_rank(shows(o, family, f, tag)) for o in others),
            FORMS.index(f),
        ),
    )


def agreed(players: list[Profile], family: str, tag: str = "artist") -> str | None:
    """A form every player shows apart, if there is one."""
    for form in ("values", "semicolon"):
        if all(shows(p, family, form, tag) == "apart" for p in players):
            return form
    if all(best(p, family, [], tag) == "printed" for p in players):
        return "printed"
    return None


def decide(
    players: list[Profile], favoured: str | None, families: Iterable[str]
) -> dict[str, dict[str, str]]:
    """tag -> family -> form, for a library's ticked players and the one it favours. Each
    tag is decided apart: Plex, for one, reads several track artists as one name but only
    the first of several album artists in ID3."""
    lead = next((p for p in players if p.id == favoured), players[0] if players else None)
    out: dict[str, dict[str, str]] = {}
    for tag in several.FIELDS:
        out[tag] = {}
        for family in families:
            found = agreed(players, family, tag)
            if found is None and lead is not None:
                found = best(lead, family, [p for p in players if p is not lead], tag)
            out[tag][family] = found or "printed"
    return out


def conflicts(players: list[Profile], families: Iterable[str]) -> list[str]:
    """The families where the players agree on no form, for either tag."""
    return [f for f in families if any(agreed(players, f, tag) is None for tag in several.FIELDS)]


def families_of(formats: Iterable[str], v23: bool) -> list[str]:
    """The tag families a library's files carry, by the index's format names."""
    out = []
    for fmt in formats:
        found = FAMILY_OF_FORMAT.get(str(fmt).lower())
        if found == "id3":
            found = "id3v23" if v23 else "id3v24"
        if found and found not in out:
            out.append(found)
    return sorted(out, key=several.FAMILIES.index)


def shape(
    credit: Mapping[str, Any], forms: Mapping[str, Mapping[str, str]], v23: bool
) -> list[dict[str, Any]]:
    """The artist and album artist changes for one file: its credit written in the form its
    family takes for each tag. A value that is one name is a string; several, a list."""
    family = several.family(str(credit["kind"]), v23)
    out = []
    for name in several.FIELDS:
        form = (forms.get(name) or {}).get(family, "printed")
        given = credit.get(name) or {}
        values = [v for v in given.get("values") or [] if v]
        printed = given.get("printed") or None
        if len(values) > 1 and form == "values":
            to: Any = values
        elif len(values) > 1 and form == "semicolon":
            to = SEMICOLON.join(values)
        else:
            to = printed
        now = credit.get("now", {}).get(name) or []
        current: Any = now[0] if len(now) == 1 else (list(now) or None)
        if current != to and not (family == "id3v23" and several.is_joined(current, to)):
            out.append({"field": name, "from": current, "to": to})
    return out


def reshaped(
    change: Mapping[str, Any],
    forms: Mapping[str, Mapping[str, str]],
    v23: bool,
    order: Sequence[str],
) -> dict[str, Any]:
    """One file's proposed changes with its artist and album artist in the form the
    library's players now take; the rest as they were. A file matched before Phase 7
    carries no credit and is left as it is."""
    credit = change.get("credit")
    if not credit:
        return dict(change)
    kept = [t for t in change["tags"] if t["field"] not in several.FIELDS]
    tags = sorted(
        kept + shape(credit, forms, v23),
        key=lambda t: order.index(t["field"]) if t["field"] in order else len(order),
    )
    return {**change, "tags": tags}
