# SPDX-License-Identifier: GPL-3.0-or-later
"""What each job is called (rc.21 findings): the act, then on what and how many, as "Write
lyrics to" and "3 albums". The service names a job once and gives the name with it, so
Jobs, Home, the header's drop-down, the toasts and the log all say the same. A name holds
counts only, never an album, an artist or a folder, as the log keeps it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

# What a write puts into the files, by the action it comes from (apply.written_all), in the
# order a job writing several names them.
WRITES: dict[str, str] = {
    "identify": "release tags",
    "tags": "release tags",
    "sort": "mixed folders",
    "edit": "edits",
    "names": "one name for an artist",
    "rename": "new names",
    "move": "albums moved",
    "copy": "albums copied",
    "clean": "cleaned-up tags",
    "covers": "covers",
    "lyrics": "lyrics",
    "sound": "sound analysis",
    "aside": "files put in quarantine",
    "together": "files put together",
    "changes": "changes",
}
_UNITS = {
    "scan": "folder",
    "match": "folder",
    "pick": "folder",
    "artists": "artist",
    "artist-files": "artist",
    "models": "file",
    "delete-copies": "folder",
}


def unit_of(kind: str) -> str:
    """What one unit of a kind of job is about: an album, a folder, an artist, a file."""
    return {"report": "report"}.get(kind) or _UNITS.get(kind, "album")


def ordered(what: Iterable[str]) -> list[str]:
    """What a job writes, each once, in the order its name says them."""
    named = set(what)
    return [w for w in WRITES if w in named] or ["changes"]


def _count(n: int, one: str) -> str:
    return f"{n:,} {one if n == 1 else one + 's'}"


def _listed(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def written(what: Iterable[str]) -> str:
    """What was found or written, as words: "sound analysis and lyrics"."""
    return _listed([WRITES[w] for w in ordered(what)])


# Library's actions, which find and write in one go (decision 0107).
_ACTS = {
    "covers": "Look up covers for",
    "clean": "Clean up",
    "rename": "Rename",
    "names": "Write one name for an artist in",
    "lyrics": "Look up lyrics for",
    "sound": "Analyse the sound of",
    "tags": "Look up release tags for",
}


def _rows(params: Mapping[str, Any]) -> str:
    """What of mixed folders a job writes (decision 0129): albums, single songs."""
    each = (int(params.get("rows") or 0), "album"), (int(params.get("songs") or 0), "single song")
    said = [_count(n, one) for n, one in each if n]
    kept = params.get("kept") or []
    if kept:
        # A folder kept together is one collection, whatever its songs.
        said.append(f"{_count(len(kept), 'collection')} of {_count(sum(kept), 'song')}")
    return _listed(said or ["songs"])


def _apply(params: Mapping[str, Any], total: int) -> tuple[str, str]:
    albums = _count(total, "album")
    if params.get("find") == "sort":
        if params.get("copies") or params.get("moves"):
            act = "Copy" if params.get("copies") else "Move"
            return act, f"{_rows(params)} into the library"
        return "Write tags to", _rows(params)
    if params.get("refresh") and params.get("find") in _ACTS:
        return f"Refresh {WRITES[str(params['find'])]} of", albums
    if params.get("find") in _ACTS:
        return _ACTS[str(params["find"])], albums
    if params.get("cover_only"):
        return "Write a cover to", albums
    if params.get("quarantine"):
        return "Put files in quarantine from", _count(total, "folder")
    what = ordered(params.get("what") or [])
    into = f"{albums} into the library"
    if params.get("place"):
        # Those a library's music comes from (decision 0092), with what else waited for them.
        return "Copy" if params["place"] == "copy" else "Move", into
    if params.get("moves") and "rename" in what:
        return "Move", into
    if what == ["identify"] and (params.get("moves") or params.get("copies")):
        # A watched folder's albums: tagged, named and moved into the library it is watched
        # for; or those of the folder its music comes from, moved or copied.
        return "Tag and move" if params.get("moves") else "Tag and copy", into
    if what == ["sort"]:
        return "Sort out", _count(total, "mixed folder")
    if what == ["edit"]:
        return "Edit", albums
    if what == ["rename"]:
        return "Rename", albums
    if what == ["clean"]:
        return "Clean up", albums
    if what == ["together"]:
        return "Put together files from", _count(total, "folder")
    return f"Write {written(what)} to", albums


def _undo(params: Mapping[str, Any], total: int) -> tuple[str, str]:
    # One album of a job's several, or the albums the job wrote (not its folders), where its
    # results say so.
    one = bool(params.get("album"))
    albums = _count(1 if one else int(params.get("groups") or total), "album")
    if params.get("cover_only"):
        return "Undo the cover of", albums
    if params.get("quarantine"):
        return "Take files out of quarantine for", _count(total, "folder")
    what = ordered(params.get("what") or [])
    if "move" in what or "copy" in what:
        copies = "Remove the copy of" if one else "Remove the copies of"
        return "Undo the move of" if "move" in what else copies, albums
    if what == ["sort"]:
        return "Put back songs of", albums if one or params.get("groups") else _count(
            total, "folder"
        )
    return f"Undo {written(params.get('what') or [])} in", albums


def _edit(params: Mapping[str, Any], total: int) -> tuple[str, str]:
    albums = _count(total, "album")
    if params.get("place"):
        # Each album's place in the library worked out first; the write that follows says Move.
        return f"Get ready to {params['place']}", f"{albums} into the library"
    if params.get("rename"):
        return "Work out new names for", albums
    if params.get("clean"):
        return "Find old tags in", albums
    if params.get("find_cover"):
        return "Look up covers for", albums
    return "Edit", albums


def _topics(topics: Iterable[str] | None) -> str:
    """What of artists a refresh is of: "pictures and biographies"."""
    of = {"picture", "bio"} if topics is None else set(topics)
    if "picture" in of:
        of.discard("background")
    words = {"picture": "pictures", "background": "backgrounds", "bio": "biographies"}
    return _listed([word for topic, word in words.items() if topic in of] or ["pictures"])


def named(kind: str, params: Mapping[str, Any], total: int) -> dict[str, str]:
    """A job's name: its act, and on what and how many, which the screens set apart."""
    n = _count(total, _UNITS.get(kind, "album"))
    if kind == "apply":
        act, what = _apply(params, total)
    elif kind == "undo":
        act, what = _undo(params, total)
    elif kind == "edit":
        act, what = _edit(params, total)
    elif kind == "scan":
        # A check reads only new and changed folders: none, it still looks at every one.
        act, what = "Load" if params.get("load") else "Check", n if total else "the library"
    elif kind == "report":
        act, what = "Write", "the health report"
    elif kind == "match":
        # Matched again with its tracks from other albums' folders (decision 0078).
        act, what = "Identify again" if params.get("extras") else "Identify", n
    elif kind == "pick":
        act, what = "Look up the release picked for", n
    elif kind == "health":
        act, what = "Health check of", n
    elif kind == "sound":
        # Kept by a run that ended while their albums were busy, and not analysed again.
        act = "Propose the sound analysis of" if params.get("held") else "Analyse the sound of"
        what = n
    elif kind == "lyrics":
        act, what = "Look up lyrics again for" if params.get("held") else "Look up lyrics for", n
    elif kind == "delete-copies":
        act, what = "Delete", f"{n} from disk"
    elif kind == "models":
        act, what = "Download", "the mood and style models"
    elif kind == "release-tags":
        act, what = "Look up release tags for", n
    elif kind == "artists":
        act, what = "Look up pictures and biographies for", n
        if params.get("refresh"):
            act = f"Refresh {_topics(params['refresh'].get('topics'))} of"
    elif kind == "artist-files" and params.get("action") == "undo":
        # What a refresh brought.
        act, what = f"Undo {_topics(params.get('topics'))} of", n
    elif kind == "artist-files":
        back = params.get("action") == "remove"
        act = "Put back" if back else "Write pictures and biographies for"
        what = f"the files of {n}" if back else n
    elif kind == "album-artist":
        back = params.get("action") == "remove"
        act = "Put back" if back else "Write artist pictures to"
        what = f"the artist pictures of {n}" if back else n
    else:
        act, what = "Work on", n
    return {"act": act, "what": what}


def said(name: Mapping[str, str]) -> str:
    """A name inside a sentence, as the log has it: "write lyrics to 3 albums"."""
    text = f"{name['act']} {name['what']}"
    return text[0].lower() + text[1:]


# The words an act ends in when what it is done to follows.
_JOINS = (" to", " of", " for", " in", " from")


def brief(name: Mapping[str, str]) -> str:
    """A name's act alone, for an entry about one of its albums: "write lyrics"."""
    act = name["act"]
    for join in _JOINS:
        act = act.removesuffix(join)
    if act in ("Write", "Download", "Put back"):
        return said({"act": act, "what": name["what"].split(" of ")[0]})
    return act[0].lower() + act[1:]


_ONE = re.compile(r"\b1 (?:album|artist)\b")


def of_one(name: Mapping[str, str], title: str) -> dict[str, str]:
    """A name where the job is of one album or artist, with it named by its title in place of
    its count: "Move Corner Shop into the library". Any other count stays as it is."""
    return {"act": name["act"], "what": _ONE.sub(lambda _: title, name["what"], count=1)}
