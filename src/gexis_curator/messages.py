# SPDX-License-Identifier: GPL-3.0-or-later
"""What a notification says (notify.py sends it): one message for each finished check,
match, apply and undo. The title says what was done and in which library; the body names
up to three albums and says what needs the user. What failed is in both.

An apply is named from its albums' own results, which say what was written to each
(decision 0081), not from the job.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import job_names
from .jobs import WITHOUT

# The jobs a message is sent for, by kind: a check ends with its report job.
EVENTS = {"report": "check", "match": "match", "apply": "apply", "undo": "undo"}
# `picture` is the path of a small JPEG, filled in where the message is sent (notify.py).
TEST: dict[str, Any] = {
    "event": "test",
    "title": "Test message",
    "body": "A test message from gexis-curator: notifications reach you here.",
    "library": None,
    "picture": None,
}

# Albums named in a message, and an album's name at most, in characters.
NAMED = 3
LONGEST = 60

# What an apply wrote (apply.written_what): the title once written, the title once undone,
# and what each album's sentence says after its name, for one album and for several.
_WHAT: dict[str, tuple[str, str, str, str]] = {
    "identify": (
        "Releases written",
        "Identify undone",
        "now has its release’s tags",
        "now have their releases’ tags",
    ),
    "tags": (
        "Release tags written",
        "Release tags undone",
        "now has its release’s tags",
        "now have their releases’ tags",
    ),
    "rename": ("Albums renamed", "Rename undone", "has its new names", "have their new names"),
    "move": (
        "Albums moved",
        "Move undone",
        "has moved into the library",
        "have moved into the library",
    ),
    "copy": (
        "Albums copied",
        "Copies removed",
        "has its copy in the library",
        "have their copies in the library",
    ),
    "covers": ("Covers written", "Covers undone", "now has its cover", "now have their covers"),
    "clean": (
        "Old tags removed",
        "Clean up undone",
        "no longer has the old tags you chose",
        "no longer have the old tags you chose",
    ),
    "sound": ("Sound analysis written", "Sound analysis undone", "", ""),
    "lyrics": ("Lyrics written", "Lyrics undone", "", ""),
    "edit": ("Edits written", "Edits undone", "has your edits", "have your edits"),
    "together": (
        "Folders put together",
        "Put together undone",
        "has the files moved into it",
        "have the files moved into them",
    ),
    "aside": (
        "Files put in quarantine",
        "Files out of quarantine",
        "had a file that can’t be read put in quarantine",
        "had files that can’t be read put in quarantine",
    ),
    "changes": ("Changes written", "Changes undone", "was written", "were written"),
}
# The values a sound analysis writes, as an album's summary counts them (checks.describe).
_SOUND = (("bpm", "tempo"), ("key", "key"), ("mood", "moods"))


@dataclass(frozen=True)
class Facts:
    """What the library knows of a finished job's albums, beyond their units' results."""

    # Each unit's album as the screens show it now, by the unit's subject.
    named: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    # A match's folders no release was found for.
    unmatched: frozenset[str] = frozenset()
    # What an undo's albums had written, by folder.
    whats: Mapping[str, Sequence[str]] = field(default_factory=dict)
    # A check's: the folders it read, those it couldn't, the report's findings by section,
    # and the checks that failed.
    read: Sequence[str] = ()
    unread: Sequence[str] = ()
    sections: Sequence[tuple[str, int]] | None = None
    broken: Sequence[str] = ()
    # Why a check couldn't list the library at all, as when its share isn't mounted.
    unlisted: str = ""
    # What to call an album that has no name in the library, by the unit's subject: an album put
    # back out of a folder of several is called by its own folder, not the folder it came from.
    called: Mapping[str, str] = field(default_factory=dict)

    def title(self, folder: str) -> str:
        """An album's name on one line, cut when it is very long; its folder's without one."""
        name = str(
            self.named.get(folder, {}).get("title")
            or self.called.get(folder)
            or folder.rsplit("/", 1)[-1]
        )
        name = " ".join(name.split()) or "the top folder"
        return name if len(name) <= LONGEST else name[: LONGEST - 1].rstrip() + "…"

    def names(self, folders: Iterable[str]) -> str:
        """Copper Hills, Salt Flats, Low Tide and 13 more."""
        folders = list(folders)
        shown = [self.title(f) for f in folders[:NAMED]]
        if len(folders) > NAMED:
            shown.append(f"{len(folders) - NAMED:,} more")
        return _and(shown)


def _and(words: Sequence[str]) -> str:
    return " and ".join([", ".join(words[:-1]), words[-1]]) if len(words) > 1 else "".join(words)


def _plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count:,} {one if count == 1 else many or one + 's'}"


def _are(count: int, one: str = "is", many: str = "are") -> str:
    return f"{count:,} {one if count == 1 else many}"


def _state(unit: Mapping[str, Any]) -> str:
    return "failed" if unit["state"] == "failed" else str((unit["result"] or {}).get("state"))


def _where(units: Sequence[Mapping[str, Any]], *states: str) -> list[str]:
    return [str(u["subject"]) for u in units if _state(u) in states]


def _sound(folders: Sequence[str], facts: Facts) -> str:
    """The values every one of these albums now has; what was written, when that isn't
    known or differs."""
    found = [word for key, word in _SOUND if all(facts.named.get(f, {}).get(key) for f in folders)]
    if not found:
        return f"{facts.names(folders)}: the values found are in the files."
    if len(folders) == 1:
        return f"{facts.names(folders)} now has {_and(found)}."
    return f"{len(folders):,} albums now have {_and(found)}: {facts.names(folders)}."


def _lyrics(folders: Sequence[str], facts: Facts) -> str:
    """How many of the albums' tracks have lyrics now, and how many of them synced."""
    counts = [facts.named.get(f, {}).get("lyrics") or {} for f in folders]
    synced = sum(int(c.get("synced") or 0) for c in counts)
    tracks = synced + sum(int(c.get("plain") or 0) for c in counts)
    if not tracks:
        return f"{facts.names(folders)}: the lyrics found are in the files."
    has = "track now has" if tracks == 1 else "tracks now have"
    if synced in (0, tracks):
        kind = "synced" if synced else "not synced"
        said = f"{tracks:,} {has} lyrics, {'all ' if synced and tracks > 1 else ''}{kind}"
    else:
        said = f"{tracks:,} {has} lyrics, {synced:,} of them synced"
    return f"{facts.names(folders)}: {said}."


def _written(what: str, folders: Sequence[str], facts: Facts) -> str:
    if what == "sound":
        return _sound(folders, facts)
    if what == "lyrics":
        return _lyrics(folders, facts)
    return f"{facts.names(folders)} {_WHAT[what][2 if len(folders) == 1 else 3]}."


def _by_what(pairs: Iterable[tuple[str, str]]) -> dict[str, list[str]]:
    """The albums by what was written to them, in the order of the first of each."""
    out: dict[str, list[str]] = {}
    for folder, what in pairs:
        out.setdefault(what if what in _WHAT else "changes", []).append(folder)
    return out


def wrote(result: Mapping[str, Any]) -> list[str]:
    """What an album's result says was written to it: more than one where another action's
    finds waited with it; one alone in results from before that was kept."""
    return [str(w) for w in result.get("wrote") or [result.get("what") or "changes"]]


def _titled(whats: Mapping[str, Sequence[str]], undone: int) -> str:
    """The title for what a job wrote, or put back: each named, when several."""
    if len(whats) == 1:
        return _WHAT[next(iter(whats))][undone]
    said = job_names.written(whats)
    return f"{said[0].upper()}{said[1:]} {'undone' if undone else 'written'}"


def _apply(units: Sequence[Mapping[str, Any]], facts: Facts, after: bool) -> tuple[str, str]:
    done = _by_what(
        (str(u["subject"]), what)
        for u in units
        if _state(u) == "applied"
        for what in (["identify"] if after else wrote(u["result"]))
    )
    # An action found nothing for some, or they were right already (decision 0107).
    bare = [str(u["subject"]) for u in units if _state(u) in WITHOUT]
    left = [str(u["subject"]) for u in units if _state(u) not in ("applied", *WITHOUT)]
    said = [_written(what, folders, facts) for what, folders in done.items()]
    if bare:
        said.append(f"Nothing to write for {_plural(len(bare), 'album')}.")
    if left:
        said.append(
            f"{_plural(len(left), 'album')} couldn’t be written: {facts.names(left)}. "
            "Open the curator to see why."
        )
    if not done:
        return "Nothing written", " ".join(said) or "There was nothing to write."
    title = _titled(done, 0)
    if sum(map(len, done.values())) == 1:
        title = {
            "Releases written": "Release written",
            "Albums renamed": "Album renamed",
            "Albums moved": "Album moved",
            "Albums copied": "Album copied",
            "Covers written": "Cover written",
        }.get(title, title)
    return title + (f", {len(left):,} failed" if left else ""), " ".join(said)


def _undo(units: Sequence[Mapping[str, Any]], facts: Facts) -> tuple[str, str]:
    back = _where(units, "undone")
    partly = _where(units, "partly undone")
    left = [str(u["subject"]) for u in units if _state(u) not in ("undone", "partly undone")]
    whats = _by_what((f, w) for f in [*back, *partly] for w in facts.whats.get(f, ["changes"]))
    title = _titled(whats, 1) if whats else ""
    said = []
    if back:
        one = len(back) == 1
        said.append(f"{facts.names(back)} {'is as it was' if one else 'are as they were'} before.")
    if partly:
        said.append(f"{_are(len(partly))} only partly back: {facts.names(partly)}.")
    if left:
        said.append(f"{_plural(len(left), 'album')} couldn’t be put back: {facts.names(left)}.")
    if partly or left:
        said.append("Open the curator to see why.")
    # What was written to them later went first, also where the album itself then stayed.
    later = sum(1 for u in units if isinstance(u["result"], dict) and u["result"].get("also"))
    if later:
        said.append(f"What was done to {_plural(later, 'album')} later was undone too.")
    if not whats and later:
        return "Later changes undone", " ".join(said)
    if not whats:
        return "Nothing undone", " ".join(said) or "There was nothing to undo."
    title += f", {len(partly):,} only partly" if partly else ""
    return title + (f", {len(left):,} failed" if left else ""), " ".join(said)


def _match(units: Sequence[Mapping[str, Any]], facts: Facts, applies: bool) -> tuple[str, str]:
    sure, current, picked = (_where(units, s) for s in ("sure", "up to date", "picked"))
    waits = _where(units, "review")
    pick = [f for f in waits if f not in facts.unmatched]
    none = [f for f in waits if f in facts.unmatched] + _where(units, "empty")
    failed = _where(units, "failed")
    said = []
    if sure:
        one = len(sure) == 1
        written = "is being written" if one else "are being written"
        goes = written if applies else "waits for Use" if one else "wait for Use"
        said.append(f"{_are(len(sure), 'has', 'have')} a match and {goes}.")
    if pick:
        said.append(
            f"{_are(len(pick), 'waits', 'wait')} for you to pick a release: {facts.names(pick)}."
        )
    if none:
        said.append(f"{_are(len(none), 'has', 'have')} no match: {facts.names(none)}.")
    if picked:
        said.append(f"{_are(len(picked), 'waits', 'wait')} for Use on the release you picked.")
    if current:
        has = "has its release’s" if len(current) == 1 else "have their releases’"
        said.append(f"{len(current):,} already {has} tags.")
    if failed:
        said.append(
            f"{len(failed):,} got no answer: {facts.names(failed)}. "
            f"{'It is' if len(failed) == 1 else 'They are'} tried again next time."
        )
    found = len(units) - len(failed) - len(none)
    title = f"Identified {_plural(found, 'folder')}" if found else "Nothing identified"
    return (
        title + (f", {len(failed):,} failed" if failed else ""),
        " ".join(said) or "There was no folder to look up.",
    )


def _check(units: Sequence[Mapping[str, Any]], facts: Facts, albums: int) -> tuple[str, str]:
    if facts.unlisted:
        return "Library check failed", facts.unlisted
    failed = any(_state(u) == "failed" for u in units)
    said = f"{_plural(albums, 'album')} checked"
    if 0 < len(facts.read) < albums:
        said += f"; files were read in {len(facts.read):,}: {facts.names(facts.read)}"
    sentences = [f"{said}."]
    if facts.unread:
        many = _plural(len(facts.unread), "album")
        sentences.append(f"{many} couldn’t be read: {facts.names(facts.unread)}.")
    if failed:
        sentences.append("The health report couldn’t be written. Open the curator to see why.")
        return "Library check failed", " ".join(sentences)
    if facts.sections is None:
        found = sum(int((u["result"] or {}).get("findings") or 0) for u in units)
        listed: list[tuple[str, int]] = []
    else:
        listed = sorted((s for s in facts.sections if s[1]), key=lambda s: -s[1])
        found = sum(n for _, n in listed)
    report = f"The health report lists {_plural(found, 'finding') if found else 'nothing'}"
    if listed:
        top = [f"{name} ({n:,})" for name, n in listed[:NAMED]]
        if rest := sum(n for _, n in listed[NAMED:]):
            top.append(f"{rest:,} more")
        report += f": {_and(top)}"
    sentences.append(f"{report}.")
    if facts.broken:
        sentences.append(
            f"{_plural(len(facts.broken), 'check')} of the report failed: {_and(facts.broken)}."
        )
    wrong = len(facts.unread) + len(facts.broken)
    return "Library checked" + (f", {wrong:,} failed" if wrong else ""), " ".join(sentences)


def told(job: Mapping[str, Any]) -> bool:
    """Whether a finished job has a message: not one the user waits for on the screen."""
    if job.get("kind") not in EVENTS:
        return False
    # An Undo runs on the user's own queue, whatever it takes back (apply.begin_undo).
    of_a_run = bool((job.get("params") or {}).get("tell"))
    return of_a_run or not str(job.get("library", "")).endswith(":you")


def message(
    job: Mapping[str, Any],
    library: Mapping[str, Any],
    units: Sequence[Mapping[str, Any]],
    facts: Facts | None = None,
) -> dict[str, Any] | None:
    """What to say when a job finishes, or None for a job nobody is told about."""
    if not told(job):
        return None
    event = EVENTS[str(job["kind"])]
    facts = facts or Facts()
    params = job.get("params") or {}
    if event == "check":
        albums = int((library.get("counts") or {}).get("albums") or 0)
        title, body = _check(units, facts, albums)
    elif event == "match":
        title, body = _match(units, facts, bool(params.get("apply")))
    elif event == "apply":
        # The sure releases of a match, written whole (decision 0041).
        title, body = _apply(units, facts, params.get("after") is not None)
    else:
        title, body = _undo(units, facts)
    name = str(library.get("name") or "")
    return {
        "event": event,
        "title": f"{title} · {name}" if name else title,
        "body": body,
        "library": name or "the library",
        "picture": None,
    }


def shown_albums(
    job: Mapping[str, Any], units: Sequence[Mapping[str, Any]], facts: Facts
) -> list[str]:
    """The albums a message's picture shows, in the order the body names them: those that
    came to something; in a match, those waiting for the user first."""
    kind = job.get("kind")
    if kind == "report":
        return list(facts.read)
    if kind == "apply":
        return _where(units, "applied")
    if kind == "undo":
        return _where(units, "undone", "partly undone")
    if kind == "match":
        waits = [f for f in _where(units, "review") if f not in facts.unmatched]
        return [*waits, *_where(units, "picked", "sure", "up to date")]
    return []
