# SPDX-License-Identifier: GPL-3.0-or-later
"""Editing albums by hand (Phase 12, decision 0040).

An edit is worked out in the library's second worker, from what each file holds now,
the way a pick is: the album's changes are the edited values against the file's own,
on top of what already waits in the preview for it. Files are renamed by the library's
names only when the edit changes what those are made from. The album then waits in the
preview as `edited`, and apply writes it like a match's changes, with undo records.
A cover chosen from the folders or uploaded is embedded and saved as cover.jpg there.

What was edited by hand stays edited (Claude's call in 0040): once applied, a later match
of the album leaves those fields as they are (proposals.keep_hand).

Look up's "File and folder names" is an edit that changes no field and renames every file
by the library's names (George's rc.8 findings, decision 0055): an album whose tags would
leave a whole folder or file name empty is left as it is, never filed under Unknown.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

from aiohttp import web
from mediafile import FileTypeError, ImageType, MediaFile, UnreadableFileError

from . import beside, covering, fresh, mend, naming, several
from .applying import dimensions, dimensions_in, numbered
from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .folders import COVER_IMAGES, LARGEST
from .jobs import SCHEDULER_KEY, Hooks
from .library import SERVICE_KEY, Libraries, resolve
from .listing import AUDIO, cover_file, left_out
from .lrc import is_synced
from .matching import (
    DATE_PARTS,
    FIELDS,
    MUSICBRAINZ,
    NAMING,
    dates_of,
    given,
)
from .media import tagged
from .one_go import HELD_BY, OneGo
from .one_go import start as start_action
from .outside import USER_AGENT
from .proposals import (
    IN_PREVIEW,
    MATCH_KEY,
    TEMPLATE,
    MatchService,
    Proposals,
    as_it_waits,
    stands,
)
from .slots import SlotClient
from .spelling import apart, respelt
from .standing import used_before
from .tags import (
    EDIT_ALBUM,
    EDIT_TRACK,
    FLAGS,
    KEEP_OLD,
    LONG,
    LONGEST,
    LONGEST_TEXT,
    NUMBERS,
    old_tags,
)

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
# What the services covers come from are called where one is named by itself.
SOURCES = {"caa": "Cover Art Archive", "fanart": "fanart.tv", "theaudiodb": "TheAudioDB"}
# What can be edited: for the whole album, and for each track (every tag since Phase 14,
# but for what decision 0042 keeps read-only; tags.py).
ALBUM = EDIT_ALBUM
TRACK = EDIT_TRACK
# An uploaded cover's name: its checksum and kind, so the same image is kept once.
_UPLOAD = re.compile(r"^[0-9a-f]{64}\.(jpg|png)$")
# The artist fields' lists of separate names, given the one name written by hand.
_LISTS = {"artist": "artists", "albumartist": "albumartists"}


def _none(value: Any) -> Any:
    """beets and mediafile read a missing number as 0 and a missing text as "": both none."""
    return None if value in (None, "", 0, []) else value


def _same(a: Any, b: Any) -> bool:
    def norm(value: Any) -> Any:
        value = _none(value)
        if isinstance(value, list | tuple):
            return [str(v) for v in value]
        return None if value is None else str(value)

    return bool(norm(a) == norm(b))


def _now(path: Path, media: MediaFile, field: str) -> Any:
    """A field as apply's check reads it (applying._check): the artist fields' several
    values as a list when there are several, else the one value."""
    if field in several.ALL:
        values = several.read(path).get(field) or []
        if len(values) > 1:
            return values
        if field in several.LISTED:
            # A mood in TXXX:MOOD (ID3v2.3) is one mediafile doesn't read.
            return values[0] if values else None
    return _none(tagged(media, field))


def _audio(here: Path, skip: Sequence[str] = ()) -> list[str]:
    return [
        name
        for name in sorted(os.listdir(here))
        if not left_out(name)
        and name not in skip
        and Path(name).suffix.lower() in AUDIO
        and (here / name).is_file()
        # A link to another album's file isn't in the index either (listing.py).
        and not (here / name).is_symlink()
    ]


def tracks_of(here: Path, params: Mapping[str, Any]) -> list[str]:
    """An album's audio files, but those left as they are; one of disc folders (decision
    0076) has each disc's, named from its own folder (CD1/01 Star.flac), as matching and
    applying name them. For whatever works on an album: lyrics and the sound analysis didn't
    look into disc folders (rc.29 findings)."""
    skip = params.get("skip") or ()
    names = _audio(here, skip)
    for piece in params.get("pieces") or []:
        if (here / piece).is_dir():
            named = [f"{piece}/{name}" for name in _audio(here / piece)]
            names += [name for name in named if name not in skip]
    return names


def edit_album(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """An edit unit: one album's changes, worked out from its files and the edit."""
    if "root" not in params:
        # Its library is gone, or it was never known: prepare had nothing to say of it.
        return {"state": "refused", "reason": "The album isn’t there any more."}
    here = Path(params["root"]) / subject
    album: dict[str, Any] = dict(params.get("album") or {})
    tracks: dict[str, dict[str, Any]] = dict(params.get("tracks") or {})
    base = {c["file"]: c for c in params.get("base") or []}
    root = Path(params["root"])
    names = tracks_of(here, params)
    gone = sorted(set(tracks) - set(names))
    if gone:
        return {"state": "refused", "reason": f"{gone[0]} is gone since the album was opened."}
    # Rename does what Use left (decision 0079): files that fit no track stay where they are
    # (0072), and with a folder holding two albums, those that fit neither (0077); the
    # album's tracks in other albums' folders come to it (0078), unless named like its own.
    where: dict[str, str] = {}
    left: set[str] = set()
    if params.get("rename"):
        left = set(params.get("left") or [])
        parts = params.get("parts") or []
        if parts:
            parted = {f for part in parts for f in part}
            left |= {n for n in names if n not in parted}
        names = [n for n in names if n not in left]
        for stray in params.get("strays") or []:
            folder, name = str(stray["folder"]), str(stray["file"])
            if name not in names and (root / folder / name).is_file():
                names.append(name)
                where[name] = folder
    template = str(params.get("template") or TEMPLATE)
    # Names follow the library's when Rename asks for them, or a rename already waits for
    # the album; an edit alone never renames (decision 0079: Rename is Library's action).
    # Then every file is renamed, so the album stays in one folder. An edit written at once
    # (keep_names) leaves every name as it is, the waiting rename's too.
    asked = bool(params.get("rename"))
    waiting_rename = any(c.get("path") for c in base.values())
    rename = asked or (waiting_rename and not params.get("keep_names"))
    # Tags other programs left, ticked to be cleared (decision 0056), with those cleared
    # by what already waits for the album.
    clean = [str(n) for n in params.get("clean") or []]
    respell = params.get("respell")
    drops: dict[str, list[str]] = {}
    read: list[tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]]] = []
    # What else their names go by: which edition each is of, its format, and how it sounds.
    kinds: dict[str, tuple[dict[str, Any], str, dict[str, Any]]] = {}
    silent = set(params.get("silent") or ())
    for name in names:
        path = root / where[name] / name if name in where else here / name
        try:
            media = MediaFile(str(path))
        except (FileTypeError, UnreadableFileError, OSError) as error:
            if not params.get("typed"):
                # Only in Edit, which shows each file, does a damaged one stop the album. One
                # moved or copied into the library goes without it, as the sheet said (0099);
                # and an action does what it can for the others: a damaged file kept its whole
                # album from ever getting a cover or lyrics (rc.29 findings). A disk that
                # gives nothing stops it.
                given(path)
                continue
            return {
                "state": "refused",
                "reason": f"{name} can’t be read ({type(error).__name__}), so the album "
                "can’t be edited. In Edit you can say to leave the file as it is.",
            }
        edition = {"albumdisambig": media.albumdisambig}
        kinds[name] = (edition, str(media.format or ""), _sounds(media, name in silent))
        there = set(old_tags(media)) if clean else set()
        waiting = list(base.get(name, {}).get("drop") or [])
        drops[name] = waiting + [n for n in clean if n in there and n not in waiting]
        mine = {**album, **tracks.get(name, {})}
        proposed = {t["field"]: t["to"] for t in base.get(name, {}).get("tags", [])}
        fields = list(dict.fromkeys([*FIELDS, *DATE_PARTS, "genre", *NAMING, *proposed, *mine]))
        now = {f: _now(path, media, f) for f in fields}
        after = {**now, **proposed, **mine}
        if respell:
            # One artist's other names written as one (spelling.py), wherever they are: not in
            # the text of another, where the file lists its artists and this one isn't there.
            mine_of = {*respell["from"], respell["to"]}
            for single, listed in _LISTS.items():
                own, names = str(after.get(single) or ""), after.get(listed) or []
                if own in mine_of and len(names) == 1 and apart(own, names[0]):
                    # The one artist it lists, in a spelling no album artist has.
                    after[listed] = names = [own]
                if own in mine_of or not names or not mine_of.isdisjoint(names):
                    for f in (single, listed):
                        after[f] = respelt(after.get(f), respell["from"], respell["to"])
        # A name written by hand replaces the list of separate names, where the file has one.
        for single, listed in _LISTS.items():
            if single in mine and _none(after.get(listed)):
                after[listed] = [mine[single]] if mine[single] else None
        # A month or day is kept in the file as part of a date, which needs its year.
        for year, parts in (
            ("year", ("month", "day")),
            ("original_year", ("original_month", "original_day")),
        ):
            if _none(after.get(year)) is None and any(_none(after.get(f)) for f in parts):
                what = "release date" if year == "year" else "first release date"
                return {"state": "refused", "reason": f"A {what} needs its year as well."}
        read.append((name, mine, now, after))
    if names and not read:
        return {"state": "refused", "reason": naming.UNREAD}
    files = [
        naming.File(name, {**kinds[name][0], **after}, folder=where.get(name, subject), ending="")
        for name, _, _, after in read
    ]
    named = {f.name: f for f in files}
    split: Sequence[Sequence[str]] = []
    if rename:
        for file in files:
            file.ending = _ending(root, file.old)
            _, file.kind, file.sound = kinds[file.name]
        placed = asked and not params.get("place")
        wanted = params.get("wanted") or ()
        beside_it = _beside(root, subject, template, wanted) if placed else None
        parts = params.get("parts") or []
        # Going into the library by the releases its files name: a folder of several albums
        # goes as several, and each of them into one folder. It had no way out of Identify.
        goes = bool(params.get("place"))
        parts = parts or (naming.by_release(files) if goes else [])
        why, split = naming.place(files, template, parts, beside_it, asked, together=goes)
        if why:
            return {"state": "refused", "reason": why, "code": "names"}
    else:
        naming.make(files)
    changes = []
    for name, mine, now, after in read:
        tags = [
            {"field": f, "from": now[f], "to": _none(after[f])}
            for f in now
            if not _same(now[f], after[f])
        ]
        old, new = named[name].old, named[name].to if rename else named[name].old
        change: dict[str, Any] = {
            "file": name,
            "tags": tags,
            "path": {"from": old, "to": new} if new != old else None,
            "names": named[name].made,
        }
        # A track in another album's folder comes from there (decision 0078).
        if name in where:
            change["folder"] = where[name]
        # A date that changes, whole, for the preview (decision 0067).
        dates = dates_of(now, {f: _none(after[f]) for f in now}, {t["field"] for t in tags})
        if dates:
            change["dates"] = dates
        # A match's artist credits reshape the artist tags when the players change; a name
        # written by hand isn't reshaped.
        credit = base.get(name, {}).get("credit")
        if credit is not None and not any(f in mine for f in _LISTS):
            change["credit"] = credit
        # Lyrics files waiting to be made beside the track (Phase 17) stay with it; lyrics
        # typed by hand take their place, as a .lrc when synced, else a .txt, made only
        # where no such file is there already (decision 0056).
        if base.get(name, {}).get("sidecars"):
            change["sidecars"] = base[name]["sidecars"]
        if params.get("typed") and mine.get("lyrics"):
            text = str(mine["lyrics"])
            ext = ".lrc" if is_synced(text) else ".txt"
            change["sidecars"] = [{"ext": ext, "text": text.rstrip("\n") + "\n"}]
        if drops.get(name):
            change["drop"] = drops[name]
        changes.append(change)
    if not params.get("find_cover"):
        return {
            "state": "edited",
            "changes": changes,
            "left": len(left) if asked else 0,
            "split": [list(part) for part in split] if asked else [],
        }
    # Covers, in Library (decision 0079): the album's front cover from the first of the
    # user's sources that has one, by the release its files name; in a folder with several
    # albums, one for each.
    wanted = params.get("cover_for") or []
    again = fresh.asked(params)
    if not wanted:
        return {
            "state": "refused",
            "reason": "Its files name no MusicBrainz release, which covers are found by.",
            "code": "none",
            **({"fresh": fresh.came(same={"cover": 1})} if again else {}),
        }
    return _covers(here, params, slots, changes, again)


# What Covers says of an album that has a cover which no source has a better one than.
HAS_ONE = "It has a cover already."


def _each_ones(found: Sequence[tuple[Mapping[str, Any], Any]], of: int = 0) -> list[dict[str, Any]]:
    """The covers found for a folder with several albums, each with that album's files; of:
    how many albums were looked for."""
    return [
        {"release": album["release"], "files": album["files"], "cover": cover, "of": of}
        for album, cover in found
    ]


def _cover_there(here: Path, pieces: Sequence[str], files: Sequence[str], whole: bool) -> Any:
    """The cover an album has: of its cover file and those in its files, the largest, as writing
    another replaces them all; None without one. Only a front cover or an untyped picture is
    one: a back cover is none. whole: whether the folder is that album's alone, and so its
    cover file."""
    each: dict[bytes, None] = {}
    for folder in (here, *(here / p for p in pieces)) if whole else ():
        if name := cover_file(os.listdir(folder)):
            each[(folder / name).read_bytes()] = None
    for name in files:
        images = MediaFile(str(here / name)).images or []
        front = [i for i in images if i.type == ImageType.front]
        front = front or [i for i in images if i.type in (None, ImageType.other)]
        for image in front:
            each[image.data] = None
    return max(each, key=fresh.pixels, default=None)


def _covers(
    here: Path,
    params: Mapping[str, Any],
    slots: SlotClient,
    changes: list[dict[str, Any]],
    again: fresh.Asked | None,
) -> dict[str, Any]:
    """The covers asked for, in Library (decision 0079) or looked up again for albums that may
    have one (decision 0131): what the first of the sources has is looked at, kept, and written
    where it takes the place of the one there (always, in Library). One chosen by hand stays
    (params["by_hand"]) unless mine. Each source is asked through the limiter, naming the
    curator, before anything is."""
    covering.prepare(slots, params["user_agent"])
    names = [str(c["file"]) for c in changes]
    wanted = list(params["cover_for"])
    found: list[tuple[Mapping[str, Any], dict[str, str]]] = []
    rows: list[dict[str, str]] = []
    shown: list[str | None] = []
    source = ""
    missing = covering.Choice()
    owns = holds = 0
    for album in wanted:
        # What it has is looked at in Library too, which never makes a cover worse.
        its = album.get("files")
        there = _cover_there(here, params.get("pieces") or [], its or names, whole=not its)
        owns += there is not None
        if there is not None and params.get("by_hand") and not again:
            # One chosen by hand stays.
            holds += 1
            continue
        choice = covering.choose_cover(album, params, there)
        if choice.cover is None or choice.data is None:
            missing.unused += choice.unused
            missing.same = missing.same or choice.same
            missing.larger = missing.larger or choice.larger
            missing.away += choice.away
            holds += there is not None and choice.holds()
            continue
        covering.stage(choice, params.get("staged_in"))
        found.append((album, choice.cover))
        if again:
            rows.append(fresh.row("Cover", fresh.said_of(there), fresh.said_of(choice.data)))
            source = source or SOURCES[choice.cover["source"]]
            folder = params.get("fresh_pictures")
            if folder and not shown:
                shown = [
                    fresh.small(folder, there) if there else None,
                    fresh.small(folder, choice.data),
                ]
    out: dict[str, Any] = {}
    if not found:
        kind = missing.outcome()
        why = missing.why()
        # Every album has a cover, and it stays: none the sources have is better.
        has = bool(wanted) and owns == len(wanted)
        if not again and has and kind != "away" and holds == len(wanted):
            kind, why = "same", HAS_ONE
        out = {
            "state": "refused",
            "reason": why,
            "code": "service" if kind == "away" else "none",
            "says": {
                "state": kind,
                "why": why,
                "away": [a._asdict() for a in missing.away],
                **({"has": True} if has else {}),
            },
        }
        if again and kind != "away":
            # The album's own cover is larger than what the sources have: it stays, and says so.
            larger = {"cover": 1} if kind == "same" and missing.larger else {}
            same = {"cover": 1} if kind == "same" and not larger else {}
            out["fresh"] = fresh.came(same=same, larger=larger)
        return out
    partly = ""
    if len(found) < len(wanted):
        partly = f"Found for {len(found)} of the {len(wanted)} albums in it."
    if again:
        before, after = shown or (None, None)
        entry = fresh.entry("cover", rows, source=source, before=before, after=after, note=partly)
        if params.get("by_hand") and not again.mine:
            # Kept, and said so alone: not also as found and not used.
            why = "You chose its cover yourself, so it stays."
            return {
                "state": "refused",
                "reason": why,
                "code": "none",
                "says": {"state": "kept", "why": why, "away": [], "has": True},
                "fresh": fresh.came(kept=[entry]),
            }
        out = {"fresh": fresh.came([entry])}
    out = {"state": "edited", "changes": changes, **out}
    if not wanted[0].get("files"):
        return {**out, "cover_found": found[0][1]}
    return {**out, "covers_found": _each_ones(found, len(wanted))}


def _ending(root: Path, file: str) -> str:
    """The ending a file's new name gets: its own, or that of the sort of file it is."""
    return mend.ending(root / file)


def _sounds(media: MediaFile, silent: bool) -> dict[str, Any]:
    """How a file sounds, by which one of two copies is the better (twice.Track)."""
    return {
        "format": str(media.type or "").upper(),
        "rate": int(media.samplerate or 0),
        "depth": int(media.bitdepth or 0),
        "kbps": round(int(media.bitrate or 0) / 1000),
        "silent": silent,
    }


def _beside(root: Path, subject: str, template: str, wanted: Sequence[str]) -> naming.Beside:
    """Rename never puts an album into a folder that holds another's music (decision 0108):
    it gets a folder beside that one, or stays in the one it has there already."""

    def says(f: naming.File) -> dict[str, str]:
        return beside.said_by(f.tags, f.kind, PurePosixPath(f.old).parent.name)

    def folder(
        files: Sequence[naming.File], top: str, given: Mapping[str, Sequence[naming.File]]
    ) -> str:
        mine = [root / f.old for f in files]
        others = {at: says(its[0]) for at, its in given.items()}

        def ours() -> list[dict[str, str]]:
            return [says(f) for f in files]

        return beside.on_the_disk(root, top, subject, mine, ours, others, asks, wanted)

    def asks(paths: Sequence[Path]) -> str:
        """The folder that the names of an album in the folder above ask for."""
        theirs = []
        for path in paths:
            with contextlib.suppress(FileTypeError, UnreadableFileError, OSError):
                media = MediaFile(str(path))
                tags = {f: _now(path, media, f) for f in (*NAMING, "albumartists")}
                theirs.append(naming.File(path.name, tags, ""))
        return naming.folder_of(theirs, template)

    return folder


def _fields(params: Mapping[str, Any]) -> list[str]:
    edited = set(params.get("album") or {})
    for track in (params.get("tracks") or {}).values():
        edited |= set(track)
    return sorted(edited)


def left_by_use(
    used: Mapping[str, Any], candidates: Sequence[Mapping[str, Any]]
) -> dict[str, Any] | None:
    """What Use leaves for Rename (decision 0079), from the release it wrote: the album's
    tracks in other albums' folders (0078), a folder holding two albums' files of each
    (0077), and the files on no track of its release, which stay (0072). None where a rename
    has nothing but names to do. Kept with the album (for_rename) until a Rename has used it,
    whatever is written in between, or it is identified again."""
    strays = [
        {"folder": c["folder"], "file": c["file"]}
        for c in used.get("changes") or []
        if "folder" in c
    ]
    parts = [
        {"release": part["release"], "files": list(part.get("files") or [])}
        for part in used.get("parts") or []
    ]
    release: Mapping[str, Any] = next(
        (c for c in candidates if c.get("release") == used.get("release")), {}
    )
    left = [] if parts else list(release.get("extra_files") or [])
    found = {"release": used.get("release"), "strays": strays, "parts": parts, "left": left}
    return found if strays or parts or left else None


def _for_rename(
    service: MatchService, found: Mapping[str, Any], before: Mapping[str, Any]
) -> dict[str, Any]:
    """What Use left for Rename, as far as the files are still there: a track that lies in
    another album's folder only while its file names no other release than Use wrote."""
    detail = found.get("detail") or {}
    used = (before.get("chosen") if before.get("state") == "applied" else None) or {}
    kept = detail.get("for_rename")
    if kept is None:
        # Used before it was kept: the release written last says it, or what one write since
        # keeps of the album from before.
        if not detail.get("tags_only"):
            named = any(c.get("path") for c in used.get("changes") or [])
            used = {} if named else used_before(detail)
        kept = left_by_use(used, found.get("candidates") or []) if used else None
    if not kept:
        return {"strays": [], "parts": [], "left": []}
    library, folder = int(found["library"]), str(found["folder"])

    def files(of: str) -> dict[str, Any]:
        album = service.libraries.album(library, of) or {}
        return {f["name"]: f.get("tags") or {} for f in album.get("files") or []}

    names = set(files(folder))
    strays = [
        s
        for s in kept["strays"]
        if (tags := files(s["folder"]).get(s["file"])) is not None
        and tags.get("mb_albumid") in (None, "", kept.get("release"))
    ]
    parts = [{**p, "files": [f for f in p["files"] if f in names]} for p in kept["parts"]]
    parts = [p for p in parts if p["files"]]
    left = [f for f in kept["left"] if f in names]
    if len(parts) == 1:  # the other album's files are gone from it
        left, parts = sorted(names - set(parts[0]["files"])), []
    return {"strays": strays, "parts": parts, "left": left}


def _most(files: Sequence[Mapping[str, Any]], tag: str) -> str | None:
    """What most of an album's files say in a tag that holds a MusicBrainz ID."""
    found = Counter(
        str(v)
        for f in files
        if not f.get("error") and (v := (f.get("tags") or {}).get(tag)) and _UUID.match(str(v))
    )
    return found.most_common(1)[0][0] if found else None


def release_and_group(
    waiting: Mapping[str, Any] | None, files: Sequence[Mapping[str, Any]]
) -> tuple[str | None, str | None]:
    """The release and release group covers are looked for by: the ones waiting in the
    preview for the album (waiting: its proposal), which applying writes, else the ones its
    files carry. An album matched but not yet applied has no IDs in its files (George's rc.13
    findings). Find a cover and Refresh look by the same."""
    chosen = (waiting or {}).get("chosen") or {}
    release = str(chosen.get("release") or "")
    in_files, files_group = _most(files, "mb_albumid"), _most(files, "mb_releasegroupid")
    if not _UUID.match(release):
        return in_files, files_group
    group = next(
        (
            str(c.get("release_group") or "")
            for c in (waiting or {}).get("candidates") or []
            if str(c.get("release")) == release
        ),
        "",
    )
    if not _UUID.match(group):
        group = (files_group or "") if in_files == release else ""
    return release, group or None


def _cover_search(
    service: MatchService,
    library: dict[str, Any],
    folder: str,
    template: str,
    rest: Mapping[str, Any],
    every: bool = False,
    waiting: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """What Covers looks a cover up by (decision 0079): the MusicBrainz release and release
    group the album's files name, and the user's sources in order, with their keys. In a folder
    with several albums that Rename takes apart, those of each that has no picture yet, or of
    all (every: also where some have none), with its files. An album alone is looked for by
    what Find a cover looks for it by (waiting: what the preview has for it)."""
    album = service.libraries.album(library["id"], folder) or {}
    named = [f for f in album.get("files") or [] if (f.get("tags") or {}).get("mb_albumid")]
    each = naming.parted(named, template, rest)
    some = len(each) > 1 and not every
    lacking = [files for files in each if some and not any(f["images"] for f in files)]
    wanted = [
        {
            "source": MUSICBRAINZ,
            "release": _most(files, "mb_albumid") or files[0]["tags"]["mb_albumid"],
            "release_group": _most(files, "mb_releasegroupid"),
            **({"files": [f["name"] for f in files]} if len(each) > 1 else {}),
        }
        for files in lacking or each
    ]
    if len(each) <= 1 or (waiting and not named):
        release, group = release_and_group(waiting, album.get("files") or [])
        if release:
            wanted = [{"source": MUSICBRAINZ, "release": release, "release_group": group}]
    return {"cover_for": wanted, "user_agent": USER_AGENT, **service.cover_sources(library["id"])}


def _again(
    service: MatchService, library: int, folder: str, store: fresh.Store | None
) -> dict[str, Any]:
    """What a refresh of covers needs more than Covers does."""
    return {
        "by_hand": service.picked(library, folder),
        "user_agent": USER_AGENT,
        "musicbrainz": service.server(),
        "sources": [s for s in service.plugins.running("metadata_source") if not s["builtin"]],
        **({"fresh_pictures": str(store.pictures)} if store is not None else {}),
    }


def edit_hooks(service: MatchService, one: OneGo, store: fresh.Store | None = None) -> Hooks:
    def prepare(job: dict[str, Any], folder: str) -> dict[str, Any]:
        library = service.libraries.found(job["params"]["library"])
        if job["params"].get("find") and library is not None:
            one.taken(job, folder)
        found = service.proposals.find(job["params"]["library"], folder)
        if library is None or found is None:
            return dict(job["params"])
        before = found["detail"].get("pre_edit") or {}
        waiting = before.get("chosen") if before.get("state") in IN_PREVIEW else None
        landing = service.libraries.landing(library)
        pieces = service.pieces(library["id"], folder)
        template = landing.get("template") or TEMPLATE
        own = [folder, *(f"{folder}/{p}" for p in pieces)]
        again = job["params"].get("find_cover") and fresh.asked(job["params"]) is not None
        return {
            **job["params"],
            "skip": sorted(service.left(library["id"], folder)),
            # Its disc folders, by their names inside the album's folder (decision 0076).
            "pieces": pieces,
            "root": library["folder"],
            "template": template,
            # The edit goes on top of what already waits in the preview for the album.
            "base": waiting["changes"] if waiting else None,
            **(
                _cover_search(
                    service,
                    library,
                    folder,
                    template,
                    _for_rename(service, found, before),
                    every=again,
                    waiting={"chosen": before.get("chosen"), "candidates": found["candidates"]}
                    if before.get("chosen")
                    else None,
                )
                if job["params"].get("find_cover")
                else {}
            ),
            # Where a cover looked at is kept until it is written.
            **(
                {"staged_in": str(store.pictures.parent / covering.STAGED)}
                if store is not None and job["params"].get("find_cover")
                else {}
            ),
            **(_again(service, library["id"], folder, store) if again else {}),
            # A cover chosen by hand stays, whichever way covers are looked for.
            **(
                {"by_hand": service.picked(library["id"], folder)}
                if job["params"].get("find_cover") and not again
                else {}
            ),
            **(_rest(found, before) if job["params"].get("rename") else {}),
            # The names beside which it stands that another album is to have.
            "wanted": naming.wanted(service.libraries, library["id"], folder, own)
            if job["params"].get("rename")
            else [],
        }

    def _rest(found: dict[str, Any], before: Mapping[str, Any]) -> dict[str, Any]:
        rest = _for_rename(service, found, before)
        library, folder = int(found["library"]), str(found["folder"])
        silent = service.silent(library, folder) if rest["parts"] else []
        return {**rest, "parts": [p["files"] for p in rest["parts"]], "silent": silent}

    def known(job: dict[str, Any], folder: str) -> dict[str, Any] | None:
        """The old tags to clear in an album, as its last check read them: its files needn't
        be read for that before they are written, which looks at each again (0110). None
        where the check kept less, or something else waits for the album."""
        params = job["params"]
        if params.get("find") != "clean":
            return None
        library = service.libraries.found(params["library"])
        if library is None:
            return None
        one.taken(job, folder)
        found = service.proposals.find(library["id"], folder)
        before = ((found or {}).get("detail") or {}).get("pre_edit") or {}
        album = service.libraries.album(library["id"], folder)
        if before.get("state") in IN_PREVIEW or not album:
            return None
        skip = service.left(library["id"], folder)
        files = [f for f in album["files"] if not f.get("error") and f["name"] not in skip]
        if not files or any("old" not in (f.get("extra") or {}) for f in files):
            return None
        changes = []
        for f in files:
            there = set(f["extra"]["old"])
            drop = [n for n in params["clean"] if n in there]
            changes.append(
                {"file": f["name"], "tags": [], "path": None} | ({"drop": drop} if drop else {})
            )
        return {"state": "edited", "changes": changes, "left": 0, "split": []}

    def record(job: dict[str, Any], folder: str, outcome: str, detail: Any) -> Any:
        params = job["params"]
        library = params["library"]
        detail = fresh.taken_out(store, job, folder, detail)
        found = service.proposals.find(library, folder)
        if found is None:
            return detail
        before = found["detail"].get("pre_edit") or {}
        waiting = before.get("chosen") if before.get("state") in IN_PREVIEW else None
        changes = detail.get("changes", []) if outcome == "done" else []
        cover = params.get("cover")
        # New names asked for, and every file already has its own: what waited for the
        # album waits as it did, rather than as an edit.
        if (
            params.get("rename")
            and outcome == "done"
            and detail.get("state") == "edited"
            and not any(c["path"] for c in changes)
            and not (params.get("album") or params.get("tracks") or cover or params.get("place"))
        ):
            why = "Its names already follow the library's."
            restore(service.proposals, found, why)
            stays_named(service.proposals, service.libraries, library, folder)
            return {"state": "already named", "reason": why}
        # Old tags asked to be cleared, and none of them is in the album's files.
        if (
            params.get("clean")
            and outcome == "done"
            and detail.get("state") == "edited"
            and not any(c.get("drop") for c in changes)
            and not (params.get("album") or params.get("tracks") or cover or params.get("rename"))
        ):
            why = "None of the tags ticked is in its files."
            restore(service.proposals, found, why)
            return {"state": "no old tags", "reason": why}
        found_cover = detail.get("cover_found") if outcome == "done" else None
        found_covers = detail.get("covers_found") if outcome == "done" else None
        if (
            outcome != "done"
            or detail.get("state") != "edited"
            or not (
                cover
                or found_cover
                or found_covers
                or params.get("place")
                or any(
                    c["tags"] or c["path"] or c.get("sidecars") or c.get("drop") for c in changes
                )
            )
        ):
            why = (
                str(detail)
                if outcome != "done"
                else detail.get("reason") or "Nothing changes: every field already has that value."
            )
            code = str(detail.get("code") or "") if isinstance(detail, dict) else "other"
            # Nothing new for it is nothing to tell of the album.
            quiet = code == "none" and fresh.asked(params) is not None
            restore(service.proposals, found, None if quiet else why)
            if params.get("rename") and not params.get("place") and outcome == "done":
                stays_named(service.proposals, service.libraries, library, folder, why)
            # Looked for and not there is no failure: the album has none, and says so.
            state = "nothing" if code == "none" else "not edited"
            says = detail.get("says") if isinstance(detail, dict) else None
            return {
                "state": state,
                "reason": why,
                **({"code": code} if code else {}),
                **({"says": says} if says else {}),
            }
        # A folder holding two albums, renamed (decision 0077): each goes to its own folder.
        used = before.get("chosen") if before.get("state") == "applied" else None
        split = detail.get("split") if params.get("rename") and outcome == "done" else None
        kept = _for_rename(service, found, before)["parts"] if split else []
        of = {file: part["release"] for part in kept for file in part["files"]}
        if split and not of:
            # Told apart by the releases their files name, on the way into the library.
            its = (service.libraries.album(library, folder) or {}).get("files") or []
            of = {f["name"]: (f.get("tags") or {}).get("mb_albumid") for f in its}
        parts = [
            {"release": of.get(files[0]), "files": files, "cover": None}
            for files in split or []
            if files
        ]
        given_tags = {name for name, tags in (params.get("tracks") or {}).items() if tags}
        told = sorted(given_tags | set((waiting or {}).get("told") or []))
        chosen = {
            # The release Use wrote stays the album's, which keeps it in Library (0079).
            "release": (waiting or {}).get("release") or (used or {}).get("release"),
            "changes": changes,
            **({"parts": parts} if parts else {}),
            # A cover chosen by hand replaces one the Cover Art Archive would give; one found
            # by Covers (decision 0079) replaces what waited.
            "cover": found_cover or (None if cover else (waiting or {}).get("cover")),
            "cover_path": cover or (waiting or {}).get("cover_path"),
            # In a folder with several albums, each one's own.
            **({"covers": found_covers} if found_covers else {}),
            "by_hand": sorted(set((waiting or {}).get("by_hand") or []) | set(_fields(params))),
            # Files given tags of their own, by which one on no track of the album gets its name.
            **({"told": told} if told else {}),
            # Moved or copied into the library its folder is kept for (decision 0092).
            **({"place": params["place"]} if params.get("place") else {}),
            **({"respelt": True} if params.get("respell") else {}),
            # What a sound or lyrics run found and that waited is written with it.
            **{k: True for k in ("sound", "lyrics") if (waiting or {}).get(k)},
        }
        extra = {
            **found["detail"],
            "edit_error": None,
            "seen": service.libraries.signature(library, folder),
        }
        service.proposals.keep(
            library, folder, "edited", found["candidates"], chosen, extra, job["id"]
        )
        return {
            "state": "edited",
            "files": sum(1 for c in changes if c["tags"] or c["path"] or c.get("drop")),
            "cleared": sum(1 for c in changes if c.get("drop")),
            "left": detail.get("left", 0),
        }

    return Hooks(prepare=prepare, record=record, then=one.then, known=known)


def stays_named(
    proposals: Proposals, libraries: Libraries, library: int, folder: str, why: str = ""
) -> None:
    """Rename left an album's names as they are: it has them already, or can't get others
    (why). The count of the albums it would change goes by that from here on."""
    home = libraries.found(library)
    if home is None:
        return
    template = libraries.landing(home).get("template") or TEMPLATE
    found = proposals.find(library, folder) or {}
    rest = (found.get("detail") or {}).get("for_rename") or {}
    pieces = libraries.discs(library).get(folder) or []
    left = naming.Left(naming.left_out(libraries.ignored(library), folder, pieces), rest)
    naming.as_found(libraries, library, folder, template, left, why)


def restore(proposals: Proposals, found: dict[str, Any], why: str | None) -> None:
    """The album back as it was before the edit: in the preview or review as it waited,
    or without a proposal if it had none. Why an edit failed is its job's result."""
    before = found["detail"].get("pre_edit")
    if before is None:
        proposals.forget(found["id"])
        return
    detail = {k: v for k, v in found["detail"].items() if k not in ("pre_edit", HELD_BY)}
    if "pre_edit" in before:
        # What another action found waits again, with what the album was before that.
        detail["pre_edit"] = before["pre_edit"]
    proposals.restore(
        found["id"], before["state"], before.get("chosen"), {**detail, "edit_error": why}
    )


def _text(value: Any, longest: int = LONGEST) -> tuple[bool, Any]:
    if value is None:
        return True, None
    if not isinstance(value, str) or len(value) > longest or "\x00" in value:
        return False, None
    return True, value.strip() or None


def _flag(value: Any) -> tuple[bool, Any]:
    if value is None or isinstance(value, bool):
        return True, value or None
    return False, None


def _number(value: Any, largest: int) -> tuple[bool, Any]:
    if value is None or value == "":
        return True, None
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= largest:
        return False, None
    return True, value or None


def _clean(values: Any, allowed: tuple[str, ...]) -> dict[str, Any] | None:
    """An edit's values as the files take them, or None when one isn't valid."""
    if not isinstance(values, dict) or not set(values) <= set(allowed):
        return None
    out = {}
    for field, value in values.items():
        if field in several.LISTED and (
            isinstance(value, list) or (isinstance(value, str) and ";" in value)
        ):
            # Several genres or moods, as Edit shows them: "Relaxed; Sad", or a list. Each is
            # written as a value of its own (decision 0056), as the sound analysis writes them.
            parts = value if isinstance(value, list) else value.split(";")
            cleaned = [_text(v, LONGEST) for v in parts]
            if not all(ok for ok, _ in cleaned):
                return None
            kept = list(dict.fromkeys(str(v).strip() for _, v in cleaned if v and str(v).strip()))
            out[field] = kept if len(kept) > 1 else (kept[0] if kept else None)
            continue
        if field in NUMBERS:
            ok, clean = _number(value, NUMBERS[field])
        elif field in FLAGS:
            ok, clean = _flag(value)
        else:
            ok, clean = _text(value, LONGEST_TEXT if field in LONG else LONGEST)
        if not ok:
            return None
        out[field] = clean
    return out


def _cover(request: web.Request, cover: Any) -> tuple[bool, str | None]:
    """The chosen cover as a path the apply worker reads: an image inside a mounted folder,
    or one uploaded from this device."""
    if cover is None:
        return True, None
    if not isinstance(cover, dict) or len(cover) != 1:
        return False, None
    if isinstance(cover.get("path"), str):
        found = resolve(cover["path"], request.app[SERVICE_KEY].folders)
        path = found[0] if found else None
    elif isinstance(cover.get("upload"), str) and _UPLOAD.match(cover["upload"]):
        path = request.app[UPLOADS_KEY] / cover["upload"]
    else:
        return False, None
    if path is None or path.suffix.lower() not in COVER_IMAGES or not path.is_file():
        return False, None
    with path.open("rb") as f:
        if dimensions_in(f) is None:
            return False, None
    return True, str(path)


async def edit_albums(request: web.Request) -> web.Response:
    """Edit one album, its tracks and cover; or several albums' album fields together."""
    service = request.app[MATCH_KEY]
    body = await read_json(
        request,
        {
            "folders": list,
            "album": dict,
            "tracks": dict,
            "cover": object,
            "rename": bool,
            "clean": list,
            "keep": list,
            "write": bool,
            "find_cover": bool,
            "now": bool,
        },
        optional=("tracks", "cover", "rename", "clean", "keep", "write", "find_cover", "now"),
    )
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    folders = body["folders"]
    album = _clean(body["album"], ALBUM)
    tracks: dict[str, Any] = {}
    for name, values in (body.get("tracks") or {}).items():
        cleaned = _clean(values, TRACK)
        if cleaned is None or not isinstance(name, str):
            return refuse(
                "tracks", "a track’s number, disc or tempo must be a number in range.", 422
            )
        if cleaned:
            tracks[name] = cleaned
    ok, cover = _cover(request, body.get("cover"))
    if album is None:
        return refuse(
            "album",
            "a field holds something the files can’t take: a year, track or disc must be a "
            "number, and a date a real one.",
            422,
        )
    if not ok:
        return refuse("cover", "that cover can’t be used. Choose another JPEG or PNG.", 422)
    if (
        not folders
        or not all(isinstance(f, str) for f in folders)
        or len(set(folders)) != len(folders)
    ):
        return refuse("folders", UNEXPECTED, 422)
    if len(folders) > 1 and (tracks or cover):
        # Several albums together share only their album fields (canvas version 82).
        return refuse(
            "together",
            "albums edited together share only their album fields: tracks and covers are "
            "edited one album at a time.",
            422,
        )
    rename = bool(body.get("rename"))
    clean = body.get("clean") or []
    keep = body.get("keep")
    if not all(isinstance(n, str) and 0 < len(n) <= 200 for n in [*clean, *(keep or [])]):
        return refuse("clean", UNEXPECTED, 422)
    if len(clean) > 500 or len(keep or []) > 500:
        return refuse("clean", UNEXPECTED, 422)
    find_cover = bool(body.get("find_cover"))
    typed = bool(album or tracks or cover)
    if rename + bool(clean) + find_cover > 1 or (typed and (clean or find_cover)):
        return refuse("one", UNEXPECTED, 422)  # an action, or an edit: one at a time
    if not (album or tracks or cover or rename or clean or find_cover):
        return refuse("nothing", "nothing was changed, so there is nothing to save.", 422)
    # The folders the index holds, and the albums of disc folders (decision 0076).
    known = set(service.libraries.folders(library["id"])) | set(service.albums(library["id"]))
    found = {f: service.proposals.find(library["id"], f) for f in folders}
    unknown = sum(1 for f in folders if f not in known)
    if unknown:
        return refuse(
            "folders",
            f"{_albums(unknown)} {'isn’t' if unknown == 1 else 'aren’t'} in the library as the "
            "last check read it: moved or removed since. Run Check again, then edit.",
            422,
        )
    if rename:
        # A collection of loose tracks keeps its folder and its names (decision 0097).
        loose = {f for f, p in found.items() if p and p["detail"].get("collection")}
        folders = [f for f in folders if f not in loose]
        if not folders:
            return refuse(
                "loose", "loose tracks keep the folder and the file names they have.", 409
            )
    # Written at once (decision 0079): one album edited in Identify or in Library, or several
    # edited together (0107).
    write = bool(body.get("write"))
    if write and (rename or clean):
        return refuse("write", UNEXPECTED, 422)
    waiting = [
        f
        for f, p in found.items()
        if write and p and p["state"] in IN_PREVIEW and service.place_of(p) == "library"
    ]
    if waiting:
        stands = (found[waiting[0]] or {})["detail"].get("apply_error")
        return refuse(
            "preview", FREE_SAID["unwritten" if stands else "preview"], 409, folder=waiting[0]
        )
    if not typed:
        # An action takes each album as it comes to it, and waits for one something is on.
        if rename and len(folders) > 1:
            of = (service.libraries, library["id"], folders)
            folders = await asyncio.to_thread(naming.in_turn, *of)
        return _action(request, service, library["id"], folders, body)
    busy = [f for f, p in found.items() if p and p["state"] in ("working", "editing", "applying")]
    if busy:
        return refuse(
            "busy",
            f"{_albums(len(busy))} {'is' if len(busy) == 1 else 'are'} being looked up, edited "
            "or applied now. Wait for that to finish, then edit again.",
            409,
            folder=busy[0],
        )
    queue, on = f"{library['id']}:you", service.libraries.on
    going = service.jobs.renamed_by_undo(library["id"], queue, on).intersection(folders)
    # Or what was written to it, which an Undo of something earlier takes back too.
    if going := going | service.jobs.undone_first(library["id"], queue, on, folders):
        # Its folder, or the names in it, would be others by the time it is edited.
        return refuse(
            "busy",
            f"an Undo of {'this album' if len(folders) == 1 else 'an album here'} is under way. "
            "Wait for it to finish, then edit again.",
            409,
            folder=min(going),
        )
    # An album edited by hand and copied: its copy, which waits in the library's Identify, is
    # edited, not copied once more.
    copies = {f: service.waiting_copy(library["id"], f) for f in folders}
    if any(copies.values()):
        if not all(copies.values()):
            return refuse(
                "copies",
                "some of these were copied after an edit and others weren’t: edit them separately.",
                409,
            )
        homes = {c[0] for c in copies.values() if c}
        if len(homes) == 1:
            library = service.libraries.found(homes.pop()) or library
            folders = [c[1] for c in copies.values() if c]
    taken_up(service, library["id"], folders)
    params = {"library": library["id"], "album": album, "tracks": tracks, "cover": cover}
    # Typed in Edit, not worked out by one of Library's actions the same way.
    params["typed"] = True
    if rename:
        params["rename"] = True
    if write:
        # Written as soon as it is worked out, every name kept (edits_written).
        params.update(write=True, keep_names=True)
    job = service.jobs.add(f"{library['id']}:you", "edit", folders, params)
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job)}, status=202)


def _action(
    request: web.Request,
    service: MatchService,
    library: int,
    folders: list[str],
    body: Mapping[str, Any],
) -> web.Response:
    """Rename, Clean up or Covers, for one album or many: found and written in one go."""
    asked: dict[str, Any] = {"album": {}, "tracks": {}}
    if body.get("rename"):
        action, asked["rename"] = "rename", True
    elif body.get("clean"):
        action, asked["clean"] = "clean", sorted(set(body["clean"]))
        if body.get("keep") is not None and service.settings is not None:
            # The old tags unticked, left ticked off the next time (decision 0056).
            service.settings.put(KEEP_OLD, sorted(set(body["keep"]))[:500])
    else:
        action, asked["find_cover"] = "covers", True
    now = bool(body.get("now")) and len(folders) == 1
    job = start_action(service.jobs, library, action, folders, asked, now)
    if SCHEDULER_KEY in request.app:
        request.app[SCHEDULER_KEY].poke()
    return web.json_response({"job": service.jobs.get(job)}, status=202)


def taken_up(service: MatchService, library: int, folders: list[str]) -> None:
    """These albums are being worked on from here."""
    service.proposals.take_up(library, folders)
    stands(service.proposals, service.jobs, library, folders)


def _wait(
    service: MatchService, library: dict[str, Any], folder: str, chosen: dict[str, Any]
) -> None:
    """An album waits in the preview with changes made here, not worked out by a worker:
    what it waited with before is kept for Remove."""
    found = service.proposals.find(library["id"], folder)
    before = as_it_waits(found)
    detail = {**(found["detail"] if found else {}), "pre_edit": before}
    candidates = found["candidates"] if found else []
    service.proposals.keep(library["id"], folder, "edited", candidates, chosen, detail, None)


# What _free's answers mean, in words (decision 0061).
FREE_SAID = {
    "busy": "an album here is being looked up, edited or applied now. Wait for it to finish.",
    "preview": "an album here is being written now. Wait for it to finish.",
    "unwritten": "an edit of an album here couldn’t be written. Try it again or drop it first, on "
    "the album’s page.",
}


def _albums(n: int) -> str:
    return "1 album" if n == 1 else f"{n} albums"


def _free(service: MatchService, library: int, folders: list[str]) -> str | None:
    """Why the albums can't take a change now: one is being looked up, edited or written,
    or waits in the preview with changes this one would cross."""
    for folder in folders:
        found = service.proposals.find(library, folder)
        if found and found["state"] in ("working", "editing", "applying"):
            return "busy"
        if found and found["state"] in IN_PREVIEW:
            return "preview"
    return None


async def leave_file(request: web.Request) -> web.Response:
    """Leave a file that doesn't play as it is, and stop flagging it; or flag it again. One that
    can be read stays its album's; one that can't is left out of it."""
    service = request.app[MATCH_KEY]
    body = await read_json(request, {"folder": str, "name": str, "ignore": bool})
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    album = service.libraries.album(library["id"], body["folder"])
    known = {f["name"]: f for f in (album or {}).get("files", [])}
    if body["ignore"] and body["name"] not in known:
        return refuse("file", "that file isn’t in the album any more. Run Check again.", 422)
    one = known.get(body["name"])
    leave = service.libraries.let_be if one and not one["error"] else service.libraries.ignore
    # In an album of disc folders, a file is named from the album's: it is its disc's.
    at = PurePosixPath(body["folder"], body["name"])
    folder = body["folder"] if at.name == body["name"] else str(at.parent)
    leave(library["id"], folder, at.name, body["ignore"])
    service.proposals.told(library["id"])
    return web.json_response({"ignored": body["ignore"]})


async def put_together(request: web.Request) -> web.Response:
    """One album split across folders, put into one of them once the preview is applied.
    Each other folder's files wait in the preview to move there; Put back returns them."""
    service = request.app[MATCH_KEY]
    body = await read_json(request, {"folders": list, "into": str})
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    if library["mode"] == "copy":
        # A clean copy never moves its originals (0004): matched to one release, the two
        # parts already land in one folder of the copy.
        return refuse(
            "copy",
            "a library that builds a clean copy leaves its own files as they are, so its "
            "folders aren’t put together there.",
            409,
        )
    folders, into = body["folders"], body["into"]
    names = [f for f in folders if isinstance(f, str)]
    known = set(service.libraries.folders(library["id"]))
    if (
        len(names) != len(folders)
        or len(set(names)) < 2
        or into not in names
        or any(f not in known for f in names)
    ):
        return refuse("folders", UNEXPECTED, 422)
    why = _free(service, library["id"], names)
    if why:
        return refuse(why, FREE_SAID[why], 409)
    root = Path(library["folder"])
    try:
        taken = set(os.listdir(root / into)) if (root / into).is_dir() else set()
        planned: list[tuple[str, list[dict[str, Any]]]] = []
        for folder in dict.fromkeys(names):
            if folder == into:
                continue
            changes = []
            for name in _audio(root / folder):
                new = numbered(name, taken)
                taken.add(new)
                changes.append(
                    {
                        "file": name,
                        "tags": [],
                        "path": {
                            "from": f"{folder}/{name}",
                            "to": f"{into}/{new}" if into else new,
                        },
                    }
                )
            if changes:
                planned.append((folder, changes))
    except OSError:
        # A folder is gone since the list was shown: nothing is waiting yet.
        return refuse("changed", "one of those folders isn’t there any more. Reload the page.", 409)
    for folder, changes in planned:
        chosen = {"release": None, "changes": changes, "cover": None, "together": into}
        _wait(service, library, folder, chosen)
    return web.json_response({"into": into}, status=201)


async def upload_cover(request: web.Request) -> web.Response:
    """A cover from this device: a JPEG or PNG, kept in /config until the undo records go."""
    if request.content_type not in ("image/jpeg", "image/png"):
        return refuse("kind", "that file isn’t a JPEG or PNG picture. Choose one that is.", 415)
    data = bytearray()
    async for chunk in request.content.iter_chunked(65536):
        data += chunk
        if len(data) > LARGEST:
            return refuse(
                "size",
                f"that picture is larger than {LARGEST // (1024 * 1024)} MB. Choose a smaller one.",
                413,
            )
    found = dimensions(bytes(data))
    if found is None:
        return refuse("kind", "that file isn’t a JPEG or PNG picture. Choose one that is.", 415)
    kind = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpg"
    name = f"{hashlib.sha256(data).hexdigest()}.{kind}"
    folder: Path = request.app[UPLOADS_KEY]
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / name
    if not target.exists():
        temp = folder / f".{name}.new"
        temp.write_bytes(bytes(data))
        os.replace(temp, target)
    width, height = found
    return web.json_response(
        {"upload": name, "width": width, "height": height, "bytes": len(data)}, status=201
    )


async def show_upload(request: web.Request) -> web.StreamResponse:
    name = request.match_info["name"]
    path: Path = request.app[UPLOADS_KEY] / name
    if not _UPLOAD.match(name) or not path.is_file():
        return refuse(
            "not found", "that uploaded picture isn’t there any more. Choose it again.", 404
        )
    return web.FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})


def prune_uploads(folder: Path, kept: set[str]) -> int:
    """Uploaded covers no proposal needs any more: once the undo records are cleared,
    only those waiting in the preview are."""
    removed = 0
    if not folder.is_dir():
        return 0
    for path in folder.iterdir():
        if _UPLOAD.match(path.name) and str(path) not in kept:
            path.unlink()
            removed += 1
    return removed


UPLOADS_KEY = web.AppKey("uploads", Path)


def add_routes(app: web.Application) -> None:
    app.router.add_post(r"/api/libraries/{id:\d+}/edit", edit_albums)
    app.router.add_post(r"/api/libraries/{id:\d+}/leave", leave_file)
    app.router.add_post(r"/api/libraries/{id:\d+}/together", put_together)
    app.router.add_post("/api/uploads", upload_cover)
    app.router.add_get(r"/api/uploads/{name}", show_upload)
